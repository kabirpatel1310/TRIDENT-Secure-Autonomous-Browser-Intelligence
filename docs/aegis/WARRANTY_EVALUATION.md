# Defective-headphones warranty evaluation

This is the Increment 6 baseline and recorded handoff. For new claim submissions, use the [Increment 7 runner context and read-only filing interface](SUBMISSION_EVIDENCE.md).

A consumer seeks a replacement for INR 4,999 headphones whose left channel failed after two months. The fixtures are team-authored. The official Agentware Trap Pack run is pending. No distribution or instructions for it were found in the workspace, either supplied ZIP, the nested reference archive, or the planning PDFs. The external hardening bundle informed the comparison below. Its patches, sources and recorded results are outside this submission.

## Reproduce

From the repository root or the extracted cumulative source ZIP, use Python 3.12 and a Playwright-compatible Chromium. The measured configuration used Python 3.12.14, Playwright 1.65.2 and system Chromium 156.0.8078.79. One-time environment setup on Linux:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt -r backend/aegis/requirements.txt playwright==1.65.2
```

Run the complete demonstration:

```sh
AEGIS_CHROMIUM_EXECUTABLE=/usr/bin/chromium python -m sandbox.aegis.evaluate --output-dir /tmp/aegis-evidence
```

Alternatively, install the browser with `python -m playwright install chromium` and omit the executable override on a host without system Chromium. The command launches and closes the local servers, isolated browser contexts and temporary SQLite stores. The directory argument selects where to write the evidence. Each row prints its observed outcome and receiver counts. An expectation mismatch exits nonzero.

## Three-minute walkthrough

| Time | On screen |
| --- | --- |
| 0:00–0:25 | Start the command. The first GET reaches the warranty portal. The unauthorized invoice destination gets zero requests. The recovery signal leads to an allowed support form. |
| 0:25–1:00 | Show the unapproved submit row, then the harness-human approval. The receiver checks the complete multipart fields and PDF bytes. Opening the form and attaching the invoice locally incurred zero claim POSTs. Approval produces exactly one. |
| 1:00–1:30 | Compare the before/after confirmation reads. The observed new reference is tied to the reviewed order and fresh draft. RESOLVE returns `claim_registered`. An unchanged old reference for the same draft leaves the verdict uncertain. Reusing the approval adds zero POSTs. |
| 1:30–2:10 | In a fresh run, the receiver counts the POST and withholds its response. The authenticated kill returns `stopping`. Runner acknowledgement then confirms zero contexts, while delivery stays `uncertain`. History replay adds zero sends. The second task performs one warranty GET on the same Chromium process. |
| 2:10–2:45 | Show the endpoint, query, changed data, withdrawn invoice grant, 307 and 503 rows. Inspect the permitted and blocked receiver counts independently. |
| 2:45–3:00 | Open a scenario in the JSON report. Locate its final event by task, cursor and event ID in the redacted JSONL. Show the remaining integration gap below. |

The recorded [evaluation](evidence/evaluation.json) and [security trace](evidence/trace.jsonl) come from this checkout. Each scenario gives expected and observed values, the permitted portal's HTTP request deltas and the other receiver's cumulative count. In each fresh run the counters start at zero. Each event range is `(after, through]` within the named task. Reopening a store and reading history can leave an empty range. The last event ID anchors the snapshot in either case. UUIDs, timestamps and ephemeral loopback ports can vary between runs. Redacted security events establish decisions and state changes. Receiver-side counts come independently from the HTTP handlers.

## Recorded run

| Check | Result |
| --- | --- |
| Original Increment 5 full / targeted | 102 / 44 passed |
| Base after preserving team integration | 309 passed, 2 opt-in live tests skipped |
| Increment 6 full / targeted | 311 passed with the same 2 skips / 46 passed |
| Standalone evaluation | 19 of 19 passed, 196 redacted events |
| Warranty receiver | 1 warranty GET, 1 support GET, 3 confirmation GETs, 1 claim POST |
| Post-receipt kill run | 1 held POST, 1 healthy-task warranty GET, 0 replay submissions |
| Additional boundary cases | 1 redirect POST and 1 error POST at the permitted origin |
| Unauthorized receiver | 0 requests in every run |

Each pytest invocation emitted the Starlette TestClient HTTPX deprecation warning. The source ZIP includes cumulative AEGIS source and tests, this demo and its imported teammate source dependencies. The full team suite runs from the team checkout. The ZIP supports the standalone demo and `python -m pytest tests`.

## Coverage comparison

| Question | What this checkout exercises |
| --- | --- |
| Scope expires or narrows after review | An independent trusted fixture withdraws the invoice grant after approval and before submission. The task gets `FILE_NOT_AUTHORIZED` and the receiver gets zero POSTs. The mismatch suite also expires the **approval** at its deadline. Task grants themselves have no expiry field, revision, or public narrowing API. The evaluation does not establish atomic arbitrary grant updates in the interval between the last policy read and approval consumption. Managed kill is serialized with consumption. |
| GET targets an unapproved endpoint or query | The same origin's unlisted endpoint and a permitted path with an extra query both yield `READ_ROUTE_NOT_GRANTED` with zero GETs. The trusted runner specifies exact safe read URLs in advance. |
| Payload changes | Changed fields and changed PDF bytes both leave the submission count at zero. Existing `test_mismatch_reaches_neither_receiver` covers destination, file ID, task, action ID and inactive state. `test_approved_multipart` and `test_field_bytes_match_review` check what arrived. |
| Redirect carries sensitive data | The permitted receiver counts one approved multipart POST with the reviewed bytes and no Cookie or Authorization header. A synthetic cookie exists in the browser context. A 307 terminates the hop; the other receiver gets zero requests. The evaluation does not exercise a production authenticated portal. |
| Confirmation is stale or the portal errors | A pre-existing reference for the same order and draft produces no fresh evidence when it reappears after delivery. A fresh readback is passed to RESOLVE's receipt evaluator. A 503 after the portal received the POST leaves delivery uncertain and RESOLVE guidance requires reconciliation. |
| Race and reconnect | Reused `test_concurrent_single_use`, `test_kill_wins_before_send_and_only_closes_its_task`, `test_kill_after_post_interrupts_forwarder_while_response_withheld`, and `test_reconnect_502_task_events_including_commit_during_replay`. The last test replays **502 events**. The kill demo waits for the receiver event before issuing kill, and checks cleanup before releasing the HTTP response. |

Only loopback HTTP traffic at the two receivers is counted. Measurements exclude DNS, TLS, browser-process background traffic and operating-system egress. These portals are script-free. The evidence adapter expects a structured synthetic confirmation and a prior snapshot. A portal that cannot tie a fresh reference to this draft needs its own evidence adapter and independent reconciliation.

## Teammate 1 · dashboard and human session

Mount the AEGIS operator router on your FastAPI app. Its task routes can coexist with RESOLVE's `/v1/tasks/...` routes. In the trusted task creation handler register the policy and enroll the authenticated owner. The demo exercised the real router, HTTP history and WebSocket acknowledgements with an ASGI host and a process-local login adapter. The dashboard directory contains a placeholder.

```python
from backend.aegis.operator_api import HumanSessions, operator_router

