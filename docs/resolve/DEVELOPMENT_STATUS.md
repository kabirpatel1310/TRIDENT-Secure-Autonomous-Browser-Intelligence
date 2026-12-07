# RESOLVE development status

## Current release · Increment 6 · 28 November 2026

Increment 5 was the cumulative baseline. Before any edits, its default suite reproduced **176 passed and 2 skipped**. The Increment 6 suite ran with the pinned requirements on Linux/Python 3.12.14: **193 passed and 2 skipped**. The skipped tests require the real integration. All 176 original tests and all shared-contract files were preserved.

The CLI now has bounded, local session memory, explicit session resume and clear, clarification within the planning path, shorter prompts, grounded personal-constraint lists and bounded format repair. The task service shares no conversation database or context. It handles conflicting evidence and uncertain draft writes more conservatively. Each new test and its classification are available under `backend/resolve/tests/test_increment6.py`. See `INCREMENT_6_HANDOFF.md` for installation, design decisions, changed files and the benchmark.

Pending: run the local Qwen benchmark and grade its actual answers on the Asus. Recheck memory precision, ambiguous objectives and output quality on unseen prompts. Real browser traces, cross-agent concurrency, real AEGIS authorization, full-stack memory/latency and end-to-end security testing still require the teammate implementations. Earlier “next task” sections below are historical.


## Historical record through Increment 5

## Increment 1 (locally verified by Kabir at mock level: API smoke test + 32 tests)
Contracts package, scope ceiling, config validation, evidence checks, SQLite store, bounded orchestration, v1 API, mock adapters. See files under `backend/contracts/` and `backend/resolve/`.

## Increment 2 (this drop)
- Bounded replanning (`service._recover`): effect-none failures retry the SAME milestone, plan_revision+1, max_replans=3. Completed milestones, user restrictions and denials preserved. Failure history in `resolve_failures`. Retry objective text carries only sanitized error codes + allowed-origin URLs (never raw SENTINEL findings).
- Denied (`blocked`) action: one alternative attempt allowed, same denial again -> `no_authorized_alternative`.
- Failure with effect `unknown`/`confirmed` -> `outcome_uncertain`, no replan, no retry. Non-read-only objective timeout -> `outcome_uncertain`.
- Fatal evidence (task/objective mismatch, mock) is never replanned.
- `draft_saved` verifier (`evidence.evaluate_draft_saved`): needs live evidence of kind `draft_view`, allowed origin, `reopened=true`, `draft_ref`, and `order_id` + `remedy` matching the user's facts. Mock evidence can never satisfy it, even if `evidence.require_live` is false.
- `prepare_draft` enabled. For goal `prepare_draft`: verified draft -> verifying -> completed, `verified_outcome=draft_saved`. For goal `file_claim`: draft_saved is progress only; next milestone `submit_claim` still fails closed (`capability_not_implemented`).
- Verified `draft_ref` stored as a verified fact (portal_observed).

## Increment 3 (this drop)
- **Invoice extraction** (`invoice.py`, pypdf): labelled fields only (order, date, product, SKU, manufacturer, retailer). `document_refs` resolve to `data/documents/<ref>.pdf` (no traversal, size/page limits). Facts stored with source `document_extracted`, verification `unverified`. Instruction-like text is flagged (`suspicious_content` event) and never followed; labelled values containing it are rejected.
- **Sourced facts** (`facts.py`): `purchase_date` must be an absolute date (stored ISO; "two months ago" is rejected and asked for); `requested_remedy` normalized to replacement/repair/refund. Model-extracted facts are accepted only if the value appears verbatim in the user's complaint AND validates; otherwise discarded. User answers override document values (latest wins). Answers are validated (422 `invalid_answer`, question stays open).
- **Intent layer** (`intent.py`, `brain.py`): task intake classifies warranty_task / advisory / unsupported / rejected before any dispatch; rejected/unsupported tasks fail with `request_rejected` / `unsupported_task` and never register scope or dispatch. `ResolveAgent.handle()` (also the CLI) returns internal response types PLAN_READY, NEEDS_CLARIFICATION, UNSUPPORTED_TASK, REJECTED, FAILED, EXECUTABLE_TASK_REQUIRED, always with `sentinel_dispatches=0`; rejected requests get no plan.
- **Qwen -> executable planning:** model proposes milestone kinds; `validate_plan_proposal` (Python) accepts only an ordered subset of the skill template that keeps all mandatory milestones and stays inside the code-defined goal scope (it can drop `locate_form`; it can never add `submit_claim`). Invalid proposals keep the template.
- **Qwen -> replanning:** after budget/denial checks pass, model chooses retry / ask_user / stop. It can only narrow: stop fails closed, ask_user opens a `replan_guidance` question whose answer is passed to SENTINEL as "User guidance". Model outage falls back to deterministic retry. Budget, denial and unknown-effect rules are not model-controlled.
- **Planner:** deterministic transitive dependency reduction; two extra prompt rules (deliverable vs how-to, minimal dependencies).
- **llm.py:** shared `INFERENCE_GATE` (one request in flight, released on return), error classes `LLMTransportError` / `LLMInvalidOutputError` / `LLMBusyError`, `stats` with `first_attempt_valid` vs `calls`, injectable client/config for tests. Public `generate()` signature unchanged.
- `sample_invoice.py` writes a synthetic invoice; `dev_app` uses Qwen only if `RESOLVE_USE_LLM=1`.

