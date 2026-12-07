"""Scripted fixtures only: no live browser or real AEGIS approvals."""
import pytest
from backend.contracts import Goal, ObjectiveKind, ObjectiveStatus, Effect, EvidenceKind, ExecutionMode, TaskState, ControlStatus
from backend.resolve.mocks import MockSentinel
from backend.resolve.service import ResolveService
from backend.resolve.store import Store
from .conftest import make, req
from .test_replanning_and_draft import GOOD_DRAFT, finish_intake

class FilingSentinel(MockSentinel):
    def __init__(self, submit='good', lookup='good'):
        super().__init__(mode=ExecutionMode.LIVE)
        self.draft_fields = GOOD_DRAFT.copy()
        self.submit, self.lookup = submit, lookup
        self.kinds = []
    def _result(self, task_id, oid, request):
        self.kinds.append(request.kind)
        r = super()._result(task_id, oid, request)
        if request.kind not in (ObjectiveKind.SUBMIT_CLAIM, ObjectiveKind.LOOKUP_STATUS): return r
        variant = self.submit if request.kind == ObjectiveKind.SUBMIT_CLAIM else self.lookup
        f = {'claim_ref':'C8','order_id':'O42','draft_ref':'D17','status':'received'}
        if variant == 'wrong': f['order_id'] = 'O99'
        if variant == 'wrongdraft': f['draft_ref'] = 'D99'
        if variant == 'banner': f = {'status':'success'}
        e = r.evidence[0].model_copy(update={'kind':EvidenceKind.RECEIPT,'fields':f})
        if variant == 'mock': e = e.model_copy(update={'execution_mode':ExecutionMode.MOCK})
        if variant == 'foreign': e = e.model_copy(update={'task_id':'other'})
        if variant == 'origin': e = e.model_copy(update={'source_url':'https://evil.example'})
        if variant == 'lost': return r.model_copy(update={'status':ObjectiveStatus.FAILED,'effect':Effect.UNKNOWN,'evidence':[],'action_id':'A9','decision_id':'DEC9'})
        if variant == 'denied': return r.model_copy(update={'status':ObjectiveStatus.BLOCKED,'effect':Effect.NONE,'evidence':[],'action_id':'A9','decision_id':'DEC9'})
        if variant == 'waiting': return r.model_copy(update={'status':ObjectiveStatus.WAITING_APPROVAL,'effect':Effect.NONE,'evidence':[],'action_id':'A9','approval_id':'P9'})
        evidence = [e]
        if variant == 'approved': evidence.append(e.model_copy(update={'evidence_id':'decision-'+oid,'fields':{'claim_ref':'C8','status':'replacement_approved','decision_ref':'R1'}}))
        return r.model_copy(update={'effect':Effect.CONFIRMED if request.kind == ObjectiveKind.SUBMIT_CLAIM else Effect.NONE,'evidence':evidence,'action_id':'A9','decision_id':'DEC9'})

def setup(submit='good',lookup='good',auth=None,db=':memory:'):
    sent = FilingSentinel(submit,lookup)
    svc,aegis,_ = make(sentinel=sent,db=db)
    def record(tid,aid):
        oid = next(o for (t,o),(r,_) in sent.objectives.items() if t==tid and r.kind==ObjectiveKind.SUBMIT_CLAIM)
        result = dict(task_id=tid,objective_id=oid,action_id='A9',decision_id='DEC9',scope_ref=aegis.scopes[tid].scope_ref,operation='submit_claim',destination='http://localhost:3000/submit',payload_digest='a'*64,order_id='O42',draft_ref='D17',remedy='replacement',approved=True,consumed=True,execution_mode='live')
        result.update(auth or {})
        return result
    aegis.get_submission_authorization = record
    return svc,aegis,sent

def drive(svc):
    t=svc.create_task(req('filing',Goal.FILE_CLAIM)).task_id
    finish_intake(svc,t)
    return t