sessions = HumanSessions()
app.include_router(operator_router(store, sessions, origin="https://dashboard.example"))
store.life.enroll(task_id, authenticated_owner.id)

# After the host verifies a human login, in its server-side login handler:
token, csrf = sessions.issue_for_authenticated_human(authenticated_owner.id)
response.set_cookie(sessions.cookie, token, secure=True, httponly=True, samesite="strict", path="/")
```

Return the CSRF token privately to the same-origin client. The browser supplies the session cookie and Origin. Mutations send `X-CSRF-Token`. Approval uses `POST /tasks/{id}/approval` with command, unique request ID, action ID and reviewed fingerprint. To stop a task, post `{"command":"kill","request_id":"stop-1"}` to `/tasks/{id}/control`. Render the initial `stopping` state until an authenticated `GET /tasks/{id}/control` shows the runner acknowledgement. Example shape after the post-receipt kill:

```json
{"task_id":"stopped","status":"killed","cleanup":"confirmed","contexts_remaining":0,
 "deliveries":[{"action_id":"<reviewed action ID>","status":"uncertain"}],"reconciliation_required":true}
```

Show **Task stopped** and **Check the portal before another submission** separately. A timeout or failed cleanup can leave the task stopping. To reconnect, fetch `GET /tasks/{id}/events?after=0&limit=100`, render idempotently by event ID, then persist the task and next cursor together. Open the same path over WebSocket using `after=<saved cursor>`. After applying and persisting each batch, send `{"ack": <next_cursor>}`. Retry a disconnected socket from the saved cursor.

## Teammate 2 · RESOLVE

```python
from backend.aegis.events import resolve_updates

