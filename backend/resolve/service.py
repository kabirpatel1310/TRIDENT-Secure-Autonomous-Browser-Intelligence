"""Bounded task orchestration for RESOLVE (draft and authorized filing).

tick() performs at most one state-changing step and is idempotent; run() loops tick() under
hard bounds. RESOLVE never calls a browser: it delegates objectives to SENTINEL, and AEGIS
owns authorization and control state.
"""
import hashlib
import json
import logging
import re
import threading
import time
import uuid

from ..contracts import (
    TERMINAL_STATES, AegisPort, AnswerRequest, ContractError, ControlStatus, EvidenceRecord,
    EvidenceRef, Goal, Milestone, MilestoneStatus, ObjectiveKind, ObjectiveNotFound,
    ObjectiveRequest, ObjectiveResult, ObjectiveStatus, PendingApproval, Question,
    ScopeRequest, SentinelPort, TaskCreated, TaskCreateRequest, TaskEvent, TaskSnapshot,
    TaskState, Verdict, OBJECTIVE_FINAL, Effect,
)
from .config import RuntimeConfig
from .evidence import FATAL_REASONS, evaluate_draft_saved, evaluate_read_only, origin_allowed
from .filing import SubmissionAuthorization, authorization_matches, evaluate_receipt
from .facts import FACT_FIELDS, _CTRL, appears_in, clean_fact
from .intent import IntentKind, validate_plan_proposal
from .invoice import extract_invoice
from .llm import LLMError
from .scope import kind_permitted
from .skill import Skill
from .store import Store, add_event, dumps, now

log = logging.getLogger("resolve")
READ_ONLY = {ObjectiveKind.READ_POLICY, ObjectiveKind.LOCATE_FORM}


def _id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


