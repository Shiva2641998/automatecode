"""Form filling, submission, and result detection logic."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional

from playwright.async_api import Page, TimeoutError as PlaywrightTimeoutError

from config import (
    FORM_SELECTORS,
    FORM_URL,
    LOGIN_SELECTORS,
    TIMEOUT,
    WEBSITE_PASSWORD,
    WEBSITE_URL,
    WEBSITE_USERNAME,
    build_field_config,
)

logger = logging.getLogger("form_automation")


class SubmissionStatus(str, Enum):
    """Possible outcomes for a single form submission."""

    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    VALIDATION_ERROR = "VALIDATION_ERROR"
    TIMEOUT = "TIMEOUT"


@dataclass
class SubmissionResult:
    """Result of attempting to fill and submit a form row."""

    status: SubmissionStatus
    message: str
    final_url: str
    submitted_at: str
    is_retryable: bool = False


def _utc_timestamp() -> str:
    """Return current UTC timestamp as ISO-8601 string."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _is_truthy(value: str, checked_values: Optional[list[str]] = None) -> bool:
    """Determine whether a CSV value should be treated as checked/true."""
    normalized = value.strip().lower()
    if checked_values:
        return normalized in {v.lower() for v in checked_values}
    return normalized in {"1", "true", "yes", "y", "on", "checked"}


async def _element_exists(page: Page, selector: str) -> bool:
    """Return True if at least one element matches the selector."""
    if not selector:
        return False
    try:
        return await page.locator(selector).count() > 0
    except Exception:
        return False


async def _fill_text_input(page: Page, selector: str, value: str) -> None:
    """Fill a text-like input field."""
    locator = page.locator(selector).first
    await locator.wait_for(state="visible")
    await locator.fill(value)
    logger.info("Filled text field '%s'", selector)


async def _fill_select(page: Page, selector: str, value: str) -> None:
    """Select an option in a dropdown by label or value."""
    locator = page.locator(selector).first
    await locator.wait_for(state="visible")

    try:
        await locator.select_option(label=value)
        logger.info("Selected dropdown '%s' by label '%s'", selector, value)
        return
    except Exception:
        pass

    try:
        await locator.select_option(value=value)
        logger.info("Selected dropdown '%s' by value '%s'", selector, value)
        return
    except Exception as exc:
        raise ValueError(f"Could not select option '{value}' in '{selector}': {exc}") from exc


async def _fill_checkbox(
    page: Page,
    selector: str,
    value: str,
    checked_values: Optional[list[str]] = None,
) -> None:
    """Check or uncheck a checkbox based on the CSV value."""
    locator = page.locator(selector).first
    await locator.wait_for(state="visible")
    should_check = _is_truthy(value, checked_values)

    if should_check:
        await locator.check()
        logger.info("Checked checkbox '%s'", selector)
    else:
        await locator.uncheck()
        logger.info("Unchecked checkbox '%s'", selector)


async def _fill_radio(page: Page, selector: str, value: str) -> None:
    """Select a radio button matching the given value."""
    radio = page.locator(f"{selector}[value='{value}']").first
    if await radio.count() == 0:
        radio = page.get_by_role("radio", name=re.compile(re.escape(value), re.I))
    await radio.wait_for(state="visible")
    await radio.check()
    logger.info("Selected radio '%s' with value '%s'", selector, value)


async def fill_form(page: Page, data: dict[str, Any]) -> list[str]:
    """
    Fill all configured form fields from a data row.

    Checks whether each field exists before filling. Missing values are skipped.
    Supports text inputs, dropdowns, checkboxes, and radio buttons.

    Args:
        page: Playwright page instance.
        data: Row dictionary from CSV/Excel.

    Returns:
        List of warning messages for non-fatal issues.

    Raises:
        ValueError: For unrecoverable field interaction errors.
    """
    warnings: list[str] = []
    field_config = build_field_config()

    for field_key, config in field_config.items():
        selector = config.get("selector", "")
        field_type = config.get("type", "text")
        value_column = config.get("value_column", field_key)
        value = str(data.get(value_column, "")).strip()

        if not selector:
            warning = f"Field '{field_key}' has no selector configured"
            logger.warning(warning)
            warnings.append(warning)
            continue

        if not value and field_type in ("text", "select"):
            logger.debug("Skipping empty value for field '%s'", field_key)
            continue

        if not await _element_exists(page, selector):
            warning = f"Field '{field_key}' not found (selector: {selector})"
            logger.warning(warning)
            warnings.append(warning)
            continue

        try:
            if field_type == "select":
                await _fill_select(page, selector, value)
            elif field_type == "checkbox":
                await _fill_checkbox(page, selector, value, config.get("checked_values"))
            elif field_type == "radio":
                await _fill_radio(page, selector, value)
            else:
                await _fill_text_input(page, selector, value)
        except Exception as exc:
            raise ValueError(f"Failed to fill field '{field_key}': {exc}") from exc

    return warnings


