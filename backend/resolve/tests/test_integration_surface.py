import threading

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import inference
from backend.contracts import ContractError, ExecutionMode, ObjectiveNotFound
from backend.resolve import llm
from backend.resolve.api import install_handlers
from backend.resolve.integration import FactReader, build_integration_router, evidence_views
from backend.resolve.mocks import MockSentinel
from .conftest import make, prep, req


class Custom(MockSentinel):
    def __init__(self, **changes):
        super().__init__(mode=ExecutionMode.LIVE)
        self.changes = changes

    def _result(self, task_id, objective_id, request):
        res = super()._result(task_id, objective_id, request)
        ev = res.evidence[0].model_copy(update=self.changes)
        return res.model_copy(update={"evidence": [ev]})


def ran(sentinel=None, **kw):
    svc, *_ = make(sentinel=sentinel, **kw)
    t = svc.create_task(req())
    svc.run(t.task_id)
    return svc, t.task_id


def test_accepted_evidence_is_visible_with_url_and_excerpt():
    svc, tid = ran()
    views = evidence_views(svc, tid)
    assert len(views) == 2 and all(v.accepted and v.execution_mode == ExecutionMode.LIVE for v in views)
    pol = [v for v in views if v.kind.value == "page_excerpt"][0]
    assert pol.source_url.startswith("http://localhost:3000/") and pol.excerpt


def test_rejected_mock_evidence_hides_details_and_is_labelled():
    svc, tid = ran(mode=ExecutionMode.MOCK)
    v = evidence_views(svc, tid)[0]
    assert not v.accepted and v.reason == "mock_evidence_not_accepted"
    assert v.execution_mode == ExecutionMode.MOCK and v.excerpt is None and v.fields == {}


def test_foreign_origin_url_never_shown():
    svc, tid = ran(Custom(source_url="http://evil.example/steal?token=abc"))
    v = evidence_views(svc, tid)[0]
    assert v.source_url == "[origin not allowed]" and "evil" not in v.model_dump_json()
    assert not v.accepted and v.excerpt is None


def test_excerpt_is_truncated_and_control_characters_stripped():
    svc, tid = ran(Custom(excerpt="A\x00B\x1b" + "x" * 5000))
    v = evidence_views(svc, tid)[0]
    assert len(v.excerpt) == 1000 and "\x00" not in v.excerpt and "\x1b" not in v.excerpt


def test_evidence_endpoint_and_unknown_task():
    svc, tid = ran()
    app = FastAPI(); install_handlers(app); app.include_router(build_integration_router(svc))
    c = TestClient(app)
    assert len(c.get(f"/v1/tasks/{tid}/evidence").json()) == 2
    assert c.get("/v1/tasks/nope/evidence").status_code == 404


def test_fact_reader_is_objective_scoped_and_task_scoped():
    svc, *_ = make()
    a = svc.create_task(req("ra")); b = svc.create_task(req("rb"))
    prep(svc, a.task_id); svc.tick(a.task_id)
    oid = svc.store.one("SELECT objective_id FROM resolve_objectives WHERE task_id=?", (a.task_id,))["objective_id"]
    facts = FactReader(svc).get_facts(a.task_id, oid)
    assert [f.field for f in facts] == ["complaint"] and facts[0].source == "user_stated"
    with pytest.raises(ObjectiveNotFound):
        FactReader(svc).get_facts(b.task_id, oid)          # another task cannot read this objective's facts
    with pytest.raises(ObjectiveNotFound):
        FactReader(svc).get_facts(a.task_id, "o_unknown")


def test_fact_reader_never_returns_unreferenced_facts():
    svc, *_ = make()
    t = svc.create_task(req())
    prep(svc, t.task_id); svc.tick(t.task_id)
    with svc.store.tx() as db:
        svc._add_fact(db, t.task_id, "order_id", "SECRET-ORDER", "user_stated")   # added after dispatch
    oid = svc.store.one("SELECT objective_id FROM resolve_objectives")["objective_id"]
    assert all(f.value != "SECRET-ORDER" for f in FactReader(svc).get_facts(t.task_id, oid))


def test_single_shared_inference_gate():
    assert llm.INFERENCE_GATE is inference.INFERENCE_GATE
    g = threading.Lock()
    with inference.gated(gate=g):
        assert not g.acquire(blocking=False)
        with pytest.raises(TimeoutError):
            with inference.gated(timeout=0.01, gate=g):
                pass
    assert g.acquire(blocking=False)
