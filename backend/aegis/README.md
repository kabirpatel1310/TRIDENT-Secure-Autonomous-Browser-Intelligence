# AEGIS warranty policy and dispatch gateway

AEGIS evaluates one proposed action for one task. The trusted application provisions grants from operator-approved permissions and its local upload registry. RESOLVE and SENTINEL supply proposals. Page text, invoice text, agent-supplied grants, raw field values and local paths have no place in the proposal schema.

For the current claim-filing setup and restart verification, use the [Increment 7 handoff](../../docs/aegis/SUBMISSION_EVIDENCE.md). The earlier increment examples below document the interfaces at those revisions.

## Run the synthetic headphones example

From the repository root with Python 3.10 or newer, run

```sh
python -m venv ../aegis-venv
../aegis-venv/bin/python -m pip install -r backend/aegis/requirements.txt
../aegis-venv/bin/python -m playwright install chromium
../aegis-venv/bin/python -m pytest -q
../aegis-venv/bin/python -m backend.aegis.demo
```

For an existing Chromium installation, set `AEGIS_CHROMIUM_EXECUTABLE` to its executable path when running pytest. The browser tests serve a synthetic warranty form on loopback.

The demo uses two task IDs, two synthetic invoice references, a reserved `.test` origin and an in-memory SQLite database. All four decisions can be reproduced offline after installing dependencies.

## Teammate 1 · task creation

```python
import sqlite3
from backend.aegis.policy import Policy, TaskPermissions

policy = Policy(sqlite3.connect(":memory:"))
policy.register(TaskPermissions(
    task_id="headphones-claim",
    origins={"https://warranty.test": {
        "actions": ["read", "fill", "attach", "submit_claim"],
        "fields": ["order_id"],
    }},
    invoice_ids=["inv_A1"],
))
```

Use the application's existing task ID throughout. In this initial contract, task, field and invoice IDs accept 1–128 ASCII letters, digits, underscores or hyphens. A trusted caller registers each task once. Each invoice ID has one owner across the store. A duplicate task or file ID raises `sqlite3.IntegrityError` and rolls back the entire registration. A file-backed SQLite connection preserves grants across sessions.

## Unit-test adapter

Use `ActionGateway.dispatch(context, proposal)` for every proposal, including work planned by RESOLVE. The runner creates one context per task page. Bind the runner's task identity, live state lookup, observed controls and executor together. Keep these bindings private to the runner.

```python
from backend.aegis.controls import PageControls
from backend.aegis.gateway import ActionGateway, RecordingExecutor, RunnerContext

gateway = ActionGateway(policy)
controls = PageControls(page)  # the task's synchronous Playwright Page
executor = RecordingExecutor()
context = RunnerContext(
    task_id=task_id,
    state=lambda: runner.state_for(task_id),
    controls=controls,
    execute=executor,
)
result = gateway.dispatch(context, {"action": "read", "target": page.url})

# During observation, the runner captures the exact main-frame element.
ref = controls.capture(observed_button)
result = gateway.dispatch(context, {"action": "click", "control_id": ref})
```

SENTINEL's directory contains a placeholder. Increment 2 tests retain this recording executor. Teammate 3 can supply a synchronous task-bound executor with the same single-argument signature. It receives the validated Pydantic action with its evaluated target and authorized references. Return an observation on success and raise an exception on failure. The gateway calls the executor once on an allowed dispatch. Its result reports the policy decision and reason alongside execution status. An executor exception produces `execution="failed"`, `error="EXECUTOR_FAILED"` and the exception type.

| Proposal | Destination and permission checks |
| --- | --- |
| `read`, `fill`, `attach` | Supply the current page's exact URL as `target`. Fill also requires an origin-granted `field_id`. Attach requires a task-owned `file_id`. |
| `navigate` | Supply the intended absolute destination as `target`. The policy checks its origin and action grant. |
| `submit_claim` | Supply the intended absolute `target`. A valid grant yields `APPROVAL_REQUIRED` and zero executor calls. |
| `click` | Supply only the observed `control_id` alongside `action`. The gateway inspects the same live element, its native submit behavior, actual form owner and effective action URL. A submitter's `formaction` takes precedence. Unresolved and stale controls block. |

