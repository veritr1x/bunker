#!/usr/bin/env python3
"""Run Bunker's Python tests with pytest.

With no arguments this is the release suite, the same one release.yml, pages.yml, tests.yml and
scripts/release.py run. Run it inside the uv environment (`uv run python scripts/unit_tests.py`, or
directly after `direnv allow`).

    unit_tests.py                       everything
    unit_tests.py android web           only these groups: scripts, android, ios, web, e2e
    unit_tests.py android/tests/test_mods.py
                                        only this file or folder
    unit_tests.py -k display            only tests whose name matches, as pytest's -k
    unit_tests.py -n 4                  that many processes side by side; -n 0 runs in one
    unit_tests.py android -- -x --lf    everything after -- goes to pytest as it is

The e2e group is the tests that drive a real browser. They skip when Playwright's Chromium is not
installed; run `uv run python -m playwright install chromium`.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Each folder's tests are found by pytest, so a new test file runs without being listed here.
GROUPS = {
    "scripts": "scripts/tests",
    "android": "android/tests",
    "ios": "ios/tools",
    "web": "web",
}
# The browser tests (marked e2e by android/tests/conftest.py) share one browser, and the tests marked
# serial start their own servers: each of these kinds runs in one process, the rest side by side.
E2E = "e2e"
E2E_FOLDER = GROUPS["android"]
APART = (E2E, "serial")
NO_TESTS = 5  # pytest's exit code when nothing was selected


def pytest_run(directory: str, *arguments: str, workers: str = "0") -> bool:
    """Run pytest in directory; return whether it had any test to run."""
    command = [sys.executable, "-m", "pytest", "-q"]
    if workers != "0":
        command.extend(["-n", workers, "--dist", "loadfile"])
    done = subprocess.run([*command, *arguments], cwd=ROOT / directory, check=False)
    if done.returncode not in (0, NO_TESTS):
        raise subprocess.CalledProcessError(done.returncode, done.args)
    return done.returncode == 0


def check_changelog() -> None:
    """The release notes: CHANGELOG.md has a section for VERSION."""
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


def folder_of(path: str) -> tuple[str, str]:
    """The test folder a path lies in, and the path from there."""
    full = (ROOT / path).resolve()
    for directory in GROUPS.values():
        folder = ROOT / directory
        if full == folder or folder in full.parents:
            return directory, full.relative_to(folder).as_posix()
    raise SystemExit(f"unit_tests: {path} is not a group ({', '.join((*GROUPS, E2E))}) or a path in a test folder")


def run_suite(targets: list[str], keyword: str, workers: str, extra: list[str]) -> int:
    chosen = [*extra, *(("-k", keyword) if keyword else ())]
    everything = not targets
    groups = [name for name in GROUPS if everything or name in targets]
    ran = False
    for name in groups:
        directory = GROUPS[name]
        ran |= pytest_run(directory, "-m", " and ".join(f"not {mark}" for mark in APART), *chosen, workers=workers)
        ran |= pytest_run(directory, "-m", "serial", *chosen)
    if everything or E2E in targets:
        ran |= pytest_run(E2E_FOLDER, "-m", E2E, *chosen)
    for path in targets:
        if path not in GROUPS and path != E2E:
            directory, inside = folder_of(path)
            ran |= pytest_run(directory, inside, *chosen)
    if not ran:
        print("unit_tests: no test matched", file=sys.stderr)
        return 1
    if everything and not keyword:
        check_changelog()
    return 0


def main(arguments: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if arguments is None else arguments
    extra: list[str] = []
    if "--" in arguments:
        cut = arguments.index("--")
        arguments, extra = arguments[:cut], arguments[cut + 1 :]
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0], epilog="Arguments after -- go to pytest as they are.")
    parser.add_argument("targets", nargs="*", help=f"groups ({', '.join((*GROUPS, E2E))}) or paths of test files and folders; all when left out")
    parser.add_argument("-k", dest="keyword", default="", metavar="EXPRESSION", help="only tests whose name matches, as pytest's -k")
    parser.add_argument("-n", dest="workers", default="auto", metavar="N", help="processes side by side: a number or auto; 0 runs in one")
    options = parser.parse_args(arguments)
    return run_suite(options.targets, options.keyword, options.workers, extra)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, subprocess.CalledProcessError) as error:
        print(f"unit_tests: {error}", file=sys.stderr)
        sys.exit(1)
