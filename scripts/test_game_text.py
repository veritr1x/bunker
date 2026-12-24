"""Tests for game_text.py: asset bundle texts and area helpers."""

import os
from pathlib import Path

import game_text
import pytest
from game_text import BundleError, Text, area_of, bundle_rank, read_language

ROOT = Path(__file__).resolve().parents[1]
DUMP = Path(os.environ.get("BUNKER_DUMP", ROOT / "client/android-dump/revisions/0"))


class FakeTree:
    """An assetbundle folder of empty bundle files, read by a fake reader from a dict of texts."""

    def __init__(self, root: Path, texts: dict[str, str]):
        self.root = root
        self.texts = texts
        for rel in texts:
            path = self.root / (rel + ".assetbundle")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()

    def read(self, path: Path, assetbundle_root: Path) -> list[tuple[str, str]]:
        rel = path.relative_to(assetbundle_root).with_suffix("").as_posix()
        return [("asset", self.texts[rel])]


@pytest.fixture
def read_texts(tmp_path):
    count = 0

    def read(texts, lang="en"):
        nonlocal count
        count += 1
        tree = FakeTree(tmp_path / f"tree-{count}", texts)
        return read_language(tree.root, lang, read=tree.read)

    return read


class TestArea:
    def test_area_of(self):
        assert area_of("ui") == "ui"
        assert area_of("skill/skill_0090150") == "skill"
        assert area_of("gacha_title/gacha_title_0100150") == "shop"
        assert area_of("main/0001/scene") == "story_main"
        assert area_of("navigation_cut_in") == "ui"

    def test_bundle_rank(self):
        assert bundle_rank("ability/ability_0090150") == 90150
        assert bundle_rank("ability") == -1


class TestReadLanguage:
    def test_highest_numbered_bundle_wins(self, read_texts):
        texts = read_texts(
            {
                "text/en/ability": "k:old",
                "text/en/ability/ability_0070250": "k:new",
                "text/en/ability/ability_0010000": "k:older",
            }
        )
        assert texts["k"] == Text("new", "ability/ability_0070250")

    def test_value_keeps_colons_and_comments_are_skipped(self, read_texts):
        texts = read_texts({"text/en/ui": "// note\nk:a:b\n"})
        assert texts["k"].value == "a:b"
        assert set(texts) == {"k"}

    def test_unreadable_bundle_names_it(self, tmp_path):
        tree = FakeTree(tmp_path / "tree", {"text/en/gift": "k:v"})

        def bad(path, root):
            raise ValueError("corrupt")

        with pytest.raises(BundleError, match="text/en/gift"):
            read_language(tree.root, "en", read=bad)

    def test_values_keep_trailing_spaces(self, read_texts):
        texts = read_texts({"text/en/battle": "k:Vermin!　\r\nj: Loaded Tenacity \r\n"})
        assert texts["k"].value == "Vermin!　"
        assert texts["j"].value == " Loaded Tenacity "

    def test_text_that_fails_to_parse_names_the_bundle(self, tmp_path, monkeypatch):
        tree = FakeTree(tmp_path / "tree", {"text/en/gift": ""})

        def unsupported_text_assets(raw):
            raise ValueError("unsupported serialized file version: 99")

        monkeypatch.setattr(game_text.extract_names, "decrypt_text_bundle", lambda raw, mask: raw)
        monkeypatch.setattr(game_text.extract_names, "extract_bundle_streams", lambda raw: [b"stream"])
        monkeypatch.setattr(game_text.extract_names, "extract_text_assets", unsupported_text_assets)
        with pytest.raises(BundleError, match="text/en/gift"):
            read_language(tree.root, "en")

    def test_only_the_requested_language(self, read_texts):
        texts = read_texts({"text/en/ui": "a:A", "text/ja/ui": "a:エー\nb:ビー"})
        assert texts == {"a": Text("A", "ui")}


@pytest.mark.skipif(not DUMP.is_dir(), reason="Requires the game dump (set BUNKER_DUMP to its revisions/0 folder).")
class TestRealDump:
    def test_real_dump(self):
        en = read_language(DUMP / "assetbundle", "en")
        assert len(en) == 143565
        assert en["gift.comment.3"].value == "Sent by administration."
        assert en["ability.description.long.1002056"].bundle == "ability/ability_0070250"
