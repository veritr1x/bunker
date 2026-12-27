#!/usr/bin/env python3
"""Run the release's unit tests with pytest.

This is the same suite release.yml, pages.yml and scripts/release.py run. Run it
inside the uv environment: `uv run python scripts/unit_tests.py` (or
directly after `direnv allow`). Browser tests skip when Playwright's Chromium is
not installed; run `uv run python -m playwright install chromium`.
"""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]

# Each folder's tests are found by pytest, so a new test file runs without being listed here.
# The browser tests share one browser, and the last two groups start their own servers:
# these run in one process each, the rest side by side.
ANDROID_BROWSER = (
    "test_deck_builder_page",
    "test_tab_strip",
    "test_timeline_scroll",
    "test_page_transition",
    "test_archive_landscape",
    "test_archive_viewer",
    "test_launcher_navigation",
    "test_launcher_overview",
    "test_content_picker",
    "test_inventory_filters",
    "test_summon_scroll",
)

ALONE = {
    "scripts/tests": ("test_shared_mods",),
    "android/tests": ("test_archive_launcher", "test_pod_static"),
}


def pytest_run(directory: str, *arguments: str, xdist: bool = False) -> None:
    command = [sys.executable, "-m", "pytest", "-q"]
    if xdist:
        command.extend(["-n", "auto", "--dist", "loadfile"])
    subprocess.run([*command, *arguments], cwd=ROOT / directory, check=True)


def files(names: tuple[str, ...]) -> list[str]:
    return [f"{name}.py" for name in names]


def run_suite() -> int:
    pytest_run("scripts/tests", *files(ALONE["scripts/tests"]))
    pytest_run("scripts/tests", *(f"--ignore={name}" for name in files(ALONE["scripts/tests"])), xdist=True)
    apart = (*ANDROID_BROWSER, *ALONE["android/tests"])
    pytest_run("android/tests", *(f"--ignore={name}" for name in files(apart)), xdist=True)
    pytest_run("android/tests", *files(ANDROID_BROWSER))
    pytest_run("android/tests", *files(ALONE["android/tests"]))
    pytest_run("ios/tools", xdist=True)
    pytest_run("web")
    # The release notes: CHANGELOG.md has a section for VERSION.
    subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; sys.path.insert(0, 'scripts'); import release_assets; "
            "release_assets.changelog_section(open('CHANGELOG.md', encoding='utf-8').read(), open('VERSION').read().strip())",
        ],
        cwd=ROOT,
        check=True,
    )
    return 0


def main() -> int:
    return run_suite()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, subprocess.CalledProcessError) as error:
        print(f"unit_tests: {error}", file=sys.stderr)
        sys.exit(1)
