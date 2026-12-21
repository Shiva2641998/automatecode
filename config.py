"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, TypedDict
from urllib.parse import urlparse

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


class FieldConfig(TypedDict, total=False):
    """Configuration for non-text form fields."""

    type: str
    selector: str
    value_column: str
    checked_values: list[str]


# ---------------------------------------------------------------------------
# CSS selectors — customize these for your target website
# ---------------------------------------------------------------------------
FORM_SELECTORS: dict[str, str] = {
    "name": "#name",
    "email": "#email",
    "phone": "#phone",
    "address": "#address",
    "submit": "button[type='submit']",
    "success": ".success-message",
    "error": ".error-message",
}

# Override field types here (select, checkbox, radio).
# Example:
# FIELD_CONFIG = {
#     "country": {"type": "select", "selector": "#country", "value_column": "country"},
#     "terms": {
#         "type": "checkbox",
#         "selector": "#terms",
#         "value_column": "accept_terms",
#         "checked_values": ["yes", "true", "1"],
#     },
#     "gender": {"type": "radio", "selector": "input[name='gender']", "value_column": "gender"},
# }
FIELD_CONFIG: dict[str, FieldConfig] = {}

# eKavach (imtecho-ui) login selectors — from app/login/views/login.html
LOGIN_SELECTORS: dict[str, str] = {
    "username": "#username",
    "password": "#password",
    "submit": "button[data-test='login-btn']",
    "error": ".login-form .alert-danger",
    "success": ".sidebar, .main-sidebar, #sidebar, .navbar, [ui-view] .dashboard",
}

# Login page URL (eKavach imtecho-ui entry point)
WEBSITE_URL: str = os.getenv(
    "WEBSITE_URL",
    "https://ekavach.upnrhm.gov.in/imtecho-ui/",
)
# Optional: direct URL/hash route to the data-entry form AFTER login.
# Example: https://ekavach.upnrhm.gov.in/imtecho-ui/#/techo/manage/some-form
FORM_URL: str = os.getenv("FORM_URL", "")

WEBSITE_USERNAME: str = os.getenv("WEBSITE_USERNAME", "")
WEBSITE_PASSWORD: str = os.getenv("WEBSITE_PASSWORD", "")

BROWSER_TYPE: str = os.getenv("BROWSER_TYPE", "chromium").lower()
HEADLESS: bool = os.getenv("HEADLESS", "false").lower() in ("true", "1", "yes")
# eKavach often presents cert/name mismatches; required for Playwright on some networks
BROWSER_IGNORE_HTTPS_ERRORS: bool = os.getenv("BROWSER_IGNORE_HTTPS_ERRORS", "true").lower() in (
    "true",
    "1",
    "yes",
)
TIMEOUT: int = int(os.getenv("TIMEOUT", "30000"))
SUBMISSION_DELAY: float = float(os.getenv("SUBMISSION_DELAY", "2"))
MAX_RETRIES: int = int(os.getenv("MAX_RETRIES", "2"))

# ---------------------------------------------------------------------------
# NCD Enrollment workflow (eKavach imtecho-ui)
# ---------------------------------------------------------------------------
NCD_ENROLLMENT_URL: str = os.getenv(
    "NCD_ENROLLMENT_URL",
    "https://ekavach.upnrhm.gov.in/imtecho-ui/#/techo/ncd/members",
)
NCD_TOP_DROPDOWN_VALUE: str = os.getenv("NCD_TOP_DROPDOWN_VALUE", "Sujuru II")
NCD_SKIP_LOGIN: bool = os.getenv("NCD_SKIP_LOGIN", "false").lower() in ("true", "1", "yes")
NCD_MANUAL_LOGIN: bool = os.getenv("NCD_MANUAL_LOGIN", "false").lower() in ("true", "1", "yes")
# true = automation clicks Save & Continue after NCD_SAVE_CONTINUE_DELAY seconds
# false = wait until you click Save & Continue in the browser
NCD_AUTO_SAVE_CONTINUE: bool = os.getenv("NCD_AUTO_SAVE_CONTINUE", "true").lower() in (
    "true",
    "1",
    "yes",
)
NCD_SAVE_CONTINUE_DELAY: float = float(
    os.getenv("NCD_SAVE_CONTINUE_DELAY", os.getenv("SUBMISSION_DELAY", "3"))
)
# Seconds to wait after Member Detail opens before auto-detecting the start tab
NCD_START_TAB_DELAY: float = float(os.getenv("NCD_START_TAB_DELAY", "2"))
# Retry a stuck step after re-detecting the tab (default 5 attempts)
NCD_STEP_MAX_RETRIES: int = int(os.getenv("NCD_STEP_MAX_RETRIES", "5"))
# Seconds after final Save & Continue before closing the Member Detail tab
NCD_POST_SUBMIT_CLOSE_DELAY: float = float(os.getenv("NCD_POST_SUBMIT_CLOSE_DELAY", "2"))


