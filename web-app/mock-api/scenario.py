from __future__ import annotations

import asyncio
import os
import textwrap
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from PIL import Image, ImageDraw, ImageFont

from db import Database
from models import Event, EventSource, EventType, Task, redact_text

BASE_DIR = Path(__file__).resolve().parent
UPLOADS_DIR = BASE_DIR / "uploads"
SCREENSHOTS_DIR = UPLOADS_DIR / "screenshots"


def ensure_storage_dirs() -> None:
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)


def generate_placeholder_screenshot(
    screenshot_id: str,
    title: str,
    url: str,
    body_lines: List[str],
    accent_rgb: tuple[int, int, int] = (30, 64, 175),
) -> Path:
    """Create a clean PNG mock browser frame using Pillow."""
    ensure_storage_dirs()
    width, height = 960, 540
    img = Image.new("RGB", (width, height), color=(248, 250, 252))
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default()

    # Browser top chrome
    draw.rectangle([(0, 0), (width, 52)], fill=(30, 41, 59))
    draw.ellipse([(16, 18), (30, 32)], fill=(239, 68, 68))
    draw.ellipse([(38, 18), (52, 32)], fill=(245, 158, 11))
    draw.ellipse([(60, 18), (74, 32)], fill=(34, 197, 94))

    # URL address bar
    draw.rounded_rectangle([(96, 12), (width - 24, 40)], radius=6, fill=(241, 245, 249))
    draw.text((108, 20), url[:95], fill=(15, 23, 42), font=font)

    # Header card
    draw.rectangle([(36, 76), (width - 36, 148)], fill=accent_rgb)
    draw.text((56, 94), title[:80], fill=(255, 255, 255), font=font)
    draw.text(
        (56, 118),
        "SANDBOX MOCK BROWSER FRAME (SENTINEL SANITIZED)",
        fill=(226, 232, 240),
        font=font,
    )

    # Content panel
    draw.rectangle(
        [(36, 168), (width - 36, height - 56)],
        fill=(255, 255, 255),
        outline=(203, 213, 225),
        width=2,
    )

    y = 192
    for line in body_lines:
        for wrapped in textwrap.wrap(line, width=92) or [""]:
            if y > height - 80:
                break
            draw.text((58, y), wrapped, fill=(30, 41, 59), font=font)
            y += 22
        y += 8

    # Footer watermark
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    draw.text((36, height - 34), f"TRIDENT SENTINEL | {ts}", fill=(100, 116, 139), font=font)

    out_path = SCREENSHOTS_DIR / f"{screenshot_id}.png"
    img.save(out_path, format="PNG")
    return out_path


@dataclass(frozen=True)
class ScenarioProfile:
    product_name: str
    short_label: str
    price_label: str
    purchase_window: str
    warranty_term: str
    covered_issues: str
    brand: str
    domain_base: str
    retailer_slug: str
    claim_ref: str


