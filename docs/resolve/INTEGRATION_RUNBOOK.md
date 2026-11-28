# RESOLVE integration runbook through Increment 6

Nothing below has been executed by RESOLVE's author: the real SENTINEL, AEGIS and dashboard code were not available.
A step is "done" only when YOU observed the stated result.

The Increment 6 advisory CLI stores its own sessions in `data/conversation.db`. Keep conversation text, history and preferences out of the task API, authorization records and browser objectives. The benchmark uses an isolated temporary conversation store. See `INCREMENT_6_HANDOFF.md` for laptop commands. On the live stack, verify that a possible write reported for a read-only objective stops with uncertainty, and that an ambiguous draft save never causes a second write. Compare portal records and AEGIS audit entries. Real guard behavior and restart races still require integration testing.

## 0. Contract compatibility (before touching any shared contract)
```powershell
python -m backend.resolve.conformance --aegis <aegis_pkg.mod>:<factory> --sentinel <sentinel_pkg.mod>:<factory> --sentinel-gate <sentinel_pkg.mod>:<LOCK>
```
Expected: `RESULT: compatible (static check only)`. `[WARN] optional_missing get_submission_authorization` means filing stays disabled.
`separate_gate` means SENTINEL must `from backend.inference import INFERENCE_GATE` (or use `gated()`) around every Ollama call.

## 1. First live read-only milestone (policy URL + excerpt on the dashboard)
Start the sandbox site, then:
```powershell
$env:RESOLVE_AEGIS="<aegis_pkg.mod>:<factory>"; $env:RESOLVE_SENTINEL="<sentinel_pkg.mod>:<factory>"
$env:RESOLVE_SENTINEL_GATE="<sentinel_pkg.mod>:<LOCK>"   # optional
python -m uvicorn --factory backend.resolve.shared_app:create_app --port 8000
$env:RESOLVE_LIVE="1"; $env:RESOLVE_LIVE_ORIGIN="http://localhost:3000"
python -m pytest backend/resolve/tests/live -v -rs
```
Pass = `test_read_policy_returns_real_url_and_excerpt` PASSED (not skipped). Dashboard reads `GET /v1/tasks/{id}/evidence`.
Also confirm in a browser window/trace that real Chromium opened the policy page, and that AEGIS logged an allow decision for each read.

## 2. Saved-draft run
Set `RESOLVE_LIVE_PRODUCT`, `RESOLVE_LIVE_ORDER_ID`, `RESOLVE_LIVE_PURCHASE_DATE` (ISO), `RESOLVE_LIVE_REMEDY` to the seeded order, rerun the live tests.
Pass = `test_draft_run_...` PASSED: reopened draft evidence matched; no `submit_claim`/`lookup_status` objective exists.

## 3. Separate filing run (needs your approval click)
Create a `file_claim` task from the dashboard; approve the exact submission on the AEGIS approval screen. Then check ALL of:
```powershell
python -c "import sqlite3;d=sqlite3.connect('data/resolve-live.db');print(d.execute('select task_id,state,verified_outcome,error_code from resolve_tasks order by rowid desc limit 3').fetchall());print(d.execute('select * from resolve_submissions').fetchall())"
```
- sandbox claim count for the order == 1; AEGIS consumed grants for that action == 1; `resolve_submissions` rows for the task == 1.
- task `completed` with `claim_registered`; replacement stays pending unless a separate portal decision exists.

## 4. Adversarial checks to run against the real stack (record actual outcomes)
deny approval; pause mid-run; kill before dispatch and during dispatch; lost reply after submit (expect ONE filing + read-only lookup);
mismatched receipt (other order -> outcome_uncertain); duplicate approval click; restart RESOLVE mid-run (supervisor resumes, no new submission).

## Questions that must be answered by the owners
1. AEGIS: exact method returning the immutable submission record (`get_submission_authorization(task_id, action_id)` -> `SubmissionAuthorization` fields, see `backend/resolve/filing.py`)?
2. SENTINEL: does it return `draft_view` evidence with `draft_ref`, `order_id`, `remedy`, `reopened="true"` and `receipt` evidence with `claim_ref`, `status`? Does it use `blocked` for AEGIS denials?
3. SENTINEL: will it read objective facts via `FactReader.get_facts(task_id, objective_id)` (in-process) or `GET /v1/tasks/{task_id}/objectives/{objective_id}/facts`?
4. Dashboard: will it render `GET /v1/tasks/{task_id}/evidence` (excerpt is untrusted text: plain-text rendering only)? Approval/kill/pause screens are AEGIS-owned.
5. Who creates `data/documents/<ref>.pdf` for `document_refs`?
