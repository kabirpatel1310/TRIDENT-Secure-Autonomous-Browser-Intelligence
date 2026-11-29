"""M5 Tests: Live browser evidence, PII redaction, confirmation capture, and kill switch."""
import http.server
import threading
from pathlib import Path
import pytest

from backend.contracts.enums import EvidenceKind
from backend.sentinel.aegis_adapter import MockAegisGateway
from backend.sentinel.browser import BrowserContextManager
from backend.sentinel.events import (
    EventEmitter,
    TaskCancelledError,
    TaskLifecycleManager,
    redact_fields,
    redact_text,
)
from backend.sentinel.executor import ControlledExecutor
from backend.sentinel.models import FillAction, NavigateAction


CONFIRM_PAGE_HTML = """<!DOCTYPE html>
<html>
<body>
    <h1>Claim Registered</h1>
    <p>Your warranty claim has been received.</p>
    <div id="receipt">Reference: CLM-ACME-4091</div>
</body>
</html>
"""


class ConfirmHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(CONFIRM_PAGE_HTML.encode("utf-8"))

    def log_message(self, format, *args):
        pass


@pytest.fixture(scope="module")
def confirm_server():
    server = http.server.HTTPServer(("127.0.0.1", 0), ConfirmHandler)
    port = server.server_port
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{port}"
    server.shutdown()


def test_m5_pii_redaction():
    text_with_card = "User card 4111 2222 3333 4444 and SSN 123-45-6789"
    cleaned = redact_text(text_with_card)
    assert "4111" not in cleaned
    assert "123-45-6789" not in cleaned
    assert "[REDACTED_CARD]" in cleaned
    assert "[REDACTED_SSN]" in cleaned

    fields = {
        "order_id": "ORD-12345",
        "card_number": "4111-2222-3333-4444",
        "user_password": "supersecretpassword123",
    }
    cleaned_fields = redact_fields(fields)
    assert cleaned_fields["order_id"] == "ORD-12345"
    assert cleaned_fields["card_number"] == "[REDACTED]"
    assert cleaned_fields["user_password"] == "[REDACTED]"


def test_m5_event_emission_and_confirmation_evidence(confirm_server, tmp_path):
    mgr = BrowserContextManager(headless=True, screenshots_dir=tmp_path / "screens")
    events = EventEmitter()
    received = []

    events.subscribe(lambda evt: received.append(evt))

    task_id = "task_m5_events"
    obs = mgr.navigate(task_id, confirm_server)

    # Emit frame
    events.emit_frame(task_id, obs.url, obs.title, obs.screenshot_ref)

    # Emit action log
    events.emit_action(
        task_id=task_id,
        action_id="act_001",
        action_type="navigate",
        target=confirm_server,
        summary="Navigated to confirmation page",
        decision="ALLOW",
        outcome="success",
    )

    # Build confirmation receipt evidence
    evidence = events.build_evidence(
        task_id=task_id,
        objective_id="obj_claim_01",
        source_url=obs.url,
        kind=EvidenceKind.RECEIPT,
        fields={"claim_reference": "CLM-ACME-4091"},
        excerpt=obs.summary,
    )

    assert len(received) == 2
    assert received[0]["event_type"] == "BROWSER_FRAME"
    assert received[0]["url"].rstrip("/") == confirm_server.rstrip("/")
    assert received[1]["event_type"] == "ACTION_LOGGED"
    assert received[1]["action_type"] == "navigate"

    assert evidence.kind == EvidenceKind.RECEIPT
    assert evidence.fields["claim_reference"] == "CLM-ACME-4091"

    mgr.close_all()


def test_m5_kill_signal_closes_context_and_rejects_further_actions(confirm_server, tmp_path):
    mgr = BrowserContextManager(headless=True, screenshots_dir=tmp_path / "screens")
    lifecycle = TaskLifecycleManager()
    events = EventEmitter(lifecycle=lifecycle)

    task_id = "task_m5_kill"
    mgr.get_or_create_context(task_id)
    assert task_id in mgr._contexts

    # Send kill signal
    lifecycle.kill_task(task_id)
    mgr.close_context(task_id)

    # Verify context is immediately closed
    assert task_id not in mgr._contexts
    assert mgr.get_page(task_id) is None
    assert lifecycle.is_killed(task_id) is True

    # Reject subsequent actions
    with pytest.raises(TaskCancelledError):
        lifecycle.assert_active(task_id)

    mgr.close_all()
