"""Interactive NCD Enrollment workflow for eKavach imtecho-ui."""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass
from typing import Any, Optional

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Page, TimeoutError as PlaywrightTimeoutError

from config import (
    NCD_ENROLLMENT_URL,
    NCD_MANUAL_LOGIN,
    NCD_SELECTORS,
    NCD_SKIP_LOGIN,
    TIMEOUT,
    WEBSITE_PASSWORD,
    WEBSITE_URL,
    WEBSITE_USERNAME,
    validate_ekavach_url_hosts,
)
from form_filler import perform_login, wait_for_session_state
from ncd_steps import NCD_MEMBER_DETAIL_STEPS
from ncd_steps.runner import run_all_steps
from ncd_steps.tab_state import is_member_detail_page, member_detail_key, read_tab_state

logger = logging.getLogger("form_automation")


@dataclass
class NcdMember:
    """Member row from the NCD Enrollment user list."""

    index: int
    name: str
    ekavach_id: str
    hof_name: str
    mobile: str
    row_index: int


async def prompt_operator(message: str) -> str:
    """Prompt the operator in the terminal."""
    print(message, end="", flush=True)
    return await asyncio.to_thread(input, "")


async def is_login_page_visible(page: Page) -> bool:
    """Quick check whether the login form is currently visible."""
    login_locator = page.locator(
        "#username, [data-test='login-btn'], .login-wrapper, .login-header"
    ).first
    try:
        return await login_locator.is_visible()
    except Exception:
        return False


async def ensure_logged_in(page: Page, manual_login: bool = False) -> None:
    """Detect session state, log in if needed, or continue when already logged in."""
    validate_ekavach_url_hosts()
    logger.info("Opening eKavach and checking login status...")
    print("Checking login status...")
    try:
        await page.goto(WEBSITE_URL, wait_until="domcontentloaded")
    except PlaywrightError as exc:
        if "ERR_CERT" in str(exc):
            raise ValueError(
                "Could not open eKavach (SSL certificate error). "
                "Set BROWSER_IGNORE_HTTPS_ERRORS=true in .env (then restart), "
                "or change WEBSITE_URL to the URL that works in Chrome "
                "(e.g. ekavach.nhm.up.gov.in — use the same host for NCD_ENROLLMENT_URL)."
            ) from exc
        raise

    try:
        session_state = await wait_for_session_state(page)
    except PlaywrightTimeoutError as exc:
        raise ValueError(
            "Could not detect login state — the page may still be loading. Please retry."
        ) from exc

    if session_state == "authenticated":
        logger.info("Already logged in — continuing to NCD workflow")
        print("Already logged in.")
        return

    print("Login page detected — starting login...")
    logger.info("Login required")

    use_manual = manual_login or NCD_MANUAL_LOGIN
    if use_manual:
        print("\n>>> Log in manually in the browser window.")
        await prompt_operator(">>> Press Enter after you are logged in... ")
        if await is_login_page_visible(page):
            raise ValueError("Login page still visible — please log in and retry")
        logger.info("Manual login confirmed")
        print("Login successful.")
        return

    if NCD_SKIP_LOGIN:
        raise ValueError("Login required but NCD_SKIP_LOGIN=true")

    if not WEBSITE_USERNAME or not WEBSITE_PASSWORD:
        raise ValueError(
            "eKavach login not configured. Edit .env in this folder and set:\n"
            "  WEBSITE_USERNAME=your_ekavach_username\n"
            "  WEBSITE_PASSWORD=your_ekavach_password\n"
            "(setup copies .env.example → .env with empty values — you must fill them in)"
        )

    await perform_login(page)

    session_state = await wait_for_session_state(page)
    if session_state != "authenticated":
        raise ValueError(
            "Login failed — still on login page. "
            "Check credentials in .env or run: python run_ncd.py --headed --manual-login"
        )

    print("Login successful.")


async def navigate_to_ncd_enrollment(page: Page) -> None:
    """Open NCD Enrollment via sidebar or direct hash URL."""
    logger.info("Navigating to NCD Enrollment")

    try:
        ncd_link = page.locator(NCD_SELECTORS["sidebar_ncd"]).first
        if await ncd_link.is_visible(timeout=5000):
            await ncd_link.click()
            enrollment_link = page.locator(NCD_SELECTORS["sidebar_enrollment"]).first
            await enrollment_link.wait_for(state="visible", timeout=TIMEOUT)
            await enrollment_link.click()
            await page.wait_for_load_state("networkidle", timeout=15000)
            return
    except PlaywrightTimeoutError:
        logger.info("Sidebar navigation unavailable — using direct URL")

    await page.goto(NCD_ENROLLMENT_URL, wait_until="domcontentloaded")
    try:
        await page.wait_for_load_state("networkidle", timeout=15000)
    except PlaywrightTimeoutError:
        logger.debug("Network idle timeout after opening NCD Enrollment")


