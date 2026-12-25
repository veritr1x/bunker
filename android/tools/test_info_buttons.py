"""Pod Programs' explanations wait behind a small round "i" (templates/_info.html).

They sit in portrait and landscape beside the heading, label or control they explain. Only what the page needs to be used stays out.
"""

import re
from pathlib import Path
from types import SimpleNamespace

import bunker_text
import jinja2
import pytest

WEB = Path(__file__).resolve().parents[2] / "overlays/python/web"
BASE = (WEB / "templates/base.html").read_text(encoding="utf-8")
INFO = (WEB / "templates/_info.html").read_text(encoding="utf-8")
PAGE = lambda name: (WEB / "templates" / name).read_text(encoding="utf-8")


def render_page(name, **context):
    """A page as the player sees it, in English (the app's templates get t from bunker_text)."""
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(WEB / "templates")), autoescape=True)
    bunker_text.install(env)
    return env.get_template(name).render(**context)


PAGES = sorted(p.name for p in (WEB / "templates").glob("*.html") if p.name not in ("base.html", "_info.html"))


class TestInfoIcon:
    @pytest.fixture
    def render(self):
        def render_source(source):
            env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(WEB / "templates")), autoescape=True)
            bunker_text.install(env)  # the icon's label is catalogue text
            return env.from_string('{% from "_info.html" import info %}' + source).render()

        return render_source

    def test_on_its_side_the_card_opens_beside_the_tabs(self):
        # The card along the bottom started at the screen's left edge, under the 148px tab column.
        assert (
            "@media (orientation: landscape) and (max-height: 599px) and (min-width: 560px) {\n"
            "    details.info > div { left: calc(148px + 12px); right: max(16px, var(--hole-right, 0px)); }" in BASE
        )

    def test_landscape_text_is_one_size(self):
        # On a phone on its side the right column was a size larger than the left: everything in it, fields
        # included, uses the page title's size. The viewport stops an iPhone zooming in on a small field.
        css = (WEB / "static/css/automata.css").read_text(encoding="utf-8")
        landscape = css[css.rindex("@media (orientation: landscape) and (max-height: 599px) and (min-width: 560px) {") :]
        assert (
            "main, main label, main p, .bracket-header, summary.bracket-header, .setting label, .setting strong, "
            '.choice strong,\n  main input, main input[type="text"], main input[type="number"], main input[type="search"], '
            "main select, main textarea { font-size: var(--fs-small); }" in landscape
        )
        assert "maximum-scale=1" in BASE

    def test_a_choice_name_keeps_its_icon_beside_it(self):
        # A block <strong> pushed the "i" after "Original calendar" onto a line of its own.
        css = (WEB / "static/css/automata.css").read_text(encoding="utf-8")
        rule = re.search(r"^\.choice strong \{([^}]*)\}", css, re.MULTILINE).group(1)
        assert "display: block" not in rule

    def test_a_button_row_keeps_space_below(self):
        # Without it a panel after Save (Language › Load a pack) sat on the button in landscape.
        css = (WEB / "static/css/automata.css").read_text(encoding="utf-8")
        rule = re.search(r"^\.actions \{([^}]*)\}", css, re.MULTILINE).group(1)
        assert re.search(r"margin: 16px 0;", rule)

    def test_the_icon_overrides_the_general_summary_style(self):
        # automata.css styles every <summary> (12px padding, uppercase, letter spacing): on the icon that
        # pushed the "i" below its circle and made it a capital I.
        rule = re.search(r"details\.info > summary \{([^}]*)\}", BASE).group(1)
        for declaration in ("padding: 0", "text-transform: none", "letter-spacing: 0"):
            assert declaration in rule

    def test_the_macro_is_a_details_with_a_labelled_summary(self, render):
        html = render('{{ info("Short <why>.") }}')
        assert html == '<details class="info"><summary aria-label="More information">i</summary><div>Short &lt;why&gt;.</div></details>'
        html = render('{% call info() %}<p>One</p>{% endcall %}{{ info("x", "best-only") }}')
        assert "<div><p>One</p></div>" in html
        assert '<details class="info best-only">' in html

    def test_closed_until_asked_and_closed_by_a_tap_elsewhere(self):
        assert not re.search(r"<details[^>]* open", INFO)  # closed when the page opens
        assert "details.info > summary::-webkit-details-marker { display: none; }" in BASE
        assert 'document.querySelectorAll("details.info[open]").forEach(d => { if (!d.contains(e.target)) d.open = false; });' in BASE
        assert 'if (e.key === "Escape")' in BASE
        # a phone, upright or on its side: a card along the bottom of the screen, never off its edge
        assert "@media (max-width: 600px), (orientation: landscape) and (max-height: 599px) and (min-width: 560px) {" in BASE
        assert re.search(r"details\.info > div \{ position: fixed; top: auto; left: 16px; right: 16px;", BASE)

    def test_the_old_scripted_buttons_are_gone(self):
        assert "function infoButtons()" not in BASE

    @pytest.mark.parametrize("name", PAGES, ids=lambda name: name.removesuffix(".html"))
    def test_pages_do_not_use_scripted_info_buttons(self, name):
        page = PAGE(name)
        assert 'data-side="intro"' not in page
        assert "data-info=" not in page

    @pytest.mark.parametrize("name", [name for name in PAGES if "info(" in PAGE(name)], ids=lambda name: name.removesuffix(".html"))
    def test_every_page_using_it_imports_it(self, name):
        page = PAGE(name)
        assert '{% from "_info.html" import info %}' in page

    def test_a_contents_link_leaves_the_explanation_out(self):
        assert 'plain.querySelectorAll("details.info").forEach(d => d.remove());' in BASE

    def test_explanations_sit_beside_what_they_explain(self):
        assert '<h1 data-side>{{ t("pods.display.title") }}{{ info(t("pods.display.info")) }}' in PAGE("display.html")
        assert '<label for="fps">{{ t("pods.display.frame_rate") }}{{ info(t("pods.display.frame_rate_info")) }}' in PAGE("display.html")
        assert '<h1 data-side>{{ t("pods.gacha.title") }}{{ info(t("pods.gacha.title_info")) }}' in PAGE("gacha.html")
        db = PAGE("deck_builder.html")
        assert (
            '<div class="db-lbl" id="lbl-mode">{{ t("pods.decks.build_from") }}{{ info(t("pods.decks.all_maxed_info"), "best-only") }}'
            '{{ info(t("pods.decks.what_i_own_info"), "owned-only") }}</div>' in db
        )
        assert '<p class="help owned-only">{{ allow[0] }}<select id="allow">' in db  # it holds the Allow menu
        upgrades = render_page("upgrade_manager.html", user_id=1, karma_options={}, karma_defaults={})
        assert re.search(r'id="karma-fill-name">Fill All Karma Slots</span>', upgrades)
        assert re.search(r'<details class="info"><summary[^>]*>i</summary><div><p>Sets every unlocked karma slot.*\[R40/30/20\]', upgrades)
        assert '<span>{{ t("pods.mods.bonus") }}{{ info(t("pods.mods.bonus_info")) }}' in PAGE("mods.html")

    @pytest.mark.parametrize("name", PAGES, ids=lambda name: name.removesuffix(".html"))
    def test_explanations_are_never_inside_a_summary(self, name):
        # never inside a <summary>: a tap would fold it too
        assert not re.search(r"<summary[^>]*>[^<]*\{\{ info\(", PAGE(name))


