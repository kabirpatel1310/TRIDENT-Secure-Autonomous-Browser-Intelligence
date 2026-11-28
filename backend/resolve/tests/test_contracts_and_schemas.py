import pytest
from pydantic import ValidationError

from backend.contracts import ObjectiveRequest, TaskCreateRequest, EvidenceRecord
from backend.contracts import examples as ex
from backend.resolve.schemas import ExecutionPlan, PlanStep


def test_accepted_messages_validate():
    TaskCreateRequest.model_validate(ex.ACCEPTED_TASK_CREATE)
    ObjectiveRequest.model_validate(ex.ACCEPTED_OBJECTIVE)
    EvidenceRecord.model_validate(ex.VALID_EVIDENCE)


def test_rejected_messages_fail():
    with pytest.raises(ValidationError):
        TaskCreateRequest.model_validate(ex.REJECTED_TASK_CREATE)
    with pytest.raises(ValidationError):
        ObjectiveRequest.model_validate(ex.REJECTED_OBJECTIVE)


def test_extra_fields_rejected():
    with pytest.raises(ValidationError):
        TaskCreateRequest.model_validate({**ex.ACCEPTED_TASK_CREATE, "admin": True})


@pytest.mark.parametrize("criteria", [[""], ["   "], ["ok", ""]])
def test_blank_success_criteria_rejected(criteria):
    with pytest.raises(ValidationError):
        PlanStep(step_id=1, title="t", objective="o", dependencies=[], success_criteria=criteria)


def _step(i, deps):
    return PlanStep(step_id=i, title="t", objective="o", dependencies=deps, success_criteria=["c"])


def _plan(steps):
    return ExecutionPlan(objective="x", summary="s", assumptions=[], constraints=[], missing_information=[], steps=steps)


def test_plan_dependency_rules():
    _plan([_step(1, []), _step(2, [1])])
    for bad in ([_step(1, [99])], [_step(1, []), _step(1, [])], [_step(1, [2]), _step(2, [])]):
        with pytest.raises(ValidationError):
            _plan(bad)
