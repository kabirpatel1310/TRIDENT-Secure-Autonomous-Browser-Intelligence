"""M4 Tests: Reliability, layout drift recovery, bounded retries, and duplicate submission guard."""
import http.server
import threading
from pathlib import Path
import pytest

from backend.sentinel.aegis_adapter import MockAegisGateway
from backend.sentinel.browser import BrowserContextManager
from backend.sentinel.contracts import ElementRef, Observation
from backend.sentinel.executor import ControlledExecutor
from backend.sentinel.models import ClickAction, FillAction, NavigateAction, SubmitAction
from backend.sentinel.reliability import FailureEvidence, ReliableExecutor


DYNAMIC_FORM_HTML = """<!DOCTYPE html>
<html>
<body>
    <h1>Warranty Form</h1>
    <!-- Changed layout: field renamed from order_id to order_ref -->
    <label for="order_ref">Order Reference</label>
    <input type="text" id="order_ref" name="order_ref" />
    <button type="submit" id="submit_claim_btn">Submit Claim</button>
</body>
</html>
"""


class DynamicHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(DYNAMIC_FORM_HTML.encode("utf-8"))

    def log_message(self, format, *args):
        pass


@pytest.fixture(scope="module")
def dynamic_server():
    server = http.server.HTTPServer(("127.0.0.1", 0), DynamicHandler)
    port = server.server_port
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{port}"
    server.shutdown()


def test_m4_missing_selector_recovery(dynamic_server, tmp_path):
    mgr = BrowserContextManager(headless=True, screenshots_dir=tmp_path / "screens")
    aegis = MockAegisGateway(allowed_origins={dynamic_server}, allowed_fields={"order_ref", "order_id"})
    executor = ControlledExecutor(mgr, aegis)
    reliable = ReliableExecutor(executor, max_retries=2)

    try:
        task_id = "task_rel_recovery"
        obs = mgr.navigate(task_id, dynamic_server)

        # Stale action targeting a non-existent element ref elem_old
        stale_fill = FillAction(ref_id="elem_nonexistent", value="ORD-9999", field_id="order_ref")

        res, failure = reliable.execute_with_retry(task_id, stale_fill, obs)
        # Should recover by finding input matching field_id order_ref
        assert res.status == "succeeded"
        assert failure is None

        # Verify page actually has the filled value
        page = mgr.get_page(task_id)
        assert page.input_value("#order_ref") == "ORD-9999"

    finally:
        mgr.close_all()


def test_m4_exhausted_retries_returns_failure_evidence(dynamic_server, tmp_path):
    mgr = BrowserContextManager(headless=True, screenshots_dir=tmp_path / "screens")
    aegis = MockAegisGateway(allowed_origins={dynamic_server})
    executor = ControlledExecutor(mgr, aegis, timeout_ms=1000)
    reliable = ReliableExecutor(executor, max_retries=2)

    try:
        task_id = "task_rel_exhaust"
        obs = mgr.navigate(task_id, dynamic_server)

        # Action targeting an unresolvable element with no match
        impossible_click = ClickAction(ref_id="ghost_button_xyz")
        res, failure = reliable.execute_with_retry(task_id, impossible_click, obs)

        assert res.status == "failed"
        assert failure is not None
        assert isinstance(failure, FailureEvidence)
        assert failure.retry_count == 3  # initial + 2 retries
        assert failure.uncertain_submission is False
        assert dynamic_server in failure.failed_url

    finally:
        mgr.close_all()


def test_m4_never_retries_uncertain_submission(dynamic_server, tmp_path):
    """HARD RULE: Submission errors must NEVER be blindly retried."""
    mgr = BrowserContextManager(headless=True, screenshots_dir=tmp_path / "screens")
    # Aegis requiring approval
    aegis = MockAegisGateway(allowed_origins={dynamic_server}, require_approval_for_submit=False)
    executor = ControlledExecutor(mgr, aegis)
    reliable = ReliableExecutor(executor, max_retries=3)

    try:
        task_id = "task_rel_submission"
        obs = mgr.navigate(task_id, dynamic_server)

        # Submit targeting an invalid selector to simulate submission error
        submit_action = SubmitAction(ref_id="broken_submit_selector")
        res, failure = reliable.execute_with_retry(task_id, submit_action, obs)

        # Must fail immediately without retrying
        assert res.status == "failed"
        assert failure is not None
        assert failure.uncertain_submission is True
        assert failure.retry_count == 1  # Exactly 1 attempt! No retries!
        assert "Uncertain submission" in res.error

    finally:
        mgr.close_all()
