"""Diabetes tab — blood glucose test and random sugar."""

from __future__ import annotations

import asyncio
import logging
import random

from playwright.async_api import Page, TimeoutError as PlaywrightTimeoutError

logger = logging.getLogger("form_automation")

TAB_ID = "diabetes-main"
RANDOM_RANGE = (70, 125)

_SELECT_YES_JS = """
({ tabId }) => {
    const panel = document.getElementById(tabId);
    if (!panel) return { ok: false, error: 'Tab not found' };

    const radio = panel.querySelector("input[name='isRdk'][type='radio'][ng-value='true'], input[name='isRdk'][value='true']");
    if (!radio) return { ok: false, error: 'Yes radio not found' };
    if (radio.disabled) return { ok: false, error: 'Yes radio disabled' };

    radio.scrollIntoView({ block: 'center' });
    const label = radio.closest('label.control-radio') || radio.parentElement;
    label?.click();
    radio.click();

    if (window.angular) {
        const scope = angular.element(radio).scope();
        const ngModel = angular.element(radio).controller('ngModel');
        const apply = () => {
            if (ngModel) {
                ngModel.$setViewValue(true);
                ngModel.$render();
            } else {
                angular.parse(radio.getAttribute('ng-model') || '').assign(scope, true);
            }
        };
        if (scope.$root && !scope.$$phase) scope.$apply(apply);
        else apply();
    }
    return { ok: true };
}
"""

_FILL_RANDOM_JS = """
({ tabId, value }) => {
    const panel = document.getElementById(tabId);
    if (!panel) return { ok: false, error: 'Tab not found' };

    const el = panel.querySelector("#bloodSugar, input[name='bloodSugar']");
    if (!el) return { ok: false, error: 'Random field not found' };
    if (el.disabled) return { ok: false, error: 'Random field disabled' };

    el.scrollIntoView({ block: 'center' });

    if (window.angular) {
        const scope = angular.element(el).scope();
        const ngModel = angular.element(el).controller('ngModel');
        const apply = () => {
            if (ngModel) {
                ngModel.$setViewValue(String(value));
                ngModel.$render();
            } else {
                angular.parse(el.getAttribute('ng-model') || '').assign(scope, String(value));
            }
        };
        if (scope.$root && !scope.$$phase) scope.$apply(apply);
        else apply();
    }

    el.focus();
    el.value = String(value);
    el.dispatchEvent(new Event('input', { bubbles: true }));
    el.dispatchEvent(new Event('change', { bubbles: true }));
    el.dispatchEvent(new Event('blur', { bubbles: true }));
    return { ok: true, value: el.value };
}
"""


async def fill_diabetes_glucose(page: Page, tab_id: str = TAB_ID) -> int:
    """Select Blood Glucose Test Done = Yes and fill Random (70–125)."""
    panel = page.locator(f"#{tab_id}")
    await panel.wait_for(state="visible", timeout=30000)
    await asyncio.sleep(0.5)

    yes_result = await page.evaluate(_SELECT_YES_JS, {"tabId": tab_id})
    if not yes_result.get("ok"):
        logger.warning("JS isRdk Yes failed (%s) — trying Playwright", yes_result.get("error"))
        yes_radio = panel.locator("input[name='isRdk']").first
        yes_label = panel.locator("label.control-radio").filter(has_text="Yes").first
        try:
            await yes_label.click()
        except Exception:
            await yes_radio.click(force=True)
    print("  Blood Glucose Test Done: Yes")
    await asyncio.sleep(0.5)

    random_value = random.randint(*RANDOM_RANGE)
    fill_result = await page.evaluate(
        _FILL_RANDOM_JS, {"tabId": tab_id, "value": random_value}
    )

    if not fill_result.get("ok"):
        logger.warning("JS Random fill failed (%s) — trying Playwright", fill_result.get("error"))
        field = panel.locator("#bloodSugar, input[name='bloodSugar']").first
        try:
            await field.wait_for(state="visible", timeout=15000)
            await field.scroll_into_view_if_needed()
            await field.click()
            await field.fill("")
            await field.press_sequentially(str(random_value), delay=30)
            await field.dispatch_event("change")
            await field.dispatch_event("blur")
        except PlaywrightTimeoutError as exc:
            raise ValueError(f"Could not fill Random blood sugar: {exc}") from exc

    logger.info("Filled Random blood sugar: %d", random_value)
    print(f"  Random (blood sugar): {random_value}")
    return random_value
