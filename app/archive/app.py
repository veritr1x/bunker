"""The Archive's pages. Read-only: it never opens the save or stops the game."""

from __future__ import annotations

import re
import threading
from functools import lru_cache
from pathlib import Path

import bunker_text
import pod_static
from bunker_http import (
    ARCHIVE_CSP,
    DEFAULT_CACHE_CONFIG,
    InnerMiddlewareFactory,
    ResponseHeadersMiddleware,
    SecurityConfig,
    reload_middleware,
)
from bunker_text import t
from bunker_ui import enabled
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pod_template_cache import archive_templates

from . import almanac, catalogue, cinema, discovery, draws, exhibits, index, live_scenes, portfolios, soundtrack, volumes
from .content import KINDS, SUBTITLE_NAMES, Archive, kind_name
from .locations import LOCATIONS, skies, stage_group
from .media import MODEL_VERSION, MOTION_VERSION, SIZES, VERSION, Models, Motions, Sounds, Textures, Waves
from .objects import OBJECTS, object_rows, object_tab, object_tabs
from .performances import expressions
from .regions import CAMPAIGN_IMAGES, CHOICE
from .schedule import TABS as SCHEDULE_TABS
from .schedule import with_additional_summons
from .words import resolve

HERE = Path(__file__).resolve().parent
# Pages run only the Archive's own code. The 3D viewer's glTF loader reads embedded textures
# through blob: URLs, with fetch() as well as <img>, so both allow blob:.
POLICY = ARCHIVE_CSP
CACHED = {"Cache-Control": "private, max-age=86400"}


def language_reload(language: Path | None) -> InnerMiddlewareFactory:
    """Reload the applied language pack on non-static requests (shared with android_archive's core app)."""

    def skip(request: Request) -> bool:
        return language is None or pod_static.is_static(request)

    def reload() -> None:
        # The pack the server applies may change while the Archive is open: cheap when it has not.
        if language is not None:
            bunker_text.reload(language)

    return reload_middleware(skip=skip, reload=reload)


async def reader_languages(request: Request) -> None:
    """The game languages this reader chose to read and hear (templates/_tongues.html), for all the request reads.

    Not a plain def: the route runs with a copy of this function's context only when FastAPI awaits it.
    """
    CHOICE.set((request.cookies.get("archive_text", ""), request.cookies.get("archive_voice", "")))


def sections() -> list[tuple[str, str, str]]:
    """The tabs every page shows: (key, name, link)."""
    return [
        ("home", t("archive.menu.home"), "/"),
        ("story", t("archive.menu.story"), "/story"),
        ("characters", t("archive.menu.characters"), "/characters"),
        ("records", t("archive.menu.records"), "/records"),
        ("movies", t("archive.menu.movies"), "/movies"),
        ("gallery", t("archive.menu.gallery"), "/gallery"),
        ("music", t("archive.menu.music"), "/music"),
        ("schedule", t("archive.menu.schedule"), "/schedule"),
    ]


class Builder:
    """Builds the index once, in the background, and reports progress to the setup page."""

    def __init__(self, revision: Path, master: Path, db_path: Path, scenario=None):
        self.revision, self.master, self.db_path, self.scenario = revision, master, db_path, scenario
        self.state = {"running": False, "done": 0, "total": 0, "step": "", "error": ""}
        self.lock = threading.Lock()

    def ready(self) -> bool:
        return not self.state["running"] and index.is_current(self.db_path, self.revision, self.master)

    def start(self):
        with self.lock:
            if self.state["running"]:
                return
            self.state = {"running": True, "done": 0, "total": 0, "step": t("archive.setup.starting"), "error": ""}

        def report(done, total, step):
            self.state.update(done=done, total=total, step=step)

        def run():
            try:
                index.build(self.revision, self.master, self.db_path, report, scenario=self.scenario)
            except Exception as exc:  # shown on the setup page
                self.state["error"] = str(exc) or exc.__class__.__name__
            finally:
                self.state["running"] = False

        threading.Thread(target=run, name="archive-index", daemon=True).start()

    def status(self) -> dict:
        return {**self.state, "ready": self.ready()}


# One builder per index, so a build the launcher starts before the game is the
# one the Archive's setup page shows when it opens meanwhile.
_builders: dict = {}
_builders_lock = threading.Lock()


def shared_builder(revision: Path, master: Path, db_path: Path, scenario=None) -> Builder:
    """Return the shared Builder for an index database, reusing any running build."""
    with _builders_lock:
        key = Path(db_path).resolve()
        builder = _builders.get(key)
        if builder is None or ((builder.revision, builder.master) != (revision, master) and not builder.state["running"]):
            builder = _builders[key] = Builder(revision, master, db_path, scenario)
        elif scenario is not None and builder.scenario is None:
            builder.scenario = scenario
        return builder


def create_app(
    revision: Path,
    master: Path,
    data_dir: Path,
    static_dir: Path,
    decode=None,
    sound=None,
    model=None,
    motion=None,
    scenario=None,
    original=True,
    language: Path | None = None,
) -> FastAPI:
    """Create the standalone Archive FastAPI app.

    decode(bundle, target_png, max_side), sound(bundle, target_ogg) and model(actor_folder, target_glb) return
    "" or an error; so do motion(clip_bundle, actor_folder, target_json) and scenario(event_map_folder,
    target_json). Without them, no images, sound or 3D, and no speakers or quest chapters. original says whether
    master is the game's own master data; patched master data moves the Schedule's dates. language is the
    language pack the server applies (its translation/active.json): the Archive's own words follow it.
    """
    app = FastAPI(title="Archive", docs_url=None, redoc_url=None, openapi_url=None)
    prefix = pod_static.mount(app, static_dir, HERE / "static")
    app.add_middleware(language_reload(language))
    app.add_middleware(
        ResponseHeadersMiddleware, static_prefix=prefix, cache=DEFAULT_CACHE_CONFIG, security=SecurityConfig(csp=ARCHIVE_CSP)
    )
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")
    app.mount("/archive-static", StaticFiles(directory=str(HERE / "static")), name="archive-static")
    install_archive_app(
        app,
        prefix,
        revision,
        master,
        data_dir,
        decode=decode,
        sound=sound,
        model=model,
        motion=motion,
        scenario=scenario,
        original=original,
    )
    return app


