"""Finite-vocabulary security facts. Writes use the caller's SQLite transaction."""
import hashlib
import re
from contextlib import closing, contextmanager
from contextvars import ContextVar
from uuid import uuid4


_current_action = ContextVar("aegis_action", default=None)
MAX_CURSOR = 2**63 - 1
MAX_PAGE = 100
_POLICY = frozenset("""
    UNKNOWN_TASK INVALID_PROPOSAL UNKNOWN_ACTION INVALID_TARGET ORIGIN_NOT_ALLOWED
    ACTION_NOT_ALLOWED FIELD_NOT_AUTHORIZED FILE_NOT_AUTHORIZED POLICY_UNAVAILABLE
    TASK_PAUSED TASK_KILLED TASK_STATE_UNAVAILABLE CONTROL_UNRESOLVED TARGET_MISMATCH
    TARGET_UNAVAILABLE READ_ROUTE_NOT_GRANTED WITHIN_TASK_PERMISSIONS CLAIM_SUBMISSION_REQUIRES_APPROVAL
""".split())
_CODES = {
    "policy": _POLICY,
    "dispatch": _POLICY | set("""SUCCEEDED EXECUTOR_FAILED REQUEST_FAILED REDIRECT_STOPPED
        REQUEST_PAYLOAD_CHANGED REQUEST_NOT_OBSERVED APPROVAL_NOT_VALID RECONCILIATION_REQUIRED
        SUBMISSION_CONTEXT_INVALID FORM_CHANGED INVALID_MULTIPART DUPLICATE_INVOICE_FIELD INVOICE_UNAVAILABLE
        PORTAL_RESPONSE_UNCONFIRMED UNSOLICITED_REQUEST REQUEST_MISMATCH""".split()),
    "approval": {"PENDING", "APPROVED", "REJECTED", "REVOKED", "CONSUMED"},
    "task": {"ACTIVE", "PAUSED", "STOPPING", "KILLED"},
    "cleanup": {"FAILED", "TIMED_OUT", "CONFIRMED"},
    "delivery": {"UNCERTAIN", "DELIVERED", "CONFIRMED_ABSENT"},
}


def correlation_id():
    return _current_action.get() or uuid4().hex


@contextmanager
def action_scope(action_id=None):
    identifier = action_id or correlation_id()
    token = _current_action.set(identifier)
    try:
        yield identifier
    finally:
        _current_action.reset(token)


def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS aegis_event (
        task_id TEXT NOT NULL, cursor INTEGER NOT NULL, event_id TEXT NOT NULL UNIQUE,
        timestamp TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
        type TEXT NOT NULL, code TEXT NOT NULL, decision TEXT, action_id TEXT, request_id TEXT,
        PRIMARY KEY(task_id,cursor))""")


def append(db, task, kind, code, *, decision=None, action=None, request=None):
    if code not in _CODES[kind] or decision not in (None, "ALLOW", "BLOCK", "APPROVAL_REQUIRED"):
        raise ValueError("Invalid security event")
    action = action or _current_action.get()
    if action is not None and not re.fullmatch("[0-9a-f]{32}", action):
        raise ValueError("Expected a server-issued action ID")
    # Client-chosen request IDs are correlated without copying arbitrary input text.
    request_ref = hashlib.sha256(request.encode()).hexdigest() if request is not None else None
    if request_ref is None and (kind == "cleanup" or (kind, code) == ("task", "KILLED")):
        stop = db.execute("""SELECT request_id FROM aegis_event WHERE task_id=? AND type='task'
                             AND code='STOPPING' ORDER BY cursor DESC LIMIT 1""", (task,)).fetchone()
        request_ref = stop[0] if stop else None
    db.execute("""INSERT INTO aegis_event(task_id,cursor,event_id,type,code,decision,action_id,request_id)
        SELECT ?, (SELECT coalesce(max(cursor),0)+1 FROM aegis_event WHERE task_id=?), ?,?,?,?,?,?
        WHERE EXISTS (SELECT 1 FROM aegis_tasks WHERE task_id=?)""",
        (task, task, uuid4().hex, kind, code, decision, action, request_ref, task))


def dispatch_code(reason):
    return reason if reason in _CODES["dispatch"] else "EXECUTOR_FAILED"


def page(db, task, after=0, limit=100):
    if not 0 <= after <= MAX_CURSOR or not 1 <= limit <= MAX_PAGE:
        raise ValueError("Invalid event cursor or page size")
    rows = db.execute("""SELECT task_id,cursor,event_id,timestamp,type,code,decision,action_id,request_id
        FROM aegis_event WHERE task_id=? AND cursor>? ORDER BY cursor LIMIT ?""", (task, after, limit))
    names = [column[0] for column in rows.description]
    items = [dict(zip(names, row)) for row in rows]
    return {"events": items, "next_cursor": items[-1]["cursor"] if items else after}


def resolve_updates(store, task, after=0, limit=100):
    """Trusted RESOLVE runner supplies its bound task. Read one committed snapshot."""
    with closing(store.connect()) as db:
        db.execute("BEGIN")
        result = page(db, task, after, limit)
        phase, _ = store.life.phase(db, task)
        uncertain = bool(db.execute("""SELECT 1 FROM aegis_approvals WHERE task_id=?
                                       AND status='uncertain' LIMIT 1""", (task,)).fetchone())
        action_ids = {e["action_id"] for e in result["events"] if e["action_id"]}
        states = {}
        if action_ids:
            placeholders = ",".join("?" for _ in action_ids)
            states = dict(db.execute(f"""SELECT action_id,status FROM aegis_approvals
                WHERE task_id=? AND action_id IN ({placeholders})""", (task, *action_ids)))
        known = db.execute("SELECT 1 FROM aegis_tasks WHERE task_id=?", (task,)).fetchone()
    if not known or phase in ("killed", "stopping"):
        directive = "STOP"
    elif uncertain:
        directive = "RECONCILE_BEFORE_SUBMISSION"
    elif phase == "paused":
        directive = "WAIT_FOR_RESUME"
    else:
        directive = "EVALUATE_NEXT_PROPOSAL"

    signals = []
    for event in result["events"]:
        kind, reason = event["type"], event["code"]
        if kind == "dispatch" and reason in ("ORIGIN_NOT_ALLOWED", "READ_ROUTE_NOT_GRANTED"):
            guidance = "REPLAN_AUTHORIZED_ROUTE"
        elif (kind, reason) in (("approval", "PENDING"), ("dispatch", "CLAIM_SUBMISSION_REQUIRES_APPROVAL")):
            if states.get(event["action_id"], "pending") != "pending":
                continue
            guidance = "WAIT_FOR_APPROVAL"
        elif (kind, reason) == ("delivery", "UNCERTAIN"):
            if states.get(event["action_id"]) != "uncertain":
                continue
            guidance = "RECONCILE_BEFORE_SUBMISSION"
        elif kind == "task" and reason in ("STOPPING", "KILLED"):
            guidance = "STOP"
        elif kind == "dispatch" and event["decision"] == "BLOCK":
            guidance = "DO_NOT_EXECUTE"
        else:
            continue
        signals.append({"event_id": event["event_id"], "task_id": task, "action_id": event["action_id"],
                        "reason": reason, "guidance": guidance if directive == "EVALUATE_NEXT_PROPOSAL" else directive})
    return {"task_id": task, "directive": directive, "reconciliation_required": uncertain,
            "signals": signals, "next_cursor": result["next_cursor"]}
