"""Asset-copy checks using tiny synthetic files, without private game inputs."""

import prepare_assets as prepare_assets_module
import pytest
from prepare_assets import prepare_assets


class TestPrepareAssets:
    @pytest.fixture(autouse=True)
    def asset_dirs(self, tmp_path):
        self.root = tmp_path
        self.source = tmp_path / "dump/assets"
        self.revision = self.source / "revisions/0"
        self.revision.mkdir(parents=True)
        (self.revision / "list.bin").write_bytes(b"catalog")
        (self.revision / "sample.assetbundle").write_bytes(b"resource")
        (self.revision / "info.json").write_text('[{"to-revision":0}]')
        self.output = tmp_path / "phone/assets"

    def test_copies_revision_zero_without_changing_source(self):
        before = {p.relative_to(self.source): p.read_bytes() for p in self.source.rglob("*") if p.is_file()}
        prepare_assets(self.source.parent, self.output)
        assert (self.output / ".nomedia").is_file()
        for name, content in before.items():
            assert (self.source / name).read_bytes() == content
            assert (self.output / name).read_bytes() == content

    def test_preserves_existing_output(self):
        self.output.mkdir(parents=True)
        marker = self.output / "keep"
        marker.write_text("existing")
        with pytest.raises(FileExistsError):
            prepare_assets(self.source, self.output)
        assert marker.read_text() == "existing"
        assert not (self.output / "revisions").exists()

    def test_rejects_cross_revision_dump(self):
        (self.revision / "info.json").write_text('[{"to-revision":12}]')
        with pytest.raises(ValueError, match="another revision"):
            prepare_assets(self.source, self.output)
        assert not self.output.exists()

    def test_rejects_output_inside_source(self):
        with pytest.raises(ValueError, match="outside"):
            prepare_assets(self.source, self.source / "phone")
        assert not (self.source / "phone").exists()

    def test_failed_copy_does_not_leave_partial_output(self, monkeypatch):
        def fail_copy(*args, **kwargs):
            raise OSError("disk full")

        monkeypatch.setattr(prepare_assets_module.shutil, "copytree", fail_copy)
        with pytest.raises(OSError, match="disk full"):
            prepare_assets(self.source, self.output)
        assert not self.output.exists()
        assert list(self.output.parent.glob(".assets-*")) == []