async def wait_for_members_table(page: Page) -> None:
    """Wait until the member list table is visible."""
    if await is_login_page_visible(page):
        raise ValueError("Still on login page — automatic login may have failed. Check credentials in .env")

    table_selector = NCD_SELECTORS["members_table"]
    await page.locator(table_selector).first.wait_for(state="visible", timeout=TIMEOUT)
    logger.info("NCD Enrollment member list loaded")


async def read_members_from_table(page: Page) -> list[NcdMember]:
    """Read visible member rows from the NCD Enrollment table."""
    rows = page.locator(NCD_SELECTORS["members_table"])
    row_count = await rows.count()
    members: list[NcdMember] = []

    for row_index in range(row_count):
        row = rows.nth(row_index)
        row_text = (await row.inner_text()).strip()
        if not row_text or "No Members" in row_text or "No Record Found" in row_text:
            continue

        cells = row.locator("td")
        if await cells.count() < 2:
            continue

        name = (await cells.nth(0).inner_text()).strip()
        ekavach_id = re.sub(r"\s+", " ", (await cells.nth(1).inner_text()).strip())
        hof_name = (await cells.nth(2).inner_text()).strip() if await cells.count() > 2 else ""
        mobile = (await cells.nth(7).inner_text()).strip() if await cells.count() > 7 else ""

        members.append(
            NcdMember(
                index=len(members) + 1,
                name=name,
                ekavach_id=ekavach_id,
                hof_name=hof_name,
                mobile=mobile,
                row_index=row_index,
            )
        )

    if not members:
        raise ValueError("No members found in the NCD Enrollment table")

    return members


def display_members(members: list[NcdMember]) -> None:
    """Print members to the terminal for operator selection."""
    print("\n" + "=" * 72)
    print("NCD ENROLLMENT — SELECT A USER")
    print("=" * 72)
    for member in members:
        print(
            f"  [{member.index}] {member.name:<28} | Ekavach: {member.ekavach_id:<14} | "
            f"HOF: {member.hof_name:<18} | Mobile: {member.mobile}"
        )
    print("=" * 72)


async def prompt_member_selection(members: list[NcdMember]) -> Optional[NcdMember]:
    """Ask the operator to choose one member, or return None to exit the loop."""
    display_members(members)

    while True:
        choice = (
            await prompt_operator("\nEnter user number to enroll (or 'q' to quit): ")
        ).strip()
        if choice.lower() in {"q", "quit", "exit"}:
            return None

        if choice.isdigit():
            selected = next((member for member in members if member.index == int(choice)), None)
            if selected:
                logger.info("Operator selected user %s (%s)", selected.name, selected.ekavach_id)
                return selected

        print(f"Invalid choice '{choice}'. Enter a number between 1 and {len(members)}.")


async def is_member_detail_screen(page: Page) -> bool:
    """Return True when the NCD Member Detail tab bar is visible."""
    return await is_member_detail_page(page)


async def reset_after_enrollment(list_page: Page, enrollment_page: Page | None = None) -> None:
    """Close Member Detail / referral tabs and return focus to the enrollment list."""
    closed = 0
    for candidate in list_page.context.pages:
        if candidate.is_closed() or candidate == list_page:
            continue
        try:
            url = (candidate.url or "").lower()
            if (
                "ncdmember" in url
                or "referred" in url
                or await is_member_detail_page(candidate)
            ):
                await candidate.close()
                closed += 1
                logger.info("Closed tab after enrollment: %s", candidate.url)
        except Exception as exc:
            logger.debug("Could not close tab: %s", exc)

    if enrollment_page and enrollment_page != list_page and not enrollment_page.is_closed():
        try:
            await enrollment_page.close()
            closed += 1
        except Exception:
            pass

    if closed:
        print(f"  Closed {closed} tab(s) — back to enrollment list")

    await ensure_members_list_ready(list_page)


