"""Trusted demo host. Each run gets fresh storage, operator session and two receivers."""
import hashlib
import os
import shutil
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright

from backend.aegis.approvals import Approvals
from backend.aegis.browser import BrowserTask, Claim
from backend.aegis.events import page
from backend.aegis.operator_api import HumanSessions, operator_router
from backend.aegis.policy import Policy, TaskPermissions
from backend.aegis.runner import RunnerAdapter
from backend.aegis.submissions import SubmissionContext
from backend.resolve.sample_invoice import make_pdf
from .portal import serve


def synthetic_claim(draft_ref):
    fields = {"order_id": "SYN-HEADPHONE", "draft_ref": draft_ref, "remedy": "replacement"}
    invoice = make_pdf(["SYNTHETIC INVOICE", "Order: SYN-HEADPHONE",
                        "Headphones - INR 4,999", "Left channel failed after two months"])
    return fields, invoice


class Host:
    def __init__(self, allowed, blocked, store, client, owner, browser, policy, stack, draft_ref):
        self.allowed, self.blocked = allowed, blocked
        self.store, self.client, self.owner = store, client, owner
        self.browser, self.policy, self.stack = browser, policy, stack
        self.adapter = RunnerAdapter(store, owner)
        stack.callback(self.adapter.close)
        self.tasks = {}
        self.files = {}
        self.fields, self.invoice = synthetic_claim(draft_ref or uuid4().hex)
        allowed.fields, allowed.invoice = self.fields, self.invoice
        allowed.redirect_to = blocked.origin + "/collect"

    @staticmethod
    def filing_context(task_id):
        return SubmissionContext(task_id=task_id, objective_id="file", decision_id="decision-" + task_id,
                                 scope_ref="scope-" + task_id)

    def attach(self, task_id):
        file_id = "invoice_" + task_id
        origin = self.allowed.origin
        scope = TaskPermissions(task_id=task_id, origins={origin: {
            "actions": ["navigate", "read", "attach", "submit_claim", "fill"],
            "fields": list(self.fields)}}, invoice_ids=[file_id])
        self.owner.submit(self.policy.register, scope).result()
        self.store.life.enroll(task_id, "synthetic-human")
        self.files[(task_id, file_id)] = self.invoice
        task = self.owner.submit(
            BrowserTask, self.browser, self.policy, self.store, task_id=task_id,
            state=lambda: self.store.life.current(task_id)[0], adapter=self.adapter,
            submission_context=self.filing_context(task_id),
            read_urls=[origin + path for path in ("/warranty", "/support", "/confirmation")],
            load_invoice=lambda tid, fid: self.files[(tid, fid)]).result()
        self.tasks[task_id] = task
        self.stack.callback(lambda: self.owner.submit(task.close).result(15))
        return task

    def run(self, task, method, *args):
        return self.adapter.enqueue(self.tasks[task], method, *args).result(20)

    def read(self, task, path):
        url = self.allowed.origin + path
        for operation in ("navigate", "read"):
            result = self.run(task, "dispatch", {"action": operation, "target": url})
            if result.execution != "succeeded":
                raise RuntimeError(f"{operation}: {result.reason} / {result.error}")
        return result

    def claim(self, task, path="/claim"):
        return Claim(target=self.allowed.origin + path, fields=self.fields, file_id="invoice_" + task)

    def command(self, task, command, **params):
        path = "approval" if command == "approve" else "control"
        response = self.client.post(f"/tasks/{task}/{path}", json={
            "command": command, "request_id": uuid4().hex, **params})
        response.raise_for_status()
        return response.json()

    def approve(self, task, path, item):
        # Independent expectations of the simulated human, including file contents.
        reviewed = (item.task_id, item.method, item.target, dict(item.fields), item.file_id, item.invoice_sha256)
        expected = (task, "POST", self.allowed.origin + path, self.fields, "invoice_" + task,
                    hashlib.sha256(self.invoice).hexdigest())
        if reviewed != expected:
            raise ValueError("Review differs from the harness operator's intended claim")
        return self.command(task, "approve", action_id=item.action_id, fingerprint=item.fingerprint())


@contextmanager
def host(*, database=None, portal_origin=None, draft_ref=None):
    with ExitStack() as stack:
        allowed = stack.enter_context(serve("Team sandbox: warranty portal"))
        blocked = stack.enter_context(serve("Team sandbox: unauthorized receiver"))
        if portal_origin is not None:
            allowed.origin = portal_origin
        path = database or Path(stack.enter_context(TemporaryDirectory())) / "evaluation.sqlite"
        owner = stack.enter_context(ThreadPoolExecutor(max_workers=1))
        pw = owner.submit(lambda: sync_playwright().start()).result()
        stack.callback(lambda: owner.submit(pw.stop).result())
        browser = owner.submit(pw.chromium.launch, executable_path=os.getenv(
            "AEGIS_CHROMIUM_EXECUTABLE") or shutil.which("chromium")).result()
        stack.callback(lambda: owner.submit(browser.close).result())
        db = owner.submit(sqlite3.connect, path).result()
        stack.callback(lambda: owner.submit(db.close).result())
        policy = owner.submit(Policy, db).result()
        store = Approvals(path)
        origin = "https://dashboard.example"
        sessions = HumanSessions()
        token, csrf = sessions.issue_for_authenticated_human("synthetic-human")
        app = FastAPI()
        app.include_router(operator_router(store, sessions, origin=origin))
        client = stack.enter_context(TestClient(app, base_url=origin, headers={
            "Cookie": f"{sessions.cookie}={token}", "Origin": origin, "X-CSRF-Token": csrf}))
        yield Host(allowed, blocked, store, client, owner, browser, policy, stack, draft_ref)


def history(store, task):
    rows = []
    with closing(store.connect()) as db:
        db.execute("BEGIN")
        while batch := page(db, task, after=rows[-1]["cursor"] if rows else 0)["events"]:
            rows.extend(batch)
    return rows
