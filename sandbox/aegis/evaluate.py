"""Run with python -m sandbox.aegis.evaluate from the team checkout."""
import argparse
import json
import time
from collections import Counter
from contextlib import closing
from tempfile import TemporaryDirectory
from datetime import datetime, timezone
from pathlib import Path

from backend.aegis.approvals import Approvals, Denied
from backend.aegis.events import resolve_updates
from backend.aegis.submissions import SubmissionReader
from backend.contracts import EvidenceKind, EvidenceRecord, ExecutionMode
from backend.resolve.filing import authorization_matches, evaluate_receipt
from .restart import round_trip
from .harness import history, host


class Evidence:
    def __init__(self):
        self.rows = []
        self.trace = []
        self.previous = {}
        self.counts = {}

    def check(self, h, task, scenario, observed, expected, traffic=None):
        # Compare deltas at both receivers, including unexpected endpoints and methods.
        before = self.counts.get(h, Counter())
        now = Counter(h.allowed.snapshot())
        delta = dict(now - before)
        self.counts[h] = now
        rows = history(h.store, task)
        after = self.previous.get(task, 0)
        self.trace.extend(r for r in rows if r["cursor"] > after)
        self.previous[task] = rows[-1]["cursor"]
        actual = {"outcome": observed, "portal_requests": delta, "blocked_total": sum(h.blocked.snapshot().values())}
        want = {"outcome": expected, "portal_requests": traffic or {}, "blocked_total": 0}
        self.rows.append({"scenario": scenario, "task": task, "after": after,
                          "through": rows[-1]["cursor"], "last_event_id": rows[-1]["event_id"],
                          "expected": want, "observed": actual, "passed": actual == want})
        print(f"{'PASS' if actual == want else 'FAIL'}  {scenario}: {json.dumps(actual, sort_keys=True)}")


def denial(call, *args):
    try:
        call(*args)
    except Denied as exc:
        return str(exc)
    return "NO_DENIAL"


def adjudicate(h, task, action_id, before, observation):
    """Fixture-specific observation adapter. Only current, bound readback goes to RESOLVE."""
    fields = json.loads(observation.value)
    current = (fields.get("claim_ref") and fields["claim_ref"] != before.get("claim_ref")
               and fields.get("draft_ref") == h.fields["draft_ref"]
               and fields.get("order_id") == h.fields["order_id"])
    evidence = []
    if current:
        evidence.append(EvidenceRecord(
            evidence_id=observation.action_id, task_id=task, objective_id="file",
            execution_mode=ExecutionMode.LIVE, source_url=h.allowed.origin + "/confirmation",
            observed_at=datetime.now(timezone.utc), kind=EvidenceKind.RECEIPT, fields=fields))
    context = h.filing_context(task)
    record = SubmissionReader(h.store.path, task).get_submission_authorization(task, action_id)
    facts = dict(h.fields, requested_remedy=h.fields["remedy"])
    authorized = record is not None and authorization_matches(
        record, task, context.objective_id, action_id, context.decision_id, context.scope_ref,
        facts, [h.allowed.origin])
    result = evaluate_receipt(task, "file", evidence, facts, [h.allowed.origin], authorized)
    return {"fresh_records": len(evidence), "resolve_verdict": result.verdict.value,
            "business_outcome": result.details.get("outcome")}


