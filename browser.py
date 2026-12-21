"""Playwright browser lifecycle management."""

from __future__ import annotations

import logging
from typing import Optional

from playwright.async_api import Browser, BrowserContext, Page, Playwright, async_playwright

from config import BROWSER_IGNORE_HTTPS_ERRORS, BROWSER_TYPE, HEADLESS, TIMEOUT, WEBSITE_URL

logger = logging.getLogger("form_automation")


class BrowserManager:
    """Async context manager that launches and cleanly shuts down a Playwright browser."""

    def __init__(
        self,
        headless: Optional[bool] = None,
        browser_type: Optional[str] = None,
        timeout: Optional[int] = None,
    ) -> None:
        self._headless = HEADLESS if headless is None else headless
        self._browser_type = (browser_type or BROWSER_TYPE).lower()
        self._timeout = timeout if timeout is not None else TIMEOUT

        self._playwright: Optional[Playwright] = None
        self._browser: Optional[Browser] = None
        self._context: Optional[BrowserContext] = None
        self.page: Optional[Page] = None

    async def __aenter__(self) -> "BrowserManager":
        await self.start()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self.close()

    async def start(self) -> Page:
        """Launch the browser and open a new page."""
        self._playwright = await async_playwright().start()
        launcher = self._get_browser_launcher()
        self._browser = await launcher.launch(headless=self._headless)
        self._context = await self._browser.new_context(
            ignore_https_errors=BROWSER_IGNORE_HTTPS_ERRORS,
        )
        self._context.set_default_timeout(self._timeout)
        self.page = await self._context.new_page()

        logger.info(
            "Browser started (%s, headless=%s, timeout=%sms)",
            self._browser_type,
            self._headless,
            self._timeout,
        )
        return self.page

    def _get_browser_launcher(self):
        """Return the Playwright browser launcher for the configured type."""
        if self._browser_type == "firefox":
            return self._playwright.firefox
        if self._browser_type == "webkit":
            return self._playwright.webkit
        return self._playwright.chromium

    async def navigate_to_form(self, url: Optional[str] = None) -> None:
        """Navigate to the target form URL."""
        target = url or WEBSITE_URL
        if not self.page:
            raise RuntimeError("Browser page is not initialized. Call start() first.")
        logger.info("Navigating to %s", target)
        await self.page.goto(target, wait_until="domcontentloaded")

    async def close(self) -> None:
        """Close browser resources in the correct order."""
        logger.debug("Closing browser resources")

        if self._context:
            try:
                await self._context.close()
            except Exception as exc:
                logger.warning("Error closing browser context: %s", exc)

        if self._browser:
            try:
                await self._browser.close()
            except Exception as exc:
                logger.warning("Error closing browser: %s", exc)

        if self._playwright:
            try:
                await self._playwright.stop()
            except Exception as exc:
                logger.warning("Error stopping Playwright: %s", exc)

        self.page = None
        self._context = None
        self._browser = None
        self._playwright = None
        logger.info("Browser closed")
