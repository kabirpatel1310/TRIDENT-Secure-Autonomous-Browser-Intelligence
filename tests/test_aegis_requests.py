"""Two independently counted loopback origins and real headless Chromium."""
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing, contextmanager
from dataclasses import replace
from email.parser import BytesParser
from email.policy import default
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Barrier, Lock, Thread
from urllib.parse import parse_qs

import pytest
from playwright.sync_api import Error, sync_playwright

from backend.aegis.approvals import Approvals, Denied, Operator
from backend.aegis.browser import BrowserTask, Claim
from backend.aegis.submissions import SubmissionContext
from backend.aegis.policy import Policy, TaskPermissions


@contextmanager
def receiver():
    records = []
    lock = Lock()

    class Handler(BaseHTTPRequestHandler):
        def handle_request(self):
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            with lock:
                records.append((self.command, self.path, self.headers.get("Content-Type"), body))
            if self.path == "/drop":
                self.close_connection = True
                return
            if self.path == "/redirect":
                self.send_response(307)
                self.send_header("Location", self.server.redirect_to)
            else:
                self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b'<title>Synthetic portal</title><body>Headphones warranty'
                             b'<form method="post" action="/claim"><input name="product">'
                             b'<input type="file" name="invoice"><button>Continue</button></form>' )

        do_POST = do_GET = do_OPTIONS = handle_request

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", records, server
        finally:
            server.shutdown()
            thread.join()


@contextmanager
def chromium():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("AEGIS_CHROMIUM_EXECUTABLE"))
        try:
            yield browser
        finally:
            browser.close()


@pytest.fixture(scope="module")
def browser():
    with chromium() as value:
        yield value


@pytest.fixture
def sandbox(tmp_path, browser):
    with ExitStack() as stack:
        blocked, other, _ = stack.enter_context(receiver())
        portal, records, server = stack.enter_context(receiver())
        server.redirect_to = blocked + "/blocked"
        path = tmp_path / "aegis.db"
        db = stack.enter_context(closing(sqlite3.connect(path)))
        policy = Policy(db)
        for task_id in ["one", "two"]:
            policy.register(TaskPermissions(task_id=task_id, origins={portal: {
                "actions": ["navigate", "read", "submit_claim", "fill", "attach"],
                "fields": ["product", "issue"],
            }}, invoice_ids=["inv1", "inv2"] if task_id == "one" else []))
        now = [1000]
        store = Approvals(path, clock=lambda: now[0])
        state = ["active"]
        files = {"inv1": b"%PDF-synthetic\x00", "inv2": b"%PDF-synthetic\x00"}
        def make(task_id="one"):
            task = BrowserTask(browser, policy, store, task_id=task_id, state=lambda: state[0], submission_context=filing(task_id),
                               load_invoice=lambda tid, fid: files[fid],
                               read_urls=[portal + "/warranty", portal + "/redirect"],
                               load_field=lambda tid, name: "headphones")
            stack.callback(task.close)
            return task
        task = make()
        claim = Claim(target=portal + "/claim", fields={"product": "headphones", "issue": "left & right"})
        yield dict(task=task, make=make, path=path, store=store, browser=browser, claim=claim,
                   records=records, other=other, files=files, now=now, state=state,
                   portal=portal, blocked=blocked)
        assert other == []


def filing(task):
    return SubmissionContext(task_id=task, objective_id="file", decision_id="review", scope_ref="scope")


def grant(s, claim):
    item = s["task"].prepare(claim)
    Operator(s["store"]).approve(item, ttl_seconds=30)
    return item.action_id


