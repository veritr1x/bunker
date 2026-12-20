"""Bunker's own text (bunker_text.py): the English catalogue (translations/bunker/en.json) and the chosen
language pack's "bunker" texts, with English wherever a translation is missing or broken."""
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "android/app/src/main/python"))
import bunker_text  # noqa: E402


class Catalogue(unittest.TestCase):
    def setUp(self):
        self.addCleanup(bunker_text.use, None)
        bunker_text.use(None)

    def test_english_by_default(self):
        english = json.loads((ROOT / "translations/bunker/en.json").read_text(encoding="utf-8"))
        self.assertEqual(bunker_text.english(), english)
        self.assertEqual(bunker_text.t("common.close"), english["common.close"])

    def test_repository_catalogue_wins_over_a_prepared_copy(self):
        # prepare.py copies the catalogue beside bunker_text.py; in the repository that copy goes stale as keys
        # are added, so the source catalogue comes first (a device has only the copy).
        self.assertEqual(bunker_text._CATALOGUES[0], ROOT / "translations/bunker/en.json")
        self.assertEqual(bunker_text._CATALOGUES[-1].name, "bunker_en.json")

    def test_translation_used(self):
        bunker_text.use({"common.close": "Fechar"})
        self.assertEqual(bunker_text.t("common.close"), "Fechar")

    def test_missing_key_falls_back_to_english(self):
        bunker_text.use({"common.save": "Salvar"})
        self.assertEqual(bunker_text.t("common.close"), "Close")

    def test_empty_or_non_text_translation_falls_back(self):
        bunker_text.use({"common.close": "", "common.save": 3})
        self.assertEqual(bunker_text.t("common.close"), "Close")
        self.assertEqual(bunker_text.t("common.save"), "Save")

    def test_unknown_key_returns_key(self):
        self.assertEqual(bunker_text.t("no.such.key"), "no.such.key")

    def test_a_key_from_game_data_can_say_what_to_show_when_missing(self):
        # t(f"common.element.{x}") for an element the catalogue lacks showed "common.element.xyz".
        self.assertEqual(bunker_text.t("common.element.xyz", default="Xyz"), "Xyz")
        self.assertEqual(bunker_text.t("common.close", default="Xyz"), "Close")

    def test_params_formatted(self):
        with bunker_text.extra({"test.items": "{n} items"}):
            self.assertEqual(bunker_text.t("test.items", n=3), "3 items")
            bunker_text.use({"test.items": "{n} itens"})
            self.assertEqual(bunker_text.t("test.items", n=3), "3 itens")

    def test_bad_translation_falls_back(self):
        with bunker_text.extra({"test.items": "{n} items"}):
            for broken in ("{n", "{other} itens", "{n} itens }"):
                bunker_text.use({"test.items": broken})
                self.assertEqual(bunker_text.t("test.items", n=3), "3 items", broken)

    def test_format_specs_must_match_the_english(self):
        # A loaded pack is untrusted: "{n:99999999}" would make a page build a huge string.
        with bunker_text.extra({"test.items": "{n} items"}):
            for hostile in ("{n:99999999} itens", "{n!r} itens", "{n:>{n}} itens"):
                bunker_text.use({"test.items": hostile})
                self.assertEqual(bunker_text.t("test.items", n=3), "3 items", hostile)

    def test_count_forms(self):
        with bunker_text.extra({"test.costume.one": "{n} costume", "test.costume.other": "{n} costumes"}):
            self.assertEqual(bunker_text.t_count("test.costume", 1), "1 costume")
            self.assertEqual(bunker_text.t_count("test.costume", 3), "3 costumes")
            self.assertEqual(bunker_text.t_count("test.costume", 0), "0 costumes")

    def test_around_splits_at_the_slot(self):
        # A sentence around a control or a link: the text before and after its {slot}, markup put between.
        with bunker_text.extra({"test.allow": "Allow up to {select} pieces to be added."}):
            self.assertEqual(bunker_text.t_around("test.allow", "select"), ("Allow up to ", " pieces to be added."))

    def test_around_a_translation_moves_the_slot(self):
        with bunker_text.extra({"test.allow": "Allow up to {select} pieces to be added."}):
            bunker_text.use({"test.allow": "{select} Teile dürfen dazukommen."})
            self.assertEqual(bunker_text.t_around("test.allow", "select"), ("", " Teile dürfen dazukommen."))

    def test_around_a_translation_without_the_slot_falls_back(self):
        with bunker_text.extra({"test.allow": "Allow up to {select} pieces to be added."}):
            for broken in ("Teile dürfen dazukommen.", "{select} und {select}", "{select"):
                bunker_text.use({"test.allow": broken})
                self.assertEqual(bunker_text.t_around("test.allow", "select"), ("Allow up to ", " pieces to be added."), broken)

    def test_around_formats_its_params(self):
        with bunker_text.extra({"test.of": "{n} of {link} by {who}."}):
            self.assertEqual(bunker_text.t_around("test.of", "link", n=2, who="Nav"), ("2 of ", " by Nav."))


