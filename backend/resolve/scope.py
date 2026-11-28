"""Deterministic scope rules. YAML and model output can narrow these, never widen them."""
from ..contracts import Goal, ObjectiveKind

# Hard ceiling per goal, defined in code on purpose. A draft-only task can never submit.
ALLOWED_KINDS: dict[Goal, frozenset[ObjectiveKind]] = {
    Goal.PREPARE_DRAFT: frozenset(
        {ObjectiveKind.READ_POLICY, ObjectiveKind.LOCATE_FORM, ObjectiveKind.PREPARE_DRAFT}
    ),
    Goal.FILE_CLAIM: frozenset(ObjectiveKind),
}


def kind_permitted(goal: Goal, kind: ObjectiveKind) -> bool:
    return kind in ALLOWED_KINDS[goal]
