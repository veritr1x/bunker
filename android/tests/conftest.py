"""Shared pytest setup and Playwright fixtures for the Android tool tests."""

import sys
from contextlib import ExitStack
from pathlib import Path

import pytest
from playwright.sync_api import Error, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
REPO_PATHS = (
    Path(__file__).resolve().parent,
    ROOT / "android/tools",
    ROOT / "app",
    ROOT / "upstream/lunar-base/tools",
    ROOT / "ios/python",
    ROOT / "scripts",
    ROOT / "scripts/notice_tools",
    ROOT / "scripts/deck_tools",
    ROOT / "web",
)


def pytest_configure(config):
    for path in REPO_PATHS:
        value = str(path)
        if value not in sys.path:
            sys.path.insert(0, value)


def pytest_collection_modifyitems(items):
    """Mark every test that takes the browser as e2e, so scripts/unit_tests.py runs them apart."""
    for item in items:
        if "browser" in getattr(item, "fixturenames", ()):
            item.add_marker(pytest.mark.e2e)


@pytest.fixture(scope="class")
def browser():
    driver = sync_playwright().start()
    chrome = None
    try:
        for options in ({}, {"channel": "chrome"}):
            try:
                chrome = driver.chromium.launch(headless=True, **options)
                break
            except Error:
                continue
        if chrome is None:
            pytest.skip("no browser: uv run python -m playwright install chromium")
        yield chrome
    finally:
        try:
            if chrome is not None:
                chrome.close()
        finally:
            driver.stop()


@pytest.fixture
def page_factory(browser):
    with ExitStack() as stack:

        def new_page(**options):
            context = browser.new_context(**options)
            stack.callback(context.close)
            return context.new_page()

        yield new_page