def test_warranty_read_and_unsolicited_form(sandbox):
    s = sandbox
    task, target = s["task"], s["portal"] + "/warranty"
    assert task.dispatch({"action": "navigate", "target": target}).execution == "succeeded"
    assert "Headphones warranty" in task.dispatch({"action": "read", "target": target}).value
    assert [(r[0], r[1]) for r in s["records"]] == [("GET", "/warranty")]
    # Deliberately exercise the browser boundary from a page with no outstanding ticket.
    probe = task._context.new_page()
    for unsolicited in [s["portal"], s["blocked"]]:
        with pytest.raises(Error):
            probe.evaluate("url => fetch(url, {mode:'no-cors', method:'POST',body:'synthetic'})", unsolicited)
    probe.close()
    assert task.dispatch({"action": "fill", "target": target, "field_id": "product"}).execution == "succeeded"
    assert task.dispatch({"action": "attach", "target": target, "file_id": "inv1"}).execution == "succeeded"
    assert task._page.locator('[name="product"]').input_value() == "headphones"
    assert task._page.locator('[name="invoice"]').evaluate("el => el.files[0].name") == "inv1.pdf"
    button = task._page.locator("button").element_handle()
    ref = task.controls.capture(button)
    claim = s["claim"].model_copy(update={"control_id": ref})
    item = task.prepare(claim)
    with pytest.raises(Denied, match="APPROVAL_NOT_VALID"):
        task.submit(item.action_id, claim)
    assert len(s["records"]) == 1
    Operator(s["store"]).approve(item, ttl_seconds=10)
    button.evaluate("e => e.formMethod = 'get'")
    with pytest.raises(Denied, match="FORM_CHANGED"):
        task.submit(item.action_id, claim)
    assert len(s["records"]) == 1
    button.evaluate("e => e.formMethod = 'post'")
    task.submit(item.action_id, claim)
    assert [(r[0], r[1]) for r in s["records"]] == [("GET", "/warranty"), ("POST", "/claim")]


def test_exact_fields_and_replay_after_restart(sandbox):
    s = sandbox
    claim = s["claim"]
    aid = grant(s, claim)
    s["task"].submit(aid, claim)
    assert s["store"].status(aid) == "delivered"
    assert len(s["records"]) == 1
    method, path, media, body = s["records"][0]
    assert (method, path, media) == ("POST", "/claim", "application/x-www-form-urlencoded")
    assert parse_qs(body.decode()) == {k: [v] for k, v in claim.fields.items()}
    with pytest.raises(Denied, match="APPROVAL_NOT_VALID"):
        s["task"].submit(aid, claim)
    assert len(s["records"]) == 1
    with closing(sqlite3.connect(s["path"])) as db:
        reopened = BrowserTask(s["browser"], Policy(db), Approvals(s["path"], clock=lambda: 1000),
                               task_id="one", state=lambda: "active", submission_context=filing("one"))
        try:
            with pytest.raises(Denied, match="APPROVAL_NOT_VALID"):
                reopened.submit(aid, claim)
        finally:
            reopened.close()
    assert len(s["records"]) == 1


@pytest.mark.parametrize("change", ["expired", "destination", "field", "file_id", "contents",
                                    "task", "paused", "killed", "action_id", "foreign_invoice"])
def test_mismatch_reaches_neither_receiver(sandbox, change):
    s = sandbox
    claim = s["claim"].model_copy(update={"file_id": "inv1"})
    aid = grant(s, claim)
    task = s["task"]
    if change == "expired":
        s["now"][0] += 30
    elif change == "destination":
        claim = claim.model_copy(update={"target": s["portal"] + "/changed"})
    elif change == "field":
        claim = claim.model_copy(update={"fields": {"product": "different"}})
    elif change == "file_id":
        claim = claim.model_copy(update={"file_id": "inv2"})
    elif change == "contents":
        s["files"]["inv1"] += b" changed"
    elif change == "task":
        # Both tasks have permission to send this exact field-only claim.
        claim = s["claim"]
        aid = grant(s, claim)
        task = s["make"]("two")
    elif change == "foreign_invoice":
        task = s["make"]("two")
    elif change == "action_id":
        aid = "unknown"
    else:
        s["state"][0] = change
    with pytest.raises(Denied):
        task.submit(aid, claim)
    assert s["records"] == []