Permissions default to empty and apply to all paths on the specified scheme, host and effective port. Page and invoice text cannot supply permissions. The runner must return `active`, `paused` or `killed` from its state lookup. Only `active` passes, and state is checked again immediately before execution.

## Standalone Chromium runner (Increment 3)

Use a file-backed database for task grants and approvals. In the trusted runner, create one synchronous `BrowserTask` per task, with its own page, context and live state lookup. Use `dispatch` for agent proposals. Keep the browser, loaders, SQLite connections and operator interface in the host application. The Increment 3 tests exercise this real adapter directly.

```python
from pathlib import Path
from backend.aegis.approvals import Approvals, Operator
from backend.aegis.browser import BrowserTask, Claim

# policy was created from this SQLite file and already contains the task's grants.
store = Approvals(Path(db_path))
task = BrowserTask(browser, policy, store, task_id=task_id,
                   state=lambda: runner.state_for(task_id), read_urls=[warranty_url],
                   load_invoice=uploads.read_owned_bytes, load_field=runner.field_value)
try:
    task.dispatch({"action": "navigate", "target": warranty_url})
    observation = task.dispatch({"action": "read", "target": warranty_url})
    claim = Claim(target=claim_url, fields={"order_id": "SYNTH-1042"}, file_id=invoice_id)
    pending = task.prepare(claim)

    # In the trusted operator interface, after reviewing pending:
    Operator(store).approve(pending, ttl_seconds=60)

    # In the runner, after the operator decision:
    task.submit(pending.action_id, claim)
finally:
    task.close()
```

`load_field(task_id, field_id)` returns text. `load_invoice(task_id, file_id)` returns owned PDF bytes. Local fill and attach use the granted field name and the portal's file input named `invoice`. For a submitter observed by the runner, pass its captured `control_id` in `Claim`. The adapter checks the live form owner's effective URL and POST method at preparation and submission. The submitted form contains exactly the supplied, individually granted fields and optional invoice. Arbitrary page scripts and hidden inputs do not contribute values.

### Approvals and delivery

The operator sees the task, action ID, destination, method, fields, file ID, invoice digest and encoded body digest. SQLite persists the review fingerprint, expiry, consumption time and outcome. A changed review cannot approve the stored action. A transaction checks live task state after obtaining the SQLite write lock, verifies the fingerprint and expiry, and commits consumption before sending. A normal 2xx portal response records delivery. Claim adjudication remains a separate portal outcome.

A crash after consumption, lost response or redirect leaves the task in `uncertain` delivery status. Even a fresh approval cannot send another submission for that task. After the sender stops and the operator checks the portal independently, call `Operator(store).reconcile(action_id, delivered=True)` for confirmed delivery, or use `delivered=False` for confirmed absence. The original approval stays spent. Managed tasks use the shutdown and session controls below.

### Browser and network boundary

The adapter installs context-wide HTTP and WebSocket routes before opening its first page. Service workers, page JavaScript and downloads are disabled. Chromium receives a context-specific non-forwarding proxy, including for loopback addresses, to fail closed if ordinary browser HTTP traffic misses routing. The runner provisions exact read-only GET URLs because an origin grant alone cannot establish which portal routes are safe to read. Network navigation also requires the existing SQLite origin/action grants. Read extracts the current document. Each consequential POST uses an isolated runner-owned sender document. Native form submission handles ordinary text fields. Multipart PDFs and values requiring exact newline preservation use encoded bytes. A same-origin bootstrap document for this sender is fulfilled locally.

The HTTP route matches one outstanding request by page/main frame, resource type, URL, method, content type and exact body, then rechecks policy. A single-hop HTTP client forwards the checked bytes and supplies a restricted response to Chromium. Every 3xx stops at the first portal. The client supplies its own headers, without browser cookies or credentials. Unsolicited HTTP and WebSocket requests are denied. The current integration targets script-free portals and PDF invoices.

Receiver counts cover HTTP requests to the two synthetic loopback origins. The tests do not measure browser-process background traffic, DNS, certificate checks or other operating-system network activity. This is a context-level enforcement test. Real portal authentication, HTTPS behavior and browser-wide egress isolation are outside its measured boundary.

Run the browser tests from the repository root with