def install_archive_app(
    app: FastAPI,
    static_prefix: str,
    revision: Path,
    master: Path,
    data_dir: Path,
    decode=None,
    sound=None,
    model=None,
    motion=None,
    scenario=None,
    original=True,
    app_movies=None,
) -> None:
    """Attach the Archive's templates, route closures and error handler to ``app``.

    The caller owns static mounting and middleware. Standalone ``create_app`` installs the legacy
    mounts, language reload and response headers; ``android_archive`` uses the core AppFactory's.
    ``static_prefix`` is the versioned /ui URL already mounted by that owner. ``app_movies`` finds the videos
    inside the game's app (app_movies.AppMovies).
    """
    data_dir.mkdir(parents=True, exist_ok=True)
    db_path = data_dir / "archive.db"
    builder = shared_builder(revision, master, db_path, scenario)
    archive = Archive(db_path, revision, app_movies)
    textures = Textures(revision / "assetbundle", data_dir / "images", decode)
    sounds = Sounds(revision / "assetbundle", data_dir / "sounds", sound)
    waves = Waves(revision / "assetbundle", data_dir / "playback", sound)
    models = Models(revision / "assetbundle", data_dir / "models", model)
    motions = Motions(revision / "assetbundle", data_dir / "motions", motion)
    templates = archive_templates(HERE / "templates")
    bunker_text.install(templates)  # Bunker's own text, in the chosen language
    prefix = static_prefix
    templates.env.globals.update(
        kind_name=kind_name,
        images=decode is not None,
        sounds=sound is not None,
        campaign_images=CAMPAIGN_IMAGES,
        static_prefix=prefix,
        visual_version=prefix.rsplit("/", 1)[-1],
        debris_type=exhibits.debris_type,
        asset=lambda path: f"{prefix}/archive-static/{path}",
        pod_css=f"{prefix}/static/css/automata.css",
        img=lambda size, path: f"/media/image/{size}/{path}?v={VERSION}",
        snd=lambda path: f"/media/audio/{path}?v={VERSION}",
        mdl=lambda asset: f"/media/model/{asset}.glb?v={MODEL_VERSION}",
        mtn=lambda asset, clip: f"/media/motion/{asset}/{clip}.json?v={MOTION_VERSION}",
        has_model=lambda asset: model is not None and models.has(asset),
    )

    def tongues():
        """The languages a page can be heard and read in, where the game files give a choice."""
        rows = (("voice", t("archive.characters.voice")), ("text", t("archive.story.text_language")))
        # Each language as it calls itself, and its code for a reader who cannot read that.
        names = {c: name if c == "en" else f"{name} ({'jp' if c == 'ja' else c})" for c, name in SUBTITLE_NAMES.items()}
        return [
            {"family": family, "label": label, "now": archive.language(family), "choices": [(c, names[c]) for c in have]}
            for family, label in rows
            if (family == "text" or sound is not None) and len(have := archive.languages(family)) > 1
        ]

    templates.env.globals["tongues"] = tongues
    # Every Archive route below reads in the reader's languages; other routes of a shared app do not.
    chosen = Depends(reader_languages)
    app.router.dependencies.append(chosen)

    def idle_motion(subject):
        if motion is None or not motions.ready(subject):
            return ""
        return next((m["clip"] for m in archive.motions(subject) if "idle" in m["clip"] and m["clip"].endswith("_lp")), "")

    templates.env.globals["idle_motion"] = idle_motion

    @lru_cache(maxsize=1)
    def image_index(version):
        return exhibits.images(archive)

    def catalogue_stamp():
        path = getattr(app.state, "summon_list", None)
        if path:
            try:
                return path.stat().st_mtime_ns
            except OSError:
                pass
        return None

    @lru_cache(maxsize=1)
    def summons(version, stamp):
        stored = archive.schedule("summons")
        return with_additional_summons(archive, stored, app.state.summon_list) if stamp is not None else stored

    @lru_cache(maxsize=7)
    def collection(version, section, label, stamp):
        extra = summons(version, stamp) if section == "schedule" else None
        return exhibits.collection(archive, section, label, image_index(version), viewable_assets, extra)

    @lru_cache(maxsize=1)
    def cast(version):
        return portfolios.cast(archive, image_index(version))

    def page(request: Request, name: str, active: str, **values):
        visual = enabled(request)
        menu = sections()
        view = name.removesuffix(".html")
        values.update(request=request, active=active, theme=request.cookies.get("lunar_theme", ""), sections=menu, visual=visual, view=view)
        if visual and view in ("character", "costume", "characters") and values.get("tab", "playable") == "playable":
            people = cast(archive.localized_index_version())
            if view == "characters":
                values["characters"] = list(people.values())
            else:
                who = values.get("character") or values["costume"]["character"]
                values.update(profile=people[who["id"]], character=who)
        if view == "viewer":
            items = values.get("motions", [])
            faces = [m for m in items if m["group"] == "face"]
            values["motions"] = [m for m in items if m["group"] != "face"]
            values["idle"] = idle_motion(values["subject"])
            words = archive.texts("bt.characterViewer.") if faces else {}
            values["expressions"] = expressions(faces, words)
            values["face_title"] = words.get("bt.characterViewer.create.facial") or t("archive.viewer.expression")
        if visual and view == "viewer":
            version = archive.localized_index_version()
            person = cast(version).get(values.get("character_id")) if values.get("character_id") else None
            values["backgrounds"] = portfolios.backgrounds(models.stages(), archive.texts("character.viewer.field.title."))
            names = {key: label for key, label, _ in values["backgrounds"]}
            values.update(locations=LOCATIONS, stage_group=stage_group, skies=[(key, names[key]) for key in skies(models.stages())])
            values["photos"] = portfolios.photographs(image_index(version), person and person["backdrop"]) if decode else []
        if visual and view in ("home", "groups", active):
            version = archive.localized_index_version()
            if active == "home":
                values["collections"] = [
                    collection(version, k, title, catalogue_stamp() if k == "schedule" else None) for k, title, _ in menu[1:]
                ]
            else:
                label = next(title for k, title, _ in menu if k == active)
                current = collection(version, active, label, catalogue_stamp() if active == "schedule" else None)
                current_tab = values.get("tab", "")
                values["current_collection"] = current
                values["directory"] = next((b["groups"] for b in current["buckets"] if b["tab"] == current_tab), [])

        return templates.TemplateResponse(request, name, values)

    class IndexPendingError(Exception):
        """Show progress at the requested Archive URL until the index is ready."""

    def need_index(request: Request):
        if not builder.ready():
            raise IndexPendingError

    @app.exception_handler(IndexPendingError)
    async def awaiting_index(request: Request, _exc):
        # A link from Pod Programs can be the very first visit. Keep its path,
        # filters and fragment in the browser, including across an index retry.
        return progress_page(request)

    @app.get("/")
    def home(request: Request):
        if not builder.ready():
            return RedirectResponse("/setup")
        return page(request, "home.html", "home")

    @app.get("/groups")
    def groups(request: Request):
        if not enabled(request):
            return RedirectResponse("/")
        need_index(request)
        return page(request, "groups.html", "home")

    @app.get("/collections/{section}")
    def section_index(request: Request, section: str, written: bool = False, albums: bool = False):
        name = next((label for key, label, _ in sections()[1:] if key == section), None)
        if name is None:
            raise HTTPException(404)
        if not enabled(request):
            return RedirectResponse("/" + section)
        need_index(request)
        version = archive.localized_index_version()
        current = collection(version, section, name, catalogue_stamp() if section == "schedule" else None)
        people = cast(version) if section == "characters" else None
        if section == "music" and albums:
            rows = soundtrack.album_plates(soundtrack_index(version)[0], lambda path: (revision / "assetbundle" / path).is_file())
        else:
            rows = portfolios.plates(archive, current, image_index(version), people, written, available=viewable_assets)
        return page(request, "collection.html", section, portfolio=current, rows=rows, written=written, albums=albums)

    @app.get("/setup")
    def setup(request: Request):
        if builder.ready():
            return RedirectResponse("/")
        return progress_page(request)

    def progress_page(request: Request):
        if not builder.state["running"] and not builder.state["error"] and not builder.ready():
            builder.start()
        # Setup runs before the image index exists. Serve only an installed bundle.
        backdrop = "ui/photo_gallery/original/photo3021302.assetbundle"
        if decode is None or not (revision / "assetbundle" / backdrop).is_file():
            backdrop = ""
        response = page(request, "setup.html", "home", state=builder.state, backdrop=backdrop)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/setup/retry")
    def retry():
        builder.state["error"] = ""
        builder.start()
        return RedirectResponse("/setup", status_code=303)

    @app.get("/api/status")
    def status():
        return JSONResponse({**builder.state, "ready": builder.ready()})

    @lru_cache(maxsize=1)
    def story_index(version):
        current = collection(version, "story", t("archive.menu.story"), None)
        return volumes.shelves(archive, current["pictures"], image_index(version))

    def script_page(request, href, scenes=None, scene=None):
        if not enabled(request):
            return None
        story = story_index(archive.localized_index_version())
        chapter = story["paths"].get(href)
        if not chapter:
            return None
        if scene:
            return page(
                request,
                "volume.html",
                "story",
                chapter=chapter,
                scene=scene,
                back=href,
                prev=("/scene/" + str(scene["previous"])) if scene["previous"] else "",
                next=("/scene/" + str(scene["next"])) if scene["next"] else "",
                at=scene["position"],
                count=scene["count"],
            )
        live = decode is not None and scenes and live_scenes.available(scenes[0]["kind"], scenes[0]["grp"])
        return page(
            request,
            "volume.html",
            "story",
            chapter=chapter,
            live=href + "/play" if live else "",
            scenes=volumes.chapter_scenes(story, scenes),
            back=chapter["back"],
            prev=chapter["prev"],
            next=chapter["next"],
            at=chapter["at"],
            count=chapter["count"],
        )

    @app.get("/library/{number}/{volume}/{entry}")
    def written_story(request: Request, number: int, volume: int, entry: int):
        if not enabled(request):
            return RedirectResponse("/story?tab=recollections")
        need_index(request)
        data = volumes.entry(story_index(archive.localized_index_version()), number, volume, entry)
        if not data:
            raise HTTPException(404)
        return page(request, "volume.html", "story", back=data["chapter"]["back"], **data)

    @app.get("/story")
    def story(request: Request, tab: str = "main"):
        need_index(request)
        if enabled(request):
            listing = volumes.listing(story_index(archive.localized_index_version()), tab, request.query_params.get("group"))
            return page(request, "shelf.html", "story", tab=tab, **listing)
        values = {"tab": tab}
        if tab == "main":
            values["seasons"] = archive.main_chapters()
        elif tab == "recollections":
            values["library"] = archive.recollections()
        else:
            kinds = ["eid", "lid", "cid", "vid"] if tab == "sub" else ["sid"]
            values["groups"] = [{"kind": k, "name": kind_name(k), "items": archive.sub_groups(k)} for k in kinds]
        return page(request, "story.html", "story", **values)

    @app.get("/story/main/{season}/{chapter}")
    def chapter(request: Request, season: int, chapter: int):
        need_index(request)
        scenes = archive.scenes(area="main", season=season, chapter=chapter)
        if result := script_page(request, f"/story/main/{season}/{chapter}", scenes=scenes):
            return result
        number, title = archive.chapter_label(season, chapter)
        return page(request, "scenes.html", "story", heading=number, title=title, crumb=archive.season_title(season), scenes=scenes)

    @app.get("/story/{kind}/{grp}")
    def group(request: Request, kind: str, grp: str):
        need_index(request)
        if kind not in KINDS:
            raise HTTPException(404)
        scenes = archive.scenes(kind=kind, grp=grp)
        if result := script_page(request, f"/story/{kind}/{grp}", scenes=scenes):
            return result
        name = archive.group_title(kind, grp)
        return page(
            request,
            "scenes.html",
            "story",
            heading=name or t("archive.story.kind_code", kind=kind_name(kind), code=grp.upper()),
            title=kind_name(kind) if name else "",
            crumb=kind_name(kind),
            scenes=scenes,
        )

    @app.get("/story/{kind}/{grp}/play")
    def live_story(request: Request, kind: str, grp: str):
        """A story the game draws live, played with its pictures, voices and music."""
        need_index(request)
        if kind not in KINDS or decode is None or not live_scenes.available(kind, grp):
            raise HTTPException(404)
        back = f"/story/{kind}/{grp}"
        if not enabled(request):
            return RedirectResponse(back)
        parts = live_scenes.parts(archive, kind, grp)
        chapter = story_index(archive.localized_index_version())["paths"].get(back)
        if not parts or not chapter:
            raise HTTPException(404)
        img, snd = templates.env.globals["img"], templates.env.globals["snd"]
        reel = [
            {
                "end": p["end"],
                "count": p["count"],
                "layers": [{**x, "art": x["art"] and img("view", x["art"])} for x in p["layers"]],
                "cues": [
                    [time, [{**line, "voice": snd(line["voice"]) if sound and line["voice"] else ""} for line in lines]]
                    for time, lines in p["cues"]
                ],
                "music": [[time, [[snd(path), level] for path, level in heard] if sound else [], fade] for time, heard, fade in p["music"]],
                "sounds": [[time, snd(path), *how] for time, path, *how in p["sounds"]] if sound else [],
                "grey": p["grey"],
            }
            for p in parts
        ]
        return page(
            request,
            "stage.html",
            "story",
            chapter=chapter,
            parts=parts,
            reel=reel,
            back=back,
            noise=img("view", live_scenes.NOISE) if kind == "vid" else "",
            total=sum(p["count"] for p in parts),
        )

    @app.get("/scene/{scene_id}")
    def scene(request: Request, scene_id: int):
        need_index(request)
        found = archive.scene(scene_id)
        if not found:
            raise HTTPException(404)
        if found["area"] == "main":
            number, _ = archive.chapter_label(found["season"], found["chapter"])
            back, place = f"/story/main/{found['season']}/{found['chapter']}", number
        else:
            back = f"/story/{found['kind']}/{found['grp']}"
            place = archive.group_title(found["kind"], found["grp"]) or kind_name(found["kind"])
        if result := script_page(request, back, scene=found):
            return result
        return page(request, "reader.html", "story", scene=found, back=back, place=place)

    @lru_cache(maxsize=1)
    def weapon_listing(template, model_label, weapons):
        return template.render(weapons=weapons, model_label=model_label)

    @lru_cache(maxsize=1)
    def exchanges(version, stamp):
        return catalogue.exchanges(archive, summons(version, stamp))

    @app.get("/records")
    def records(request: Request, tab: str = "weapons", q: str = ""):
        need_index(request)
        visual = enabled(request)
        if visual and tab not in ("weapons", "archives", "reports", "memoirs", "debris"):
            raise HTTPException(404)
        values = {"tab": tab, "q": q}
        rows = []
        if tab == "weapons":
            if visual:
                q = request.query_params.get("entry") or q
            # Recheck live assets, then reuse the listing while its displayed values match.
            rows = archive.weapons(available_models=viewable_assets, formatted=True)
            # Some Global entries have a name, model and illustration but no
            # story. Show their real media on direct links without adding a
            # fictitious story to the catalogue or its total.
            if re.fullmatch(r"wp[0-9]{6}", q) and not any(w["asset"] == q for w in rows):
                name = archive.weapon_name(q)
                art = archive.weapon_art(q)
                viewable = model is not None and models.has(q)
                if name and (art or viewable):
                    rows = [
                        *rows,
                        {
                            "id": q,
                            "asset": q,
                            "name": name,
                            "story_count": t("archive.records.no_story"),
                            "stories": [],
                            "art": art,
                            "has_model": viewable,
                        },
                    ]
        if visual:
            version = archive.localized_index_version()
            section = collection(version, "records", t("archive.menu.records"), None)
            entries = catalogue.records(archive, tab, image_index(version), rows)
            data = catalogue.record_view(archive, section, tab, entries, request.query_params)
            if "item" in data:
                if tab == "weapons":
                    refs = exchanges(version, catalogue_stamp()).get(data["item"]["key"], [])
                    data["references"] = [(href, resolve(label)) for href, label in refs]
                return page(request, "record.html", "records", tab=tab, **data)
            return page(request, "catalogue.html", "records", tab=tab, **data)
        if tab == "weapons":
            menu, allowed = catalogue.record_filter(archive, tab, {w["id"] for w in rows}, request.query_params)
            values["record_filter"] = menu
            weapons = tuple(
                (w["asset"], w["name"], w["story_count"], tuple(w["stories"]), w["art"], w["has_model"], w["id"])
                for w in rows
                if w["id"] in allowed
            )
            values.update(
                weapon_count=len(weapons),
                entries=weapon_listing(templates.get_template("_record_weapons.html"), t("archive.characters.view_3d"), weapons),
            )
        elif tab == "reports":
            values["groups"] = archive.formatted_reports()
        elif tab == "archives":
            values["items"] = archive.lost_archives()
        elif tab == "memoirs":
            groups = archive.memoirs()
            keys = {str(r["key"]) for g in groups for r in g["items"]}
            menu, allowed = catalogue.record_filter(archive, tab, keys, request.query_params)
            values["record_filter"] = menu
            values["groups"] = []
            for group in groups:
                items = [r for r in group["items"] if str(r["key"]) in allowed]
                if items:
                    values["groups"].append(dict(group, items=items))
        else:
            values["items"] = archive.debris()
        return page(request, "records.html", "records", **values)

    @app.get("/movies")
    def movies(request: Request, play: str = ""):
        need_index(request)
        groups = archive.movies()
        current = next((m for g in groups for m in g["items"] if m["file"] == play), None)
        if current is None and play:
            # The reader changed language on this page: the same movie is now listed in another cut.

            def film(file):
                base = archive.movie_base(file.removesuffix(".mp4"))
                return archive.REPEATED_MOVIES.get(base, base)

            current = next((m for g in groups for m in g["items"] if film(m["file"]) == film(play)), None)
        if enabled(request):
            section = collection(archive.localized_index_version(), "movies", t("archive.menu.movies"), None)
            data = cinema.reels(archive, section, groups, current, request.query_params)
            return page(request, "cinema.html" if current else "catalogue.html", "movies", tab="", **data)
        return page(request, "movies.html", "movies", groups=groups, current=current)

    @app.get("/media/movie/{name}")
    def movie_file(name: str):
        target = archive.movie_path(name)
        if target is None:
            raise HTTPException(404)
        return FileResponse(target, media_type="video/mp4")

    @app.get("/media/subtitles/{movie}/{lang}.vtt")
    def movie_subtitles(movie: str, lang: str):
        track = archive.subtitle_track(movie, lang) if builder.ready() else ""
        if not track:
            raise HTTPException(404)
        return Response(track, media_type="text/vtt")

    def viewable_assets(assets):
        return models.available(assets) if model is not None else set()

    def character_tabs():
        return (
            ("playable", t("archive.characters.playable")),
            ("companions", t("archive.characters.companions")),
            ("cast", t("archive.characters.cast")),
            ("enemies", t("archive.characters.enemies")),
            *((key, label) for key, label in object_tabs() if object_rows(key, viewable_assets)),
        )

    @app.get("/characters")
    def characters(request: Request, tab: str = "playable"):
        need_index(request)
        values = {"tab": tab, "tabs": character_tabs()}
        if tab == "playable":
            values["characters"] = archive.characters()
        elif tab == "companions":
            values["companions"] = archive.companions(cards_only=not enabled(request))
        elif tab in dict(object_tabs()):
            values["objects"] = object_rows(tab, viewable_assets)
            if not values["objects"]:
                raise HTTPException(404)
        elif tab in Archive.MODEL_TABS:
            # The models the viewer can show, by section; the families nobody names last.
            families = archive.model_families(tab, available=viewable_assets)
            values["groups"] = [
                {"name": Archive.model_section(s), "families": [f for f in families if f["section"] == s]}
                for s in Archive.MODEL_TABS[tab] + ("Unnamed",)
            ]
        else:
            raise HTTPException(404)
        return page(request, "characters.html", "characters", **values)

    @app.get("/models/{tab}/{family}")
    def model_family(request: Request, tab: str, family: str):
        if tab not in Archive.MODEL_TABS:
            raise HTTPException(404)
        if not enabled(request):
            return RedirectResponse("/characters?tab=" + tab)
        need_index(request)
        groups = [f for f in archive.model_families(tab, available=viewable_assets) if f["models"]]
        for i, entry in enumerate(groups):
            if entry["family"] == family:
                return page(
                    request,
                    "family.html",
                    "characters",
                    tab=tab,
                    family=entry,
                    position=i + 1,
                    count=len(groups),
                    section=Archive.model_section(entry["section"]),
                    label=dict(character_tabs())[tab],
                    previous=groups[i - 1]["family"] if i else None,
                    following=groups[i + 1]["family"] if i + 1 < len(groups) else None,
                )
        raise HTTPException(404)

    @app.get("/companion/{asset}")
    def companion(request: Request, asset: str):
        need_index(request)
        found = archive.companion(asset)
        if not found:
            raise HTTPException(404)
        return page(request, "companion.html", "characters", companion=found)

    @app.get("/characters/{character_id}")
    def character(request: Request, character_id: int):
        need_index(request)
        found = archive.character(character_id, full_art=enabled(request))
        if not found:
            raise HTTPException(404)
        return page(request, "character.html", "characters", character=found)

    @lru_cache(maxsize=1)
    def banner_info(version, stamp, region):
        return draws.descriptions(archive, summons(version, stamp), region)

    @app.get("/costume/{asset}")
    def costume(request: Request, asset: str):
        need_index(request)
        found = archive.costume(asset, sibling_art=enabled(request))
        if not found:
            raise HTTPException(404)
        region = draws.edition(archive)
        ident = found["costume_id"]
        count = len(draws.index(region)[0].get(ident, {}))
        appearances = None
        if request.query_params.get("tab") == "summons" and region:
            details = banner_info(archive.localized_index_version(), catalogue_stamp(), region) if count else {}
            # Ticket and variant draws have pools but no individual calendar
            # entry. Show them here without inventing any dates or events.
            number = request.query_params.get("summon")
            if number is not None:
                if not re.fullmatch(r"[0-9]{1,10}", number) or int(number) not in draws.index(region)[0].get(ident, {}):
                    raise HTTPException(404)
                banner = details[int(number)]
                if banner["href"]:
                    return RedirectResponse(banner["href"])
                return page(
                    request,
                    "draw.html",
                    "schedule",
                    tab="summons",
                    costume=found,
                    banner=banner,
                    drops=draws.lineup(archive, region, int(number), asset),
                )
            appearances = draws.appearances(ident, region, details)
        return page(request, "costume.html", "characters", costume=found, summon_count=count if region else None, appearances=appearances)

    @app.get("/viewer/company")
    def viewer_company(request: Request):
        """Every costume the viewer can stand beside another, by character."""
        need_index(request)
        if not (model and motion):
            raise HTTPException(404)
        rows = [
            (person["name"], costume)
            for person in archive.characters()
            for costume in archive.character(person["id"], full_art=False)["costumes"]
        ]
        ready = viewable_assets([costume["asset"] for _, costume in rows])
        urls = templates.env.globals
        return JSONResponse(
            [
                {
                    "asset": c["asset"],
                    "name": c["name"],
                    "who": who,
                    "model": urls["mdl"](c["asset"]),
                    "art": urls["img"]("thumb", c["portrait"]) if decode and c["portrait"] else None,
                    "weapons": f"/viewer/{c['asset']}/weapons",
                    "motions": f"/viewer/{c['asset']}/motions",
                }
                for who, c in rows
                if c["asset"] in ready
            ]
        )

    @app.get("/viewer/{asset}/motions")
    def viewer_motions(request: Request, asset: str):
        need_index(request)
        if not (model and motion and re.fullmatch(r"ch\d{6}", asset) and models.has(asset) and motions.ready(asset)):
            raise HTTPException(404)
        found, idle, clip = archive.motions(asset), idle_motion(asset), templates.env.globals["mtn"]
        titles = (("field", t("archive.viewer.field")), ("battle", t("archive.viewer.battle")), ("story", t("archive.menu.story")))
        faces = expressions([m for m in found if m["group"] == "face"], archive.texts("bt.characterViewer."))
        return JSONResponse(
            {
                "motions": [
                    {
                        "group": title,
                        "items": [
                            {"label": m["label"], "url": clip(asset, m["clip"]), "idle": m["clip"] == idle}
                            for m in found
                            if m["group"] == group
                        ],
                    }
                    for group, title in titles
                    if any(m["group"] == group for m in found)
                ],
                "faces": [
                    {"key": key, "title": title, "items": [{"label": label, "url": clip(asset, name)} for name, label in options]}
                    for key, title, options in faces
                ],
            }
        )

    @app.get("/viewer/{asset}/weapons")
    def viewer_weapons(request: Request, asset: str):
        need_index(request)
        if not (model and motion and re.fullmatch(r"ch\d{6}", asset) and models.has(asset) and motions.ready(asset)):
            raise HTTPException(404)
        found = archive.costume(asset, sibling_art=False)
        if not found:
            raise HTTPException(404)
        items = draws.weapon_rows(archive, viewable_assets)
        return JSONResponse(draws.equipment(archive, found["costume_id"], items))

    def viewer_menu(request, label, rows, check=True):
        """Return the other subjects of this kind the viewer can show.

        Each entry is (asset, name, chosen) from rows of the same kind, less any without a model, so the
        viewer can switch without leaving it.
        """
        if not enabled(request):
            return {}
        ready = viewable_assets(asset for asset, _, _ in rows) if check else None
        menu = [row for row in rows if ready is None or row[0] in ready]
        if not any(chosen for _, _, chosen in menu):
            menu[:0] = [row for row in rows if row[2]][:1]
        return {"peers": menu, "peers_label": label}

    @app.get("/viewer/{asset}")
    def viewer(request: Request, asset: str):
        need_index(request)
        if model is None or not models.has(asset):
            raise HTTPException(404)
        if asset.startswith("wp"):
            key = asset
            if enabled(request) and request.query_params.get("entry") == "replace." + asset:
                key = "replace." + asset
            name = archive.weapon_name(key)
            if not name:
                raise HTTPException(404)
            return page(
                request,
                "viewer.html",
                "records",
                subject=asset,
                heading=name,
                siblings=[],
                crumbs=[("/records?tab=weapons", t("archive.records.weapons")), (f"/records?tab=weapons&q={key}", name)],
                motions=[],
            )

        def own_motions():
            return archive.motions(asset) if motion is not None and motions.ready(asset) else []

        if asset in OBJECTS:
            tab = object_tab(asset)
            label = dict(object_tabs())[tab]
            group, title = OBJECTS[asset]
            rows = object_rows(tab, viewable_assets)
            return page(
                request,
                "viewer.html",
                "characters",
                subject=asset,
                heading=title,
                crumbs=[(f"/characters?tab={tab}", label)],
                siblings=[(row["asset"], row["name"]) for row in rows if row["group"] == group],
                sibling_title=t("archive.viewer.objects"),
                motions=own_motions(),
                **viewer_menu(request, label, [(row["asset"], row["name"], row["asset"] == asset) for row in rows], check=False),
            )

        if asset.startswith("cm"):
            found = archive.companion(asset)
            if not found:
                raise HTTPException(404)
            return page(
                request,
                "viewer.html",
                "characters",
                subject=asset,
                heading=found["name"],
                siblings=[],
                crumbs=[("/characters?tab=companions", t("archive.characters.companions")), (f"/companion/{asset}", found["name"])],
                motions=own_motions(),
                **viewer_menu(
                    request,
                    t("archive.characters.companions"),
                    [(c["asset"], c["name"], c["asset"] == asset) for c in archive.companions(cards_only=True)],
                ),
            )
        if not asset.startswith("ch"):
            found = archive.model(asset, available=viewable_assets)
            if not found:
                raise HTTPException(404)
            family, tab = found["family"], found["tab"]
            parent = f"/models/{tab}/{family['family']}" if enabled(request) else f"/characters?tab={tab}#{family['family']}"
            return page(
                request,
                "viewer.html",
                "characters",
                subject=asset,
                heading=found["model"]["label"],
                crumbs=[
                    (f"/characters?tab={tab}", t("archive.characters.enemies") if tab == "enemies" else t("archive.characters.cast")),
                    (parent, family["name"]),
                ],
                siblings=[(m["asset"], m["label"]) for m in family["models"]],
                motions=own_motions(),
                sibling_title=t("archive.characters.look"),
                **viewer_menu(
                    request,
                    dict(character_tabs())[tab],
                    [
                        (f["models"][0]["asset"], f["name"], f["family"] == family["family"])
                        for f in archive.model_families(tab, available=viewable_assets)
                        if f["models"]
                    ],
                    check=False,
                ),
            )
        found = archive.costume(asset, sibling_art=False)
        if not found:
            raise HTTPException(404)
        character = found["character"]
        available = viewable_assets(c["asset"] for c in character["costumes"])
        return page(
            request,
            "viewer.html",
            "characters",
            subject=asset,
            heading=found["name"],
            character_id=character["id"],
            equipment=True,
            crumbs=[("/characters", t("archive.menu.characters")), (f"/characters/{character['id']}", character["name"])],
            siblings=[(c["asset"], c["name"]) for c in character["costumes"] if c["asset"] in available],
            motions=own_motions(),
            **viewer_menu(
                request,
                t("archive.menu.characters"),
                [
                    (p["subject"], p["name"], p["id"] == character["id"])
                    for p in cast(archive.localized_index_version()).values()
                    if p.get("subject")
                ],
            ),
        )

    @app.get("/media/model/{asset}.glb")
    def model_file(asset: str):
        return geometry(models.glb, asset)

    @app.get("/media/environment/{asset}.glb")
    def environment_file(asset: str, detail: str = ""):
        return geometry(lambda name: models.environment(name, detail == "full"), asset)

    @app.get("/media/sky/{asset}.glb")
    def sky_file(asset: str):
        return geometry(models.sky, asset)

    def geometry(convert, asset):
        try:
            glb = convert(asset)
        except FileNotFoundError:
            raise HTTPException(404) from None
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return FileResponse(glb, media_type="model/gltf-binary", headers=CACHED)

    @app.get("/media/motion/{asset}/{clip}.json")
    def motion_file(asset: str, clip: str):
        try:
            data = motions.json(asset, clip)
        except FileNotFoundError:
            raise HTTPException(404) from None
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return FileResponse(data, media_type="application/json", headers=CACHED)

    @lru_cache(maxsize=1)
    def image_subjects(version):
        return catalogue.subjects(archive, story_index(version))

    def gallery_page(request, tab, group="", entries=None):
        version = archive.localized_index_version()
        section = collection(version, "gallery", t("archive.menu.gallery"), None)
        shelf = next(s for s in section["buckets"] if s["tab"] == tab)
        label = archive.group_label(tab, group) if group else shelf["label"]
        data = catalogue.album(section, tab, entries or shelf["groups"], label, group, request.query_params)
        if data["story"] and data["story"] not in story_index(version)["paths"]:
            data["story"] = ""
        return page(request, "catalogue.html", "gallery", tab=tab, **data)

    @app.get("/gallery")
    def gallery(request: Request, tab: str = "stills"):
        need_index(request)
        if tab not in Archive.GALLERY_TABS:
            raise HTTPException(404)
        if enabled(request):
            return gallery_page(request, tab)
        return page(request, "gallery.html", "gallery", tab=tab, tabs=archive.gallery_tabs(), groups=archive.gallery(tab))

    @app.get("/gallery/{category}/{grp}")
    def gallery_group(request: Request, category: str, grp: str):
        need_index(request)
        found = archive.gallery_images(category, grp)
        if not found:
            raise HTTPException(404)
        if enabled(request) and category in Archive.GALLERY_TABS:
            return gallery_page(request, category, grp, found)
        return page(
            request,
            "gallery_group.html",
            "gallery",
            category=category,
            tabs=archive.gallery_tabs(),
            label=archive.group_label(category, grp),
            groups=found,
        )

    @app.get("/image")
    def image(request: Request, path: str):
        need_index(request)
        found = archive.image(path)
        if not found:
            raise HTTPException(404)
        if enabled(request):
            version = archive.localized_index_version()
            data = catalogue.picture(found, story_index(version), image_subjects(version))
            return page(request, "photo.html", "gallery", **data)
        return page(request, "image.html", "gallery", image=found, tabs=archive.gallery_tabs())

    @app.get("/media/image/{size}/{path:path}")
    def image_file(size: str, path: str):
        if size not in SIZES:
            raise HTTPException(404)
        campaign = CAMPAIGN_IMAGES.get(path)
        if campaign and campaign.is_file():
            return FileResponse(campaign, headers=CACHED)
        try:
            png = textures.png(path, size)
        except FileNotFoundError:
            raise HTTPException(404) from None
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return FileResponse(png, media_type="image/png", headers=CACHED)

    @lru_cache(maxsize=2)
    def music_tracks(version, albums=False):
        # Track buttons and locations depend only on the current index and language.
        groups = archive.music()
        return templates.get_template("_music_tracks.html").render(groups=soundtrack.album_sections(groups) if albums else groups)

    @lru_cache(maxsize=1)
    def soundtrack_index(version):
        return soundtrack.tracks(archive, story_index(version), image_index(version))

    @lru_cache(maxsize=192)
    def peak_data(version, path):
        return soundtrack.waveform(waves.wav(path))

    @app.get("/media/waveform/{track}/{part}")
    def waveform(track: str, part: str):
        if not builder.ready():
            raise HTTPException(404)
        version = archive.localized_index_version()
        path = soundtrack_index(version)[1].get((track, part))
        if sound is None or not path:
            raise HTTPException(404)
        try:
            return JSONResponse(peak_data(version, path), headers=CACHED)
        except (ValueError, OSError, EOFError, soundtrack.wave.Error):
            raise HTTPException(422) from None

    @app.get("/music")
    def music(request: Request):
        need_index(request)
        if enabled(request):
            groups, _ = soundtrack_index(archive.localized_index_version())
            return page(request, "soundtrack.html", "music", **soundtrack.listing(groups, request.query_params))
        albums = request.query_params.get("tab") == "albums"
        tracks = music_tracks(archive.localized_index_version(), albums)
        return page(request, "music.html", "music", tracks=tracks, tab="albums" if albums else "places")

    @app.get("/media/audio/{path:path}")
    def audio_file(path: str, pcm: bool = False):
        try:
            audio = waves.wav(path) if pcm else sounds.ogg(path)
        except FileNotFoundError:
            raise HTTPException(404) from None
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return FileResponse(audio, media_type="audio/wav" if pcm else "audio/ogg", headers=CACHED)

    @lru_cache(maxsize=1)
    def stock(version):
        return almanac.Stock(archive)

    @lru_cache(maxsize=len(SCHEDULE_TABS))
    def programme(tab, version, stamp):
        source = summons(version, stamp) if tab == "summons" else archive.schedule(tab)
        groups = source.listing(tab)
        if tab == "timeline":
            tabs = {name: programme(name, version, stamp)["rows"] for name in ("summons", "events", "shops", "other")}
            cards = almanac.timeline(groups, tabs, archive)
        else:
            cards = almanac.cards(groups, tab, stock(version))
        if decode is None:
            # Bundled quest posters are PNGs. Only Unity assets need a texture decoder.
            for card in cards:
                if card.get("art") not in CAMPAIGN_IMAGES:
                    card["art"] = ""
        return almanac.shelf(tab, cards, groups)

    @lru_cache(maxsize=len(SCHEDULE_TABS))
    def schedule_entries(tab, version, stamp):
        groups = (summons(version, stamp) if tab == "summons" else archive.schedule(tab)).listing(tab)
        return templates.get_template("_schedule_entries.html").render(tab=tab, groups=groups)

    @app.get("/schedule")
    def schedule(request: Request, tab: str = "timeline"):
        need_index(request)
        if tab not in dict(SCHEDULE_TABS):
            raise HTTPException(404)
        version = archive.localized_index_version()
        if enabled(request):
            return page(
                request,
                "programme.html",
                "schedule",
                tabs=resolve(SCHEDULE_TABS),
                original=original,
                **programme(tab, version, catalogue_stamp()),
            )
        return page(
            request,
            "schedule.html",
            "schedule",
            tab=tab,
            tabs=resolve(SCHEDULE_TABS),
            entries=schedule_entries(tab, version, None),
            original=original,
        )

    @app.get("/schedule/{kind}/{ident}")
    def schedule_entry(request: Request, kind: str, ident: int):
        need_index(request)
        tabs = {"summon": "summons", "event": "events", "shop": "shops"}
        if kind not in tabs:
            raise HTTPException(404)
        tab = tabs[kind]
        stored = summons(archive.localized_index_version(), catalogue_stamp()) if tab == "summons" else archive.schedule(tab)
        found = stored.find(tab, ident)
        if not found:
            # Pod Programs' timeline links by id; one the Archive doesn't list opens its tab.
            return RedirectResponse(f"/schedule?tab={tabs[kind]}")
        lineup = {}
        if tab == "summons":
            region = draws.edition(archive)
            lineup = draws.lineup(archive, region, ident, request.query_params.get("costume"))
            if lineup and found.get("additional"):
                banner = banner_info(archive.localized_index_version(), catalogue_stamp(), region)[ident]
                found = dict(found, title=banner["title"])

        if enabled(request):
            version = archive.localized_index_version()
            stamp = catalogue_stamp()
            rows = programme(tab, version, stamp)["rows"]
            if request.query_params.get("art") == "1":
                if tab == "shops" and request.query_params.get("offer"):
                    offers = [sale for sale in stock(version).lineup(found)["items"] if sale.get("promo")]
                    at = next((i for i in range(len(offers)) if str(i + 1) == request.query_params["offer"]), None)
                    if at is None:
                        raise HTTPException(404)
                    link = f"/schedule/shop/{ident}"
                    image = {
                        "path": offers[at]["promo"],
                        "label": found["name"],
                        "heading": offers[at]["name"],
                        "position": at + 1,
                        "count": len(offers),
                        "nearby": [],
                    }
                    return page(
                        request,
                        "photo.html",
                        "schedule",
                        tab=tab,
                        image=image,
                        back=link,
                        related="",
                        prev=f"{link}?art=1&offer={at}" if at else "",
                        next=f"{link}?art=1&offer={at + 2}" if at + 1 < len(offers) else "",
                    )
                gallery = [row for row in rows if row["art"]]
                key = f"{kind}-{ident}"
                index_in_gallery = next((i for i, row in enumerate(gallery) if row["key"] == key), None)
                if index_in_gallery is not None:
                    i = index_in_gallery
                    selected = gallery[i]
                    image = {
                        "path": found.get("hero") or selected["art"],
                        "label": dict(resolve(SCHEDULE_TABS))[tab],
                        "heading": selected["title"],
                        "position": i + 1,
                        "count": len(gallery),
                        "nearby": [],
                    }
                    return page(
                        request,
                        "photo.html",
                        "schedule",
                        tab=tab,
                        image=image,
                        back=selected["href"],
                        prev=gallery[i - 1]["href"] + "?art=1" if i else "",
                        next=gallery[i + 1]["href"] + "?art=1" if i + 1 < len(gallery) else "",
                        related="",
                    )
            detail = almanac.entry(
                stock(version),
                archive,
                found,
                rows,
                tab,
                story_index(version) if tab == "events" else None,
                summons(version, stamp),
                summon_list=getattr(app.state, "summon_list", None),
            )
            if lineup and found.get("additional"):
                detail["lead"] = dict(detail["lead"], title=found["title"])
            return page(request, "occasion.html", "schedule", tabs=dict(resolve(SCHEDULE_TABS)), drops=lineup, **detail)
        return page(
            request, f"schedule_{kind}.html", "schedule", item=found, tabs=dict(resolve(SCHEDULE_TABS)), tab=tabs[kind], drops=lineup
        )

    @lru_cache(maxsize=1)
    def search_catalog(version, stamp):
        groups = {k: collection(version, k, label, stamp if k == "schedule" else None) for k, label, _ in sections()[1:]}
        return discovery.index(
            archive,
            groups,
            image_index(version),
            story_index(version),
            soundtrack_index(version)[0],
            lambda tab: programme(tab, version, stamp)["rows"],
        )

    @app.get("/search")
    def search(request: Request, q: str = ""):
        need_index(request)
        if enabled(request):
            q = q.strip()
            version = archive.localized_index_version()
            catalog = search_catalog(version, catalogue_stamp()) if q else ([], {})
            results = discovery.search(archive, q, story_index(version) if q else {}, catalog, sections()[1:], request.query_params)
            return page(request, "search.html", "home", q=q, **results)
        return page(request, "search.html", "home", q=q, results=archive.search(q))

    app.router.dependencies.remove(chosen)
