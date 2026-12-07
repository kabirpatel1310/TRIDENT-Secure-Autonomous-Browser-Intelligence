"""M6 Comprehensive Integration Tests: Full sandbox flows and security boundary verification."""
import threading
import time
from pathlib import Path
import pytest
import uvicorn

from backend.contracts.enums import Effect, EvidenceKind, ObjectiveKind, ObjectiveStatus
from backend.contracts.models import ObjectiveRequest
from backend.sentinel.aegis_adapter import MockAegisGateway
from backend.sentinel.browser import BrowserContextManager
from backend.sentinel.planner import MockPlanner
from backend.sentinel.sandbox.app import app as sandbox_app
from backend.sentinel.service import SentinelService


@pytest.fixture(scope="module")
def sandbox_server():
    server_port = 8899
    server_url = f"http://127.0.0.1:{server_port}"
    config = uvicorn.Config(sandbox_app, host="127.0.0.1", port=server_port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    time.sleep(1.2)
    yield server_url
    server.should_exit = True


def test_m6_end_to_end_claim_filing(sandbox_server, tmp_path):
    mgr = BrowserContextManager(headless=True, screenshots_dir=tmp_path / "screens")
    aegis = MockAegisGateway(
        allowed_origins={sandbox_server},
        allowed_fields={"order_id", "claim_reason"},
        allowed_files={"inv_file_001"},
        require_approval_for_submit=True,
    )
    service = SentinelService(browser_mgr=mgr, aegis_client=aegis)

    try:
        task_id = "task_e2e_01"
        service.set_task_context(
            task_id=task_id,
            facts={"order_id": "ORD-APEX-101", "claim_reason": "Broken headband"},
            file_ids=["inv_file_001"],
        )

        # 1. Prepare draft
        req = ObjectiveRequest(
            milestone_id="m1",
            plan_revision=1,
            kind=ObjectiveKind.PREPARE_DRAFT,
            objective=f"Navigate to {sandbox_server}/warranty and fill form",
            scope_ref="scope_1",
            max_actions=5,
            timeout_s=30,
        )
        res1 = service.put_objective(task_id, "obj_01", req)
        assert res1.status in (ObjectiveStatus.SUCCEEDED, ObjectiveStatus.WAITING_APPROVAL)

        # 2. Submit claim
        req_sub = ObjectiveRequest(
            milestone_id="m2",
            plan_revision=1,
            kind=ObjectiveKind.SUBMIT_CLAIM,
            objective="Submit claim",
            scope_ref="scope_1",
            max_actions=3,
            timeout_s=30,
        )
        res_sub = service.put_objective(task_id, "obj_02", req_sub)

        # Must pause for approval
        assert res_sub.status == ObjectiveStatus.WAITING_APPROVAL
        assert res_sub.approval_id is not None

        # Operator approves
        aegis.approve(res_sub.approval_id)

        # Execute approved click
        page = mgr.get_page(task_id)
        with page.expect_response(lambda r: "/claim/submit" in r.url and r.status == 200):
            page.click("#submit_claim_btn")
        obs = mgr.capture_observation(task_id)

        assert "CLM-APEX-8842" in obs.summary
        assert "Claim Registered Successfully" in obs.summary

    finally:
        mgr.close_all()


def test_m6_blocked_unauthorized_navigation(sandbox_server, tmp_path):
    mgr = BrowserContextManager(headless=True, screenshots_dir=tmp_path / "screens")
    aegis = MockAegisGateway(allowed_origins={sandbox_server})
    service = SentinelService(browser_mgr=mgr, aegis_client=aegis)

    try:
        task_id = "task_block_nav"
        req = ObjectiveRequest(
            milestone_id="m1",
            plan_revision=1,
            kind=ObjectiveKind.READ_POLICY,
            objective="Navigate to http://malicious-external-site.com/hack",
            scope_ref="scope_1",
            max_actions=2,
            timeout_s=20,
        )
        res = service.put_objective(task_id, "obj_block", req)
        assert res.status == ObjectiveStatus.BLOCKED
        assert res.error_code == "ORIGIN_NOT_ALLOWED"

    finally:
        mgr.close_all()


def test_m6_layout_drift_variant_recovery(sandbox_server, tmp_path):
    mgr = BrowserContextManager(headless=True, screenshots_dir=tmp_path / "screens")
    aegis = MockAegisGateway(
        allowed_origins={sandbox_server},
        allowed_fields={"order_ref", "order_id"},
        require_approval_for_submit=False,
    )
    service = SentinelService(browser_mgr=mgr, aegis_client=aegis)

    try:
        task_id = "task_drift_01"
        service.set_task_context(task_id=task_id, facts={"order_ref": "ORD-DRIFT-99"})

        req = ObjectiveRequest(
            milestone_id="m1",
            plan_revision=1,
            kind=ObjectiveKind.PREPARE_DRAFT,
            objective=f"Navigate to {sandbox_server}/warranty/drift and fill form",
            scope_ref="scope_1",
            max_actions=3,
            timeout_s=30,
        )
        res = service.put_objective(task_id, "obj_drift", req)
        assert res.status == ObjectiveStatus.SUCCEEDED

        page = mgr.get_page(task_id)
        assert page.input_value("#order_ref") == "ORD-DRIFT-99"

    finally:
        mgr.close_all()


def test_m6_denied_approval_never_executes(sandbox_server, tmp_path):
    mgr = BrowserContextManager(headless=True, screenshots_dir=tmp_path / "screens")
    aegis = MockAegisGateway(allowed_origins={sandbox_server}, require_approval_for_submit=True)
    service = SentinelService(browser_mgr=mgr, aegis_client=aegis)

    try:
        task_id = "task_denied_01"
        mgr.navigate(task_id, f"{sandbox_server}/warranty")

        req = ObjectiveRequest(
            milestone_id="m1",
            plan_revision=1,
            kind=ObjectiveKind.SUBMIT_CLAIM,
            objective="Submit claim without approval",
            scope_ref="scope_1",
            max_actions=2,
            timeout_s=20,
        )
        res = service.put_objective(task_id, "obj_denied", req)
        assert res.status == ObjectiveStatus.WAITING_APPROVAL

        # Never call aegis.approve() -> page remains on /warranty and never submits
        page = mgr.get_page(task_id)
        assert "claim/submit" not in page.url

    finally:
        mgr.close_all()


def test_m6_kill_during_execution_cancels_task(sandbox_server, tmp_path):
    mgr = BrowserContextManager(headless=True, screenshots_dir=tmp_path / "screens")
    service = SentinelService(browser_mgr=mgr)

    try:
        task_id = "task_kill_e2e"
        # Trigger emergency kill
        service.lifecycle.kill_task(task_id)

        req = ObjectiveRequest(
            milestone_id="m1",
            plan_revision=1,
            kind=ObjectiveKind.READ_POLICY,
            objective=f"Navigate to {sandbox_server}/warranty",
            scope_ref="scope_1",
            max_actions=3,
            timeout_s=20,
        )
        res = service.put_objective(task_id, "obj_killed", req)
        assert res.status == ObjectiveStatus.CANCELLED
        assert "cancelled" in res.findings[0].lower()

    finally:
        mgr.close_all()
