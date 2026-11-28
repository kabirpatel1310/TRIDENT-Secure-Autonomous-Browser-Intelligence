"""REAL integration tests. Skipped (never "passed") unless explicitly enabled against the real modules.

  $env:RESOLVE_LIVE = "1"
  $env:RESOLVE_AEGIS = "their_pkg.aegis:make_port"; $env:RESOLVE_SENTINEL = "their_pkg.sentinel:make_port"
  $env:RESOLVE_LIVE_ORIGIN = "http://localhost:3000"     # the running sandbox
  python -m pytest backend/resolve/tests/live -v -rs

Prerequisites: sandbox site running, Chromium installed, Ollama running (if intelligence is enabled).
A filing run needs a human approval click, so it is covered by INTEGRATION_RUNBOOK.md, not by this file.
"""
import os
import time
import uuid

import pytest
from fastapi.testclient import TestClient

from backend.resolve.shared_app import create_app

pytestmark = pytest.mark.skipif(
    os.environ.get("RESOLVE_LIVE") != "1",
    reason="live integration disabled: set RESOLVE_LIVE=1 with real RESOLVE_AEGIS / RESOLVE_SENTINEL adapters")
ORIGIN = os.environ.get("RESOLVE_LIVE_ORIGIN", "http://localhost:3000")
DRAFT_ENV = ("RESOLVE_LIVE_PRODUCT", "RESOLVE_LIVE_ORDER_ID", "RESOLVE_LIVE_PURCHASE_DATE", "RESOLVE_LIVE_REMEDY")


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    env = {**os.environ, "RESOLVE_DB": str(tmp_path_factory.mktemp("live") / "resolve-live.db")}
    with TestClient(create_app(env)) as c:
        yield c


def poll(client, tid, done, timeout=180):
    end = time.time() + timeout
    while time.time() < end:
        snap = client.get(f"/v1/tasks/{tid}").json()
        if done(snap):
            return snap
        time.sleep(1)
    pytest.fail(f"timed out; last state={snap['state']} error={snap.get('error_code')}")


def new_task(client, goal="prepare_draft"):
    body = {"request_id": f"live-{uuid.uuid4().hex[:10]}", "goal": goal,
            "complaint": "My headphones stopped working two months after purchase."}
    return client.post("/v1/tasks", json=body).json()["task_id"]


def test_read_policy_returns_real_url_and_excerpt(client):
    tid = new_task(client)
    poll(client, tid, lambda s: any(m["kind"] == "read_policy" and m["status"] == "done" for m in s["milestones"]))
    ev = [e for e in client.get(f"/v1/tasks/{tid}/evidence").json() if e["kind"] == "page_excerpt"]
    assert ev, "no policy evidence reached the dashboard endpoint"
    e = ev[0]
    assert e["accepted"] and e["execution_mode"] == "live"
    assert e["source_url"].startswith(ORIGIN) and e["excerpt"] and e["excerpt"].strip()


def test_draft_run_saves_and_verifies_reopened_draft_without_submitting(client):
    missing = [k for k in DRAFT_ENV if not os.environ.get(k)]
    if missing:
        pytest.skip("set " + ", ".join(missing) + " to match the seeded sandbox order")
    facts = dict(zip(("product_name", "order_id", "purchase_date", "requested_remedy"),
                     (os.environ[k] for k in DRAFT_ENV)))
    tid = new_task(client)
    for _ in range(8):
        snap = poll(client, tid, lambda s: s["state"] != "executing" and s["state"] != "planning")
        if snap["question"] is None:
            break
        client.put(f"/v1/tasks/{tid}/answers/{snap['question']['question_id']}",
                   json={"value": facts[snap["question"]["field"]]})
    snap = poll(client, tid, lambda s: s["state"] in ("completed", "failed", "outcome_uncertain", "killed"), 300)
    assert snap["state"] == "completed" and snap["verified_outcome"] == "draft_saved", snap
    drafts = [e for e in client.get(f"/v1/tasks/{tid}/evidence").json() if e["kind"] == "draft_view"]
    assert drafts and drafts[-1]["accepted"] and drafts[-1]["execution_mode"] == "live"
    svc = client.app.state.resolve_service
    kinds = {r["kind"] for r in svc.store.all("SELECT kind FROM resolve_objectives WHERE task_id=?", (tid,))}
    assert "submit_claim" not in kinds and "lookup_status" not in kinds
