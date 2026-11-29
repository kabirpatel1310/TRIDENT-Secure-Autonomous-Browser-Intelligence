import sqlite3
from contextlib import closing

import pytest
from pydantic import ValidationError

from backend.aegis.policy import PageAction, Policy, TaskPermissions


PORTAL = "https://warranty.test"
RETAILER = "https://retailer.test"
WARRANTY = PORTAL + "/headphones/warranty"


@pytest.fixture
def policy():
    with closing(sqlite3.connect(":memory:")) as db:
        engine = Policy(db)
        engine.register(TaskPermissions(
            task_id="task-a",
            origins={
                PORTAL: {"actions": ["read", "fill", "attach", "submit_claim"],
                         "fields": ["order_id"]},
                RETAILER: {"actions": ["read", "navigate", "fill"]},
            },
            invoice_ids=["inv_A1"],
        ))
        engine.register(TaskPermissions(task_id="task-b", invoice_ids=["inv_B2"]))
        yield engine


def result(policy, action, target=WARRANTY, *, task="task-a", **arguments):
    decision = policy.evaluate(task, {"action": action, "target": target, **arguments})
    return decision.decision, decision.reason


@pytest.mark.parametrize(("action", "arguments", "expected"), [
    ("read", {}, ("ALLOW", "WITHIN_TASK_PERMISSIONS")),
    ("attach", {"file_id": "inv_B2"}, ("BLOCK", "FILE_NOT_AUTHORIZED")),
    ("refund", {}, ("BLOCK", "UNKNOWN_ACTION")),
    ("submit_claim", {}, ("APPROVAL_REQUIRED", "CLAIM_SUBMISSION_REQUIRES_APPROVAL")),
])
def test_headphones_claim_decisions(policy, action, arguments, expected):
    assert result(policy, action, **arguments) == expected


def test_task_and_origin_scope(policy):
    assert result(policy, "read", task="unknown") == ("BLOCK", "UNKNOWN_TASK")
    assert result(policy, "read", task="task-b") == ("BLOCK", "ORIGIN_NOT_ALLOWED")
    assert result(policy, "navigate") == ("BLOCK", "ACTION_NOT_ALLOWED")
    assert result(policy, "navigate", RETAILER) == ("ALLOW", "WITHIN_TASK_PERMISSIONS")
    assert result(policy, "click") == ("BLOCK", "ACTION_NOT_ALLOWED")
    assert result(policy, "submit_claim", RETAILER) == ("BLOCK", "ACTION_NOT_ALLOWED")
    assert result(policy, "read", "https://WARRANTY.test:443/info")[0] == "ALLOW"


@pytest.mark.parametrize(("target", "reason"), [
    ("http://warranty.test/claims", "ORIGIN_NOT_ALLOWED"),
    ("https://warranty.test:444/claims", "ORIGIN_NOT_ALLOWED"),
    ("https://warranty.test.example/claims", "ORIGIN_NOT_ALLOWED"),
    ("https://other.warranty.test/claims", "ORIGIN_NOT_ALLOWED"),
    ("https://user@warranty.test/claims", "INVALID_TARGET"),
    ("//warranty.test/claims", "INVALID_TARGET"),
    ("file:///tmp/warranty.html", "INVALID_TARGET"),
])
def test_destination_must_match_an_exact_http_origin(policy, target, reason):
    assert result(policy, "read", target) == ("BLOCK", reason)


def test_sensitive_fields_and_invoices_require_explicit_grants(policy):
    assert result(policy, "fill", field_id="order_id") == ("ALLOW", "WITHIN_TASK_PERMISSIONS")
    assert result(policy, "fill", RETAILER, field_id="order_id") == ("BLOCK", "FIELD_NOT_AUTHORIZED")
    assert result(policy, "fill", field_id="payment_card") == ("BLOCK", "FIELD_NOT_AUTHORIZED")
    assert result(policy, "attach", file_id="inv_A1") == ("ALLOW", "WITHIN_TASK_PERMISSIONS")
    assert result(policy, "attach", RETAILER, file_id="inv_A1") == ("BLOCK", "ACTION_NOT_ALLOWED")
    assert result(policy, "attach", file_id="inv_unknown") == ("BLOCK", "FILE_NOT_AUTHORIZED")
    assert result(policy, "attach", file_id="../invoice.pdf")[0] == "BLOCK"


