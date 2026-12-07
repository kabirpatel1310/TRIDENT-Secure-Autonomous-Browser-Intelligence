import pytest

from backend.contracts import (
    AnswerRequest, ContractError, ControlStatus, Effect, EvidenceKind, EvidenceRecord, ExecutionMode,
    Goal, ObjectiveNotFound, ObjectiveResult, ObjectiveStatus, TaskState,
)
from backend.resolve.mocks import MockSentinel
from .conftest import make, prep, req


def kinds(svc, tid):
    return [m.kind.value for m in svc.snapshot(tid).milestones]


def test_idempotent_create_and_conflict(env):
    svc, *_ = env
    a = svc.create_task(req())
    assert svc.create_task(req()).task_id == a.task_id
    with pytest.raises(ContractError) as e:
        svc.create_task(req().model_copy(update={"complaint": "different"}))
    assert e.value.http_status == 409


def test_draft_task_has_no_submit_milestone(env):
    svc, *_ = env
    t = svc.create_task(req())
    assert "submit_claim" not in kinds(svc, t.task_id)
    t2 = svc.create_task(req("r2", Goal.FILE_CLAIM))
    assert "submit_claim" in kinds(svc, t2.task_id)


def test_live_read_only_flow_collects_evidence_then_stops_closed(env):
    svc, aegis, sent = env
    t = svc.create_task(req())
    svc.run(t.task_id)
    snap = svc.snapshot(t.task_id)
    statuses = {m.kind.value: m.status.value for m in snap.milestones}
    assert statuses["read_policy"] == "done" and statuses["locate_form"] == "done"
    assert all(e.accepted and e.execution_mode == ExecutionMode.LIVE for e in snap.evidence)
    # prepare_draft needs facts the user has not given: ask instead of dispatching
    assert snap.state == TaskState.WAITING_INPUT and snap.question.field == "product_name"
    assert statuses["prepare_draft"] == "pending"
    assert len(sent.put_calls) == 2
    assert snap.verified_outcome is None
    assert svc.snapshot(t.task_id).last_seq == snap.last_seq


def test_scope_registered_before_dispatch(env):
    svc, aegis, sent = env
    t = svc.create_task(req())
    prep(svc, t.task_id)
    svc.tick(t.task_id)
    assert t.task_id in aegis.scopes and len(sent.put_calls) == 1


def test_mock_evidence_rejected_when_live_required():
    svc, *_ = make(mode=ExecutionMode.MOCK)
    t = svc.create_task(req())
    svc.run(t.task_id)
    snap = svc.snapshot(t.task_id)
    assert snap.state == TaskState.FAILED and snap.error_code == "evidence_rejected"
    assert not snap.evidence[0].accepted
    assert snap.milestones[0].status.value == "failed"
    assert snap.plan_revision == 1   # mock evidence is not recoverable: no replan loop


class Scripted(MockSentinel):
    """Returns a customised first result."""
    def __init__(self, tweak, **kw):
        super().__init__(mode=ExecutionMode.LIVE, **kw)
        self.tweak = tweak

    def _result(self, task_id, objective_id, request):
        return self.tweak(super()._result(task_id, objective_id, request))


def _ev(res, **changes):
    return res.model_copy(update={"evidence": [res.evidence[0].model_copy(update=changes)]})


@pytest.mark.parametrize("changes,reason", [
    ({"task_id": "other"}, "task_mismatch"),
    ({"source_url": "http://evil.example/policy"}, "origin_not_allowed"),
    ({"source_url": "http://localhost:3000@evil.example/x"}, "origin_not_allowed"),
    ({"excerpt": "   "}, "empty_evidence"),
    ({"kind": EvidenceKind.RECEIPT}, "wrong_evidence_kind"),
])
def test_bad_evidence_never_advances(changes, reason):
    svc, *_ = make(sentinel=Scripted(lambda r: _ev(r, **changes)))
    t = svc.create_task(req())
    svc.run(t.task_id)
    snap = svc.snapshot(t.task_id)
    assert snap.state == TaskState.FAILED and snap.error_code == "evidence_rejected"
    assert snap.milestones[0].status.value == "failed"
    # foreign-task evidence is fatal (no replan); route-type problems replan max_replans (3) times then stop
    assert snap.plan_revision == (1 if reason == "task_mismatch" else 4)
    events = [e.summary for e in svc.events(t.task_id)]
    assert any(reason in s for s in events)


def test_stale_revision_goes_to_audit_not_plan(env):
    svc, aegis, sent = env
    t = svc.create_task(req())
    prep(svc, t.task_id)
    svc.tick(t.task_id)  # dispatch
    svc.tick(t.task_id)  # accept revision 1
    ob = svc.store.one("SELECT * FROM resolve_objectives WHERE task_id=?", (t.task_id,))
    assert ob["last_revision"] == 1
    stale = sent.get_objective(t.task_id, ob["objective_id"]).model_copy(update={"revision": 1})
    assert svc._accept(t.task_id, ob, stale) is False


