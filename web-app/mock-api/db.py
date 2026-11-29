from __future__ import annotations

import json
import os
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

from models import Event, EventSource, EventType, Task, redact_data, redact_text

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DB_PATH = BASE_DIR / "trident_mock.db"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class Database:
    def __init__(self, db_path: Optional[str] = None) -> None:
        resolved = db_path or os.getenv("TRIDENT_DB_PATH") or str(DEFAULT_DB_PATH)
        self.db_path = resolved
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.executescript(
                """
                PRAGMA journal_mode=WAL;

                CREATE TABLE IF NOT EXISTS tasks (
                    id TEXT PRIMARY KEY,
                    grievance TEXT NOT NULL,
                    invoice_file_id TEXT,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    current_url TEXT,
                    latest_screenshot_id TEXT,
                    claim_reference TEXT,
                    outcome TEXT
                );

                CREATE TABLE IF NOT EXISTS events (
                    event_id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    seq INTEGER NOT NULL,
                    timestamp TEXT NOT NULL,
                    source TEXT NOT NULL,
                    type TEXT NOT NULL,
                    data_json TEXT NOT NULL,
                    UNIQUE(task_id, seq)
                );

                CREATE INDEX IF NOT EXISTS idx_events_task_seq
                    ON events(task_id, seq);

                CREATE TABLE IF NOT EXISTS uploads (
                    file_id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    safe_display_name TEXT NOT NULL,
                    content_type TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    stored_filename TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS approvals (
                    approval_id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'PENDING',
                    decision TEXT,
                    resolved_at TEXT
                );
                """
            )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _row_to_task(self, row: sqlite3.Row) -> Task:
        return Task(
            id=row["id"],
            grievance=row["grievance"],
            invoice_file_id=row["invoice_file_id"],
            status=row["status"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            current_url=row["current_url"],
            latest_screenshot_id=row["latest_screenshot_id"],
            claim_reference=row["claim_reference"],
            outcome=row["outcome"],
        )

    def _row_to_event(self, row: sqlite3.Row) -> Event:
        return Event(
            event_id=row["event_id"],
            task_id=row["task_id"],
            seq=row["seq"],
            timestamp=row["timestamp"],
            source=row["source"],
            type=row["type"],
            data=json.loads(row["data_json"]),
        )

    def create_task(
        self,
        task_id: str,
        grievance: str,
        invoice_file_id: Optional[str] = None,
    ) -> Task:
        now = utc_now_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO tasks (
                    id, grievance, invoice_file_id, status, created_at, updated_at,
                    current_url, latest_screenshot_id, claim_reference, outcome
                ) VALUES (?, ?, ?, 'CREATED', ?, ?, NULL, NULL, NULL, NULL)
                """,
                (task_id, grievance, invoice_file_id, now, now),
            )
            self._conn.commit()
            task = self.get_task(task_id)
            assert task is not None
            return task

    def record_upload(
        self,
        file_id: str,
        task_id: str,
        safe_display_name: str,
        content_type: str,
        size_bytes: int,
        stored_filename: str,
    ) -> None:
        now = utc_now_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO uploads (
                    file_id, task_id, safe_display_name, content_type,
                    size_bytes, stored_filename, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    file_id,
                    task_id,
                    safe_display_name,
                    content_type,
                    size_bytes,
                    stored_filename,
                    now,
                ),
            )
            self._conn.commit()

    def get_task(self, task_id: str) -> Optional[Task]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM tasks WHERE id = ?", (task_id,)
            ).fetchone()
            return self._row_to_task(row) if row else None

    def list_tasks(self) -> List[Task]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM tasks ORDER BY created_at DESC"
            ).fetchall()
            return [self._row_to_task(r) for r in rows]

    def append_event(
        self,
        task_id: str,
        source: EventSource,
        event_type: EventType,
        data: Dict[str, Any],
    ) -> Event:
        with self._lock:
            row = self._conn.execute(
                "SELECT COALESCE(MAX(seq), 0) AS max_seq FROM events WHERE task_id = ?",
                (task_id,),
            ).fetchone()
            next_seq = int(row["max_seq"]) + 1
            event_id = f"evt_{uuid.uuid4().hex[:16]}"
            now = utc_now_iso()

            self._conn.execute(
                """
                INSERT INTO events (event_id, task_id, seq, timestamp, source, type, data_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (event_id, task_id, next_seq, now, source, event_type, json.dumps(data)),
            )

            updates: Dict[str, Any] = {"updated_at": now}
            if event_type == "status_changed" and "status" in data:
                updates["status"] = data["status"]
                if data["status"] == "FAILED" and data.get("outcome"):
                    updates["outcome"] = data["outcome"]
                elif data["status"] == "UNCERTAIN" and data.get("outcome"):
                    updates["outcome"] = data["outcome"]
            elif event_type == "browser_frame":
                if "url" in data:
                    updates["current_url"] = data["url"]
                if "screenshot_id" in data:
                    updates["latest_screenshot_id"] = data["screenshot_id"]
            elif event_type == "claim_verified":
                if "claim_reference" in data:
                    updates["claim_reference"] = data["claim_reference"]
                if "outcome" in data:
                    updates["outcome"] = data["outcome"]
                if data.get("evidence_screenshot_id"):
                    updates["latest_screenshot_id"] = data["evidence_screenshot_id"]

            set_clause = ", ".join(f"{col} = ?" for col in updates.keys())
            values = list(updates.values()) + [task_id]
            self._conn.execute(
                f"UPDATE tasks SET {set_clause} WHERE id = ?", values
            )
            self._conn.commit()

            return Event(
                event_id=event_id,
                task_id=task_id,
                seq=next_seq,
                timestamp=now,
                source=source,
                type=event_type,
                data=data,
            )

    def set_task_outcome(self, task_id: str, outcome: str) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE tasks SET outcome = ?, updated_at = ? WHERE id = ?",
                (outcome, utc_now_iso(), task_id),
            )
            self._conn.commit()

    def get_events(self, task_id: str, after_seq: int = 0) -> List[Event]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM events WHERE task_id = ? AND seq > ? ORDER BY seq ASC",
                (task_id, after_seq),
            ).fetchall()
            return [self._row_to_event(r) for r in rows]

    def create_approval(self, approval_id: str, task_id: str) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO approvals (approval_id, task_id, status, decision, resolved_at)
                VALUES (?, ?, 'PENDING', NULL, NULL)
                """,
                (approval_id, task_id),
            )
            self._conn.commit()

    def resolve_approval(
        self, task_id: str, approval_id: str, decision: Literal["approve", "reject"]
    ) -> Literal["resolved", "already_resolved", "not_found"]:
        with self._lock:
            row = self._conn.execute(
                "SELECT status FROM approvals WHERE approval_id = ? AND task_id = ?",
                (approval_id, task_id),
            ).fetchone()
            if not row:
                return "not_found"
            if row["status"] != "PENDING":
                return "already_resolved"
            cur = self._conn.execute(
                """
                UPDATE approvals
                SET status = 'RESOLVED', decision = ?, resolved_at = ?
                WHERE approval_id = ? AND task_id = ? AND status = 'PENDING'
                """,
                (decision, utc_now_iso(), approval_id, task_id),
            )
            self._conn.commit()
            return "resolved" if cur.rowcount == 1 else "already_resolved"

    def expire_pending_approvals(self, task_id: str) -> List[str]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT approval_id FROM approvals WHERE task_id = ? AND status = 'PENDING'",
                (task_id,),
            ).fetchall()
            ids = [r["approval_id"] for r in rows]
            if ids:
                self._conn.execute(
                    """
                    UPDATE approvals
                    SET status = 'EXPIRED', decision = 'expired', resolved_at = ?
                    WHERE task_id = ? AND status = 'PENDING'
                    """,
                    (utc_now_iso(), task_id),
                )
                self._conn.commit()
            return ids

    def build_redacted_report(self, task_id: str) -> Optional[Dict[str, Any]]:
        task = self.get_task(task_id)
        if not task:
            return None
        events = self.get_events(task_id, after_seq=0)

        milestones: List[Dict[str, Any]] = []
        milestone_index: Dict[str, int] = {}
        blocked_actions: List[Dict[str, Any]] = []
        security_alerts: List[Dict[str, Any]] = []
        recovered_errors: List[Dict[str, Any]] = []
        timeline: List[Dict[str, Any]] = []

        for evt in events:
            redacted_evt_data = redact_data(evt.data)
            timeline.append(
                {
                    "event_id": evt.event_id,
                    "seq": evt.seq,
                    "timestamp": evt.timestamp,
                    "source": evt.source,
                    "type": evt.type,
                    "data": redacted_evt_data,
                }
            )
            if evt.type == "plan_updated":
                milestones = []
                milestone_index = {}
                for m in redacted_evt_data.get("milestones", []):
                    milestone_index[m["milestone_id"]] = len(milestones)
                    milestones.append(dict(m))
            elif evt.type == "milestone_updated":
                mid = redacted_evt_data.get("milestone_id")
                if mid in milestone_index:
                    milestones[milestone_index[mid]] = {
                        "milestone_id": mid,
                        "title": redacted_evt_data.get("title"),
                        "state": redacted_evt_data.get("state"),
                    }
                elif mid:
                    milestone_index[mid] = len(milestones)
                    milestones.append(
                        {
                            "milestone_id": mid,
                            "title": redacted_evt_data.get("title"),
                            "state": redacted_evt_data.get("state"),
                        }
                    )
            elif evt.type == "action_logged":
                if (
                    redacted_evt_data.get("decision") == "BLOCK"
                    or redacted_evt_data.get("outcome") == "blocked"
                ):
                    blocked_actions.append(
                        {
                            "seq": evt.seq,
                            "timestamp": evt.timestamp,
                            "source": evt.source,
                            **redacted_evt_data,
                        }
                    )
            elif evt.type == "security_alert":
                security_alerts.append(
                    {
                        "seq": evt.seq,
                        "timestamp": evt.timestamp,
                        **redacted_evt_data,
                    }
                )
            elif evt.type == "error_recovered":
                recovered_errors.append(
                    {
                        "seq": evt.seq,
                        "timestamp": evt.timestamp,
                        **redacted_evt_data,
                    }
                )

        task_dict = task.model_dump()
        task_dict["grievance"] = redact_text(task_dict["grievance"])

        return {
            "generated_at": utc_now_iso(),
            "task": task_dict,
            "milestones": milestones,
            "blocked_actions": blocked_actions,
            "security_alerts": security_alerts,
            "recovered_errors": recovered_errors,
            "claim_reference": task.claim_reference,
            "outcome": task.outcome,
            "notice": "A submitted claim is not the same as an approved refund.",
            "timeline": timeline,
        }
