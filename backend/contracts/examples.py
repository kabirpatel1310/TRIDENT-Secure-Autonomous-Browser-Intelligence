"""Accepted / rejected example messages; pytest checks them so every module shares one shape."""
ACCEPTED_TASK_CREATE = {
    "request_id": "req-001",
    "complaint": "My headphones stopped working two months after I bought them.",
    "goal": "prepare_draft",
    "document_refs": ["inv-001"],
    "restrictions": ["Do not submit the claim."],
}
REJECTED_TASK_CREATE = {**ACCEPTED_TASK_CREATE, "goal": "delete_everything"}

ACCEPTED_OBJECTIVE = {
    "milestone_id": "m1",
    "plan_revision": 1,
    "kind": "read_policy",
    "objective": "Read the warranty policy page on the allowed portal and return its URL and an excerpt.",
    "fact_refs": [],
    "scope_ref": "scope-abc",
    "expected_evidence": ["page_excerpt"],
    "max_actions": 8,
    "timeout_s": 90,
}
REJECTED_OBJECTIVE = {**ACCEPTED_OBJECTIVE, "kind": "run_playwright_script"}

VALID_EVIDENCE = {
    "evidence_id": "ev-1", "task_id": "t_1", "objective_id": "o_1",
    "source_url": "http://localhost:3000/retailer/warranty-policy",
    "observed_at": "2026-11-28T10:00:00Z", "kind": "page_excerpt",
    "excerpt": "Warranty covers manufacturing defects for 12 months.",
    "execution_mode": "live",
}