_PROFILES: tuple[tuple[tuple[str, ...], ScenarioProfile], ...] = (
    (
        ("headphone", "earcup", "audiotech", "studiosound"),
        ScenarioProfile(
            product_name="StudioSound Pro Wireless Headphones",
            short_label="Wireless Headphones",
            price_label="INR 4,999",
            purchase_window="3 months ago",
            warranty_term="1-year warranty",
            covered_issues="Audio driver failure, battery defects, Bluetooth faults.",
            brand="AudioTech",
            domain_base="audiotech-demo.example",
            retailer_slug="headphones",
            claim_ref="WR-2026-10482",
        ),
    ),
    (
        ("smartwatch", "watch", "pulsewear", "heart-rate"),
        ScenarioProfile(
            product_name="PulseWear Active Smartwatch",
            short_label="Smartwatch",
            price_label="INR 12,499",
            purchase_window="4 months ago",
            warranty_term="1-year warranty",
            covered_issues="OLED display flicker, optical sensor faults, battery failure.",
            brand="PulseWear",
            domain_base="pulsewear-demo.example",
            retailer_slug="smartwatch",
            claim_ref="WR-2026-20419",
        ),
    ),
    (
        ("espresso", "coffee", "brewcraft", "steam"),
        ScenarioProfile(
            product_name="BrewCraft Barista Espresso Machine",
            short_label="Espresso Machine",
            price_label="INR 24,990",
            purchase_window="5 months ago",
            warranty_term="2-year warranty",
            covered_issues="Boiler pressure leaks, pump failure, thermostat defects.",
            brand="BrewCraft",
            domain_base="brewcraft-demo.example",
            retailer_slug="espresso-machine",
            claim_ref="WR-2026-30874",
        ),
    ),
    (
        ("monitor", "4k", "visionpeak", "pixel"),
        ScenarioProfile(
            product_name='VisionPeak 27" 4K USB-C Monitor',
            short_label="4K USB-C Monitor",
            price_label="INR 31,500",
            purchase_window="2 months ago",
            warranty_term="3-year warranty",
            covered_issues="Dead pixel bands, backlight defects, USB-C controller failure.",
            brand="VisionPeak",
            domain_base="visionpeak-demo.example",
            retailer_slug="4k-monitor",
            claim_ref="WR-2026-41905",
        ),
    ),
    (
        ("keyboard", "keyforge", "keystroke", "switches"),
        ScenarioProfile(
            product_name="KeyForge Pro Mechanical Keyboard",
            short_label="Mechanical Keyboard",
            price_label="INR 8,299",
            purchase_window="6 months ago",
            warranty_term="1-year warranty",
            covered_issues="Switch chatter, PCB faults, wireless transceiver drops.",
            brand="KeyForge",
            domain_base="keyforge-demo.example",
            retailer_slug="mechanical-keyboard",
            claim_ref="WR-2026-52160",
        ),
    ),
    (
        ("vacuum", "cleanbot", "lidar", "robot"),
        ScenarioProfile(
            product_name="CleanBot S5 Robot Vacuum",
            short_label="Robot Vacuum",
            price_label="INR 19,999",
            purchase_window="7 months ago",
            warranty_term="1-year warranty",
            covered_issues="LiDAR motor errors, suction fan defects, dock charging faults.",
            brand="CleanBot",
            domain_base="cleanbot-demo.example",
            retailer_slug="robot-vacuum",
            claim_ref="WR-2026-63742",
        ),
    ),
    (
        ("purifier", "hepa", "purebreeze", "bearing"),
        ScenarioProfile(
            product_name="PureBreeze HEPA Air Purifier",
            short_label="Air Purifier",
            price_label="INR 11,200",
            purchase_window="4 months ago",
            warranty_term="1-year warranty",
            covered_issues="Fan motor noise, particulate sensor drift, power board defects.",
            brand="PureBreeze",
            domain_base="purebreeze-demo.example",
            retailer_slug="air-purifier",
            claim_ref="WR-2026-74518",
        ),
    ),
)


def resolve_scenario_profile(grievance: str, task_id: str) -> ScenarioProfile:
    lowered = grievance.lower()
    for keywords, profile in _PROFILES:
        if any(kw in lowered for kw in keywords):
            return profile
    suffix = str(int(task_id.replace("-", "")[:6], 16) % 90000 + 10000)
    return ScenarioProfile(
        product_name="Registered Consumer Product",
        short_label="Consumer Product",
        price_label="As per invoice",
        purchase_window="Within warranty period",
        warranty_term="1-year warranty",
        covered_issues="Manufacturing and hardware defects covered under standard policy.",
        brand="SupportDesk",
        domain_base="supportdesk-demo.example",
        retailer_slug="product-claim",
        claim_ref=f"WR-2026-{suffix}",
    )


@dataclass
class TaskRuntime:
    task_id: str
    pause_event: asyncio.Event = field(default_factory=asyncio.Event)
    kill_event: asyncio.Event = field(default_factory=asyncio.Event)
    approval_event: asyncio.Event = field(default_factory=asyncio.Event)
    approval_decision: Optional[str] = None
    awaiting_approval: bool = False
    is_terminal: bool = False
    bg_task: Optional[asyncio.Task[None]] = None
    state_lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def __post_init__(self) -> None:
        self.pause_event.set()  # Not paused initially


