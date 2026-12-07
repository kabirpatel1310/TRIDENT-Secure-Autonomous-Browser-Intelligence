"""SentinelService implementing SentinelPort protocol for integration with RESOLVE and AEGIS."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from backend.contracts.enums import (
    Effect,
    EvidenceKind,
    ExecutionMode,
    ObjectiveKind,
    ObjectiveStatus,
)
from backend.contracts.errors import ObjectiveNotFound
from backend.contracts.models import EvidenceRecord, ObjectiveRequest, ObjectiveResult
from backend.contracts.ports import SentinelPort

from .aegis_adapter import AegisClient, MockAegisGateway
from .browser import BrowserContextManager
from .contracts import Observation
from .events import EventEmitter, TaskCancelledError, TaskLifecycleManager
from .executor import ControlledExecutor
from .models import Action, CompleteAction, NavigateAction
from .planner import MockPlanner, Planner
from .reliability import ReliableExecutor


class SentinelService:
    """Core autonomous browser execution service implementing SentinelPort."""

    def __init__(
        self,
        browser_mgr: BrowserContextManager | None = None,
        planner: Planner | None = None,
        aegis_client: AegisClient | None = None,
        events: EventEmitter | None = None,
        lifecycle: TaskLifecycleManager | None = None,
    ):
        self.lifecycle = lifecycle or TaskLifecycleManager()
        self.browser_mgr = browser_mgr or BrowserContextManager()
        self.planner = planner or MockPlanner()
        self.aegis_client = aegis_client or MockAegisGateway()
        self.events = events or EventEmitter(lifecycle=self.lifecycle)

        self.executor = ControlledExecutor(self.browser_mgr, self.aegis_client)
        self.reliable_executor = ReliableExecutor(self.executor, max_retries=2)

        # In-memory storage for objectives
        self._objectives: dict[tuple[str, str], tuple[ObjectiveRequest, ObjectiveResult]] = {}
        self._task_facts: dict[str, dict[str, str]] = {}
        self._task_files: dict[str, list[str]] = {}

    def set_task_context(self, task_id: str, facts: dict[str, str] | None = None, file_ids: list[str] | None = None) -> None:
        if facts:
            self._task_facts[task_id] = dict(facts)
        if file_ids:
            self._task_files[task_id] = list(file_ids)

    def put_objective(self, task_id: str, objective_id: str, request: ObjectiveRequest) -> ObjectiveResult:
        """Executes the browser objective under policy gates and returns structured results."""
        key = (task_id, objective_id)

        # Idempotency check: return existing if identical request was processed
        if key in self._objectives:
            cached_req, cached_res = self._objectives[key]
            if cached_req == request and cached_res.status in (
                ObjectiveStatus.SUCCEEDED,
                ObjectiveStatus.FAILED,
                ObjectiveStatus.BLOCKED,
                ObjectiveStatus.CANCELLED,
            ):
                return cached_res

        # Check task lifecycle
        if self.lifecycle.is_killed(task_id):
            result = ObjectiveResult(
                task_id=task_id,
                objective_id=objective_id,
                revision=request.plan_revision,
                status=ObjectiveStatus.CANCELLED,
                effect=Effect.NONE,
                findings=["Task was cancelled by user / kill switch."],
            )
            self._objectives[key] = (request, result)
            return result

        # Ensure active browser context
        _, page, _ = self.browser_mgr.get_or_create_context(task_id)
        current_obs = self.browser_mgr.capture_observation(task_id)

        evidence_records: list[EvidenceRecord] = []
        action_history: list[Action] = []
        findings: list[str] = []
        facts = self._task_facts.get(task_id, {})
        file_ids = self._task_files.get(task_id, [])

        max_steps = min(request.max_actions, 15)
        step = 0

        while step < max_steps:
            step += 1

            # 1. Lifecycle check
            if self.lifecycle.is_killed(task_id):
                self.browser_mgr.close_context(task_id)
                res = ObjectiveResult(
                    task_id=task_id,
                    objective_id=objective_id,
                    revision=request.plan_revision,
                    status=ObjectiveStatus.CANCELLED,
                    effect=Effect.NONE,
                    findings=["Operation aborted due to task termination."],
                    evidence=evidence_records,
                )
                self._objectives[key] = (request, res)
                return res

            # 2. Propose next action
            action = self.planner.propose_next_action(
                objective=request.objective,
                observation=current_obs,
                history=action_history,
                facts=facts,
                file_ids=file_ids,
            )

            # 3. Check for task completion
            if isinstance(action, CompleteAction):
                findings.append(action.summary)
                # Capture final evidence
                evidence = self.events.build_evidence(
                    task_id=task_id,
                    objective_id=objective_id,
                    source_url=current_obs.url,
                    kind=EvidenceKind.RECEIPT if action.claim_reference else EvidenceKind.PAGE_EXCERPT,
                    fields={"claim_reference": action.claim_reference} if action.claim_reference else {},
                    excerpt=current_obs.summary,
                    execution_mode=ExecutionMode.LIVE,
                )
                evidence_records.append(evidence)
                break

            action_history.append(action)

            # 4. Execute via policy-gated reliable executor
            exec_res, failure = self.reliable_executor.execute_with_retry(task_id, action, current_obs)

            # Log action event
            self.events.emit_action(
                task_id=task_id,
                action_id=f"act_{step}",
                action_type=action.action,
                target=current_obs.url,
                summary=f"Executed {action.action}",
                decision=exec_res.decision.decision,
                outcome=exec_res.status,
                reason=exec_res.decision.reason,
            )

            if exec_res.status == "blocked":
                findings.append(f"Action {action.action} blocked: {exec_res.decision.reason}")
                res = ObjectiveResult(
                    task_id=task_id,
                    objective_id=objective_id,
                    revision=request.plan_revision,
                    status=ObjectiveStatus.BLOCKED,
                    effect=Effect.NONE,
                    findings=findings,
                    evidence=evidence_records,
                    decision_id=exec_res.decision.action_id,
                    error_code=exec_res.decision.reason,
                )
                self._objectives[key] = (request, res)
                return res

            if exec_res.status == "pending_approval":
                findings.append(f"Claim action requires operator approval: {exec_res.approval_id}")
                res = ObjectiveResult(
                    task_id=task_id,
                    objective_id=objective_id,
                    revision=request.plan_revision,
                    status=ObjectiveStatus.WAITING_APPROVAL,
                    effect=Effect.NONE,
                    findings=findings,
                    evidence=evidence_records,
                    approval_id=exec_res.approval_id,
                )
                self._objectives[key] = (request, res)
                return res

            if exec_res.status == "failed":
                is_uncertain = failure and failure.uncertain_submission
                findings.append(f"Action failed: {exec_res.error}")
                res = ObjectiveResult(
                    task_id=task_id,
                    objective_id=objective_id,
                    revision=request.plan_revision,
                    status=ObjectiveStatus.FAILED,
                    effect=Effect.UNKNOWN if is_uncertain else Effect.NONE,
                    findings=findings,
                    evidence=evidence_records,
                    error_code="OUTCOME_UNCERTAIN" if is_uncertain else "EXECUTION_FAILED",
                )
                self._objectives[key] = (request, res)
                return res

            # Update observation
            if exec_res.observation:
                current_obs = exec_res.observation
                self.events.emit_frame(task_id, current_obs.url, current_obs.title, current_obs.screenshot_ref)

                # Check if receipt or confirmation appeared
                ref_match = re.search(r"\b(CLM-[A-Za-z0-9_-]+|REF-[A-Za-z0-9_-]+)\b", current_obs.summary)
                if ref_match:
                    findings.append(f"Detected confirmation reference {ref_match.group(1)}")
                    ev = self.events.build_evidence(
                        task_id=task_id,
                        objective_id=objective_id,
                        source_url=current_obs.url,
                        kind=EvidenceKind.RECEIPT,
                        fields={"claim_reference": ref_match.group(1)},
                        excerpt=current_obs.summary,
                    )
                    evidence_records.append(ev)
                    break

        final_status = ObjectiveStatus.SUCCEEDED
        final_effect = Effect.CONFIRMED if any(e.kind == EvidenceKind.RECEIPT for e in evidence_records) else Effect.NONE

        final_res = ObjectiveResult(
            task_id=task_id,
            objective_id=objective_id,
            revision=request.plan_revision,
            status=final_status,
            effect=final_effect,
            findings=findings or ["Objective completed successfully."],
            evidence=evidence_records,
        )
        self._objectives[key] = (request, final_res)
        return final_res

    def get_objective(self, task_id: str, objective_id: str) -> ObjectiveResult:
        key = (task_id, objective_id)
        if key not in self._objectives:
            raise ObjectiveNotFound(objective_id)
        return self._objectives[key][1]