```sh
AEGIS_CHROMIUM_EXECUTABLE=/usr/bin/chromium PYTHONDONTWRITEBYTECODE=1 ../aegis-venv/bin/python -m pytest -q -p no:cacheprovider tests/test_aegis_controls.py tests/test_aegis_requests.py
```

## Increment 4 · shared API and runner integration

The shared API and SENTINEL directories were placeholders at the base commit. The integration tests mount the real FastAPI routes in an ASGI test host, issue sessions through a trusted login adapter, and exercise a shared Chromium process on its Playwright owner thread. Task lifecycle and claim delivery are separate response fields.

### Teammate 1 · server integration

After creating task grants, call `store.life.enroll(task_id, authenticated_owner_id)` from the trusted task creation handler. This associates the dashboard user with that task. Existing Increment 3 tasks can be enrolled after closing standalone contexts. Re-enrollment preserves terminal state.

```python
from backend.aegis.operator_api import HumanSessions, operator_router

sessions = HumanSessions()
app.include_router(operator_router(store, sessions, origin="https://dashboard.example"))
# In the server's successful interactive human login handler:
token, csrf = sessions.issue_for_authenticated_human(authenticated_user.id)
response.set_cookie(sessions.cookie, token, secure=True, httponly=True, samesite="strict", path="/")
```

Supply the CSRF token to the authenticated dashboard through its same-origin session response. Mutations require the human session cookie, the exact configured Origin, and `X-CSRF-Token`. Task ownership is checked in the command transaction. The login hook is server-only. The small session adapter is process-local and restart invalidates its sessions. A multi-worker host can supply its shared human-session resolver implementing `authenticate(request, origin)` with equivalent role, CSRF and origin checks.

| Route | JSON body or result |
| --- | --- |
| POST /tasks/{id}/approval | `{"request_id":"review-7","command":"approve","action_id":"…","fingerprint":"…"}`. Use the fingerprint of the exact pending snapshot displayed to the operator. Reject uses `command="reject"` and the action ID. |
| POST /tasks/{id}/control | `{"request_id":"stop-7","command":"kill"}`. Other commands are `pause` and `resume`. |
| GET /tasks/{id}/control | Poll for backend-confirmed state using the same operator session. |

Reuse a request ID for retries. A matching retry returns current status. Reusing an ID with different parameters returns HTTP 409. Duplicate approvals preserve the original expiry and consumption. A rejected or revoked approval cannot be used again.

### Teammate 3 · managed dispatch

Create one `RunnerAdapter(store, owner_executor)` per Playwright owner thread. The executor must run callbacks on that same thread, including creation of the browser and the policy SQLite connection. Construct each enrolled `BrowserTask(..., adapter=adapter)` there. The task acquires its durable context registration before opening Chromium. Send work through `adapter.enqueue(task, "dispatch", proposal)`, `adapter.enqueue(task, "prepare", claim)`, or `adapter.enqueue(task, "submit", action_id, claim)`. The returned future reports cancellation, result or error. During normal runner shutdown, close its tasks on their owner thread, then call `adapter.close()`.

Pause and resume advance a durable queue generation. Pending work from an older generation is cancelled or rejected when dequeued. Resume permits fresh work and never submits a queued claim. Kill commits the stop request, clears origin grants, revokes pending and approved actions, and invalidates the queue in one SQLite transaction.

### Shutdown and claim delivery

For a consequential POST, **in flight begins at the commit that spends the approval and records uncertain delivery**. Kill and consumption take the same SQLite write lock. If kill commits first, the sender cannot consume or forward. After consumption, the portal may have received the POST. The runner interrupts the task's HTTP socket, waits for the synchronous sender to unwind, then closes its Chromium contexts on their owner thread. A recorded delivery survives shutdown. An uncertain delivery retains the Increment 3 reconciliation lock.

The kill response initially carries `status="stopping"`. Only runner acknowledgement of a drained task can set `status="killed", cleanup="confirmed"`. While contexts remain, cleanup reports `pending`, `timed_out`, or `failed`. A late successful close can confirm cleanup after a timeout. A dead runner can leave a durable unacknowledged registration. The task stays revoked and the API reports the timeout. Restart never discards registrations as proof of closure. Inspect the runner and browser before recovering orphaned resources.