async def wait_for_user_to_open_member_detail(
    list_page: Page,
    finished_member_ids: set[str] | None = None,
) -> Page:
    """
    Wait until the operator opens a new NCD Member Detail screen.

    Opens via Examine -> Perform Screening / Fill CBAC (new tab or same tab).
    Skips member IDs already completed in this session.
    """
    done = finished_member_ids if finished_member_ids is not None else set()

    print("\n" + "=" * 72)
    print("SELECT NEXT USER IN BROWSER")
    print("=" * 72)
    print("  1. On NCD Enrollment list, click Examine on a user")
    print("  2. Click Perform Screening or Fill CBAC")
    print("  3. Automation starts when Member Detail opens")
    print("=" * 72)
    print("\nWaiting for NCD Member Detail screen...")
    logger.info("Waiting for operator to open NCD Member Detail from UI")

    await list_page.bring_to_front()

    poll_interval = 0.5
    status_interval = 30.0
    elapsed = 0.0
    known_pages = {id(p) for p in list_page.context.pages if not p.is_closed()}

    while True:
        for candidate in list_page.context.pages:
            if candidate.is_closed():
                continue
            if not await is_member_detail_page(candidate):
                continue

            member_id = member_detail_key(candidate.url)
            if member_id and member_id in done:
                continue

            is_new_tab = id(candidate) not in known_pages
            is_new_member = bool(member_id and member_id not in done)
            is_first_user = not done

            if is_new_tab or is_new_member or is_first_user:
                logger.info("Member Detail detected: %s", candidate.url)
                print("Member Detail screen detected — starting automation.")
                return candidate

        await asyncio.sleep(poll_interval)
        elapsed += poll_interval
        if elapsed >= status_interval:
            print("  Still waiting — select a user from the list...")
            elapsed = 0.0


async def open_member_enrollment(page: Page, member: NcdMember) -> Page:
    """Open the selected member's enrollment form (may open a new browser tab)."""
    row = page.locator(NCD_SELECTORS["members_table"]).nth(member.row_index)
    examine_button = row.locator(NCD_SELECTORS["examine_button"]).first

    if not await examine_button.is_visible():
        raise ValueError(f"Examine button not found for user {member.name}")

    await examine_button.click()
    perform_screening = page.locator(NCD_SELECTORS["perform_screening"]).first
    fill_cbac = page.locator(NCD_SELECTORS["fill_cbac"]).first

    target_action = perform_screening if await perform_screening.is_visible() else fill_cbac
    if not await target_action.is_visible():
        raise ValueError(f"No enrollment action available for user {member.name}")

    action_name = "Perform Screening" if target_action == perform_screening else "Fill CBAC"
    logger.info("Opening '%s' for %s", action_name, member.name)

    async with page.context.expect_page(timeout=TIMEOUT) as popup_info:
        await target_action.click()

    enrollment_page = await popup_info.value
    await enrollment_page.wait_for_load_state("domcontentloaded")
    logger.info("Enrollment form opened in new tab")
    return enrollment_page


async def get_active_tab_name(page: Page) -> str:
    """Return the label of the currently active form tab."""
    try:
        return (await page.locator(NCD_SELECTORS["active_tab"]).first.inner_text()).strip()
    except Exception:
        return ""


async def collect_review_summary(page: Page) -> str:
    """Collect visible summary text for operator confirmation."""
    parts: list[str] = []
    active_tab = await get_active_tab_name(page)
    if active_tab:
        parts.append(f"Active tab: {active_tab}")

    headings = page.locator(".patient-summary-heading, .card-title h4, .card-title .text")
    for index in range(min(await headings.count(), 5)):
        text = (await headings.nth(index).inner_text()).strip()
        if text:
            parts.append(text)

    url = page.url
    parts.append(f"URL: {url}")
    return "\n".join(parts)


async def detect_success(page: Page) -> tuple[bool, str]:
    """Check for success or error indicators after submission."""
    error = page.locator(NCD_SELECTORS["error_toast"]).first
    if await error.is_visible():
        return False, (await error.inner_text()).strip() or "Enrollment error detected"

    success = page.locator(NCD_SELECTORS["success_toast"]).first
    if await success.is_visible():
        return True, (await success.inner_text()).strip() or "Enrollment completed successfully"

    return True, "Enrollment submitted — no explicit success toast detected"


async def process_form_pages(page: Page, form_data: dict[str, Any]) -> None:
    """Backward-compatible wrapper — runs all Member Detail steps."""
    await run_all_steps(page, NCD_MEMBER_DETAIL_STEPS, form_data)


async def ensure_members_list_ready(page: Page) -> None:
    """Focus the enrollment list; navigate only if the table is not already visible."""
    await page.bring_to_front()
    table = page.locator(NCD_SELECTORS["members_table"]).first
    try:
        if await table.is_visible(timeout=1000):
            logger.info("NCD Enrollment list already visible")
            return
    except Exception:
        pass
    await navigate_to_ncd_enrollment(page)
    await wait_for_members_table(page)


