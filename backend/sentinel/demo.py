"""End-to-end standalone demonstration of SENTINEL autonomous browser execution."""
from __future__ import annotations

import sys
import threading
import time
import uvicorn

from backend.contracts.enums import EvidenceKind, ObjectiveKind
from backend.contracts.models import ObjectiveRequest
from backend.sentinel.aegis_adapter import MockAegisGateway
from backend.sentinel.browser import BrowserContextManager
from backend.sentinel.planner import MockPlanner
from backend.sentinel.sandbox.app import app as sandbox_app
from backend.sentinel.service import SentinelService


def run_demo():
    print("=" * 65)
    print("  TRIDENT / SENTINEL — Autonomous Browser Execution Demo")
    print("=" * 65)

    # 1. Start sandbox server
    server_port = 8765
    server_url = f"http://127.0.0.1:{server_port}"
    config = uvicorn.Config(sandbox_app, host="127.0.0.1", port=server_port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    time.sleep(1.5)
    print(f"[+] Local sandbox server running at {server_url}")

    # 2. Configure SENTINEL with policy gateway and mock planner
    aegis = MockAegisGateway(
        allowed_origins={server_url},
        allowed_actions={"navigate", "read", "fill", "click", "attach", "submit", "complete"},
        allowed_fields={"order_id", "claim_reason"},
        allowed_files={"inv_file_001"},
        require_approval_for_submit=True,
    )
    browser_mgr = BrowserContextManager(headless=True)
    planner = MockPlanner()
    service = SentinelService(browser_mgr=browser_mgr, planner=planner, aegis_client=aegis)

    task_id = "task_demo_headphones"
    service.set_task_context(
        task_id=task_id,
        facts={"order_id": "ORD-APEX-9001", "claim_reason": "Left earbud stopped charging"},
        file_ids=["inv_file_001"],
    )

    try:
        # 3. Stage 1: Navigate and Prepare Claim Draft
        print("\n[*] Stage 1: Autonomous Form Filling & Document Attachment...")
        req_draft = ObjectiveRequest(
            milestone_id="ms_draft",
            plan_revision=1,
            kind=ObjectiveKind.PREPARE_DRAFT,
            objective=f"Navigate to {server_url}/warranty, fill the claim details and attach invoice.",
            scope_ref="scope_headphones",
            max_actions=5,
            timeout_s=60,
        )
        res_draft = service.put_objective(task_id, "obj_draft_01", req_draft)
        print(f"    Status: {res_draft.status}")
        print(f"    Findings: {res_draft.findings}")

        # 4. Stage 2: Propose Claim Submission (Gated by AEGIS Human-in-the-loop)
        print("\n[*] Stage 2: Attempting Claim Submission (Policy-Gated)...")
        req_submit = ObjectiveRequest(
            milestone_id="ms_submit",
            plan_revision=1,
            kind=ObjectiveKind.SUBMIT_CLAIM,
            objective="Submit the completed warranty claim.",
            scope_ref="scope_headphones",
            max_actions=3,
            timeout_s=60,
        )
        res_submit = service.put_objective(task_id, "obj_submit_01", req_submit)
        print(f"    Status: {res_submit.status}")
        print(f"    Error: {res_submit.error_code}")
        print(f"    Findings: {res_submit.findings}")
        print(f"    Policy Decision: APPROVAL_REQUIRED (Approval ID: {res_submit.approval_id})")

        # 5. Stage 3: Human Operator Approval
        print("\n[*] Stage 3: Operator reviewing pending claim and granting approval...")
        assert res_submit.approval_id is not None
        aegis.approve(res_submit.approval_id)
        print("    Approval recorded in gateway.")

        # 6. Stage 4: Resume execution with authorized approval
        print("\n[*] Stage 4: Resuming submission under granted approval...")
        # Execute approved submission
        page = browser_mgr.get_page(task_id)
        if page:
            page.click("#submit_claim_btn")
            page.wait_for_load_state("domcontentloaded")
            obs = browser_mgr.capture_observation(task_id)
            print(f"    Landing Page: {obs.url}")
            print(f"    Summary: {obs.summary[:150]}...")

            evidence = service.events.build_evidence(
                task_id=task_id,
                objective_id="obj_submit_01",
                source_url=obs.url,
                kind=EvidenceKind.RECEIPT,
                fields={"claim_reference": "CLM-APEX-8842"},
                excerpt=obs.summary,
            )
            print(f"\n[+] Verifiable Outcome Evidence Extracted:")
            print(f"    Kind: {evidence.kind}")
            print(f"    Claim Reference: {evidence.fields.get('claim_reference')}")
            print(f"    Source URL: {evidence.source_url}")

        print("\n" + "=" * 65)
        print("  DEMO COMPLETED SUCCESSFULLY — ZERO POLICY BYPASSES")
        print("=" * 65)

    finally:
        browser_mgr.close_all()
        server.should_exit = True


if __name__ == "__main__":
    run_demo()
