"""Health Infrastructure — Chosen + AngularJS (Sujuru) per tab."""

from __future__ import annotations

import asyncio
import logging
import re

from playwright.async_api import Page, TimeoutError as PlaywrightTimeoutError

from config import NCD_SELECTORS, NCD_TOP_DROPDOWN_VALUE

logger = logging.getLogger("form_automation")

SELECTOR = NCD_SELECTORS["health_infrastructure_dropdown"]
MATCH_RE = re.compile(r"sujuru", re.I)

_TAB_SELECTORS: dict[str, str] = {
    "patient-history-main": (
        "select[name='hospital'][ng-model='ncdmd.member.cbac.referredFromInstitute']"
    ),
    "hypertension-main": (
        "select[name='hospital'][ng-model='hypertensionDto.referredFromInstitute']"
    ),
    "diabetes-main": (
        "select[name='hospital'][ng-model='diabetesDto.referredFromInstitute']"
    ),
    "oral-main": "select[name='hospital'][ng-model='oralDto.referredFromInstitute']",
    "breast-main": (
        "select[name='hospital'][ng-model='breastDto.referredFromInstitute']"
    ),
    "cervical-main": (
        "select[name='hospital'][ng-model='cervicalDto.referredFromInstitute']"
    ),
    "copd-main": "select[name='hospital'][ng-model='copdDto.referredFromInstitute']",
}

_TAB_SELECTORS_JS = ",\n        ".join(
    f"'{tab_id}': \"{sel.replace(chr(39), chr(92) + chr(39))}\""
    for tab_id, sel in _TAB_SELECTORS.items()
)

_JS_FIND_EL = f"""
    const panel = tabId ? document.getElementById(tabId) : document.querySelector('.tab-pane.active');
    const tabSelectors = {{
        {_TAB_SELECTORS_JS}
    }};
    const el = panel
        ? ((tabSelectors[tabId] ? panel.querySelector(tabSelectors[tabId]) : null)
            || panel.querySelector("select[name='hospital']"))
        : null;
    const chosen = el?.nextElementSibling?.classList?.contains('chosen-container')
        ? el.nextElementSibling
        : null;
"""

_JS_GET_LIST = """
    let list = [];
    if (el && window.angular) {
        let scope = angular.element(el).scope();
        for (let i = 0; i < 20 && scope; i++) {
            if (Array.isArray(scope.chosenDirective) && scope.chosenDirective.length) {
                list = scope.chosenDirective;
                break;
            }
            if (Array.isArray(scope.userHealthInfras) && scope.userHealthInfras.length) {
                list = scope.userHealthInfras;
                break;
            }
            if (Array.isArray(scope.ncdmd?.userHealthInfras) && scope.ncdmd.userHealthInfras.length) {
                list = scope.ncdmd.userHealthInfras;
                break;
            }
            scope = scope.$parent;
        }
    }
"""

_JS_GET_SHOWN = """
    const getShown = () => {
        if (chosen) {
            return (chosen.querySelector('.chosen-single span')?.textContent || '').trim();
        }
        const opt = el?.options?.[el.selectedIndex];
        return opt ? (opt.textContent || '').trim() : '';
    };
"""

_READ_SUJURU_JS = (
    """
({ tabId }) => {
"""
    + _JS_FIND_EL
    + """
    if (!el) return { label: '', ready: false, id: null };
"""
    + _JS_GET_LIST
    + """
    const inst = list.find(i => /sujuru/i.test(String(i.name || '')));
    if (inst) {
        return { label: String(inst.name).trim(), ready: true, id: inst.id };
    }
    const opt = Array.from(el.options).find(o => /sujuru/i.test(o.textContent || ''));
    if (opt) {
        const raw = String(opt.value || '');
        const num = raw.includes(':') ? raw.split(':').pop() : raw;
        const id = /^\\d+$/.test(num) ? parseInt(num, 10) : num;
        return { label: (opt.textContent || '').trim(), ready: true, id };
    }
    return { label: '', ready: false, id: null };
}
"""
)