async def wait_for_session_state(page: Page, timeout: Optional[int] = None) -> str:
    """
    Wait for the eKavach Angular app to show either the login screen or an authenticated UI.

    Returns:
        ``login`` when the login form is visible, ``authenticated`` otherwise.

    Raises:
        PlaywrightTimeoutError: If neither state becomes detectable in time.
    """
    wait_ms = timeout if timeout is not None else TIMEOUT
    handle = await page.wait_for_function(
        """() => {
            const isVisible = (el) => {
                if (!el) return false;
                const style = window.getComputedStyle(el);
                if (style.display === 'none' || style.visibility === 'hidden') return false;
                return el.offsetParent !== null || el.getClientRects().length > 0;
            };

            if (isVisible(document.querySelector('#username'))) return 'login';
            if (isVisible(document.querySelector('[data-test="login-btn"]'))) return 'login';
            if (isVisible(document.querySelector('.login-wrapper'))) return 'login';
            if (isVisible(document.querySelector('.login-header'))) return 'login';

            const hash = window.location.hash || '';
            if (hash.toLowerCase().includes('login')) return 'login';

            if (
                isVisible(document.querySelector('.sidebar')) ||
                isVisible(document.querySelector('.main-sidebar')) ||
                isVisible(document.querySelector('.left-side')) ||
                isVisible(document.querySelector('nav.navbar'))
            ) {
                return 'authenticated';
            }

            if (hash.length > 2 && !hash.toLowerCase().includes('login')) {
                return 'authenticated';
            }

            const uiView = document.querySelector('[ui-view]');
            if (uiView && isVisible(uiView) && !isVisible(document.querySelector('.login-wrapper'))) {
                const text = (uiView.innerText || '').trim();
                if (text.length > 20) return 'authenticated';
            }

            return null;
        }""",
        timeout=wait_ms,
        polling=250,
    )
    return str(await handle.json_value())


async def _fill_angular_input(page: Page, selector: str, value: str) -> None:
    """Fill an input in a way that triggers AngularJS ng-model updates."""
    locator = page.locator(selector).first
    await locator.wait_for(state="visible")
    await locator.click()
    await locator.fill("")
    await locator.press_sequentially(value, delay=30)
    await locator.dispatch_event("change")
    await locator.dispatch_event("blur")


async def perform_login(page: Page) -> None:
    """
    Log in using credentials from environment variables.

    Skipped when WEBSITE_USERNAME is not set. Credentials are never logged.
    """
    if not WEBSITE_USERNAME:
        logger.debug("Login skipped — WEBSITE_USERNAME not configured")
        return

    username_selector = LOGIN_SELECTORS.get("username", "")
    password_selector = LOGIN_SELECTORS.get("password", "")
    submit_selector = LOGIN_SELECTORS.get("submit", "")

    if not all([username_selector, password_selector, submit_selector]):
        raise ValueError("Login selectors are incomplete in LOGIN_SELECTORS")

    logger.info("Performing login")

    username_field = page.locator(username_selector).first
    await username_field.wait_for(state="visible", timeout=TIMEOUT)

    await _fill_angular_input(page, username_selector, WEBSITE_USERNAME)
    await _fill_angular_input(page, password_selector, WEBSITE_PASSWORD)

    start_url = page.url
    await page.locator(submit_selector).first.click()

    try:
        await page.wait_for_function(
            """(startUrl) => {
                const error = document.querySelector('.login-form .alert-danger');
                if (error && error.offsetParent !== null) return true;
                if (window.location.href !== startUrl) return true;
                const username = document.querySelector('#username');
                return !username || username.offsetParent === null;
            }""",
            arg=start_url,
            timeout=TIMEOUT,
        )
    except PlaywrightTimeoutError as exc:
        raise PlaywrightTimeoutError("Login timed out waiting for dashboard or error message") from exc

    error_selector = LOGIN_SELECTORS.get("error", "")
    if error_selector:
        error_locator = page.locator(error_selector).first
        if await error_locator.is_visible():
            error_text = (await error_locator.inner_text()).strip()
            raise ValueError(error_text or "Login failed — invalid credentials")

    if await username_field.is_visible():
        raise ValueError("Login failed — still on login page after submit")

    logger.info("Login completed")