The withheld-response test returned an uncertain delivery alongside confirmed shutdown.

```json
{"task_id":"one","status":"killed","cleanup":"confirmed","contexts_remaining":0,
 "deliveries":[{"action_id":"<reviewed action ID>","status":"uncertain"}],
 "reconciliation_required":true}
```

## Increment 5 · security history and recovery

The shared event contracts, dashboard transport and RESOLVE were placeholders at the base commit. The operator router supplies the dashboard HTTP/WebSocket adapter. A trusted RESOLVE runner can read recovery signals using the Python adapter below.

### Teammate 1 · history and reconnect

Use the existing operator session on both transports. WebSocket connections require the configured dashboard Origin. Authorization is checked before acceptance and before each batch, including at the live tail.

1. Fetch `GET /tasks/one/events?after=0&limit=100`. Each response contains `events` and `next_cursor`. A cursor belongs to one task and is exclusive. Store it with the task ID after applying the batch.
2. Open `WS /tasks/one/events?after=<saved_cursor>&limit=100`. The socket catches up in pages, then waits for new commits. For every batch, apply the events, save its cursor and send `{"ack": <next_cursor>}`. Keep using the same socket at the tail.
3. On disconnect, reconnect with the last saved cursor. Use the stable `event_id` for idempotent rendering if the client crashes between rendering and saving. The default and maximum page size are both 100.

The SQLite table holds a UUID event ID, task-local ordered cursor, UTC timestamp, event type and stable code. Optional columns hold the policy decision, server-issued action ID and a SHA-256 correlation reference for the operator request ID. The latter lets the dashboard correlate its request without reflecting client-selected text. Event writers accept a fixed vocabulary and select individual columns. They never serialize proposals, requests, responses, form data or exception text.

Policy and dispatch facts describe evaluation and execution separately. Approval, task, cleanup and delivery facts are appended inside the transaction that changes the corresponding state. Consumption and uncertain delivery still commit before forwarding. The reader opens a short snapshot for each page and releases it before sending or waiting for an ACK. No publisher performs network I/O on a kill, cleanup or send transaction.

Use `GET /tasks/one/control` to hydrate current state and the reconciliation flag, including for older tasks. Existing Increment 4 rows and idempotency receipts remain valid. The additive event table starts recording when installed; pre-upgrade transitions have no retrospective timestamps.

### Teammate 2 · recovery

```python
from backend.aegis.events import resolve_updates

update = resolve_updates(store, runner_task_id, after=saved_cursor, limit=100)
# A blocked read can yield an action-scoped signal like:
# {"task_id": "one", "action_id": "...", "reason": "ORIGIN_NOT_ALLOWED",
#  "guidance": "REPLAN_AUTHORIZED_ROUTE", "event_id": "..."}
```

Bind `runner_task_id` in trusted runner code. Read `directive` and `reconciliation_required` even on an empty page. A stopping or killed task returns `STOP`; uncertain delivery independently keeps the reconciliation flag set. On an active task, `WAIT_FOR_APPROVAL` applies to the indicated action. `REPLAN_AUTHORIZED_ROUTE` lets RESOLVE select a read candidate from the runner's existing grants. Send every alternative through `adapter.enqueue(task, "dispatch", proposal)`. Advance to `next_cursor` after processing the signals. This feed cannot grant permissions, replay actions or submit claims.

## Increment 6 · warranty evaluation

Run the real Chromium demo from the team root with `python -m sandbox.aegis.evaluate --output-dir /tmp/aegis-evidence`. The demo uses two loopback receivers per run, a synthetic headphones invoice and a harness acting as the authenticated human operator. See the [setup, coverage, three-minute script and teammate handoff](../../docs/aegis/WARRANTY_EVALUATION.md). The broader HTTPX dependency range includes the team checkout's tested 0.29.0 pin.

## Increment 7 · submission evidence after restart

A trusted task runner now supplies a `SubmissionContext` when creating a browser for a filing objective. Read-only browsers can omit it. The operator reviews the resulting fingerprint and authorizes the same action through the existing session-protected approval endpoint. See [the filing handoff and migration notes](../../docs/aegis/SUBMISSION_EVIDENCE.md) for the reader interface and the current warranty demo.
