"""COPD tab — cough, dyspnoea severity, and information modal."""

from __future__ import annotations

import asyncio
import logging
import re

from playwright.async_api import Page, TimeoutError as PlaywrightTimeoutError

logger = logging.getLogger("form_automation")

TAB_ID = "copd-main"
COUGH_FIELD = "cough"
DYSPNOEA_SELECT = "score"
DYSPNOEA_VALUE = 0
DYSPNOEA_RAW_VALUE = "number:0"
DYSPNOEA_LABEL = "Dyspnoea only with strenuous exercise"
MODAL_TITLE = "Information for Patient"

_SELECT_COUGH_NO_JS = """
({ tabId }) => {
    const panel = document.getElementById(tabId);
    if (!panel) return { ok: false, error: 'Tab not found' };

    const radio = panel.querySelector(
        "input[name='cough'][ng-value='false'], input[name='cough'][value='false']"
    );
    if (!radio) return { ok: false, error: 'Cough No radio not found' };
    if (radio.disabled) return { ok: false, error: 'Cough No radio disabled' };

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
            if (typeof scope.clearForm === 'function') scope.clearForm();
        };
        if (scope.$root && !scope.$$phase) scope.$apply(apply);
        else apply();
    }
    return { ok: true };
}
"""

_SELECT_DYSPNOEA_JS = """
({ tabId, numericValue }) => {
    const panel = document.getElementById(tabId);
    if (!panel) return { ok: false, error: 'Tab not found' };

    const el = panel.querySelector("select[name='score']");
    if (!el) return { ok: false, error: 'Severity of Dyspnoea select not found' };
    if (el.disabled) return { ok: false, error: 'Severity of Dyspnoea select disabled' };

    const target = parseInt(numericValue, 10);
    const opt = Array.from(el.options).find((o) => {
        if (!o.value) return false;
        const id = o.value.includes(':') ? o.value.split(':').pop() : o.value;
        return parseInt(id, 10) === target;
    });
    if (!opt) return { ok: false, error: 'Dyspnoea option not found' };

    el.scrollIntoView({ block: 'center' });
    el.value = opt.value;
    el.dispatchEvent(new Event('change', { bubbles: true }));

    if (window.angular) {
        const scope = angular.element(el).scope();
        const ngModel = angular.element(el).controller('ngModel');
        const apply = () => {
            if (ngModel) {
                ngModel.$setViewValue(target);
                ngModel.$render();
            } else {
                angular.parse(el.getAttribute('ng-model') || '').assign(scope, target);
            }
            if (typeof scope.checkDyspnoeaCondition === 'function') {
                scope.checkDyspnoeaCondition(target);
            }
        };
        if (scope.$root && !scope.$$phase) scope.$apply(apply);
        else apply();
    }

    el.dispatchEvent(new Event('blur', { bubbles: true }));
    return { ok: true, value: el.value, label: (opt.textContent || '').trim() };
}
"""

_CLOSE_DYSPNOEA_MODAL_JS = """
() => {
    const modals = Array.from(
        document.querySelectorAll('.modal.in, .modal.show, [uib-modal-window] .modal, .modal')
    ).filter(m => /information for patient/i.test(m.textContent || ''));

    const modal = modals.find(m => {
        const style = window.getComputedStyle(m);
        return style.display !== 'none' && style.visibility !== 'hidden';
    }) || modals[0];

    if (!modal) return { ok: false, error: 'modal not found' };

    const closeBtn =
        modal.querySelector('.modal-footer button.btn.btn-secondary[ng-click="cancel()"]') ||
        modal.querySelector('.modal-footer button.btn-secondary') ||
        modal.querySelector('button.close') ||
        modal.querySelector('[ng-click="cancel()"]');

    if (!closeBtn) return { ok: false, error: 'close button not found' };

    closeBtn.click();

    if (window.angular) {
        const scope = angular.element(closeBtn).scope();
        if (scope && typeof scope.cancel === 'function') {
            try {
                if (scope.$root && !scope.$$phase) scope.$apply(() => scope.cancel());
                else scope.cancel();
            } catch (e) {}
        }
    }

    return { ok: true };
}
"""