class ResolveService:
    def __init__(self, config: RuntimeConfig, store: Store, aegis: AegisPort,
                 sentinel: SentinelPort, skill: Skill, brain=None):
        if not config.execution.enabled or skill.name not in config.execution.enabled_skills:
            raise RuntimeError("Execution or the warranty skill is not enabled in runtime.yaml")
        self.cfg, self.store, self.aegis, self.sentinel, self.skill = config, store, aegis, sentinel, skill
        self.brain = brain if config.intelligence.enabled else None
        self._run_locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()

    # ------------------------------------------------------------------ intake
    def create_task(self, req: TaskCreateRequest) -> TaskCreated:
        if req.goal not in self.skill.supported_goals:
            raise ContractError("unsupported_goal", "Goal is not supported by an enabled skill")
        digest = hashlib.sha256(req.model_dump_json().encode()).hexdigest()
        with self.store.tx() as db:
            row = db.execute("SELECT task_id, request_digest FROM resolve_tasks WHERE request_id=?",
                             (req.request_id,)).fetchone()
            if row:
                if row["request_digest"] != digest:
                    raise ContractError("request_id_conflict", "request_id reused with different content", 409)
                task_id = row["task_id"]
            else:
                task_id = _id("t")
                ts = now()
                db.execute(
                    "INSERT INTO resolve_tasks(task_id,request_id,request_digest,goal,complaint,restrictions,"
                    "document_refs,state,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (task_id, req.request_id, digest, req.goal.value, req.complaint, dumps(req.restrictions),
                     dumps(req.document_refs), TaskState.PLANNING.value, ts, ts))
                add_event(db, task_id, "task_created", "resolve", f"Task created, goal={req.goal.value}")
                db.execute("INSERT INTO resolve_facts VALUES(?,?,?,?,?,?,?)",
                           (task_id, _id("f"), "complaint", req.complaint, "user_stated", "unverified", ts))
                for i, kind in enumerate(self.skill.goals[req.goal]):
                    if kind not in self.skill.milestone_text or not kind_permitted(req.goal, kind):
                        continue
                    db.execute("INSERT INTO resolve_milestones VALUES(?,?,?,?,?,?,?)",
                               (task_id, f"m{i + 1}", i, kind.value, self.skill.milestone_text[kind].title,
                                MilestoneStatus.PENDING.value, 1))
                add_event(db, task_id, "plan_created", "resolve", "Plan revision 1 created")
        snap = self.snapshot(task_id)
        return TaskCreated(task_id=task_id, state=snap.state, question=snap.question)

    def answer(self, task_id: str, question_id: str, req: AnswerRequest) -> TaskSnapshot:
        with self.store.tx() as db:
            q = db.execute("SELECT * FROM resolve_questions WHERE task_id=? AND question_id=?",
                           (task_id, question_id)).fetchone()
            if not q:
                raise ContractError("question_not_found", "No such question", 404)
            if q["status"] == "answered":
                if q["answer"] != req.value:
                    raise ContractError("answer_conflict", "Question already answered differently", 409)
            else:
                t = db.execute("SELECT state FROM resolve_tasks WHERE task_id=?", (task_id,)).fetchone()
                if TaskState(t["state"]) != TaskState.WAITING_INPUT:
                    raise ContractError("question_not_open", "Task is not waiting for input", 409)
                value = self._validate_answer(q["field"], req.value)
                db.execute("UPDATE resolve_questions SET status='answered', answer=? WHERE task_id=? AND question_id=?",
                           (req.value, task_id, question_id))
                self._add_fact(db, task_id, q["field"], value, "user_stated")
                self._set_state(db, task_id, TaskState.EXECUTING, "answer_received", "resolve",
                                f"Answer received for {q['field']}")
        return self.snapshot(task_id)

    @staticmethod
    def _validate_answer(field: str, raw: str) -> str:
        if field == "replan_guidance":
            text = _CTRL.sub("", raw).strip()
            if not text or len(text) > 500:
                raise ContractError("invalid_answer", "Guidance must be 1-500 characters", 422)
            return text
        if field in FACT_FIELDS:
            clean = clean_fact(field, raw)
            if clean is None:
                raise ContractError("invalid_answer", f"That is not a valid value for {field}", 422)
            return clean
        return raw

    def _add_fact(self, db, task_id: str, field: str, value: str, source: str, verification: str = "unverified"):
        db.execute("INSERT INTO resolve_facts VALUES(?,?,?,?,?,?,?)",
                   (task_id, _id("f"), field, value, source, verification, now()))

    # ------------------------------------------------------------------ reads
    def snapshot(self, task_id: str) -> TaskSnapshot:
        with self.store.tx() as db:  # one transaction => state and seq describe the same commit
            t = db.execute("SELECT * FROM resolve_tasks WHERE task_id=?", (task_id,)).fetchone()
            if not t:
                raise ContractError("task_not_found", "No such task", 404)
            seq = db.execute("SELECT COALESCE(MAX(seq),0) FROM resolve_events WHERE task_id=?", (task_id,)).fetchone()[0]
            ms = db.execute("SELECT * FROM resolve_milestones WHERE task_id=? ORDER BY ord", (task_id,)).fetchall()
            q = db.execute("SELECT * FROM resolve_questions WHERE task_id=? AND status='open'", (task_id,)).fetchone()
            ob = db.execute("SELECT approval_id, action_id FROM resolve_objectives WHERE task_id=? AND closed=0 "
                            "AND approval_id IS NOT NULL", (task_id,)).fetchone()
            ev = db.execute("SELECT * FROM resolve_evidence WHERE task_id=? ORDER BY rowid", (task_id,)).fetchall()
        evidence = []
        for r in ev:
            rec = json.loads(r["record"])
            evidence.append(EvidenceRef(evidence_id=r["evidence_id"], objective_id=r["objective_id"],
                                        source_url=rec["source_url"], execution_mode=rec["execution_mode"],
                                        accepted=bool(r["accepted"])))
        return TaskSnapshot(
            task_id=task_id, state=TaskState(t["state"]), last_seq=seq, plan_revision=t["plan_revision"],
            goal=Goal(t["goal"]),
            milestones=[Milestone(milestone_id=m["milestone_id"], kind=m["kind"], title=m["title"],
                                  status=m["status"]) for m in ms],
            question=Question(question_id=q["question_id"], field=q["field"], question=q["question"]) if q else None,
            approval=PendingApproval(approval_id=ob["approval_id"], action_id=ob["action_id"]) if ob and TaskState(t["state"]) not in TERMINAL_STATES else None,
            verified_outcome=t["verified_outcome"], error_code=t["error_code"], evidence=evidence)

    def events(self, task_id: str, after: int = 0) -> list[TaskEvent]:
        if not self.store.one("SELECT 1 FROM resolve_tasks WHERE task_id=?", (task_id,)):
            raise ContractError("task_not_found", "No such task", 404)
        rows = self.store.all("SELECT * FROM resolve_events WHERE task_id=? AND seq>? ORDER BY seq", (task_id, after))
        return [TaskEvent(**dict(r)) for r in rows]

    # ------------------------------------------------------------------ orchestration
    def run(self, task_id: str) -> None:
        """Drive a task until it blocks or terminates. One runner per task; bounded by max_iterations."""
        with self._guard:
            lock = self._run_locks.setdefault(task_id, threading.Lock())
        if not lock.acquire(blocking=False):
            return
        try:
            progressed = 0
            while progressed < self.cfg.planning.max_iterations:
                if self.tick(task_id):
                    progressed += 1
                    continue
                state = TaskState(self.store.one("SELECT state FROM resolve_tasks WHERE task_id=?", (task_id,))["state"])
                if state in TERMINAL_STATES or state == TaskState.WAITING_INPUT:
                    return
                if not self._has_active_objective(task_id):
                    return  # paused / kill_pending: the supervisor re-triggers run() later
                time.sleep(self.cfg.execution.poll_interval_s)
            if self.store.one("SELECT 1 FROM resolve_submissions WHERE task_id=?", (task_id,)):
                self._uncertain(task_id, "iteration_limit", "Filing not reconciled within iteration limit")
            else:
                self._fail(task_id, "iteration_limit", "Iteration limit reached")
        except Exception as exc:  # never leak details; fail closed
            log.exception("run failed for %s", task_id)
            if self.store.one("SELECT 1 FROM resolve_submissions WHERE task_id=?", (task_id,)):
                self._uncertain(task_id, "internal_error", "Filing could not be reconciled")
            else:
                self._fail(task_id, "internal_error", type(exc).__name__)
        finally:
            lock.release()

    def tick(self, task_id: str) -> bool:
        t = self.store.one("SELECT * FROM resolve_tasks WHERE task_id=?", (task_id,))
        if not t:
            raise ContractError("task_not_found", "No such task", 404)
        state = TaskState(t["state"])
        if state in TERMINAL_STATES:
            return self._audit_late(task_id) if state == TaskState.KILLED else False
        control = self.aegis.get_control(task_id)
        if control.status == ControlStatus.KILLED:
            with self.store.tx() as db:
                self._set_state(db, task_id, TaskState.KILLED, "task_killed", "aegis", "Task killed")
            return True
        if control.status == ControlStatus.KILL_PENDING:
            return False
        if control.status == ControlStatus.PAUSED:
            if state in (TaskState.EXECUTING, TaskState.PLANNING):
                with self.store.tx() as db:
                    self._set_state(db, task_id, TaskState.PAUSED, "task_paused", "aegis", "Task paused")
                return True
            return self._poll_active(task_id) if state == TaskState.PAUSED else False
        if state == TaskState.PAUSED:
            with self.store.tx() as db:
                self._set_state(db, task_id, TaskState.EXECUTING, "task_resumed", "aegis", "Task resumed")
            return True
        if state == TaskState.WAITING_INPUT:
            return False
        step = self._next_prep_step(task_id) if state == TaskState.PLANNING else None
        if step:
            return self._prepare(task_id, t, step)
        if self._has_active_objective(task_id):
            return self._poll_active(task_id)
        return self._dispatch_next(task_id, t)

    # -- preparation: documents -> understanding -> plan proposal (all before the first dispatch)
    PREP_STEPS = ("documents", "understand", "plan")

    def _next_prep_step(self, task_id: str):
        done = {r["step"] for r in self.store.all("SELECT step FROM resolve_prep WHERE task_id=?", (task_id,))}
        return next((x for x in self.PREP_STEPS if x not in done), None)

    def _prepare(self, task_id: str, t, step: str) -> bool:
        getattr(self, f"_prep_{step}")(task_id, t)
        with self.store.tx() as db:
            db.execute("INSERT OR IGNORE INTO resolve_prep VALUES(?,?)", (task_id, step))
        return True

    def _prep_documents(self, task_id: str, t) -> None:
        seen: set[str] = {r["field"] for r in self.store.all(
            "SELECT field FROM resolve_facts WHERE task_id=? AND source='document_extracted'", (task_id,))}
        for ref in json.loads(t["document_refs"]):
            res = extract_invoice(self.cfg.documents_dir(), ref, self.cfg.documents.max_bytes,
                                  self.cfg.documents.max_pages)
            with self.store.tx() as db:
                added = 0
                for fld, val in res.fields.items():
                    if fld not in seen:
                        seen.add(fld)
                        added += 1
                        self._add_fact(db, task_id, fld, val, "document_extracted")
                add_event(db, task_id, "document_processed", "resolve",
                          f"{ref}: " + (res.error or f"{added} field(s) extracted (unverified)"))
                if res.suspicious:
                    add_event(db, task_id, "suspicious_content", "resolve",
                              f"{ref}: instruction-like text detected and ignored")

    def _prep_understand(self, task_id: str, t) -> None:
        if not self.brain:
            return
        try:
            intent = self.brain.classify_task(t["complaint"], Goal(t["goal"]))
        except LLMError as exc:
            with self.store.tx() as db:
                add_event(db, task_id, "intent_unavailable", "resolve", f"Intent check skipped: {type(exc).__name__}")
            return
        accepted = discarded = 0
        with self.store.tx() as db:
            for f in intent.facts:
                clean = clean_fact(f.field, f.value) if f.field in self.skill.fact_questions else None
                if clean is not None and appears_in(f.value, t["complaint"]):
                    accepted += 1
                    self._add_fact(db, task_id, f.field, clean, "user_stated")
                else:
                    discarded += 1
            add_event(db, task_id, "intent_classified", "resolve",
                      f"{intent.kind.value}; facts accepted {accepted}, discarded {discarded}")
        if intent.kind == IntentKind.REJECTED:
            self._fail(task_id, "request_rejected", "Request rejected by intent check")
        elif intent.kind in (IntentKind.UNSUPPORTED, IntentKind.ADVISORY):
            self._fail(task_id, "unsupported_task", "Not a supported executable warranty task")

    def _prep_plan(self, task_id: str, t) -> None:
        if not self.brain:
            return
        goal = Goal(t["goal"])
        try:
            proposal = self.brain.propose_plan(goal)
        except LLMError as exc:
            with self.store.tx() as db:
                add_event(db, task_id, "plan_proposal_unavailable", "resolve", type(exc).__name__)
            return
        why = validate_plan_proposal(goal, self.skill, proposal.kinds)
        with self.store.tx() as db:
            if why:
                add_event(db, task_id, "plan_proposal_rejected", "resolve", f"Template kept: {why}")
                return
            current = [r["kind"] for r in db.execute(
                "SELECT kind FROM resolve_milestones WHERE task_id=? ORDER BY ord", (task_id,))]
            if current == [k.value for k in proposal.kinds]:
                return
            db.execute("DELETE FROM resolve_milestones WHERE task_id=? AND status='pending'", (task_id,))
            for i, kind in enumerate(proposal.kinds):
                db.execute("INSERT INTO resolve_milestones VALUES(?,?,?,?,?,?,?)",
                           (task_id, f"m{i + 1}", i, kind.value, self.skill.milestone_text[kind].title, "pending", 1))
            add_event(db, task_id, "plan_adjusted", "resolve",
                      "Plan adjusted: " + ", ".join(k.value for k in proposal.kinds))

    # -- dispatch
    def _dispatch_next(self, task_id: str, t) -> bool:
        goal = Goal(t["goal"])
        m = self.store.one("SELECT * FROM resolve_milestones WHERE task_id=? AND status='pending' ORDER BY ord LIMIT 1",
                           (task_id,))
        if not m:
            if goal == Goal.FILE_CLAIM and self.store.one("SELECT 1 FROM resolve_submissions WHERE task_id=?", (task_id,)):
                return self._uncertain(task_id, "receipt_unverified", "No remaining reconciliation milestone")
            return self._fail(task_id, "verification_not_implemented",
                              "All milestones done without a verified outcome")
        kind = ObjectiveKind(m["kind"])
        if not kind_permitted(goal, kind):
            return self._fail(task_id, "kind_not_permitted_for_goal", f"{kind.value} is not allowed for {goal.value}")
        if kind not in self.skill.implemented_capabilities:
            return self._fail(task_id, "capability_not_implemented", f"{kind.value} is not implemented yet")
        if kind == ObjectiveKind.SUBMIT_CLAIM:
            if not callable(getattr(self.aegis, 'get_submission_authorization', None)):
                return self._fail(task_id, 'authorization_adapter_missing', 'Filing disabled without AEGIS authorization lookup')
            if not self.store.one("SELECT 1 FROM resolve_facts WHERE task_id=? AND field='draft_ref' AND verification='verified'", (task_id,)):
                return self._fail(task_id, 'draft_unverified', 'Verified draft required')
        if kind == ObjectiveKind.LOOKUP_STATUS and not self.store.one("SELECT 1 FROM resolve_submissions WHERE task_id=?", (task_id,)):
            return self._fail(task_id, 'submission_missing', 'No submission to reconcile')
        if t["dispatch_count"] >= self.cfg.planning.max_iterations:
            if kind == ObjectiveKind.LOOKUP_STATUS:
                return self._uncertain(task_id, "iteration_limit", "Reconciliation budget exhausted")
            return self._fail(task_id, "iteration_limit", "Dispatch budget exhausted")

        missing = self._missing_fact(task_id, kind)
        if missing:
            field, question = missing
            with self.store.tx() as db:
                qid = _id("q")
                db.execute("INSERT INTO resolve_questions VALUES(?,?,?,?,?,NULL)", (task_id, qid, field, question, "open"))
                self._set_state(db, task_id, TaskState.WAITING_INPUT, "question_asked", "resolve", f"Needs {field}")
            return True

        scope_ref = t["scope_ref"]
        if not scope_ref:
            try:
                grant = self.aegis.register_scope(task_id, ScopeRequest(
                    goal=goal, restrictions=json.loads(t["restrictions"])))
            except Exception:
                return self._fail(task_id, "scope_registration_failed", "AEGIS did not grant a scope (fail closed)")
            scope_ref = grant.scope_ref
            with self.store.tx() as db:
                db.execute("UPDATE resolve_tasks SET scope_ref=? WHERE task_id=?", (scope_ref, task_id))
                add_event(db, task_id, "scope_registered", "aegis", "Task scope registered")

        text = self.skill.milestone_text[kind]
        request = ObjectiveRequest(
            milestone_id=m["milestone_id"], plan_revision=t["plan_revision"], kind=kind,
            objective=self._objective_text(task_id, m["milestone_id"], text.objective, t["restrictions"]), fact_refs=self._fact_refs(task_id, kind), scope_ref=scope_ref,
            expected_evidence=text.expected_evidence, max_actions=self.cfg.execution.default_max_actions,
            timeout_s=self.cfg.execution.default_timeout_s)
        objective_id = _id("o")
        with self.store.tx() as db:  # persist BEFORE dispatch
            current = db.execute("SELECT state FROM resolve_tasks WHERE task_id=?", (task_id,)).fetchone()[0]
            if TaskState(current) in TERMINAL_STATES | {TaskState.PAUSED, TaskState.WAITING_INPUT}:
                return False
            if db.execute("SELECT status FROM resolve_milestones WHERE task_id=? AND milestone_id=?", (task_id,m["milestone_id"])).fetchone()[0] != "pending":
                return False
            if db.execute("SELECT 1 FROM resolve_objectives WHERE task_id=? AND closed=0", (task_id,)).fetchone():
                return False
            if kind == ObjectiveKind.SUBMIT_CLAIM:
                if db.execute("SELECT 1 FROM resolve_submissions WHERE task_id=?", (task_id,)).fetchone():
                    self._set_state(db, task_id, TaskState.OUTCOME_UNCERTAIN, 'duplicate_prevented', 'resolve', 'Second filing refused')
                    return True
                db.execute("INSERT INTO resolve_submissions(task_id,objective_id) VALUES(?,?)", (task_id, objective_id))
            db.execute("INSERT INTO resolve_objectives(task_id,objective_id,milestone_id,plan_revision,kind,payload,"
                       "status,created_at) VALUES(?,?,?,?,?,?,?,?)",
                       (task_id, objective_id, m["milestone_id"], t["plan_revision"], kind.value,
                        request.model_dump_json(), "created", now()))
            db.execute("UPDATE resolve_milestones SET status='active' WHERE task_id=? AND milestone_id=?",
                       (task_id, m["milestone_id"]))
            db.execute("UPDATE resolve_tasks SET dispatch_count=dispatch_count+1 WHERE task_id=?", (task_id,))
            self._set_state(db, task_id, TaskState.EXECUTING, "objective_dispatched", "resolve",
                            f"Objective {objective_id} ({kind.value}) dispatched")
        self._send(task_id, objective_id, request)
        return True

    def _objective_text(self, task_id: str, milestone_id: str, base: str, restrictions_json: str) -> str:
        """Base objective + user restrictions + sanitized failure context (error codes and allowed-origin
        URLs only; raw SENTINEL findings are untrusted and never copied into a new objective)."""
        parts = [base]
        restrictions = json.loads(restrictions_json)
        if restrictions:
            parts.append("User restrictions (must be preserved): " + "; ".join(restrictions))
        rows = self.store.all("SELECT category, error_code, routes FROM resolve_failures WHERE task_id=? "
                              "AND milestone_id=? ORDER BY id", (task_id, milestone_id))
        if rows:
            g = self.store.one("SELECT value FROM resolve_facts WHERE task_id=? AND field='replan_guidance' "
                               "ORDER BY created_at DESC, rowid DESC LIMIT 1", (task_id,))
            if g:
                parts.append("User guidance: " + g["value"])
            codes = sorted({r["error_code"] for r in rows if r["category"] == "failed"})
            denied = sorted({r["error_code"] for r in rows if r["category"] == "denied"})
            routes = sorted({u for r in rows for u in json.loads(r["routes"])})
            parts.append(f"Retry after {len(rows)} failed attempt(s).")
            if codes:
                parts.append("Previous error codes: " + ", ".join(codes) + ".")
            if routes:
                parts.append("Do not repeat these routes: " + ", ".join(routes) + ".")
            if denied:
                parts.append("Denied by AEGIS, do not attempt again: " + ", ".join(denied) + ".")
        return " ".join(parts)

    def _send(self, task_id: str, objective_id: str, request: ObjectiveRequest) -> None:
        try:
            self.sentinel.put_objective(task_id, objective_id, request)
        except Exception:
            # Lost response: keep the SAME objective_id; the next poll re-queries it.
            log.warning("put_objective failed for %s; will re-query same id", objective_id)

    def _missing_fact(self, task_id: str, kind: ObjectiveKind):
        have = {r["field"] for r in self.store.all("SELECT field FROM resolve_facts WHERE task_id=?", (task_id,))}
        for fact in self.skill.required_facts.get(kind, []):
            if fact not in have:
                return fact, self.skill.fact_questions[fact]
        return None

    def _fact_refs(self, task_id: str, kind: ObjectiveKind) -> list[str]:
        wanted = set(self.skill.required_facts.get(kind, [])) | {"complaint"}
        if kind in (ObjectiveKind.SUBMIT_CLAIM, ObjectiveKind.LOOKUP_STATUS):
            wanted.add("draft_ref")
        return [r["fact_id"] for r in self.store.all("SELECT fact_id, field FROM resolve_facts WHERE task_id=?", (task_id,))
                if r["field"] in wanted]

    # -- poll / accept
    def _has_active_objective(self, task_id: str) -> bool:
        return self.store.one("SELECT 1 FROM resolve_objectives WHERE task_id=? AND closed=0", (task_id,)) is not None

    def _poll_active(self, task_id: str) -> bool:
        ob = self.store.one("SELECT * FROM resolve_objectives WHERE task_id=? AND closed=0", (task_id,))
        if not ob:
            return False
        try:
            res = self.sentinel.get_objective(task_id, ob["objective_id"])
        except ObjectiveNotFound:
            if ObjectiveKind(ob['kind']) == ObjectiveKind.SUBMIT_CLAIM:
                # The frozen contract permits replay of the SAME immutable ID;
                # never allocate a new filing objective. Avoid even replay here.
                return self._expire_read_only(task_id, ob)
            if self._expire_read_only(task_id, ob):
                return True
            self._send(task_id, ob["objective_id"], ObjectiveRequest.model_validate_json(ob["payload"]))
            return False
        except Exception:
            return self._expire_read_only(task_id, ob)
        if self._accept(task_id, ob, res):
            return True
        return self._expire_read_only(task_id, ob)

    def _expire_read_only(self, task_id: str, ob) -> bool:
        """Read-only objectives (effect none) time out into recovery. Any other kind may have written,
        so a timeout there is outcome_uncertain, never a blind retry."""
        from datetime import datetime, timezone
        if ob["status"] == "waiting_approval":
            return False
        limit = ObjectiveRequest.model_validate_json(ob["payload"]).timeout_s + 10
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(ob["created_at"])).total_seconds()
        if age <= limit:
            return False
        with self.store.tx() as db:
            db.execute("UPDATE resolve_objectives SET closed=1, status='failed', effect=? WHERE task_id=? AND objective_id=?",
                       ('none' if ObjectiveKind(ob['kind']) in READ_ONLY | {ObjectiveKind.LOOKUP_STATUS} else 'unknown', task_id, ob["objective_id"]))
            db.execute("UPDATE resolve_milestones SET status='failed' WHERE task_id=? AND milestone_id=?",
                       (task_id, ob["milestone_id"]))
            self._record_failure(db, task_id, ob, "failed", "objective_timeout", [])
        if ObjectiveKind(ob['kind']) == ObjectiveKind.SUBMIT_CLAIM:
            return self._uncertain(task_id, "submission_timeout", "Submission still unresolved; cannot safely start overlapping objective")
        if ObjectiveKind(ob["kind"]) in READ_ONLY:
            return self._recover(task_id, ob, "objective_timeout", denied=False)
        return self._uncertain(task_id, "objective_timeout", "Objective timed out; effect unknown")

    def _audit(self, db, task_id, res: ObjectiveResult, accepted: bool, reason: str):
        db.execute("INSERT INTO resolve_objective_audit(task_id,objective_id,revision,accepted,reason,result,at) "
                   "VALUES(?,?,?,?,?,?,?)", (task_id, res.objective_id, res.revision, int(accepted), reason,
                                             res.model_dump_json(), now()))

    def _accept(self, task_id: str, ob, res: ObjectiveResult) -> bool:
        if res.task_id != task_id or res.objective_id != ob["objective_id"]:
            with self.store.tx() as db:
                self._audit(db, task_id, res, False, "identity_mismatch")
            return False
        if res.revision <= ob["last_revision"]:
            return False  # already processed / stale; unchanged revisions are not re-audited
        kind = ObjectiveKind(ob["kind"])
        state_now = TaskState(self.store.one("SELECT state FROM resolve_tasks WHERE task_id=?", (task_id,))["state"])

        if res.status not in OBJECTIVE_FINAL:
            with self.store.tx() as db:
                self._audit(db, task_id, res, True, "progress")
                db.execute("UPDATE resolve_objectives SET status=?, last_revision=?, effect=?, action_id=?, approval_id=? "
                           "WHERE task_id=? AND objective_id=?",
                           (res.status.value, res.revision, res.effect.value, res.action_id, res.approval_id,
                            task_id, res.objective_id))
                if kind == ObjectiveKind.SUBMIT_CLAIM:
                    db.execute("UPDATE resolve_submissions SET action_id=COALESCE(action_id,?),decision_id=COALESCE(decision_id,?) WHERE task_id=?", (res.action_id,res.decision_id,task_id))
                if res.status == ObjectiveStatus.WAITING_APPROVAL and state_now == TaskState.EXECUTING:
                    self._set_state(db, task_id, TaskState.WAITING_APPROVAL, "approval_required", "aegis",
                                    "Waiting for user approval")
                elif res.status != ObjectiveStatus.WAITING_APPROVAL and state_now == TaskState.WAITING_APPROVAL:
                    self._set_state(db, task_id, TaskState.EXECUTING, "approval_resolved", "aegis", "Approval resolved")
            return True

        if kind in (ObjectiveKind.SUBMIT_CLAIM, ObjectiveKind.LOOKUP_STATUS):
            return self._accept_filing(task_id, ob, res)
        routes = [e.source_url for e in res.evidence if origin_allowed(e.source_url, self.cfg.sandbox.allowed_origins)]
        close = ("UPDATE resolve_objectives SET status=?, last_revision=?, effect=?, closed=1 "
                 "WHERE task_id=? AND objective_id=?")
        closeargs = (res.status.value, res.revision, res.effect.value, task_id, res.objective_id)

        if res.status != ObjectiveStatus.SUCCEEDED:
            code = res.error_code if res.error_code and re.fullmatch(r"[a-z0-9_]{1,64}", res.error_code) \
                else res.status.value
            denied = res.status == ObjectiveStatus.BLOCKED
            with self.store.tx() as db:
                self._audit(db, task_id, res, True, "terminal_failure")
                db.execute(close, closeargs)
                db.execute("UPDATE resolve_milestones SET status='failed' WHERE task_id=? AND milestone_id=?",
                           (task_id, ob["milestone_id"]))
            if res.effect != Effect.NONE:   # a write may have happened: never replan or retry blindly
                with self.store.tx() as db:
                    self._record_failure(db, task_id, ob, "failed", code, routes)
                return self._uncertain(task_id, f"effect_{res.effect.value}", f"Objective {res.status.value} with effect {res.effect.value}")
            return self._recover(task_id, ob, code, denied=denied, routes=routes)

        if kind in READ_ONLY and res.effect != Effect.NONE:
            with self.store.tx() as db:
                self._audit(db, task_id, res, False, "unexpected_read_effect")
                db.execute(close, closeargs)
                db.execute("UPDATE resolve_milestones SET status='failed' WHERE task_id=? AND milestone_id=?",
                           (task_id, ob["milestone_id"]))
                self._set_state(db, task_id, TaskState.OUTCOME_UNCERTAIN, "unexpected_read_effect",
                                "resolve", "Read objective reported a possible write", "unexpected_read_effect")
            return True
        if kind in READ_ONLY:
            ev = evaluate_read_only(kind, task_id, ob["objective_id"], res.evidence,
                                    self.cfg.sandbox.allowed_origins, self.cfg.evidence.require_live)
        elif kind == ObjectiveKind.PREPARE_DRAFT:
            ev = evaluate_draft_saved(task_id, ob["objective_id"], res.evidence, self._facts(task_id),
                                      self.cfg.sandbox.allowed_origins)
        else:
            return self._fail(task_id, "verifier_not_implemented", f"No verifier for {kind.value}")

        goal = Goal(self.store.one("SELECT goal FROM resolve_tasks WHERE task_id=?", (task_id,))["goal"])
        with self.store.tx() as db:
            self._audit(db, task_id, res, True, f"verdict_{ev.verdict.value}")
            reasons = {d.evidence_id: d for d in ev.decisions}
            for e in res.evidence:
                d = reasons.get(e.evidence_id)
                db.execute("INSERT OR REPLACE INTO resolve_evidence VALUES(?,?,?,?,?,?)",
                           (task_id, e.evidence_id, e.objective_id, e.model_dump_json(),
                            int(bool(d and d.accepted)), d.reason if d else "unchecked"))
            db.execute(close, closeargs)
            if ev.verdict == Verdict.MET:
                db.execute("UPDATE resolve_milestones SET status='done' WHERE task_id=? AND milestone_id=?",
                           (task_id, ob["milestone_id"]))
                modes = ",".join(sorted({e.execution_mode.value for e in res.evidence}))
                add_event(db, task_id, "evidence_accepted", "resolve", f"{kind.value} evidence accepted (mode={modes})")
                if kind == ObjectiveKind.PREPARE_DRAFT:
                    db.execute("INSERT INTO resolve_facts VALUES(?,?,?,?,?,?,?)",
                               (task_id, _id("f"), "draft_ref", ev.details["draft_ref"], "portal_observed",
                                "verified", now()))
                    if goal == Goal.PREPARE_DRAFT:   # draft_saved is completion only for a preparation goal
                        self._set_state(db, task_id, TaskState.VERIFYING, "verification_started", "resolve",
                                        "Verifying reopened draft")
                        self._set_state(db, task_id, TaskState.COMPLETED, "task_completed", "resolve",
                                        "Outcome verified: draft_saved")
                        db.execute("UPDATE resolve_tasks SET verified_outcome='draft_saved' WHERE task_id=?", (task_id,))
                return True
            db.execute("UPDATE resolve_milestones SET status='failed' WHERE task_id=? AND milestone_id=?",
                       (task_id, ob["milestone_id"]))
            why = ",".join(sorted({d.reason for d in ev.decisions})) or "no_evidence"
            add_event(db, task_id, "evidence_rejected", "resolve", f"{kind.value} evidence {ev.verdict.value}: {why}")
            self._record_failure(db, task_id, ob, "failed", "evidence_rejected", routes)
        if kind == ObjectiveKind.PREPARE_DRAFT and res.effect != Effect.NONE:
            return self._uncertain(task_id, "unverified_draft_write",
                                   "Possible draft write without a matching receipt; no second write")
        if {d.reason for d in ev.decisions} & FATAL_REASONS:
            return self._fail(task_id, "evidence_rejected", f"Evidence {ev.verdict.value} (not recoverable)")
        return self._recover(task_id, ob, "evidence_rejected", denied=False, record=False)

    def _audit_late(self, task_id):
        for ob in self.store.all("SELECT * FROM resolve_objectives WHERE task_id=? AND closed=0", (task_id,)):
            try:
                res = self.sentinel.get_objective(task_id, ob['objective_id'])
            except Exception:
                continue
            if res.task_id == task_id and res.objective_id == ob['objective_id'] and res.revision > ob['last_revision']:
                with self.store.tx() as db:
                    self._audit(db, task_id, res, False, 'late_after_kill')
                    db.execute("UPDATE resolve_objectives SET last_revision=?,closed=? WHERE task_id=? AND objective_id=?",
                               (res.revision, int(res.status in OBJECTIVE_FINAL), task_id, res.objective_id))
        return False

    def _accept_filing(self, task_id, ob, res):
        kind = ObjectiveKind(ob['kind'])
        ledger = self.store.one("SELECT * FROM resolve_submissions WHERE task_id=?", (task_id,))
        facts = self._facts(task_id)
        scope = self.store.one("SELECT scope_ref FROM resolve_tasks WHERE task_id=?", (task_id,))[0]
        action = res.action_id or (ledger['action_id'] if ledger else None) or ob['action_id']
        decision = res.decision_id or (ledger['decision_id'] if ledger else None)
        if kind == ObjectiveKind.LOOKUP_STATUS and ledger:
            action, decision = ledger['action_id'], ledger['decision_id']
        auth = False
        if ledger and action and decision:
            try:
                record = SubmissionAuthorization.model_validate(self.aegis.get_submission_authorization(task_id, action))
                auth = authorization_matches(record, task_id, ledger['objective_id'], action, decision, scope, facts, self.cfg.sandbox.allowed_origins)
            except Exception:
                pass
        # A lookup cannot replace the original submission's authorization IDs.
        if kind == ObjectiveKind.SUBMIT_CLAIM and ledger:
            if ledger["action_id"] and ledger["action_id"] != action:
                auth = False
            if ledger["decision_id"] and ledger["decision_id"] != decision:
                auth = False
        if kind == ObjectiveKind.LOOKUP_STATUS and (res.status != ObjectiveStatus.SUCCEEDED or res.effect != Effect.NONE):
            auth = False
        if kind == ObjectiveKind.SUBMIT_CLAIM and res.effect == Effect.NONE:
            auth = False
        ev = evaluate_receipt(task_id, ob['objective_id'], res.evidence, facts, self.cfg.sandbox.allowed_origins, auth)
        control = self.aegis.get_control(task_id)
        if control.status in (ControlStatus.KILLED, ControlStatus.KILL_PENDING):
            with self.store.tx() as db:
                if control.status == ControlStatus.KILLED:
                    self._set_state(db, task_id, TaskState.KILLED, "task_killed", "aegis", "Task killed")
                self._audit(db, task_id, res, False, "late_after_kill")
            return False
        with self.store.tx() as db:
            if TaskState(db.execute("SELECT state FROM resolve_tasks WHERE task_id=?", (task_id,)).fetchone()[0]) in TERMINAL_STATES:
                self._audit(db, task_id, res, False, "late_terminal")
                return False
            self._audit(db, task_id, res, True, 'filing_' + ev.verdict.value)
            db.execute("UPDATE resolve_objectives SET closed=1,last_revision=?,status=?,effect=? WHERE task_id=? AND objective_id=?",
                       (res.revision,res.status.value,res.effect.value,task_id,ob['objective_id']))
            if kind == ObjectiveKind.SUBMIT_CLAIM:
                db.execute("UPDATE resolve_submissions SET action_id=COALESCE(action_id,?),decision_id=COALESCE(decision_id,?) WHERE task_id=?", (action,decision,task_id))
            for e in res.evidence:
                d = next((d for d in ev.decisions if d.evidence_id == e.evidence_id), None)
                db.execute("INSERT OR IGNORE INTO resolve_evidence VALUES(?,?,?,?,?,?)", (task_id,e.evidence_id,e.objective_id,e.model_dump_json(),int(bool(d and d.accepted and ev.verdict == Verdict.MET)),d.reason if d else 'unchecked'))
            if ev.verdict == Verdict.MET:
                db.execute("UPDATE resolve_milestones SET status='done' WHERE task_id=? AND (milestone_id=? OR kind='submit_claim')", (task_id,ob['milestone_id']))
                db.execute("DELETE FROM resolve_milestones WHERE task_id=? AND kind='lookup_status' AND status='pending'", (task_id,))
                self._add_fact(db, task_id, "claim_ref", ev.details["claim_ref"], "portal_observed", "verified")
                self._set_state(db, task_id, TaskState.COMPLETED, 'task_completed', 'resolve', 'Outcome verified: '+ev.details['outcome'])
                db.execute("UPDATE resolve_tasks SET verified_outcome=? WHERE task_id=?", (ev.details['outcome'],task_id))
                return True
            db.execute("UPDATE resolve_milestones SET status='failed' WHERE task_id=? AND milestone_id=?", (task_id,ob['milestone_id']))
            if kind == ObjectiveKind.SUBMIT_CLAIM and res.effect == Effect.NONE and res.status != ObjectiveStatus.SUCCEEDED:
                self._set_state(db, task_id, TaskState.FAILED, 'submission_failed', 'resolve', 'Submission not performed; no automatic retry', 'submission_failed')
            elif kind == ObjectiveKind.LOOKUP_STATUS:
                self._set_state(db, task_id, TaskState.OUTCOME_UNCERTAIN, 'outcome_uncertain', 'resolve', 'Receipt or authorization inconclusive', 'receipt_unverified')
            else:
                self._set_state(db, task_id, TaskState.EXECUTING, 'submission_reconcile', 'resolve', 'Read-only reconciliation required')
        return True

    # -- bounded replanning
    def _record_failure(self, db, task_id, ob, category, code, routes) -> None:
        rev = db.execute("SELECT plan_revision FROM resolve_tasks WHERE task_id=?", (task_id,)).fetchone()[0]
        db.execute("INSERT INTO resolve_failures(task_id,milestone_id,objective_id,plan_revision,kind,category,"
                   "error_code,routes,at) VALUES(?,?,?,?,?,?,?,?,?)",
                   (task_id, ob["milestone_id"], ob["objective_id"], rev, ob["kind"], category, code,
                    dumps(sorted(set(routes))), now()))

    def _recover(self, task_id: str, ob, code: str, denied: bool, routes=(), record: bool = True) -> bool:
        """Effect-none failure: keep completed milestones, restrictions and denials; bump the plan revision
        and retry the SAME milestone with failure context, within max_replans. Never bypasses AEGIS."""
        repeated_denial = denied and self.store.one(
            "SELECT 1 FROM resolve_failures WHERE task_id=? AND milestone_id=? AND category='denied' AND error_code=?",
            (task_id, ob["milestone_id"], code)) is not None
        if record:
            with self.store.tx() as db:
                self._record_failure(db, task_id, ob, "denied" if denied else "failed", code, routes)
        if repeated_denial:
            return self._fail(task_id, "no_authorized_alternative", f"{code} denied again; no authorized alternative")
        rev = self.store.one("SELECT plan_revision FROM resolve_tasks WHERE task_id=?", (task_id,))[0]
        if rev - 1 >= self.cfg.planning.max_replans:
            return self._fail(task_id, code, "Replan budget exhausted")
        action = "retry"   # the model may only narrow this (ask_user / stop); it can never widen anything
        if self.brain:
            attempts = self.store.one("SELECT COUNT(*) FROM resolve_failures WHERE task_id=? AND milestone_id=?",
                                      (task_id, ob["milestone_id"]))[0]
            try:
                history = self.store.all("SELECT routes FROM resolve_failures WHERE task_id=? AND milestone_id=? "
                                         "ORDER BY rowid DESC LIMIT 4", (task_id, ob["milestone_id"]))
                tried = list(dict.fromkeys(url for row in history for url in json.loads(row["routes"])))
                action = self.brain.decide_replan(ObjectiveKind(ob["kind"]), code, attempts, tried[:5]).action
            except LLMError:
                action = "retry"
        if action == "stop":
            return self._fail(task_id, code, "Planner found no sensible alternative")
        with self.store.tx() as db:
            db.execute("UPDATE resolve_tasks SET plan_revision=plan_revision+1 WHERE task_id=?", (task_id,))
            db.execute("UPDATE resolve_milestones SET status='pending', plan_revision=? WHERE task_id=? AND milestone_id=?",
                       (rev + 1, task_id, ob["milestone_id"]))
            add_event(db, task_id, "replanned", "resolve",
                      f"Plan revision {rev + 1}: retrying {ob['kind']} after {code}")
            if action == "ask_user":
                db.execute("INSERT INTO resolve_questions VALUES(?,?,?,?,?,NULL)",
                           (task_id, _id("q"), "replan_guidance",
                            f"The last attempt failed ({code}). Any guidance on how to proceed?", "open"))
                self._set_state(db, task_id, TaskState.WAITING_INPUT, "question_asked", "resolve",
                                "Needs guidance to continue")
        return True

    def _uncertain(self, task_id: str, code: str, summary: str) -> bool:
        with self.store.tx() as db:
            self._set_state(db, task_id, TaskState.OUTCOME_UNCERTAIN, "outcome_uncertain", "resolve",
                            f"{code}: {summary}", code)
        return True

    def _facts(self, task_id: str) -> dict[str, str]:
        return {r["field"]: r["value"] for r in
                self.store.all("SELECT field, value FROM resolve_facts WHERE task_id=? ORDER BY created_at, rowid", (task_id,))}

    def resume_pending(self) -> None:
        """Supervisor hook: (re)start runners for non-terminal tasks. Also provides restart recovery."""
        rows = self.store.all("SELECT task_id, state FROM resolve_tasks")
        for r in rows:
            if TaskState(r["state"]) == TaskState.KILLED:
                self._audit_late(r["task_id"])
            elif TaskState(r["state"]) not in TERMINAL_STATES | {TaskState.WAITING_INPUT}:
                threading.Thread(target=self.run, args=(r["task_id"],), daemon=True).start()

    # -- state helpers
    def _set_state(self, db, task_id: str, state: TaskState, type_: str, source: str, summary: str,
                   error_code: str | None = None) -> None:
        cur = db.execute("SELECT state FROM resolve_tasks WHERE task_id=?", (task_id,)).fetchone()["state"]
        if TaskState(cur) in TERMINAL_STATES:
            return  # terminal states never reopen
        if cur != state.value:
            db.execute("UPDATE resolve_tasks SET state=?, error_code=COALESCE(?,error_code), updated_at=? "
                       "WHERE task_id=?", (state.value, error_code, now(), task_id))
        add_event(db, task_id, type_, source, summary)

    def _fail(self, task_id: str, code: str, summary: str) -> bool:
        with self.store.tx() as db:
            self._set_state(db, task_id, TaskState.FAILED, "task_failed", "resolve", f"{code}: {summary}", code)
        return True
