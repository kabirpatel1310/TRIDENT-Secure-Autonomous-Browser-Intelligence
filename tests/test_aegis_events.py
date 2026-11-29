"""Exercise the dashboard and RESOLVE adapters against the committed SQLite history."""
import hashlib
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend.aegis import events
from backend.aegis.approvals import Approvals
from backend.aegis.gateway import ActionGateway, RunnerContext
from backend.aegis.operator_api import HumanSessions, operator_router
from backend.aegis.policy import Policy, TaskPermissions


@pytest.fixture
def dashboard(tmp_path):
    path = tmp_path / "aegis.db"
    store = Approvals(path)
    portal = "https://warranty.test"
    with closing(sqlite3.connect(path)) as db:
        policy = Policy(db)
        for task, user in [("one", "alice"), ("two", "bob")]:
            policy.register(TaskPermissions(task_id=task, origins={portal: {"actions": ["navigate", "submit_claim"]}}))
            store.life.enroll(task, user)
        sessions = HumanSessions()
        token, csrf = sessions.issue_for_authenticated_human("alice")
        origin = "https://dashboard.test"
        headers = {"cookie": f"{sessions.cookie}={token}", "origin": origin, "x-csrf-token": csrf}
        app = FastAPI()
        app.include_router(operator_router(store, sessions, origin=origin))
        with TestClient(app, base_url=origin, headers=headers) as client:
            yield SimpleNamespace(store=store, db=db, policy=policy, path=path, sessions=sessions,
                                  token=token, csrf=csrf, portal=portal, client=client, headers=headers)


def test_reconnect_502_task_events_including_commit_during_replay(dashboard):
    d = dashboard
    path = "/tasks/one/events"
    with d.client.websocket_connect(path) as ws:
        saved = ws.receive_json()["next_cursor"]
    read = {"action": "navigate", "target": d.portal}
    for _ in range(501):
        for task in ("one", "two"):
            assert d.policy.evaluate(task, read).decision == "ALLOW"
    assert len(d.client.get(path, params={"after": saved, "limit": 100}).json()["events"]) == 100
    barrier = Barrier(2, timeout=8)

    def write_during_replay():
        barrier.wait()
        with closing(sqlite3.connect(d.path)) as db:
            assert Policy(db).evaluate("one", read).decision == "ALLOW"

    received = []
    sizes = []
    with ThreadPoolExecutor(max_workers=1) as worker, d.client.websocket_connect(
        f"{path}?after={saved}&limit=100"
    ) as ws:
        writer = worker.submit(write_during_replay)
        while len(received) < 502:
            batch = ws.receive_json()
            if not received:
                barrier.wait()
                writer.result(8)
            received.extend(batch["events"])
            sizes.append(len(batch["events"]))
            ws.send_json({"ack": batch["next_cursor"]})
        # Already at the tail: a later commit arrives on the same subscription.
        d.policy.evaluate("one", read)
        tail = ws.receive_json()
        assert [e["cursor"] for e in tail["events"]] == [saved + 503]
    expected = d.db.execute("""SELECT event_id FROM aegis_event WHERE task_id='one'
                               AND cursor>? AND cursor<=? ORDER BY cursor""", (saved, saved + 502))
    assert [e["event_id"] for e in received] == [row[0] for row in expected]
    assert len({e["event_id"] for e in received}) == 502
    assert {e["task_id"] for e in received} == {"one"}
    assert [e["cursor"] for e in received] == list(range(saved + 1, saved + 503))
    assert sizes == [100, 100, 100, 100, 100, 2]


def test_history_and_websocket_reauthorize_and_never_hold_writer(dashboard):
    d = dashboard
    assert d.client.get("/tasks/two/events").status_code == 403
    with pytest.raises(WebSocketDisconnect):
        with d.client.websocket_connect("/tasks/two/events"):
            pytest.fail("cross-task stream accepted")
    with pytest.raises(WebSocketDisconnect):
        with d.client.websocket_connect("/tasks/one/events", headers={"origin": d.portal}):
            pytest.fail("cross-origin stream accepted")
    path = "/tasks/one/events"
    with d.client.websocket_connect(path) as disconnected:
        assert disconnected.receive_json()["events"]
    with d.client.websocket_connect(path) as slow:
        batch = slow.receive_json()  # No ACK during kill and cleanup.
        for _ in range(2):
            response = d.client.post("/tasks/one/control", json={"command": "kill", "request_id": "retry-stop"})
            assert response.json()["status"] == "stopping"
        d.store.life.acknowledge_drained()
        assert d.client.get("/tasks/one/control").json()["cleanup"] == "confirmed"
        d.sessions.revoke(d.token)
        slow.send_json({"ack": batch["next_cursor"]})
        with pytest.raises(WebSocketDisconnect):
            slow.receive_json()
    with closing(d.store.connect()) as db:
        transitions = [e for e in events.page(db, "one")["events"] if e["code"] == "STOPPING"]
        assert len(transitions) == 1 and transitions[0]["request_id"] == hashlib.sha256(b"retry-stop").hexdigest()
    assert d.client.get(path).status_code == 401