class PluralForms(unittest.TestCase):
    """Each language's own forms (CLDR categories, whole numbers): English one/other; a translation may add
    zero, two, few or many."""
    FORMS = {"test.file.one": "{n} file", "test.file.other": "{n} files"}

    def setUp(self):
        self.addCleanup(bunker_text.use, None)
        self.enterContext(bunker_text.extra(self.FORMS))

    def test_categories(self):
        cases = {
            "en": {0: "other", 1: "one", 2: "other", 11: "other"},
            "fr": {0: "one", 1: "one", 2: "other"},
            "pt-BR": {0: "one", 1: "one", 2: "other"},
            "de": {0: "other", 1: "one", 5: "other"},
            "ru": {1: "one", 21: "one", 2: "few", 24: "few", 5: "many", 11: "many", 12: "many", 111: "many", 0: "many"},
            "uk": {1: "one", 3: "few", 7: "many"},
            "pl": {1: "one", 2: "few", 22: "few", 12: "many", 5: "many", 21: "many", 0: "many"},
            "cs": {1: "one", 2: "few", 4: "few", 5: "other", 0: "other"},
            "ar": {0: "zero", 1: "one", 2: "two", 3: "few", 10: "few", 11: "many", 99: "many", 100: "other", 102: "other"},
            "lt": {1: "one", 21: "one", 2: "few", 11: "other", 10: "other"},
            "ro": {1: "one", 0: "few", 19: "few", 20: "other"},
            "ja": {0: "other", 1: "other"}, "zh-Hans": {1: "other"}, "vi": {1: "other"},
            "tr": {1: "one", 2: "other"}, "he": {1: "one", 2: "two", 3: "other"},
        }
        for language, numbers in cases.items():
            for n, category in numbers.items():
                self.assertEqual(bunker_text.plural_category(language, n), category, (language, n))

    def test_translation_with_more_forms(self):
        bunker_text.use({"test.file.one": "{n} plik", "test.file.few": "{n} pliki", "test.file.many": "{n} plików",
                         "test.file.other": "{n} pliku"}, language="pl")
        self.assertEqual([bunker_text.t_count("test.file", n) for n in (1, 3, 5, 22)],
                         ["1 plik", "3 pliki", "5 plików", "22 pliki"])

    def test_the_count_is_written_the_languages_way(self):
        self.assertEqual(bunker_text.t_count("test.file", 1200), "1,200 files")
        bunker_text.use({"test.file.one": "{n} Datei", "test.file.other": "{n} Dateien"}, language="de")
        self.assertEqual(bunker_text.t_count("test.file", 1200), "1.200 Dateien")

    def test_a_missing_form_falls_back_to_english_for_the_whole_text(self):
        bunker_text.use({"test.file.one": "{n} plik", "test.file.other": "{n} pliku"}, language="pl")
        # "few" and "many" missing: English for every count, never half a translation
        self.assertEqual(bunker_text.t_count("test.file", 5), "5 files")
        self.assertEqual(bunker_text.t_count("test.file", 1), "1 file")

    def test_forms_for_scripts(self):
        bunker_text.use({"test.file.one": "{n} plik", "test.file.few": "{n} pliki", "test.file.many": "{n} plików",
                         "test.file.other": "{n} pliku"}, language="pl")
        self.assertEqual(bunker_text.language(), "pl")
        self.assertEqual(bunker_text.plural_forms("test.file"),
                         {"one": "{n} plik", "few": "{n} pliki", "many": "{n} plików", "other": "{n} pliku"})
        bunker_text.use(None)
        self.assertEqual(bunker_text.language(), "en")
        self.assertEqual(bunker_text.plural_forms("test.file"), {"one": "{n} file", "other": "{n} files"})

    def test_reload_takes_the_packs_language(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        active = folder / "active.json"
        active.write_text(json.dumps({"format": 1, "language": "ru", "bunker": {"common.close": "Закрыть"}}))
        bunker_text.reload(active)
        self.assertEqual(bunker_text.language(), "ru")


class Reload(unittest.TestCase):
    def setUp(self):
        self.addCleanup(bunker_text.use, None)
        self.dir = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.active = self.dir / "active.json"

    def test_reads_the_active_packs_bunker_texts(self):
        self.active.write_text(json.dumps({"format": 1, "language": "pt", "bunker": {"common.close": "Fechar"}}))
        bunker_text.reload(self.active)
        self.assertEqual(bunker_text.t("common.close"), "Fechar")

    def test_no_pack_or_unreadable_pack_is_english(self):
        bunker_text.use({"common.close": "Fechar"})
        bunker_text.reload(self.active)  # missing
        self.assertEqual(bunker_text.t("common.close"), "Close")
        self.active.write_text("{not json")
        bunker_text.reload(self.active)
        self.assertEqual(bunker_text.t("common.close"), "Close")
        self.active.write_text(json.dumps({"format": 1, "language": "pt", "bunker": ["x"]}))
        bunker_text.reload(self.active)
        self.assertEqual(bunker_text.t("common.close"), "Close")


class Templates(unittest.TestCase):
    def setUp(self):
        self.addCleanup(bunker_text.use, None)
        self.dir = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.dir / "page.html").write_text('{{ t("common.close") }}|{{ t_count("test.n", 2) }}'
                                            '{% if t_around is defined %}|{{ t_around("common.close", "x")[0] }}{% endif %}')

    def render(self, templates):
        return templates.get_template("page.html").render()

    def test_templates_get_t(self):
        from fastapi.templating import Jinja2Templates
        bunker_text.install_everywhere()
        bunker_text.install_everywhere()  # twice is harmless
        with bunker_text.extra({"test.n.one": "{n} thing", "test.n.other": "{n} things"}):
            self.assertEqual(self.render(Jinja2Templates(directory=str(self.dir))), "Close|2 things|Close")

    def test_install_one(self):
        import jinja2
        env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(self.dir)), autoescape=True)
        bunker_text.install(env)
        bunker_text.use({"common.close": "Fechar"})
        self.assertEqual(env.get_template("page.html").render().split("|")[0], "Fechar")

    def test_translation_is_escaped(self):
        from fastapi.templating import Jinja2Templates
        bunker_text.install_everywhere()
        bunker_text.use({"common.close": "<b>&"})
        self.assertTrue(self.render(Jinja2Templates(directory=str(self.dir))).startswith("&lt;b&gt;&amp;|"))

    def test_lazy_templates_install_text_on_first_use(self):
        from pod_template_cache import LazyTemplates
        templates = LazyTemplates(directory=self.dir)
        self.assertIsNone(templates._templates)
        with bunker_text.extra({"test.n.one": "{n} thing", "test.n.other": "{n} things"}):
            self.assertEqual(self.render(templates), "Close|2 things|Close")
        self.assertIsNotNone(templates._templates)
        self.assertIs(templates.env.globals["t"], bunker_text.t)
        self.assertIs(templates.env.globals["t_count"], bunker_text.t_count)

    def test_lazy_calendar_templates_use_the_bytecode_cache(self):
        from pod_template_cache import LazyTemplates, PodTemplateCache
        templates = LazyTemplates(directory=self.dir, bytecode_cache_name="calendar-templates")
        self.assertIsNone(templates._templates)
        self.assertIsInstance(templates.env.bytecode_cache, PodTemplateCache)
        self.assertEqual(Path(templates.env.bytecode_cache.directory).name, "calendar-templates")
        self.assertIs(templates.env.globals["t"], bunker_text.t)

    def test_module_lazy_providers_build_on_first_use(self):
        import jinja2
        from pod_template_cache import PodTemplateCache, calendar_templates, page_templates
        self.assertIsInstance(page_templates.get_template("base.html"), jinja2.Template)
        self.assertIn("t", page_templates.env.globals)
        self.assertIsInstance(calendar_templates.env.bytecode_cache, PodTemplateCache)
        self.assertEqual(Path(calendar_templates.env.bytecode_cache.directory).name, "calendar-templates")
        self.assertIn("t", calendar_templates.env.globals)

    def _run_script(self, script):
        import subprocess
        done = subprocess.run([sys.executable, "-c", script, str(ROOT / "android/app/src/main/python")],
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr or done.stdout)

    def test_importing_route_modules_constructs_no_templates(self):
        script = (
            "import sys\n"
            "sys.path.insert(0, sys.argv[1])\n"
            "import starlette.templating\n"
            "def fail(*args, **kwargs):\n"
            "    raise AssertionError('Jinja2Templates constructed at import')\n"
            "starlette.templating.Jinja2Templates.__init__ = fail\n"
            "import android_calendar, android_controller, android_deckbuilder, android_display, android_gacha\n"
            "import android_gift, android_language, android_missions, android_mods, android_patcher, android_story, android_textures\n"
            "import second_tabs\n"
            "import pod_template_cache\n"
            "modules = (android_calendar, android_controller, android_deckbuilder, android_display, android_gacha,\n"
            "           android_gift, android_language, android_missions, android_mods, android_patcher, android_story,\n"
            "           android_textures, second_tabs)\n"
            "for module in modules:\n"
            "    assert isinstance(module.templates, pod_template_cache.LazyTemplates), module.__name__\n"
            "    assert module.templates._templates is None, module.__name__\n"
            "assert android_calendar.templates is pod_template_cache.calendar_templates\n"
            "assert all(module.templates is pod_template_cache.page_templates for module in modules if module is not android_calendar)\n"
        )
        self._run_script(script)

    def test_apps_install_it(self):
        # Route modules use pod_template_cache's lazy provider, which installs Bunker's own text on first
        # use; apps constructing templates directly (Archive, External Mods) install it explicitly;
        # install_everywhere() stays only for generated/lunar-base web routes. Exercise the injected
        # Archive language pack: its templates use the pack's text and follow reloads on every request.
        from unittest import mock
        from fastapi.testclient import TestClient
        import android_archive
        from archive import app as archive_app
        self.addCleanup(bunker_text.use, None)
        bunker_text.use(None)
        assets, archive_root = self.dir / "server", self.dir / "archive"
        (assets / "assets/revisions/0/assetbundle/text/en").mkdir(parents=True)
        master = assets / "assets/release/20240404193219.bin.e"
        master.parent.mkdir(parents=True)
        master.write_bytes(b"master")
        active = assets / "translation/active.json"
        active.parent.mkdir(parents=True)
        active.write_text(json.dumps({"format": 1, "language": "de",
                                      "bunker": {"archive.menu.archive": "Archiv",
                                                 "archive.menu.story": "Geschichte"}}))
        with mock.patch.object(archive_app.Builder, "start", lambda builder: None):
            app = android_archive.create_app(
                assets, archive_root, "token", "http://testserver",
                converters={"decode": None, "sound": None, "model": None, "motion": None, "scenario": None},
                original_master_provider=lambda assets_root, root: (master, False),
                language=active,
            )
            client = TestClient(app, base_url="http://testserver", follow_redirects=False)
            client.cookies.set("lunar_archive", "token")
            page = client.get("/setup")
            self.assertEqual(page.status_code, 200)
            self.assertIn('<html lang="de"', page.text)
            self.assertIn("Archiv", page.text)
            self.assertIn("Geschichte", page.text)
            active.write_text(json.dumps({"format": 1, "language": "fr",
                                          "bunker": {"archive.menu.archive": "Archives",
                                                     "archive.menu.story": "Histoire"}}))
            page = client.get("/setup")
            self.assertEqual(page.status_code, 200)
            self.assertIn('<html lang="fr"', page.text)
            self.assertIn("Archives", page.text)
            self.assertIn("Histoire", page.text)

    def test_external_mods_manager_works_on_core_app_without_install_everywhere(self):
        script = (
            "import sys, tempfile\n"
            "from pathlib import Path\n"
            "sys.path.insert(0, sys.argv[1])\n"
            "import bunker_text\n"
            "from fastapi.templating import Jinja2Templates\n"
            "assert not getattr(Jinja2Templates, '_bunker_text', False)\n"
            "from fastapi.testclient import TestClient\n"
            "from bunker_http import AppConfig, AppFactory, ErrorConfig, LocalAuth, PODS_CSP, SecurityConfig, StaticConfig\n"
            "from external_mods import pages\n"
            "bunker_text.use({'common.close': 'Fermer'})\n"
            "with tempfile.TemporaryDirectory() as folder:\n"
            "    factory = AppFactory(AppConfig(name='ExternalModsTest',\n"
            "        auth=LocalAuth.for_origin(origin='http://testserver', cookie_name='lunar_tools', token='token'),\n"
            "        security=SecurityConfig(csp=PODS_CSP), errors=ErrorConfig(t=bunker_text.t), static=StaticConfig()))\n"
            "    app = factory.build()\n"
            "    pages.install(app, Path(folder), 'android')\n"
            "    assert not getattr(Jinja2Templates, '_bunker_text', False)\n"
            "    client = TestClient(app, base_url='http://testserver')\n"
            "    client.cookies.set('lunar_tools', 'token')\n"
            "    response = client.get('/external-mods')\n"
            "    assert response.status_code == 200, response.text\n"
            "    assert 'Fermer' in response.text\n"
            "    assert not getattr(Jinja2Templates, '_bunker_text', False)\n"
        )
        self._run_script(script)

    def test_lazy_templates_first_use_is_thread_safe(self):
        from pod_template_cache import LazyTemplates
        builds = []

        class CountingTemplates(LazyTemplates):
            def _build(self):
                builds.append(threading.get_ident())
                time.sleep(0.05)
                return super()._build()

        templates = CountingTemplates(directory=self.dir)
        workers = 8
        barrier = threading.Barrier(workers)
        seen = []
        errors = []

        def worker():
            try:
                barrier.wait(timeout=5)
                templates.get_template("page.html")
                seen.append(templates._templates)
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(workers)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(5)
            self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(len(builds), 1)
        self.assertEqual(len({id(item) for item in seen}), 1)
        self.assertIsNotNone(seen[0])
        self.assertIs(seen[0].env.globals["t"], bunker_text.t)

    def test_archive_reads_the_pack_pod_programs_applies(self):
        # The Archive's asset_root is the server folder that holds assets/ (revision_root) and translation/.
        import android_archive
        import bunker_language
        from types import SimpleNamespace
        server = self.dir / "server"
        config = SimpleNamespace(ASSETS_DIR=server / "assets", DATA_DIR=self.dir / "tools")
        self.assertEqual(android_archive.active_pack(server), bunker_language.for_config(config).active_path)

    def test_the_launchers_index_check_speaks_the_packs_language(self):
        # The launcher asks for the index's state from its own process, where no page has read the pack yet:
        # the step it shows must be in the pack's language, not English capitalised the pack's way.
        import android_archive
        server = self.dir / "server"
        (server / "translation").mkdir(parents=True)
        (server / "translation/active.json").write_text(json.dumps({"language": "de", "bunker": {"common.close": "Schließen"}}))
        self.addCleanup(bunker_text.use, None)
        bunker_text.use(None)
        android_archive.index_status(str(server), str(self.dir / "archive"))
        self.assertEqual(bunker_text.language(), "de")
        bunker_text.use(None)
        android_archive.build_index(str(server), str(self.dir / "archive"), scenario=None)
        self.assertEqual(bunker_text.language(), "de")


