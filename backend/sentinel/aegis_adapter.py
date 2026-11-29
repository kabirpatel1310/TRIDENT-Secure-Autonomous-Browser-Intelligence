"""AEGIS Security Gateway adapter: provides AegisClient protocol, RealAegisAdapter, and MockAegisGateway."""
from __future__ import annotations

import re
from typing import Any, Literal, Protocol
from urllib.parse import urlsplit
from pydantic import BaseModel, ConfigDict, Field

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

try:
    from backend.aegis.policy import (
        ActionProposal,
        AttachAction as AegisAttach,
        FillAction as AegisFill,
        PageAction as AegisPageAction,
        Policy,
    )
    from backend.aegis.gateway import ActionGateway, ControlClick, RunnerContext
except ImportError:
    ActionGateway = None  # type: ignore
    Policy = None  # type: ignore


class AegisDecision(BaseModel):
    """Normalized AEGIS decision for SENTINEL execution control."""
    model_config = ConfigDict(extra="ignore", frozen=True)

    decision: Literal["ALLOW", "BLOCK", "APPROVAL_REQUIRED"]
    reason: str
    action_id: str | None = None
    approval_id: str | None = None


class AegisClient(Protocol):
    """Interface for AEGIS security verification."""

    def check(
        self,
        task_id: str,
        action: Action,
        page_url: str,
        control_id: str | None = None,
        target_destination: str | None = None,
    ) -> AegisDecision:
        ...


class MockAegisGateway:
    """Deny-by-default Mock AEGIS gateway for testing and standalone operation.

    CLEARLY LABELED AS A MOCK: Used when real AEGIS policy is not supplied.
    """

    def __init__(
        self,
        allowed_origins: set[str] | None = None,
        allowed_actions: set[str] | None = None,
        allowed_fields: set[str] | None = None,
        allowed_files: set[str] | None = None,
        require_approval_for_submit: bool = True,
    ):
        self.allowed_origins = allowed_origins or {"http://127.0.0.1", "http://localhost", "https://store.test"}
        self.allowed_actions = allowed_actions or {"navigate", "read", "fill", "click", "attach", "submit", "complete"}
        self.allowed_fields = allowed_fields or {"order_id", "claim_reason", "email", "name"}
        self.allowed_files = allowed_files or {"inv_file_001", "inv_file_9876", "invoice_1"}
        self.require_approval_for_submit = require_approval_for_submit
        self._approved_ids: set[str] = set()

    def approve(self, approval_id: str) -> None:
        self._approved_ids.add(approval_id)

    def is_approved(self, approval_id: str) -> bool:
        return approval_id in self._approved_ids

    def check(
        self,
        task_id: str,
        action: Action,
        page_url: str,
        control_id: str | None = None,
        target_destination: str | None = None,
    ) -> AegisDecision:
        # Check action type grant
        if action.action not in self.allowed_actions:
            return AegisDecision(decision="BLOCK", reason="ACTION_NOT_ALLOWED")

        # Origin check
        check_url = target_destination or (action.target if isinstance(action, NavigateAction) else page_url)
        if check_url and not check_url.startswith("about:blank"):
            parsed = urlsplit(check_url)
            origin = f"{parsed.scheme}://{parsed.hostname}"
            if parsed.port and parsed.port not in (80, 443):
                origin = f"{origin}:{parsed.port}"

            matched = any(check_url.startswith(ao) or origin.startswith(ao) for ao in self.allowed_origins)
            if not matched:
                return AegisDecision(decision="BLOCK", reason="ORIGIN_NOT_ALLOWED")

        # Field check
        if isinstance(action, FillAction):
            if action.field_id and action.field_id not in self.allowed_fields:
                return AegisDecision(decision="BLOCK", reason="FIELD_NOT_AUTHORIZED")

        # File check
        if isinstance(action, AttachAction):
            if action.file_id not in self.allowed_files:
                return AegisDecision(decision="BLOCK", reason="FILE_NOT_AUTHORIZED")

        # Submit claim requires human approval
        if isinstance(action, SubmitAction) or (isinstance(action, ClickAction) and "submit" in action.ref_id.lower()):
            if self.require_approval_for_submit:
                approval_id = f"appr_{task_id}_{action.ref_id}"
                if not self.is_approved(approval_id):
                    return AegisDecision(
                        decision="APPROVAL_REQUIRED",
                        reason="CLAIM_SUBMISSION_REQUIRES_APPROVAL",
                        approval_id=approval_id,
                    )

        return AegisDecision(decision="ALLOW", reason="WITHIN_TASK_PERMISSIONS")


class RealAegisAdapter:
    """Adapter bridging SENTINEL to the repository's backend.aegis.gateway.ActionGateway."""

    def __init__(self, gateway: ActionGateway):
        self.gateway = gateway

    def check(
        self,
        task_id: str,
        action: Action,
        page_url: str,
        control_id: str | None = None,
        target_destination: str | None = None,
    ) -> AegisDecision:
        # Translate to Aegis proposal
        proposal: Any = None
        if isinstance(action, NavigateAction):
            proposal = {"action": "navigate", "target": action.target}
        elif isinstance(action, ReadAction):
            proposal = {"action": "read", "target": action.target or page_url}
        elif isinstance(action, FillAction):
            proposal = {"action": "fill", "target": page_url, "field_id": action.field_id or "order_id"}
        elif isinstance(action, AttachAction):
            proposal = {"action": "attach", "target": page_url, "file_id": action.file_id}
        elif isinstance(action, SubmitAction):
            proposal = {"action": "submit_claim", "target": target_destination or page_url}
        elif isinstance(action, ClickAction):
            if control_id:
                proposal = {"action": "click", "control_id": control_id}
            else:
                proposal = {"action": "click", "target": page_url}
        elif isinstance(action, CompleteAction):
            return AegisDecision(decision="ALLOW", reason="WITHIN_TASK_PERMISSIONS")

        class DummyControls:
            @property
            def current_url(self) -> str:
                return page_url

            def resolve_submit(self, cid: str) -> str | None:
                return target_destination or page_url

        # Build context
        dummy_context = RunnerContext(
            task_id=task_id,
            state=lambda: "active",
            controls=DummyControls(),
            execute=lambda proposal: None,
        )

        try:
            res = self.gateway.dispatch(dummy_context, proposal)
            return AegisDecision(
                decision=res.decision,
                reason=res.reason,
                action_id=res.action_id,
                approval_id=f"appr_{task_id}_{res.action_id}" if res.decision == "APPROVAL_REQUIRED" else None,
            )
        except Exception as exc:
            return AegisDecision(decision="BLOCK", reason=f"GATEWAY_ERROR: {exc}")