def test_rollback_publishes_nothing(dashboard):
    d = dashboard
    before = d.client.get("/tasks/one/events").json()
    with pytest.raises(RuntimeError):
        with d.store.life.write() as db:
            db.execute("UPDATE aegis_control SET phase='paused' WHERE task='one'")
            events.append(db, "one", "task", "PAUSED")
            assert d.client.get("/tasks/one/events").json() == before
            raise RuntimeError("roll back")
    assert d.client.get("/tasks/one/control").json()["status"] == "active"
    assert d.client.get("/tasks/one/events").json() == before


def test_redaction_at_storage_history_stream_and_recovery(dashboard):
    d = dashboard
    markers = ["SYNTH_INVOICE_BYTES", "SYNTH_FIELD_VALUE", "SYNTH_QUERY", "SYNTH_EXCEPTION",
               "SYNTH_AUTH_HEADER", "SYNTH_REQUEST_ID", d.token, d.csrf]

    def fail(action):
        raise RuntimeError(markers[3])

    runner = RunnerContext("one", lambda: "active", None, fail)
    gateway = ActionGateway(d.policy)
    failed = gateway.dispatch(runner, {"action": "navigate", "target": d.portal + "/?key=" + markers[2]})
    assert failed.execution == "failed"
    rejected = gateway.dispatch(runner, {"action": "attach", "file_id": markers[0], "value": markers[1]})
    assert rejected.reason == "INVALID_PROPOSAL"
    waiting = gateway.dispatch(runner, {"action": "submit_claim", "target": d.portal + "/claim"})
    assert waiting.decision == "APPROVAL_REQUIRED"
    hdr = {"authorization": "Bearer " + markers[4]}
    response = d.client.post("/tasks/one/control", headers=hdr,
                             json={"command": "pause", "request_id": markers[5]})
    assert response.status_code == 200
    d.client.post("/tasks/one/control", json={"command": "resume", "request_id": "resuming"})
    invalid = d.client.get("/tasks/one/events?after=" + markers[2])
    assert invalid.status_code == 422
    history = d.client.get("/tasks/one/events").json()
    with d.client.websocket_connect("/tasks/one/events") as ws:
        live = ws.receive_json()
    assert live == history
    assert any(e["code"] == "EXECUTOR_FAILED" and e["action_id"] == failed.action_id for e in live["events"])
    resolve = events.resolve_updates(d.store, "one")
    assert any(s["guidance"] == "WAIT_FOR_APPROVAL" and s["action_id"] == waiting.action_id
               for s in resolve["signals"])
    with closing(d.store.connect()) as db:
        persisted = list(db.execute("SELECT * FROM aegis_event"))
        database = "\n".join(db.iterdump())
    for surface in (persisted, database, response.json(), invalid.json(), history, live, resolve):
        assert all(secret not in json.dumps(surface) for secret in markers)


def test_failed_event_insert_rolls_back_control_and_receipt(dashboard):
    d = dashboard
    d.db.execute("""CREATE TRIGGER simulate_disk_error BEFORE INSERT ON aegis_event
                    WHEN NEW.code='STOPPING' BEGIN SELECT RAISE(ABORT, 'test failure'); END""")
    cmd = {"request_id": "kill-once", "command": "kill"}
    with pytest.raises(sqlite3.IntegrityError):
        d.client.post("/tasks/one/control", json=cmd)
    assert d.store.life.current("one") == ("active", 0)
    assert d.db.execute("SELECT count(*) FROM aegis_command").fetchone()[0] == 0
    assert d.policy.evaluate("one", {"action": "navigate", "target": d.portal}).decision == "ALLOW"
    d.db.execute("DROP TRIGGER simulate_disk_error")
    assert d.client.post("/tasks/one/control", json=cmd).json()["status"] == "stopping"


def test_existing_database_and_increment_four_receipt_survive_upgrade(dashboard):
    d = dashboard
    # Construct the persisted pre-event shape, including a receipt for a resumed task.
    d.db.execute("DROP TABLE aegis_event")
    receipt = '{"request_id":"legacy","command":"pause"}'
    d.db.execute("INSERT INTO aegis_command VALUES (?,?,?)", ("one", "legacy", receipt))
    d.db.commit()
    restored = Approvals(d.path)
    assert restored.life.current("one") == ("active", 0)
    assert d.client.post("/tasks/one/control", json=json.loads(receipt)).json()["status"] == "active"
    assert d.client.get("/tasks/one/events").json() == {"events": [], "next_cursor": 0}
    assert d.policy.evaluate("one", {"action": "navigate", "target": d.portal}).decision == "ALLOW"
    assert d.client.get("/tasks/one/events").json()["next_cursor"] == 1
