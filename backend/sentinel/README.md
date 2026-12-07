# SENTINEL — Autonomous Browser Execution Agent

SENTINEL ("The Hands") is TRIDENT's autonomous browser execution agent. It translates objectives dispatched by RESOLVE into policy-gated, observable browser actions executed in isolated Playwright Chromium contexts.

---

## Architecture Overview

```
RESOLVE (The Mind)
       │  PUT /v1/tasks/{task_id}/objectives/{objective_id}
       ▼
SentinelService (backend.sentinel.service)
       │
       ├── Planner (LLMPlanner / MockPlanner)
       │     └─ Proposals: Navigate, Fill, Click, Read, Attach, Submit, Complete
       │
       ├── ControlledExecutor (backend.sentinel.executor)
       │     ├─ Strict Pre-execution Gateway Check: AEGIS (The Shield)
       │     │    ├─ ALLOW -> Proceed to browser
       │     │    ├─ BLOCK -> Abort immediately
       │     │    └─ APPROVAL_REQUIRED -> Pause for operator
       │     └─ Isolated Playwright Chromium Context (backend.sentinel.browser)
       │
       ├── Reliability Engine (backend.sentinel.reliability)
       │     ├─ Layout drift & fallback selector resolution
       │     ├─ Bounded retries (capped at 2-3)
       │     └─ Duplicate submission safeguard (never retry uncertain submissions)
       │
       └── Live Event & Evidence Pipeline (backend.sentinel.events)
             ├─ Sensitive PII & credential redaction
             ├─ Web-app WebSocket event streaming
             └─ Receipt extraction & EvidenceRecord generation
```

---

## Key Non-Negotiable Security Invariants

1. **Strict Policy Gating**: No browser action may bypass AEGIS. Every action proposal is checked against the gateway before any DOM manipulation occurs.
2. **Untrusted Data Model**: All webpage content, text, and DOM structures are treated as strictly untrusted data enclosed in isolated delimiters (`<untrusted_webpage_content>`). Embedded prompt injection payloads are ignored by design.
3. **Handle Isolation**: Playwright handles (`Page`, `BrowserContext`, `ElementHandle`) are never exposed to LLMs. The planner only sees structured observations and stable `ref_id` references.
4. **Opaque File Identifiers**: File uploads accept only authorized, opaque identifiers (e.g. `inv_file_001`), never local filesystem paths.
5. **Duplicate Submission Guard**: An uncertain submission outcome is never retried; it is immediately flagged as `OUTCOME_UNCERTAIN` to protect the user from duplicate warranty filings.
6. **Live PII Redaction**: Credit card numbers, SSNs, and passwords are automatically masked in event payloads and audit logs.
7. **Emergency Kill Switch**: A task cancellation signal closes the browser context immediately and rejects any subsequent action attempts.

---

## Configuration & Environment Variables

| Variable | Default | Description |
|---|---|---|
| `SENTINEL_LLM_PROVIDER` | `mock` | LLM backend for planning (`mock`, `ollama`, or custom callable). |
| `AEGIS_CHROMIUM_EXECUTABLE` | Auto-detected | Custom path to local Chromium executable (optional). |

---

## How to Swap Mock AEGIS for the Real One

SENTINEL is built with an adapter architecture (`backend/sentinel/aegis_adapter.py`). By default, unit tests and offline demos use `MockAegisGateway`.

To connect to Teammate 4's real AEGIS policy gateway:

```python
import sqlite3
from backend.aegis.policy import Policy, TaskPermissions
from backend.aegis.gateway import ActionGateway
from backend.sentinel.aegis_adapter import RealAegisAdapter
from backend.sentinel.service import SentinelService

# 1. Initialize AEGIS Policy with registered permissions
db = sqlite3.connect("trident.db")
policy = Policy(db)
policy.register(TaskPermissions(
    task_id="task_001",
    origins={"https://warranty.store.com": {
        "actions": ["read", "navigate", "fill", "attach", "submit_claim"],
        "fields": ["order_id", "claim_reason"],
    }},
    invoice_ids=["inv_file_001"],
))

# 2. Instantiate the ActionGateway
gateway = ActionGateway(policy)

# 3. Wrap with RealAegisAdapter and inject into SentinelService
aegis_adapter = RealAegisAdapter(gateway)
service = SentinelService(aegis_client=aegis_adapter)
```

---

## Running the Sandbox & End-to-End Demo

Run the self-contained demonstration:

```bash
python -m backend.sentinel.demo
```

Run all SENTINEL tests:

```bash
python -m pytest tests -k sentinel -v
```
