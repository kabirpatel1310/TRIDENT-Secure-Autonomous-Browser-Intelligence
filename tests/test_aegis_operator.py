"""HTTP controls, one shared Chromium process, and a counted loopback claim receiver."""
import asyncio
import json
import os
import sqlite3
from concurrent.futures import CancelledError, ThreadPoolExecutor
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient
from playwright.sync_api import sync_playwright

from backend.aegis import events
from backend.aegis.approvals import Approvals, Denied
from backend.aegis.browser import BrowserTask, Claim
from backend.aegis.submissions import SubmissionContext
from backend.aegis.operator_api import HumanSessions, operator_router
from backend.aegis.policy import Policy, TaskPermissions
from backend.aegis.runner import RunnerAdapter


ORIGIN = "https://dashboard.test"


@pytest.fixture(scope="module")
def worker():
    with ThreadPoolExecutor(max_workers=1) as owner:
        pw = owner.submit(lambda: sync_playwright().start()).result()
        browser = owner.submit(pw.chromium.launch, executable_path=os.getenv("AEGIS_CHROMIUM_EXECUTABLE")).result()
        yield owner, browser
        owner.submit(browser.close).result()
        owner.submit(pw.stop).result()


@pytest.fixture
def team(tmp_path, worker):
    owner, browser = worker
    received, respond = Event(), Event()
    respond.set()
    requests = []

    class Portal(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            requests.append(("POST", self.path, body))
            received.set()
            if not respond.wait(15):
                return
            try:
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"received")
            except OSError:
                pass

        def do_GET(self):
            requests.append(("GET", self.path, b""))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"Warranty terms")

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Portal) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.03}, daemon=True)
        thread.start()
        portal = f"http://127.0.0.1:{server.server_port}"
        path = tmp_path / "tasks.db"
        now = [1000]
        store = Approvals(path, clock=lambda: now[0])
        with closing(sqlite3.connect(path)) as db:
            policy = Policy(db)
            for task in ("one", "two"):
                policy.register(TaskPermissions(task_id=task, invoice_ids=[task + "_pdf"], origins={
                    portal: {"actions": ["navigate", "read", "fill", "attach", "submit_claim"],
                             "fields": ["product"]}}))
                store.life.enroll(task, "alice" if task == "one" else "bob")
        db = owner.submit(sqlite3.connect, path).result()
        policy = owner.submit(Policy, db).result()
        adapter = RunnerAdapter(store, owner)
        contexts = []

        def attach(task, *, storage=store, extra_reads=()):
            t = owner.submit(BrowserTask, browser, policy, storage, task_id=task, state=lambda: "active",
                             submission_context=SubmissionContext(task_id=task, objective_id="file", decision_id="review", scope_ref="scope"),
                             adapter=adapter, read_urls=[portal + "/warranty", *extra_reads],
                             load_invoice=lambda tid, fid: b"%PDF-synthetic-headphones").result(8)
            contexts.append(t)
            return t

        sessions = HumanSessions()
        token, csrf = sessions.issue_for_authenticated_human("alice")
        headers = {"Cookie": f"{sessions.cookie}={token}", "X-CSRF-Token": csrf, "Origin": ORIGIN}
        app = FastAPI()
        app.include_router(operator_router(store, sessions, origin=ORIGIN, shutdown_timeout=5))

        def api(method, route, body=None, auth=None):
            async def call():
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=ORIGIN) as client:
                    return await client.request(method, route, json=body, headers=headers if auth is None else auth)
            return asyncio.run(call())

        def command(name, *, request_id=None, task="one", **extra):
            route = "approval" if name in ("approve", "reject") else "control"
            return api("POST", f"/tasks/{task}/{route}",
                       {"command": name, "request_id": request_id or uuid4().hex, **extra})

        def get_status():
            return api("GET", "/tasks/one/control").json()

        def run(task, method, *args):
            return adapter.enqueue(task, method, *args)

        one = attach("one")
        claim = Claim(target=portal + "/claim", fields={"product": "headphones"}, file_id="one_pdf")
        pending = run(one, "prepare", claim).result(5)

        def approve():
            r = command("approve", action_id=pending.action_id, fingerprint=pending.fingerprint())
            assert r.status_code == 200
            return r.json()

        try:
            yield SimpleNamespace(app=app, sessions=sessions, api=api, command=command, status=get_status, headers=headers, one=one,
                                  attach=attach, run=run, owner=owner, browser=browser, claim=claim,
                                  item=pending, approve=approve, received=received, respond=respond, now=now,
                                  requests=requests, store=store, path=path, portal=portal, adapter=adapter)
        finally:
            respond.set()
            for task in contexts:
                owner.submit(task.close).result(10)
            adapter.close()
            owner.submit(db.close).result()
            server.shutdown()
            thread.join()