class Numbers(unittest.TestCase):
    """Whole numbers written the way the text's language writes them (CLDR, Latin digits): 1,200 · 1.200 · 1 200."""
    NBSP, NNBSP = " ", " "

    def setUp(self):
        self.addCleanup(bunker_text.use, None)

    def test_english_without_a_translation(self):
        self.assertEqual(bunker_text.number(1200), "1,200")
        self.assertEqual(bunker_text.number(999), "999")
        self.assertEqual(bunker_text.number(1234567), "1,234,567")
        self.assertEqual(bunker_text.number(-1200), "-1,200")

    def test_each_language_its_own_separator(self):
        cases = {
            "de": "1.200", "pt-BR": "1.200", "tr": "1.200", "fr": "1" + self.NNBSP + "200",
            "ru": "1" + self.NBSP + "200", "ja": "1,200", "de-CH": "1'200", "es-MX": "1,200",
        }
        for language, expected in cases.items():
            bunker_text.use({"x": "y"}, language)
            self.assertEqual(bunker_text.number(1200), expected, language)

    def test_some_languages_group_only_five_digits_and_up(self):
        for language, sep in {"es": ".", "it": ".", "pl": self.NBSP, "pt-PT": self.NBSP}.items():
            bunker_text.use({"x": "y"}, language)
            self.assertEqual(bunker_text.number(1200), "1200", language)
            self.assertEqual(bunker_text.number(12000), f"12{sep}000", language)

    def test_fractions_up_to_three_digits(self):
        self.assertEqual(bunker_text.number(97.5), "97.5")
        self.assertEqual(bunker_text.number(1234.5678), "1,234.568")
        self.assertEqual(bunker_text.number(2.0), "2")
        for language, expected in {"de": "1.234,568", "fr": "1\u202f234,568", "de-CH": "1'234.568",
                                   "fr-CH": "1'234,568", "es": "1234,568"}.items():
            bunker_text.use({"x": "y"}, language)
            self.assertEqual(bunker_text.number(1234.5678), expected, language)

    def test_anything_else_is_shown_as_it_is(self):
        import jinja2
        self.assertEqual(bunker_text.number("—"), "—")
        self.assertEqual(bunker_text.number(None), "None")
        self.assertEqual(bunker_text.number(jinja2.Undefined()), "")
        self.assertEqual(bunker_text.number(float("nan")), "nan")

    def test_indian_grouping(self):
        bunker_text.use({"x": "y"}, "hi")
        self.assertEqual(bunker_text.number(1234567), "12,34,567")
        self.assertEqual(bunker_text.number(1200), "1,200")

    def test_an_unknown_language_writes_plain_groups_of_three(self):
        bunker_text.use({"x": "y"}, "tlh")
        self.assertEqual(bunker_text.number(1200), "1,200")

    def test_templates_have_number(self):
        import jinja2
        env = jinja2.Environment()
        bunker_text.install(env)
        bunker_text.use({"x": "y"}, "de")
        self.assertEqual(env.from_string("{{ number(n) }}").render(n=1234567), "1.234.567")

    def test_the_same_as_the_browser(self):
        # Page scripts use Intl.NumberFormat; Python's table must write what they write.
        import shutil
        import subprocess
        import bunker_numbers
        node = shutil.which("node")
        if not node:
            self.skipTest("no node")
        cldr = subprocess.run([node, "-p", "process.versions.cldr || 0"], capture_output=True, text=True).stdout
        if float(cldr.split(".")[0] or 0) < 48:
            self.skipTest(f"the table follows CLDR 48; this node has {cldr.strip()}")  # older CLDR differs a little
        languages = sorted(set(bunker_numbers.GROUPS) | set(bunker_numbers.REGIONS))
        samples = [0, 7, 999, 1200, 12000, 123456, 1234567, 1234567890, 97.5, 0.125, 1234.5678, 2.0, 0.0005]
        script = ("const [ls, ns] = JSON.parse(process.argv[1]); console.log(JSON.stringify(ls.map(l => "
                  "ns.map(n => new Intl.NumberFormat(l, {numberingSystem: 'latn'}).format(n)))))")
        browser = json.loads(subprocess.run([node, "-e", script, json.dumps([languages, samples])],
                                            capture_output=True, text=True, check=True).stdout)
        for language, written in zip(languages, browser):
            bunker_text.use({"x": "y"}, language)
            self.assertEqual([bunker_text.number(n) for n in samples], written, language)


class SharedCases(unittest.TestCase):
    """bunker_text_cases.json: what every implementation does (BunkerText.java runs the same file)."""

    def test_python_agrees(self):
        data = json.loads((Path(__file__).parent / "bunker_text_cases.json").read_text(encoding="utf-8"))
        self.addCleanup(bunker_text.use, None)
        with bunker_text.extra(data["english"]):
            for case in data["cases"]:
                with self.subTest(case["name"]):
                    bunker_text.use(case["translation"] or None, case["language"])
                    params = case["params"]
                    if case["call"] == "t":
                        got = bunker_text.t(case["key"], **params)
                    elif case["call"] == "t_or":
                        got = bunker_text.t(case["key"], case["fallback"], **params)
                    elif case["call"] == "count":
                        got = bunker_text.t_count(case["key"], case["n"], **params)
                    else:
                        got = list(bunker_text.t_around(case["key"], case["slot"], **params))
                    self.assertEqual(got, case["expect"])


if __name__ == "__main__":
    unittest.main()
