from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from main import MAX_UPLOAD_BYTES, create_app  # noqa: E402


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("MOCK_STEP_DELAY_SECONDS", "0.02")
    monkeypatch.setenv("MOCK_SCENARIO", "normal")
    db_file = tmp_path / "test_trident.db"
    app = create_app(db_path=str(db_file))
    with TestClient(app) as tc:
        yield tc


def wait_for_status(client: TestClient, task_id: str, targets: set[str], timeout: float = 5.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        res = client.get(f"/tasks/{task_id}")
        assert res.status_code == 200
        payload = res.json()
        if payload["task"]["status"] in targets:
            return payload
        time.sleep(0.05)
    pytest.fail(f"Timed out waiting for status in {targets}")


def test_validation_rejects_short_grievance_and_bad_files(client: TestClient):
    res = client.post("/tasks", data={"grievance": "too short"})
    assert res.status_code == 400

    res = client.post(
        "/tasks",
        data={"grievance": "Headphones stopped working after 3 months, bought for INR 4999."},
        files={"invoice": ("malware.exe", b"MZ...", "application/octet-stream")},
    )
    assert res.status_code == 400

    res = client.post(
        "/tasks",
        data={"grievance": "Headphones stopped working after 3 months, bought for INR 4999."},
        files={"invoice": ("invoice.pdf", b"fake", "text/plain")},
    )
    assert res.status_code == 400

    oversized = b"a" * (MAX_UPLOAD_BYTES + 1)
    res = client.post(
        "/tasks",
        data={"grievance": "Headphones stopped working after 3 months, bought for INR 4999."},
        files={"invoice": ("big.pdf", oversized, "application/pdf")},
    )
    assert res.status_code == 400


def test_full_normal_flow_approve_replay_and_redacted_report(client: TestClient):
    res = client.post(
        "/tasks",
        data={
            "grievance": (
                "My StudioSound headphones bought for INR 4999 three months ago "
                "stopped charging. Contact me at buyer@example.com or order ORD-99481201."
            )
        },
        files={"invoice": ("my_receipt.pdf", b"%PDF-1.4 mock invoice", "application/pdf")},
    )
    assert res.status_code == 201
    task = res.json()
    task_id = task["id"]
    assert task["invoice_file_id"].startswith("inv_")
    assert "my_receipt" not in task["invoice_file_id"]

    detail = wait_for_status(client, task_id, {"AWAITING_APPROVAL"})
    events = detail["events"]
    seqs = [e["seq"] for e in events]
    assert seqs == list(range(1, len(seqs) + 1))

    approval_evt = next(e for e in events if e["type"] == "approval_requested")
    approval_id = approval_evt["data"]["approval_id"]

    # Screenshot exists and serves PNG
    shot_id = detail["task"]["latest_screenshot_id"]
    assert shot_id is not None
    shot_res = client.get(f"/files/screenshots/{shot_id}")
    assert shot_res.status_code == 200
    assert shot_res.headers["content-type"] == "image/png"

    # Approve once
    app_res = client.post(
        f"/tasks/{task_id}/approval",
        json={"approval_id": approval_id, "decision": "approve"},
    )
    assert app_res.status_code == 200

    # Replay must return 409
    replay_res = client.post(
        f"/tasks/{task_id}/approval",
        json={"approval_id": approval_id, "decision": "approve"},
    )
    assert replay_res.status_code == 409

    final = wait_for_status(client, task_id, {"COMPLETED"})
    assert final["task"]["claim_reference"] == "WR-2026-10482"
    assert final["task"]["outcome"] == "SUBMITTED"

    # Report is redacted
    rep_res = client.get(f"/tasks/{task_id}/report")
    assert rep_res.status_code == 200
    report = rep_res.json()
    assert report["claim_reference"] == "WR-2026-10482"
    assert report["outcome"] == "SUBMITTED"
    assert len(report["blocked_actions"]) == 1
    assert len(report["recovered_errors"]) == 1
    assert "buyer@example.com" not in report["task"]["grievance"]
    assert "[REDACTED_EMAIL]" in report["task"]["grievance"]
    assert "ORD-99481201" not in str(report["timeline"])

    # PDF report export is valid multi-page PDF
    pdf_res = client.get(f"/tasks/{task_id}/report.pdf")
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"
    assert pdf_res.content.startswith(b"%PDF-")
    assert len(pdf_res.content) > 5000

    # WebSocket after_seq replay
    all_count = len(final["events"])
    after_n = max(1, all_count - 3)
    with client.websocket_connect(f"/tasks/{task_id}/events?after_seq={after_n}") as ws:
        replayed = []
        for _ in range(all_count - after_n):
            replayed.append(ws.receive_json())
        assert [e["seq"] for e in replayed] == list(range(after_n + 1, all_count + 1))


def test_kill_stops_task_and_rejects_subsequent_approval(client: TestClient):
    res = client.post(
        "/tasks",
        data={
            "grievance": "Wireless headphones left earcup failed after 3 months under warranty."
        },
    )
    assert res.status_code == 201
    task_id = res.json()["id"]

    detail = wait_for_status(client, task_id, {"AWAITING_APPROVAL"})
    approval_id = next(
        e["data"]["approval_id"] for e in detail["events"] if e["type"] == "approval_requested"
    )

    kill_res = client.post(f"/tasks/{task_id}/control", json={"action": "kill"})
    assert kill_res.status_code == 200

    killed = wait_for_status(client, task_id, {"KILLED"})
    event_types = [e["type"] for e in killed["events"]]
    assert "kill_confirmed" in event_types
    assert "control_ack" in event_types

    late_app = client.post(
        f"/tasks/{task_id}/approval",
        json={"approval_id": approval_id, "decision": "approve"},
    )
    assert late_app.status_code == 409


def test_reject_approval_fails_without_submission(client: TestClient):
    res = client.post(
        "/tasks",
        data={
            "grievance": "Headphones Bluetooth disconnects every 2 minutes, purchased 3 months ago."
        },
    )
    assert res.status_code == 201
    task_id = res.json()["id"]

    detail = wait_for_status(client, task_id, {"AWAITING_APPROVAL"})
    approval_id = next(
        e["data"]["approval_id"] for e in detail["events"] if e["type"] == "approval_requested"
    )

    rej_res = client.post(
        f"/tasks/{task_id}/approval",
        json={"approval_id": approval_id, "decision": "reject"},
    )
    assert rej_res.status_code == 200

    failed = wait_for_status(client, task_id, {"FAILED"})
    assert failed["task"]["outcome"] == "FAILED"
    assert failed["task"]["claim_reference"] is None