async def submit_form(page: Page) -> SubmissionResult:
    """Click submit and detect success or validation failure."""
    submit_selector = FORM_SELECTORS.get("submit", "")
    success_selector = FORM_SELECTORS.get("success", "")
    error_selector = FORM_SELECTORS.get("error", "")

    if not submit_selector:
        return SubmissionResult(
            status=SubmissionStatus.FAILED,
            message="Submit selector is not configured",
            final_url=page.url,
            submitted_at=_utc_timestamp(),
            is_retryable=False,
        )

    if not await _element_exists(page, submit_selector):
        return SubmissionResult(
            status=SubmissionStatus.FAILED,
            message=f"Submit button not found (selector: {submit_selector})",
            final_url=page.url,
            submitted_at=_utc_timestamp(),
            is_retryable=False,
        )

    submitted_at = _utc_timestamp()
    logger.info("Clicking submit button")

    try:
        await page.locator(submit_selector).first.click()
    except PlaywrightTimeoutError as exc:
        return SubmissionResult(
            status=SubmissionStatus.TIMEOUT,
            message=f"Timeout clicking submit: {exc}",
            final_url=page.url,
            submitted_at=submitted_at,
            is_retryable=True,
        )
    except Exception as exc:
        return SubmissionResult(
            status=SubmissionStatus.FAILED,
            message=f"Unexpected error clicking submit: {exc}",
            final_url=page.url,
            submitted_at=submitted_at,
            is_retryable=True,
        )

    try:
        await page.wait_for_load_state("networkidle", timeout=10000)
    except PlaywrightTimeoutError:
        logger.debug("Network did not reach idle state after submit; continuing")

    final_url = page.url

    if error_selector and await _element_exists(page, error_selector):
        error_text = await _get_visible_text(page, error_selector)
        return SubmissionResult(
            status=SubmissionStatus.VALIDATION_ERROR,
            message=error_text or "Form validation error detected",
            final_url=final_url,
            submitted_at=submitted_at,
            is_retryable=False,
        )

    if success_selector:
        try:
            await page.locator(success_selector).first.wait_for(state="visible", timeout=10000)
            success_text = await _get_visible_text(page, success_selector)
            return SubmissionResult(
                status=SubmissionStatus.SUCCESS,
                message=success_text or "Form submitted successfully",
                final_url=final_url,
                submitted_at=submitted_at,
                is_retryable=False,
            )
        except PlaywrightTimeoutError:
            return SubmissionResult(
                status=SubmissionStatus.TIMEOUT,
                message=f"Success indicator not found (selector: {success_selector})",
                final_url=final_url,
                submitted_at=submitted_at,
                is_retryable=True,
            )

    logger.info("No success selector configured; assuming submission succeeded")
    return SubmissionResult(
        status=SubmissionStatus.SUCCESS,
        message="Form submitted (no success selector configured)",
        final_url=final_url,
        submitted_at=submitted_at,
        is_retryable=False,
    )


async def _get_visible_text(page: Page, selector: str) -> str:
    """Return trimmed inner text from the first matching visible element."""
    try:
        return (await page.locator(selector).first.inner_text()).strip()
    except Exception:
        return ""


async def process_row(
    page: Page,
    data: dict[str, Any],
    form_url: str,
    login_url: Optional[str] = None,
) -> SubmissionResult:
    """Navigate to the form, fill it, and submit for a single data row."""
    try:
        target_login_url = login_url or WEBSITE_URL
        await page.goto(target_login_url, wait_until="domcontentloaded")
        await perform_login(page)

        target_form_url = form_url or FORM_URL or target_login_url
        if target_form_url.rstrip("/") != target_login_url.rstrip("/"):
            logger.info("Navigating to form URL")
            await page.goto(target_form_url, wait_until="domcontentloaded")

        warnings = await fill_form(page, data)
        result = await submit_form(page)

        if warnings and result.status == SubmissionStatus.SUCCESS:
            result.message = f"{result.message}; warnings: {'; '.join(warnings)}"

        return result

    except PlaywrightTimeoutError as exc:
        return SubmissionResult(
            status=SubmissionStatus.TIMEOUT,
            message=str(exc),
            final_url=page.url,
            submitted_at=_utc_timestamp(),
            is_retryable=True,
        )
    except ValueError as exc:
        return SubmissionResult(
            status=SubmissionStatus.VALIDATION_ERROR,
            message=str(exc),
            final_url=page.url,
            submitted_at=_utc_timestamp(),
            is_retryable=False,
        )
    except Exception as exc:
        return SubmissionResult(
            status=SubmissionStatus.FAILED,
            message=f"Unexpected browser error: {exc}",
            final_url=page.url,
            submitted_at=_utc_timestamp(),
            is_retryable=True,
        )
