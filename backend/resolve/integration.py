"""RESOLVE-owned read surfaces that the dashboard and SENTINEL need. Additive: no shared contract changes.

* evidence view  - what the dashboard shows (policy URL + excerpt, draft view, receipt), redacted and bounded
* fact reader    - least-privilege, objective-scoped read of the facts an objective references
Both read RESOLVE's own tables only; nothing here writes to AEGIS/SENTINEL storage or dispatches work.
"""
import json
import re
from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel

from ..contracts import ContractError, EvidenceKind, EvidenceRecord, ExecutionMode, ObjectiveNotFound
from .evidence import origin_allowed
from .service import ResolveService

_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
MAX_EXCERPT = 1000
MAX_FIELD = 200
MAX_FIELDS = 12


def _clean(text: str, limit: int) -> str:
    return _CTRL.sub("", text)[:limit]


class EvidenceView(BaseModel):
    evidence_id: str
    objective_id: str
    source_url: str
    observed_at: datetime
    kind: EvidenceKind
    execution_mode: ExecutionMode
    accepted: bool
    reason: str
    excerpt: str | None = None            # untrusted page text: render as plain text only
    fields: dict[str, str] = {}
    artifact_ref: str | None = None


class FactView(BaseModel):
    fact_id: str
    field: str
    value: str
    source: str
    verification: str


def evidence_views(service: ResolveService, task_id: str) -> list[EvidenceView]:
    if not service.store.one("SELECT 1 FROM resolve_tasks WHERE task_id=?", (task_id,)):
        raise ContractError("task_not_found", "No such task", 404)
    allowed = service.cfg.sandbox.allowed_origins
    out: list[EvidenceView] = []
    for row in service.store.all("SELECT * FROM resolve_evidence WHERE task_id=? ORDER BY rowid", (task_id,)):
        rec = EvidenceRecord.model_validate_json(row["record"])
        accepted = bool(row["accepted"])
        shown = accepted and origin_allowed(rec.source_url, allowed)
        out.append(EvidenceView(
            evidence_id=rec.evidence_id, objective_id=rec.objective_id,
            source_url=_clean(rec.source_url, 300) if origin_allowed(rec.source_url, allowed) else "[origin not allowed]",
            observed_at=rec.observed_at, kind=rec.kind, execution_mode=rec.execution_mode,
            accepted=accepted, reason=row["reason"],
            # rejected evidence keeps its details in the audit table only, never on the dashboard
            excerpt=_clean(rec.excerpt, MAX_EXCERPT) if shown and rec.excerpt else None,
            fields={k[:40]: _clean(v, MAX_FIELD) for k, v in list(rec.fields.items())[:MAX_FIELDS]} if shown else {},
            artifact_ref=_clean(rec.artifact_ref, 300) if shown and rec.artifact_ref else None))
    return out


class FactReader:
    """Objective-scoped fact access for SENTINEL: only ids listed in that objective's persisted fact_refs."""

    def __init__(self, service: ResolveService):
        self._store = service.store

    def get_facts(self, task_id: str, objective_id: str) -> list[FactView]:
        ob = self._store.one("SELECT payload FROM resolve_objectives WHERE task_id=? AND objective_id=?",
                             (task_id, objective_id))
        if not ob:
            raise ObjectiveNotFound(objective_id)
        refs = json.loads(ob["payload"]).get("fact_refs", [])
        out = []
        for fid in refs:
            r = self._store.one("SELECT * FROM resolve_facts WHERE task_id=? AND fact_id=?", (task_id, fid))
            if r:  # facts of other tasks can never match: the query is task-scoped
                out.append(FactView(fact_id=r["fact_id"], field=r["field"], value=_clean(r["value"], 400),
                                    source=r["source"], verification=r["verification"]))
        return out


def build_integration_router(service: ResolveService) -> APIRouter:
    r = APIRouter(prefix="/v1")
    reader = FactReader(service)

    @r.get("/tasks/{task_id}/evidence", response_model=list[EvidenceView])
    def evidence(task_id: str):
        return evidence_views(service, task_id)

    @r.get("/tasks/{task_id}/objectives/{objective_id}/facts", response_model=list[FactView])
    def facts(task_id: str, objective_id: str):
        return reader.get_facts(task_id, objective_id)

    return r
