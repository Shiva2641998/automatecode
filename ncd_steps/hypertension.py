"""Hypertension tab — BP and heart rate vitals."""

from __future__ import annotations

import asyncio
import logging
import random

from playwright.async_api import Page

logger = logging.getLogger("form_automation")

TAB_ID = "hypertension-main"

VITAL_FIELDS: tuple[tuple[str, str, tuple[int, int]], ...] = (
    ("Systolic BP", "systolicBloodPressure", (100, 130)),
    ("Diastolic BP", "diastolicBloodPressure", (70, 85)),
    ("Heart rate", "heartRate", (70, 90)),
)

_FILL_VITAL_JS = """
({ tabId, fieldName, value }) => {
    const panel = document.getElementById(tabId);
    if (!panel) return { ok: false, error: 'Tab panel not found' };

    const el = panel.querySelector(`[name='${fieldName}'], #${fieldName}`);
    if (!el) return { ok: false, error: `Field ${fieldName} not found` };
    if (el.disabled) return { ok: false, error: `Field ${fieldName} is disabled` };

    el.scrollIntoView({ block: 'center', inline: 'nearest' });

    if (window.angular) {
        const scope = angular.element(el).scope();
        const ngModel = angular.element(el).controller('ngModel');
        const applyValue = () => {
            if (ngModel) {
                ngModel.$setViewValue(String(value));
                ngModel.$render();
            } else {
                const getter = angular.parse(el.getAttribute('ng-model') || '');
                getter.assign(scope, String(value));
            }
        };
        if (scope.$root && !scope.$$phase) scope.$apply(applyValue);
        else applyValue();
    }

    el.focus();
    el.value = String(value);
    el.dispatchEvent(new Event('input', { bubbles: true }));
    el.dispatchEvent(new Event('change', { bubbles: true }));
    el.dispatchEvent(new Event('blur', { bubbles: true }));

    return { ok: true, value: el.value };
}
"""


async def _wait_for_hypertension_form(page: Page, tab_id: str = TAB_ID) -> None:
    """Wait until Hypertension Examination fields are visible."""
    selector = f"#{tab_id} #systolicBloodPressure, #{tab_id} input[name='systolicBloodPressure']"
    field = page.locator(selector).first
    await field.wait_for(state="visible", timeout=30000)
    await asyncio.sleep(0.5)


async def fill_hypertension_vitals(page: Page, tab_id: str = TAB_ID) -> tuple[int, int, int]:
    """Fill systolic/diastolic BP and heart rate on the Hypertension tab."""
    await _wait_for_hypertension_form(page, tab_id=tab_id)
    results: list[int] = []

    for label, field_name, value_range in VITAL_FIELDS:
        value = random.randint(*value_range)
        result = await page.evaluate(_FILL_VITAL_JS, {"tabId": tab_id, "fieldName": field_name, "value": value})

        if not result.get("ok"):
            error = result.get("error", "unknown error")
            logger.warning("Could not fill %s via JS (%s) — trying Playwright", label, error)
            locator = page.locator(
                f"#{tab_id} #{field_name}, #{tab_id} input[name='{field_name}']"
            ).first
            await locator.scroll_into_view_if_needed()
            await locator.click()
            await locator.fill("")
            await locator.press_sequentially(str(value), delay=30)
            await locator.dispatch_event("change")
            await locator.dispatch_event("blur")

        results.append(value)
        logger.info("Filled %s: %d", label, value)
        print(f"  {label}: {value}")
        await asyncio.sleep(0.2)

    return results[0], results[1], results[2]
