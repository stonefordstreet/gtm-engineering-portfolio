import unittest,tempfile,threading,json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from guard.core import Guard,GuardError,digest,normalise
from guard.demo import fixture_proposals,scenario,DEMO_DAY
from guard.server import create_server
from guard.build import build

class GuardTests(unittest.TestCase):
    def setUp(self):
        self.day=DEMO_DAY
        self.g=Guard(day=lambda:self.day);self.addCleanup(self.g.close)
        self.p=fixture_proposals()[0]
    def submit(self):return self.g.propose(self.p)["proposal"]
    def approved(self):
        r=self.submit();return self.g.review(r["id"],r["hash"],"approve","Verified fictional reference")["proposal"]
    def err(self,status,fn,*args):
        with self.assertRaises(GuardError) as ctx:fn(*args)
        self.assertEqual(ctx.exception.status,status)
    def test_actual_four_source_adapters(self):
        ps=fixture_proposals()
        self.assertEqual({p["source"] for p in ps},{"signal","handover","risk","reconciliation"})
        self.assertEqual(len(ps),24)
        self.assertEqual(len({(p["source"],p["source_ref"],p["action"]) for p in ps}),24)
    def test_fixture_scenario(self):
        x=scenario();self.assertEqual(x["benchmark"]["replayed_submissions"],24)
        self.assertEqual(x["benchmark"]["blocked_execution_attempts"],3)
        self.assertEqual(len(x["tasks"]),1)
        self.assertEqual(len(x["proposals"]),25)
    def test_new_proposal_pending(self):
        r=self.submit();self.assertEqual(r["state"],"pending");self.assertEqual(r["hash"],digest(self.p))
    def test_exact_duplicate(self):
        self.submit();self.assertTrue(self.g.propose(self.p)["replayed"])
        self.assertEqual(len(self.g.state()["audit"]),1)
    def test_conflicting_revision(self):
        self.submit();self.err(409,self.g.propose,self.p|{"summary":"different"})
    def test_invalid_action(self):self.err(400,self.g.propose,self.p|{"action":"send_email"})
    def test_unknown_source_null_action(self):self.err(400,self.g.propose,self.p|{"source":"unknown","action":None})
    def test_bad_hash(self):self.err(400,self.g.propose,self.p|{"evidence_hash":"no"})
    def test_bool_revision_rejected(self):self.err(400,self.g.propose,self.p|{"revision":True})
    def test_unknown_fields(self):self.err(400,self.g.propose,self.p|{"approved":True})
    def test_stale_source(self):self.err(409,self.g.propose,self.p|{"observed_on":"2026-12-01"})
    def test_future_source(self):self.err(409,self.g.propose,self.p|{"observed_on":"2026-12-20"})
    def test_boundary_age(self):self.assertEqual(self.g.propose(self.p|{"observed_on":"2026-12-12"})["proposal"]["state"],"pending")
    def test_reviewer_cannot_propose(self):self.err(403,self.g.propose,self.p,"reviewer")
    def test_proposer_cannot_approve(self):
        r=self.submit();self.err(403,self.g.review,r["id"],r["hash"],"approve","reason","proposer")
    def test_reviewer_cannot_execute(self):
        r=self.approved();self.err(403,self.g.execute,r["id"],r["hash"],"reviewer")
    def test_pending_execution_blocked(self):
        r=self.submit();self.err(409,self.g.execute,r["id"],r["hash"])
    def test_hash_bound_approval(self):
        r=self.submit();self.err(409,self.g.review,r["id"],"incorrect","approve","reason")
    def test_hash_bound_execution(self):
        r=self.approved();self.err(409,self.g.execute,r["id"],"incorrect")
    def test_reject_then_execute(self):
        r=self.submit();self.g.review(r["id"],r["hash"],"reject","No evidence")
        self.err(409,self.g.execute,r["id"],r["hash"])
    def test_reject_no_reapprove(self):
        r=self.submit();self.g.review(r["id"],r["hash"],"reject","No evidence")
        self.err(409,self.g.review,r["id"],r["hash"],"approve","changed")
    def test_approval_replay(self):
        r=self.approved();self.assertTrue(self.g.review(r["id"],r["hash"],"approve","Verified fictional reference")["replayed"])
        self.assertEqual(len(self.g.state()["audit"]),2)
    def test_stale_at_approval(self):
        r=self.submit();self.day="2026-12-27";self.err(409,self.g.review,r["id"],r["hash"],"approve","reason")
    def test_stale_at_execution(self):
        r=self.approved();self.day="2026-12-27";self.err(409,self.g.execute,r["id"],r["hash"])
    def test_supersession_invalidates_approval(self):
        r=self.approved();new=self.g.propose(self.p|{"revision":2,"summary":"new"})["proposal"]
        self.assertEqual(self.g.read(r["id"])["state"],"superseded");self.assertEqual(new["state"],"pending")
        self.err(409,self.g.execute,r["id"],r["hash"]);self.err(409,self.g.execute,new["id"],new["hash"])
    def test_late_older_version(self):
        self.g.propose(self.p|{"revision":3});self.err(409,self.g.propose,self.p|{"revision":2})
    def test_observation_backwards(self):
        self.submit();self.err(409,self.g.propose,self.p|{"revision":2,"observed_on":"2026-12-18"})
    def test_execution_replay_one_task(self):
        r=self.approved();a=self.g.execute(r["id"],r["hash"]);b=self.g.execute(r["id"],r["hash"])
        self.assertEqual(a["task"],b["task"]);self.assertTrue(b["replayed"]);self.assertEqual(len(self.g.state()["tasks"]),1)
    def test_no_new_revision_after_task(self):
        r=self.approved();self.g.execute(r["id"],r["hash"]);self.err(409,self.g.propose,self.p|{"revision":2})
    def test_expired_retry_does_not_create_another_task(self):
        r=self.approved();self.g.execute(r["id"],r["hash"]);self.day="2026-12-28";self.assertTrue(self.g.execute(r["id"],r["hash"])["replayed"])
    def test_persistent(self):
        with tempfile.TemporaryDirectory() as p:
            path=Path(p)/"test.sqlite";a=Guard(path,lambda:DEMO_DAY);r=a.propose(self.p)["proposal"];a.close()
            b=Guard(path,lambda:DEMO_DAY);self.assertEqual(b.read(r["id"])["state"],"pending");b.close()
    def test_atomic_failure_no_task(self):
        r=self.approved()
        self.g.db.execute("CREATE TRIGGER fail_task BEFORE INSERT ON tasks BEGIN SELECT RAISE(ABORT,'simulated failure'); END;")
        with self.assertRaises(Exception):self.g.execute(r["id"],r["hash"])
        self.assertEqual(self.g.read(r["id"])["state"],"approved");self.assertEqual(self.g.state()["tasks"],[])
        self.g.db.execute("DROP TRIGGER fail_task");self.g.execute(r["id"],r["hash"])
        self.assertEqual(len(self.g.state()["tasks"]),1)
    def test_reproducible_dashboard(self):
        with tempfile.TemporaryDirectory() as p:
            build(p);a=Path(p,"dashboard.html").read_bytes();build(p);self.assertEqual(a,Path(p,"dashboard.html").read_bytes())

class HTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        cls.path=Path(cls.temp.name)/"api.sqlite"
        cls.tokens={r:r+"-local-test-key-"+"x"*30 for r in ("proposer","reviewer","executor")}
        cls.s=create_server(cls.path,cls.tokens,lambda:DEMO_DAY,0)
        cls.thread=threading.Thread(target=cls.s.serve_forever,daemon=True);cls.thread.start()
        cls.base=f"http://127.0.0.1:{cls.s.server_port}"
    @classmethod
    def tearDownClass(cls):
        cls.s.shutdown();cls.s.server_close();cls.thread.join();cls.temp.cleanup()
    def call(self,path,role=None,body=None,raw=None,headers=None):
        h=dict(headers or {})
        if role:h["Authorization"]="Bearer "+self.tokens.get(role,role)
        if body is not None or raw is not None:h["Content-Type"]="application/json"
        req=Request(self.base+path,data=raw if raw is not None else json.dumps(body).encode() if body is not None else None,headers=h)
        try:
            with urlopen(req,timeout=5) as response:return response.status,json.loads(response.read())
        except HTTPError as e:return e.code,json.loads(e.read())
    def test_01_no_token(self):self.assertEqual(self.call("/api/state")[0],401)
    def test_02_invalid_token(self):self.assertEqual(self.call("/api/state","incorrect")[0],401)
    def test_03_local_host_guard(self):self.assertEqual(self.call("/api/state","reviewer",headers={"Host":"example.com"})[0],403)
    def test_04_proposer_queue_forbidden(self):self.assertEqual(self.call("/api/state","proposer")[0],403)
    def test_05_invalid_json(self):self.assertEqual(self.call("/api/propose","proposer",raw=b"{ nope")[0],400)
    def test_06_duplicate_json_key(self):self.assertEqual(self.call("/api/propose","proposer",raw=b'{"a":1,"a":2}')[0],400)
    def test_07_end_to_end_and_concurrent_replay(self):
        proposal=fixture_proposals()[0]
        with ThreadPoolExecutor(max_workers=8) as ex:
            rs=list(ex.map(lambda _:self.call("/api/propose","proposer",proposal),range(8)))
        self.assertTrue(all(s==200 for s,_ in rs));self.assertEqual(sum(x["replayed"] for s,x in rs),7)
        r=rs[0][1]["proposal"];p={"id":r["id"],"hash":r["hash"]}
        self.assertEqual(self.call("/api/execute","executor",p)[0],409)
        self.assertEqual(self.call("/api/review","proposer",p|{"decision":"approve","reason":"review"})[0],403)
        self.assertEqual(self.call("/api/review","reviewer",p|{"decision":"approve","reason":"review"})[0],200)
        self.assertEqual(self.call("/api/execute","reviewer",p)[0],403)
        with ThreadPoolExecutor(max_workers=8) as ex:
            rs=list(ex.map(lambda _:self.call("/api/execute","executor",p),range(8)))
        self.assertTrue(all(s==200 for s,_ in rs));self.assertEqual(sum(x["replayed"] for s,x in rs),7)
        self.assertEqual(len({x["task"]["id"] for s,x in rs}),1)
        self.assertEqual(len(self.call("/api/state","reviewer")[1]["tasks"]),1)
    def test_08_served_dashboard(self):
        with urlopen(self.base+"/",timeout=5) as r:
            self.assertEqual(r.status,200);self.assertIn(b"const LIVE=true",r.read())
    def test_09_review_schema(self):
        self.assertEqual(self.call("/api/review","reviewer",{"id":[],"hash":"bad","decision":"approve","reason":"test"})[0],400)
    def test_10_http_recipe_replay(self):
        from guard.submit import submit_local
        recipe=json.loads((Path(__file__).resolve().parents[1]/"activepieces/http-step.json").read_text())["props"]
        self.assertEqual((recipe["method"],recipe["authType"],recipe["body_type"],recipe["followRedirects"]),("POST","BEARER_TOKEN","json",False))
        p=fixture_proposals()[1]
        r=submit_local(p,self.tokens["proposer"],self.s.server_port)
        self.assertFalse(r["replayed"])
        self.assertTrue(submit_local(p,self.tokens["proposer"],self.s.server_port)["replayed"])
    def test_11_unknown_endpoint(self):
        self.assertEqual(self.call("/api/nope","reviewer")[0],404)

if __name__=="__main__":unittest.main()
