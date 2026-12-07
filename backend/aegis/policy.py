"""Deterministic, task-scoped warranty policy. This module never executes actions."""

import re
import sqlite3
from typing import Annotated, Literal

from pydantic import (
    BaseModel, ConfigDict, Field, HttpUrl, StrictStr, StringConstraints,
    TypeAdapter, ValidationError, field_validator,
)


from . import events


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, revalidate_instances="always")


# References issued by the trusted application. AEGIS never resolves them as paths.
Ref = Annotated[str, StringConstraints(strict=True, pattern=r"^[A-Za-z0-9_-]{1,128}$")]
GrantableAction = Literal["read", "navigate", "fill", "attach", "submit_claim"]


def _origin(value: str, *, origin_only: bool = False) -> str:
    """Use HTTP URL parsing and compare the canonical scheme, host and port."""
    if not value.isprintable() or "\\" in value or any(c.isspace() for c in value):
        raise ValueError("expected an absolute HTTP(S) URL")
    parts = re.fullmatch(r"https?://([^/?#]+)([/?#].*)?", value, re.IGNORECASE | re.ASCII)
    if not parts or any(c in parts[1] for c in "@%*"):
        raise ValueError("invalid HTTP(S) authority")
    if origin_only and parts[2] not in (None, "/"):
        raise ValueError("permission keys must be origins")
    url = HttpUrl(value)
    default_port = 443 if url.scheme == "https" else 80
    port = "" if url.port == default_port else f":{url.port}"
    return f"{url.scheme}://{url.host}{port}"


class OriginPermissions(_Model):
    actions: frozenset[GrantableAction] = frozenset()
    fields: frozenset[Ref] = frozenset()


class TaskPermissions(_Model):
    task_id: Ref
    origins: dict[str, OriginPermissions] = Field(default_factory=dict)
    invoice_ids: frozenset[Ref] = frozenset()

    @field_validator("origins")
    @classmethod
    def canonicalize_origins(cls, origins: dict[str, OriginPermissions]) -> dict[str, OriginPermissions]:
        canonical = {}
        for target, grant in origins.items():
            key = _origin(target, origin_only=True)
            if key in canonical:
                raise ValueError("duplicate canonical origin")
            canonical[key] = grant
        return canonical


class PageAction(_Model):
    action: Literal["read", "navigate", "click", "submit_claim"]
    target: StrictStr


class FillAction(_Model):
    action: Literal["fill"]
    target: StrictStr
    field_id: Ref


class AttachAction(_Model):
    action: Literal["attach"]
    target: StrictStr
    file_id: Ref


ActionProposal = Annotated[PageAction | FillAction | AttachAction, Field(discriminator="action")]
_proposal = TypeAdapter(ActionProposal)
_origins = TypeAdapter(dict[str, OriginPermissions])
_task_id = TypeAdapter(Ref)

BlockReason = Literal[
    "UNKNOWN_TASK", "INVALID_PROPOSAL", "UNKNOWN_ACTION", "INVALID_TARGET",
    "ORIGIN_NOT_ALLOWED", "ACTION_NOT_ALLOWED", "FIELD_NOT_AUTHORIZED",
    "FILE_NOT_AUTHORIZED", "POLICY_UNAVAILABLE",
    "TASK_PAUSED", "TASK_KILLED", "TASK_STATE_UNAVAILABLE", "CONTROL_UNRESOLVED",
    "TARGET_MISMATCH", "TARGET_UNAVAILABLE", "READ_ROUTE_NOT_GRANTED",
]


class Decision(_Model):
    decision: Literal["ALLOW", "BLOCK", "APPROVAL_REQUIRED"]
    reason: BlockReason | Literal["WITHIN_TASK_PERMISSIONS", "CLAIM_SUBMISSION_REQUIRES_APPROVAL"]


def _block(reason: BlockReason) -> Decision:
    return Decision(decision="BLOCK", reason=reason)


