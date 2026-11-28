"""Deterministic evidence checks for read-only milestones. Evidence is untrusted data."""
import re
from dataclasses import dataclass, field
from urllib.parse import urlparse

from ..contracts import EvidenceKind, EvidenceRecord, ExecutionMode, ObjectiveKind, Verdict

_REQUIRED_KIND = {
    ObjectiveKind.READ_POLICY: EvidenceKind.PAGE_EXCERPT,
    ObjectiveKind.LOCATE_FORM: EvidenceKind.FORM_STATE,
}


@dataclass
class EvidenceDecision:
    evidence_id: str
    accepted: bool
    reason: str


@dataclass
class Evaluation:
    verdict: Verdict
    decisions: list[EvidenceDecision] = field(default_factory=list)
    details: dict[str, str] = field(default_factory=dict)


def origin_allowed(url: str, allowed: list[str]) -> bool:
    try:
        p = urlparse(url)
    except ValueError:
        return False
    if p.scheme not in ("http", "https") or not p.netloc or "@" in p.netloc:
        return False
    return f"{p.scheme}://{p.netloc}".lower() in {a.lower().rstrip("/") for a in allowed}


def _check_one(ev: EvidenceRecord, task_id: str, objective_id: str, kind: ObjectiveKind,
               allowed: list[str], require_live: bool) -> EvidenceDecision:
    def no(reason: str) -> EvidenceDecision:
        return EvidenceDecision(ev.evidence_id, False, reason)

    if ev.task_id != task_id:
        return no("task_mismatch")
    if ev.objective_id != objective_id:
        return no("objective_mismatch")
    if require_live and ev.execution_mode != ExecutionMode.LIVE:
        return no("mock_evidence_not_accepted")
    if not origin_allowed(ev.source_url, allowed):
        return no("origin_not_allowed")
    if ev.kind != _REQUIRED_KIND[kind]:
        return no("wrong_evidence_kind")
    if not ((ev.excerpt and ev.excerpt.strip()) or ev.fields):
        return no("empty_evidence")
    return EvidenceDecision(ev.evidence_id, True, "ok")


def evaluate_read_only(kind: ObjectiveKind, task_id: str, objective_id: str,
                       evidence: list[EvidenceRecord], allowed: list[str],
                       require_live: bool) -> Evaluation:
    if kind not in _REQUIRED_KIND:
        raise ValueError(f"{kind} is not a read-only milestone kind")
    if len({e.evidence_id for e in evidence}) != len(evidence):
        return Evaluation(Verdict.UNMET, [EvidenceDecision(e.evidence_id, False, "duplicate_evidence_id") for e in evidence])
    if not evidence:
        return Evaluation(Verdict.UNCERTAIN)
    decisions = [_check_one(e, task_id, objective_id, kind, allowed, require_live) for e in evidence]
    if any(d.accepted for d in decisions) and not any(
        d.reason in FATAL_REASONS for d in decisions
    ):
        return Evaluation(Verdict.MET, decisions)
    return Evaluation(Verdict.UNMET, decisions)


# ---- draft_saved --------------------------------------------------------------
FATAL_REASONS = frozenset({"task_mismatch", "objective_mismatch", "mock_evidence_not_accepted", "duplicate_evidence_id"})
_REMEDIES = (("replac", "replacement"), ("repair", "repair"), ("refund", "refund"))


def norm_id(value: str | None) -> str:
    return re.sub(r"\s+", "", value or "").casefold()


def norm_remedy(value: str | None) -> str:
    v = (value or "").strip().lower()
    for prefix, name in _REMEDIES:
        if v.startswith(prefix):
            return name
    return v


def evaluate_draft_saved(task_id: str, objective_id: str, evidence: list[EvidenceRecord],
                         facts: dict[str, str], allowed: list[str]) -> Evaluation:
    """draft_saved = a REOPENED draft, on an allowed origin, whose reference, order and remedy match the task.
    A filled form, a banner or a screenshot is never enough. Mock evidence can never satisfy it."""
    if len({e.evidence_id for e in evidence}) != len(evidence):
        return Evaluation(Verdict.UNMET, [EvidenceDecision(e.evidence_id, False, "duplicate_evidence_id") for e in evidence])
    if not evidence:
        return Evaluation(Verdict.UNCERTAIN)
    decisions: list[EvidenceDecision] = []
    details: dict[str, str] = {}
    for ev in evidence:
        def d(ok: bool, reason: str, ev=ev):
            decisions.append(EvidenceDecision(ev.evidence_id, ok, reason))
        if ev.task_id != task_id:
            d(False, "task_mismatch"); continue
        if ev.objective_id != objective_id:
            d(False, "objective_mismatch"); continue
        if ev.execution_mode != ExecutionMode.LIVE:
            d(False, "mock_evidence_not_accepted"); continue
        if not origin_allowed(ev.source_url, allowed):
            d(False, "origin_not_allowed"); continue
        if ev.kind != EvidenceKind.DRAFT_VIEW:
            d(False, "wrong_evidence_kind"); continue
        f = ev.fields
        ref, order, remedy = f.get("draft_ref", "").strip(), f.get("order_id", ""), f.get("remedy", "")
        if not (ref and order.strip() and remedy.strip()) or f.get("reopened", "").strip().lower() != "true":
            d(False, "draft_not_confirmed"); continue
        if not facts.get("order_id") or not facts.get("requested_remedy"):
            d(False, "task_facts_missing"); continue
        if norm_id(order) != norm_id(facts["order_id"]):
            d(False, "order_mismatch"); continue
        if norm_remedy(remedy) != norm_remedy(facts["requested_remedy"]):
            d(False, "remedy_mismatch"); continue
        d(True, "ok")
        details["draft_ref"] = ref
    refs = {ev.fields.get("draft_ref", "").strip() for ev, decision in zip(evidence, decisions) if decision.accepted}
    if len(refs) > 1:
        return Evaluation(Verdict.UNCERTAIN, [EvidenceDecision(e.evidence_id, False, "ambiguous_draft") for e in evidence])
    reasons = {x.reason for x in decisions}
    if reasons & (FATAL_REASONS | {"order_mismatch", "remedy_mismatch"}):
        return Evaluation(Verdict.UNMET, decisions, details)
    if any(x.accepted for x in decisions):
        return Evaluation(Verdict.MET, decisions, details)
    if reasons & {"order_mismatch", "remedy_mismatch"}:
        return Evaluation(Verdict.UNMET, decisions, details)
    return Evaluation(Verdict.UNCERTAIN, decisions, details)