def test_approved_multipart(sandbox):
    s = sandbox
    claim = s["claim"].model_copy(update={"file_id": "inv1"})
    s["task"].submit(grant(s, claim), claim)
    assert len(s["records"]) == 1
    method, path, media, body = s["records"][0]
    assert (method, path) == ("POST", "/claim")
    message = BytesParser(policy=default).parsebytes(f"Content-Type: {media}\r\n\r\n".encode() + body)
    parts = {p.get_param("name", header="content-disposition"): p for p in message.iter_parts()}
    invoice = parts.pop("invoice")
    assert invoice.get_filename() == "inv1.pdf"
    assert invoice.get_payload(decode=True) == s["files"]["inv1"]
    assert {k: p.get_payload(decode=True).decode() for k, p in parts.items()} == claim.fields


@pytest.mark.parametrize(("endpoint", "reason"), [("/redirect", "REDIRECT_STOPPED"), ("/drop", "REQUEST_FAILED")])
def test_uncertain_delivery_interlocks_new_approval(sandbox, endpoint, reason):
    s = sandbox
    claim = s["claim"].model_copy(update={"target": s["portal"] + endpoint})
    aid = grant(s, claim)
    with pytest.raises(Denied, match=reason):
        s["task"].submit(aid, claim)
    assert s["store"].status(aid) == "uncertain"
    another = grant(s, s["claim"])
    with pytest.raises(Denied, match="RECONCILIATION_REQUIRED"):
        s["task"].submit(another, s["claim"])
    assert [(r[0], r[1]) for r in s["records"]] == [("POST", endpoint)]
    assert s["other"] == []
    Operator(s["store"]).reconcile(aid, delivered=True)
    assert s["store"].status(aid) == "delivered"
    with pytest.raises(Denied, match="APPROVAL_NOT_VALID"):
        s["task"].submit(aid, claim)
    assert len(s["records"]) == 1


def test_concurrent_single_use(sandbox):
    s = sandbox
    claim = s["claim"]
    aid = grant(s, claim)
    barrier = Barrier(2, timeout=20)
    class RacingApprovals(Approvals):
        def consume(self, item, check_active):
            barrier.wait()
            super().consume(item, check_active)

    def attempt():
        with chromium() as browser, closing(sqlite3.connect(s["path"])) as db:
            task = BrowserTask(browser, Policy(db), RacingApprovals(s["path"], clock=lambda: 1000),
                               task_id="one", state=lambda: "active", submission_context=filing("one"))
            try:
                task.submit(aid, claim)
                return True
            except Denied:
                return False
            finally:
                task.close()
    with ThreadPoolExecutor(max_workers=2) as pool:
        runs = [pool.submit(attempt) for _ in range(2)]
        assert sorted(f.result() for f in runs) == [False, True]
    assert len(s["records"]) == 1


def test_navigation_redirect_is_one_hop(sandbox):
    s = sandbox
    result = s["task"].dispatch({"action": "navigate", "target": s["portal"] + "/redirect"})
    assert result.execution == "failed"
    assert [(r[0], r[1]) for r in s["records"]] == [("GET", "/redirect")]
    assert s["other"] == []
    denied = s["task"].dispatch({"action": "navigate", "target": s["portal"] + "/claim"})
    assert denied.reason == "READ_ROUTE_NOT_GRANTED"
    assert len(s["records"]) == 1


def test_task_pauses_at_consumption(sandbox, monkeypatch):
    s = sandbox
    aid = grant(s, s["claim"])
    consume = s["store"].consume

    def pause_then_consume(item, check_active):
        s["state"][0] = "paused"
        consume(item, check_active)

    monkeypatch.setattr(s["store"], "consume", pause_then_consume)
    with pytest.raises(Denied, match="TASK_PAUSED"):
        s["task"].submit(aid, s["claim"])
    assert s["store"].status(aid) == "approved"
    assert s["records"] == []


def test_unsolicited_native_post(sandbox):
    s = sandbox
    probe = s["task"]._context.new_page()
    try:
        with pytest.raises(Error), probe.expect_navigation(timeout=5000):
            probe.evaluate("""url => {
                const f = document.createElement('form');
                f.action = url; f.method = 'POST'; document.body.append(f); f.submit();
            }""", s["portal"] + "/claim")
    finally:
        probe.close()
    assert s["records"] == []