_SELECT_SUJURU_JS = (
    """
({ tabId }) => {
"""
    + _JS_FIND_EL
    + _JS_GET_SHOWN
    + """
    if (!el) return { ok: false, error: 'select not found', step: 'find' };

    if (/sujuru/i.test(getShown())) {
        return { ok: true, shown: getShown(), method: 'already-selected' };
    }
"""
    + _JS_GET_LIST
    + """
    const inst = list.find(i => /sujuru/i.test(String(i.name || '')));
    const optIdx = Array.from(el.options).findIndex(o => /sujuru/i.test((o.textContent || '').trim()));
    if (!inst && optIdx < 0) {
        return { ok: false, error: 'sujuru not in options', listCount: list.length, optionCount: el.options.length };
    }

    const ngModelPath = el.getAttribute('ng-model') || '';
    const dtoMatch = ngModelPath.match(/^(\\w+)\\.referredFromInstitute$/);
    const dtoKey = dtoMatch ? dtoMatch[1] : null;
    const usesObject = !el.hasAttribute('ng-options');
    const modelValue = usesObject && inst ? inst : (inst ? inst.id : el.options[optIdx]?.value);

    let chosenScope = window.angular ? angular.element(el).scope() : null;
    let dtoScope = chosenScope?.$parent;
    while (dtoScope && dtoKey && !dtoScope[dtoKey]) {
        dtoScope = dtoScope.$parent;
    }
    const applyRoot = dtoScope || chosenScope;

    const pickNativeOption = () => {
        if (optIdx >= 0) {
            el.selectedIndex = optIdx;
            return optIdx;
        }
        for (let i = 0; i < el.options.length; i++) {
            if (/sujuru/i.test((el.options[i].textContent || '').trim())) {
                el.selectedIndex = i;
                return i;
            }
        }
        return -1;
    };

    const syncAngular = () => {
        if (!window.angular) return;
        if (dtoKey && dtoScope?.[dtoKey]) {
            dtoScope[dtoKey].referredFromInstitute = modelValue;
        } else if (ngModelPath.includes('ncdmd') && applyRoot?.ncdmd?.member?.cbac) {
            applyRoot.ncdmd.member.cbac.referredFromInstitute = modelValue;
        }
        if (chosenScope) chosenScope.ngModel = modelValue;
        const ngModelCtrl = angular.element(el).controller('ngModel');
        if (ngModelCtrl) {
            ngModelCtrl.$setViewValue(modelValue);
            ngModelCtrl.$render();
        }
    };

    const syncNativeAndChosen = () => {
        const idx = pickNativeOption();
        const val = idx >= 0 ? el.options[idx].value : modelValue;
        if (typeof jQuery !== 'undefined') {
            const $el = jQuery(el);
            if (val !== undefined && val !== null && val !== '') {
                $el.val(val);
            }
            $el.trigger('change');
            $el.trigger('chosen:updated');
        } else {
            el.dispatchEvent(new Event('change', { bubbles: true }));
        }
        if (chosen && inst?.name) {
            const span = chosen.querySelector('.chosen-single span');
            if (span) span.textContent = inst.name;
        }
        return idx;
    };

    const openChosenDrop = () => {
        if (!chosen) return;
        chosen.classList.add('chosen-container-active', 'chosen-with-drop');
        const drop = chosen.querySelector('.chosen-drop');
        if (drop) drop.style.display = 'block';
        const toggle = chosen.querySelector('a.chosen-single');
        toggle?.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true }));
    };

    const clickChosenResult = () => {
        if (!chosen) return false;
        openChosenDrop();
        const items = Array.from(
            chosen.querySelectorAll('.chosen-results li.active-result, .chosen-drop li.active-result')
        );
        const item = items.find(li => /sujuru/i.test((li.textContent || '').trim()));
        if (!item) return false;

        if (typeof jQuery !== 'undefined') {
            jQuery(item).trigger('mouseenter').trigger('mouseover').trigger('mousedown').trigger('mouseup');
        } else {
            item.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true }));
            item.dispatchEvent(new MouseEvent('mouseup', { bubbles: true, cancelable: true }));
            item.click();
        }
        return true;
    };

    const runAll = () => {
        syncAngular();
        syncNativeAndChosen();
    };

    if (applyRoot?.$root && !applyRoot.$$phase) applyRoot.$apply(runAll);
    else runAll();

    applyRoot?.$broadcast?.('chosen:update');

    let shown = getShown();
    let method = 'angular+native';
    if (!/sujuru/i.test(shown)) {
        clickChosenResult();
        shown = getShown();
        method = 'chosen-li-click';
    }
    if (!/sujuru/i.test(shown)) {
        if (applyRoot?.$root && !applyRoot.$$phase) applyRoot.$apply(runAll);
        else runAll();
        clickChosenResult();
        shown = getShown();
        method = 'retry-all';
    }

    return {
        ok: /sujuru/i.test(shown),
        shown,
        label: inst?.name || (optIdx >= 0 ? (el.options[optIdx].textContent || '').trim() : ''),
        id: inst?.id,
        method,
        optIdx,
    };
}
"""
)

_READ_SHOWN_JS = (
    """
({ tabId }) => {
"""
    + _JS_FIND_EL
    + _JS_GET_SHOWN
    + """
    return getShown();
}
"""
)

_OPEN_CHOSEN_DROP_JS = (
    """
({ tabId }) => {
"""
    + _JS_FIND_EL
    + """
    if (!chosen) return { ok: false, error: 'chosen container missing' };
    chosen.classList.add('chosen-container-active', 'chosen-with-drop');
    const drop = chosen.querySelector('.chosen-drop');
    if (drop) drop.style.display = 'block';
    const toggle = chosen.querySelector('a.chosen-single');
    toggle?.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true }));
    toggle?.click();
    return { ok: true };
}
"""
)


