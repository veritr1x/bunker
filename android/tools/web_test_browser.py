"""One Playwright browser per test run, a fresh storage and page context per case."""
import atexit
from functools import lru_cache
import unittest


@lru_cache(maxsize=1)
def browser():
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError:
        raise unittest.SkipTest("needs Playwright (scripts/requirements-web-tests.txt)")
    driver = sync_playwright().start()
    for options in ({}, {"channel": "chrome"}):
        try:
            chrome = driver.chromium.launch(headless=True, **options)
        except Error:
            continue
        # Close pages via each test's cleanup, then the browser before its driver.
        atexit.register(driver.stop)
        atexit.register(chrome.close)
        return chrome
    driver.stop()
    raise unittest.SkipTest("no browser: python -m playwright install chromium")


def isolated_page(case, **options):
    context = browser().new_context(**options)
    case.addCleanup(context.close)
    return context.new_page()