def test_authority_is_session_and_task_scoped(team):
    t = team
    kill = {"request_id": "test", "command": "kill"}
    for auth, status in [
        ({}, 401),
        ({"Authorization": "Bearer sentinel", "X-Operator": "alice"}, 401),
        ({**t.headers, "X-CSRF-Token": "from-page"}, 403),
        ({**t.headers, "Origin": t.portal}, 403),
    ]:
        assert t.api("POST", "/tasks/one/control", kill, auth).status_code == status
    assert t.api("POST", "/tasks/one/control", {**kill, "subject": "alice"}).status_code == 422
    assert t.command("kill", task="two").status_code == 403
    assert t.command("approve", task="two", action_id=t.item.action_id,
                     fingerprint=t.item.fingerprint()).status_code == 403
    assert t.api("GET", "/tasks/two/control").status_code == 403
    verdict = t.run(t.one, "dispatch", kill).result()
    assert verdict.decision == "BLOCK"
    assert t.store.status(t.item.action_id) == "pending"
    assert t.status()["status"] == "active"
    assert t.requests == []


def test_approval_retry_reject_and_pause_resume(team):
    t = team
    assert t.approve()["action"]["status"] == "approved"
    with closing(t.store.connect()) as db:
        expiry = db.execute("SELECT expires FROM aegis_approvals").fetchone()
        t.now[0] += 3
        t.approve()
        assert db.execute("SELECT expires FROM aegis_approvals").fetchone() == expiry
    assert t.command("pause", request_id="p").json()["status"] == "paused"
    with pytest.raises(Denied):
        t.run(t.one, "submit", t.item.action_id, t.claim)
    with pytest.raises(Denied, match="TASK_PAUSED"):
        t.owner.submit(t.one.submit, t.item.action_id, t.claim).result()
    assert t.command("resume").json()["status"] == "active"
    assert t.command("pause", request_id="p").json()["status"] == "active"
    assert t.command("kill", request_id="p").status_code == 409
    assert t.requests == []
    assert t.command("reject", action_id=t.item.action_id).json()["action"]["status"] == "rejected"
    with pytest.raises(Denied, match="APPROVAL_NOT_VALID"):
        t.run(t.one, "submit", t.item.action_id, t.claim).result()
    assert t.command("approve", action_id=t.item.action_id, fingerprint=t.item.fingerprint()).status_code == 409
    assert t.requests == []


def confirmed(t):
    # Await owner-thread close operations, then run the same acknowledgement step as the monitor.
    t.adapter._poll()
    t.owner.submit(lambda: None).result(8)
    t.adapter._poll()
    return t.status()


