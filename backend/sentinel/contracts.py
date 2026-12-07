"""SENTINEL internal contracts, observations, element references and action definitions."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class ElementRef(BaseModel):
    """Stable interactive element reference exposed to the planner and executor."""
    model_config = ConfigDict(extra="ignore")

    ref_id: str = Field(description="Unique reference ID within the observation (e.g. elem_1)")
    role: str = Field(default="generic", description="ARIA role or inferred role (button, link, textbox, etc.)")
    name: str = Field(default="", description="Accessible name, text content or aria-label")
    type: str = Field(default="", description="HTML input type or tag type")
    tag: str = Field(default="", description="HTML tag name")
    selector: str = Field(default="", description="Stable locator string for browser execution")
    value: str | None = Field(default=None, description="Current field value if applicable")
    disabled: bool = Field(default=False, description="Whether the element is disabled")
    control_id: str | None = Field(default=None, description="AEGIS-bound control ID for click/submit verification")


class Observation(BaseModel):
    """Structured DOM and accessibility observation for an isolated task context."""
    model_config = ConfigDict(extra="ignore")

    task_id: str
    url: str
    title: str = ""
    summary: str = Field(default="", description="Truncated text summary of page content")
    elements: list[ElementRef] = Field(default_factory=list, description="Interactive elements found on page")
    screenshot_ref: str | None = Field(default=None, description="Path or identifier to captured screenshot")
    observed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    def get_element(self, ref_id: str) -> ElementRef | None:
        for elem in self.elements:
            if elem.ref_id == ref_id:
                return elem
        return None
