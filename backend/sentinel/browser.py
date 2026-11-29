"""Playwright Chromium manager: task-isolated contexts, DOM capture, and accessibility snapshots."""
from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Any
from playwright.sync_api import Browser, BrowserContext, Page, Playwright, sync_playwright

from .contracts import ElementRef, Observation

try:
    from backend.aegis.controls import PageControls
except ImportError:
    PageControls = None  # type: ignore


class BrowserContextManager:
    """Manages isolated Playwright Chromium contexts per task."""

    def __init__(
        self,
        headless: bool = True,
        screenshots_dir: Path | str = "data/screenshots",
        chromium_executable: str | None = None,
    ):
        self.headless = headless
        self.screenshots_dir = Path(screenshots_dir)
        self.screenshots_dir.mkdir(parents=True, exist_ok=True)
        self.chromium_executable = chromium_executable or os.environ.get("AEGIS_CHROMIUM_EXECUTABLE")

        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._contexts: dict[str, BrowserContext] = {}
        self._pages: dict[str, Page] = {}
        self._controls: dict[str, Any] = {}

    def _ensure_browser(self) -> Browser:
        if self._browser is None or not self._browser.is_connected():
            if self._playwright is None:
                try:
                    asyncio.set_event_loop(None)
                except Exception:
                    pass
                self._playwright = sync_playwright().start()
            launch_args: dict[str, Any] = {"headless": self.headless}
            if self.chromium_executable:
                launch_args["executable_path"] = self.chromium_executable
            self._browser = self._playwright.chromium.launch(**launch_args)
        return self._browser

    def get_or_create_context(self, task_id: str) -> tuple[BrowserContext, Page, Any]:
        """Creates or returns an isolated context, page, and PageControls for a task."""
        if task_id in self._contexts and not self._contexts[task_id].pages:
            self.close_context(task_id)

        if task_id not in self._contexts:
            browser = self._ensure_browser()
            context = browser.new_context(
                viewport={"width": 1280, "height": 800},
                user_agent="TRIDENT-Sentinel/1.0",
                accept_downloads=False,
            )
            page = context.new_page()
            controls = PageControls(page) if PageControls else None

            self._contexts[task_id] = context
            self._pages[task_id] = page
            self._controls[task_id] = controls

        return self._contexts[task_id], self._pages[task_id], self._controls.get(task_id)

    def get_page(self, task_id: str) -> Page | None:
        return self._pages.get(task_id)

    def get_controls(self, task_id: str) -> Any:
        return self._controls.get(task_id)

    def navigate(self, task_id: str, url: str, wait_until: str = "domcontentloaded", timeout: float = 30000) -> Observation:
        """Navigates to URL and returns a fresh Observation."""
        _, page, _ = self.get_or_create_context(task_id)
        page.goto(url, wait_until=wait_until, timeout=timeout)  # type: ignore
        return self.capture_observation(task_id)

    def take_screenshot(self, task_id: str, filename_suffix: str = "") -> str:
        """Captures a screenshot of the task's page and returns the file path."""
        page = self._pages.get(task_id)
        if not page:
            raise ValueError(f"No active page for task: {task_id}")

        safe_suffix = f"_{filename_suffix}" if filename_suffix else ""
        screenshot_path = self.screenshots_dir / f"{task_id}{safe_suffix}.png"
        page.screenshot(path=str(screenshot_path), full_page=False)
        return str(screenshot_path)

    def capture_observation(self, task_id: str, include_screenshot: bool = True) -> Observation:
        """Extracts URL, title, summarized content and interactive elements with element refs."""
        page = self._pages.get(task_id)
        if not page:
            raise ValueError(f"No active page for task: {task_id}")

        url = page.url
        title = page.title()

        # Page text summary truncated to max 2500 characters
        try:
            body_text = page.inner_text("body", timeout=2000)
            summary = " ".join(body_text.split())[:2500]
        except Exception:
            summary = ""

        # Extract interactive elements
        elements = self._extract_interactive_elements(task_id, page)

        screenshot_ref = None
        if include_screenshot:
            try:
                screenshot_ref = self.take_screenshot(task_id, filename_suffix="latest")
            except Exception:
                screenshot_ref = None

        return Observation(
            task_id=task_id,
            url=url,
            title=title,
            summary=summary,
            elements=elements,
            screenshot_ref=screenshot_ref,
        )

    def _extract_interactive_elements(self, task_id: str, page: Page) -> list[ElementRef]:
        """Discovers interactive elements and creates stable ElementRef instances."""
        controls = self._controls.get(task_id)
        interactive_selector = (
            "a[href], button, input:not([type='hidden']), select, textarea, "
            "[role='button'], [role='link'], [role='textbox'], [role='checkbox'], [role='combobox']"
        )
        handles = page.query_selector_all(interactive_selector)
        results: list[ElementRef] = []

        for idx, handle in enumerate(handles, start=1):
            try:
                if not handle.is_visible():
                    continue

                tag_name = page.evaluate("el => el.tagName.toLowerCase()", handle)
                input_type = page.evaluate("el => el.type || ''", handle)
                elem_id = page.evaluate("el => el.id || ''", handle)
                name_attr = page.evaluate("el => el.name || ''", handle)
                test_id = page.evaluate("el => el.getAttribute('data-testid') || ''", handle)
                aria_role = page.evaluate("el => el.getAttribute('role') || ''", handle)
                aria_label = page.evaluate("el => el.getAttribute('aria-label') || ''", handle)
                placeholder = page.evaluate("el => el.placeholder || ''", handle)
                inner_text = page.evaluate("el => (el.innerText || el.textContent || '').trim()", handle)
                is_disabled = page.evaluate("el => el.matches(':disabled')", handle)

                # Determine accessible role
                if aria_role:
                    role = aria_role
                elif tag_name == "button" or (tag_name == "input" and input_type in ("button", "submit", "reset")):
                    role = "button"
                elif tag_name == "a":
                    role = "link"
                elif tag_name == "select":
                    role = "combobox"
                elif tag_name == "textarea" or (tag_name == "input" and input_type in ("text", "email", "password", "number", "tel", "url", "search", "")):
                    role = "textbox"
                elif tag_name == "input" and input_type == "checkbox":
                    role = "checkbox"
                else:
                    role = tag_name

                # Determine accessible name
                name = aria_label or inner_text or placeholder or name_attr or elem_id

                # Build stable selector
                if elem_id:
                    selector = f"#{elem_id}"
                elif test_id:
                    selector = f"[data-testid='{test_id}']"
                elif name_attr:
                    selector = f"{tag_name}[name='{name_attr}']"
                else:
                    selector = f"{tag_name}:nth-of-type({idx})"

                # Control registration for AEGIS if applicable
                control_id = None
                if controls and hasattr(controls, "capture"):
                    try:
                        control_id = controls.capture(handle)
                    except Exception:
                        control_id = None

                # Current value if form element
                val = None
                if tag_name in ("input", "textarea", "select"):
                    try:
                        val = page.evaluate("el => el.value", handle)
                    except Exception:
                        val = None

                results.append(
                    ElementRef(
                        ref_id=f"elem_{idx}",
                        role=role,
                        name=name[:120],
                        type=input_type or tag_name,
                        tag=tag_name,
                        selector=selector,
                        value=val,
                        disabled=bool(is_disabled),
                        control_id=control_id,
                    )
                )
            except Exception:
                continue

        return results

    def close_context(self, task_id: str) -> None:
        """Closes the task's context, freeing memory and handles."""
        context = self._contexts.pop(task_id, None)
        self._pages.pop(task_id, None)
        self._controls.pop(task_id, None)
        if context:
            try:
                context.close()
            except Exception:
                pass

    def close_all(self) -> None:
        """Closes all active contexts and the browser instance."""
        for task_id in list(self._contexts.keys()):
            self.close_context(task_id)
        if self._browser:
            try:
                self._browser.close()
            except Exception:
                pass
            self._browser = None
        if self._playwright:
            try:
                self._playwright.stop()
            except Exception:
                pass
            self._playwright = None
            try:
                asyncio.set_event_loop(None)
            except Exception:
                pass
