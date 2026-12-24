"""The player's pages (Players, the editors, Upgrade Manager) count in the catalogue's plural forms.

One costume, two costumes; never "costume(s)", which only English can read.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import bunker_text
import jinja2
import pytest

ROOT = Path(__file__).resolve().parents[2]


def render(name, **context):
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(ROOT / "overlays/python/web/templates")), autoescape=True)
    bunker_text.install(env)
    return env.get_template(name).render(**context)


def messages(html):
    """The page script's MSG object."""
    return json.loads(re.search(r"const MSG = (\{.*?\});\n", html, re.DOTALL).group(1))


EDITORS = {
    "user_items.html": {"user_id": 1, "tabs": [], "paid_gem": 0, "free_gem": 0},
    "user_costumes.html": {"user_id": 1, "groups": [], "karma_pools_json": {}, "karma_costume_slots_json": {}, "karma_state_json": {}},
    "user_weapons.html": {"user_id": 1, "groups": [], "inventory_cap": 1},
    "memoir_editor.html": {
        "user_id": 1,
        "sets": [],
        "primary_options": [],
        "sub_options": [],
        "default_sub_order": [],
        "legal_subs": {},
        "inventory": {"owned": "", "upgrade": "", "options": []},
    },
}

EXPECTED_EDITOR_FORMS = {
    ("user_items.html", "granted"): ["Granted {n} item.", "Granted {n} items."],
    ("user_items.html", "max_done"): ["{action} done: {n} grant.", "{action} done: {n} grants."],
    ("user_costumes.html", "granted"): ["Granted {n} costume.", "Granted {n} costumes."],
    ("user_costumes.html", "karma_confirm"): [
        "Update karma effects on {n} costume? A backup is taken first.",
        "Update karma effects on {n} costumes? A backup is taken first.",
    ],
    ("user_costumes.html", "karma_done"): ["Updated karma on {n} costume.", "Updated karma on {n} costumes."],
    ("user_costumes.html", "missing_done"): ["Granted {n} missing costume.", "Granted {n} missing costumes."],
    ("user_weapons.html", "granted"): ["Granted {n} weapon.", "Granted {n} weapons."],
    ("user_weapons.html", "missing_done"): ["Granted {n} missing weapon.", "Granted {n} missing weapons."],
    ("memoir_editor.html", "granted"): ["Granted {name}: {n} memoir.", "Granted {name}: {n} memoirs."],
    ("memoir_editor.html", "upgraded"): ["Upgraded {n} memoir to level 15.", "Upgraded {n} memoirs to level 15."],
}


class TestPlurals:
    def forms(self, page, name):
        return messages(render(page, **EDITORS[page]))[name]

    @pytest.mark.parametrize(
        ("page", "name", "forms"),
        [
            pytest.param(page, name, forms, id=f"{page.removesuffix('.html')}-{name}")
            for (page, name), forms in EXPECTED_EDITOR_FORMS.items()
        ],
    )
    def test_editor_messages_have_one_and_other(self, page, name, forms):
        assert self.forms(page, name) == dict(zip(("one", "other"), forms, strict=False))

    @pytest.mark.parametrize("page", list(EDITORS), ids=[page.removesuffix(".html") for page in EDITORS])
    def test_scripts_pick_the_form_by_count(self, page):
        html = render(page, **EDITORS[page])
        assert re.search(
            r'const PLURAL = new Intl\.PluralRules\("en"\);|'
            r'const LOCALE = "en";\n  const PLURAL = new Intl\.PluralRules\(LOCALE\);',
            html,
        )
        assert "en-US" not in html  # numbers are written in the page's language
        assert "const plural = (forms, n) => forms[PLURAL.select(n)] ?? forms.other;" in html

    def test_scripts_carry_every_form_of_the_language(self):
        # Polish counts one / few / many / other: the page hands its script all four and Polish's rules.
        polish = {
            "one": "Dodano {n} kostium.",
            "few": "Dodano {n} kostiumy.",
            "many": "Dodano {n} kostiumów.",
            "other": "Dodano {n} kostiumu.",
        }
        bunker_text.use({f"pods.costumes.granted.{form}": text for form, text in polish.items()}, language="pl")
        try:
            html = render("user_costumes.html", **EDITORS["user_costumes.html"])
        finally:
            bunker_text.use(None)
        assert messages(html)["granted"] == polish
        assert 'const PLURAL = new Intl.PluralRules("pl");' in html

    def test_item_amounts_are_written_in_the_page_language(self):
        bunker_text.use({"pods.items.heading": "Edytor przedmiotów"}, language="pl")
        try:
            html = render("user_items.html", **EDITORS["user_items.html"])
        finally:
            bunker_text.use(None)
        assert 'const LOCALE = "pl";' in html
        assert 'const NUM = new Intl.NumberFormat(LOCALE, {numberingSystem: "latn"})' in html
        assert html.count("num(next)") + html.count("num(count)") == 4  # Grant, Set and their banners
        assert 'display.textContent.replace(/\\D/g, "")' in html  # reads "27,730" and "27 730" alike

    def test_slab_panels_count_both_numbers(self):
        def line(panels, characters):
            html = render(
                "upgrade_manager.html", user_id=1, karma_options={}, karma_defaults={}, panel_total=panels, owned_character_count=characters
            )
            return re.search(r"(\d+ panels? across \d+ owned characters?)", html).group(1)

        assert line(1, 1) == "1 panel across 1 owned character"
        assert line(3, 2) == "3 panels across 2 owned characters"
        assert line(1, 2) == "1 panel across 2 owned characters"

    def test_owned_counts_follow_the_count(self):
        def upgrades(**counts):
            context = {
                "user_id": 1,
                "karma_options": {},
                "karma_defaults": {},
                "exalt_targets": 0,
                "owned_character_count": 2,
                "owned_companion_count": 2,
                "companions_to_upgrade": 0,
                "owned_weapon_count": 2,
                "owned_costume_count": 2,
            }
            context.update(counts)
            return render("upgrade_manager.html", **context)

        page = upgrades(
            exalt_targets=1,
            owned_character_count=1,
            companions_to_upgrade=1,
            owned_companion_count=1,
            owned_weapon_count=1,
            owned_costume_count=1,
        )
        assert "1 of 1 owned character below the max (5)" in page
        assert "1 of 1 owned companion below max level 50" in page
        assert ">1 owned weapon<" in page
        assert ">1 owned costume<" in page
        page = upgrades(
            exalt_targets=1,
            owned_character_count=3,
            companions_to_upgrade=0,
            owned_companion_count=4,
            owned_weapon_count=5,
            owned_costume_count=6,
        )
        assert "1 of 3 owned characters below the max (5)" in page
        assert "0 of 4 owned companions below max level 50" in page
        assert ">5 owned weapons<" in page
        assert ">6 owned costumes<" in page

        # The memoir route counts the save and hands the page the finished text (lunar_base/web/routes/memoir_editor.py).
        def memoirs(n):
            inventory = {"owned": "", "upgrade": bunker_text.t_count("pods.memoirs.owned_memoirs", n), "options": []}
            return render("memoir_editor.html", **dict(EDITORS["memoir_editor.html"], inventory=inventory))

        assert ">1 owned memoir<" in memoirs(1)
        assert ">2 owned memoirs<" in memoirs(2)
