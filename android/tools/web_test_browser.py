"""One Playwright browser per test class, a fresh storage and page context per case."""
from functools import lru_cache
import unittest

from playwright.sync_api import Error, sync_playwright


@lru_cache(maxsize=1)
def browser(case_type):
    driver = sync_playwright().start()
    for options in ({}, {"channel": "chrome"}):
        try:
            chrome = driver.chromium.launch(headless=True, **options)
        except Error:
            continue
        # Playwright leaves its synchronous driver's event loop running on this
        # thread. Stop it before the next class needs asyncio.run().
        case_type.addClassCleanup(browser.cache_clear)
        case_type.addClassCleanup(driver.stop)
        case_type.addClassCleanup(chrome.close)
        return chrome
    driver.stop()
    raise unittest.SkipTest("no browser: uv run python -m playwright install chromium")


def isolated_page(case, **options):
    context = browser(type(case)).new_context(**options)
    case.addCleanup(context.close)
    return context.new_page()
