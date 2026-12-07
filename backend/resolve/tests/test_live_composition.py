import pytest
from backend.resolve.live_app import build_live_service
from backend.resolve.config import load_runtime_config
from backend.resolve.mocks import MockAegis, MockSentinel
from backend.resolve.store import Store


class AegisStub:
    def register_scope(self, task_id, request):
        raise AssertionError("not part of composition test")
    def get_control(self, task_id):
        raise AssertionError("not part of composition test")


class SentinelStub:
    def put_objective(self, task_id, objective_id, request):
        raise AssertionError("not part of composition test")
    def get_objective(self, task_id, objective_id):
        raise AssertionError("not part of composition test")


def test_live_composition_requires_explicit_nonmock_ports():
    with pytest.raises(ValueError):
        build_live_service(MockAegis(), SentinelStub())
    with pytest.raises(ValueError):
        build_live_service(AegisStub(), MockSentinel())
    with pytest.raises(TypeError):
        build_live_service(AegisStub(), object())


def test_live_composition_refuses_mock_evidence_setting():
    cfg = load_runtime_config()
    cfg.evidence.require_live = False
    with pytest.raises(ValueError):
        build_live_service(AegisStub(), SentinelStub(), config=cfg)


def test_composition_preserves_supplied_ports_and_strict_evidence():
    cfg = load_runtime_config()
    cfg.intelligence.enabled = False
    aegis, sentinel = AegisStub(), SentinelStub()
    svc = build_live_service(aegis, sentinel, config=cfg, store=Store(":memory:"))
    assert svc.aegis is aegis and svc.sentinel is sentinel and svc.cfg.evidence.require_live
