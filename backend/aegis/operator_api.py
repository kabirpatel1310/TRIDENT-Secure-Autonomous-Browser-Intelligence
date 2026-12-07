"""Mount these routes on the shared FastAPI app. Login belongs to the dashboard server."""
import asyncio
import hashlib
import math
import secrets
import time
from contextlib import closing
from dataclasses import dataclass
from threading import Lock
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field

from . import events
from .approvals import Denied, Operator
from .policy import Ref


@dataclass(frozen=True)
class _Session:
    subject: str
    csrf: str
    expires: float


class HumanSessions:
    """Small server-side session adapter for the host's authenticated human login."""
    cookie = "__Host-aegis-session"

    def __init__(self):
        self._sessions = {}
        self._lock = Lock()

    def issue_for_authenticated_human(self, subject, *, ttl=1800):
        if not subject or not math.isfinite(ttl) or ttl <= 0:
            raise ValueError("Invalid human session")
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        with self._lock:
            self._sessions[self._key(token)] = _Session(subject, csrf, time.time() + ttl)
        return token, csrf

    @staticmethod
    def _key(token):
        return hashlib.sha256(token.encode()).digest()

    def revoke(self, token):
        with self._lock:
            self._sessions.pop(self._key(token), None)

    def authenticate(self, request, origin):
        key = self._key(request.cookies.get(self.cookie, ""))
        with self._lock:
            session = self._sessions.get(key)
            if session is None or session.expires <= time.time():
                self._sessions.pop(key, None)
                raise HTTPException(401, "HUMAN_SESSION_REQUIRED")
        if request.scope["type"] == "websocket":
            if request.headers.get("origin") != origin:
                raise HTTPException(403, "INVALID_OPERATOR_REQUEST")
        elif request.method == "POST":
            csrf = request.headers.get("x-csrf-token", "")
            if request.headers.get("origin") != origin or not secrets.compare_digest(csrf.encode(), session.csrf.encode()):
                raise HTTPException(403, "INVALID_OPERATOR_REQUEST")
        return session.subject


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: Ref


class Control(Command):
    command: Literal["pause", "resume", "kill"]


class Approval(Command):
    command: Literal["approve", "reject"]
    action_id: Ref
    fingerprint: str | None = Field(default=None, pattern="^[0-9a-f]{64}$")


class _RedactedRoute(APIRoute):
    """FastAPI validation details can contain the rejected input verbatim."""
    def get_route_handler(self):
        handle = super().get_route_handler()

        async def validated(request):
            try:
                return await handle(request)
            except RequestValidationError:
                raise HTTPException(422, "INVALID_REQUEST") from None
        return validated


