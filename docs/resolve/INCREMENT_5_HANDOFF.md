# RESOLVE Increment 4 → Increment 5 handoff

## Baseline and installation

Increment 4 is cumulative over Increment 3.4. Copy the ZIP to the repository root and extract it there. Run `python -m pytest backend -q` with the existing environment. No dependency changes, paid API, model downloads, or shared-contract schema changes are required.

Development verification: Python 3.13.5, 159 tests passing. The 33 new cases use scripted in-process fixtures, including synthetic live-labelled evidence. They do NOT prove real Chromium operation or AEGIS enforcement. The CLI is still general-purpose and read-only. Real Qwen has not been rerun in this increment.

## Required real adapters

Use `backend.resolve.live_app.build_live_service(aegis, sentinel, ...)` and mount the existing dashboard router into the shared FastAPI app. Do not fall back to mocks. Keep the live database separate from mock databases. Start the existing supervisor to resume active tasks and poll late results.

The existing `backend/contracts/` files remain unchanged from 3.4. Implement the existing AegisPort and SentinelPort methods. The new local adapter shape below is a proposed mapping from the frozen AEGIS action-record endpoint; it is not a unilateral change to the team's shared schemas.

### AEGIS: authorization record lookup

Expose `get_submission_authorization(task_id: str, action_id: str)` returning the `SubmissionAuthorization` Pydantic value or an equivalent dict (see `backend/resolve/filing.py`). The value must come from AEGIS's immutable authorization and dispatch records, not SENTINEL findings, the LLM, user text, or a test fixture. For a real consequential action, AEGIS must validate the exact payload, user approval, destination, scope, active objective, expiry, revocation and control state, and atomically consume the grant before dispatch. The adapter maps that durable record into:

- `task_id`, `objective_id`, `action_id`, `decision_id`, `scope_ref` (exact identifiers)
- `operation`: `submit_claim` (business-level adapter operation; map the actual guarded browser action to it only when the record proves this association)
- `destination`: actual approved HTTP(S) destination on an allowed portal
- `payload_digest`: lowercase 64-character SHA-256 hex of the immutable payload
- `order_id`, `draft_ref`, `remedy`: exact values bound to the frozen submission
- `approved`, `consumed`: strict booleans, reflecting genuine approval and grant consumption for this same action
- `execution_mode`: `live` for actual execution only; never label fixtures live in production

RESOLVE checks the record's identity, scope, approved and consumed flags, payload-digest format, allowed destination and factual bindings. AEGIS—not RESOLVE—must prove that the digest matches the actual dispatched payload and that the one-time grant was valid. Do not synthesize this adapter record simply because a portal shows a success banner. If the method is absent, filing is disabled (`authorization_adapter_missing`). Invalid or inaccessible authorization cannot verify a filing. The adapter method name and mapping must be confirmed with AEGIS owner.

### SENTINEL: browser objectives and evidence

- Continue the existing idempotent objective PUT and GET contract. Return the consequential `action_id` and `decision_id` in the submit objective result (including unknown-effect terminal responses). Retain the IDs during progress where known. A read-only lookup cannot substitute its own action ID for the submission's.
- `prepare_draft`: actual reopened draft evidence `kind=draft_view`, fields `draft_ref`, `order_id`, `remedy`, `reopened=true` (string). Form fill alone is not enough.
- `submit_claim`: only the verified saved draft, via the AEGIS guard. Never automatically perform a second filing. Receipt evidence `kind=receipt`, fields `claim_ref`, `status=registered|received`, and at least one matching `order_id` or `draft_ref`. If both are present, both must match. IDs are compared exactly for filing.
- `lookup_status`: read-only reconciliation after terminal uncertain/confirmed submission without a sufficient receipt. Return `effect=none` and matching receipt evidence. Never perform a write during lookup.
- Replacement approval requires a separate observed receipt/decision record with `status=replacement_approved`, the same `claim_ref`, and `decision_ref`; not a generic success banner. The filing verification requires an accompanying registration receipt. Longer-term status tracking after completion is not implemented.
- Every evidence record needs real task/objective identity, allowed origin, unique evidence ID, observation timestamp and genuine live execution mode. Screenshots may support audit but do not replace the required observed fields.
- Coordinate a task-scoped read of fact references with RESOLVE. The current objective carries fact IDs, including draft_ref for filing and lookup. No cross-module direct database write. The exact fact read interface is still an integration dependency.

### Dashboard and control

Preserve frozen v1 task, answer, events, approval and control endpoints. Dashboard should show the saved draft, approval prompt, verified outcome, and actual evidence excerpt/receipt; the existing snapshot exposes evidence refs, so connect a task-scoped evidence read in Increment 5. Approval and kill must remain independent of model inference. The guard must serialize dispatch start versus kill and enforce revocation. No mock success is a live milestone.

## Conservative recovery choices and limitations

- One submission objective per task persisted before delivery; repeated intake with the same request ID remains idempotent. This does not deduplicate independently created tasks/orders across different request IDs. Real portal/AEGIS must enforce relevant action-level idempotency; consider business-level deduplication before live deployment.
- Terminal submission with possible effect and incomplete evidence: a single read-only lookup. No new submission objective is issued, even after an explicit effect-none failure or denial. If lookup cannot verify authorization and receipt, outcome_uncertain.
- If SENTINEL is unreachable or its submission remains nonterminal beyond the timeout, RESOLVE reports outcome_uncertain rather than starting an overlapping objective. It deliberately does not resend a missing submission objective. Integrate the authoritative cancellation/final-status and same-ID recovery guarantees before extending this behavior. Without the original action/decision IDs, a receipt cannot establish authorization.
- Killed task accepts late active-objective results into audit via polling; never starts new browser work. AEGIS owns real cancellation and kill/dispatch race safety. Late audit for other terminal/superseded objectives and cross-process concurrency need more testing.
- Current replacement verifier recognizes a separate decision present alongside the registration receipt; it does not monitor future decisions after task completion.
- Existing general planning quality limitations remain: invented assumptions, ambiguous bike interpretation, occasional meta-plans, and variable latency. Do not regress general routing; address quality in Increment 6.

## Increment 5 priorities

1. Confirm actual teammate interfaces and origin(s); wire AEGIS authorization lookup and SENTINEL fact read. Confirm receipt field names and decision record mapping. Keep the shared contracts frozen unless team agreement and a recorded blocker justify changes.
2. Run the missed first live integration milestone: dashboard complaint → RESOLVE read_policy → guarded real Chromium → actual policy URL and excerpt in dashboard.
3. Complete saved-draft run with reopened matching evidence, then separate approved filing run. Confirm deny, pause, kill, loss of reply, mismatch, and duplicate attempts against the real sandbox. Compare actual sandbox claim counts and AEGIS grant/dispatch records.
4. Verify a single shared inference gate, real user controls, backend/router composition, startup/restart, and redacted audit. Run all tests; add real integration tests. Update DEVELOPMENT_STATUS.md and produce Increment 5 ZIP.
5. Do not describe scripted evidence as live. Do not spend time adding new unrelated execution skills.
