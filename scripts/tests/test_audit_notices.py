"""Tests for audit_notices.py: matching notice images and reporting audited packs."""

import hashlib
import json
import zipfile

import audit_notices


class TestNoticeAudit:
    def test_absolute_and_relative_archive_paths_identify_the_same_image(self):
        path = "/images/en/operations/banner/" + "a" * 64
        values = [
            path,
            "https://web.app.nierreincarnation.com" + path,
            "/https://web.app.nierreincarnation.com" + path.replace("/en/", "//en/"),
        ]
        assert {audit_notices.canonical_image_path(value) for value in values} == {path}
        assert audit_notices.image_key(path) == "a" * 64

    def test_shared_icon_key_matches_the_existing_pack_naming(self):
        path = "/images/common/icon/thumbnail_rarity_icon_rainbow.png"
        assert audit_notices.image_key(path) == "c_c0591a6ed6321ab9"
        assert audit_notices.canonical_image_path("/images") == ""
        assert audit_notices.canonical_image_path("https://other.example/images/a.png") == ""

    def test_profile_background_art_is_a_source_image_without_an_img_tag(self):
        path = "/images/en/operations/character/" + "b" * 64
        body = "<div style='background-image: url(\"https://web.app.nierreincarnation.com" + path + "\")'></div>"
        assert audit_notices.ImagePaths(body).paths == [path]

    def test_reused_body_art_is_distinct_from_a_missing_thumbnail(self, tmp_path):
        path = "/images/en/operations/banner/" + "a" * 64
        background = "/images/en/operations/character/" + "b" * 64
        body = '<img src="img/body.webp"><div style="background-image:url(' + background + ')"></div>'
        pack = tmp_path / "pack.zip"
        with zipfile.ZipFile(pack, "w") as archive:
            archive.writestr(
                "notices.json", json.dumps({"notices": [{"id": 1, "thumb": "body", "body": body}, {"id": 9, "thumb": "", "body": ""}]})
            )
            archive.writestr("img/body.webp", b"existing art")
        guide = [{"notification_id": 1, "thumbnail_path": path, "body": ""}, {"notification_id": 2, "thumbnail_path": None, "body": ""}]
        (tmp_path / "guide-all-details.json").write_text(json.dumps(guide))
        result = audit_notices.audit(pack, tmp_path)
        assert result["guide"]["missing_from_pack"] == [2]
        assert result["guide"]["pack_only"] == [9]
        assert result["guide"]["thumbnail_styles_in_pack"] == {"another_packed_image": 1}
        assert result["pack"]["blank_thumbnails"] == 1
        assert result["pack"]["broken_local_image_references"] == []
        assert result["pack"]["unmapped_original_image_references"] == [{"id": 1, "paths": [background]}]
        assert result["original_images"]["missing_from_pack"] == 2

    def test_modified_or_missing_recovery_files_are_not_counted(self, tmp_path):
        image = tmp_path / "image.png"
        image.write_bytes(b"verified original")
        digest = hashlib.sha256(image.read_bytes()).hexdigest()
        records = [
            {"key": "a", "file": str(image), "sha256": digest},
            {"key": "b", "file": str(image), "sha256": "0" * 64},
            {"key": "c", "file": str(tmp_path / "absent.png"), "sha256": digest},
        ]
        (tmp_path / "recovered-images.json").write_text(json.dumps(records))
        assert set(audit_notices.verified_recoveries(tmp_path)) == {"a"}

    def test_exported_corpus_resolves_portable_image_filenames(self, tmp_path):
        (tmp_path / "data").mkdir()
        (tmp_path / "images/original").mkdir(parents=True)
        image = tmp_path / "images/original/a.png"
        image.write_bytes(b"preserved payload")
        row = {"key": "a", "file": "images/original/a.png", "sha256": hashlib.sha256(image.read_bytes()).hexdigest()}
        profile = {**row, "original_paths": ["/images/en/operations/character/" + "b" * 64], "notice_ids": [1]}
        portrait = {
            **profile,
            "original_paths": ["/images/en/operations/character/" + "c" * 64],
            "mapping_scope": "character identity only",
        }
        promotion = {**row, "notices": [1], "family": "promotion"}
        (tmp_path / "data/image-manifests.json").write_text(
            json.dumps({"original": [row], "profiles": [profile, portrait], "promotions": [promotion]})
        )
        assert set(audit_notices.verified_recoveries(tmp_path / "data")) == {"a"}
        with zipfile.ZipFile(tmp_path / "pack.zip", "w") as archive:
            archive.writestr("notices.json", json.dumps({"notices": [{"id": 1, "body": "", "thumb": ""}]}))
        (tmp_path / "data/guide-all-details.json").write_text(json.dumps([]))
        report = audit_notices.audit(tmp_path / "pack.zip", tmp_path / "data")
        assert report["original_images"]["validated_recovered_files"] == 1
        assert report["profile_artwork"]["validated_textures"] == 2
        assert report["profile_artwork"]["mapped_original_paths"] == profile["original_paths"]
        assert report["profile_artwork"]["entity_portrait_paths"] == portrait["original_paths"]
        assert report["game_artwork"]["validated_textures"] == 1
        assert report["game_artwork"]["notice_ids"] == [1]

    def test_contextual_item_art_does_not_become_an_original_or_global_mapping(self, tmp_path):
        (tmp_path / "data").mkdir()
        image = tmp_path / "icon.png"
        image.write_bytes(b"native game sprite")
        path = "/images/en/operations/thumbnail/possession/04/" + "a" * 64
        icon = {
            "file": "icon.png",
            "sha256": hashlib.sha256(image.read_bytes()).hexdigest(),
            "scope": "notice",
            "asset": "memory482",
            "original_paths": [path],
            "notice_ids": [1],
        }
        changed = {**icon, "asset": "memory488", "notice_ids": [2], "sha256": "0" * 64}
        (tmp_path / "data/image-manifests.json").write_text(json.dumps({"native_icons": [icon, changed]}))
        (tmp_path / "data/guide-all-details.json").write_text(
            json.dumps(
                [{"notification_id": 1, "body": '<img src="' + path + '">'}, {"notification_id": 2, "body": '<img src="' + path + '">'}]
            )
        )
        with zipfile.ZipFile(tmp_path / "pack.zip", "w") as archive:
            archive.writestr(
                "notices.json", json.dumps({"notices": [{"id": 1, "body": "", "thumb": ""}, {"id": 2, "body": "", "thumb": ""}]})
            )
        report = audit_notices.audit(tmp_path / "pack.zip", tmp_path / "data")
        assert report["original_images"]["validated_recovered_files"] == 0
        assert report["original_images"]["unrecovered_original_paths"] == 1
        assert report["item_artwork"]["validated_textures"] == 1
        assert report["item_artwork"]["mapped_original_paths"] == []
        assert report["item_artwork"]["contextual_mapped_paths"] == [path]
        assert report["item_artwork"]["contextual_mappings"] == [{"paths": [path], "notice_ids": [1], "asset": "memory482"}]
