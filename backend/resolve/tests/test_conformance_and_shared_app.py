import sys
import textwrap
import threading

import pytest
from fastapi.testclient import TestClient

from backend.contracts import ControlState, ControlStatus, ObjectiveNotFound, ScopeGrant
from backend.inference import INFERENCE_GATE
from backend.resolve.conformance import check_gate, main, run_checks
from backend.resolve.mocks import MockAegis, MockSentinel
from backend.resolve.shared_app import IntegrationConfigError, create_app
from .test_integration_surface import Custom


# Scripted in-process adapters used ONLY to test wiring. They are not live integration.
class ScriptedAegis:
    def __init__(self):
        self.control = ControlState(status=ControlStatus.RUNNING, revision=0)

    def register_scope(self, task_id, request):
        return ScopeGrant(task_id=task_id, scope_ref=f"scope-{task_id}")

    def get_control(self, task_id):
        return self.control

    def get_submission_authorization(self, task_id, action_id):
        raise LookupError


class ScriptedSentinel(Custom):
    pass


class NoControl:
    def register_scope(self, task_id, request): ...


class WrongArity:
    def put_objective(self, task_id): ...
    def get_objective(self, task_id, objective_id): ...


def codes(findings, level=None):
    return {f.code for f in findings if level is None or f.level == level}


def test_conformant_adapters_pass():
    assert codes(run_checks(ScriptedAegis(), _Sent(), INFERENCE_GATE), "error") == set()


class _Sent:
    def put_objective(self, task_id, objective_id, request): ...
    def get_objective(self, task_id, objective_id): ...


def test_missing_methods_and_wrong_arity_are_errors():
    errs = codes(run_checks(NoControl(), WrongArity()), "error")
    assert {"missing_method", "bad_signature"} <= errs


def test_bundled_mocks_are_rejected():
    assert "mock_adapter" in codes(run_checks(MockAegis(), MockSentinel()), "error")


def test_missing_authorization_lookup_is_flagged_not_silent():
    class A(ScriptedAegis):
        get_submission_authorization = None
    f = run_checks(A(), _Sent(), INFERENCE_GATE)
    assert "optional_missing" in codes(f, "warn")


def test_separate_inference_lock_is_an_error_and_missing_is_a_warning():
    assert "separate_gate" in codes(check_gate(threading.Lock()), "error")
    assert "gate_unverified" in codes(check_gate(None), "warn")
    assert check_gate(INFERENCE_GATE) == []


def test_cli_reports_incompatible(tmp_path, monkeypatch, capsys):
    (tmp_path / "theirs.py").write_text(textwrap.dedent('''
        class Port:
            def register_scope(self, task_id): ...
        def aegis(): return Port()
        def sentinel(): return Port()
    '''))
    monkeypatch.syspath_prepend(str(tmp_path))
    assert main(["--aegis", "theirs:aegis", "--sentinel", "theirs:sentinel"]) == 1
    assert "INCOMPATIBLE" in capsys.readouterr().out


# ---------------- shared app composition
ENV = {"RESOLVE_AEGIS": "backend.resolve.tests.test_conformance_and_shared_app:ScriptedAegis"}


def test_create_app_requires_real_adapters():
    with pytest.raises(IntegrationConfigError) as e:
        create_app({}, supervise=False)
    assert "RESOLVE_AEGIS" in str(e.value) and "no mock fallback" in str(e.value)


def test_create_app_refuses_mock_or_nonconforming_adapters(tmp_path):
    env = {"RESOLVE_AEGIS": "backend.resolve.mocks:MockAegis", "RESOLVE_SENTINEL": "backend.resolve.mocks:MockSentinel",
           "RESOLVE_DB": str(tmp_path / "x.db")}
    with pytest.raises(IntegrationConfigError) as e:
        create_app(env, supervise=False)
    assert "mock_adapter" in str(e.value)


def test_create_app_mounts_everything_and_uses_separate_db(tmp_path):
    env = {**ENV, "RESOLVE_SENTINEL": "backend.resolve.tests.test_conformance_and_shared_app:_scripted_live_sentinel",
           "RESOLVE_DB": str(tmp_path / "live.db")}
    app = create_app(env, supervise=False)
    paths = set(app.openapi()["paths"])
    assert {"/v1/tasks", "/v1/tasks/{task_id}/evidence",
            "/v1/tasks/{task_id}/objectives/{objective_id}/facts"} <= paths
    c = TestClient(app)
    body = {"request_id": "r1", "complaint": "Headphones stopped working.", "goal": "prepare_draft"}
    tid = c.post("/v1/tasks", json=body).json()["task_id"]
    ev = c.get(f"/v1/tasks/{tid}/evidence").json()      # plumbing only: scripted adapters, NOT live evidence
    assert len(ev) == 2 and c.get(f"/v1/tasks/{tid}").json()["state"] == "waiting_input"
    assert (tmp_path / "live.db").exists()


class ScriptedPortal:
    """Standalone wrapper (does not subclass the bundled mock) used only to test composition wiring."""
    def __init__(self):
        self._inner = Custom()

    def put_objective(self, task_id, objective_id, request):
        return self._inner.put_objective(task_id, objective_id, request)

    def get_objective(self, task_id, objective_id):
        return self._inner.get_objective(task_id, objective_id)


def _scripted_live_sentinel():
    return ScriptedPortal()