def validate_ekavach_url_hosts() -> None:
    """Ensure login and NCD URLs use the same eKavach host (cookies/session)."""
    login_host = urlparse(WEBSITE_URL).netloc.lower()
    ncd_host = urlparse(NCD_ENROLLMENT_URL).netloc.lower()
    if login_host and ncd_host and login_host != ncd_host:
        raise ValueError(
            f"WEBSITE_URL uses {login_host} but NCD_ENROLLMENT_URL uses {ncd_host}. "
            "Point both to the same portal (e.g. ekavach.upnrhm.gov.in)."
        )


NCD_SELECTORS: dict[str, str] = {
    "sidebar_ncd": "a:has-text('NCD')",
    "sidebar_enrollment": "a:has-text('NCD Enrollment')",
    "members_table": "table.header-fixed tbody tr",
    "patient_name_cell": "td:first-child",
    "ekavach_id_cell": "td:nth-child(2)",
    "examine_button": "button.dropdown-toggle:has-text('Examine')",
    "perform_screening": "a.dropdown-item:has-text('Perform Screening')",
    "fill_cbac": "a.dropdown-item:has-text('Fill CBAC')",
    "hospital_dropdown": "select[name='hospital']",
    "health_infrastructure_dropdown": "select[name='hospital']",
    "active_tab_panel": ".tab-pane.active",
    "patient_summary": "#patientSummaryContent",
    "save_continue": ".tab-pane.active .btn-primary:has-text('Save'), button:has-text('Save & Continue')",
    "active_tab": ".nav-tabs li.active a.nav-link",
    "review_panel": "#patient-history-main, .patient-summary-heading",
    "success_toast": "#toast-container .toast-success, .toast-success",
    "error_toast": "#toast-container .toast-error, .toast-error, .alert-danger",
    "final_submit": "button:has-text('Submit'), button:has-text('Complete'), button:has-text('Finish')",
    "confirm_action_yes": "[data-test='confimation-modal-yes-btn']",
    "confirm_action_modal": ".modal.in, .modal.show",
}

# NCD Member Detail steps are defined in ncd_steps/ (one file per tab).
# Edit step_01_personal_history.py through step_07_copd.py to add field keys.

INPUT_DIR = BASE_DIR / "input"
OUTPUT_DIR = BASE_DIR / "output"
LOGS_DIR = BASE_DIR / "logs"
SCREENSHOTS_DIR = LOGS_DIR / "screenshots"

RESULTS_COLUMNS = [
    "row_number",
    "name",
    "email",
    "status",
    "message",
    "submitted_at",
    "final_url",
]


def get_field_keys() -> list[str]:
    """Return form field keys excluding meta selectors."""
    excluded = {"submit", "success", "error"}
    return [key for key in FORM_SELECTORS if key not in excluded]


def build_field_config() -> dict[str, dict[str, Any]]:
    """Build merged field configuration from FORM_SELECTORS and FIELD_CONFIG."""
    merged: dict[str, dict[str, Any]] = {}
    for key in get_field_keys():
        if key in FIELD_CONFIG:
            entry = dict(FIELD_CONFIG[key])
            entry.setdefault("selector", FORM_SELECTORS.get(key, entry.get("selector", "")))
            entry.setdefault("type", "text")
            entry.setdefault("value_column", key)
            merged[key] = entry
        else:
            merged[key] = {
                "type": "text",
                "selector": FORM_SELECTORS[key],
                "value_column": key,
            }
    return merged
