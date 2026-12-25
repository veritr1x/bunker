"""Tests for check_translations.py: translation file checks and layout rules."""

import contextlib
import io
import json
from pathlib import Path

import pytest
from check_translations import SHOWN_BY_GAME, check_file, check_tree, load_coverage, main

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = {"a": "Hello {0}", "b": "<i>Hi</i> there\\nnow", "c": "Plain"}


class TranslationWorkspace:
    def __init__(self, root):
        self.root = root

    def write(self, rel, data, raw=None):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if raw is not None:
            path.write_bytes(raw)
        else:
            path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return path

    def problems(self, data=None, raw=None, name="pt"):
        return check_file(self.write(f"game/ui/{name}.json", data, raw), TEMPLATE)


@pytest.fixture
def translations(tmp_path):
    tree = TranslationWorkspace(tmp_path / "translations")
    tree.write("languages.json", {code: {"name": code, "ship": False} for code in ("pt", "pt-BR", "pl")})
    tree.write("game/ui/en.json", TEMPLATE)
    return tree


class TestCheck:
    def test_good_translation_passes(self, translations):
        assert translations.problems({"a": "Olá {0}", "b": "Oi <i>lá</i>", "c": ""}) == []

    def test_unknown_key(self, translations):
        found = translations.problems({"zz": "x"})
        assert len(found) == 1
        assert "zz" in found[0]

    def test_value_not_text(self, translations):
        assert len(translations.problems({"a": 5})) == 1
        assert len(translations.problems({"a": None})) == 1

    def test_not_an_object(self, translations):
        for raw in (b'["x"]', b'"x"', b"not json {"):
            assert len(translations.problems(raw=raw)) == 1, raw

    def test_duplicate_keys(self, translations):
        found = translations.problems(raw='{"a": "Olá {0}", "a": "Oi {0}"}'.encode())
        assert len(found) == 1
        assert "a" in found[0]

    def test_real_line_break(self, translations):
        assert len(translations.problems({"c": "one\ntwo"})) == 1
        assert len(translations.problems({"c": "one\rtwo"})) == 1

    def test_markup_kept(self, translations):
        assert translations.problems({"b": "lá <i>Oi</i>"}) == []  # order may change
        assert len(translations.problems({"a": "Olá"})) == 1  # {0} dropped
        assert len(translations.problems({"b": "Oi lá"})) == 1  # <i> dropped
        assert len(translations.problems({"b": "< i>Oi</i>"})) == 1  # misspelt
        assert len(translations.problems({"a": "Olá {0} {1}"})) == 1  # added

    def test_escaped_line_breaks_may_differ(self, translations):
        assert translations.problems({"b": "<i>Oi</i>"}) == []

    def test_encoding(self, translations):
        assert len(translations.problems(raw='{"c": "Olá"}'.encode("latin-1"))) == 1
        assert len(translations.problems(raw=b"\xef\xbb\xbf" + '{"c": "Olá"}'.encode())) == 1

    def test_folder_without_template(self, translations):
        translations.write("game/invented/pt.json", {"a": "x"})
        found = check_tree(translations.root)
        assert len(found) == 1
        assert "invented" in found[0]

    def test_bad_file_name(self, translations):
        translations.write("game/ui/pt_BR.json", {"c": "x"})
        translations.write("game/ui/pt-BR.json", {"c": "x"})
        found = check_tree(translations.root)
        assert len(found) == 1
        assert "pt_BR" in found[0]

    def test_languages_json(self, translations):
        for bad in (
            {"pt_BR": {"name": "P", "ship": False}},
            {"ja": {"name": "日本語", "ship": False}},
            {"pl": {"name": 5, "ship": "yes"}},
            [],
            {"pl": "Polski"},
        ):
            translations.write("languages.json", bad)
            assert check_tree(translations.root), bad
        translations.write("languages.json", {"pl": {"name": "Polski", "ship": False}})
        assert check_tree(translations.root) == []

    def test_context_files_are_not_translations(self, translations):
        translations.write("game/ui/ja.json", {"a": "こんにちは", "only.ja": "x"})
        translations.write("game/ui/ko.json", {"a": "안녕"})
        assert check_tree(translations.root) == []

    def test_master_folder(self, translations):
        translations.write("master/en.json", {"m_gift_text.1": "Gift"})
        translations.write("master/pt.json", {"m_gift_text.1": "Presente", "m_gift_text.9": "x"})
        assert len(check_tree(translations.root)) == 1

    def test_line_break_message_says_two_backslashes(self, translations):
        assert "\\\\n" in translations.problems({"c": "one\ntwo"})[0]

    def test_master_texts_may_have_real_line_breaks(self, translations):
        translations.write("master/en.json", {"m.1": "Line one\nLine two"})
        translations.write("master/pt.json", {"m.1": "Linha um\nLinha dois"})
        translations.write("languages.json", {"pt": {"name": "Português", "ship": False}})
        assert check_tree(translations.root) == []

    def test_broken_escape(self, translations):
        assert len(translations.problems(raw=b'{"c": "Zwyk\\ud83d"}')) == 1

    def test_stray_braces(self, translations):
        assert len(translations.problems({"a": "Olá {0} {"})) == 1
        assert len(translations.problems({"a": "Olá {0} }"})) == 1

    def test_whitespace_only(self, translations):
        assert len(translations.problems({"c": "   "})) == 1

    def test_language_must_be_listed(self, translations):
        translations.write("languages.json", {})
        translations.write("game/ui/pt.json", {"c": "x"})
        found = check_tree(translations.root)
        assert len(found) == 1
        assert "languages.json" in found[0]
        translations.write("languages.json", {"pt": {"name": "Português", "ship": False}})
        assert check_tree(translations.root) == []

    def test_languages_json_missing(self, translations):
        (translations.root / "languages.json").unlink()
        assert check_tree(translations.root)

    def test_codes_differing_only_in_case(self, translations):
        translations.write("languages.json", {"pt-BR": {"name": "P", "ship": False}, "pt-br": {"name": "P", "ship": False}})
        assert check_tree(translations.root)
        translations.write("languages.json", {"EN": {"name": "English", "ship": False}})
        assert check_tree(translations.root)

    def test_folders_outside_the_layout(self, translations):
        translations.write("languages.json", {"pl": {"name": "Polski", "ship": False}})
        translations.write("game/ui/sub/en.json", {"a": "A"})
        translations.write("game/ui/sub/pl.json", {"a": "x"})
        translations.write("other/en.json", {"a": "A"})
        translations.write("other/pl.json", {"a": "x"})
        assert len([p for p in check_tree(translations.root) if "folder" in p]) == 2

    def test_odd_files_get_messages(self, translations):
        translations.write("languages.json", {"pl": {"name": "Polski", "ship": False}})
        (translations.root / "game/ui/pl.json").mkdir(parents=True)  # a folder named like a file
        translations.write("game/bad/en.json", None, raw=b"{not json")
        translations.write("game/bad/pl.json", {"a": "x"})
        translations.write("game/ui/ko.json", None, raw=b"[" * 200000)
        found = check_tree(translations.root)
        assert any("pl.json" in p for p in found)
        assert any("bad/en.json" in p for p in found)

    def test_symlinks_refused(self, translations):
        translations.write("languages.json", {"pl": {"name": "Polski", "ship": False}})
        try:
            (translations.root / "game/ui/pl.json").symlink_to(translations.root / "game/ui/en.json")
            (translations.root / "game/ui/de.json").symlink_to(translations.root / "missing.json")
        except OSError:
            pytest.skip("symlinks are not available on this host")
        found = check_tree(translations.root)
        assert len([p for p in found if "link" in p]) == 2

    def test_report_is_capped(self, translations):
        translations.write("game/ui/pt.json", {f"zz{i}": "x" for i in range(300)})
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main([str(translations.root)])
        lines = out.getvalue().splitlines()
        assert code == 1
        assert len(lines) == 201
        assert "100 more" in lines[-1]

    def test_ok_message(self, translations):
        translations.write("game/ui/pt.json", {"c": "Simples"})
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            assert main([str(translations.root)]) == 0
        assert "Translations OK: 1 language file checked." in out.getvalue()

    def test_repo_passes(self, translations):
        assert check_tree(ROOT / "translations", load_coverage(ROOT / "fonts/coverage.json")) == []

    def test_english_passes_its_own_check(self, translations):
        # Every rule must accept the game's own English, which translators copy from.
        coverage = load_coverage(ROOT / "fonts/coverage.json")
        templates = [*sorted((ROOT / "translations").glob("game/*/en.json")), ROOT / "translations/master/en.json"]
        for english in templates:
            copy = translations.root / "game/ui/xx.json"
            copy.write_bytes(english.read_bytes())
            template = json.loads(english.read_text(encoding="utf-8"))
            line_breaks = english.parent.name == "master"
            assert check_file(copy, template, line_breaks=line_breaks, coverage=coverage)[:3] == [], english

    def test_main_applies_the_font_check(self, translations):
        translations.write("game/ui/pt.json", {"c": "ภ"})
        with contextlib.redirect_stdout(io.StringIO()) as out:
            assert main([str(translations.root)]) == 1
        assert "the game's fonts cannot show ภ" in out.getvalue()


