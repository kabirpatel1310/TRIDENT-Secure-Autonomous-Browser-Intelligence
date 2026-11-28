# RESOLVE Increment 6 handoff

This is a cumulative release built from the supplied Increment 5 ZIP. Extract it into an empty folder next to the existing checkout. You can test it there before merging the changed files on your RESOLVE branch. The ZIP includes the full backend, original tests and dependency pins. It includes no models, local databases, credentials or virtual environment.

## Windows installation and verification

Run these commands in PowerShell. Use a fresh destination for each extraction.

```powershell
$zip = Join-Path $env:USERPROFILE 'Downloads\resolve-increment-6.zip'
$project = 'C:\Trident-increment-6'
Expand-Archive -LiteralPath $zip -DestinationPath $project
Set-Location $project
py -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -r .\requirements.txt
& $py -m pip check
& $py -m pytest backend -q -rs
& $py -m pytest backend/resolve/tests/test_increment6.py -v
```

If using the handover’s existing environment, set `$py = 'C:\Trident\.venv\Scripts\python.exe'` instead of creating the new environment, then run the checks from the extracted source directory. The package versions are pinned in requirements.txt; the handover's Windows interpreter is Python 3.14.6 and the verification interpreter was 3.12.14.

## Exercise memory and the real model

Start Ollama locally. Verify the installed tag. Run the CLI from the extracted project root.

```powershell
ollama --version
ollama list
& $py -m backend.resolve.agent --session demo
```

For instance, say “My budget is 500 rupees. I prefer indoor activities. Suggest a hobby.” Follow with “Correction: my budget is 200 rupees. Revise the suggestion.” Quit, launch with the same session name, then ask for the budget and preference. Use `/clear` to forget the session or start with a different name to test isolation. The CLI prints the generated session name if you omit one. This is a trusted local CLI. A session name is a lookup key, not multi-user authentication.

```powershell
ollama ps
nvidia-smi
$report = "qwen6-$(Get-Date -Format yyyyMMdd-HHmmss).jsonl"
& $py -m backend.resolve.benchmark $report --repeats 2
& $py -m backend.resolve.benchmark $report --grade
```

The benchmark uses the configured loopback Ollama endpoint and installed Qwen3 4B, a fixed seed, ten turns per repeat and fresh sessions per repeat. It records the digest, sampling parameters, full answer, wall time including retries and gate wait, schema-valid first and final responses per model call, retries and failure classes. A deterministic clarification may need zero model calls and has no schema-validity denominator. Use a fresh report path. Each completed turn is flushed separately. Record Ollama version, whether the model was already loaded, and concurrent browser workload when comparing runs.

Review the saved answers with the case-specific rubrics. Grade semantic correctness, actual deliverable quality, fact/constraint preservation, clarification and memory as pass, fail or N/A. The separate scored JSONL retains ratings and failure notes. A plausible route or valid JSON alone earns no semantic score. The script does not automatically unload the shared model or claim a fresh cold start. No real-model results ship in this release.

## Changed files and design decisions

| File under the project root | Change |
| --- | --- |
| `backend/resolve/conversation.py` | Dedicated local SQLite notebook. Keeps 24 turns and 12 literal user notes per session. Selects recent and lexically relevant turns into a 2,200-character JSON memory payload. Newest explicit keyed correction replaces the old note. A clear during an outstanding inference precludes saving that stale reply. |
| `backend/resolve/agent.py` | Named CLI sessions, clear/resume, follow-up context, structured missing-field questions, delivery of an ambiguity question from the planning path. Programmatic callers opt in with a SessionMemory instance. |
| `backend/resolve/guidance.py`, `general.py`, `planner.py`, `schemas.py` in the same directory | Short advisory instructions use configured agent identity, distinguish user statements, unknowns and suggestions, and request concrete answers. Reject common bare promises and first-person action claims. For short explicit daily schedules, constrain step count. Prefer independent steps and retain transitive reduction. Preserve the user's objective and keep personal constraint/assumption entries only when their wording is sourced. Internal planning can return a clarification in one call. |
| `backend/resolve/intent.py` | Map explicit missing warranty facts to specific field questions. Consult advisory session notes on this path. Eligibility and authority still require the task service. |
| `backend/resolve/llm.py` | Same process-wide inference gate. Bounded retry feedback uses field locations and validation error types. Failed network timeouts and selected permanent HTTP errors return promptly. |
| `backend/resolve/brain.py`, `service.py`, `evidence.py` | Supply bounded prior attempted routes as data to the replan decision. Reject conflicting reopened drafts, duplicate evidence IDs and mixed live/mock read evidence when live evidence is required. A successful read reporting a possible write stops uncertain. An unverified draft with a possible write is never blindly issued again. |
| `backend/resolve/benchmark.py`, `backend/resolve/tests/test_increment6.py` | Reproducible laptop benchmark and independent regression tests using scripted clients, local SQLite and mock adapters. |
| `DEVELOPMENT_STATUS.md`, `INTEGRATION_RUNBOOK.md`, `INCREMENT_6_HANDOFF.md`, `TEST_RESULTS.txt` | Current status, merge and integration notes, commands and observed test results. |

## Evidence and limitations

The unchanged baseline covers invalid scope, missing/mismatched authorization, forged completion requests, hostile invoice data, duplicate filing, restart recovery and late receipts through scripted adapters. The added tests exercise the advisory memory boundary, session isolation, restart and clear, ambiguous planning, evidence conflicts, timeouts, repair and metric accounting. The benchmark harness itself is tested with a scripted Ollama client. No scripted browser record constitutes a live result.

Semantic grounding remains partial. A matching quote can still be misinterpreted in context. Names, credentials, the quality of each scheduled activity, and ungrounded prose in step descriptions need human evaluation. First-person claim and promise checks catch common forms, not every paraphrase. Short daily schedules can still be low quality. Longer schedules retain the existing 12-milestone cap and can group days. One-time ambiguity clarification depends on the model recognizing ambiguity.

Session notes preserve simple explicit statements such as “My budget is …” and “I prefer …”. Other phrasing and corrections rely on bounded recent conversation. Old turns may be evicted. The local unencrypted SQLite database requires normal OS access control. Remembered messages are untrusted user-role data, never an execution input or permission. Prompt injection can still affect advisory text. These controls do not establish real browser safety. Use the existing live runbook when the owner modules arrive.
