from __future__ import annotations

import re
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel

TaskStatus = Literal[
    "CREATED",
    "PLANNING",
    "RUNNING",
    "AWAITING_APPROVAL",
    "PAUSED",
    "KILLING",
    "KILLED",
    "COMPLETED",
    "FAILED",
    "UNCERTAIN",
]

Outcome = Literal["SUBMITTED", "FAILED", "UNCERTAIN"]
EventSource = Literal["RESOLVE", "SENTINEL", "AEGIS", "WEB"]

EventType = Literal[
    "status_changed",
    "milestone_updated",
    "plan_updated",
    "browser_frame",
    "action_logged",
    "security_alert",
    "approval_requested",
    "approval_resolved",
    "error_recovered",
    "control_ack",
    "kill_confirmed",
    "claim_verified",
    "report_ready",
]


class Task(BaseModel):
    id: str
    grievance: str
    invoice_file_id: Optional[str] = None
    status: TaskStatus
    created_at: str
    updated_at: str
    current_url: Optional[str] = None
    latest_screenshot_id: Optional[str] = None
    claim_reference: Optional[str] = None
    outcome: Optional[Outcome] = None


class Event(BaseModel):
    event_id: str
    task_id: str
    seq: int
    timestamp: str
    source: EventSource
    type: EventType
    data: Dict[str, Any]


class TaskDetailResponse(BaseModel):
    task: Task
    events: List[Event]


class ApprovalRequest(BaseModel):
    approval_id: str
    decision: Literal["approve", "reject"]


class ApprovalResponse(BaseModel):
    task_id: str
    approval_id: str
    decision: Literal["approve", "reject"]
    accepted: bool


class ControlRequest(BaseModel):
    action: Literal["pause", "resume", "kill"]


class ControlResponse(BaseModel):
    task_id: str
    action: Literal["pause", "resume", "kill"]
    accepted: bool


_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_BEARER_RE = re.compile(r"\bBearer\s+[A-Za-z0-9._\-~+/]+=*", re.IGNORECASE)
_TOKEN_RE = re.compile(r"\b(?:sk|pk|tok|token|api_key|secret)[_-]?[A-Za-z0-9]{10,}\b", re.IGNORECASE)
_ORDER_ID_RE = re.compile(
    r"\b(?:ORD|ORDER|INV)(?:[-_#][A-Z0-9-]{3,}|(?=[A-Z0-9]*\d)[A-Z0-9]{4,})\b",
    re.IGNORECASE,
)
_WIN_PATH_RE = re.compile(r"[A-Za-z]:\\(?:[^\s\\/:*?\"<>|]+\\)*[^\s\\/:*?\"<>|]*")
_UNIX_PATH_RE = re.compile(r"(?<![:/])/(?:Users|home|var|tmp|etc|opt|srv|app|mnt)/[^\s,;\"']+")
_CARD_OR_LONG_DIGITS_RE = re.compile(r"(?<!WR-)\b(?:\d[ -]*?){8,19}\b")
_PHONE_RE = re.compile(r"(?:\+?\d{1,3}[\s-]?)?(?:\(?\d{3,5}\)?[\s-]?)\d{3,5}[\s-]?\d{3,5}")


def redact_text(text: str) -> str:
    """Redact emails, phone numbers, order IDs, file paths, tokens, and long digit/card strings."""
    if not text:
        return text
    result = _BEARER_RE.sub("Bearer [REDACTED_TOKEN]", text)
    result = _TOKEN_RE.sub("[REDACTED_TOKEN]", result)
    result = _EMAIL_RE.sub("[REDACTED_EMAIL]", result)
    result = _WIN_PATH_RE.sub("[REDACTED_PATH]", result)
    result = _UNIX_PATH_RE.sub("[REDACTED_PATH]", result)
    result = _ORDER_ID_RE.sub("[REDACTED_ORDER_ID]", result)
    result = _PHONE_RE.sub("[REDACTED_PHONE]", result)
    result = _CARD_OR_LONG_DIGITS_RE.sub("[REDACTED_NUMBER]", result)
    return result


def redact_data(value: Any) -> Any:
    """Recursively redact strings inside dicts/lists for safe export."""
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, list):
        return [redact_data(item) for item in value]
    if isinstance(value, dict):
        return {k: redact_data(v) for k, v in value.items()}
    return value
