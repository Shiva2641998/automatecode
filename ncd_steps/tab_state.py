"""Detect active NCD Member Detail tab and submitted step state."""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass, field
from typing import Any

from playwright.async_api import Page

logger = logging.getLogger("form_automation")

_MEMBER_ID_RE = re.compile(r"ncdmember/(\d+)", re.I)

TAB_SUBMITTED_FLAGS: dict[str, str] = {
    "patient-history-main": "isPatientHistorySubmitted",
    "hypertension-main": "isHypertensionSubmitted",
    "diabetes-main": "isDiabetesSubmitted",
    "oral-main": "isOralSubmitted",
    "breast-main": "isBreastSubmitted",
    "cervical-main": "isCervicalSubmitted",
    "copd-main": "isCopdSubmitted",
}

_READ_TAB_STATE_JS = """
(flagMap) => {
    const result = {
        currentTab: '',
        submitted: {},
        activeTabText: '',
        hasNcdmd: false,
    };

    const findNcdmd = () => {
        if (!window.angular) return null;

        const anchors = [
            document.querySelector('.nav-tabs'),
            document.querySelector('#patient-history-main'),
            document.querySelector('#hypertension-main'),
            document.querySelector('[ui-view]'),
            document.body,
        ].filter(Boolean);

        for (const anchor of anchors) {
            let scope = angular.element(anchor).scope();
            while (scope) {
                if (scope.ncdmd) return scope.ncdmd;
                scope = scope.$parent;
            }
        }

        try {
            const injector = angular.element(document.body).injector();
            if (!injector) return null;
            const $rootScope = injector.get('$rootScope');
            const walk = (scope) => {
                if (scope?.ncdmd) return scope.ncdmd;
                let child = scope?.$$childHead;
                while (child) {
                    const found = walk(child);
                    if (found) return found;
                    child = child.$$nextSibling;
                }
                return null;
            };
            return walk($rootScope);
        } catch (e) {
            return null;
        }
    };

    const tabIds = Object.keys(flagMap);
    for (const tabId of tabIds) {
        const pane = document.getElementById(tabId);
        if (!pane) continue;
        const style = window.getComputedStyle(pane);
        const visible =
            pane.classList.contains('active') &&
            style.display !== 'none' &&
            style.visibility !== 'hidden';
        if (visible) {
            result.currentTab = tabId;
            break;
        }
    }

    document.querySelectorAll('.nav-tabs li').forEach((li) => {
        if (!li.classList.contains('active')) return;
        const link = li.querySelector('a.nav-link');
        if (!link) return;
        result.activeTabText = (link.textContent || '').trim();
        const href = link.getAttribute('href') || '';
        if (href.startsWith('#')) {
            result.currentTab = href.slice(1);
        }
    });

    const ncdmd = findNcdmd();
    if (ncdmd) {
        result.hasNcdmd = true;
        if (ncdmd.currentTab) {
            result.currentTab = ncdmd.currentTab;
        }
        for (const [tabId, flagName] of Object.entries(flagMap)) {
            result.submitted[tabId] = !!ncdmd[flagName];
        }
    } else {
        for (const tabId of tabIds) {
            result.submitted[tabId] = false;
        }
    }

    return result;
}
"""


@dataclass
class TabState:
    current_tab_id: str = ""
    active_tab_text: str = ""
    submitted: dict[str, bool] = field(default_factory=dict)
    has_ncdmd: bool = False


def member_detail_key(url: str) -> str:
    """Extract a stable member id from a Member Detail URL."""
    match = _MEMBER_ID_RE.search(url or "")
    return match.group(1) if match else ""


async def is_member_detail_page(page: Page) -> bool:
    """Return True when the page shows NCD Member Detail (tabs or ncdmember URL)."""
    try:
        if _MEMBER_ID_RE.search(page.url or ""):
            return True
        tab = page.locator(".nav-tabs a.nav-link").filter(has_text="Personal History").first
        return await tab.is_visible(timeout=500)
    except Exception:
        return False


async def read_tab_state(
    page: Page,
    timeout_seconds: int = 10,
    *,
    fast: bool = False,
) -> TabState:
    """Read the active tab and which steps are already saved."""
    if page.is_closed():
        return TabState()

    if not await is_member_detail_page(page):
        return TabState()

    poll_limit = 4 if fast else timeout_seconds * 2
    last_state = TabState()
    for _ in range(poll_limit):
        raw: dict[str, Any] = await page.evaluate(_READ_TAB_STATE_JS, TAB_SUBMITTED_FLAGS)
        last_state = TabState(
            current_tab_id=str(raw.get("currentTab") or ""),
            active_tab_text=str(raw.get("activeTabText") or ""),
            submitted={str(k): bool(v) for k, v in (raw.get("submitted") or {}).items()},
            has_ncdmd=bool(raw.get("hasNcdmd")),
        )
        if last_state.current_tab_id:
            return last_state
        await asyncio.sleep(0.5)

    logger.warning("Tab state incomplete — currentTab=%r hasNcdmd=%s", last_state.current_tab_id, last_state.has_ncdmd)
    return last_state


