"""In-process interfaces. Teammates implement these; RESOLVE only depends on the Protocols.
HTTP bindings (/v1/...) can wrap the same methods for a split deployment."""
from typing import Protocol

from .models import ControlState, ObjectiveRequest, ObjectiveResult, ScopeGrant, ScopeRequest


class AegisPort(Protocol):
    def register_scope(self, task_id: str, request: ScopeRequest) -> ScopeGrant:
        """PUT /v1/tasks/{task_id}/scope. Idempotent per task_id."""

    def get_control(self, task_id: str) -> ControlState:
        """GET /v1/tasks/{task_id}/control. Must not depend on model inference."""


class SentinelPort(Protocol):
    def put_objective(self, task_id: str, objective_id: str, request: ObjectiveRequest) -> ObjectiveResult:
        """PUT /v1/tasks/{task_id}/objectives/{objective_id}. Persist first; same id+payload returns existing record."""

    def get_objective(self, task_id: str, objective_id: str) -> ObjectiveResult:
        """GET same path. Raise ObjectiveNotFound if unknown."""
