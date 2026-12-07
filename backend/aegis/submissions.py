"""Read-only, task-scoped evidence of a consumed warranty submission approval."""
import hashlib
import json
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from backend.contracts.models import Ident
from backend.resolve.filing import SubmissionAuthorization

Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class SubmissionContext(BaseModel):
    """Host-supplied objective, decision and grant for this task's filing operation."""
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, revalidate_instances="always")
    task_id: Ident
    objective_id: Ident
    decision_id: Ident
    scope_ref: Ident


class ReviewBinding(SubmissionContext):
    action_id: Ident
    payload_fingerprint: Digest   # Increment 6 exact method, fields, invoice and control commitment
    payload_digest: Digest        # exact HTTP body digest required by the filing contract
    destination: str
    order_id: str | None
    draft_ref: str | None
    remedy: str | None

    @classmethod
    def restore(cls, data, task_id, action_id, fingerprint):
        try:
            binding = cls.model_validate_json(data)
        except ValidationError:
            return None
        if (binding.task_id, binding.action_id, binding.fingerprint()) == (task_id, action_id, fingerprint):
            return binding
        return None

    def fingerprint(self):
        canonical = json.dumps(self.model_dump(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()


@dataclass(frozen=True)
class Verification:
    coverage: str
    delivery: str | None = None
    task_state: str | None = None
    reconciliation_required: bool | None = None


class SubmissionReader:
    """Construct on the server with the authenticated caller's task, outside agent input."""
    def __init__(self, path: Path, trusted_task_id: str):
        self._uri = Path(path).resolve().as_uri() + "?mode=ro"
        self._task = trusted_task_id

    @contextmanager
    def _snapshot(self):
        with closing(sqlite3.connect(self._uri, uri=True)) as db:
            db.execute("BEGIN")
            yield db

    def _lookup(self, task_id, action_id):
        if task_id != self._task:
            return Verification("not_found"), None, None
        with self._snapshot() as db:
            # A forensic reader can open an unmigrated database without changing it.
            columns = {r[1] for r in db.execute("PRAGMA table_info(aegis_approvals)")}
            binding_col = "binding" if "binding" in columns else "NULL"
            row = db.execute(f"""SELECT fingerprint,status,consumed,{binding_col}
                FROM aegis_approvals WHERE task_id=? AND action_id=?""", (task_id, action_id)).fetchone()
            if row is None:
                return Verification("not_found"), None, None
            phase = db.execute("SELECT phase FROM aegis_control WHERE task=?", (task_id,)).fetchone()
            uncertain = db.execute("""SELECT EXISTS(SELECT 1 FROM aegis_approvals
                WHERE task_id=? AND status='uncertain')""", (task_id,)).fetchone()[0]
        fingerprint, status, consumed, data = row
        state = Verification("legacy_unverifiable", status if consumed is not None else None,
                             phase[0] if phase else None, bool(uncertain))
        if data is None:
            return state, None, None
        binding = ReviewBinding.restore(data, task_id, action_id, fingerprint)
        if binding is None:
            return replace(state, coverage="invalid_binding"), None, None
        if consumed is None or status not in ("uncertain", "delivered", "confirmed_absent"):
            return replace(state, coverage="not_consumed"), None, None
        return replace(state, coverage="verified"), binding, fingerprint

    def verify(self, *, task_id, action_id, objective_id, decision_id, scope_ref, fingerprint):
        state, binding, stored = self._lookup(task_id, action_id)
        if binding and (objective_id, decision_id, scope_ref, fingerprint) != (
                binding.objective_id, binding.decision_id, binding.scope_ref, stored):
            return replace(state, coverage="mismatch")
        return state

    def get_submission_authorization(self, task_id, action_id) -> SubmissionAuthorization | None:
        """The existing RESOLVE filing port. Only populate facts present in the reviewed claim."""
        _, binding, _ = self._lookup(task_id, action_id)
        if not binding or not all((binding.order_id, binding.draft_ref, binding.remedy)):
            return None
        return SubmissionAuthorization(**binding.model_dump(exclude={"payload_fingerprint"}),
                                       operation="submit_claim", approved=True, consumed=True, execution_mode="live")