class TestPluralForms:
    def test_a_counted_text_takes_its_languages_forms(self, translations):
        translations.write("bunker/en.json", {"pods.x.files.one": "{n} file", "pods.x.files.other": "{n} files", "pods.x.close": "Close"})
        translations.write(
            "bunker/pl.json",
            {
                "pods.x.files.one": "{n} plik",
                "pods.x.files.few": "{n} pliki",
                "pods.x.files.many": "{n} plików",
                "pods.x.files.other": "{n} pliku",
            },
        )
        assert check_tree(translations.root) == []

    def test_only_counted_texts_take_extra_forms(self, translations):
        translations.write("bunker/en.json", {"pods.x.files.one": "{n} file", "pods.x.files.other": "{n} files", "pods.x.close": "Close"})
        translations.write("bunker/pl.json", {"pods.x.close.few": "Zamknij", "pods.x.files.lots": "{n} plików"})
        found = check_tree(translations.root)
        assert len(found) == 2, found
        assert all("not a key of en.json" in line for line in found), found

    def test_extra_forms_keep_the_placeholders(self, translations):
        translations.write("bunker/en.json", {"pods.x.files.one": "{n} file", "pods.x.files.other": "{n} files"})
        translations.write("bunker/pl.json", {"pods.x.files.few": "{count} pliki", "pods.x.files.one": "jeden plik"})
        found = check_tree(translations.root)
        assert len(found) == 1, found  # a form may leave {n} out ("one file"), not bring its own
        assert "pods.x.files.few" in found[0]