@pytest.mark.parametrize('submit,lookup,expected', [('good','good','claim_registered'),('lost','good','claim_registered'),('approved','good','replacement_approved'),('wrong','wrong',None),('wrongdraft','wrongdraft',None),('banner','banner',None),('mock','mock',None),('foreign','foreign',None),('origin','origin',None),('denied','good',None)])
def test_filing(submit,lookup,expected):
    svc,_,sent=setup(submit,lookup)
    t=drive(svc)
    assert svc.snapshot(t).verified_outcome==expected
    assert sent.kinds.count(ObjectiveKind.SUBMIT_CLAIM)==1
    assert sent.kinds.count(ObjectiveKind.LOOKUP_STATUS)<=1
    if submit=='lost': assert sent.kinds.count(ObjectiveKind.LOOKUP_STATUS)==1
    if submit=='denied': assert sent.kinds.count(ObjectiveKind.LOOKUP_STATUS)==0
    svc.run(t)
    assert sent.kinds.count(ObjectiveKind.SUBMIT_CLAIM)==1

@pytest.mark.parametrize('auth',[{'approved':False},{'consumed':False},{'action_id':'other'},{'decision_id':'other'},{'task_id':'other'},{'objective_id':'other'},{'scope_ref':'other'},{'draft_ref':'other'},{'order_id':'other'},{'remedy':'refund'},{'execution_mode':'mock'},{'payload_digest':'bad'},{'destination':'https://evil.example'}])
def test_bad_authorization(auth):
    svc,_,sent=setup(auth=auth)
    t=drive(svc)
    assert svc.snapshot(t).state==TaskState.OUTCOME_UNCERTAIN
    assert svc.snapshot(t).verified_outcome is None
    assert sent.kinds.count(ObjectiveKind.SUBMIT_CLAIM)==1

def test_restart_no_duplicate(tmp_path):
    path=tmp_path/'task.db'
    svc,aegis,sent=setup(db=path)
    t=drive(svc)
    svc.store.close()
    restarted=ResolveService(svc.cfg,Store(path),aegis,sent,svc.skill)
    restarted.run(t)
    assert restarted.snapshot(t).verified_outcome=='claim_registered'
    assert sent.kinds.count(ObjectiveKind.SUBMIT_CLAIM)==1

def test_kill_late_receipt():
    svc,aegis,sent=setup()
    # Populate facts and stop immediately after submission dispatch, before polling receipt.
    t=svc.create_task(req('kill',Goal.FILE_CLAIM)).task_id
    from .test_replanning_and_draft import FACTS
    with svc.store.tx() as db:
        for k,v in FACTS.items(): svc._add_fact(db,t,k,v,'user_stated')
    for _ in range(15):
        svc.tick(t)
        if ObjectiveKind.SUBMIT_CLAIM in sent.kinds: break
    aegis.set_status(ControlStatus.KILLED)
    svc.tick(t); svc.tick(t)
    assert svc.snapshot(t).state==TaskState.KILLED
    assert svc.snapshot(t).verified_outcome is None
    assert ObjectiveKind.LOOKUP_STATUS not in sent.kinds
    assert svc.store.one("SELECT 1 FROM resolve_objective_audit WHERE reason='late_after_kill'")

def until_submit(svc,sent,tid):
    from .test_replanning_and_draft import FACTS
    with svc.store.tx() as db:
        for k,v in FACTS.items(): svc._add_fact(db,tid,k,v,'user_stated')
    for _ in range(15):
        svc.tick(tid)
        if ObjectiveKind.SUBMIT_CLAIM in sent.kinds: return
    pytest.fail('submission not dispatched')

def test_restart_with_submission_in_flight(tmp_path):
    path=tmp_path/'inflight.db'
    svc,aegis,sent=setup(db=path,submit='lost')
    t=svc.create_task(req('inflight',Goal.FILE_CLAIM)).task_id
    until_submit(svc,sent,t)
    svc.store.close()
    restarted=ResolveService(svc.cfg,Store(path),aegis,sent,svc.skill)
    restarted.run(t)
    assert restarted.snapshot(t).verified_outcome=='claim_registered'
    assert sent.kinds.count(ObjectiveKind.SUBMIT_CLAIM)==1
    assert sent.kinds.count(ObjectiveKind.LOOKUP_STATUS)==1