def operator_router(store, sessions, *, origin, shutdown_timeout=10, approval_ttl=60):
    if any(not math.isfinite(t) or t <= 0 for t in (shutdown_timeout, approval_ttl)):
        raise ValueError("Timeouts must be finite and positive")
    router = APIRouter(route_class=_RedactedRoute)
    operator = Operator(store)
    life = store.life

    def authorized(db, task, subject):
        if not db.execute("SELECT 1 FROM aegis_control WHERE task=? AND owner=?", (task, subject)).fetchone():
            raise HTTPException(403, "TASK_ACCESS_DENIED")

    def change_phase(db, task, command, request_id):
        phase, _ = life.phase(db, task)
        if command == "kill":
            if phase not in ("killed", "stopping"):
                db.execute("""UPDATE aegis_control SET phase='stopping',epoch=epoch+1,deadline=?
                              WHERE task=?""", (store.clock() + shutdown_timeout, task))
                db.execute("UPDATE aegis_tasks SET origins='{}' WHERE task_id=?", (task,))
                events.append(db, task, "task", "STOPPING", request=request_id)
                revoked = db.execute("""SELECT action_id FROM aegis_approvals WHERE task_id=?
                                        AND status IN ('pending','approved') ORDER BY rowid""", (task,)).fetchall()
                for (action,) in revoked:
                    events.append(db, task, "approval", "REVOKED", action=action, request=request_id)
                db.execute("""UPDATE aegis_approvals SET status='revoked' WHERE task_id=?
                              AND status IN ('pending','approved')""", (task,))
        elif phase in ("killed", "stopping"):
            raise Denied("KILL_IS_TERMINAL")
        else:
            new_phase = "paused" if command == "pause" else "active"
            if phase != new_phase:
                db.execute("UPDATE aegis_control SET phase=?,epoch=epoch+1 WHERE task=?", (new_phase, task))

                events.append(db, task, "task", new_phase.upper(), request=request_id)

    def apply(task, cmd, request):
        subject = sessions.authenticate(request, origin)
        with life.write() as db:
            authorized(db, task, subject)
            key = "sha256:" + hashlib.sha256(cmd.request_id.encode()).hexdigest()
            body = cmd.model_dump_json()
            digest = hashlib.sha256(body.encode()).hexdigest()
            # Existing Increment 4 receipts use the original key and JSON.
            previous = db.execute("SELECT request_id,body FROM aegis_command WHERE task=? AND request_id IN (?,?)",
                                  (task, key, cmd.request_id)).fetchone()
            if previous and previous[1] != (digest if previous[0] == key else body):
                raise HTTPException(409, "REQUEST_ID_CONFLICT")
            if not previous:
                try:
                    if isinstance(cmd, Approval):
                        operator.decide(db, task, cmd.action_id, cmd.command, cmd.fingerprint, approval_ttl, cmd.request_id)
                    else:
                        change_phase(db, task, cmd.command, cmd.request_id)
                except Denied as exc:
                    raise HTTPException(409, str(exc)) from exc
                db.execute("INSERT INTO aegis_command VALUES (?,?,?)", (task, key, digest))
            result = life.summary(db, task)
            if isinstance(cmd, Approval):
                status = db.execute("SELECT status FROM aegis_approvals WHERE task_id=? AND action_id=?",
                                    (task, cmd.action_id)).fetchone()[0]
                result["action"] = {"action_id": cmd.action_id, "status": status}
            return result

    @router.post("/tasks/{id}/approval")
    def approval(id: str, cmd: Approval, request: Request):
        return apply(id, cmd, request)

    @router.post("/tasks/{id}/control")
    def control(id: str, cmd: Control, request: Request):
        return apply(id, cmd, request)

    @router.get("/tasks/{id}/control")
    def status(id: str, request: Request):
        subject = sessions.authenticate(request, origin)
        with closing(store.connect()) as db:
            db.execute("BEGIN")
            authorized(db, id, subject)
            return life.summary(db, id)

    def history(task, connection, after, limit):
        subject = sessions.authenticate(connection, origin)
        with closing(store.connect()) as db:
            db.execute("BEGIN")
            authorized(db, task, subject)
            return events.page(db, task, after, limit)

    @router.get("/tasks/{id}/events")
    def event_history(id: str, request: Request, after: int = Query(0, ge=0, le=events.MAX_CURSOR),
                      limit: int = Query(100, ge=1, le=events.MAX_PAGE)):
        return history(id, request, after, limit)

    @router.websocket("/tasks/{id}/events")
    async def subscribe(id: str, socket: WebSocket):
        try:
            after = int(socket.query_params.get("after", "0"))
            limit = int(socket.query_params.get("limit", "100"))
            batch = await asyncio.to_thread(history, id, socket, after, limit)
            await socket.accept()
            while True:
                # The read transaction has ended before sending or awaiting the client.
                if batch["events"]:
                    await socket.send_json(batch)
                    after = batch["next_cursor"]
                    if await socket.receive_json() != {"ack": after}:
                        raise ValueError("Invalid acknowledgement")
                else:
                    try:
                        message = await asyncio.wait_for(socket.receive(), timeout=0.2)
                        if message["type"] == "websocket.disconnect":
                            return
                        raise ValueError("Unexpected message")
                    except asyncio.TimeoutError:
                        pass
                batch = await asyncio.to_thread(history, id, socket, after, limit)
        except (HTTPException, ValueError, KeyError):
            await socket.close(code=1008)
        except WebSocketDisconnect:
            pass

    return router
