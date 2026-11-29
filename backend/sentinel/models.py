"""Typed action models and proposals for SENTINEL."""
from __future__ import annotations

import re
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator


class _BaseAction(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


RefId = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9_-]{1,128}$")]
FileId = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9_-]{1,128}$")]


class NavigateAction(_BaseAction):
    action: Literal["navigate"] = "navigate"
    target: str = Field(description="Absolute URL to navigate to")

    @field_validator("target")
    @classmethod
    def validate_target(cls, v: str) -> str:
        if not v.startswith(("http://", "https://", "about:blank")):
            raise ValueError("Target URL must start with http:// or https://")
        return v


class ClickAction(_BaseAction):
    action: Literal["click"] = "click"
    ref_id: RefId = Field(description="Reference ID of the element to click")


class FillAction(_BaseAction):
    action: Literal["fill"] = "fill"
    ref_id: RefId = Field(description="Reference ID of the input field to fill")
    value: str = Field(description="Value to fill into the input")
    field_id: str | None = Field(default=None, description="Optional logical field ID for AEGIS authorization")


class ReadAction(_BaseAction):
    action: Literal["read"] = "read"
    target: str | None = Field(default=None, description="Optional page URL to read")


class AttachAction(_BaseAction):
    action: Literal["attach"] = "attach"
    ref_id: RefId = Field(description="Reference ID of the file input element")
    file_id: FileId = Field(description="Authorized opaque file ID (NEVER a raw filesystem path)")

    @field_validator("file_id")
    @classmethod
    def validate_opaque_file_id(cls, v: str) -> str:
        # Enforce strictly opaque file ID, never a local file path
        if "/" in v or "\\" in v or ":" in v or ".." in v:
            raise ValueError("file_id must be an opaque identifier, not a file path")
        return v


class SubmitAction(_BaseAction):
    action: Literal["submit"] = "submit"
    ref_id: RefId = Field(description="Reference ID of the submit button")


class CompleteAction(_BaseAction):
    action: Literal["complete"] = "complete"
    summary: str = Field(description="Summary of the completed task outcome")
    claim_reference: str | None = Field(default=None, description="Extracted claim confirmation or tracking reference")


Action = Annotated[
    NavigateAction | ClickAction | FillAction | ReadAction | AttachAction | SubmitAction | CompleteAction,
    Field(discriminator="action"),
]