def _selection_ok(text: str) -> bool:
    return bool(text) and MATCH_RE.search(text) is not None


def _normalize_shown_label(text: str) -> str:
    shown = (text or "").strip()
    if not shown:
        return shown
    if MATCH_RE.search(shown):
        return shown
    match = re.search(r'"name"\s*:\s*"([^"]+)"', shown)
    if match and MATCH_RE.search(match.group(1)):
        return match.group(1).strip()
    return shown


async def _get_panel(page: Page, tab_id: str | None):
    if tab_id:
        panel = page.locator(f"#{tab_id}")
        if await panel.count():
            return panel
    return page.locator(NCD_SELECTORS["active_tab_panel"]).first


async def _read_chosen_shown(page: Page, tab_id: str) -> str:
    shown = str(await page.evaluate(_READ_SHOWN_JS, {"tabId": tab_id}) or "")
    return _normalize_shown_label(shown)


async def _playwright_click_chosen_li(page: Page, panel, tab_id: str) -> bool:
    """Click Sujuru in this tab's Chosen list (works even when container width is 0)."""
    specific = _TAB_SELECTORS.get(tab_id or "", SELECTOR)
    chosen = panel.locator(f"{specific} + div.chosen-container").first
    if not await chosen.count():
        chosen = panel.locator(f"{SELECTOR} + div.chosen-container").first
    if not await chosen.count():
        return False

    try:
        await page.evaluate(_OPEN_CHOSEN_DROP_JS, {"tabId": tab_id})
        await asyncio.sleep(0.25)
        option = chosen.locator("ul.chosen-results li.active-result").filter(has_text=MATCH_RE).first
        if not await option.count():
            return False
        await option.click(force=True, timeout=5000)
        await asyncio.sleep(0.3)
        return _selection_ok(await _read_chosen_shown(page, tab_id))
    except Exception as exc:
        logger.debug("Playwright chosen li click failed (%s): %s", tab_id, exc)
        return False


async def _select_sujuru_with_retries(page: Page, tab_id: str) -> str:
    shown = ""
    for attempt in range(6):
        result = await page.evaluate(_SELECT_SUJURU_JS, {"tabId": tab_id})
        shown = _normalize_shown_label(str(result.get("shown") or ""))
        if result.get("ok") and _selection_ok(shown):
            logger.debug(
                "Sujuru selected on %s via %s (attempt %d)",
                tab_id,
                result.get("method"),
                attempt + 1,
            )
            return shown

        logger.debug(
            "Sujuru JS attempt %d (%s): ok=%s shown=%r method=%s err=%s",
            attempt + 1,
            tab_id,
            result.get("ok"),
            shown,
            result.get("method"),
            result.get("error"),
        )

        panel = await _get_panel(page, tab_id)
        if await _playwright_click_chosen_li(page, panel, tab_id):
            shown = await _read_chosen_shown(page, tab_id)
            if _selection_ok(shown):
                return shown

        await asyncio.sleep(0.5)

    shown = await _read_chosen_shown(page, tab_id)
    return shown


async def select_health_infrastructure(
    page: Page,
    value: str | None = None,
    tab_id: str | None = None,
) -> None:
    """Select Health Infrastructure (Sujuru) on the given tab."""
    target_hint = value or NCD_TOP_DROPDOWN_VALUE
    scope = tab_id or ""
    panel = await _get_panel(page, scope)

    specific_selector = _TAB_SELECTORS.get(scope, SELECTOR)
    select = panel.locator(specific_selector).first
    if not await select.count():
        select = panel.locator(SELECTOR).first
    if not await select.count():
        print(f"  Warning: Health Infrastructure dropdown not found (tab={scope or 'active'})")
        return

    try:
        await select.wait_for(state="attached", timeout=30000)
    except PlaywrightTimeoutError:
        print("  Warning: Health Infrastructure dropdown not ready")
        return

    await asyncio.sleep(0.5)

    print(f"  Selecting Health Infrastructure: {target_hint}")

    option_label = ""
    for _ in range(60):
        try:
            data = await page.evaluate(_READ_SUJURU_JS, {"tabId": scope})
        except Exception as exc:
            logger.warning("Health Infrastructure read failed: %s", exc)
            data = {}
        if data.get("ready") and data.get("label"):
            option_label = str(data["label"])
            break
        await asyncio.sleep(0.5)

    if not option_label:
        print("  Error: Sujuru option not loaded yet")
        return

    print(f"  Picking: {option_label}")

    shown = await _select_sujuru_with_retries(page, scope)

    await asyncio.sleep(0.2)
    if _selection_ok(shown):
        print(f"  Health Infrastructure selected: {shown}")
        logger.info("Health Infrastructure selected: %s (tab=%s)", shown, scope or "active")
    else:
        print(f"  Error: still shows '{shown or '--Select--'}' — select Sujuru manually")


select_hospital_dropdown = select_health_infrastructure
