"""Pydantic v1 contract messages shared by dashboard, RESOLVE, SENTINEL and AEGIS."""
from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .enums import (
    ControlStatus, Effect, EvidenceKind, ExecutionMode, Goal, MilestoneStatus,
    ObjectiveKind, ObjectiveStatus, TaskState,
)


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid")


Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
Ident = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]


# ---- 1. Task intake / dashboard ------------------------------------------------
class TaskCreateRequest(_Base):
    request_id: Ident
    complaint: Text
    goal: Goal
    document_refs: list[Ident] = Field(default_factory=list, max_length=10)
    restrictions: list[Text] = Field(default_factory=list, max_length=20)


class Question(_Base):
    question_id: Ident
    field: Ident
    question: Text


class TaskCreated(_Base):
    task_id: Ident
    state: TaskState
    question: Question | None = None


class AnswerRequest(_Base):
    value: Text


class Milestone(_Base):
    milestone_id: Ident
    kind: ObjectiveKind
    title: Text
    status: MilestoneStatus


class PendingApproval(_Base):
    approval_id: Ident
    action_id: Ident | None = None


class EvidenceRef(_Base):
    evidence_id: Ident
    objective_id: Ident
    source_url: str
    execution_mode: ExecutionMode
    accepted: bool


class TaskSnapshot(_Base):
    task_id: Ident
    state: TaskState
    last_seq: int
    plan_revision: int
    goal: Goal
    milestones: list[Milestone]
    question: Question | None = None
    approval: PendingApproval | None = None
    verified_outcome: str | None = None
    error_code: str | None = None
    evidence: list[EvidenceRef] = Field(default_factory=list)


class TaskEvent(_Base):
    task_id: Ident
    seq: int
    type: Ident
    source: Ident
    at: datetime
    summary: str


# ---- 2. Scope (RESOLVE -> AEGIS) -------------------------------------------------
class ScopeRequest(_Base):
    goal: Goal
    restrictions: list[str] = Field(default_factory=list)


class ScopeGrant(_Base):
    task_id: Ident
    scope_ref: Ident


class ControlState(_Base):
    status: ControlStatus
    revision: int = Field(ge=0)


# ---- 3. Browser objectives (RESOLVE <-> SENTINEL) --------------------------------
class ObjectiveRequest(_Base):
    milestone_id: Ident
    plan_revision: int = Field(ge=1)
    kind: ObjectiveKind
    objective: Text
    fact_refs: list[Ident] = Field(default_factory=list)
    scope_ref: Ident
    expected_evidence: list[EvidenceKind] = Field(default_factory=list)
    max_actions: int = Field(ge=1, le=50)
    timeout_s: int = Field(ge=1, le=600)


class EvidenceRecord(_Base):
    evidence_id: Ident
    task_id: Ident
    objective_id: Ident
    source_url: Annotated[str, StringConstraints(min_length=1, max_length=2048)]
    observed_at: datetime
    kind: EvidenceKind
    fields: dict[str, str] = Field(default_factory=dict)
    excerpt: str | None = Field(default=None, max_length=20000)
    artifact_ref: str | None = None
    execution_mode: ExecutionMode


class ObjectiveResult(_Base):
    task_id: Ident
    objective_id: Ident
    revision: int = Field(ge=1)
    status: ObjectiveStatus
    effect: Effect = Effect.NONE
    findings: list[str] = Field(default_factory=list)
    evidence: list[EvidenceRecord] = Field(default_factory=list)
    action_id: Ident | None = None
    approval_id: Ident | None = None
    decision_id: Ident | None = None
    error_code: str | None = None


class ErrorBody(_Base):
    code: str
    message: str
