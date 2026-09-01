"""Oral tab — mouth screening questions."""

from __future__ import annotations

import asyncio
import logging

from playwright.async_api import Page

logger = logging.getLogger("form_automation")

TAB_ID = "oral-main"
FIELD_NAME = "anyIssuesInMouth"

_SELECT_NO_JS = """
({ tabId, fieldName }) => {
    const panel = document.getElementById(tabId);
    if (!panel) return { ok: false, error: 'Tab not found' };

    const radio = panel.querySelector(
        `input[name='${fieldName}'][ng-value='false'], input[name='${fieldName}'][value='false']`
    );
    if (!radio) return { ok: false, error: 'No radio not found' };
    if (radio.disabled) return { ok: false, error: 'No radio disabled' };

    radio.scrollIntoView({ block: 'center' });
    const label = radio.closest('label.control-radio') || radio.parentElement;
    label?.click();
    radio.click();

    if (window.angular) {
        const scope = angular.element(radio).scope();
        const ngModel = angular.element(radio).controller('ngModel');
        const apply = () => {
            if (ngModel) {
                ngModel.$setViewValue(false);
                ngModel.$render();
            } else {
                angular.parse(radio.getAttribute('ng-model') || '').assign(scope, false);
            }
        };
        if (scope.$root && !scope.$$phase) scope.$apply(apply);
        else apply();
    }
    return { ok: true };
}
"""


async def fill_oral_screening(page: Page, tab_id: str = TAB_ID) -> None:
    """Select Any issues in mouth? = No."""
    panel = page.locator(f"#{tab_id}")
    await panel.wait_for(state="visible", timeout=30000)
    await panel.locator(f"input[name='{FIELD_NAME}']").first.wait_for(state="visible", timeout=30000)
    await asyncio.sleep(0.5)

    result = await page.evaluate(
        _SELECT_NO_JS,
        {"tabId": tab_id, "fieldName": FIELD_NAME},
    )
    if not result.get("ok"):
        logger.warning("JS anyIssuesInMouth No failed (%s) — trying Playwright", result.get("error"))
        no_label = panel.locator("validate[for='anyIssuesInMouth'] label.control-radio").filter(
            has_text="No"
        ).first
        try:
            await no_label.click()
        except Exception:
            no_radio = panel.locator(
                f"input[name='{FIELD_NAME}'][ng-value='false']"
            ).first
            await no_radio.click(force=True)

    logger.info("Oral: Any issues in mouth = No")
    print("  Any issues in mouth?: No")