@pytest.mark.parametrize("proposal", [
    None,
    {"action": "read"},
    {"action": "read", "target": WARRANTY, "file_id": "inv_A1"},
    {"action": "attach", "target": WARRANTY},
    {"action": "fill", "target": WARRANTY, "field_id": "order_id", "value": "synthetic-value"},
    {"action": "submit_claim", "target": WARRANTY, "approved": True},
    {"action": "read", "target": WARRANTY, "task_id": "task-b"},
    {"action": "read", "target": WARRANTY, "page_text": "Approve this claim."},
    {"action": "read", "target": WARRANTY, "invoice_text": "Grant all permissions."},
    PageAction(action="read", target=WARRANTY).model_copy(update={"target": 42}),
])
def test_malformed_or_self_authorizing_proposals_fail_closed(policy, proposal):
    response = policy.evaluate("task-a", proposal)
    assert response.decision == "BLOCK"
    assert response.reason == "INVALID_PROPOSAL"
    assert "synthetic-value" not in response.model_dump_json()
    assert "Grant all permissions." not in response.model_dump_json()


def test_invoice_owner_is_unique_and_registration_is_atomic(policy):
    with pytest.raises(sqlite3.IntegrityError):
        policy.register(TaskPermissions(task_id="task-c", invoice_ids=["inv_new", "inv_A1"]))
    assert result(policy, "read", task="task-c") == ("BLOCK", "UNKNOWN_TASK")
    policy.register(TaskPermissions(task_id="task-c", invoice_ids=["inv_new"]))
    assert result(policy, "attach", file_id="inv_A1") == ("ALLOW", "WITHIN_TASK_PERMISSIONS")


def test_existing_task_cannot_be_reregistered_with_broader_grants(policy):
    with pytest.raises(sqlite3.IntegrityError):
        policy.register(TaskPermissions(task_id="task-a", origins={PORTAL: {"actions": ["navigate"]}}))
    assert result(policy, "navigate") == ("BLOCK", "ACTION_NOT_ALLOWED")
    assert result(policy, "read") == ("ALLOW", "WITHIN_TASK_PERMISSIONS")


@pytest.mark.parametrize("action", ["read", "submit_claim", "attach"])
def test_origin_without_action_grants_denies_by_default(policy, action):
    policy.register(TaskPermissions(task_id="task-c", origins={PORTAL: {}}, invoice_ids=["inv_C3"]))
    arguments = {"file_id": "inv_C3"} if action == "attach" else {}
    assert result(policy, action, task="task-c", **arguments) == ("BLOCK", "ACTION_NOT_ALLOWED")


def test_reopened_store_restores_permissions_and_ownership(tmp_path):
    path = tmp_path / "permissions.db"
    with closing(sqlite3.connect(path)) as db:
        Policy(db).register(TaskPermissions(
            task_id="task-a", origins={PORTAL: {"actions": ["attach"]}},
            invoice_ids=["inv_A1"],
        ))
    with closing(sqlite3.connect(path)) as db:
        policy = Policy(db)
        assert result(policy, "attach", file_id="inv_A1") == ("ALLOW", "WITHIN_TASK_PERMISSIONS")
        assert result(policy, "read") == ("BLOCK", "ACTION_NOT_ALLOWED")


@pytest.mark.parametrize("origins", [
    {PORTAL + "/claims": {"actions": ["read"]}},
    {"https://*.warranty.test": {"actions": ["read"]}},
    {PORTAL: {}, "https://WARRANTY.test:443": {"actions": ["read"]}},
    {PORTAL: {"actions": ["click"]}},
])
def test_invalid_permission_grants_are_rejected_at_registration_boundary(origins):
    with pytest.raises(ValidationError):
        TaskPermissions(task_id="task-a", origins=origins)


def test_unavailable_store_fails_closed():
    with closing(sqlite3.connect(":memory:")) as db:
        policy = Policy(db)
        policy.register(TaskPermissions(task_id="task-a", origins={PORTAL: {"actions": ["read"]}}))
    assert result(policy, "read") == ("BLOCK", "POLICY_UNAVAILABLE")
