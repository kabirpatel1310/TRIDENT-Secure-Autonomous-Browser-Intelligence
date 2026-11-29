"""M1 Tests: Browser foundation, isolated contexts, DOM & accessibility observation."""
import http.server
import socket
import threading
from pathlib import Path
import pytest

from backend.sentinel.browser import BrowserContextManager
from backend.sentinel.contracts import Observation


SAMPLE_HTML = """<!DOCTYPE html>
<html>
<head>
    <title>Acme Warranty Portal</title>
</head>
<body>
    <h1>Submit a Claim</h1>
    <p>Please enter your order details below to register your product replacement claim.</p>
    <form action="/claim/submit" method="POST">
        <label for="order_id">Order Number:</label>
        <input type="text" id="order_id" name="order_id" placeholder="ORD-12345" value="ORD-99999" />

        <label for="claim_reason">Reason for Claim:</label>
        <textarea id="claim_reason" name="claim_reason">Defective hinge</textarea>

        <button type="submit" id="submit_btn" name="submit">Submit Claim</button>
    </form>
    <a href="/terms" id="terms_link">Warranty Terms</a>
</body>
</html>
"""


class SimpleHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(SAMPLE_HTML.encode("utf-8"))

    def log_message(self, format, *args):
        pass  # quiet test logs


@pytest.fixture(scope="module")
def local_server():
    server = http.server.HTTPServer(("127.0.0.1", 0), SimpleHandler)
    port = server.server_port
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{port}"
    server.shutdown()


def test_m1_isolated_contexts_and_observation(local_server, tmp_path):
    manager = BrowserContextManager(headless=True, screenshots_dir=tmp_path / "screenshots")
    try:
        task_id_1 = "task_claim_001"
        obs1 = manager.navigate(task_id_1, local_server)

        # Check observation structure
        assert isinstance(obs1, Observation)
        assert obs1.task_id == task_id_1
        assert obs1.url.startswith("http://127.0.0.1")
        assert obs1.title == "Acme Warranty Portal"
        assert "Submit a Claim" in obs1.summary
        assert "ORD-99999" in obs1.summary or "Order Number" in obs1.summary

        # Check interactive elements
        element_names = [e.name for e in obs1.elements]
        element_roles = [e.role for e in obs1.elements]
        assert any("order_id" in n or "ORD" in n for n in element_names)
        assert "textbox" in element_roles
        assert "button" in element_roles
        assert "link" in element_roles

        # Check screenshot
        assert obs1.screenshot_ref is not None
        assert Path(obs1.screenshot_ref).exists()

        # Check isolation: separate context for task 2
        task_id_2 = "task_claim_002"
        ctx2, page2, _ = manager.get_or_create_context(task_id_2)
        assert ctx2 != manager._contexts[task_id_1]
        assert page2 != manager._pages[task_id_1]

        # Close task 1 context and verify task 2 is untouched
        manager.close_context(task_id_1)
        assert task_id_1 not in manager._contexts
        assert task_id_2 in manager._contexts
        assert page2.is_closed() is False

    finally:
        manager.close_all()
