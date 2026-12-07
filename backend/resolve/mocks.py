"""MOCK adapters for development and tests ONLY. Everything they return is execution_mode=mock
unless a test explicitly constructs live-looking evidence. Never present these as real-browser results."""
from datetime import datetime, timezone

from ..contracts import (
    ControlState, ControlStatus, Effect, EvidenceKind, EvidenceRecord, ExecutionMode, ObjectiveKind,
    ObjectiveNotFound, ObjectiveRequest, ObjectiveResult, ObjectiveStatus, ScopeGrant, ScopeRequest,
)


class MockAegis:
    def __init__(self):
        self.control = ControlState(status=ControlStatus.RUNNING, revision=0)
        self.scopes: dict[str, ScopeGrant] = {}

    def register_scope(self, task_id: str, request: ScopeRequest) -> ScopeGrant:
        return self.scopes.setdefault(task_id, ScopeGrant(task_id=task_id, scope_ref=f"mock-scope-{task_id}"))

    def get_control(self, task_id: str) -> ControlState:
        return self.control

    def set_status(self, status: ControlStatus):
        self.control = ControlState(status=status, revision=self.control.revision + 1)


class MockSentinel:
    """Answers instantly with a single succeeded revision. mode defaults to MOCK."""

    def __init__(self, mode: ExecutionMode = ExecutionMode.MOCK, base_url: str = "http://localhost:3000"):
        self.mode, self.base_url = mode, base_url
        self.draft_fields: dict[str, str] = {}   # tests set what the 'portal' shows for a reopened draft
        self.objectives: dict[tuple[str, str], tuple[ObjectiveRequest, ObjectiveResult]] = {}
        self.put_calls: list[tuple[str, str]] = []

    def put_objective(self, task_id, objective_id, request):
        self.put_calls.append((task_id, objective_id))
        key = (task_id, objective_id)
        if key not in self.objectives:
            self.objectives[key] = (request, self._result(task_id, objective_id, request))
        return self.objectives[key][1]

    def get_objective(self, task_id, objective_id):
        if (task_id, objective_id) not in self.objectives:
            raise ObjectiveNotFound(objective_id)
        return self.objectives[(task_id, objective_id)][1]

    def _result(self, task_id, objective_id, request: ObjectiveRequest) -> ObjectiveResult:
        kind = {ObjectiveKind.READ_POLICY: EvidenceKind.PAGE_EXCERPT,
                ObjectiveKind.PREPARE_DRAFT: EvidenceKind.DRAFT_VIEW}.get(request.kind, EvidenceKind.FORM_STATE)
        path = {ObjectiveKind.READ_POLICY: "retailer/warranty-policy",
                ObjectiveKind.PREPARE_DRAFT: "retailer/claims/drafts/D17"}.get(request.kind, "retailer/claim-form")
        ev = EvidenceRecord(
            evidence_id=f"ev-{objective_id}", task_id=task_id, objective_id=objective_id,
            source_url=f"{self.base_url}/{path}", observed_at=datetime.now(timezone.utc), kind=kind,
            excerpt="MOCK FIXTURE: warranty covers manufacturing defects.", execution_mode=self.mode,
            fields=dict(self.draft_fields) if request.kind == ObjectiveKind.PREPARE_DRAFT else {})
        return ObjectiveResult(task_id=task_id, objective_id=objective_id, revision=1,
                               status=ObjectiveStatus.SUCCEEDED, effect=Effect.NONE, evidence=[ev],
                               findings=["mock result"])
