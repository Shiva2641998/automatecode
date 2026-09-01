"""Breast tab — toggle Change in shape/size checkbox (check then uncheck)."""

from __future__ import annotations

import asyncio
import logging
import re

from playwright.async_api import Page, TimeoutError as PlaywrightTimeoutError

logger = logging.getLogger("form_automation")

TAB_ID = "breast-main"
SIZE_CHANGE_LABEL = re.compile(r"Change in\s+shape/size of the breast", re.I)

_TOGGLE_SIZE_CHANGE_JS = """
({ tabId, checked }) => {
    const panel = document.getElementById(tabId);
    if (!panel) return { ok: false, error: 'Tab not found' };

    const el = panel.querySelector(
        "#breastForm input[type='checkbox'][ng-model='breastDto.sizeChange'], " +
        "input[type='checkbox'][ng-model='breastDto.sizeChange']"
    );
    if (!el) return { ok: false, error: 'sizeChange checkbox not found' };
    if (el.disabled) return { ok: false, error: 'sizeChange checkbox disabled' };

    el.scrollIntoView({ block: 'center' });
    const want = !!checked;

    let scope = angular.element(el).scope();
    while (scope && !scope.breastDto) scope = scope.$parent;

    if (window.angular && scope?.breastDto) {
        const apply = () => {
            scope.breastDto.sizeChange = want;
            if (!want) {
                scope.breastDto.sizeChangeLeft = null;
                scope.breastDto.sizeChangeRight = null;
            }
            if (typeof scope.onBreastStatusChange === 'function') {
                scope.onBreastStatusChange();
            }
        };
        if (scope.$root && !scope.$$phase) scope.$apply(apply);
        else apply();
    }

    const label = el.closest('label.control-checkbox');
    if (label && el.checked !== want) label.click();

    el.checked = want;
    el.dispatchEvent(new Event('change', { bubbles: true }));
    return { ok: true, checked: !!scope?.breastDto?.sizeChange };
}
"""

_READ_SIZE_CHANGE_JS = """
({ tabId }) => {
    const panel = document.getElementById(tabId);
    const el = panel?.querySelector("input[type='checkbox'][ng-model='breastDto.sizeChange']");
    if (!el) return null;
    let scope = angular.element(el).scope();
    while (scope && !scope.breastDto) scope = scope.$parent;
    if (scope?.breastDto) return !!scope.breastDto.sizeChange;
    return el.checked;
}
"""


async def _wait_for_breast_form(page: Page, tab_id: str) -> None:
    """Wait until the breast-directive form is rendered inside the tab."""
    panel = page.locator(f"#{tab_id}")
    await panel.wait_for(state="attached", timeout=30000)
    form = panel.locator("#breastForm")
    await form.wait_for(state="attached", timeout=45000)
    label = form.locator("label.control-checkbox").filter(has_text=SIZE_CHANGE_LABEL).first
    await label.wait_for(state="visible", timeout=30000)
    await asyncio.sleep(0.5)


async def fill_breast_screening(page: Page, tab_id: str = TAB_ID) -> None:
    """Check then uncheck 'Change in shape/size of the breast'."""
    await _wait_for_breast_form(page, tab_id)

    form = page.locator(f"#{tab_id} #breastForm")
    label = form.locator("label.control-checkbox").filter(has_text=SIZE_CHANGE_LABEL).first

    for checked in (True, False):
        result = await page.evaluate(
            _TOGGLE_SIZE_CHANGE_JS, {"tabId": tab_id, "checked": checked}
        )
        if not result.get("ok"):
            logger.warning(
                "JS sizeChange=%s failed (%s) — clicking label",
                checked,
                result.get("error"),
            )
            await label.scroll_into_view_if_needed()
            await label.click()
        await asyncio.sleep(0.35)

    final_state = await page.evaluate(_READ_SIZE_CHANGE_JS, {"tabId": tab_id})
    if final_state:
        logger.warning("sizeChange still checked — unchecking again")
        await label.click()
        await page.evaluate(_TOGGLE_SIZE_CHANGE_JS, {"tabId": tab_id, "checked": False})

    logger.info("Breast: Change in shape/size of the breast — checked then unchecked")
    print("  Change in shape/size of the breast: checked then unchecked")
