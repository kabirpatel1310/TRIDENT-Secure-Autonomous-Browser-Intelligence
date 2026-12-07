"""Durable one-action approvals. Only the trusted operator holds Operator."""
import hashlib
import json
import math
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass, replace
from pathlib import Path
from uuid import uuid4

from . import events
from .lifecycle import Denied, Lifecycle
from .submissions import ReviewBinding, SubmissionContext


@dataclass(frozen=True)
class Pending:
    action_id: str
    task_id: str
    target: str
    method: str
    fields: tuple[tuple[str, str], ...]
    file_id: str | None
    invoice_sha256: str | None
    body_sha256: str
    control_id: str | None
    context: SubmissionContext

    def binding(self) -> ReviewBinding:
        if self.context.task_id != self.task_id or self.method != "POST":
            raise Denied("SUBMISSION_CONTEXT_INVALID")
        payload = dict(vars(self))
        del payload["context"]
        data = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        fields = dict(self.fields)
        return ReviewBinding(**self.context.model_dump(), action_id=self.action_id, destination=self.target,
                             payload_fingerprint=hashlib.sha256(data).hexdigest(), payload_digest=self.body_sha256,
                             order_id=fields.get("order_id"), draft_ref=fields.get("draft_ref"), remedy=fields.get("remedy"))

    def fingerprint(self) -> str:
        return self.binding().fingerprint()


class Approvals:
    """Use the same on-disk SQLite database as Policy, with independent transactions."""

    def __init__(self, path: Path, clock=time.time):
        self.path = path
        self.clock = clock
        self.life = Lifecycle(self)
        with closing(self.connect()) as db:
            events.install(db)
            db.execute("""CREATE TABLE IF NOT EXISTS aegis_approvals (
                action_id TEXT PRIMARY KEY, task_id TEXT NOT NULL, fingerprint TEXT NOT NULL,
                status TEXT NOT NULL, expires REAL, consumed REAL)""")
            db.execute("BEGIN IMMEDIATE")
            if "binding" not in {r[1] for r in db.execute("PRAGMA table_info(aegis_approvals)")}:
                db.execute("ALTER TABLE aegis_approvals ADD COLUMN binding TEXT")
            db.execute("""CREATE INDEX IF NOT EXISTS aegis_delivery
                          ON aegis_approvals(task_id, status)""")
            db.commit()

    def connect(self):
        return sqlite3.connect(self.path, isolation_level=None)

    def pending(self, snapshot: Pending) -> Pending:
        return self._insert_pending(replace(snapshot, action_id=uuid4().hex))

    def _insert_pending(self, item: Pending) -> Pending:
        with self.life.write() as db:
            self.life.guard(db, item.task_id)
            binding = item.binding()
            db.execute("""INSERT INTO aegis_approvals(action_id,task_id,fingerprint,status,binding)
                VALUES (?,?,?,'pending',?)""",
                       (item.action_id, item.task_id, binding.fingerprint(), binding.model_dump_json()))
            events.append(db, item.task_id, "approval", "PENDING", action=item.action_id)
        return item

    def consume(self, item: Pending, check_active) -> None:
        with closing(self.connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            # Acquire the write lock before reading time and live task state.
            self.life.guard(db, item.task_id)
            check_active()
            now = self.clock()
            if db.execute("SELECT 1 FROM aegis_approvals WHERE task_id=? AND status='uncertain'",
                          (item.task_id,)).fetchone():
                raise Denied("RECONCILIATION_REQUIRED")
            binding = item.binding()
            changed = db.execute("""UPDATE aegis_approvals SET status='uncertain', consumed=?
                WHERE action_id=? AND task_id=? AND fingerprint=? AND status='approved'
                AND expires>? AND binding=?""", (now, item.action_id, item.task_id, binding.fingerprint(),
                                                  now, binding.model_dump_json()))
            if changed.rowcount != 1:
                raise Denied("APPROVAL_NOT_VALID")
            events.append(db, item.task_id, "approval", "CONSUMED", action=item.action_id)
            events.append(db, item.task_id, "delivery", "UNCERTAIN", action=item.action_id)
            db.commit()  # Durable before the first byte can leave this process.

    def delivered(self, item: Pending):
        with self.life.write() as db:
            changed = db.execute("""UPDATE aegis_approvals SET status='delivered'
                          WHERE action_id=? AND status='uncertain'""", (item.action_id,))
            if changed.rowcount:
                events.append(db, item.task_id, "delivery", "DELIVERED", action=item.action_id)

    def status(self, action_id):
        with closing(self.connect()) as db:
            row = db.execute("SELECT status FROM aegis_approvals WHERE action_id=?", (action_id,)).fetchone()
        return row[0] if row else None


class Operator:
    """Local trusted operator capability. Approve precisely the snapshot reviewed."""
    def __init__(self, store: Approvals):
        self.store = store

    def approve(self, reviewed: Pending, *, ttl_seconds: float):
        if not math.isfinite(ttl_seconds) or ttl_seconds <= 0:
            raise ValueError("TTL must be finite and positive")
        with self.store.life.write() as db:
            self.decide(db, reviewed.task_id, reviewed.action_id, "approve", reviewed.fingerprint(), ttl_seconds)

    def decide(self, db, task, action_id, decision, fingerprint, ttl, request_id=None):
        row = db.execute("SELECT status,fingerprint,binding FROM aegis_approvals WHERE task_id=? AND action_id=?",
                         (task, action_id)).fetchone()
        if not row or (decision == "approve" and row[1] != fingerprint):
            raise Denied("PENDING_ACTION_NOT_FOUND")
        if decision == "reject":
            if row[0] == "rejected":
                return
            if row[0] not in ("pending", "approved"):
                raise Denied("ACTION_ALREADY_FINAL")
            db.execute("UPDATE aegis_approvals SET status='rejected' WHERE action_id=?", (action_id,))
        elif decision == "approve":
            self.store.life.guard(db, task)
            if ReviewBinding.restore(row[2], task, action_id, fingerprint) is None:
                raise Denied("SUBMISSION_CONTEXT_INVALID")
            if row[0] == "approved":
                return  # Preserve the original expiry.
            if row[0] != "pending":
                raise Denied("ACTION_ALREADY_FINAL")
            db.execute("UPDATE aegis_approvals SET status='approved',expires=? WHERE action_id=?",
                       (self.store.clock() + ttl, action_id))
        else:
            raise Denied("INVALID_DECISION")
        events.append(db, task, "approval", "APPROVED" if decision == "approve" else "REJECTED",
                      action=action_id, request=request_id)

    def reconcile(self, action_id: str, *, delivered: bool):
        """After the sender stops, record a separately verified portal outcome."""
        with self.store.life.write() as db:
            row = db.execute("SELECT task_id FROM aegis_approvals WHERE action_id=?", (action_id,)).fetchone()
            if row and self.store.life.phase(db, row[0])[0] == "stopping":
                raise Denied("SHUTDOWN_UNCONFIRMED")
            changed = db.execute("""UPDATE aegis_approvals SET status=?
                WHERE action_id=? AND status='uncertain'""",
                ("delivered" if delivered else "confirmed_absent", action_id))
            if changed.rowcount != 1:
                raise Denied("NO_UNCERTAIN_DELIVERY")
            events.append(db, row[0], "delivery", "DELIVERED" if delivered else "CONFIRMED_ABSENT", action=action_id)