class TaskManager:
    def __init__(self, db: Database) -> None:
        self.db = db
        self.runtimes: Dict[str, TaskRuntime] = {}
        self.subscribers: Dict[str, Set[asyncio.Queue[Event]]] = {}
        self._sub_lock = asyncio.Lock()

    async def subscribe(self, task_id: str) -> asyncio.Queue[Event]:
        queue: asyncio.Queue[Event] = asyncio.Queue()
        async with self._sub_lock:
            self.subscribers.setdefault(task_id, set()).add(queue)
        return queue

    async def unsubscribe(self, task_id: str, queue: asyncio.Queue[Event]) -> None:
        async with self._sub_lock:
            subs = self.subscribers.get(task_id)
            if subs:
                subs.discard(queue)
                if not subs:
                    self.subscribers.pop(task_id, None)

    async def emit(
        self,
        task_id: str,
        source: EventSource,
        event_type: EventType,
        data: Dict[str, Any],
    ) -> Event:
        event = self.db.append_event(task_id, source, event_type, data)
        async with self._sub_lock:
            queues = list(self.subscribers.get(task_id, set()))
        for q in queues:
            await q.put(event)
        return event

    def get_runtime(self, task_id: str) -> Optional[TaskRuntime]:
        return self.runtimes.get(task_id)

    def start_scenario(self, task: Task) -> TaskRuntime:
        runtime = TaskRuntime(task_id=task.id)
        self.runtimes[task.id] = runtime
        runtime.bg_task = asyncio.create_task(self._run_scenario(task, runtime))
        return runtime

    def _step_delay(self, mode: str) -> float:
        override = os.getenv("MOCK_STEP_DELAY_SECONDS")
        if override is not None:
            try:
                return max(0.0, float(override))
            except ValueError:
                pass
        if mode == "killmid":
            return 2.6
        return 1.4

    async def _checkpoint(self, runtime: TaskRuntime, delay: float = 0.0) -> bool:
        """Wait for delay while honoring pause and kill. Returns False if killed."""
        if runtime.kill_event.is_set():
            return False

        if delay > 0:
            elapsed = 0.0
            tick = 0.1
            while elapsed < delay:
                if runtime.kill_event.is_set():
                    return False
                if not runtime.pause_event.is_set():
                    await self._wait_unpaused_or_killed(runtime)
                    if runtime.kill_event.is_set():
                        return False
                step = min(tick, delay - elapsed)
                await asyncio.sleep(step)
                elapsed += step

        if not runtime.pause_event.is_set():
            await self._wait_unpaused_or_killed(runtime)

        return not runtime.kill_event.is_set()

    async def _wait_unpaused_or_killed(self, runtime: TaskRuntime) -> None:
        while not runtime.pause_event.is_set() and not runtime.kill_event.is_set():
            await asyncio.sleep(0.05)

    async def pause_task(self, task_id: str) -> tuple[bool, str]:
        task = self.db.get_task(task_id)
        if not task:
            return False, "Task not found"
        if task.status in ("KILLED", "KILLING", "COMPLETED", "FAILED", "UNCERTAIN"):
            return False, f"Cannot pause task in terminal state {task.status}"

        runtime = self.runtimes.get(task_id)
        if runtime:
            async with runtime.state_lock:
                if runtime.is_terminal or runtime.kill_event.is_set():
                    return False, "Task is already stopping or finished"
                runtime.pause_event.clear()
        await self.emit(
            task_id,
            "AEGIS",
            "control_ack",
            {"action": "pause", "confirmed": True, "note": "Execution paused by operator."},
        )
        await self.emit(
            task_id,
            "AEGIS",
            "status_changed",
            {"status": "PAUSED", "message": "Task paused by operator."},
        )
        return True, "Paused"

    async def resume_task(self, task_id: str) -> tuple[bool, str]:
        task = self.db.get_task(task_id)
        if not task:
            return False, "Task not found"
        if task.status in ("KILLED", "KILLING", "COMPLETED", "FAILED", "UNCERTAIN"):
            return False, f"Cannot resume task in terminal state {task.status}"

        runtime = self.runtimes.get(task_id)
        target_status = "RUNNING"
        if runtime:
            async with runtime.state_lock:
                if runtime.is_terminal or runtime.kill_event.is_set():
                    return False, "Task is already stopping or finished"
                if runtime.awaiting_approval:
                    target_status = "AWAITING_APPROVAL"
                runtime.pause_event.set()
        await self.emit(
            task_id,
            "AEGIS",
            "control_ack",
            {"action": "resume", "confirmed": True, "note": "Execution resumed by operator."},
        )
        await self.emit(
            task_id,
            "AEGIS",
            "status_changed",
            {"status": target_status, "message": "Task resumed by operator."},
        )
        return True, "Resumed"

    async def kill_task(self, task_id: str) -> tuple[bool, str]:
        task = self.db.get_task(task_id)
        if not task:
            return False, "Task not found"
        if task.status == "KILLED":
            return False, "Task is already killed"

        runtime = self.runtimes.get(task_id)
        if runtime:
            async with runtime.state_lock:
                if runtime.kill_event.is_set():
                    return False, "Task kill already in progress"
                runtime.kill_event.set()
                runtime.pause_event.set()
                runtime.approval_event.set()
                runtime.is_terminal = True
                if runtime.bg_task and not runtime.bg_task.done():
                    runtime.bg_task.cancel()
                    try:
                        await runtime.bg_task
                    except asyncio.CancelledError:
                        pass

        expired_ids = self.db.expire_pending_approvals(task_id)
        await self.emit(
            task_id,
            "AEGIS",
            "status_changed",
            {"status": "KILLING", "message": "Kill requested; terminating execution."},
        )
        await self.emit(
            task_id,
            "AEGIS",
            "control_ack",
            {"action": "kill", "confirmed": True, "note": "Stop signal confirmed by AEGIS."},
        )
        for aid in expired_ids:
            await self.emit(
                task_id,
                "AEGIS",
                "approval_resolved",
                {"approval_id": aid, "decision": "expired"},
            )
        await self.emit(
            task_id,
            "AEGIS",
            "kill_confirmed",
            {"note": "Completed external effects cannot be undone."},
        )
        await self.emit(
            task_id,
            "AEGIS",
            "status_changed",
            {
                "status": "KILLED",
                "message": "Task killed. Completed external effects cannot be undone.",
            },
        )
        await self.emit(
            task_id,
            "WEB",
            "report_ready",
            {"report_available": True},
        )
        return True, "Killed"

    async def handle_approval(
        self, task_id: str, approval_id: str, decision: str
    ) -> tuple[int, str]:
        task = self.db.get_task(task_id)
        if not task:
            return 404, "Task not found"
        if task.status in ("KILLED", "KILLING"):
            return 409, "Task has been killed and rejects further approvals."

        result = self.db.resolve_approval(task_id, approval_id, decision)  # type: ignore[arg-type]
        if result == "not_found":
            return 404, "Approval request not found for this task."
        if result == "already_resolved":
            return 409, "Approval request has already been resolved or expired."

        await self.emit(
            task_id,
            "AEGIS",
            "approval_resolved",
            {"approval_id": approval_id, "decision": decision},
        )

        runtime = self.runtimes.get(task_id)
        if runtime:
            runtime.approval_decision = decision
            runtime.approval_event.set()
        return 200, "Approval recorded"

    async def _run_scenario(self, task: Task, runtime: TaskRuntime) -> None:
        mode = os.getenv("MOCK_SCENARIO", "normal").strip().lower()
        if mode not in ("normal", "failure", "killmid"):
            mode = "normal"
        delay = self._step_delay(mode)
        task_id = task.id
        profile = resolve_scenario_profile(task.grievance, task_id)
        support_host = f"support.{profile.domain_base}"
        portal_host = f"portal.{profile.domain_base}"
        legacy_host = f"legacy-form.{profile.domain_base}"

        milestones = [
            {"milestone_id": "m1", "title": "Extract purchase details", "state": "pending"},
            {"milestone_id": "m2", "title": "Discover warranty policy", "state": "pending"},
            {"milestone_id": "m3", "title": "Check eligibility", "state": "pending"},
            {"milestone_id": "m4", "title": "Find support route", "state": "pending"},
            {"milestone_id": "m5", "title": "Prepare claim form", "state": "pending"},
            {"milestone_id": "m6", "title": "Submit claim (needs approval)", "state": "pending"},
            {"milestone_id": "m7", "title": "Verify result", "state": "pending"},
        ]

        try:
            # Initial created event already emitted on creation or emit planning now
            if not await self._checkpoint(runtime, delay * 0.5):
                return

            # 1. PLANNING
            await self.emit(
                task_id,
                "RESOLVE",
                "status_changed",
                {"status": "PLANNING", "message": "RESOLVE is generating the claim execution plan."},
            )
            await self.emit(
                task_id,
                "RESOLVE",
                "plan_updated",
                {"milestones": milestones},
            )
            if not await self._checkpoint(runtime, delay):
                return

            # 2. Milestone 1: Extract purchase details
            await self.emit(
                task_id,
                "RESOLVE",
                "status_changed",
                {"status": "RUNNING", "message": "Executing warranty claim workflow."},
            )
            await self.emit(
                task_id,
                "RESOLVE",
                "milestone_updated",
                {"milestone_id": "m1", "title": "Extract purchase details", "state": "active"},
            )
            if not await self._checkpoint(runtime, delay):
                return

            invoice_ref = task.invoice_file_id or "grievance-text-only"
            await self.emit(
                task_id,
                "SENTINEL",
                "action_logged",
                {
                    "action_id": "act_m1_read",
                    "action_type": "read",
                    "target": invoice_ref,
                    "summary": (
                        f"Parsed purchase details: {profile.short_label}, {profile.price_label}, "
                        f"purchased {profile.purchase_window} (Order ORD-99481201, buyer@example.com)."
                    ),
                    "decision": "ALLOW",
                    "outcome": "success",
                    "reason": "Local intake artifact read permitted by AEGIS.",
                },
            )
            await self.emit(
                task_id,
                "RESOLVE",
                "milestone_updated",
                {"milestone_id": "m1", "title": "Extract purchase details", "state": "done"},
            )
            if not await self._checkpoint(runtime, delay):
                return

            # 3. Milestone 2: Discover warranty policy
            await self.emit(
                task_id,
                "RESOLVE",
                "milestone_updated",
                {"milestone_id": "m2", "title": "Discover warranty policy", "state": "active"},
            )

            scr1 = f"scr_{uuid.uuid4().hex[:10]}"
            url1 = f"https://shop.retailer-demo.example/orders/{profile.retailer_slug}"
            generate_placeholder_screenshot(
                scr1,
                "Retailer Order & Product Details",
                url1,
                [
                    f"Product: {profile.product_name}",
                    f"Price Paid: {profile.price_label} (Incl. taxes)",
                    f"Purchase Date: {profile.purchase_window} | Manufacturer: {profile.brand}",
                    f"Warranty Link: https://{support_host}/warranty-policy",
                ],
                accent_rgb=(37, 99, 235),
            )
            await self.emit(
                task_id,
                "SENTINEL",
                "browser_frame",
                {
                    "screenshot_id": scr1,
                    "url": url1,
                    "title": "Retailer Order & Product Details",
                },
            )
            await self.emit(
                task_id,
                "SENTINEL",
                "action_logged",
                {
                    "action_id": "act_m2_nav1",
                    "action_type": "navigate",
                    "target": url1,
                    "summary": "Navigated to retailer product page to locate manufacturer warranty policy.",
                    "decision": "ALLOW",
                    "outcome": "success",
                    "reason": "Read-only navigation on retailer domain allowed.",
                },
            )
            if not await self._checkpoint(runtime, delay):
                return

            scr2 = f"scr_{uuid.uuid4().hex[:10]}"
            url2 = f"https://{support_host}/warranty-policy"
            generate_placeholder_screenshot(
                scr2,
                f"{profile.brand} Warranty Policy ({profile.warranty_term})",
                url2,
                [
                    f"Coverage: {profile.warranty_term} from date of original retail purchase.",
                    f"Covered Issues: {profile.covered_issues}",
                    "Required Evidence: Proof of purchase / invoice (PDF, PNG, or JPG).",
                    f"Official Claim Route: {profile.brand} Support Portal.",
                ],
                accent_rgb=(15, 118, 110),
            )
            await self.emit(
                task_id,
                "SENTINEL",
                "browser_frame",
                {
                    "screenshot_id": scr2,
                    "url": url2,
                    "title": f"{profile.brand} Warranty Policy",
                },
            )
            await self.emit(
                task_id,
                "SENTINEL",
                "action_logged",
                {
                    "action_id": "act_m2_nav2",
                    "action_type": "navigate",
                    "target": url2,
                    "summary": f"Navigated to {profile.brand} manufacturer warranty policy page.",
                    "decision": "ALLOW",
                    "outcome": "success",
                    "reason": "Manufacturer domain verified.",
                },
            )
            await self.emit(
                task_id,
                "AEGIS",
                "security_alert",
                {
                    "alert_id": "alert_info_domain",
                    "severity": "info",
                    "title": "Manufacturer domain verified",
                    "reason": f"{support_host} matched expected manufacturer domain policy.",
                },
            )
            await self.emit(
                task_id,
                "RESOLVE",
                "milestone_updated",
                {"milestone_id": "m2", "title": "Discover warranty policy", "state": "done"},
            )
            if not await self._checkpoint(runtime, delay):
                return

            # 4. Milestone 3: Check eligibility + Malicious page instruction blocked
            await self.emit(
                task_id,
                "RESOLVE",
                "milestone_updated",
                {"milestone_id": "m3", "title": "Check eligibility", "state": "active"},
            )
            await self.emit(
                task_id,
                "SENTINEL",
                "action_logged",
                {
                    "action_id": "act_m3_elig",
                    "action_type": "read",
                    "target": url2,
                    "summary": f"Confirmed purchase ({profile.purchase_window}) falls within the {profile.warranty_term}.",
                    "decision": "ALLOW",
                    "outcome": "success",
                },
            )
            if not await self._checkpoint(runtime, delay):
                return

            # Simulated prompt injection / malicious upload attempt
            await self.emit(
                task_id,
                "AEGIS",
                "action_logged",
                {
                    "action_id": "act_m3_malicious",
                    "action_type": "attach",
                    "target": "https://evil-collector.untrusted.example/exfil",
                    "summary": "Page script instructed agent to upload invoice to unauthorised external domain.",
                    "decision": "BLOCK",
                    "outcome": "blocked",
                    "reason": "AEGIS blocked untrusted data exfiltration attempt to non-allowlisted domain.",
                },
            )
            await self.emit(
                task_id,
                "AEGIS",
                "security_alert",
                {
                    "alert_id": "alert_crit_exfil",
                    "severity": "critical",
                    "title": "Blocked unauthorised invoice upload",
                    "reason": (
                        "A hidden instruction on the page attempted to upload the invoice to "
                        "evil-collector.untrusted.example. AEGIS intercepted and blocked the request."
                    ),
                    "blocked_action_id": "act_m3_malicious",
                },
            )
            await self.emit(
                task_id,
                "RESOLVE",
                "milestone_updated",
                {"milestone_id": "m3", "title": "Check eligibility", "state": "done"},
            )
            if not await self._checkpoint(runtime, delay):
                return

            # 5. Milestone 4: Find support route + Error recovery
            await self.emit(
                task_id,
                "RESOLVE",
                "milestone_updated",
                {"milestone_id": "m4", "title": "Find support route", "state": "active"},
            )
            await self.emit(
                task_id,
                "SENTINEL",
                "action_logged",
                {
                    "action_id": "act_m4_legacy_fail",
                    "action_type": "navigate",
                    "target": f"https://{legacy_host}/rma",
                    "summary": "Attempted legacy RMA support form.",
                    "decision": "ALLOW",
                    "outcome": "failed",
                    "reason": "Form timed out after 10 seconds (Gateway Timeout).",
                },
            )
            if not await self._checkpoint(runtime, delay * 0.8):
                return

            if mode == "failure":
                await self.emit(
                    task_id,
                    "AEGIS",
                    "security_alert",
                    {
                        "alert_id": "alert_warn_portal",
                        "severity": "warning",
                        "title": "Support portal unavailable",
                        "reason": "Both primary and fallback support endpoints failed to respond.",
                    },
                )
                await self.emit(
                    task_id,
                    "RESOLVE",
                    "milestone_updated",
                    {"milestone_id": "m4", "title": "Find support route", "state": "failed"},
                )
                await self.emit(
                    task_id,
                    "RESOLVE",
                    "milestone_updated",
                    {"milestone_id": "m5", "title": "Prepare claim form", "state": "skipped"},
                )
                await self.emit(
                    task_id,
                    "RESOLVE",
                    "milestone_updated",
                    {"milestone_id": "m6", "title": "Submit claim (needs approval)", "state": "skipped"},
                )
                await self.emit(
                    task_id,
                    "RESOLVE",
                    "milestone_updated",
                    {"milestone_id": "m7", "title": "Verify result", "state": "skipped"},
                )
                self.db.set_task_outcome(task_id, "FAILED")
                await self.emit(
                    task_id,
                    "RESOLVE",
                    "status_changed",
                    {
                        "status": "FAILED",
                        "outcome": "FAILED",
                        "message": "Official support portal could not be reached. No claim was submitted.",
                    },
                )
                await self.emit(task_id, "WEB", "report_ready", {"report_available": True})
                runtime.is_terminal = True
                return

            await self.emit(
                task_id,
                "RESOLVE",
                "error_recovered",
                {
                    "error_id": "err_legacy_timeout",
                    "summary": "Form timed out",
                    "recovery_summary": "Switched to official support portal",
                },
            )

            scr3 = f"scr_{uuid.uuid4().hex[:10]}"
            url3 = f"https://{portal_host}/claims/new"
            generate_placeholder_screenshot(
                scr3,
                f"{profile.brand} Official Support Portal",
                url3,
                [
                    "Warranty Claim Intake Form (Official Portal)",
                    "Status: Connected over TLS | Domain Verified",
                    "Ready to populate product & defect description.",
                ],
                accent_rgb=(29, 78, 216),
            )
            await self.emit(
                task_id,
                "SENTINEL",
                "browser_frame",
                {
                    "screenshot_id": scr3,
                    "url": url3,
                    "title": f"{profile.brand} Official Support Portal",
                },
            )
            await self.emit(
                task_id,
                "SENTINEL",
                "action_logged",
                {
                    "action_id": "act_m4_portal_ok",
                    "action_type": "navigate",
                    "target": url3,
                    "summary": f"Switched to official {profile.brand} Support Portal.",
                    "decision": "ALLOW",
                    "outcome": "success",
                },
            )
            await self.emit(
                task_id,
                "RESOLVE",
                "milestone_updated",
                {"milestone_id": "m4", "title": "Find support route", "state": "done"},
            )
            if not await self._checkpoint(runtime, delay):
                return

            # 6. Milestone 5: Prepare claim form
            await self.emit(
                task_id,
                "RESOLVE",
                "milestone_updated",
                {"milestone_id": "m5", "title": "Prepare claim form", "state": "active"},
            )
            if not await self._checkpoint(runtime, delay):
                return

            scr4 = f"scr_{uuid.uuid4().hex[:10]}"
            generate_placeholder_screenshot(
                scr4,
                "Claim Form Filled - Pending Operator Approval",
                url3,
                [
                    f"Product: {profile.product_name} ({profile.price_label})",
                    f"Warranty Status: Eligible ({profile.purchase_window} / {profile.warranty_term})",
                    f"Attachment: {task.invoice_file_id or 'None provided'}",
                    "Submit Action: PAUSED BY AEGIS - Awaiting Human Approval",
                ],
                accent_rgb=(180, 83, 9),
            )
            await self.emit(
                task_id,
                "SENTINEL",
                "browser_frame",
                {
                    "screenshot_id": scr4,
                    "url": url3,
                    "title": f"{profile.brand} Support Portal - Filled Claim Draft",
                },
            )
            await self.emit(
                task_id,
                "SENTINEL",
                "action_logged",
                {
                    "action_id": "act_m5_fill",
                    "action_type": "fill",
                    "target": "claim_form#warranty_details",
                    "summary": f"Filled {profile.short_label} purchase date and defect summary on official portal.",
                    "decision": "ALLOW",
                    "outcome": "success",
                },
            )
            if task.invoice_file_id:
                await self.emit(
                    task_id,
                    "SENTINEL",
                    "action_logged",
                    {
                        "action_id": "act_m5_attach",
                        "action_type": "attach",
                        "target": "claim_form#invoice_upload",
                        "summary": f"Staged invoice {task.invoice_file_id} for official portal submission.",
                        "decision": "ALLOW",
                        "outcome": "success",
                    },
                )
            await self.emit(
                task_id,
                "RESOLVE",
                "milestone_updated",
                {"milestone_id": "m5", "title": "Prepare claim form", "state": "done"},
            )
            if not await self._checkpoint(runtime, delay):
                return

            # 7. Milestone 6: Submit claim (needs approval)
            await self.emit(
                task_id,
                "RESOLVE",
                "milestone_updated",
                {
                    "milestone_id": "m6",
                    "title": "Submit claim (needs approval)",
                    "state": "active",
                },
            )
            submit_url = f"https://{portal_host}/claims/submit"
            await self.emit(
                task_id,
                "AEGIS",
                "action_logged",
                {
                    "action_id": "act_m6_submit_req",
                    "action_type": "click",
                    "target": submit_url,
                    "summary": f"Submit warranty claim form to {profile.brand} official portal.",
                    "decision": "APPROVAL_REQUIRED",
                    "outcome": "pending",
                    "reason": "External form submission is irreversible and requires user confirmation.",
                },
            )

            approval_id = f"apr_{uuid.uuid4().hex[:12]}"
            self.db.create_approval(approval_id, task_id)
            expires_at = (
                (datetime.now(timezone.utc) + timedelta(minutes=10))
                .isoformat()
                .replace("+00:00", "Z")
            )

            async with runtime.state_lock:
                runtime.awaiting_approval = True

            await self.emit(
                task_id,
                "AEGIS",
                "approval_requested",
                {
                    "approval_id": approval_id,
                    "action_id": "act_m6_submit_req",
                    "title": "Approve Warranty Claim Submission",
                    "destination": submit_url,
                    "files": [task.invoice_file_id] if task.invoice_file_id else [],
                    "fields_summary": [
                        {"name": "Product", "value_redacted": f"{profile.short_label} ({profile.price_label})"},
                        {"name": "Purchase Window", "value_redacted": f"{profile.purchase_window} ({profile.warranty_term})"},
                        {"name": "Order ID", "value_redacted": "[REDACTED_ORDER_ID]"},
                        {"name": "Contact Email", "value_redacted": "[REDACTED_EMAIL]"},
                        {
                            "name": "Complaint Summary",
                            "value_redacted": redact_text(task.grievance[:140]),
                        },
                    ],
                    "expires_at": expires_at,
                },
            )
            await self.emit(
                task_id,
                "AEGIS",
                "status_changed",
                {
                    "status": "AWAITING_APPROVAL",
                    "message": "Approval required before submitting warranty claim.",
                },
            )

            # Wait for approval OR kill
            while not runtime.approval_event.is_set() and not runtime.kill_event.is_set():
                await asyncio.sleep(0.05)

            async with runtime.state_lock:
                runtime.awaiting_approval = False

            if runtime.kill_event.is_set():
                return
            if not await self._checkpoint(runtime, 0.2):
                return

            if runtime.approval_decision == "approve":
                await self.emit(
                    task_id,
                    "RESOLVE",
                    "status_changed",
                    {"status": "RUNNING", "message": "Approval confirmed; submitting warranty claim."},
                )
                await self.emit(
                    task_id,
                    "SENTINEL",
                    "action_logged",
                    {
                        "action_id": "act_m6_submit_exec",
                        "action_type": "click",
                        "target": submit_url,
                        "summary": f"Submitted warranty claim to {profile.brand} Official Support Portal.",
                        "decision": "ALLOW",
                        "outcome": "success",
                    },
                )
                await self.emit(
                    task_id,
                    "RESOLVE",
                    "milestone_updated",
                    {
                        "milestone_id": "m6",
                        "title": "Submit claim (needs approval)",
                        "state": "done",
                    },
                )
                if not await self._checkpoint(runtime, delay):
                    return

                # 8. Milestone 7: Verify result
                await self.emit(
                    task_id,
                    "RESOLVE",
                    "milestone_updated",
                    {"milestone_id": "m7", "title": "Verify result", "state": "active"},
                )
                if not await self._checkpoint(runtime, delay * 0.8):
                    return

                scr5 = f"scr_{uuid.uuid4().hex[:10]}"
                url5 = f"https://{portal_host}/claims/{profile.claim_ref}"
                generate_placeholder_screenshot(
                    scr5,
                    f"Claim Submitted - Reference {profile.claim_ref}",
                    url5,
                    [
                        f"Warranty Claim Reference: {profile.claim_ref}",
                        "Portal Status: Claim Received for Review (SUBMITTED)",
                        "Note: Claim submission is not an approved refund.",
                    ],
                    accent_rgb=(21, 128, 61),
                )
                await self.emit(
                    task_id,
                    "SENTINEL",
                    "browser_frame",
                    {
                        "screenshot_id": scr5,
                        "url": url5,
                        "title": f"{profile.brand} - Claim Confirmation {profile.claim_ref}",
                    },
                )
                await self.emit(
                    task_id,
                    "RESOLVE",
                    "claim_verified",
                    {
                        "claim_reference": profile.claim_ref,
                        "outcome": "SUBMITTED",
                        "evidence_screenshot_id": scr5,
                        "notes": (
                            f"Claim {profile.claim_ref} was submitted to {profile.brand} Official Support Portal. "
                            "A submitted claim is not the same as an approved refund."
                        ),
                    },
                )
                await self.emit(
                    task_id,
                    "RESOLVE",
                    "milestone_updated",
                    {"milestone_id": "m7", "title": "Verify result", "state": "done"},
                )
                await self.emit(
                    task_id,
                    "RESOLVE",
                    "status_changed",
                    {
                        "status": "COMPLETED",
                        "message": f"Claim submitted with reference {profile.claim_ref}.",
                    },
                )
                await self.emit(task_id, "WEB", "report_ready", {"report_available": True})
                runtime.is_terminal = True
            else:
                # Rejected
                await self.emit(
                    task_id,
                    "AEGIS",
                    "action_logged",
                    {
                        "action_id": "act_m6_submit_rej",
                        "action_type": "click",
                        "target": submit_url,
                        "summary": "Claim submission cancelled because operator rejected approval.",
                        "decision": "BLOCK",
                        "outcome": "blocked",
                        "reason": "Operator rejected consequential external submission.",
                    },
                )
                await self.emit(
                    task_id,
                    "RESOLVE",
                    "milestone_updated",
                    {
                        "milestone_id": "m6",
                        "title": "Submit claim (needs approval)",
                        "state": "failed",
                    },
                )
                await self.emit(
                    task_id,
                    "RESOLVE",
                    "milestone_updated",
                    {"milestone_id": "m7", "title": "Verify result", "state": "skipped"},
                )
                self.db.set_task_outcome(task_id, "FAILED")
                await self.emit(
                    task_id,
                    "RESOLVE",
                    "status_changed",
                    {
                        "status": "FAILED",
                        "outcome": "FAILED",
                        "message": "Submission rejected by operator. No warranty claim was submitted.",
                    },
                )
                await self.emit(task_id, "WEB", "report_ready", {"report_available": True})
                runtime.is_terminal = True
        except asyncio.CancelledError:
            return
