import pytest
from pydantic import ValidationError

from backend.contracts import Goal, ObjectiveKind
from backend.resolve.scope import kind_permitted
from backend.resolve.skill import Skill, load_skill


def test_draft_goal_can_never_submit():
    assert not kind_permitted(Goal.PREPARE_DRAFT, ObjectiveKind.SUBMIT_CLAIM)
    assert not kind_permitted(Goal.PREPARE_DRAFT, ObjectiveKind.LOOKUP_STATUS)
    assert kind_permitted(Goal.FILE_CLAIM, ObjectiveKind.SUBMIT_CLAIM)


def test_yaml_cannot_widen_scope():
    data = load_skill("warranty").model_dump(mode="json")
    data["goals"]["prepare_draft"].append("submit_claim")
    with pytest.raises(ValidationError):
        Skill.model_validate(data)


def test_runtime_config_rejects_disabling_authorization():
    from backend.resolve.config import RuntimeConfig, load_runtime_config
    data = load_runtime_config().model_dump()
    data["execution"]["require_authorization"] = False
    with pytest.raises(ValidationError):
        RuntimeConfig.model_validate(data)
