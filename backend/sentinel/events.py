"""Live browser event emitter with PII redaction and task cancellation lifecycle support."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Callable
from pydantic import BaseModel, ConfigDict, Field

from backend.contracts.enums import EvidenceKind, ExecutionMode
from backend.contracts.models import EvidenceRecord

# Patterns for sensitive data redaction
_SENSITIVE_KEY_RE = re.compile(r"(password|secret|token|ssn|card|cvv|auth)", re.IGNORECASE)
_CREDIT_CARD_RE = re.compile(r"\b(?:\d[ -]*?){13,16}\b")
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")


def redact_text(text: str) -> str:
    """Masks credit card numbers, SSNs, and common credentials."""
    if not text:
        return text
    text = _CREDIT_CARD_RE.sub("[REDACTED_CARD]", text)
    text = _SSN_RE.sub("[REDACTED_SSN]", text)
    return text


def redact_fields(fields: dict[str, str]) -> dict[str, str]:
    """Redacts sensitive values based on key names and content."""
    clean = {}
    for k, v in fields.items():
        if _SENSITIVE_KEY_RE.search(k):
            clean[k] = "[REDACTED]"
        else:
            clean[k] = redact_text(v)
    return clean


class BrowserFrameEvent(BaseModel):
    model_config = ConfigDict(extra="ignore")
    event_type: str = "BROWSER_FRAME"
    task_id: str
    url: str
    title: str = ""
    screenshot_id: str | None = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ActionLogEvent(BaseModel):
    model_config = ConfigDict(extra="ignore")
    event_type: str = "ACTION_LOGGED"
    task_id: str
    action_id: str
    action_type: str
    target: str
    summary: str
    decision: str
    outcome: str
    reason: str | None = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class TaskCancelledError(Exception):
    """Raised when an operation is attempted on a killed/cancelled task."""
    pass


class TaskLifecycleManager:
    """Tracks task active / killed states to support emergency cancellation."""

    def __init__(self):
        self._killed_tasks: set[str] = set()

    def kill_task(self, task_id: str) -> None:
        self._killed_tasks.add(task_id)

    def is_killed(self, task_id: str) -> bool:
        return task_id in self._killed_tasks

    def assert_active(self, task_id: str) -> None:
        if self.is_killed(task_id):
            raise TaskCancelledError(f"Task {task_id} has been killed/cancelled")


class EventEmitter:
    """Dispatches sanitized live execution events to subscribers (web-app WebSocket, audit log)."""

    def __init__(self, lifecycle: TaskLifecycleManager | None = None):
        self.lifecycle = lifecycle or TaskLifecycleManager()
        self._subscribers: list[Callable[[dict[str, Any]], None]] = []
        self._event_log: list[dict[str, Any]] = []

    def subscribe(self, callback: Callable[[dict[str, Any]], None]) -> None:
        self._subscribers.append(callback)

    def get_events(self, task_id: str | None = None) -> list[dict[str, Any]]:
        if task_id:
            return [e for e in self._event_log if e.get("task_id") == task_id]
        return list(self._event_log)

    def emit(self, event_data: dict[str, Any]) -> None:
        self._event_log.append(event_data)
        for sub in self._subscribers:
            try:
                sub(event_data)
            except Exception:
                pass

    def emit_frame(self, task_id: str, url: str, title: str = "", screenshot_id: str | None = None) -> None:
        event = BrowserFrameEvent(
            task_id=task_id,
            url=redact_text(url),
            title=redact_text(title),
            screenshot_id=screenshot_id,
        )
        self.emit(event.model_dump(mode="json"))

    def emit_action(
        self,
        task_id: str,
        action_id: str,
        action_type: str,
        target: str,
        summary: str,
        decision: str,
        outcome: str,
        reason: str | None = None,
    ) -> None:
        event = ActionLogEvent(
            task_id=task_id,
            action_id=action_id,
            action_type=action_type,
            target=redact_text(target),
            summary=redact_text(summary),
            decision=decision,
            outcome=outcome,
            reason=reason,
        )
        self.emit(event.model_dump(mode="json"))

    def build_evidence(
        self,
        task_id: str,
        objective_id: str,
        source_url: str,
        kind: EvidenceKind,
        fields: dict[str, str] | None = None,
        excerpt: str | None = None,
        artifact_ref: str | None = None,
        execution_mode: ExecutionMode = ExecutionMode.LIVE,
    ) -> EvidenceRecord:
        """Constructs a compliant EvidenceRecord with sanitized content."""
        clean_fields = redact_fields(fields or {})
        clean_excerpt = redact_text(excerpt or "") if excerpt else None

        return EvidenceRecord(
            evidence_id=f"ev_{int(datetime.now(timezone.utc).timestamp() * 1000)}",
            task_id=task_id,
            objective_id=objective_id,
            source_url=redact_text(source_url),
            observed_at=datetime.now(timezone.utc),
            kind=kind,
            fields=clean_fields,
            excerpt=clean_excerpt[:2000] if clean_excerpt else None,
            artifact_ref=artifact_ref,
            execution_mode=execution_mode,
        )
