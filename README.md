# Rohan Patel | GTM Engineering

I’m Rohan Patel, a Melbourne-based mechatronics engineering graduate with experience in B2B fleet sales and SaaS sales development. I use the problems I’ve seen in prospecting, handovers and pipeline reviews to design and test sales workflows.

AI-assisted local prototypes using fictional data. Results describe these test cases only. Live CRM connections, Activepieces, dlt, LangGraph and real-model performance remain unverified. Dashboard checks used simulated browser interactions. Real-browser acceptance is pending.

**[Download the six-demo portfolio](https://github.com/stonefordstreet/gtm-engineering-portfolio/raw/refs/heads/main/Rohan-Patel-GTM-Portfolio.html)** and open the saved HTML in a browser. For a quick code review, start with [Workflow Guard](workflow-guard.py) and its [concurrency test](test_guard.py).

All 295 automated checks passed locally. The [integration run](integration.json) submitted seven proposals for review and blocked all seven premature execution attempts.

**[Download all six source projects, licences and test logs](gtm-engineering-portfolio.zip)**

## Deal handover

**What did the buyer actually agree to?**

A BDR records the buyer’s next step, owner, date and evidence. An AE can return the handover with a reason. Changing the commitment invalidates the previous confirmation.

Open Harbour Logistics and change the next step. Check what the receiving AE can still rely on.

JavaScript · Meeting CRM companion · 76 checks

[Demo HTML](gtm-pipeline-handover-v0.3.html)

## Workflow Guard

**What happens when a workflow retries?**

Eight concurrent execution requests for the same approved proposal produced one simulated task. A revised proposal requires a fresh approval. SQLite keeps the task and audit entry in one transaction.

Filter for superseded proposals and inspect the decision history. The preview is read-only. The local API supports review and execution.

Python · SQLite · Activepieces HTTP recipe · 50 checks

[Demo HTML](gtm-revenue-workflow-guard-v0.1.html)

## Account signals

**Which headlines describe the same event?**

The Miniflux companion groups reports by exact URL or title. It matched seven of ten labelled duplicate pairs with zero false merges. Three missed pairs show where more flexible matching could help.

Filter by priority and inspect the source records behind a signal.

Python · Miniflux · 36 checks

[Demo HTML](gtm-account-signal-engine-v0.1.html)

## Enterprise deal risk

**Does a long contact list mean a deal is covered?**

A contact title alone cannot establish purchasing authority. The engine checks dated evidence for each role. It flagged five authored risk cases, including three missed by a contact-count rule.

Select a high-attention deal and inspect the missing buyer roles. Check the evidence before recording a confirmation.

JavaScript · Atomic CRM export patch · 42 checks

[Demo HTML](gtm-enterprise-deal-risk-v0.1.html)

## Revenue reconciliation

**Can a repeated import inflate bookings?**

A repeated record inflated a simple sum from A$230,000 to A$350,000 in the sample. The revision ledger preserved the original booking and rejected conflicting versions. Replaying all 28 rows inserted zero new records.

Search for Northbank. Compare the contract billing gap with the unpaid invoice balance. They represent different stages.

Python · pandas · SQL · 43 checks

[Demo HTML](gtm-revenue-reconciliation-v0.1.html)

## Agent evaluation council

**When does a four-stage review add value?**

The council and a single deterministic policy both matched all 32 authored labels. The council applies that same policy. Its extra work provides a trace for review. I would use the simpler policy for this structured task.

Filter for invalid advances and examine the evidence that changed a decision. All roles are simulated and no LLM was called.

Python · Pydantic · optional LangGraph adapter · 48 checks

[Demo HTML](gtm-agent-evaluation-council-v0.1.html)

## Integration exercise

After extracting the ZIP, from source/agent-council run `python guard_integration.py --guard-repo ../workflow-guard` after installing the council requirements. [Recorded result](integration.json) shows seven pending proposals, seven replays and seven blocked attempts. Each source folder includes its own setup instructions and upstream attribution.