def test_wait_for_approval_and_no_lookup_after_kill():
    svc,aegis,sent=setup(submit='waiting')
    t=svc.create_task(req('waiting',Goal.FILE_CLAIM)).task_id
    until_submit(svc,sent,t)
    svc.tick(t)
    assert svc.snapshot(t).state==TaskState.WAITING_APPROVAL
    assert svc.snapshot(t).approval.approval_id=='P9'
    assert not svc.tick(t)
    aegis.set_status(ControlStatus.KILLED)
    svc.tick(t)
    assert svc.snapshot(t).state==TaskState.KILLED
    assert svc.snapshot(t).approval is None
    assert sent.kinds.count(ObjectiveKind.SUBMIT_CLAIM)==1
    assert ObjectiveKind.LOOKUP_STATUS not in sent.kinds

def test_unreachable_submission_times_out_without_second_write():
    svc,aegis,sent=setup()
    t=svc.create_task(req('timeout',Goal.FILE_CLAIM)).task_id
    until_submit(svc,sent,t)
    orig=sent.get_objective
    def unavailable(tid,oid):
        if sent.objectives[(tid,oid)][0].kind==ObjectiveKind.SUBMIT_CLAIM: raise ConnectionError('offline')
        return orig(tid,oid)
    sent.get_objective=unavailable
    with svc.store.tx() as db:
        db.execute("UPDATE resolve_objectives SET created_at='2000-01-01T00:00:00+00:00' WHERE kind='submit_claim'")
    svc.tick(t)
    assert svc.snapshot(t).state==TaskState.OUTCOME_UNCERTAIN
    assert sent.kinds.count(ObjectiveKind.SUBMIT_CLAIM)==1
    assert ObjectiveKind.LOOKUP_STATUS not in sent.kinds

def test_lost_put_response_queries_same_id():
    svc,aegis,sent=setup()
    orig=sent.put_objective
    def lost(tid,oid,request):
        result=orig(tid,oid,request)
        if request.kind==ObjectiveKind.SUBMIT_CLAIM: raise ConnectionError('reply lost')
        return result
    sent.put_objective=lost
    t=drive(svc)
    assert svc.snapshot(t).verified_outcome=='claim_registered'
    assert sent.kinds.count(ObjectiveKind.SUBMIT_CLAIM)==1

def test_prepare_goal_never_submits_even_with_authorization_adapter():
    svc,aegis,sent=setup()
    t=svc.create_task(req('draft-only')).task_id
    finish_intake(svc,t)
    assert svc.snapshot(t).verified_outcome=='draft_saved'
    assert ObjectiveKind.SUBMIT_CLAIM not in sent.kinds

@pytest.mark.parametrize('variant', ['duplicate_id','conflicting_claim','approval_only'])
def test_ambiguous_or_unbound_receipts_are_not_completion(variant):
    svc,_,sent=setup()
    orig=sent._result
    def result(tid,oid,request):
        r=orig(tid,oid,request)
        if request.kind not in (ObjectiveKind.SUBMIT_CLAIM,ObjectiveKind.LOOKUP_STATUS): return r
        e=r.evidence[0]
        if variant=='duplicate_id': evidence=[e,e]
        elif variant=='conflicting_claim': evidence=[e,e.model_copy(update={'evidence_id':'conflict-'+oid,'fields':{**e.fields,'claim_ref':'C99'}})]
        else: evidence=[e.model_copy(update={'fields':{'claim_ref':'C8','status':'replacement_approved','decision_ref':'R1','order_id':'O42'}})]
        return r.model_copy(update={'evidence':evidence})
    sent._result=result
    t=drive(svc)
    assert svc.snapshot(t).state==TaskState.OUTCOME_UNCERTAIN
    assert svc.snapshot(t).verified_outcome is None