async def auto_detect_tab_state(page: Page, settle_seconds: float | None = None) -> TabState:
    """
    Detect the active Member Detail tab automatically (no terminal prompt).

    Waits briefly so the operator can switch tabs before automation begins.
    """
    from config import NCD_START_TAB_DELAY

    delay = NCD_START_TAB_DELAY if settle_seconds is None else settle_seconds
    await page.bring_to_front()

    if delay > 0:
        print(f"\nAuto-detecting start tab in {delay:g}s — switch tabs now if needed...")
        await asyncio.sleep(delay)
    else:
        print("\nAuto-detecting start tab...")

    for _ in range(30):
        state = await read_tab_state(page)
        if state.current_tab_id or state.active_tab_text:
            label = state.active_tab_text or state.current_tab_id
            print(f"  Detected start tab: {label}")
            logger.info(
                "Start tab auto-detected — tab=%s text=%r submitted=%s",
                state.current_tab_id,
                state.active_tab_text,
                state.submitted,
            )
            return state
        await asyncio.sleep(0.5)

    raise ValueError("Could not detect the active tab on Member Detail screen")


def _step_index_for_tab(steps: list[dict[str, Any]], tab_id: str) -> int | None:
    for index, step in enumerate(steps):
        if step.get("tab_id") == tab_id:
            return index
    return None


def _step_index_for_tab_text(steps: list[dict[str, Any]], tab_text: str) -> int | None:
    normalized = tab_text.strip().lower()
    if not normalized:
        return None
    for index, step in enumerate(steps):
        if str(step.get("tab_text", step.get("name", ""))).strip().lower() == normalized:
            return index
    return None


def _is_step_submitted(step: dict[str, Any], state: TabState) -> bool:
    tab_id = step.get("tab_id", "")
    if not tab_id:
        return False
    return state.submitted.get(tab_id, False)


def _first_incomplete_index(steps: list[dict[str, Any]], state: TabState, start: int = 0) -> int | None:
    for index in range(start, len(steps)):
        if not _is_step_submitted(steps[index], state):
            return index
    return None


def resolve_workflow_start(steps: list[dict[str, Any]], state: TabState) -> tuple[int, str]:
    """Choose which step index to start from based on the operator's active tab."""
    if not steps:
        return 0, "No steps configured"

    start_index: int | None = None
    reason = "Starting from Step 1"

    if state.current_tab_id:
        start_index = _step_index_for_tab(steps, state.current_tab_id)
        if start_index is not None:
            reason = f"User is on tab '{state.current_tab_id}'"
        else:
            logger.warning("Active tab id %r is not a configured automation step", state.current_tab_id)

    if start_index is None and state.active_tab_text:
        start_index = _step_index_for_tab_text(steps, state.active_tab_text)
        if start_index is not None:
            reason = f"User is on tab '{state.active_tab_text}'"

    if start_index is None and any(state.submitted.values()):
        incomplete = _first_incomplete_index(steps, state, start=0)
        if incomplete is not None:
            start_index = incomplete
            step_name = steps[incomplete].get("name", f"Step {incomplete + 1}")
            reason = f"Resuming at first incomplete step ({step_name})"

    if start_index is None:
        start_index = 0
        reason = "Defaulting to Step 1 (Personal History)"

    if _is_step_submitted(steps[start_index], state):
        next_incomplete = _first_incomplete_index(steps, state, start=start_index + 1)
        if next_incomplete is not None:
            step_name = steps[next_incomplete].get("name", f"Step {next_incomplete + 1}")
            reason = (
                f"Tab '{steps[start_index].get('name')}' already saved — "
                f"continuing at {step_name}"
            )
            start_index = next_incomplete
        else:
            return len(steps), "All configured steps are already saved"

    return start_index, reason


def format_workflow_plan(
    steps: list[dict[str, Any]],
    state: TabState,
    start_index: int,
    reason: str,
    patient_gender: str = "",
) -> str:
    """Build a human-readable summary of skipped vs planned steps."""
    lines: list[str] = []

    if patient_gender in ("male", "female"):
        lines.append(f"Patient gender: {patient_gender.title()}")

    if state.active_tab_text or state.current_tab_id:
        label = state.active_tab_text or state.current_tab_id
        lines.append(f"Active tab: {label}")

    completed = [
        step.get("name", step.get("tab_id", "?"))
        for step in steps
        if _is_step_submitted(step, state)
    ]
    if completed:
        lines.append(f"Already completed: {', '.join(completed)}")

    if start_index >= len(steps):
        lines.append("All steps are already saved — nothing to automate.")
        return "\n".join(lines)

    skipped = [steps[i].get("name", f"Step {i + 1}") for i in range(0, start_index)]
    if skipped:
        lines.append(f"Skipping: {', '.join(skipped)}")

    if patient_gender == "male":
        female_steps = [
            step.get("name", "?")
            for step in steps[start_index:]
            if step.get("female_only")
        ]
        if female_steps:
            lines.append(f"Female-only (will skip): {', '.join(female_steps)}")

    start_name = steps[start_index].get("name", f"Step {start_index + 1}")
    lines.append(reason)
    lines.append(
        f"Starting automation at Step {steps[start_index].get('step', start_index + 1)}: {start_name}"
    )
    return "\n".join(lines)
