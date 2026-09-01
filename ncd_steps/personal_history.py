"""Personal History helpers — height/weight by patient gender."""

from __future__ import annotations

import logging
import random
import re

from playwright.async_api import Page, TimeoutError as PlaywrightTimeoutError

from config import NCD_SELECTORS
from form_filler import _fill_angular_input

logger = logging.getLogger("form_automation")

HEIGHT_WEIGHT_RANGES: dict[str, dict[str, tuple[int, int]]] = {
    "male": {"height": (155, 170), "weight": (60, 75)},
    "female": {"height": (145, 155), "weight": (45, 55)},
}

_READ_GENDER_JS = """
() => {
    const findNcdmd = () => {
        if (!window.angular) return null;
        const anchors = [
            document.querySelector('.nav-tabs'),
            document.querySelector('#patient-history-main'),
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
        return null;
    };

    const ncdmd = findNcdmd();
    const code = (ncdmd?.member?.basicDetails?.gender || '').toString().trim().toUpperCase();
    if (code === 'M') return 'male';
    if (code === 'F') return 'female';
    if (code === 'T' || code === 'TG') return 'female';
    return '';
}
"""


def _gender_from_summary_text(text: str) -> str:
    if re.search(r"\|\s*Female\b", text, re.IGNORECASE):
        return "female"
    if re.search(r"\|\s*Male\b", text, re.IGNORECASE):
        return "male"
    if re.search(r"\|\s*Trans\b", text, re.IGNORECASE):
        return "female"
    return ""


async def detect_patient_gender(page: Page) -> str:
    """
    Detect patient gender from ncdmd (preferred) or Patient Summary.

    Returns:
        ``male`` or ``female``. Transgender patients default to female ranges.
    """
    from_js = str(await page.evaluate(_READ_GENDER_JS)).strip().lower()
    if from_js in ("male", "female"):
        return from_js

    summary_selector = NCD_SELECTORS.get("patient_summary", "#patientSummaryContent")
    summary = page.locator(summary_selector).first

    try:
        await summary.wait_for(state="attached", timeout=15000)
    except PlaywrightTimeoutError as exc:
        raise ValueError("Patient Summary panel not found (#patientSummaryContent)") from exc

    text = await summary.inner_text()
    from_text = _gender_from_summary_text(text)
    if from_text:
        if from_text == "female" and "trans" in text.lower():
            logger.warning("Transgender patient — using female height/weight ranges")
        return from_text

    avatar = summary.locator("img.patient-img").first
    if await avatar.count():
        src = (await avatar.get_attribute("src")) or ""
        if "female-avatar" in src.lower():
            return "female"
        if "male-avatar" in src.lower():
            return "male"

    raise ValueError("Could not detect gender from ncdmd or Patient Summary")


async def fill_height_weight_by_gender(page: Page) -> tuple[int, int, str]:
    """Fill Height (cms) and Weight (Kgs) using random values based on gender."""
    gender = await detect_patient_gender(page)
    ranges = HEIGHT_WEIGHT_RANGES[gender]

    height = random.randint(*ranges["height"])
    weight = random.randint(*ranges["weight"])

    height_selector = "input[name='height']"
    weight_selector = "input[name='weight']"

    await _fill_angular_input(page, height_selector, str(height))
    await _fill_angular_input(page, weight_selector, str(weight))

    logger.info(
        "Filled height/weight for %s: height=%d cm, weight=%d kg",
        gender,
        height,
        weight,
    )
    print(f"  Gender: {gender.title()} | Height: {height} cm | Weight: {weight} kg")
    return height, weight, gender
