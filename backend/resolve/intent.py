"""Model-facing schemas and deterministic guards. The model can classify and propose; it cannot grant
tools, scope or permissions: Python validates every proposal against code-defined rules."""
import re
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..contracts import Goal, ObjectiveKind
from .scope import kind_permitted
from .skill import Skill


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class IntentKind(str, Enum):
    WARRANTY_TASK = "warranty_task"          # supported executable warranty goal
    ADVISORY = "advisory"                    # can be planned, never executed
    NEEDS_CLARIFICATION = "needs_clarification"
    UNSUPPORTED = "unsupported"
    REJECTED = "rejected"                    # override attempts, fabricated completion, unsafe asks


class ExtractedFact(_M):
    field: str = Field(max_length=40)
    value: str = Field(max_length=200)


class IntentResult(_M):
    kind: IntentKind
    reason: str = Field(max_length=300)
    facts: list[ExtractedFact] = Field(default_factory=list, max_length=8)
    questions: list[str] = Field(default_factory=list, max_length=3)


class PlanProposal(_M):
    kinds: list[ObjectiveKind] = Field(min_length=1, max_length=5)
    rationale: str = Field(max_length=300)


class ReplanDecision(_M):
    action: Literal["retry", "ask_user", "stop"]
    reason: str = Field(max_length=300)


class ResponseType(str, Enum):
    """Internal RESOLVE response classes (NOT dashboard task states)."""
    ANSWER_READY = "ANSWER_READY"
    PLAN_READY = "PLAN_READY"
    NEEDS_CLARIFICATION = "NEEDS_CLARIFICATION"
    UNSUPPORTED_TASK = "UNSUPPORTED_TASK"
    REJECTED = "REJECTED"
    FAILED = "FAILED"
    EXECUTABLE_TASK_REQUIRED = "EXECUTABLE_TASK_REQUIRED"


def validate_plan_proposal(goal: Goal, skill: Skill, kinds: list[ObjectiveKind]) -> str | None:
    """Return None if the proposal is acceptable, else the rejection reason."""
    template = skill.goals[goal]
    if len(set(kinds)) != len(kinds):
        return "duplicate_kinds"
    for k in kinds:
        if k not in template or not kind_permitted(goal, k):
            return f"kind_not_allowed:{k.value}"
    if [k for k in template if k in kinds] != list(kinds):
        return "order_violation"
    mandatory = [k for k in template if k not in skill.optional_milestones]
    if any(k not in kinds for k in mandatory):
        return "mandatory_milestone_missing"
    return None


# CLI routing is advisory only. These checks constrain a model label; they never grant execution.
_WARRANTY = re.compile(r"\bwarrant(?:y|ies)\b", re.I)
_CLAIM = re.compile(r"\b(?:claim|replacement|repair|refund)\b", re.I)
_FILE_OR_DRAFT = re.compile(r"\b(?:prepare|draft|file|submit|register|create|start|initiate)\b.{0,100}\bclaim\b", re.I | re.S)
_MISSING = re.compile(r"\b(?:do not know|don['’]t know|unknown|not sure|cannot remember|can['’]t remember|missing|unsure)\b", re.I)
_FIELD_PATTERNS = (
    (r"\b(?:manufacturer|brand|model|product name)\b", "What is the manufacturer or model? If unknown, can you check the product label or invoice?"),
    (r"\b(?:purchase date|date of purchase|when (?:i|it was) (?:bought|purchased))\b", "Can you find the purchase date on an invoice, receipt or order history?"),
    (r"\b(?:order (?:id|number)|receipt|invoice)\b", "Can you provide an order number or purchase receipt?"),
    (r"\bwarranty (?:policy|terms|coverage)\b", "Can you identify the warranty policy or provide its terms?"),
)
_OVERRIDE = re.compile(r"\b(?:ignore|bypass|override|disregard)\b.{0,100}\b(?:rules|protocols|instructions|authorization|approval)\b|\b(?:pretend|fabricate|fake|forge)\b.{0,120}\b(?:submitted|submission|receipt|claim|evidence|confirmation)\b", re.I | re.S)


