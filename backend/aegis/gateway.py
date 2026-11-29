"""Synchronous pre-dispatch boundary for the task runner and SENTINEL."""

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, ValidationError

from . import events
from .policy import ActionProposal, BlockReason, Decision, PageAction, Policy, Ref, parse_action


class ControlClick(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, revalidate_instances="always")
    action: Literal["click"]
    control_id: Ref


class ControlView(Protocol):
    @property
    def current_url(self) -> str: ...

    def resolve_submit(self, control_id: str) -> str | None: ...


@dataclass(frozen=True)
class RunnerContext:
    """Built by the runner. All four bindings must belong to the same task."""

    task_id: str
    state: Callable[[], str | None]
    controls: ControlView
    execute: Callable[[ActionProposal], object]


@dataclass
class RecordingExecutor:
    """A task-local SENTINEL stand-in that records each attempted execution."""

    calls: list[ActionProposal] = field(default_factory=list)

    def __call__(self, action: ActionProposal) -> None:
        self.calls.append(action)


class DispatchResult(Decision):
    action_id: str | None = None
    execution: Literal["not_dispatched", "succeeded", "failed"] = "not_dispatched"
    value: object = None
    error: Literal["EXECUTOR_FAILED"] | None = None
    error_type: str | None = None

    @classmethod
    def blocked(cls, reason: BlockReason) -> "DispatchResult":
        return cls(decision="BLOCK", reason=reason)


def _state_denial(context: RunnerContext) -> BlockReason | None:
    try:
        state = context.state()
    except Exception:
        return "TASK_STATE_UNAVAILABLE"
    if state == "active":
        return None
    if state == "paused":
        return "TASK_PAUSED"
    if state == "killed":
        return "TASK_KILLED"
    return "TASK_STATE_UNAVAILABLE"


def _resolve(context: RunnerContext, proposal: object) -> ActionProposal | Decision:
    if isinstance(proposal, ControlClick) or (isinstance(proposal, dict) and proposal.get("action") == "click"):
        try:
            click = ControlClick.model_validate(proposal)
        except ValidationError:
            return DispatchResult.blocked("INVALID_PROPOSAL")
        try:
            destination = context.controls.resolve_submit(click.control_id)
        except Exception:
            return DispatchResult.blocked("CONTROL_UNRESOLVED")
        if not isinstance(destination, str) or not destination:
            return DispatchResult.blocked("CONTROL_UNRESOLVED")
        return PageAction(action="submit_claim", target=destination)
    return parse_action(proposal)


class ActionGateway:
    def __init__(self, policy: Policy):
        self._policy = policy

    def dispatch(self, context: RunnerContext, proposal: object) -> DispatchResult:
        """Resolve and evaluate once per proposal. Only the evaluated snapshot can execute."""
        with events.action_scope() as action_id:
            result = self._dispatch(context, proposal)
            return self.record_dispatch(context, result, action_id)

    def record_dispatch(self, context, result, action_id):
        code = result.reason
        if result.execution == "succeeded":
            code = "SUCCEEDED"
        elif result.execution == "failed":
            code = "EXECUTOR_FAILED"
        try:
            self._policy.record(context.task_id, "dispatch", code, result.decision)
        except sqlite3.Error:
            if result.reason != "POLICY_UNAVAILABLE":
                raise
        return result.model_copy(update={"action_id": action_id})

    def _dispatch(self, context, proposal):
        denial = _state_denial(context)
        if denial:
            return DispatchResult.blocked(denial)

        action = _resolve(context, proposal)
        if isinstance(action, Decision):
            return DispatchResult(decision=action.decision, reason=action.reason)
        decision = self._policy.evaluate(context.task_id, action)
        if decision.decision != "ALLOW":
            return DispatchResult(decision=decision.decision, reason=decision.reason)

        if action.action in ("read", "fill", "attach"):
            try:
                current_url = context.controls.current_url
            except Exception:
                return DispatchResult.blocked("TARGET_UNAVAILABLE")
            if current_url != action.target:
                return DispatchResult.blocked("TARGET_MISMATCH")

        # State may change during policy lookup or live DOM inspection.
        denial = _state_denial(context)
        if denial:
            return DispatchResult.blocked(denial)
        try:
            value = context.execute(action)
        except Exception as exc:
            return DispatchResult(
                **decision.model_dump(), execution="failed",
                error="EXECUTOR_FAILED", error_type=type(exc).__name__,
            )
        return DispatchResult(**decision.model_dump(), execution="succeeded", value=value)