def parse_action(proposal: object) -> ActionProposal | Decision:
    """Take a validated, immutable snapshot or return the policy's rejection."""
    try:
        return _proposal.validate_python(proposal)
    except ValidationError as error:
        kind = error.errors(include_input=False, include_url=False)[0]["type"]
        return _block("UNKNOWN_ACTION" if kind == "union_tag_invalid" else "INVALID_PROPOSAL")


class Policy:
    def __init__(self, db: sqlite3.Connection):
        self._db = db
        events.install(db)
        db.execute("""CREATE TABLE IF NOT EXISTS aegis_tasks (
            task_id TEXT PRIMARY KEY NOT NULL, origins TEXT NOT NULL
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS aegis_invoices (
            file_id TEXT PRIMARY KEY NOT NULL,
            task_id TEXT NOT NULL REFERENCES aegis_tasks(task_id)
        )""")

    def register(self, permissions: TaskPermissions) -> None:
        """Trusted task creation only. Duplicate task or file IDs reject the entire grant."""
        permissions = TaskPermissions.model_validate(permissions)
        self._db.execute("SAVEPOINT aegis_register")
        try:
            self._db.execute(
                "INSERT INTO aegis_tasks (task_id, origins) VALUES (?, ?)",
                (permissions.task_id, _origins.dump_json(permissions.origins).decode()),
            )
            self._db.executemany(
                "INSERT INTO aegis_invoices (file_id, task_id) VALUES (?, ?)",
                ((file_id, permissions.task_id) for file_id in permissions.invoice_ids),
            )
        except BaseException:
            self._db.execute("ROLLBACK TO aegis_register")
            raise
        finally:
            self._db.execute("RELEASE aegis_register")

    def evaluate(self, task_id: str, proposal: object) -> Decision:
        with events.action_scope():
            verdict = self._evaluate(task_id, proposal)
            try:
                self.record(task_id, "policy", verdict.reason, verdict.decision)
            except sqlite3.Error:
                return _block("POLICY_UNAVAILABLE")
            return verdict

    def record(self, task, kind, code, decision=None):
        """An enclosing transaction retains control of visibility."""
        if not isinstance(task, str):
            return
        self._db.execute("SAVEPOINT aegis_event_write")
        try:
            events.append(self._db, task, kind, code, decision=decision)
        except BaseException:
            self._db.execute("ROLLBACK TO aegis_event_write")
            raise
        finally:
            self._db.execute("RELEASE aegis_event_write")

    def _evaluate(self, task_id: str, proposal: object) -> Decision:
        try:
            _task_id.validate_python(task_id)
        except ValidationError:
            return _block("UNKNOWN_TASK")
        action = parse_action(proposal)
        if isinstance(action, Decision):
            return action
        try:
            origin = _origin(action.target)
        except ValueError:
            return _block("INVALID_TARGET")

        # Read the task grant and file ownership in a single SQLite snapshot.
        file_id = action.file_id if isinstance(action, AttachAction) else None
        try:
            row = self._db.execute(
                """SELECT t.origins, EXISTS (
                       SELECT 1 FROM aegis_invoices i WHERE i.task_id = t.task_id AND i.file_id = ?
                   ) FROM aegis_tasks t WHERE t.task_id = ?""",
                (file_id, task_id),
            ).fetchone()
            if row is None:
                return _block("UNKNOWN_TASK")
            grants, owns_file = row
            grant = _origins.validate_json(grants).get(origin)
        except (sqlite3.Error, ValidationError):
            return _block("POLICY_UNAVAILABLE")

        if grant is None:
            return _block("ORIGIN_NOT_ALLOWED")
        if action.action not in grant.actions:
            return _block("ACTION_NOT_ALLOWED")
        if isinstance(action, FillAction) and action.field_id not in grant.fields:
            return _block("FIELD_NOT_AUTHORIZED")
        if isinstance(action, AttachAction) and not owns_file:
            return _block("FILE_NOT_AUTHORIZED")
        if action.action == "submit_claim":
            return Decision(decision="APPROVAL_REQUIRED", reason="CLAIM_SUBMISSION_REQUIRES_APPROVAL")
        return Decision(decision="ALLOW", reason="WITHIN_TASK_PERMISSIONS")