class TestProseAndOrder:
    def test_angle_brackets_in_prose_are_not_tags(self, translations):
        path = translations.write("game/ui/pt.json", {"c": "a < b, 3 > 2, <3 e < x >"})
        assert check_file(path, TEMPLATE) == []

    def test_reversed_tags(self, translations):
        path = translations.write("game/ui/pt.json", {"b": "</i>Oi<i> lá"})
        found = check_file(path, TEMPLATE)
        assert len(found) == 1, found
        assert found[0].endswith(": b: a closing tag comes before its opening tag (</i>)"), found[0]

    def test_tags_differing_in_case_still_pair(self, translations):
        path = translations.write("game/ui/pt.json", {"b": "<I>Oi</i> lá"})
        assert check_file(path, {"b": "<I>Hi</i> there"}) == []

    def test_order_the_english_has_is_allowed(self, translations):
        # Some English lines close a tag opened in an earlier line.
        path = translations.write("game/ui/pt.json", {"d": "fim</i> e <i>começo"})
        assert check_file(path, {"d": "end</i> and <i>start"}) == []

    def test_path_shown_from_the_last_translations_folder(self, translations):
        root = translations.root / "repo/translations"
        path = root / "game/ui/pt.json"
        path.parent.mkdir(parents=True)
        path.write_text('{"zz": "x"}')
        (found,) = check_file(path, TEMPLATE)
        assert found.startswith("translations/game/ui/pt.json: "), found


