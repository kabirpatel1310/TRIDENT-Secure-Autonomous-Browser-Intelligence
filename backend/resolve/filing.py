"""Local adapter contract for filing; AEGIS must supply trusted records, never model text."""
from typing import Literal
from pydantic import BaseModel, ConfigDict
from ..contracts import EvidenceKind, ExecutionMode, Verdict
from .evidence import Evaluation, EvidenceDecision, origin_allowed

class SubmissionAuthorization(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    task_id: str
    objective_id: str
    action_id: str
    decision_id: str
    scope_ref: str
    operation: Literal['submit_claim']
    destination: str
    payload_digest: str
    order_id: str
    draft_ref: str
    remedy: str
    approved: bool
    consumed: bool
    execution_mode: Literal['live', 'mock']


def authorization_matches(a, task_id, objective_id, action_id, decision_id, scope_ref, facts, allowed):
    import re
    return (a.task_id == task_id and a.objective_id == objective_id and a.action_id == action_id
            and a.decision_id == decision_id and a.scope_ref == scope_ref
            and a.approved and a.consumed and a.execution_mode == 'live'
            and bool(re.fullmatch(r'[0-9a-f]{64}', a.payload_digest))
            and origin_allowed(a.destination, allowed)
            and all(a.model_dump()[k] == facts.get(k if k != 'remedy' else 'requested_remedy')
                    for k in ('order_id', 'draft_ref', 'remedy')))


def evaluate_receipt(task_id, objective_id, evidence, facts, allowed, authorization):
    decisions, claims, approved = [], set(), set()
    if len({e.evidence_id for e in evidence}) != len(evidence):
        return Evaluation(Verdict.UNCERTAIN, [EvidenceDecision(e.evidence_id, False, "duplicate_evidence_id") for e in evidence])
    for e in evidence:
        f = e.fields
        reason = None
        if e.task_id != task_id or e.objective_id != objective_id: reason = 'identity_mismatch'
        elif e.execution_mode != ExecutionMode.LIVE: reason = 'mock_evidence'
        elif not origin_allowed(e.source_url, allowed): reason = 'origin_not_allowed'
        elif e.kind != EvidenceKind.RECEIPT: reason = 'wrong_kind'
        elif not authorization: reason = 'authorization_unverified'
        elif not f.get('claim_ref','').strip(): reason = 'missing_claim_ref'
        elif not (f.get('order_id') or f.get('draft_ref')): reason = 'missing_binding'
        elif any(f.get(k) and f[k] != facts.get(k) for k in ('order_id','draft_ref')): reason = 'binding_mismatch'
        elif f.get('status','').lower() not in ('registered','received'): reason = 'status_unverified'
        else:
            claims.add(f['claim_ref'])
        decisions.append(EvidenceDecision(e.evidence_id, reason is None, reason or 'ok'))
    if len(claims) != 1 or any(d.reason in ('identity_mismatch','mock_evidence','origin_not_allowed','binding_mismatch') for d in decisions):
        return Evaluation(Verdict.UNCERTAIN, decisions)
    claim = next(iter(claims))
    # A registration receipt alone is not a separate replacement decision.
    for e in evidence:
        f = e.fields
        if (e.task_id == task_id and e.objective_id == objective_id and e.execution_mode == ExecutionMode.LIVE
            and origin_allowed(e.source_url, allowed) and e.kind == EvidenceKind.RECEIPT
            and f.get('claim_ref') == claim and f.get('status') == 'replacement_approved'
            and f.get('decision_ref','').strip() and facts.get('requested_remedy') == 'replacement'
            and not any(f.get(k) and f[k] != facts.get(k) for k in ('order_id','draft_ref'))):
            approved.add(claim)
            decisions = [EvidenceDecision(d.evidence_id, True, 'separate_decision') if d.evidence_id == e.evidence_id else d for d in decisions]

    return Evaluation(Verdict.MET, decisions, {'claim_ref': claim, 'outcome': 'replacement_approved' if claim in approved else 'claim_registered'})
