"""Reliability engine: layout drift recovery, selector fallback, bounded retries, and duplicate submission prevention."""
from __future__ import annotations

import time
from typing import Any, Literal
from playwright.sync_api import Error as PlaywrightError, TimeoutError as PlaywrightTimeoutError
from pydantic import BaseModel, ConfigDict

from .contracts import ElementRef, Observation
from .executor import ControlledExecutor, ExecutionResult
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


class FailureEvidence(BaseModel):
    """Structured failure evidence returned to RESOLVE on unrecoverable errors."""
    model_config = ConfigDict(extra="ignore")

    task_id: str
    failed_url: str
    error: str
    retry_count: int
    last_observation: Observation | None = None
    uncertain_submission: bool = False


class ReliableExecutor:
    """Wraps ControlledExecutor with resilience, fallback selectors, bounded retries, and submission safeguards."""

    def __init__(
        self,
        executor: ControlledExecutor,
        max_retries: int = 2,
        action_timeout_ms: int = 5000,
    ):
        self.executor = executor
        self.browser_mgr = executor.browser_mgr
        self.max_retries = max_retries
        self.action_timeout_ms = action_timeout_ms

    def execute_with_retry(
        self,
        task_id: str,
        action: Action,
        current_obs: Observation,
        approval_id: str | None = None,
    ) -> tuple[ExecutionResult, FailureEvidence | None]:
        """Executes action with bounded retries for non-destructive actions.

        NEVER retries uncertain submissions.
        """
        is_submission = isinstance(action, SubmitAction) or (
            isinstance(action, ClickAction) and "submit" in action.ref_id.lower()
        )

        attempts = 0
        last_error = ""
        obs = current_obs

        while attempts <= self.max_retries:
            # Attempt execution
            result = self.executor.execute(task_id, action, obs, approval_id=approval_id)

            # If succeeded, blocked by policy, or paused for approval, return immediately
            if result.status in ("succeeded", "blocked", "pending_approval"):
                return result, None

            # Execution failed (e.g. missing selector, layout drift, timeout)
            attempts += 1
            last_error = result.error or "Unknown execution error"

            # HARD RULE: Never retry an uncertain submission!
            if is_submission:
                evidence = FailureEvidence(
                    task_id=task_id,
                    failed_url=obs.url,
                    error=f"Submission failed or timed out: {last_error}",
                    retry_count=attempts,
                    last_observation=obs,
                    uncertain_submission=True,
                )
                uncertain_res = ExecutionResult(
                    status="failed",
                    action=action,
                    decision=result.decision,
                    observation=obs,
                    error=f"Uncertain submission: {last_error}. Retries aborted to prevent duplicate claim.",
                )
                return uncertain_res, evidence

            if attempts > self.max_retries:
                break

            # Attempt recovery: refresh observation to adapt to layout drift / selector changes
            try:
                obs = self.browser_mgr.capture_observation(task_id)
            except Exception:
                pass

            # Try fallback locator for fill/click if original selector was lost
            action = self._resolve_fallback_action(action, obs)
            time.sleep(0.5)

        # Retries exhausted
        failure = FailureEvidence(
            task_id=task_id,
            failed_url=obs.url,
            error=f"Exhausted {self.max_retries} retries: {last_error}",
            retry_count=attempts,
            last_observation=obs,
            uncertain_submission=False,
        )
        final_res = ExecutionResult(
            status="failed",
            action=action,
            decision=result.decision,
            observation=obs,
            error=failure.error,
        )
        return final_res, failure

    def _resolve_fallback_action(self, action: Action, obs: Observation) -> Action:
        """Adapts action when original element reference or selector changed."""
        if not hasattr(action, "ref_id") or not action.ref_id:
            return action

        # If element ref is already found in fresh observation, keep it
        if obs.get_element(action.ref_id):
            return action

        # Look for replacement element by role / name / field_id
        if isinstance(action, FillAction):
            field_name = (action.field_id or "").lower()
            for elem in obs.elements:
                if elem.role in ("textbox", "input") and field_name and field_name in elem.name.lower():
                    return FillAction(ref_id=elem.ref_id, value=action.value, field_id=action.field_id)

        elif isinstance(action, SubmitAction):
            for elem in obs.elements:
                if elem.role == "button" and ("submit" in elem.name.lower() or "claim" in elem.name.lower()):
                    return SubmitAction(ref_id=elem.ref_id)

        return action