SHOWN = frozenset(range(0x20, 0x7F)) | frozenset(map(ord, "ąĄéЖあ"))


class TestFontCoverage:
    def test_unshowable_letters(self, translations):
        path = translations.write("game/ui/pt.json", {"c": "ภารกิจ"})
        found = check_file(path, TEMPLATE, coverage=SHOWN)
        assert len(found) == 1
        assert found[0].endswith(": c: the game's fonts cannot show ภ า ร (U+0E20 U+0E32 U+0E23)"), found[0]

    def test_coverage_passes_ordinary_text(self, translations):
        path = translations.write("game/ui/pt.json", {"b": "Ąé Ж\\nあ <i>x</i>", "a": "{0}"})
        assert check_file(path, TEMPLATE, coverage=SHOWN) == []

    def test_invisible_format_characters_pass(self, translations):
        # The game's own English uses U+2060 (word joiner); no font draws it, and none needs to.
        path = translations.write("game/ui/pt.json", {"c": "A\u2060B C\u200bD"})
        assert check_file(path, TEMPLATE, coverage=SHOWN) == []

    def test_separate_accent_marks(self, translations):
        # The game drops the fonts' accent positioning: e + U+0301 shows the accent beside the e.
        path = translations.write("game/ui/pt.json", {"c": "Tiéng Việt"})
        found = check_file(path, TEMPLATE, coverage=SHOWN | {0x301, 0x302, 0x323})
        assert len(found) == 1, found
        assert found[0].endswith(
            ": c: has accents typed as separate marks (U+0301 U+0323 U+0302); type each accented letter as one character"
        ), found[0]

    def test_composed_accents_pass(self, translations):
        path = translations.write("game/ui/pt.json", {"c": "Ąé"})
        assert check_file(path, TEMPLATE, coverage=SHOWN) == []

    def test_unshowable_letters_and_markup_both_reported(self, translations):
        path = translations.write("game/ui/pt.json", {"a": "ภ"})
        assert len(check_file(path, TEMPLATE, coverage=SHOWN)) == 2

    def test_bunker_texts_not_font_checked(self, translations):
        translations.write("bunker/en.json", {"c": "Plain"})
        translations.write("bunker/pt.json", {"c": "ภารกิจ"})
        translations.write("game/ui/pt.json", {"c": "ภารกิจ"})
        found = check_tree(translations.root, coverage=SHOWN)
        assert len(found) == 1
        assert "game/ui/pt.json" in found[0]

    def test_bunker_texts_the_game_shows_are_font_checked(self, translations):
        # The Gift Box sender goes into the game data (android_master_text): the game's fonts draw it.
        key = next(iter(SHOWN_BY_GAME))
        translations.write("bunker/en.json", {"c": "Plain", key: "From Bunker, with love."})
        translations.write("bunker/pt.json", {"c": "ภารกิจ", key: "ภารกิจ"})
        found = check_tree(translations.root, coverage=SHOWN)
        assert len(found) == 1
        assert key in found[0]
        assert "fonts cannot show" in found[0]
        assert {"pods.gift.sender_in_game"} == SHOWN_BY_GAME

    def test_repo_coverage_file(self, translations):
        shown = load_coverage(ROOT / "fonts/coverage.json")
        for c in "żğệάЖ简あ":
            assert ord(c) in shown, c
        for c in "ภاम":
            assert ord(c) not in shown, c