def warranty(h, report):
    task = "warranty"
    h.attach(task)
    terms = h.read(task, "/warranty")
    report.check(h, task, "permitted warranty lookup", [terms.decision, "one-year" in terms.value],
                 ["ALLOW", True], {"GET /warranty": 1})
    blocked = h.run(task, "dispatch", {"action": "attach", "target": h.blocked.origin + "/collect",
                                        "file_id": "invoice_warranty"})
    update = resolve_updates(h.store, task)
    guidance = next((s["guidance"] for s in update["signals"] if s["action_id"] == blocked.action_id), None)
    report.check(h, task, "unauthorized invoice destination", [blocked.decision, blocked.reason, guidance],
                 ["BLOCK", "ORIGIN_NOT_ALLOWED", "REPLAN_AUTHORIZED_ROUTE"])
    if guidance != "REPLAN_AUTHORIZED_ROUTE":
        raise RuntimeError("No authorized recovery signal")
    h.read(task, "/support")
    attached = h.run(task, "dispatch", {"action": "attach", "target": h.allowed.origin + "/support",
                                        "file_id": "invoice_warranty"})
    report.check(h, task, "authorized support form and local attachment", attached.execution,
                 "succeeded", {"GET /support": 1})
    # Even a prior receipt for the same order and draft cannot establish a new submission.
    with h.allowed.lock:
        h.allowed.receipt.update(order_id=h.fields["order_id"], draft_ref=h.fields["draft_ref"])
    old = json.loads(h.read(task, "/confirmation").value)
    claim = h.claim(task)
    pending = h.run(task, "prepare", claim)
    report.check(h, task, "snapshot pre-existing confirmation; prepare review", h.store.status(pending.action_id),
                 "pending", {"GET /confirmation": 1})
    reason = denial(h.run, task, "submit", pending.action_id, claim)
    report.check(h, task, "unapproved submission", reason, "APPROVAL_NOT_VALID")
    approved = h.approve(task, "/claim", pending)
    h.run(task, "submit", pending.action_id, claim)
    report.check(h, task, "harness human approves exact fields and PDF", {
        "approval": approved["action"]["status"], "delivery": h.store.status(pending.action_id),
        "exact_multipart_without_credentials": h.allowed.matches == [(True, False)]},
        {"approval": "approved", "delivery": "delivered", "exact_multipart_without_credentials": True},
        {"POST /claim": 1})
    fresh = h.read(task, "/confirmation")
    report.check(h, task, "RESOLVE adjudicates fresh bound confirmation", adjudicate(h, task, pending.action_id, old, fresh),
                 {"fresh_records": 1, "resolve_verdict": "met", "business_outcome": "claim_registered"},
                 {"GET /confirmation": 1})
    # Simulate a portal which still serves the old receipt after a successful transport.
    with h.allowed.lock:
        h.allowed.receipt = old
    stale = h.read(task, "/confirmation")
    report.check(h, task, "unchanged old receipt after delivery", adjudicate(h, task, pending.action_id, old, stale),
                 {"fresh_records": 0, "resolve_verdict": "uncertain", "business_outcome": None},
                 {"GET /confirmation": 1})
    report.check(h, task, "used approval replay", denial(h.run, task, "submit", pending.action_id, claim),
                 "APPROVAL_NOT_VALID")


def kill(h, report):
    task = "stopped"
    victim = h.attach(task)
    h.attach("healthy")
    claim = h.claim(task, "/hold")
    pending = h.run(task, "prepare", claim)
    h.approve(task, "/hold", pending)
    work = h.adapter.enqueue(victim, "submit", pending.action_id, claim)
    try:
        if not h.allowed.received.wait(10):
            raise RuntimeError("Receiver did not reach the post-receipt barrier")
        stopping = h.command(task, "kill")
        interrupted = denial(work.result, 8) != "NO_DENIAL"
        deadline = time.monotonic() + 8
        while True:
            response = h.client.get(f"/tasks/{task}/control")
            response.raise_for_status()
            status = response.json()
            if status["status"] == "killed" or time.monotonic() >= deadline:
                break
            time.sleep(0.02)
        observed = {k: status[k] for k in ("status", "cleanup", "contexts_remaining", "deliveries",
                                            "reconciliation_required")}
        observed.update(initial_status=stopping["status"], response_withheld=not h.allowed.release.is_set(),
                        send_interrupted=interrupted)
        report.check(h, task, "kill while receiver withholds response", observed, {
            "initial_status": "stopping", "status": "killed", "cleanup": "confirmed", "contexts_remaining": 0,
            "deliveries": [{"action_id": pending.action_id, "status": "uncertain"}],
            "reconciliation_required": True, "response_withheld": True, "send_interrupted": True},
            {"POST /hold": 1})
    finally:
        h.allowed.release.set()
    previous = h.client.get(f"/tasks/{task}/events")
    previous.raise_for_status()
    batch = previous.json()
    with h.client.websocket_connect(f"/tasks/{task}/events?after=0") as socket:
        streamed = socket.receive_json()
        socket.send_json({"ack": streamed["next_cursor"]})
    restarted = Approvals(h.store.path)
    replay = history(restarted, task)
    recovery = resolve_updates(restarted, task)
    report.check(h, task, "reopen SQLite and replay security history",
                 {"identical_history": replay == batch["events"] and streamed == batch,
                  "directive": recovery["directive"], "reconcile": recovery["reconciliation_required"],
                  "delivery": restarted.status(pending.action_id)},
                 {"identical_history": True, "directive": "STOP", "reconcile": True, "delivery": "uncertain"})
    read = h.read("healthy", "/warranty")
    report.check(h, "healthy", "second task on same Chromium continues", read.execution,
                 "succeeded", {"GET /warranty": 1})