async def _dismiss_dyspnoea_information_modal(page: Page, timeout_ms: int = 20000) -> bool:
    """Close the 'Information for Patient' popup — modal footer Close button."""
    modal = page.locator(
        ".modal.in, .modal.show, [uib-modal-window] .modal"
    ).filter(has_text=MODAL_TITLE).first

    try:
        await modal.wait_for(state="visible", timeout=timeout_ms)
    except PlaywrightTimeoutError:
        logger.debug("COPD dyspnoea info modal not shown")
        return False

    close = modal.locator(
        ".modal-footer button.btn.btn-secondary:has-text('Close'), "
        ".modal-footer button.btn-secondary[ng-click='cancel()']"
    ).first

    closed = False
    try:
        await close.wait_for(state="visible", timeout=5000)
        await close.click(force=True)
        closed = True
    except Exception:
        result = await page.evaluate(_CLOSE_DYSPNOEA_MODAL_JS)
        closed = bool(result.get("ok"))
        if not closed:
            logger.warning("Could not close dyspnoea modal: %s", result.get("error"))

    if closed:
        try:
            await modal.wait_for(state="hidden", timeout=8000)
        except PlaywrightTimeoutError:
            await page.evaluate(_CLOSE_DYSPNOEA_MODAL_JS)

    logger.info("Closed COPD dyspnoea information modal")
    print("  Dyspnoea info popup: Close clicked")
    return closed


async def _select_dyspnoea_strenuous(page: Page, panel, tab_id: str) -> None:
    """Select 'Dyspnoea only with strenuous exercise' (score = 0)."""
    dyspnoea = panel.locator(f"select[name='{DYSPNOEA_SELECT}']").first
    await dyspnoea.wait_for(state="visible", timeout=15000)

    select_result = await page.evaluate(
        _SELECT_DYSPNOEA_JS,
        {"tabId": tab_id, "numericValue": DYSPNOEA_VALUE},
    )

    if not select_result.get("ok"):
        logger.warning(
            "JS dyspnoea select failed (%s) — trying Playwright",
            select_result.get("error"),
        )
        for candidate in (DYSPNOEA_RAW_VALUE, str(DYSPNOEA_VALUE), DYSPNOEA_LABEL):
            try:
                await dyspnoea.select_option(value=candidate)
                break
            except Exception:
                try:
                    await dyspnoea.select_option(label=candidate)
                    break
                except Exception:
                    continue
        else:
            await dyspnoea.select_option(label=re.compile(r"strenuous exercise", re.I))
        await dyspnoea.dispatch_event("change")

    await asyncio.sleep(0.6)
    await _dismiss_dyspnoea_information_modal(page)

    logger.info("COPD: Severity of Dyspnoea = %s", DYSPNOEA_LABEL)
    print(f"  Severity of Dyspnoea: {DYSPNOEA_LABEL}")


async def fill_copd_screening(page: Page, tab_id: str = TAB_ID) -> None:
    """Select cough = No, dyspnoea score 0, and close the info popup."""
    panel = page.locator(f"#{tab_id}")
    await panel.wait_for(state="attached", timeout=30000)
    await panel.locator(f"input[name='{COUGH_FIELD}']").first.wait_for(state="attached", timeout=30000)
    await asyncio.sleep(0.5)

    cough_result = await page.evaluate(_SELECT_COUGH_NO_JS, {"tabId": tab_id})
    if not cough_result.get("ok"):
        logger.warning("JS cough No failed (%s) — trying Playwright", cough_result.get("error"))
        cough_labels = panel.locator("validate[for='cough'] label.control-radio").filter(has_text="No")
        if await cough_labels.count():
            await cough_labels.first.click()
        else:
            await panel.locator("input[name='cough'][ng-value='false']").first.click(force=True)

    logger.info("COPD: Do you now have cough = No")
    print("  Do you now have cough?: No")
    await asyncio.sleep(0.3)

    await _select_dyspnoea_strenuous(page, panel, tab_id)