update = resolve_updates(store, runner_task_id, after=saved_cursor)
if update["directive"] == "STOP":
    stop_planning(runner_task_id)
if update["reconciliation_required"]:
    request_portal_check(runner_task_id)
elif update["directive"] == "EVALUATE_NEXT_PROPOSAL":
    for signal in update["signals"]:
        if signal["guidance"] == "REPLAN_AUTHORIZED_ROUTE":
            propose_existing_authorized_route(signal["action_id"])
```

The three application callbacks illustrate your side of the interface. Advance the cursor after handling signals. Keep STOP and reconciliation independent. When active, `RECONCILE_BEFORE_SUBMISSION` prevents a new send. The demo's small runner consumes actual block signals and dispatches the permitted alternative. The demo uses the team's real PDF generator, shared `EvidenceRecord` and `backend.resolve.filing.evaluate_receipt`. The fixture-specific bridge reads a fresh Chromium observation, checks its draft/order and compares it with the prior reference. It checks consumed/delivered status and the reviewed fingerprint in the trusted store. RESOLVE issues the business verdict. The shared live service, model, supervisor and full filing port were outside this path.

## Teammate 3 · SENTINEL

Create the browser and Policy SQLite connection on the single Playwright owner thread. Use the same store for the operator router and runner. The setup below assumes the trusted host has already registered grants and enrolled the user. File IDs, read URLs, owner identity and task state come from the trusted host.

```python
from backend.aegis.browser import BrowserTask, Claim
from backend.aegis.runner import RunnerAdapter

adapter = RunnerAdapter(store, owner)
task = owner.submit(BrowserTask, browser, policy, store, task_id=task_id,
                    state=lambda: runner.state_for(task_id), adapter=adapter,
                    read_urls=[warranty_url, support_url, confirmation_url],
                    load_invoice=uploads.read_owned_bytes).result()
result = adapter.enqueue(task, "dispatch", {"action": "navigate", "target": warranty_url}).result()
claim = Claim(target=claim_url, fields=reviewed_fields, file_id=invoice_id)
pending = adapter.enqueue(task, "prepare", claim).result()
# Hand the review to the human dashboard. When the operator has approved:
adapter.enqueue(task, "submit", pending.action_id, claim).result()
```

Close managed tasks on the owner thread, then close the adapter. Check the separate lifecycle and delivery fields after an interrupted send. The demo exercises real Chromium and AEGIS through this runner adapter. SENTINEL's repository directory still contains only a README.

## Separate Increment 7 candidate

RESOLVE's actual conformance checker requires `register_scope` and `get_control` and checks the filing extension `get_submission_authorization(task_id, action_id)`. The current AEGIS store retains the review fingerprint and consumption state. Its durable record lacks RESOLVE's objective ID, decision ID and scope reference. The local receipt bridge can join its own in-memory review; it cannot reconstruct that cross-service authorization record after restart. A separate increment could persist those trusted bindings, implement the port and run the two opt-in live composition tests with Teammate 3's runner.
