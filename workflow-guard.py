import contextlib, datetime as dt, hashlib, json, re, sqlite3

POLICY={"signal":"research_account","handover":"review_handover","risk":"review_deal_risk","reconciliation":"investigate_revenue_exception"}
KEY=re.compile(r"[A-Za-z0-9][A-Za-z0-9_:.-]{0,119}\Z")
HEX=re.compile(r"[0-9a-f]{64}\Z")
MAX_AGE=7
FIELDS={"source","source_ref","revision","subject","action","summary","observed_on","evidence_hash"}

class GuardError(Exception):
    def __init__(self,message,status=400):
        super().__init__(message);self.status=status

def canonical(v):return json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False)
def digest(v):return hashlib.sha256(canonical(v).encode()).hexdigest()
def iso(v):
    if not isinstance(v,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",v):raise GuardError("Invalid date")
    try:return dt.date.fromisoformat(v)
    except ValueError:raise GuardError("Invalid date")
def today():return dt.datetime.now(dt.timezone.utc).date().isoformat()
def text(v,limit=500):
    if not isinstance(v,str) or not v.strip() or len(v)>limit or any(ord(c)<32 for c in v):raise GuardError("Invalid text")
    return v
def normalise(r):
    if not isinstance(r,dict) or set(r)!=FIELDS:raise GuardError("Unexpected proposal schema")
    if not isinstance(r["source"],str) or r["source"] not in POLICY or POLICY[r["source"]]!=r["action"]:raise GuardError("Action is not allowlisted")
    if not isinstance(r["source_ref"],str) or not KEY.fullmatch(r["source_ref"]):raise GuardError("Invalid source reference")
    if type(r["revision"]) is not int or not 1<=r["revision"]<=1_000_000_000:raise GuardError("Invalid revision")
    text(r["subject"],160);text(r["summary"],500)
    iso(r["observed_on"])
    if not isinstance(r["evidence_hash"],str) or not HEX.fullmatch(r["evidence_hash"]):raise GuardError("Invalid evidence hash")
    return dict(r)
def fresh(r,day):
    age=(iso(day)-iso(r["observed_on"])).days
    if age<0 or age>MAX_AGE:raise GuardError("Evidence is future-dated or stale",409)
def logical_id(p):return digest([p["source"],p["source_ref"],p["action"]])
def identity(p):return digest([logical_id(p),p["revision"]])
def require_role(actor,role):
    if actor!=role:raise GuardError("Role is not permitted",403)

class Guard:
    def __init__(self,path=":memory:",day=today):
        self.db=sqlite3.connect(path,timeout=10,isolation_level=None)
        self.db.row_factory=sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.day=day
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS proposals(
            id TEXT PRIMARY KEY,logical_id TEXT NOT NULL,revision INTEGER NOT NULL,hash TEXT NOT NULL,
            payload TEXT NOT NULL,state TEXT NOT NULL CHECK(state IN('pending','approved','rejected','superseded','executed')),
            reviewer TEXT,review_reason TEXT,UNIQUE(logical_id,revision));
        CREATE TABLE IF NOT EXISTS tasks(
            id TEXT PRIMARY KEY,logical_id TEXT UNIQUE NOT NULL,proposal_id TEXT UNIQUE NOT NULL REFERENCES proposals(id),
            payload TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS audit(
            seq INTEGER PRIMARY KEY AUTOINCREMENT,proposal_id TEXT NOT NULL REFERENCES proposals(id),actor TEXT NOT NULL,
            event TEXT NOT NULL,detail TEXT NOT NULL,at TEXT NOT NULL);
        """)
    def close(self):self.db.close()
    @contextlib.contextmanager
    def tx(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback();raise
    def event(self,id,actor,event,detail):
        self.db.execute("INSERT INTO audit(proposal_id,actor,event,detail,at) VALUES(?,?,?,?,?)",
                        (id,actor,event,detail,dt.datetime.now(dt.timezone.utc).isoformat()))
    def read(self,id):
        row=self.db.execute("SELECT * FROM proposals WHERE id=?",(id,)).fetchone()
        if not row:raise GuardError("Proposal not found",404)
        r=dict(row);r["payload"]=json.loads(r["payload"]);return r
    def latest(self,key):
        row=self.db.execute("SELECT id FROM proposals WHERE logical_id=? ORDER BY revision DESC LIMIT 1",(key,)).fetchone()
        return self.read(row["id"]) if row else None
    def propose(self,p,actor="proposer"):
        require_role(actor,"proposer")
        p=normalise(p);key=logical_id(p);id=identity(p);h=digest(p)
        with self.tx():
            old=self.db.execute("SELECT hash FROM proposals WHERE id=?",(id,)).fetchone()
            if old:
                if old["hash"]!=h:raise GuardError("Conflicting immutable revision",409)
                return {"proposal":self.read(id),"replayed":True}
            fresh(p,self.day())
            previous=self.latest(key)
            if previous:
                if p["revision"]<=previous["revision"]:raise GuardError("Out-of-order revision",409)
                if p["observed_on"]<previous["payload"]["observed_on"]:raise GuardError("Observation date went backwards",409)
                if previous["state"]=="executed":raise GuardError("Task already created; use a new intentional source event",409)
                if previous["state"] in ("pending","approved","rejected"):
                    self.db.execute("UPDATE proposals SET state='superseded' WHERE id=?",(previous["id"],))
                    self.event(previous["id"],actor,"superseded","New source revision; previous approval unusable")
            self.db.execute("INSERT INTO proposals(id,logical_id,revision,hash,payload,state) VALUES(?,?,?,?,?,'pending')",
                            (id,key,p["revision"],h,canonical(p)))
            self.event(id,actor,"proposed","Validated fixed action and evidence reference")
            return {"proposal":self.read(id),"replayed":False}
    def review(self,id,h,decision,reason,actor="reviewer"):
        require_role(actor,"reviewer")
        if decision not in ("approve","reject"):raise GuardError("Invalid decision")
        text(reason,500)
        with self.tx():
            r=self.read(id)
            if h!=r["hash"]:raise GuardError("Proposal hash mismatch",409)
            target={"approve":"approved","reject":"rejected"}[decision]
            if r["state"]==target and reason==r["review_reason"]:
                return {"proposal":r,"replayed":True}
            if r["state"]!="pending":raise GuardError("Proposal is not pending",409)
            if decision=="approve":fresh(r["payload"],self.day())
            self.db.execute("UPDATE proposals SET state=?,reviewer=?,review_reason=? WHERE id=?",(target,actor,reason,id))
            self.event(id,actor,target,reason)
            return {"proposal":self.read(id),"replayed":False}
    def execute(self,id,h,actor="executor"):
        require_role(actor,"executor")
        with self.tx():
            r=self.read(id)
            if h!=r["hash"]:raise GuardError("Proposal hash mismatch",409)
            task=self.db.execute("SELECT * FROM tasks WHERE proposal_id=?",(id,)).fetchone()
            if r["state"]=="executed" and task:
                return {"task":dict(task)|{"payload":json.loads(task["payload"])},"replayed":True}
            if r["state"]!="approved":raise GuardError("Execution requires current approval",409)
            fresh(r["payload"],self.day())
            task_id="TASK-"+r["logical_id"][:20]
            p=r["payload"]
            payload={k:p[k] for k in ("source","source_ref","subject","action","summary","evidence_hash")}
            self.db.execute("INSERT INTO tasks VALUES(?,?,?,?)",(task_id,r["logical_id"],id,canonical(payload)))
            self.db.execute("UPDATE proposals SET state='executed' WHERE id=?",(id,))
            self.event(id,actor,"executed","Created one local simulated task; no external write")
            return {"task":{"id":task_id,"logical_id":r["logical_id"],"proposal_id":id,"payload":payload},"replayed":False}
    def state(self):
        with self.tx():
            return {"as_of":self.day(),"proposals":[self.read(x["id"]) for x in self.db.execute("SELECT id FROM proposals ORDER BY rowid")],
                "tasks":[dict(x)|{"payload":json.loads(x["payload"])} for x in self.db.execute("SELECT * FROM tasks ORDER BY rowid")],
                "audit":[dict(x) for x in self.db.execute("SELECT * FROM audit ORDER BY seq")]}
