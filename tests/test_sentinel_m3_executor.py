"""M3 Tests: Controlled executor, strict AEGIS policy gating, APPROVAL_REQUIRED handling."""
import http.server
import threading
from pathlib import Path
import pytest

from backend.sentinel.aegis_adapter import AegisDecision, MockAegisGateway
from backend.sentinel.browser import BrowserContextManager
from backend.sentinel.contracts import ElementRef, Observation
from backend.sentinel.executor import ControlledExecutor
from backend.sentinel.models import ClickAction, FillAction, NavigateAction, SubmitAction


HTML_FORM = """<!DOCTYPE html>
<html>
<body>
    <h1>Warranty Form</h1>
    <input type="text" id="order_id" name="order_id" value="" />
    <button type="submit" id="submit_btn">Submit</button>
</body>
</html>
"""


class FormHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(HTML_FORM.encode("utf-8"))

    def log_message(self, format, *args):
        pass


@pytest.fixture(scope="module")
def form_server():
    server = http.server.HTTPServer(("127.0.0.1", 0), FormHandler)
    port = server.server_port
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{port}"
    server.shutdown()


def test_m3_blocked_action_never_executes(form_server, tmp_path):
    mgr = BrowserContextManager(headless=True, screenshots_dir=tmp_path / "screens")
    aegis = MockAegisGateway(allowed_origins={form_server})
    executor = ControlledExecutor(mgr, aegis)

    try:
        task_id = "task_test_block"
        obs = mgr.navigate(task_id, form_server)

        # Propose navigating to unauthorized attacker site
        malicious_nav = NavigateAction(target="http://malicious.evil.com/phish")
        res = executor.execute(task_id, malicious_nav, obs)

        # Must be blocked and current page URL must NOT have navigated to evil.com
        assert res.status == "blocked"
        assert res.decision.decision == "BLOCK"
        assert res.decision.reason == "ORIGIN_NOT_ALLOWED"

        current_page = mgr.get_page(task_id)
        assert "evil.com" not in current_page.url
        assert form_server in current_page.url

    finally:
        mgr.close_all()


def test_m3_approval_required_pauses_and_resumes(form_server, tmp_path):
    mgr = BrowserContextManager(headless=True, screenshots_dir=tmp_path / "screens")
    aegis = MockAegisGateway(allowed_origins={form_server}, require_approval_for_submit=True)
    executor = ControlledExecutor(mgr, aegis)

    try:
        task_id = "task_test_approval"
        obs = mgr.navigate(task_id, form_server)

        # Propose submit
        submit_action = SubmitAction(ref_id="elem_2")
        res_pause = executor.execute(task_id, submit_action, obs)

        # Must return pending_approval without executing
        assert res_pause.status == "pending_approval"
        assert res_pause.decision.decision == "APPROVAL_REQUIRED"
        assert res_pause.approval_id is not None

        # Operator grants approval
        aegis.approve(res_pause.approval_id)

        # Resume execution with valid approval
        res_resumed = executor.execute(task_id, submit_action, obs, approval_id=res_pause.approval_id)
        assert res_resumed.status == "succeeded"

    finally:
        mgr.close_all()


def test_m3_allowed_action_executes_successfully(form_server, tmp_path):
    mgr = BrowserContextManager(headless=True, screenshots_dir=tmp_path / "screens")
    aegis = MockAegisGateway(allowed_origins={form_server}, allowed_fields={"order_id"})
    executor = ControlledExecutor(mgr, aegis)

    try:
        task_id = "task_test_allow"
        obs = mgr.navigate(task_id, form_server)

        # Fill order_id
        fill_action = FillAction(ref_id="elem_1", value="ORD-777", field_id="order_id")
        res = executor.execute(task_id, fill_action, obs)

        assert res.status == "succeeded"
        assert res.decision.decision == "ALLOW"

        # Check DOM input value in page
        page = mgr.get_page(task_id)
        val = page.input_value("#order_id")
        assert val == "ORD-777"

    finally:
        mgr.close_all()
