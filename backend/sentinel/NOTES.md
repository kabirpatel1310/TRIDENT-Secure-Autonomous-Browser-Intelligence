# SENTINEL — Team Integration Notes & Open Alignment Items

This document tracks technical decisions, integration interfaces, and open questions across modules for team alignment.

---

## 1. Interface Conformance

### With RESOLVE (Teammate 2)
- Implements `SentinelPort` Protocol from `backend/contracts/ports.py`:
  - `put_objective(task_id: str, objective_id: str, request: ObjectiveRequest) -> ObjectiveResult`
  - `get_objective(task_id: str, objective_id: str) -> ObjectiveResult`
- Idempotency: `put_objective` caches results per `(task_id, objective_id)`. Re-submitting the same request returns the existing terminal or pending result without re-executing.
- Fact & File Scoping: Facts are received in `ObjectiveRequest.fact_refs` and matched against `FactReader`. SENTINEL only reads authorized facts for the given objective.
- Outcome Reporting: Succeeded outcomes return `ObjectiveStatus.SUCCEEDED`, accompanied by an `EvidenceRecord` of kind `RECEIPT` or `PAGE_EXCERPT`.

### With AEGIS (Teammate 4)
- Adapter implemented in `backend/sentinel/aegis_adapter.py`:
  - `RealAegisAdapter` translates SENTINEL `Action` instances into AEGIS `ActionProposal` / `ControlClick` models and invokes `ActionGateway.dispatch(context, proposal)`.
  - On `APPROVAL_REQUIRED`, SENTINEL pauses execution, stores pending state, and returns `ObjectiveStatus.WAITING_APPROVAL` with the server-issued `approval_id`.
  - When approval is granted via `Operator(store).approve(...)`, SENTINEL can resume the exact gated action.

### With Web App (Teammate 1)
- Events emitted conform to `web-app/src/lib/types.ts`:
  - `BrowserFrameEvent`: Sanitized screenshot, current URL, page title.
  - `ActionLogEvent`: Action type, target, summary, decision, outcome.
  - Automatic redaction of sensitive credentials, card numbers, and SSNs.

---

## 2. Questions for Team Alignment

1. **Screenshot Storage Path**:
   - Web App uses `data/screenshots/` while SENTINEL defaults to `data/screenshots/`. Confirm whether this should be a shared volume or SQLite blob storage when deploying in production.
2. **Approval Callback / Polling**:
   - Currently, RESOLVE or Web App receives `ObjectiveStatus.WAITING_APPROVAL` with an `approval_id`. Once the user approves on the dashboard, should RESOLVE re-invoke `put_objective` with an approval token, or will Web App trigger a resume hook? Both patterns are supported.
3. **Execution Mode**:
   - `ExecutionMode.LIVE` vs `ExecutionMode.MOCK` is supported in all evidence records. When running offline in CI without Chromium binaries, `ExecutionMode.MOCK` can be passed to use synthetic observations.