class TestBackupNote:
    def test_kept_backups_are_counted(self):
        # The retention is a setting: one backup kept reads "backup", not "backups".
        page = lambda n: render_page(
            "backup.html", request=None, active="backups", backups=[], retention=n, game_db_exists=True, lunar_tear_running=""
        )
        assert "The latest 1 backup is kept." in page(1)
        assert "The latest 10 backups are kept." in page(10)


class TestPageLanguage:
    def test_the_page_says_its_language(self):
        # Screen readers and hyphenation follow <html lang>: the language the page's words are in.
        page = lambda: render_page(
            "backup.html", request=None, active="backups", backups=[], retention=10, game_db_exists=True, lunar_tear_running=""
        )
        assert '<html lang="en">' in page()
        bunker_text.use({"common.close": "Fechar"}, "pt-BR")
        try:
            assert '<html lang="pt-BR">' in page()
        finally:
            bunker_text.use(None)


class TestPlayerLinks:
    def test_editor_links_are_a_spaced_row(self):
        # Inline links in a paragraph: wrapped rows touched. They sit in an .actions row, plain names.
        u = SimpleNamespace(
            user_id=1,
            player_id=1,
            uuid="x",
            name="",
            message="",
            level=1,
            exp=0,
            register_at=None,
            last_login_at=None,
            total_login_count=0,
            paid_gem=0,
            free_gem=0,
            inventory_counts=[],
            stackables=[],
        )
        page = render_page("user_detail.html", u=u)
        row = page[page.index('<div class="actions">') :]
        row = row[: row.index("</div>")]
        for name in ("Items", "Costumes", "Weapons", "Upgrades", "Memoirs", "Story Jump", "Missions"):
            assert f'class="button">{name}</a>' in row
        assert "[ EDIT" not in page