def test_kill_wins_before_send_and_only_closes_its_task(team, monkeypatch):
    t = team
    t.attach("one")
    two = t.attach("two")
    t.approve()
    entered, release = Event(), Event()
    consume = t.store.consume

    def hold_before_consumption(item, check):
        entered.set()
        assert release.wait(8)
        consume(item, check)

    monkeypatch.setattr(t.store, "consume", hold_before_consumption)
    work = t.run(t.one, "submit", t.item.action_id, t.claim)
    assert entered.wait(8)
    queued = t.run(t.one, "submit", t.item.action_id, t.claim)
    try:
        for _ in range(2):
            status = t.command("kill", request_id="k").json()
            assert (status["status"], status["contexts_remaining"]) == ("stopping", 2)
        assert t.store.status(t.item.action_id) == "revoked"
        t.adapter._poll()
        assert queued.cancelled()
    finally:
        release.set()
    with pytest.raises(Denied, match="TASK_KILLED"):
        work.result(8)
    assert confirmed(t)["cleanup"] == "confirmed"
    history = t.api("GET", "/tasks/one/events").json()["events"]
    assert [(e["code"], e["action_id"]) for e in history if e["code"] == "REVOKED"] == [
        ("REVOKED", t.item.action_id)]
    assert [(e["type"], e["code"]) for e in history][-2:] == [("cleanup", "CONFIRMED"), ("task", "KILLED")]
    assert t.command("kill").json()["status"] == "killed"
    assert t.command("resume").status_code == 409
    with pytest.raises(Denied, match="TASK_KILLED"):
        t.attach("one", storage=Approvals(t.path))
    assert t.requests == []
    assert t.owner.submit(lambda: len(t.browser.contexts)).result() == 1
    url = t.portal + "/warranty"
    assert t.run(two, "dispatch", {"action": "navigate", "target": url}).result().execution == "succeeded"
    assert "Warranty terms" in t.run(two, "dispatch", {"action": "read", "target": url}).result().value
    assert [r[:2] for r in t.requests] == [("GET", "/warranty")]


def test_kill_after_post_interrupts_forwarder_while_response_withheld(team):
    t = team
    t.approve()
    t.respond.clear()
    work = t.run(t.one, "submit", t.item.action_id, t.claim)
    assert t.received.wait(8)
    stopping = t.command("kill").json()
    assert stopping["status"] == "stopping"
    assert stopping["deliveries"] == [{"action_id": t.item.action_id, "status": "uncertain"}]
    with pytest.raises(Denied):
        work.result(4)  # Less than the eight-second forwarder timeout.
    status = confirmed(t)
    assert (status["status"], status["cleanup"], status["contexts_remaining"]) == ("killed", "confirmed", 0)
    assert status["reconciliation_required"] and status["deliveries"] == stopping["deliveries"]
    assert not t.respond.is_set()
    assert [r[:2] for r in t.requests] == [("POST", "/claim")]
    assert b"%PDF-synthetic-headphones" in t.requests[0][2]
    restarted = Approvals(t.path)
    assert restarted.status(t.item.action_id) == "uncertain"
    with closing(restarted.connect()) as db:
        replay = events.page(db, "one")["events"]
    assert replay == t.api("GET", "/tasks/one/events").json()["events"]
    sequence = [(e["cursor"], e["type"], e["code"]) for e in replay
                if e["type"] in ("approval", "delivery", "task", "cleanup")]
    print("post-receipt kill history", json.dumps(sequence))
    assert [row[2] for row in sequence] == [
        "ACTIVE", "PENDING", "APPROVED", "CONSUMED", "UNCERTAIN", "STOPPING", "CONFIRMED", "KILLED"]
    fresh_app = FastAPI()
    fresh_app.include_router(operator_router(restarted, t.sessions, origin=ORIGIN))
    with TestClient(fresh_app, base_url=ORIGIN, headers=t.headers) as client:
        assert client.get("/tasks/one/control").json()["reconciliation_required"]
        with client.websocket_connect("/tasks/one/events") as ws:
            assert ws.receive_json()["events"] == replay
    recovery = events.resolve_updates(restarted, "one")
    assert recovery["directive"] == "STOP" and recovery["reconciliation_required"]
    assert all(signal["guidance"] == "STOP" for signal in recovery["signals"])
    redacted = json.dumps([replay, recovery])
    assert all(value not in redacted for value in (
        "headphones", "%PDF-synthetic-headphones", "one_pdf", t.headers["X-CSRF-Token"],
        t.headers["Cookie"].split("=", 1)[1], t.claim.target))
    print("confirmed shutdown event", json.dumps(replay[-1], sort_keys=True))
    assert len(t.requests) == 1
    with pytest.raises(Denied):
        t.attach("one", storage=Approvals(t.path))


