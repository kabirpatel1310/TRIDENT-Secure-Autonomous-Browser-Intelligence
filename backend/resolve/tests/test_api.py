from fastapi.testclient import TestClient

from backend.contracts import examples as ex
from backend.resolve.api import build_app
from .conftest import make


def client():
    svc, *_ = make()
    return TestClient(build_app(svc, autorun=False)), svc


def test_create_retry_and_conflict():
    c, _ = client()
    a = c.post("/v1/tasks", json=ex.ACCEPTED_TASK_CREATE)
    b = c.post("/v1/tasks", json=ex.ACCEPTED_TASK_CREATE)
    assert a.status_code == 200 and a.json()["task_id"] == b.json()["task_id"]
    conflict = c.post("/v1/tasks", json={**ex.ACCEPTED_TASK_CREATE, "complaint": "changed"})
    assert conflict.status_code == 409 and conflict.json()["code"] == "request_id_conflict"


def test_invalid_message_is_422_and_redacted():
    c, _ = client()
    r = c.post("/v1/tasks", json=ex.REJECTED_TASK_CREATE)
    assert r.status_code == 422 and r.json()["code"] == "invalid_message"
    assert "delete_everything" not in r.text


def test_snapshot_and_events_endpoints():
    c, svc = client()
    tid = c.post("/v1/tasks", json=ex.ACCEPTED_TASK_CREATE).json()["task_id"]
    svc.run(tid)
    snap = c.get(f"/v1/tasks/{tid}").json()
    ev = c.get(f"/v1/tasks/{tid}/events", params={"after": 0}).json()
    assert snap["last_seq"] == ev[-1]["seq"]
    assert snap["evidence"][0]["source_url"].startswith("http://localhost:3000/")
    assert c.get("/v1/tasks/nope").status_code == 404
