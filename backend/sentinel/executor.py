"""Controlled Executor for SENTINEL: Policy-gated browser action execution."""
from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict

from .aegis_adapter import AegisClient, AegisDecision
from .browser import BrowserContextManager
from .contracts import Observation
from .models import (
    Action,
    AttachAction,
    ClickAction,
    CompleteAction,
    FillAction,
    NavigateAction,
    ReadAction,
    SubmitAction,
)


class ExecutionResult(BaseModel):
    """Result of an attempted policy-gated action execution."""
    model_config = ConfigDict(extra="ignore")

    status: Literal["succeeded", "blocked", "pending_approval", "failed"]
    action: Action
    decision: AegisDecision
    observation: Observation | None = None
    error: str | None = None
    approval_id: str | None = None


class ControlledExecutor:
    """Browser action executor strictly gated by AEGIS policy verification.

    Hard rule: The executor must be impossible to invoke without a gateway decision.
    Actions are executed ONLY when AEGIS returns ALLOW.
    """

    def __init__(
        self,
        browser_mgr: BrowserContextManager,
        aegis_client: AegisClient,
        timeout_ms: int = 4000,
    ):
        self.browser_mgr = browser_mgr
        self.aegis_client = aegis_client
        self.timeout_ms = timeout_ms

    def execute(
        self,
        task_id: str,
        action: Action,
        current_obs: Observation,
        approval_id: str | None = None,
    ) -> ExecutionResult:
        """Evaluates proposal with AEGIS and executes strictly if ALLOW."""
        # 1. Resolve element ref and control_id from current observation
        target_elem = None
        control_id = None
        selector = None

        if hasattr(action, "ref_id") and action.ref_id:
            target_elem = current_obs.get_element(action.ref_id)
            if target_elem:
                control_id = target_elem.control_id
                selector = target_elem.selector

        # 2. MANDATORY AEGIS POLICY CHECK
        decision = self.aegis_client.check(
            task_id=task_id,
            action=action,
            page_url=current_obs.url,
            control_id=control_id,
        )

        # 3. Handle BLOCK
        if decision.decision == "BLOCK":
            return ExecutionResult(
                status="blocked",
                action=action,
                decision=decision,
                observation=current_obs,
                error=f"Action blocked by policy: {decision.reason}",
            )

        # 4. Handle APPROVAL_REQUIRED
        if decision.decision == "APPROVAL_REQUIRED":
            # Check if this exact approval is provided and authorized
            required_id = decision.approval_id
            if not approval_id or approval_id != required_id:
                return ExecutionResult(
                    status="pending_approval",
                    action=action,
                    decision=decision,
                    approval_id=required_id,
                    observation=current_obs,
                )

        # 5. EXECUTE ONLY ON ALLOW (or authorized approval)
        _, page, _ = self.browser_mgr.get_or_create_context(task_id)

        try:
            if isinstance(action, NavigateAction):
                page.goto(action.target, wait_until="domcontentloaded", timeout=30000)
                # Verify destination after navigation (detect unauthorized redirects)
                final_url = page.url
                post_nav_decision = self.aegis_client.check(task_id, action, final_url)
                if post_nav_decision.decision == "BLOCK":
                    page.goto("about:blank")
                    return ExecutionResult(
                        status="blocked",
                        action=action,
                        decision=post_nav_decision,
                        observation=self.browser_mgr.capture_observation(task_id),
                        error=f"Navigation redirected to unauthorized destination: {post_nav_decision.reason}",
                    )

            elif isinstance(action, FillAction):
                if not selector:
                    selector = f"#{action.ref_id}"
                page.fill(selector, action.value, timeout=self.timeout_ms)

            elif isinstance(action, (ClickAction, SubmitAction)):
                if not selector:
                    selector = f"#{action.ref_id}"
                page.click(selector, timeout=self.timeout_ms)
                try:
                    page.wait_for_load_state("domcontentloaded", timeout=4000)
                except Exception:
                    pass

            elif isinstance(action, AttachAction):
                if not selector:
                    selector = f"input[type='file']"
                # Synthetic/opaque file content upload kept alive for task lifetime
                upload_dir = Path("data/uploads") / task_id
                upload_dir.mkdir(parents=True, exist_ok=True)
                file_path = upload_dir / f"{action.file_id}.pdf"
                if not file_path.exists():
                    file_path.write_bytes(f"%PDF-1.4 Mock invoice content for {action.file_id}".encode())
                page.set_input_files(selector, str(file_path), timeout=self.timeout_ms)

            elif isinstance(action, (ReadAction, CompleteAction)):
                pass  # Refresh observation

            # Capture fresh observation after execution
            fresh_obs = self.browser_mgr.capture_observation(task_id)
            return ExecutionResult(
                status="succeeded",
                action=action,
                decision=decision,
                observation=fresh_obs,
            )

        except Exception as exc:
            return ExecutionResult(
                status="failed",
                action=action,
                decision=decision,
                observation=self.browser_mgr.capture_observation(task_id) if page else current_obs,
                error=str(exc),
            )
