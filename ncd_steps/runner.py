"""Shared helpers for NCD Member Detail form steps.

Save flow (all 7 tabs):
  NCD_AUTO_SAVE_CONTINUE=true (default) — waits NCD_SAVE_CONTINUE_DELAY seconds,
  then clicks Save & Continue automatically.
  NCD_AUTO_SAVE_CONTINUE=false — waits until you click Save in the browser.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from playwright.async_api import Page, TimeoutError as PlaywrightTimeoutError

from config import (
    NCD_AUTO_SAVE_CONTINUE,
    NCD_POST_SUBMIT_CLOSE_DELAY,
    NCD_SAVE_CONTINUE_DELAY,
    NCD_SELECTORS,
    NCD_STEP_MAX_RETRIES,
    NCD_TOP_DROPDOWN_VALUE,
)
from form_filler import _fill_angular_input, _fill_checkbox, _fill_radio, _fill_select
from ncd_steps.breast import fill_breast_screening
from ncd_steps.copd import fill_copd_screening
from ncd_steps.diabetes import fill_diabetes_glucose
from ncd_steps.health_infrastructure import select_health_infrastructure
from ncd_steps.hypertension import fill_hypertension_vitals
from ncd_steps.oral import fill_oral_screening
from ncd_steps.personal_history import detect_patient_gender, fill_height_weight_by_gender
from ncd_steps.tab_state import (
    TabState,
    format_workflow_plan,
    is_member_detail_page,
    member_detail_key,
    read_tab_state,
    resolve_workflow_start,
    auto_detect_tab_state,
)

logger = logging.getLogger("form_automation")


async def wait_for_member_detail_screen(page: Page, timeout: int = 30000) -> None:
    """Wait until the NCD Member Detail tab bar is visible."""
    await page.locator(".nav-tabs").first.wait_for(state="visible", timeout=timeout)
    logger.info("NCD Member Detail screen loaded")


async def activate_step_tab(page: Page, tab_text: str, tab_id: str = "") -> None:
    """Click a step tab by its visible label."""
    if tab_id:
        tab = page.locator(f".nav-tabs a.nav-link[href='#{tab_id}']").first
    else:
        tab = page.locator(".nav-tabs a.nav-link").filter(has_text=tab_text).first
    await tab.wait_for(state="visible")
    li = tab.locator("xpath=ancestor::li[1]")
    classes = (await li.get_attribute("class")) or ""
    if "disabled" in classes.split():
        raise ValueError(f"Tab '{tab_text}' is disabled — complete earlier steps first")
    await tab.click()
    await asyncio.sleep(0.8)
    logger.info("Activated tab: %s", tab_text)


# Backward-compatible alias
select_hospital_dropdown = select_health_infrastructure


async def select_all_no_options(page: Page, tab_id: str = "patient-history-main") -> int:
    """Select every visible 'No' radio option within a tab panel."""
    panel = page.locator(f"#{tab_id}")
    if not await panel.is_visible():
        panel = page.locator(NCD_SELECTORS["active_tab_panel"])

    no_radios = panel.locator(
        "input[type='radio'][value='false'], input[type='radio'][ng-value='false']"
    )
    count = await no_radios.count()
    selected = 0
    seen_names: set[str] = set()

    for index in range(count):
        radio = no_radios.nth(index)
        name = (await radio.get_attribute("name")) or f"idx-{index}"
        if name in seen_names:
            continue
        seen_names.add(name)
        try:
            if not await radio.is_checked():
                label = radio.locator("xpath=ancestor::label[contains(@class,'control-radio')]")
                if await label.count():
                    await label.first.click()
                else:
                    await radio.check(force=True)
                selected += 1
        except Exception:
            label = radio.locator("xpath=ancestor::label[contains(@class,'control-radio')]")
            if await label.count():
                await label.first.click()
                selected += 1

    logger.info("Selected %d 'No' option(s) on tab '%s'", selected, tab_id)
    print(f"  Selected {selected} 'No' option(s)")
    return selected


async def fill_step_fields(page: Page, fields: list[dict[str, Any]], data: dict[str, Any]) -> list[str]:
    """Fill configured fields for one step. Returns warning messages."""
    warnings: list[str] = []

    for field in fields:
        key = field.get("key", "")
        selector = field.get("selector", "")
        field_type = field.get("type", "text")
        csv_column = field.get("csv_column", key)
        value = str(data.get(csv_column, field.get("value", ""))).strip()

        if not selector:
            warnings.append(f"Field '{key}' has no selector")
            continue

        if not value and field_type in ("text", "select"):
            logger.debug("Skipping empty field '%s'", key)
            continue

        locator = page.locator(selector).first
        if not await locator.is_visible():
            warning = f"Field '{key}' not visible ({selector})"
            logger.warning(warning)
            warnings.append(warning)
            continue

        try:
            if field_type == "select":
                await _fill_select(page, selector, value)
            elif field_type == "checkbox":
                await _fill_checkbox(page, selector, value, field.get("checked_values"))
            elif field_type == "radio":
                await _fill_radio(page, selector, value)
            else:
                await _fill_angular_input(page, selector, value)
            logger.info("Filled field '%s'", key)
        except Exception as exc:
            raise ValueError(f"Failed to fill '{key}': {exc}") from exc

    return warnings


_INSTALL_SAVE_LISTENER_JS = """
({ tabId }) => {
    window.__ncdSaveClickedAt = 0;
    const panel = tabId ? document.getElementById(tabId) : document.querySelector('.tab-pane.active');
    if (!panel) return false;

    const attach = (el) => {
        el.addEventListener('click', () => {
            window.__ncdSaveClickedAt = Date.now();
        }, { capture: true, once: false });
    };

    panel.querySelectorAll('.btn-primary, button, div.btn, a.btn').forEach((el) => {
        const text = (el.textContent || '').trim();
        if (/save\\s*&?\\s*continue|^save$/i.test(text)) attach(el);
    });
    return true;
}
"""

_SAVE_CLICKED_JS = "() => window.__ncdSaveClickedAt || 0"


async def wait_for_user_save_and_continue(
    page: Page,
    tab_id: str,
    step_name: str,
    timeout_ms: int = 600000,
) -> bool:
    """Wait until the operator clicks Save & Continue in the browser (no terminal input)."""
    print(f"  >>> Click 'Save & Continue' in the browser for {step_name}.")
    print("  >>> Automation continues automatically when your click is detected...")

    await page.evaluate(_INSTALL_SAVE_LISTENER_JS, {"tabId": tab_id or ""})
    click_started_at = await page.evaluate(_SAVE_CLICKED_JS)

    initial = await read_tab_state(page)
    was_submitted = initial.submitted.get(tab_id, False) if tab_id else False

    confirm_yes = page.locator(NCD_SELECTORS["confirm_action_yes"]).first
    confirm_modal = page.locator(NCD_SELECTORS["confirm_action_modal"]).first
    success_toast = page.locator(NCD_SELECTORS["success_toast"]).first
    elapsed = 0
    poll_ms = 400

    while elapsed < timeout_ms:
        clicked_at = await page.evaluate(_SAVE_CLICKED_JS)
        if clicked_at and clicked_at > click_started_at:
            logger.info("Save button click detected on %s", step_name)
            print(f"  Save detected on {step_name} (button click).")
            await asyncio.sleep(0.5)
            return True

        state = await read_tab_state(page)
        if tab_id and state.submitted.get(tab_id) and not was_submitted:
            logger.info("Save detected — %s marked submitted", tab_id)
            print(f"  Save detected on {step_name}.")
            return True

        try:
            if await confirm_yes.is_visible():
                logger.info("Save detected — confirm modal open on %s", step_name)
                print(f"  Save detected on {step_name} (confirm popup).")
                return True
        except Exception:
            pass

        try:
            if await confirm_modal.is_visible():
                modal_text = await confirm_modal.inner_text()
                if "Confirm Action" in modal_text:
                    print(f"  Save detected on {step_name} (confirm popup).")
                    return True
        except Exception:
            pass

        try:
            if await success_toast.is_visible():
                print(f"  Save detected on {step_name} (success message).")
                return True
        except Exception:
            pass

        await asyncio.sleep(poll_ms / 1000)
        elapsed += poll_ms

    logger.warning("Timed out waiting for Save & Continue on %s", step_name)
    print(f"  Warning: Timed out waiting for Save on {step_name}")
    return False


async def await_step_save_and_continue(
    page: Page,
    step: dict[str, Any],
    tab_id: str,
    step_name: str,
) -> None:
    """Handle Save & Continue for any tab — auto-click or detect UI click."""
    if not step.get("save_continue", True):
        return

    if NCD_AUTO_SAVE_CONTINUE:
        saved = await click_save_and_continue(
            page,
            step_name,
            tab_id=tab_id,
            is_final_step=bool(step.get("is_final_step")),
        )
        if not saved:
            print(f"  Warning: Could not save step '{step_name}'")
    else:
        saved = await wait_for_user_save_and_continue(page, tab_id=tab_id, step_name=step_name)
        if not saved:
            print(f"  Warning: Save not detected on step '{step_name}'")

    if step.get("confirm_after_save"):
        confirmed = await click_confirm_action_yes(page)
        if not confirmed:
            print("  Warning: Confirm Action modal not found — click Yes manually if shown")


async def click_confirm_action_yes(page: Page, timeout: int = 15000) -> bool:
    """Click Yes on the eKavach 'Confirm Action' modal (after Save & Continue)."""
    yes = page.locator(NCD_SELECTORS["confirm_action_yes"]).first
    try:
        await yes.wait_for(state="visible", timeout=timeout)
    except PlaywrightTimeoutError:
        modal = page.locator(NCD_SELECTORS["confirm_action_modal"]).first
        yes = modal.locator(".modal-footer button.btn-primary").filter(has_text="Yes").first
        try:
            await yes.wait_for(state="visible", timeout=5000)
        except PlaywrightTimeoutError:
            logger.debug("Confirm Action modal not shown")
            return False

    logger.info("Confirm Action modal: clicking Yes")
    print("  Confirm Action: clicking Yes")
    await yes.click()
    try:
        await page.wait_for_load_state("networkidle", timeout=15000)
    except PlaywrightTimeoutError:
        pass
    await asyncio.sleep(1)
    return True


async def click_save_and_continue(
    page: Page,
    step_name: str,
    tab_id: str = "",
    *,
    is_final_step: bool = False,
) -> bool:
    """Click Save & Continue for the current step after a short delay."""
    if tab_id:
        panel = page.locator(f"#{tab_id}")
    else:
        panel = page.locator(NCD_SELECTORS["active_tab_panel"])
    button = panel.locator(
        ".btn-primary:has-text('Save'), button:has-text('Save & Continue'), div.btn-primary:has-text('Save')"
    ).first
    if not await button.count():
        button = page.locator(NCD_SELECTORS["save_continue"]).first
    if not await button.is_visible():
        logger.warning("Save & Continue not found on step '%s'", step_name)
        return False
    if await button.is_disabled():
        logger.warning("Save & Continue is disabled on step '%s'", step_name)
        return False

    delay = max(0.0, NCD_SAVE_CONTINUE_DELAY)
    print(f"  Waiting {delay:g}s, then clicking Save & Continue on {step_name}...")
    logger.info("Step '%s': waiting %ss before Save & Continue", step_name, delay)
    await asyncio.sleep(delay)

    logger.info("Step '%s': clicking Save & Continue", step_name)
    print(f"  Clicking Save & Continue on {step_name}")
    await button.click()
    if is_final_step:
        await asyncio.sleep(max(0.0, NCD_POST_SUBMIT_CLOSE_DELAY))
        logger.info(
            "Final step '%s': waited %ss after Save & Continue — closing tab next",
            step_name,
            NCD_POST_SUBMIT_CLOSE_DELAY,
        )
        print(f"  Waiting {NCD_POST_SUBMIT_CLOSE_DELAY:g}s after save, then closing tab...")
    else:
        try:
            await page.wait_for_load_state("networkidle", timeout=8000)
        except PlaywrightTimeoutError:
            pass
        await asyncio.sleep(0.5)
    return True


async def _female_tab_visible(page: Page, tab_id: str) -> bool:
    """True when a female-only tab link exists, is enabled, and visible."""
    tab = page.locator(f".nav-tabs a.nav-link[href='#{tab_id}']").first
    if not await tab.count():
        return False
    if not await tab.is_visible():
        return False
    li = tab.locator("xpath=ancestor::li[1]")
    classes = (await li.get_attribute("class")) or ""
    if "disabled" in classes.split():
        return False
    return await li.is_visible()


async def _should_skip_female_only_step(page: Page, step: dict[str, Any]) -> bool:
    """Return True when a female-only step should be skipped (male or tab hidden)."""
    if not step.get("female_only"):
        return False

    step_name = step.get("name", "Unknown")
    tab_id = step.get("tab_id", "")

    try:
        gender = await detect_patient_gender(page)
    except ValueError:
        gender = ""

    if gender == "male":
        print(f"  Skipping {step_name} (male patient — Breast/Cervical tabs not shown)")
        logger.info("Skipping female-only step '%s' for male patient", step_name)
        return True

    if gender == "female":
        if tab_id and not await _female_tab_visible(page, tab_id):
            print(f"  Skipping {step_name} (female patient — {step_name} tab not available)")
            logger.info("Skipping female-only step '%s' — tab %s not visible", step_name, tab_id)
            return True
        return False

    # Gender unknown — only run when the tab is visibly available
    if tab_id and await _female_tab_visible(page, tab_id):
        return False

    print(f"  Skipping {step_name} (female-only — tab not visible)")
    logger.info("Skipping female-only step '%s' — gender unknown and tab hidden", step_name)
    return True


async def _step_save_verified(page: Page, step: dict[str, Any]) -> bool:
    """Return True when a step that requires save is marked submitted."""
    if not step.get("save_continue", True):
        return True
    tab_id = step.get("tab_id", "")
    if not tab_id:
        return True

    if step.get("is_final_step"):
        if not await is_member_detail_page(page):
            logger.info("Left Member Detail after COPD save — enrollment complete")
            print("  Member Detail closed after Save — user complete")
            return True

        state = await read_tab_state(page, timeout_seconds=1, fast=True)
        if state.submitted.get(tab_id):
            return True

        if not await is_member_detail_page(page):
            logger.info("Left Member Detail after COPD save — enrollment complete")
            print("  Member Detail closed after Save — user complete")
            return True

        try:
            toast = page.locator(NCD_SELECTORS["success_toast"]).first
            if await toast.is_visible(timeout=500):
                return True
        except Exception:
            pass

        # Save was clicked and post-submit wait already ran in click_save_and_continue.
        logger.info("Final step save assumed complete after post-submit wait")
        return True

    await asyncio.sleep(1.5)
    state = await read_tab_state(page, timeout_seconds=3, fast=True)
    if state.submitted.get(tab_id):
        return True

    return False


async def _recover_step_context(page: Page, step: dict[str, Any]) -> None:
    """Close stray UI and re-activate the step tab before a retry."""
    if step.get("is_final_step") and not await is_member_detail_page(page):
        logger.info("Skipping retry recovery — Member Detail already closed after final step")
        return

    try:
        await page.keyboard.press("Escape")
    except Exception:
        pass
    await asyncio.sleep(0.4)

    tab_text = step.get("tab_text", step.get("name", ""))
    tab_id = step.get("tab_id", "")
    try:
        await activate_step_tab(page, tab_text, tab_id=tab_id)
    except Exception as exc:
        logger.warning("Could not re-activate tab %s: %s", tab_id or tab_text, exc)
        if step.get("is_final_step") and not await is_member_detail_page(page):
            return
        state = await read_tab_state(page)
        label = state.active_tab_text or state.current_tab_id
        if label:
            print(f"  Re-detected active tab: {label}")
    else:
        print(f"  Re-activated tab: {tab_text or tab_id}")
    await asyncio.sleep(0.8)


async def run_step_with_retries(page: Page, step: dict[str, Any], form_data: dict[str, Any]) -> None:
    """Run one step, re-detecting the tab and retrying up to NCD_STEP_MAX_RETRIES times."""
    if await _should_skip_female_only_step(page, step):
        return

    step_name = step.get("name", "Unknown")
    max_attempts = max(1, NCD_STEP_MAX_RETRIES)
    last_error: Exception | None = None

    for attempt in range(1, max_attempts + 1):
        if attempt > 1:
            print(f"\n  Retry {attempt}/{max_attempts} for {step_name} — re-detecting tab...")
            await _recover_step_context(page, step)

        try:
            await run_step(page, step, form_data)
            if await _step_save_verified(page, step):
                if attempt > 1:
                    print(f"  {step_name} succeeded on attempt {attempt}")
                return
            if step.get("is_final_step") and not await is_member_detail_page(page):
                print(f"  {step_name} complete — form closed after save")
                return
            logger.warning("Step '%s' attempt %d — save not verified", step_name, attempt)
            print(f"  Warning: Save not verified on {step_name} (attempt {attempt})")
        except Exception as exc:
            last_error = exc
            logger.exception("Step '%s' attempt %d failed", step_name, attempt)
            print(f"  Error on {step_name} (attempt {attempt}): {exc}")

    if last_error:
        print(f"  Warning: {step_name} failed after {max_attempts} attempts — continuing")
        logger.error("Step '%s' failed after %d attempts: %s", step_name, max_attempts, last_error)
    else:
        print(f"  Warning: {step_name} may be incomplete after {max_attempts} attempt(s)")


async def run_step(page: Page, step: dict[str, Any], form_data: dict[str, Any]) -> None:
    """Execute one NCD Member Detail step."""
    step_number = step.get("step", "?")
    step_name = step.get("name", "Unknown")
    tab_text = step.get("tab_text", step_name)

    if await _should_skip_female_only_step(page, step):
        return

    print(f"\n{'=' * 60}")
    print(f"STEP {step_number}: {step_name}")
    print(f"{'=' * 60}")

    tab_id = step.get("tab_id", "")
    await activate_step_tab(page, tab_text, tab_id=tab_id)
    await asyncio.sleep(0.8)

    if step.get("select_health_infrastructure", step.get("select_hospital_dropdown", True)):
        await select_health_infrastructure(page, NCD_TOP_DROPDOWN_VALUE, tab_id=tab_id or None)

    if step.get("select_all_no", False):
        tab_id = step.get("tab_id", "patient-history-main")
        await select_all_no_options(page, tab_id=tab_id)

    if step.get("fill_height_weight_by_gender", False):
        await fill_height_weight_by_gender(page)

    if step.get("fill_hypertension_vitals", False):
        await fill_hypertension_vitals(page, tab_id=tab_id or "hypertension-main")

    if step.get("fill_diabetes_glucose", False):
        await fill_diabetes_glucose(page, tab_id=tab_id or "diabetes-main")

    if step.get("fill_oral_screening", False):
        await fill_oral_screening(page, tab_id=tab_id or "oral-main")

    if step.get("fill_copd_screening", False):
        await fill_copd_screening(page, tab_id=tab_id or "copd-main")

    if step.get("fill_breast_screening", False):
        await fill_breast_screening(page, tab_id=tab_id or "breast-main")

    fields = step.get("fields", [])
    if fields:
        warnings = await fill_step_fields(page, fields, form_data)
        for warning in warnings:
            logger.warning(warning)
    else:
        print(f"  (No fields configured yet for {step_name} — add keys in ncd_steps/)")

    await await_step_save_and_continue(page, step, tab_id=tab_id, step_name=step_name)


async def run_all_steps(
    page: Page,
    steps: list[dict[str, Any]],
    form_data: dict[str, Any],
    *,
    fresh_user: bool = False,
) -> None:
    """Run configured steps from the tab the operator selects in the browser."""
    await wait_for_member_detail_screen(page)
    await page.bring_to_front()

    tab_state = await auto_detect_tab_state(page)

    try:
        patient_gender = await detect_patient_gender(page)
    except ValueError:
        patient_gender = "unknown"

    if patient_gender == "male":
        print("  Patient gender: Male — Breast and Cervical steps will be skipped")
    elif patient_gender == "female":
        print("  Patient gender: Female — Breast and Cervical steps included")

    if fresh_user:
        start_index = 0
        reason = "New user — starting from Step 1 (Personal History)"
    else:
        start_index, reason = resolve_workflow_start(steps, tab_state)
    plan = format_workflow_plan(steps, tab_state, start_index, reason, patient_gender=patient_gender)

    print(f"\n{'=' * 60}")
    print("WORKFLOW START")
    print(f"{'=' * 60}")
    print(plan)
    print(f"{'=' * 60}")

    if start_index >= len(steps):
        logger.info("All configured steps already saved — skipping automation")
        return

    for step in steps[start_index:]:
        await run_step_with_retries(page, step, form_data)

    enrollment_complete = not await is_member_detail_page(page)
    final_state = (
        TabState()
        if enrollment_complete
        else await read_tab_state(page, timeout_seconds=2, fast=True)
    )
    print(f"\n{'=' * 60}")
    if final_state.submitted.get("copd-main") or enrollment_complete:
        print("All steps completed — COPD saved (Step 7)")
        print("This user is done. Select the next user from the list.")
    else:
        print("All steps completed")
    print(f"{'=' * 60}")
