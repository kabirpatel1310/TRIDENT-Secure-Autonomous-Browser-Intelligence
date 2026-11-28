"""Shared enums for the TRIDENT v1 contracts (frozen field values)."""
from enum import Enum


class _S(str, Enum):
    def __str__(self) -> str:
        return self.value


class Goal(_S):
    PREPARE_DRAFT = "prepare_draft"
    FILE_CLAIM = "file_claim"


class TaskState(_S):
    PLANNING = "planning"
    EXECUTING = "executing"
    WAITING_INPUT = "waiting_input"
    WAITING_APPROVAL = "waiting_approval"
    PAUSED = "paused"
    VERIFYING = "verifying"
    COMPLETED = "completed"
    FAILED = "failed"
    OUTCOME_UNCERTAIN = "outcome_uncertain"
    KILLED = "killed"


TERMINAL_STATES = frozenset(
    {TaskState.COMPLETED, TaskState.FAILED, TaskState.OUTCOME_UNCERTAIN, TaskState.KILLED}
)


class ObjectiveKind(_S):
    READ_POLICY = "read_policy"
    LOCATE_FORM = "locate_form"
    PREPARE_DRAFT = "prepare_draft"
    SUBMIT_CLAIM = "submit_claim"
    LOOKUP_STATUS = "lookup_status"


class ObjectiveStatus(_S):
    ACCEPTED = "accepted"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    BLOCKED = "blocked"
    CANCELLED = "cancelled"


OBJECTIVE_FINAL = frozenset(
    {ObjectiveStatus.SUCCEEDED, ObjectiveStatus.FAILED, ObjectiveStatus.BLOCKED, ObjectiveStatus.CANCELLED}
)


class Effect(_S):
    NONE = "none"
    CONFIRMED = "confirmed"
    UNKNOWN = "unknown"


class ExecutionMode(_S):
    MOCK = "mock"
    LIVE = "live"


class EvidenceKind(_S):
    PAGE_EXCERPT = "page_excerpt"
    FORM_STATE = "form_state"
    DRAFT_VIEW = "draft_view"
    RECEIPT = "receipt"
    SCREENSHOT = "screenshot"


class Verdict(_S):
    MET = "met"
    UNMET = "unmet"
    UNCERTAIN = "uncertain"


class ControlCommand(_S):
    PAUSE = "pause"
    RESUME = "resume"
    KILL = "kill"


class ControlStatus(_S):
    RUNNING = "running"
    PAUSED = "paused"
    KILL_PENDING = "kill_pending"
    KILLED = "killed"


class MilestoneStatus(_S):
    PENDING = "pending"
    ACTIVE = "active"
    DONE = "done"
    FAILED = "failed"
