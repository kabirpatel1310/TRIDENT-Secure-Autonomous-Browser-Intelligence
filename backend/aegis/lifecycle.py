"""Persist task authorization and runner cleanup independently of claim delivery."""
from contextlib import closing, contextmanager
from uuid import uuid4


from . import events


class Denied(RuntimeError):
    """Stable rejection code suitable for the caller."""


class Lifecycle:
    def __init__(self, store):
        self.store = store
        with closing(store.connect()) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS aegis_control (
                    task TEXT PRIMARY KEY, owner TEXT NOT NULL, phase TEXT NOT NULL,
                    epoch INTEGER NOT NULL DEFAULT 0, deadline REAL);
                CREATE TABLE IF NOT EXISTS aegis_context (
                    id TEXT PRIMARY KEY, task TEXT NOT NULL, failed INTEGER NOT NULL DEFAULT 0);
                CREATE INDEX IF NOT EXISTS aegis_context_task ON aegis_context(task);
                CREATE TABLE IF NOT EXISTS aegis_command (
                    task TEXT, request_id TEXT, body TEXT NOT NULL, PRIMARY KEY(task, request_id));
            """)

    @contextmanager
    def write(self):
        with closing(self.store.connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()

    def enroll(self, task, owner):
        """Trusted task creation hook. Never reset a phase or replace an owner."""
        with self.write() as db:
            row = db.execute("SELECT owner FROM aegis_control WHERE task=?", (task,)).fetchone()
            if row == (owner,):
                return
            if row or not db.execute("SELECT 1 FROM aegis_tasks WHERE task_id=?", (task,)).fetchone():
                raise Denied("TASK_REGISTRATION_CONFLICT")
            if db.execute("SELECT 1 FROM aegis_context WHERE task=?", (task,)).fetchone():
                raise Denied("CLOSE_LEGACY_CONTEXTS_FIRST")
            db.execute("INSERT INTO aegis_control(task,owner,phase) VALUES (?,?,'active')", (task, owner))

            events.append(db, task, "task", "ACTIVE")

    @staticmethod
    def phase(db, task):
        row = db.execute("SELECT phase,epoch FROM aegis_control WHERE task=?", (task,)).fetchone()
        return row or ("active", 0)  # Increment 3 tasks retain their runner-supplied state.

    def current(self, task):
        with closing(self.store.connect()) as db:
            return self.phase(db, task)

    def guard(self, db, task):
        phase, _ = self.phase(db, task)
        if phase != "active":
            raise Denied("TASK_PAUSED" if phase == "paused" else "TASK_KILLED")

    def reserve(self, task, managed):
        lease = uuid4().hex
        with self.write() as db:
            self.guard(db, task)
            enrolled = db.execute("SELECT 1 FROM aegis_control WHERE task=?", (task,)).fetchone()
            if bool(enrolled) != managed:
                raise Denied("RUNNER_REGISTRATION_REQUIRED")
            db.execute("INSERT INTO aegis_context(id,task) VALUES (?,?)", (lease, task))
        return lease

    def release(self, lease):
        with self.write() as db:
            db.execute("DELETE FROM aegis_context WHERE id=?", (lease,))

    def failed(self, lease):
        with self.write() as db:
            row = db.execute("SELECT task FROM aegis_context WHERE id=? AND failed=0", (lease,)).fetchone()
            if row:
                db.execute("UPDATE aegis_context SET failed=1 WHERE id=?", (lease,))
                events.append(db, row[0], "cleanup", "FAILED")

    def acknowledge_drained(self):
        # Called only by the runner after processing cancellations and close acknowledgements.
        with closing(self.store.connect()) as db:
            if not db.execute("SELECT 1 FROM aegis_control WHERE phase='stopping' LIMIT 1").fetchone():
                return
        with self.write() as db:
            stopping = db.execute("SELECT task,deadline FROM aegis_control WHERE phase='stopping'").fetchall()
            for task, deadline in stopping:
                if not db.execute("SELECT 1 FROM aegis_context WHERE task=?", (task,)).fetchone():
                    db.execute("UPDATE aegis_control SET phase='killed' WHERE task=?", (task,))
                    events.append(db, task, "cleanup", "CONFIRMED")
                    events.append(db, task, "task", "KILLED")
                elif self.store.clock() >= deadline and not db.execute(
                    "SELECT 1 FROM aegis_event WHERE task_id=? AND type='cleanup' AND code='TIMED_OUT'", (task,)
                ).fetchone():
                    events.append(db, task, "cleanup", "TIMED_OUT")

    def summary(self, db, task):
        phase, deadline = db.execute("SELECT phase,deadline FROM aegis_control WHERE task=?", (task,)).fetchone()
        remaining, failed = db.execute("SELECT count(*),max(failed) FROM aegis_context WHERE task=?",
                                       (task,)).fetchone()
        cleanup = None
        if phase == "stopping":
            cleanup = "pending"
            if failed:
                cleanup = "failed"
            elif self.store.clock() >= deadline:
                cleanup = "timed_out"
        elif phase == "killed":
            cleanup = "confirmed"
        delivery = db.execute("""SELECT action_id,status FROM aegis_approvals
            WHERE task_id=? AND consumed IS NOT NULL ORDER BY consumed,rowid""", (task,)).fetchall()
        return dict(task_id=task, status=phase, cleanup=cleanup, contexts_remaining=remaining,
                    deliveries=[dict(action_id=i, status=s) for i, s in delivery],
                    reconciliation_required=any(s == "uncertain" for _, s in delivery))
