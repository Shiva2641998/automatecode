"""Unified entry point: login check + NCD enrollment loop."""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import pandas as pd

from browser import BrowserManager
from config import (
    FORM_URL,
    HEADLESS,
    INPUT_DIR,
    MAX_RETRIES,
    OUTPUT_DIR,
    RESULTS_COLUMNS,
    SCREENSHOTS_DIR,
    SUBMISSION_DELAY,
    WEBSITE_URL,
)
from data_loader import load_data
from form_filler import SubmissionStatus, process_row
from logger import setup_logger
from ncd_enrollment import run_ncd_session

logger = setup_logger()


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    """Parse unified CLI arguments."""
    parser = argparse.ArgumentParser(
        description="eKavach automation — login check + NCD enrollment loop (default).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Default workflow (NCD mode):
  1. Open eKavach and check login (auto-login if needed)
  2. Navigate to NCD Enrollment
  3. You select a user in the browser (Examine -> Perform Screening)
  4. Automation fills the Member Detail form steps
  5. Ask to enroll another user (loops until you quit)

Examples:
  python main.py
  python main.py --headed
  python main.py --manual-login
  python main.py --mode batch --input input/data.csv
        """,
    )
    parser.add_argument(
        "--mode",
        choices=["ncd", "batch"],
        default="ncd",
        help="Run mode: ncd (default, interactive loop) or batch (CSV form fill)",
    )
    parser.add_argument(
        "--input",
        "-i",
        default=str(INPUT_DIR / "ncd_enrollment.csv"),
        help="NCD: field values CSV (default: input/ncd_enrollment.csv). Batch: required data file.",
    )
    parser.add_argument(
        "--output",
        "-o",
        default=str(OUTPUT_DIR / "results.csv"),
        help="Batch mode only: output results CSV",
    )
    parser.add_argument("--headless", action="store_true", help="Run browser in headless mode")
    parser.add_argument("--headed", action="store_true", help="Run browser in headed mode")
    parser.add_argument(
        "--manual-login",
        action="store_true",
        help="Pause for manual login if not already logged in",
    )
    parser.add_argument(
        "--no-input-file",
        action="store_true",
        help="NCD mode: skip CSV field values and use config defaults only",
    )
    parser.add_argument("--url", default=None, help="Batch mode: override form URL")
    parser.add_argument(
        "--delay",
        type=float,
        default=None,
        help=f"Batch mode: delay between rows (default: {SUBMISSION_DELAY})",
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=None,
        help=f"Batch mode: max retries (default: {MAX_RETRIES})",
    )
    return parser.parse_args(argv)


def resolve_headless(args: argparse.Namespace) -> bool:
    """Determine headless mode from CLI flags and config."""
    if args.headless:
        return True
    if args.headed:
        return False
    return HEADLESS


def load_ncd_form_data(input_path: str, use_file: bool) -> dict[str, Any]:
    """Load optional NCD form field values from CSV (first row)."""
    if not use_file:
        return {}

    path = Path(input_path)
    if not path.exists():
        logger.warning("Input file not found (%s) — using config defaults only", path)
        return {}

    rows = load_data(path)
    return rows[0] if rows else {}


async def save_screenshot(page, row_number: int) -> Path:
    """Save a failure screenshot with row number and timestamp."""
    SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = SCREENSHOTS_DIR / f"row_{row_number}_{timestamp}.png"
    await page.screenshot(path=str(path), full_page=True)
    logger.info("Screenshot saved: %s", path)
    return path


def build_result_record(
    row_number: int,
    data: dict[str, Any],
    status: SubmissionStatus,
    message: str,
    submitted_at: str,
    final_url: str,
) -> dict[str, Any]:
    """Build a single batch-mode results row."""
    return {
        "row_number": row_number,
        "name": data.get("name", ""),
        "email": data.get("email", ""),
        "status": status.value,
        "message": message,
        "submitted_at": submitted_at,
        "final_url": final_url,
    }


async def run_batch_mode(
    input_path: str,
    output_path: str,
    form_url: str,
    headless: bool,
    submission_delay: float,
    max_retries: int,
) -> int:
    """Process CSV/Excel rows in batch mode."""
    rows = load_data(input_path)
    logger.info("Loaded %d row(s) from %s", len(rows), input_path)

    results: list[dict[str, Any]] = []
    failure_count = 0

    async with BrowserManager(headless=headless) as browser_manager:
        page = browser_manager.page
        assert page is not None

        for index, row in enumerate(rows, start=1):
            logger.info("Processing row %d", index)
            attempt = 0
            final_result = None

            while attempt <= max_retries:
                if attempt > 0:
                    logger.info("Retrying row %d (attempt %d/%d)", index, attempt, max_retries)

                result = await process_row(page, row, form_url, login_url=WEBSITE_URL)
                final_result = result

                if result.status == SubmissionStatus.SUCCESS:
                    logger.info("Form submitted successfully")
                    break

                if not result.is_retryable or attempt >= max_retries:
                    logger.error("Row %d failed: %s", index, result.message)
                    await save_screenshot(page, index)
                    break

                attempt += 1
                await asyncio.sleep(submission_delay)

            assert final_result is not None
            results.append(
                build_result_record(
                    row_number=index,
                    data=row,
                    status=final_result.status,
                    message=final_result.message,
                    submitted_at=final_result.submitted_at,
                    final_url=final_result.final_url,
                )
            )

            if final_result.status != SubmissionStatus.SUCCESS:
                failure_count += 1

            if index < len(rows):
                await asyncio.sleep(submission_delay)

    output_file = Path(output_path)
    output_file.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(results, columns=RESULTS_COLUMNS).to_csv(output_file, index=False)
    logger.info("Results saved to %s", output_file)
    return 1 if failure_count else 0


def main(argv: Optional[list[str]] = None) -> int:
    """Program entry point."""
    args = parse_args(argv)
    headless = resolve_headless(args)

    try:
        if args.mode == "ncd":
            form_data = load_ncd_form_data(args.input, not args.no_input_file)
            logger.info("Starting unified NCD session (login check + user loop)")
            logger.info("Headless: %s", headless)
            return asyncio.run(
                run_ncd_session(
                    form_data=form_data,
                    headless=headless,
                    manual_login=args.manual_login,
                )
            )

        if not args.input:
            logger.error("Batch mode requires --input")
            return 1

        form_url = args.url or FORM_URL or WEBSITE_URL
        submission_delay = args.delay if args.delay is not None else SUBMISSION_DELAY
        max_retries = args.retries if args.retries is not None else MAX_RETRIES

        return asyncio.run(
            run_batch_mode(
                input_path=args.input,
                output_path=args.output,
                form_url=form_url,
                headless=headless,
                submission_delay=submission_delay,
                max_retries=max_retries,
            )
        )
    except KeyboardInterrupt:
        logger.warning("Interrupted by user")
        print("\nCancelled.")
        return 130
    except FileNotFoundError as exc:
        logger.error(str(exc))
        return 1
    except ValueError as exc:
        logger.error(str(exc))
        print(f"\nERROR: {exc}")
        return 1
    except Exception as exc:
        logger.exception("Unexpected error: %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
