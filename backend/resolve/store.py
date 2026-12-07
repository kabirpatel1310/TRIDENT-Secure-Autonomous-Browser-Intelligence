"""RESOLVE-owned SQLite tables. Other modules never write here; RESOLVE never writes theirs."""
import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS resolve_submissions(
 task_id TEXT PRIMARY KEY, objective_id TEXT NOT NULL, action_id TEXT, decision_id TEXT);
CREATE TABLE IF NOT EXISTS resolve_tasks(
  task_id TEXT PRIMARY KEY, request_id TEXT UNIQUE NOT NULL, request_digest TEXT NOT NULL,
  goal TEXT NOT NULL, complaint TEXT NOT NULL, restrictions TEXT NOT NULL, document_refs TEXT NOT NULL,
  state TEXT NOT NULL, plan_revision INTEGER NOT NULL DEFAULT 1, scope_ref TEXT,
  verified_outcome TEXT, error_code TEXT, dispatch_count INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS resolve_events(
  task_id TEXT NOT NULL, seq INTEGER NOT NULL, type TEXT NOT NULL, source TEXT NOT NULL,
  at TEXT NOT NULL, summary TEXT NOT NULL, PRIMARY KEY(task_id, seq));
CREATE TABLE IF NOT EXISTS resolve_milestones(
  task_id TEXT NOT NULL, milestone_id TEXT NOT NULL, ord INTEGER NOT NULL, kind TEXT NOT NULL,
  title TEXT NOT NULL, status TEXT NOT NULL, plan_revision INTEGER NOT NULL,
  PRIMARY KEY(task_id, milestone_id));
CREATE TABLE IF NOT EXISTS resolve_facts(
  task_id TEXT NOT NULL, fact_id TEXT NOT NULL, field TEXT NOT NULL, value TEXT NOT NULL,
  source TEXT NOT NULL, verification TEXT NOT NULL, created_at TEXT NOT NULL,
  PRIMARY KEY(task_id, fact_id));
CREATE TABLE IF NOT EXISTS resolve_questions(
  task_id TEXT NOT NULL, question_id TEXT NOT NULL, field TEXT NOT NULL, question TEXT NOT NULL,
  status TEXT NOT NULL, answer TEXT, PRIMARY KEY(task_id, question_id));
CREATE TABLE IF NOT EXISTS resolve_objectives(
  task_id TEXT NOT NULL, objective_id TEXT NOT NULL, milestone_id TEXT NOT NULL,
  plan_revision INTEGER NOT NULL, kind TEXT NOT NULL, payload TEXT NOT NULL,
  status TEXT NOT NULL, last_revision INTEGER NOT NULL DEFAULT 0, effect TEXT NOT NULL DEFAULT 'none',
  action_id TEXT, approval_id TEXT, closed INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL,
  PRIMARY KEY(task_id, objective_id));
CREATE TABLE IF NOT EXISTS resolve_objective_audit(
  id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL, objective_id TEXT NOT NULL,
  revision INTEGER NOT NULL, accepted INTEGER NOT NULL, reason TEXT NOT NULL,
  result TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS resolve_failures(
  id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL, milestone_id TEXT NOT NULL,
  objective_id TEXT NOT NULL, plan_revision INTEGER NOT NULL, kind TEXT NOT NULL,
  category TEXT NOT NULL, error_code TEXT NOT NULL, routes TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS resolve_prep(
  task_id TEXT NOT NULL, step TEXT NOT NULL, PRIMARY KEY(task_id, step));
CREATE TABLE IF NOT EXISTS resolve_evidence(
  task_id TEXT NOT NULL, evidence_id TEXT NOT NULL, objective_id TEXT NOT NULL,
  record TEXT NOT NULL, accepted INTEGER NOT NULL, reason TEXT NOT NULL,
  PRIMARY KEY(task_id, evidence_id));
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, path: str | Path):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(SCHEMA)

    @contextmanager
    def tx(self):
        """One atomic transaction; state transition and its event always commit together."""
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield self._db
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            else:
                self._db.execute("COMMIT")

    def one(self, sql, args=()):
        with self._lock:
            return self._db.execute(sql, args).fetchone()

    def all(self, sql, args=()):
        with self._lock:
            return self._db.execute(sql, args).fetchall()

    def close(self):
        with self._lock:
            self._db.close()


def add_event(db, task_id: str, type_: str, source: str, summary: str) -> int:
    seq = db.execute("SELECT COALESCE(MAX(seq),0)+1 FROM resolve_events WHERE task_id=?", (task_id,)).fetchone()[0]
    db.execute("INSERT INTO resolve_events VALUES(?,?,?,?,?,?)", (task_id, seq, type_, source, now(), summary))
    return seq


def dumps(obj) -> str:
    return json.dumps(obj, separators=(",", ":"), sort_keys=True)
