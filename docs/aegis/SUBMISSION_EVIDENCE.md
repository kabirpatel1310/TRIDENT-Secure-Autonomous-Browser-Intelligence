# Read a consumed approval after restart

From the team root, run the Increment 7 warranty evaluation with the existing Python environment and Chromium configuration:

```sh
AEGIS_CHROMIUM_EXECUTABLE=/usr/bin/chromium python -m sandbox.aegis.evaluate --output-dir /tmp/aegis-seven
```

The two restart checks each keep a parent-owned loopback portal running. A child interpreter owns Chromium, the AEGIS runner and the harness-human session. It prepares the review, obtains operator approval, sends the claim and exits. In the kill case, the parent signals the writer only after recording the POST and withholds the response through shutdown. The parent takes the first counter snapshot after the writer exits. A second interpreter opens SQLite read-only, checks the expected identifiers twice and replays the redacted events. The parent takes the second snapshot while the receiver is still listening. The two interpreters share no browser, review object or operator capability.

## Teammate 2 · filing evidence

The server obtains the caller's task from its authenticated runner context. The expected objective, action and decision IDs and scope reference come from the original filing ledger. Keep the fingerprint issued with the review if you need the exact-match query.

```python
from backend.aegis.submissions import SubmissionReader

reader = SubmissionReader(db_path, trusted_runner_task_id)
evidence = reader.verify(task_id=ledger.task_id, action_id=ledger.action_id,
                         objective_id=ledger.objective_id, decision_id=ledger.decision_id,
                         scope_ref=ledger.scope_ref, fingerprint=ledger.review_fingerprint)
# evidence.coverage, evidence.delivery, evidence.task_state, evidence.reconciliation_required

record = reader.get_submission_authorization(ledger.task_id, ledger.action_id)
```

Here `ledger` represents the trusted caller's saved values. The final call is the existing two-argument RESOLVE filing interface. It returns a real `backend.resolve.filing.SubmissionAuthorization` for a valid consumed review with the order ID, draft reference and remedy needed by that contract. Otherwise it returns `None`. RESOLVE can pass the returned record to its existing `authorization_matches`; the warranty demo exercises that function and `evaluate_receipt`. RESOLVE retains the business verdict.

| Reader result | Meaning |
| --- | --- |
| `verified` | The consumed review matches all six supplied values. |
| `mismatch` | The caller owns the receipt, but an expected binding value differs. Delivery remains independently available. |
| `not_found` | Missing action or task mismatch. Delivery, lifecycle and reconciliation fields are all absent. |
| `not_consumed` | No qualifying consumption. Approval alone supplies no filing evidence. |
| `legacy_unverifiable` | The row has no durable binding. A recorded delivery outcome remains available. |
| `invalid_binding` | Stored evidence is incomplete, malformed or inconsistent with its review fingerprint. The filing port returns no record. |

`delivery` can be `delivered`, `uncertain` or `confirmed_absent` after consumption. The task-wide reconciliation flag accounts for any unresolved delivery. Unmanaged older tasks can lack a durable lifecycle state. A killed task can have verified coverage and uncertain delivery at the same time. Only the existing operator reconciliation path updates that outcome.

## Trusted writer integration

Create a browser for the specific trusted filing operation. Its immutable context identifies the task, the objective assigned by the runner, the decision reference reserved for this review, and the scope granted to that task. Use the same references in the objective result and RESOLVE filing ledger. The trusted host must authorize that association before supplying it to AEGIS. Agent proposals and portal text have no setter for these identifiers.

```python
from backend.aegis.submissions import SubmissionContext

context = SubmissionContext(task_id=grant.task_id, objective_id=assigned_objective_id,
                            decision_id=reserved_decision_id, scope_ref=grant.scope_ref)
task = owner.submit(BrowserTask, browser, policy, store, task_id=runner_task_id,
                    state=runner_state, adapter=adapter, read_urls=read_urls,
                    load_invoice=read_owned_invoice, submission_context=context).result()
pending = adapter.enqueue(task, "prepare", claim).result()
```

Use the reviewed `pending.fingerprint()` for the authenticated operator decision. Submit through the same task-bound runner. A missing context blocks filing. A different objective, decision or scope on another browser for that task produces a different fingerprint and cannot spend the first approval.

**Integration exercised.** The restart evaluations use real Chromium, SQLite and AEGIS operator routes. A small runner and login adapter supply trusted identities and the harness acts as the human operator. The receipt projection uses RESOLVE's actual strict model and its existing matcher. The demo exercises the team receipt evaluator. The production dashboard login, SENTINEL objective dispatcher and RESOLVE live supervisor were outside these runs. For live wiring, the SENTINEL host must supply the assigned objective ID, reserved decision ID and actual scope grant at browser construction, then publish the same IDs to RESOLVE. The composition host can delegate its existing filing getter to a reader bound to the authorized task. No shared schema change is required.

## Persistence and compatibility

The store adds one nullable `binding` column under a SQLite write lock. The pending row, binding and audit event commit together. The binding incorporates the original payload fingerprint covering the task, action, method, destination, exact fields, control and invoice identity and bytes. It also holds the encoded HTTP body digest and the minimum filing facts required by RESOLVE. The operator's fingerprint covers this entire record. Immediately before forwarding, the existing single-use update checks the recomputed binding and fingerprint alongside the task, action, status and expiry, then commits consumption and uncertain delivery together.

The protected binding contains the exact destination, order ID, draft reference and remedy. Keep the private database on the trusted host. The redacted event table, dashboard stream and exported trace omit those facts, the invoice, and both digests. A verifier opens the file using SQLite `mode=ro`; each lookup reads a consistent snapshot. It can read an original Increment 6 database even before migration. Existing receipts retain their delivery status. Legacy pending or approved reviews require a fresh bound review before a new send.

The tests cover individual identifier mismatches, cross-task isolation, interrupted delivery, reconciliation, malformed and absent bindings, pre-consumption checks, concurrent approval consumption and event redaction.

The [measured evaluation](increment-7/evaluation.json) records expected and observed outcomes. For each of the last two scenarios, compare the receiver maps `before_restart` and `after_restart`. Locate the final event in the [redacted trace](increment-7/trace.jsonl) using the row's task, cursor and event ID. A rerun generates new IDs and timestamps.
