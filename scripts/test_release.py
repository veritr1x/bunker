"""Tests for release.py: release version and changelog checks."""

import pytest
import release as r

CHANGELOG = """# Changelog

## 1.10.5 (2026-11-10)

Summary.

## 2026-11-10 (after 1.10.4)

### iPhone and iPad
- A change.

## 1.10.4 (2026-11-09)

Older.
"""


class TestReleaseChecks:
    def test_versions(self):
        assert r.parse("1.10.5") == (1, 10, 5)
        assert r.parse("1.10.10") > r.parse("1.10.9")
        for bad in ("1.10", "v1.10.5", "1.10.5+dev", ""):
            with pytest.raises(r.ReleaseError):
                r.parse(bad)

    def test_changed_files_keep_the_first_letter(self):
        # A status line starts with a space (" M"); trimmed, the first path lost its first letter.
        assert r.changed_files(" M CHANGELOG.md\n M README.md\nM  VERSION") == {"CHANGELOG.md", "README.md", "VERSION"}

    def test_version_has_unix_line_endings_on_windows_too(self, tmp_path):
        r.write_version(tmp_path / "VERSION", "1.10.5\n")
        assert (tmp_path / "VERSION").read_bytes() == b"1.10.5\n"

    def test_a_changelog_with_todays_section_passes(self):
        r.check_changelog(CHANGELOG, "1.10.5", today="2026-11-10")

    def test_a_missing_section_is_refused(self):
        with pytest.raises(r.ReleaseError, match=r"no section for 1\.10\.6"):
            r.check_changelog(CHANGELOG, "1.10.6", today="2026-11-10")

    def test_a_section_dated_another_day_is_refused(self):
        with pytest.raises(r.ReleaseError, match="not today"):
            r.check_changelog(CHANGELOG, "1.10.5", today="2026-11-11")

    def test_an_older_section_is_refused(self):
        with pytest.raises(r.ReleaseError, match="not the newest"):
            r.check_changelog(CHANGELOG, "1.10.4", today="2026-11-09")