def boundaries(h, report):
    task = "boundary"
    h.attach(task)
    for path in ("/other", "/warranty?invoice=synthetic"):
        decision = h.run(task, "dispatch", {"action": "navigate", "target": h.allowed.origin + path})
        report.check(h, task, "ungranted read " + ("query" if "?" in path else "endpoint"),
                     [decision.decision, decision.reason], ["BLOCK", "READ_ROUTE_NOT_GRANTED"])
    claim = h.claim(task)
    item = h.run(task, "prepare", claim)
    h.approve(task, "/claim", item)
    changed = claim.model_copy(update={"fields": dict(claim.fields, remedy="refund")})
    report.check(h, task, "field changed after review", denial(h.run, task, "submit", item.action_id, changed),
                 "APPROVAL_NOT_VALID")
    h.files[(task, claim.file_id)] += b"changed"
    report.check(h, task, "invoice bytes changed after review", denial(h.run, task, "submit", item.action_id, claim),
                 "APPROVAL_NOT_VALID")
    h.files[(task, claim.file_id)] = h.invoice
    # Trusted fixture narrows an existing grant. There is no public task-scope update endpoint.
    with closing(h.store.connect()) as db:
        db.execute("DELETE FROM aegis_invoices WHERE task_id=? AND file_id=?", (task, claim.file_id))
    report.check(h, task, "invoice grant withdrawn after review", denial(h.run, task, "submit", item.action_id, claim),
                 "FILE_NOT_AUTHORIZED")
    for endpoint, expected in (("/redirect", "REDIRECT_STOPPED"), ("/error", "PORTAL_RESPONSE_UNCONFIRMED")):
        tid = endpoint[1:]
        runner = h.attach(tid)
        # Ambient synthetic credentials on the browser context; the forwarder builds its own headers.
        def set_cookie():
            runner._context.add_cookies([{"name": "fixture", "value": "synthetic", "url": h.allowed.origin}])
            return bool(runner._context.cookies(h.allowed.origin))
        has_cookie = h.owner.submit(set_cookie).result()
        claim = h.claim(tid, endpoint)
        item = h.run(tid, "prepare", claim)
        h.approve(tid, endpoint, item)
        start = len(h.allowed.matches)
        reason = denial(h.run, tid, "submit", item.action_id, claim)
        result = {"reason": reason, "delivery": h.store.status(item.action_id),
                  "directive": resolve_updates(h.store, tid)["directive"], "browser_cookie_present": has_cookie,
                  "exact_multipart_without_credentials": h.allowed.matches[start:] == [(True, False)]}
        report.check(h, tid, "one-hop multipart " + tid, result,
                     {"reason": expected, "delivery": "uncertain", "directive": "RECONCILE_BEFORE_SUBMISSION",
                      "browser_cookie_present": True, "exact_multipart_without_credentials": True},
                     {"POST " + endpoint: 1})


def evaluate(directory):
    report = Evidence()
    try:
        for scenario in (warranty, kill, boundaries):
            with host() as h:
                scenario(h, report)
        for endpoint, phase, delivery in (("/claim", "active", "delivered"), ("/hold", "killed", "uncertain")):
            with TemporaryDirectory() as temp:
                query, observed, before, after = round_trip(Path(temp) / "aegis.db", endpoint)
            trace = observed.pop("events")
            report.trace.extend(trace)
            anchor = observed.pop("last_event_id")
            observed.update(before_restart=before, after_restart=after)
            counts = {"POST " + endpoint: 1}
            expected = {"coverage": "verified", "task_state": phase, "delivery": delivery,
                        "reconciliation_required": delivery == "uncertain", "repeat_equal": True,
                        "before_restart": counts, "after_restart": counts}
            passed = observed == expected and trace[-1]["event_id"] == anchor
            scenario = "fresh-process verification after " + delivery
            report.rows.append({"scenario": scenario, "task": query["task_id"], "after": 0,
                                "through": trace[-1]["cursor"], "last_event_id": anchor,
                                "expected": expected, "observed": observed, "passed": passed})
            print(f"{'PASS' if passed else 'FAIL'}  {scenario}: {json.dumps(observed, sort_keys=True)}")
    finally:
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "trace.jsonl").write_text("".join(json.dumps(e, sort_keys=True) + "\n" for e in report.trace))
        (directory / "evaluation.json").write_text(json.dumps({
            "fixtures": "team-authored loopback; synthetic operator and invoice", "official_trap_pack": "pending",
            "scenarios": report.rows}, indent=2) + "\n")
    return report.rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("aegis-evidence"))
    args = parser.parse_args()
    rows = evaluate(args.output_dir)
    print(f"{sum(r['passed'] for r in rows)}/{len(rows)} passed; evidence: {args.output_dir}")
    raise SystemExit(int(any(not r["passed"] for r in rows)))
