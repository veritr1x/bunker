"""Tests for version.py: version strings from VERSION and git tags."""

import subprocess

import pytest
import version as v


def git(root, *args):
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)  # noqa: S603, S607


class TestVersion:
    @pytest.fixture(autouse=True)
    def version_repo(self, tmp_path):
        self.root = tmp_path
        (self.root / "VERSION").write_text("1.2.3\n")

    def commit(self):
        git(self.root, "init", "-q")
        git(self.root, "add", "VERSION")
        git(self.root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x")
        return subprocess.check_output(  # noqa: S603
            ["git", "-C", str(self.root), "rev-parse", "--short=7", "HEAD"],  # noqa: S607
            text=True,
        ).strip()

    def test_no_git_is_dev(self):
        assert v.version(self.root) == "1.2.3+dev"

    def test_untagged_commit(self):
        commit = self.commit()
        assert v.version(self.root) == f"1.2.3+dev.{commit}"

    def test_matching_tag_is_release(self):
        self.commit()
        git(self.root, "tag", "v1.2.3")
        assert v.version(self.root) == "1.2.3"

    def test_other_tag_is_dev(self):
        self.commit()
        git(self.root, "tag", "v9.9.9")
        assert v.version(self.root).startswith("1.2.3+dev.")

    def test_rejects_malformed_version(self):
        (self.root / "VERSION").write_text("1.2\n")
        with pytest.raises(ValueError, match=r"VERSION must be MAJOR\.MINOR\.PATCH"):
            v.version(self.root)

    def test_newer(self):
        assert v.newer("1.0.1", "1.0.0")
        assert v.newer("1.0.1", "1.0.0+dev.abc1234")
        assert not v.newer("1.0.0", "1.0.0+dev.abc1234")
        assert not v.newer("1.0.0", "1.0.0")
        assert not v.newer("0.9.9", "1.0.0")
        assert v.newer("1.10.0", "1.9.9")