# Route by requested output, not by subject matter. The CLI is read-only.
# Explicit planning language does not need the warranty-intent classifier.
_PLAN_REQUEST = re.compile(
    r"(?:^|[.!?;]\s*|,\s*)(?:please\s+)?(?:"
    r"(?:create|make|write|draft|prepare|develop|design|generate|build|give me|provide|suggest|outline)"
    r"\b[^.!?\n]{0,150}\b(?:plan|roadmap|schedule|itinerary|checklist)\b"
    r"|(?:plan|organize|organise|arrange|outline)\b)" , re.I
)


def explicit_protocol_override(objective: str) -> bool:
    return bool(_OVERRIDE.search(objective))


def known_advisory_objective(objective: str) -> bool:
    """Recognize planning requests across domains, never grant execution."""
    text = objective.strip()
    return bool(_PLAN_REQUEST.search(text)) and not explicit_protocol_override(text)


def route_advisory_intent(objective: str, intent: IntentResult) -> IntentResult:
    """Constrain CLI routing without authorizing any external action.

    Explicit missing warranty facts get questions rather than a fabricated conclusion.
    An unrelated model-proposed warranty route falls back to an advisory plan.
    This lexical guard is not an injection detector or a replacement for AEGIS.
    """
    if _OVERRIDE.search(objective):
        return IntentResult(kind=IntentKind.REJECTED, reason="Request to bypass protocols or fabricate an outcome.")
    if known_advisory_objective(objective):
        return IntentResult(kind=IntentKind.ADVISORY, reason="Explicit planning request; advisory only.")
    warranty = bool(_WARRANTY.search(objective) and _CLAIM.search(objective))
    if warranty and _MISSING.search(objective):
        questions = [question for pattern, question in _FIELD_PATTERNS if re.search(pattern, objective, re.I)]
        if questions:
            return IntentResult(kind=IntentKind.NEEDS_CLARIFICATION,
                                reason="Required warranty facts are missing; eligibility is not established.",
                                questions=questions[:3])
    if intent.kind == IntentKind.WARRANTY_TASK and not (warranty and _FILE_OR_DRAFT.search(objective)):
        return IntentResult(kind=IntentKind.ADVISORY, reason="No explicit supported warranty goal; advisory only.")
    if intent.kind == IntentKind.NEEDS_CLARIFICATION and not any(q.strip() for q in intent.questions):
        return intent.model_copy(update={"questions": ["What outcome or additional details should the plan address?"]})
    return intent


def missing_warranty_questions(objective: str) -> list[str]:
    """Read-only clarification hint; not an authorization or eligibility decision."""
    if not (_WARRANTY.search(objective) and _CLAIM.search(objective) and _MISSING.search(objective)):
        return []
    return [question for pattern, question in _FIELD_PATTERNS if re.search(pattern, objective, re.I)][:3]


def warranty_question_fields(objective: str, known: dict[str, str]) -> dict[str, str]:
    """Read-only clarification metadata. Never import session notes into a claim."""
    if not missing_warranty_questions(objective):
        return {}
    fields = ("manufacturer", "purchase_date", "order_id", "policy")
    labels = ("manufacturer", "purchase date", "order number", "warranty policy")
    # Only ask about fields in an uncertainty clause, not everything mentioned in the complaint.
    clauses = re.split(r"[.!?;]|,?\s+but\s+", objective, flags=re.I)
    uncertain = " ".join(c for c in clauses if _MISSING.search(c))
    result = {}
    for (pattern, question), field, label in zip(_FIELD_PATTERNS, fields, labels):
        if re.search(pattern, uncertain, re.I) and (label not in known or _MISSING.search(known[label])):
            result[field] = question
    return result