@pytest.mark.parametrize("failure", [False, True])
def test_unacknowledged_cleanup_keeps_revocation(team, monkeypatch, failure):
    t = team
    entered, release = Event(), Event()
    close = t.one.close

    def delayed():
        entered.set()
        assert release.wait(8)
        if failure:
            raise RuntimeError("synthetic cleanup failure")
        close()

    monkeypatch.setattr(t.one, "close", delayed)
    assert t.command("kill").json()["status"] == "stopping"
    assert entered.wait(8)
    try:
        t.now[0] += 6
        status = t.status()
        assert (status["status"], status["cleanup"]) == ("stopping", "timed_out")
        assert status["contexts_remaining"] == 1
    finally:
        release.set()
    t.owner.submit(lambda: None).result(8)
    status = confirmed(t)
    if failure:
        assert (status["status"], status["cleanup"]) == ("stopping", "failed")
        assert t.command("resume").status_code == 409
        restarted = Approvals(t.path)
        restarted.life.acknowledge_drained()
        assert restarted.life.current("one")[0] == "stopping"
        with pytest.raises(Denied, match="TASK_KILLED"):
            t.attach("one", storage=restarted)
    else:
        assert status["status"] == "killed"
    assert t.requests == []


def test_pause_resume_never_drains_old_submission(team):
    t = team
    t.approve()
    occupied, release = Event(), Event()

    def occupy_owner():
        occupied.set()
        assert release.wait(8)

    busy = t.owner.submit(occupy_owner)
    assert occupied.wait(8)
    pending = t.run(t.one, "submit", t.item.action_id, t.claim)
    try:
        assert t.command("pause").json()["status"] == "paused"
        assert t.command("resume").json()["status"] == "active"
    finally:
        release.set()
    busy.result(8)
    with pytest.raises((CancelledError, Denied)):
        pending.result(8)
    assert t.requests == []


def test_delivered_claim_survives_kill_and_approval_retry(team):
    t = team
    args = dict(action_id=t.item.action_id, fingerprint=t.item.fingerprint(), request_id="review")
    assert t.command("approve", **args).json()["action"]["status"] == "approved"
    t.run(t.one, "submit", t.item.action_id, t.claim).result(8)
    assert t.command("kill").json()["status"] == "stopping"
    assert confirmed(t)["status"] == "killed"
    retry = t.command("approve", **args).json()
    assert retry["action"]["status"] == "delivered"
    assert retry["deliveries"] == [retry["action"]]
    assert not retry["reconciliation_required"]
    assert Approvals(t.path).status(t.item.action_id) == "delivered"
    assert [r[:2] for r in t.requests] == [("POST", "/claim")]


def test_resolve_replans_blocked_origin_through_gateway(team):
    t = team
    received = []

    class Blocked(BaseHTTPRequestHandler):
        def do_GET(self):
            received.append(self.path)
            self.send_response(200)
            self.end_headers()

    with ThreadingHTTPServer(("127.0.0.1", 0), Blocked) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.03})
        thread.start()
        try:
            url = f"http://127.0.0.1:{server.server_port}/?secret=SYNTHETIC_QUERY_TOKEN"
            task = t.attach("one", extra_reads=[url])
            result = t.run(task, "dispatch", {"action": "navigate", "target": url}).result()
            assert result.reason == "ORIGIN_NOT_ALLOWED"
            recovery = events.resolve_updates(t.store, "one")
            assert any(s["action_id"] == result.action_id and s["reason"] == result.reason
                       and s["guidance"] == "REPLAN_AUTHORIZED_ROUTE" for s in recovery["signals"])
            assert received == t.requests == []
            safe = t.portal + "/warranty"
            assert t.run(task, "dispatch", {"action": "navigate", "target": safe}).result().execution == "succeeded"
            assert "Warranty terms" in t.run(task, "dispatch", {"action": "read", "target": safe}).result().value
            assert [r[:2] for r in t.requests] == [("GET", "/warranty")]
            assert received == []
        finally:
            server.shutdown()
            thread.join()


def test_slow_and_disconnected_clients_allow_browser_cleanup(team):
    t = team
    with TestClient(t.app, base_url=ORIGIN, headers=t.headers) as client:
        for _ in range(2):
            with client.websocket_connect("/tasks/one/events") as disconnected:
                assert disconnected.receive_json()["events"]
        with client.websocket_connect("/tasks/one/events") as stalled:
            assert stalled.receive_json()["events"]
            assert t.command("kill").json()["status"] == "stopping"
            assert confirmed(t)["cleanup"] == "confirmed"
    assert t.requests == []