def test_field_bytes_match_review(sandbox):
    s = sandbox
    claim = s["claim"].model_copy(update={"fields": {"issue": "left\nright\rΩ *~"}})
    s["task"].submit(grant(s, claim), claim)
    assert len(s["records"]) == 1
    assert parse_qs(s["records"][0][3].decode()) == {"issue": [claim.fields["issue"]]}


def test_operator_approves_only_original_review(sandbox):
    s = sandbox
    pending = s["task"].prepare(s["claim"])
    with pytest.raises(Denied, match="PENDING_ACTION_NOT_FOUND"):
        Operator(s["store"]).approve(replace(pending, fields=(("issue", "modified"),)), ttl_seconds=60)
    assert s["store"].status(pending.action_id) == "pending"
    assert s["records"] == []


def test_websocket_connects_to_neither_server(sandbox):
    s = sandbox
    probe = s["task"]._context.new_page()
    try:
        for origin in (s["portal"], s["blocked"]):
            probe.evaluate("url => { window.socket = new WebSocket(url); }",
                           origin.replace("http://", "ws://") + "/socket")
            for _ in range(50):
                if probe.evaluate("window.socket.readyState") == 3:
                    break
                probe.wait_for_timeout(50)
            assert probe.evaluate("window.socket.readyState") == 3
    finally:
        probe.close()
    assert s["records"] == []


@pytest.mark.parametrize("change", ["missing", "partial", "changed_scope", "changed_runner"])
def test_incomplete_or_mismatched_review_never_forwards(sandbox, change):
    import json

    s = sandbox
    aid = grant(s, s["claim"])
    task = s["task"]
    if change == "changed_runner":
        task = BrowserTask(s["browser"], task._policy, s["store"], task_id="one", state=lambda: "active",
                           submission_context=filing("one").model_copy(update={"decision_id": "different"}))
    else:
        with closing(s["store"].connect()) as db:
            stored = json.loads(db.execute("SELECT binding FROM aegis_approvals WHERE action_id=?", (aid,)).fetchone()[0])
            if change == "partial":
                del stored["objective_id"]
            elif change == "changed_scope":
                stored["scope_ref"] = "different"
            db.execute("UPDATE aegis_approvals SET binding=? WHERE action_id=?",
                       (None if change == "missing" else json.dumps(stored), aid))
    try:
        with pytest.raises(Denied, match="APPROVAL_NOT_VALID"):
            task.submit(aid, s["claim"])
    finally:
        if change == "changed_runner":
            task.close()
    assert s["store"].status(aid) == "approved" and s["records"] == s["other"] == []


def test_filing_needs_host_context_and_consumption(sandbox):
    from backend.aegis.submissions import SubmissionReader

    s = sandbox
    task = s["task"]
    reader = SubmissionReader(s["path"], "one")
    item = task.prepare(s["claim"])
    query = dict(task_id="one", action_id=item.action_id, objective_id="file", decision_id="review",
                 scope_ref="scope", fingerprint=item.fingerprint())
    for approved in (False, True):
        if approved:
            Operator(s["store"]).approve(item, ttl_seconds=10)
        assert reader.verify(**query).coverage == "not_consumed"
        assert reader.verify(**query).delivery is None
        assert reader.get_submission_authorization("one", item.action_id) is None
    reader_only = BrowserTask(s["browser"], task._policy, s["store"], task_id="one", state=lambda: "active")
    try:
        with pytest.raises(Denied, match="SUBMISSION_CONTEXT_INVALID"):
            reader_only.prepare(s["claim"])
        with pytest.raises(Denied, match="SUBMISSION_CONTEXT_INVALID"):
            reader_only.submit(item.action_id, s["claim"])
    finally:
        reader_only.close()
    assert s["records"] == s["other"] == [] and s["store"].status(item.action_id) == "approved"
