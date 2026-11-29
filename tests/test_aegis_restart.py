"""The writer has exited before the reader starts. A parent-owned portal remains reachable."""
import pytest

from sandbox.aegis.restart import round_trip


@pytest.mark.parametrize(("endpoint", "delivery", "phase", "reconcile"), [
    ("/claim", "delivered", "active", False), ("/hold", "uncertain", "killed", True),
])
def test_restart_verifies_consumed_review(tmp_path, endpoint, delivery, phase, reconcile):
    _, result, before, after = round_trip(tmp_path / "store.db", endpoint)
    assert before == after == {"POST " + endpoint: 1}
    assert result["coverage"] == "verified"
    assert result["delivery"] == delivery and result["task_state"] == phase
    assert result["repeat_equal"] and result["reconciliation_required"] is reconcile


def test_verification_mismatches_and_cross_task_isolation(tmp_path):
    from backend.aegis.submissions import SubmissionReader, Verification
    from backend.resolve.filing import SubmissionAuthorization, authorization_matches

    path = tmp_path / "audit.db"
    query, _, _, _ = round_trip(path, "/claim")
    reader = SubmissionReader(path, query["task_id"])
    for field in query:
        changed = dict(query, **{field: "other"})
        answer = reader.verify(**changed)
        if field in ("task_id", "action_id"):
            assert answer == Verification("not_found")
        else:
            assert (answer.coverage, answer.delivery) == ("mismatch", "delivered")
    foreign = SubmissionReader(path, "foreign")
    assert foreign.verify(**query) == Verification("not_found")
    assert foreign.verify(**dict(query, task_id="foreign")) == Verification("not_found")
    assert foreign.get_submission_authorization(query["task_id"], query["action_id"]) is None
    record = reader.get_submission_authorization(query["task_id"], query["action_id"])
    assert isinstance(record, SubmissionAuthorization)
    facts = {"order_id": "SYN-HEADPHONE", "draft_ref": "synthetic-restart-draft", "requested_remedy": "replacement"}
    assert authorization_matches(record, query["task_id"], query["objective_id"], query["action_id"],
                                 query["decision_id"], query["scope_ref"], facts, [record.destination.rsplit("/", 1)[0]])


def test_reconciliation_preserves_authorization(tmp_path):
    from backend.aegis.approvals import Approvals, Operator
    from backend.aegis.submissions import SubmissionReader

    path = tmp_path / "audit.db"
    query, _, _, _ = round_trip(path, "/hold")
    reader = SubmissionReader(path, query["task_id"])
    before = reader.get_submission_authorization(query["task_id"], query["action_id"])
    Operator(Approvals(path)).reconcile(query["action_id"], delivered=True)
    assert reader.get_submission_authorization(query["task_id"], query["action_id"]) == before
    result = reader.verify(**query)
    assert (result.coverage, result.delivery, result.task_state, result.reconciliation_required) == (
        "verified", "delivered", "killed", False)


def test_legacy_consumption_is_unverifiable_before_and_after_migration(tmp_path):
    import sqlite3
    from contextlib import closing
    from backend.aegis.approvals import Approvals
    from backend.aegis.submissions import SubmissionReader, Verification

    path = tmp_path / "legacy.sqlite"
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""
            CREATE TABLE aegis_approvals(action_id TEXT PRIMARY KEY,task_id TEXT NOT NULL,
                fingerprint TEXT NOT NULL,status TEXT NOT NULL,expires REAL,consumed REAL);
            CREATE TABLE aegis_control(task TEXT PRIMARY KEY,owner TEXT NOT NULL,phase TEXT NOT NULL,
                epoch INTEGER NOT NULL DEFAULT 0,deadline REAL);
            INSERT INTO aegis_approvals VALUES ('a','t','old','uncertain',15,10);
            INSERT INTO aegis_control(task,owner,phase) VALUES ('t','owner','killed');
        """)
    query = dict(task_id="t", action_id="a", scope_ref="s", decision_id="d", objective_id="o", fingerprint="old")
    for migrate in (False, True, True):
        if migrate:
            Approvals(path)
        reader = SubmissionReader(path, "t")
        assert reader.verify(**query) == Verification("legacy_unverifiable", "uncertain", "killed", True)
        assert reader.get_submission_authorization("t", "a") is None