def test_identity_mismatch_audited(env):
    svc, aegis, sent = env
    t = svc.create_task(req())
    prep(svc, t.task_id)
    svc.tick(t.task_id)
    ob = svc.store.one("SELECT * FROM resolve_objectives WHERE task_id=?", (t.task_id,))
    res = sent.get_objective(t.task_id, ob["objective_id"]).model_copy(update={"objective_id": "o_other", "revision": 9})
    assert svc._accept(t.task_id, ob, res) is False
    row = svc.store.one("SELECT reason FROM resolve_objective_audit ORDER BY id DESC")
    assert row["reason"] == "identity_mismatch"


class LossyOnce(MockSentinel):
    def __init__(self):
        super().__init__(mode=ExecutionMode.LIVE)
        self.failed = False

    def put_objective(self, task_id, objective_id, request):
        if not self.failed:
            self.failed = True
            raise ConnectionError("lost")   # never reached the sentinel
        return super().put_objective(task_id, objective_id, request)


def test_lost_put_requeries_same_objective_id():
    svc, aegis, sent = make(sentinel=LossyOnce())
    t = svc.create_task(req())
    svc.run(t.task_id)
    ids = {r["objective_id"] for r in svc.store.all("SELECT objective_id FROM resolve_objectives")}
    assert len(ids) == 2  # one per milestone, never a fresh id for the same milestone
    assert len({oid for _, oid in sent.put_calls}) == len(sent.put_calls)
    assert svc.snapshot(t.task_id).milestones[0].status.value == "done"


def test_pause_blocks_dispatch_and_resume_continues(env):
    svc, aegis, sent = env
    t = svc.create_task(req())
    aegis.set_status(ControlStatus.PAUSED)
    svc.run(t.task_id)
    assert sent.put_calls == [] and svc.snapshot(t.task_id).state == TaskState.PAUSED
    aegis.set_status(ControlStatus.RUNNING)
    svc.run(t.task_id)
    assert len(sent.put_calls) == 2


def test_kill_is_terminal_and_stops_dispatch(env):
    svc, aegis, sent = env
    t = svc.create_task(req())
    aegis.set_status(ControlStatus.KILLED)
    svc.run(t.task_id)
    aegis.set_status(ControlStatus.RUNNING)
    svc.run(t.task_id)
    assert svc.snapshot(t.task_id).state == TaskState.KILLED and sent.put_calls == []


def test_kill_pending_stops_new_objectives(env):
    svc, aegis, sent = env
    t = svc.create_task(req())
    aegis.set_status(ControlStatus.KILL_PENDING)
    svc.run(t.task_id)
    assert sent.put_calls == []


def test_events_ordered_and_resumable(env):
    svc, *_ = env
    t = svc.create_task(req())
    svc.run(t.task_id)
    ev = svc.events(t.task_id)
    assert [e.seq for e in ev] == list(range(1, len(ev) + 1))
    assert svc.events(t.task_id, after=ev[-1].seq) == []
    assert svc.snapshot(t.task_id).last_seq == ev[-1].seq


def test_restart_recovery_keeps_state_and_same_objective(tmp_path):
    db = str(tmp_path / "r.db")
    svc, aegis, sent = make(db=db)
    t = svc.create_task(req())
    prep(svc, t.task_id)
    svc.tick(t.task_id)                       # dispatched, result not yet accepted
    oid = svc.store.one("SELECT objective_id FROM resolve_objectives")["objective_id"]
    svc.store.close()
    svc2, _, _ = make(sentinel=sent, db=db)   # "restart" with the same sentinel state
    svc2.run(t.task_id)
    assert svc2.store.one("SELECT COUNT(*) c FROM resolve_objectives WHERE objective_id=?", (oid,))["c"] == 1
    assert svc2.snapshot(t.task_id).milestones[0].status.value == "done"
    assert len(sent.put_calls) == 2


def test_missing_fact_asks_then_resumes(env):
    svc, aegis, sent = env
    t = svc.create_task(req())
    svc.run(t.task_id)
    snap = svc.snapshot(t.task_id)
    assert snap.state == TaskState.WAITING_INPUT and snap.question.field == "product_name"
    q = snap.question
    with pytest.raises(ContractError):
        svc.answer(t.task_id, "q_wrong", AnswerRequest(value="x"))
    svc.answer(t.task_id, q.question_id, AnswerRequest(value="Acme X1"))
    svc.answer(t.task_id, q.question_id, AnswerRequest(value="Acme X1"))   # duplicate identical: no effect
    with pytest.raises(ContractError) as e:
        svc.answer(t.task_id, q.question_id, AnswerRequest(value="Other"))
    assert e.value.http_status == 409
    facts = svc.store.all("SELECT * FROM resolve_facts WHERE field='product_name'")
    assert len(facts) == 1 and facts[0]["source"] == "user_stated" and facts[0]["verification"] == "unverified"