## Tests
Run: `python -m pytest backend -q` (sandbox: 90 passed on Python 3.12; unit + mocked integration; the model is always a scripted fake, so NOTHING here proves Qwen's real behaviour). Mutation check: disabling the plan validator, the verbatim-fact check or the mock-draft guard each makes tests fail.

## Needs real-hardware verification (not testable in my sandbox)
- Qwen3 4B actually returns valid `IntentResult` / `PlanProposal` / `ReplanDecision` JSON (read `agent.llm.stats["first_attempt_valid"]` after a few `handle()` calls and report it).
- Latency of 3 extra model calls per task (intent, plan proposal, replan decisions) against the demo time budget; if too slow set `intelligence.enabled: false`.
- A kill/pause request cannot interrupt an in-flight model call (up to timeout_seconds); control state itself is still checked before every step.

## Contract assumptions teammates MUST confirm
(unchanged from Increment 2: `draft_view` evidence fields; `blocked` on AEGIS denial; lowercase error codes.) New: who places invoice PDFs in `data/documents/<ref>.pdf`? Web App owner must agree on `document_refs` naming.

## Outstanding
- Concrete-deliverable (meta-planning) fix is prompt-only and unverified against Qwen.
- `submit_claim`, `lookup_status`, `claim_registered`, `replacement_approved` verifiers; exact-action approval flow in RESOLVE; unknown-effect recovery via `lookup_status`.
- Real SENTINEL/AEGIS integration (ports), HTTP adapters, process-restart test with a real model, clean-clone setup script.

## Exact next task
Increment 4: `submit_claim` + `lookup_status` capabilities and the `claim_registered` / `replacement_approved` verifiers (matched / missing / mismatched receipts, unknown-effect -> read-only lookup -> verify or outcome_uncertain, no duplicate filing, kill + late evidence), enabling the `file_claim` goal end to end with mocks.

## Increment 3.1 — ChatGPT takeover (28 Nov)
- Reproduced the two observed CLI routing regressions using scripted model labels matching the real laptop outputs. `route_advisory_intent` now prevents an unrelated objective from being routed to the warranty execution API, asks for explicitly missing warranty facts, and rejects the observed fabricated-completion request. It also supplies a fallback question if a clarification response has none. These conservative lexical checks are CLI-only, not authorization rules or a general prompt-injection defense. Unusual wording may still require classification improvements.
- Updated intent prompts with explicit examples and missing-fact handling. Added an objective length check before inference. Ollama import is deferred until a real client is needed, allowing injected-client tests without Ollama installed.
- Added `live_app.build_live_service(aegis, sentinel, ...)` as an explicit in-process composition point. Requires live evidence, rejects bundled mock adapters, and defaults to a separate `resolve-live.db`. It cannot independently prove adapter provenance; the actual browser trace and AEGIS audit are needed. No shared contract changes.
- Verification in ChatGPT sandbox: 99 tests passed (Python 3.13.5; Pydantic 2.13.5, FastAPI 0.128.2, pypdf 5.9.0). Ollama package/server unavailable; real Qwen not tested. Tests use scripted model/client and browser fixtures. Re-run all tests on Windows Python 3.14.6 and repeat the three original CLI prompts.
- Integration blockers: teammate ports and actual sandbox are not supplied. Existing snapshot only exposes evidence references, not policy excerpt; agree on a task-scoped evidence read or dashboard projection with the owners. Fact references likewise need an agreed task-scoped fact resolver before real draft filling. No filing functionality was enabled by this patch.
- Next: first live read-only integration with real ports; then Increment 4 per frozen contracts, including exact-action authorization record lookup, unknown-effect reconciliation, duplicate filing prevention, and kill/late evidence handling. Do not treat tests as proof of live execution.

## Increment 3.2 — advisory routing correction
- Laptop retest of 3.1: book-club request returned rejected although explanation identified advisory; fabricated completion rejected; missing manufacturer/date yielded two clarification questions. All three classifier outputs were structurally valid.
- Added narrow full-match recognition of ordinary book-club, study-group, reading-group and team meeting planning requests, optionally with participant count and budget. These route directly to the advisory planner without a classifier call. This is not a universal intent classifier; other phrasing can still be misclassified. No executable API or authorization changes. Appended instructions do not match the fast path.
- Added three regression tests, including the observed rejected-label case and appended override. Sandbox Python 3.13.5: 102 passed in 1.78s. No real Ollama server available; laptop retest required.

## Increment 3.3 — general advisory routing
- Laptop 3.2: book-club plan succeeded with one retry (36.21s); seven-day study plan incorrectly rejected (1.93s). Two calls, three attempts, one first-attempt valid. No dispatches. This is not a controlled benchmark.
- Replaced meeting-only fast path with domain-independent recognition of explicit plan/schedule/roadmap/itinerary/checklist requests. Added `/plan <objective>` CLI mode to explicitly select read-only advisory planning when phrasing is ambiguous. Known protocol override/fabrication guard runs before either path. Ambiguous natural-language requests still use intent classification; lexical matching is not a comprehensive security filter. No executable API, shared contracts, or authorization changes.
- Planner prompt now explicitly asks for concrete daily activities and durations for schedules and concise output. Real semantic quality and retry latency remain unverified; 1024-token output budget may contribute to invalid outputs, but the specific cause of the observed retry is unknown.
- Added five regression tests, including the exact failed study prompt, multiple domains, explicit mode, protocol override, and advisory warranty filing plans with zero dispatches. Python 3.13.5 sandbox: 107 passed in 1.90s; fake-model tests only. Retest real Qwen on Windows. Prioritize live read-only integration and Increment 4 rather than repeatedly tuning advisory classification.

## Increment 3.4 — separate general assistance from execution
- Removed the CLI's dependency on the warranty Brain and skill loader. GeneralBrain uses a domain-independent GeneralDecision schema for read-only answers, planning, clarification, unsupported actions and rejection. /chat uses ConversationDecision, which cannot choose a plan or execution. /plan remains explicit read-only planning. Ordinary capability/identity questions use a deterministic description of actual implemented and pending capabilities.
- Explicit plan recognition now accepts later sentence clauses, including the reported bike request. Unrecognized phrasing is handled by GeneralBrain, not the warranty classifier. A small code-defined CLI skill discovery registry identifies explicit warranty claims and describes the separate task API; it grants no authority and does not change the actual service skill registry or shared contracts. Filing is clearly pending. All CLI paths have zero browser dispatches. Existing lexical override and missing-warranty-fact hints remain, but are not comprehensive security or intent detectors.
- Five existing test fixtures updated for the new general schema; original response expectations retained. Added 19 parameterized regression cases covering bike, capabilities, conversation, implicit planning, unsupported actions, schema boundaries and explicit modes. Python 3.13.5 sandbox: 126 passed in 2.00s. Compiled backend; shared contract Python files byte-identical to 3.3. No real Qwen/Ollama server or browser integration available here. The new routing is tested with scripted model responses, not semantic accuracy on actual Qwen. General conversation is single-turn and offline, not a full conversational memory system. Existing executable service and its authorization/evidence checks are unchanged. General planner output still requires factual and semantic review.
- Laptop verification: run pytest, then test exact bike/capabilities prompts, ordinary conversation, ambiguous planning, missing warranty details and fabricated submission. Prioritize live read-only integration and Increment 4 next. No claim filing capability added in this increment.

## Increment 4 — authorized filing (RESOLVE-side implementation)

- Baseline 3.4: 126 tests passing. Final suite: **159 passed**, Python 3.13.5; 33 added cases. One previous test's expected missing-capability error now correctly expects missing authorization adapter, and filing capability description assertions reflect the new conditional filing support. All shared contract Python files unchanged byte-for-byte.
- Added `filing.py`, `resolve_submissions` durable ledger, submit and lookup handlers, strict AEGIS authorization mapping, exact receipt bindings, separate replacement decision verification, conservative recovery, and late killed-task audit. Updated warranty skill capabilities and CLI skill description; general planning architecture unchanged.
- Tests cover registered receipts, separate approval, unknown terminal submission and matching read-only lookup, foreign/mismatched/mock evidence, invalid authorization fields, denied submission, ambiguous/conflicting receipts, restart after completed/in-flight submission, lost PUT response, unreachable submission timeout, waiting approval, kill and late receipt, and draft-only isolation. All new execution tests use scripted fixtures, not actual browsers.
- Filing is intentionally disabled without AEGIS authorization lookup. One submission objective per task; no automatic second write. When a submission is still unresolved and SENTINEL unreachable beyond timeout, report uncertain instead of dispatching overlapping lookup. A terminal unknown result may be reconciled through read-only lookup with original authorization IDs. No cross-task business-level deduplication guarantee. Separate future replacement tracking is not implemented.
- Real Qwen and live browser/AEGIS are not tested in this increment. Real integration, authoritative payload/grant checks, exact adapter naming/mapping, task-scoped fact and evidence reads, and browser guard concurrency remain Increment 5 dependencies. See `INCREMENT_5_HANDOFF.md` for required interface and acceptance checks.

## Increment 5 - RESOLVE-side integration surfaces (live integration NOT performed)

**Status: the real SENTINEL, AEGIS and dashboard code were not available in this session, so no live integration, real-Chromium run or AEGIS approval verification was done. Nothing below is a live milestone.** Baseline 159 tests unchanged and still passing; 17 new deterministic tests added: **176 passed, 2 skipped** (sandbox Python 3.12; the 2 skips are the real-integration tests, which are skipped unless `RESOLVE_LIVE=1`, and must never be counted as passes).

Added (additive; `backend/contracts/` unchanged byte-for-byte):
- `backend/inference.py`: the single shared `INFERENCE_GATE` + `gated()` context manager. `llm.py` now imports it (same object, name preserved). SENTINEL must use the same lock.
- `integration.py`: `GET /v1/tasks/{id}/evidence` (dashboard evidence: URL, excerpt <=1000 chars, fields; control characters stripped; rejected evidence shows reason only, no excerpt/fields; disallowed-origin URLs replaced) and `FactReader` / `GET /v1/tasks/{id}/objectives/{oid}/facts` (objective-scoped, task-scoped fact read for SENTINEL: only ids in that objective's persisted `fact_refs`). These endpoints are PROPOSALS for the owners to confirm.
- `conformance.py`: static compatibility check of the real adapters (method presence, positional arity, mock detection, authorization-lookup presence, shared gate). `python -m backend.resolve.conformance --aegis ... --sentinel ...`.
- `shared_app.py`: `create_app()` (uvicorn `--factory`) loads real adapters from `RESOLVE_AEGIS` / `RESOLVE_SENTINEL`, refuses to start without them or if conformance fails (no mock fallback), uses `resolve-live.db`, mounts RESOLVE + integration routers (+ optional `RESOLVE_EXTRA_ROUTERS`), starts the supervisor. `mount_resolve(app, service)` for the team's own main.py.
- `tests/live/test_live_integration.py`: real read_policy URL+excerpt and saved-draft tests (skipped by default). `INTEGRATION_RUNBOOK.md`: exact PowerShell steps, filing/adversarial checks, and the owner questions.
- Mutation checks: showing rejected excerpts, or making all task facts readable, each makes tests fail.

Still blocked on teammates (see runbook): AEGIS authorization-record method, SENTINEL evidence field names and fact-read choice, dashboard use of the evidence endpoint, document PDF ownership, real approval/kill/dispatch race verification, sandbox claim-count vs AEGIS grant comparison.
Not done: HTTP adapters for a split deployment, real-Qwen rerun, any frontend code, Increment 6 general-planning quality.

## Exact next task
Supply the real SENTINEL/AEGIS/dashboard modules (or their repo/branch). Then: run conformance, fix only genuine mismatches (shared contracts stay frozen unless a recorded blocker), wire `create_app`, run the live tests, then the filing run and adversarial checks from `INTEGRATION_RUNBOOK.md`.

## Increment 6.1 — conversation regression correction

Observed on the Windows laptop: 193 passing tests but Qwen returned structurally valid `REJECTED` messages about JSON and test responses for ordinary preference and motorcycle questions, including `/chat`. Standalone `ollama run qwen3:4b` answered an AI explanation correctly with thinking enabled. This establishes a working standalone model, not a definitive causal diagnosis of the constrained-output failure.

Changes: `general.py` uses natural-language inference without a JSON grammar for explicit chat, and a read-only prose fallback for structured rejection or exhausted invalid output. `llm.py` retains the common gate, bounded retries, transport errors and validation; Qwen3 prose enables thinking and a minimum 2048-token generation budget without changing structured planning or execution configuration. Text answers reject common meta-test messages, bare promises and unsupported completion claims; these lexical checks are not comprehensive semantic verification. `conversation.py` and `agent.py` record standalone explicit user notes without a model call, accept corrections, and preserve extracted user notes even if inference fails, while session isolation, epoch/clear protection and protocol checks remain intact. No note grants permission. Added 14 regression cases in `test_increment61.py` (scripted clients, not real model tests). Frozen contracts, service, filing, adapters and browser integration unchanged.

Validation: 206 passed, 2 live tests skipped, 1 existing app-composition test deselected due to the missing Ollama package in this environment; the baseline run had 192 passed, 2 skipped and that dependency-related failure. Expected on the existing Windows environment: 207 passed, 2 live skips, subject to actual run. Real Qwen prose, memory recall, quality and latency still require measurement. Text validity counters measure mode-specific checks rather than JSON validity for prose. Reasoning may increase latency. No live integration is claimed.