async def enroll_from_member_detail_page(
    list_page: Page,
    enrollment_page: Page,
    form_data: dict[str, Any],
) -> tuple[bool, str, str]:
    """Run all 7 steps; COPD Save & Continue marks this user complete."""
    member_id = member_detail_key(enrollment_page.url)
    try:
        await run_all_steps(
            enrollment_page,
            NCD_MEMBER_DETAIL_STEPS,
            form_data,
            fresh_user=True,
        )

        completed = not await is_member_detail_page(enrollment_page)
        if completed:
            message = "Enrollment completed — COPD saved (Step 7)"
        else:
            state = await read_tab_state(enrollment_page, timeout_seconds=2, fast=True)
            if state.submitted.get("copd-main"):
                message = "Enrollment completed — COPD saved (Step 7)"
            else:
                message = "Enrollment steps finished — verify COPD was saved"

        print("\n" + "=" * 72)
        print("USER COMPLETE — READY FOR NEXT")
        print("=" * 72)
        print(f"\n{message}")
        print("Pick the next user from the NCD Enrollment list.")

        return True, message, member_id
    finally:
        await reset_after_enrollment(list_page, enrollment_page)


async def submit_enrollment(page: Page) -> tuple[bool, str]:
    """Submit the final enrollment form when a button exists."""
    submit = page.locator(NCD_SELECTORS["final_submit"]).first
    panel = page.locator(NCD_SELECTORS["active_tab_panel"])
    save = panel.locator(
        ".btn-primary:has-text('Save'), button:has-text('Save & Continue'), div.btn-primary:has-text('Save')"
    ).first

    if await submit.is_visible():
        logger.info("Clicking final submit button")
        print("  Clicking final submit...")
        await submit.click()
    elif await save.count() and await save.is_visible() and not await save.is_disabled():
        logger.info("Final submit not found — clicking Save & Continue on active tab")
        print("  Clicking Save & Continue on final tab...")
        await save.click()
    else:
        state = await read_tab_state(page)
        if state.submitted.get("copd-main"):
            logger.info("COPD already saved — no separate final submit required")
            return True, "Enrollment completed — all tabs saved"
        logger.info("No final submit button — treating workflow as complete")
        return True, "Enrollment completed — no final submit button required"

    try:
        await page.wait_for_load_state("networkidle", timeout=15000)
    except PlaywrightTimeoutError:
        pass

    return await detect_success(page)


async def refresh_members_list(page: Page) -> list[NcdMember]:
    """Navigate back to NCD Enrollment and reload the member table."""
    await navigate_to_ncd_enrollment(page)
    await wait_for_members_table(page)
    return await read_members_from_table(page)


async def enroll_single_user(list_page: Page, member: NcdMember, form_data: dict[str, Any]) -> tuple[bool, str]:
    """Run enrollment by automating Examine click (legacy terminal selection flow)."""
    enrollment_page = await open_member_enrollment(list_page, member)
    success, message, _member_id = await enroll_from_member_detail_page(
        list_page, enrollment_page, form_data
    )
    return success, message


async def run_ncd_session(
    form_data: Optional[dict[str, Any]] = None,
    headless: bool = False,
    manual_login: bool = False,
) -> int:
    """
    Single browser session: login check once, then loop user selection + enrollment.

    Returns exit code 0 when the operator exits normally, 1 if any enrollment failed.
    """
    from browser import BrowserManager

    data = form_data or {}
    processed_count = 0
    failure_count = 0
    finished_member_ids: set[str] = set()

    async with BrowserManager(headless=headless) as browser_manager:
        page = browser_manager.page
        assert page is not None

        print("\n=== eKavach NCD Enrollment Automation ===\n")
        await ensure_logged_in(page, manual_login=manual_login)
        await navigate_to_ncd_enrollment(page)
        await wait_for_members_table(page)

        while True:
            enrollment_page = await wait_for_user_to_open_member_detail(
                page,
                finished_member_ids=finished_member_ids,
            )

            print("Starting NCD Member Detail form automation (Step 1 → 7)...")
            success, message, member_id = await enroll_from_member_detail_page(
                page, enrollment_page, data
            )
            if member_id:
                finished_member_ids.add(member_id)
            processed_count += 1

            if success:
                logger.info("Enrollment completed: %s", message)
                print(f"\nSUCCESS: {message}")
            else:
                failure_count += 1
                logger.error("Enrollment failed: %s", message)
                print(f"\nFAILED: {message}")

            print("\nWorkflow reset — select the next user when ready.")

    if processed_count == 0:
        print("\nNo users processed.")
        return 0

    print(f"\nSession complete: {processed_count} user(s) processed, {failure_count} failed.")
    return 1 if failure_count else 0


async def run_ncd_enrollment(
    form_data: Optional[dict[str, Any]] = None,
    headless: bool = False,
    manual_login: bool = False,
) -> int:
    """Backward-compatible alias for a single NCD session loop."""
    return await run_ncd_session(
        form_data=form_data,
        headless=headless,
        manual_login=manual_login,
    )
