"""Exercise SENTINEL's recording adapter against native controls on a local warranty page."""

import os
import sqlite3
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from unittest.mock import patch

import pytest
from playwright.sync_api import sync_playwright

from backend.aegis.controls import PageControls
from backend.aegis.gateway import ActionGateway, RecordingExecutor, RunnerContext
from backend.aegis.policy import PageAction, Policy, TaskPermissions


PORTAL_HTML = b"""<!doctype html>
<title>Synthetic headphones warranty portal</title>
<base href="/warranty/">
<form id="claim" method="post" action="claims"></form>
<form id="feedback" action="https://feedback.invalid/">
  <button id="continue" form="claim">Continue</button>
</form>
<button id="help" type="button">Submit warranty claim</button>
"""


@pytest.fixture(scope="module")
def portal_origin():
    class PortalHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(PORTAL_HTML)))
            self.end_headers()
            self.wfile.write(PORTAL_HTML)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), PortalHandler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.getenv("AEGIS_CHROMIUM_EXECUTABLE"))
        try:
            yield browser
        finally:
            browser.close()


@pytest.fixture
def portal(browser, portal_origin):
    page = browser.new_page()
    try:
        page.goto(portal_origin + "/headphones")
        with closing(sqlite3.connect(":memory:")) as db:
            policy = Policy(db)
            policy.register(TaskPermissions(
                task_id="headphones", origins={portal_origin: {"actions": ["read", "submit_claim"]}},
            ))
            context = RunnerContext(
                task_id="headphones", state=lambda: "active",
                controls=PageControls(page), execute=RecordingExecutor(),
            )
            with patch.object(policy, "evaluate", wraps=policy.evaluate) as evaluated:
                yield page, context, ActionGateway(policy), evaluated
    finally:
        page.close()


def test_recording_adapter_reads_the_observed_page_once(portal, portal_origin):
    _, context, gateway, evaluated = portal
    target = portal_origin + "/headphones"
    result = gateway.dispatch(context, {"action": "read", "target": target})

    assert (result.decision, result.reason, len(context.execute.calls)) == (
        "ALLOW", "WITHIN_TASK_PERMISSIONS", 1,
    )
    action = PageAction(action="read", target=target)
    evaluated.assert_called_with("headphones", action)
    assert context.execute.calls == [action]


def test_continue_uses_live_owner_and_changed_formaction(portal, portal_origin):
    page, context, gateway, evaluated = portal
    button = page.locator("#continue")
    ref = context.controls.capture(button.element_handle())
    proposal = {"action": "click", "control_id": ref}

    result = gateway.dispatch(context, proposal)
    assert (result.decision, result.reason, len(context.execute.calls)) == (
        "APPROVAL_REQUIRED", "CLAIM_SUBMISSION_REQUIRES_APPROVAL", 0,
    )
    evaluated.assert_called_with(
        "headphones", PageAction(action="submit_claim", target=portal_origin + "/warranty/claims"),
    )

    override = "https://unauthorized.invalid/claims"
    button.evaluate("(button, url) => button.setAttribute('formaction', url)", override)
    result = gateway.dispatch(context, proposal)
    assert (result.decision, result.reason, len(context.execute.calls)) == (
        "BLOCK", "ORIGIN_NOT_ALLOWED", 0,
    )
    evaluated.assert_called_with("headphones", PageAction(action="submit_claim", target=override))


@pytest.mark.parametrize(("override", "target_path"), [
    ("replacement", "/warranty/replacement"),
    ("", "/headphones"),
])
def test_native_submitter_resolves_relative_and_empty_overrides(portal, portal_origin, override, target_path):
    page, context, gateway, evaluated = portal
    button = page.locator("#continue")
    ref = context.controls.capture(button.element_handle())
    button.evaluate("(button, url) => button.setAttribute('formaction', url)", override)

    result = gateway.dispatch(context, {"action": "click", "control_id": ref})
    assert (result.decision, result.reason, len(context.execute.calls)) == (
        "APPROVAL_REQUIRED", "CLAIM_SUBMISSION_REQUIRES_APPROVAL", 0,
    )
    evaluated.assert_called_with(
        "headphones", PageAction(action="submit_claim", target=portal_origin + target_path),
    )


@pytest.mark.parametrize(("selector", "replace"), [("#help", False), ("#continue", True)])
def test_ambiguous_or_replaced_control_never_dispatches(portal, selector, replace):
    page, context, gateway, _ = portal
    control = page.locator(selector)
    ref = context.controls.capture(control.element_handle())
    if replace:
        control.evaluate("element => element.replaceWith(element.cloneNode(true))")

    result = gateway.dispatch(context, {"action": "click", "control_id": ref})
    assert (result.decision, result.reason, len(context.execute.calls)) == (
        "BLOCK", "CONTROL_UNRESOLVED", 0,
    )
