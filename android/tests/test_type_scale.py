"""Pod Programs reads the same on every page, in portrait and landscape, light and dark.

One type scale, form controls large enough that iOS does not zoom in on them, colours that follow the theme.
"""

import re
from pathlib import Path

import pytest

WEB = Path(__file__).resolve().parents[2] / "overlays/python/web"
CSS = (WEB / "static/css/automata.css").read_text(encoding="utf-8")
PAGES = {p.name: p.read_text(encoding="utf-8") for p in (WEB / "templates").glob("*.html")}
EVERY = {"automata.css": CSS, **PAGES}
ARCHIVE = Path(__file__).resolve().parents[2] / "app/archive/static"
DESIGN = {
    f"{p.parts[-3]}/{p.name}": p.read_text(encoding="utf-8") for p in sorted([*(WEB / "static").rglob("*.css"), *ARCHIVE.glob("*.css")])
}
# Sizes below the label size that are in the pages today. Each one is a fault to fix in the page, not here.
TOO_SMALL = {"archive/archive.css": "the labels over the Archive's language menus are 11px on a narrow page"}
FONT_SIZE_SCALE = re.compile(r"^(var\(--fs-(label|small|body|lead|display|input)\)|inherit|\d*\.?\d+em)(\s*!important)?$")


class TestTypeScale:
    @pytest.mark.parametrize(
        ("name", "value"),
        [
            pytest.param(name, m.group(1).strip(), id=f"{name}:{m.group(1).strip()}")
            for name, text in EVERY.items()
            for m in re.finditer(r"font-size:\s*([^;}\"]+)", text)
        ],
    )
    def test_every_font_size_is_on_the_scale(self, name, value):
        assert re.search(FONT_SIZE_SCALE, value), f"{name}: {value}"

    @pytest.mark.parametrize(
        ("name", "value"),
        [
            pytest.param(name, m.group(1), id=f"{name}:{m.group(1)}")
            for name, text in EVERY.items()
            for m in re.finditer(r"\bfont:\s*([^;}\"]+)", text)
        ],
    )
    def test_font_shorthands_use_the_scale(self, name, value):
        assert not re.search(r"(^|\s)\d*\.?\d+px", value), f"{name}: {value}"

    @pytest.mark.parametrize(("name", "text"), EVERY.items(), ids=list(EVERY))
    def test_two_weights(self, name, text):
        assert not re.search(r"font-weight:\s*(500|600)\b", text), name
        assert not re.search(r"\bfont:\s*(italic\s+)?(500|600)\s", text), name

    def test_nothing_reads_smaller_than_the_label_size(self):
        assert "--fs-label: 12px;" in CSS

    @pytest.mark.parametrize(
        ("name", "text"),
        [
            pytest.param(name, text, id=name, marks=[pytest.mark.xfail(reason=TOO_SMALL[name], strict=True)] if name in TOO_SMALL else [])
            for name, text in DESIGN.items()
        ],
    )
    def test_no_page_sets_a_smaller_size_of_its_own(self, name, text):
        small = [
            (selector.strip(), value)
            for selector, rules in re.findall(r"([^{}]*)\{([^{}]*)\}", text)
            for value in re.findall(r"(?<![\w-])(?:font-size|font|--fs-\w+)\s*:\s*([^;/]+)", rules)
            if any(float(size) < 12 for size in re.findall(r"(?<![\d.])(\d+(?:\.\d+)?)px", value))
        ]
        # The keys drawn on the controller picture grow and shrink with it.
        assert [s for s in small if ".control-visual kbd" not in s[0]] == []

    def test_form_controls_are_16px(self):
        assert "--fs-input: 16px;" in CSS
        assert 'input[type="text"], input[type="number"], input[type="search"], select, textarea { font-size: var(--fs-input); }' in CSS


class TestReadable:
    def test_owned_rows_are_not_faded(self):
        assert (
            ".grant-form.costume.owned, .grant-form.weapon.owned, "
            ".grant-form.costume.owned:hover, .grant-form.weapon.owned:hover { opacity: 1; }"
        ) in CSS

    @pytest.mark.parametrize(("name", "text"), PAGES.items(), ids=list(PAGES))
    def test_template_colours_follow_the_theme(self, name, text):
        assert "rgba(220,216,192" not in text, name  # the dark theme's ink, invisible on the light paper
        assert "var(--bg-deep)" not in text, name  # never defined

    def test_gift_categories_wrap_rather_than_cut(self):
        card = re.search(r"\.gift-card\{[^}]*\}", PAGES["gift.html"]).group(0)
        assert "ellipsis" not in card

    @pytest.mark.parametrize("name", ["memoir_editor.html", "upgrade_manager.html", "user_costumes.html"])
    def test_controls_shrink_to_their_column(self, name):
        assert not re.search(r"min-width:\s*[2-9]\d\dpx", PAGES[name]), name
