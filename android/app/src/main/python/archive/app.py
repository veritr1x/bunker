"""The Archive's pages. Read-only: it never opens the save or stops the game."""
from __future__ import annotations

import hashlib
import threading
from functools import lru_cache
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pod_template_cache import archive_templates

import bunker_text
from bunker_text import t

from . import index
from .media import SIZES, VERSION, Models, Motions, Sounds, Textures
from .content import KINDS, Archive, kind_name
from .schedule import TABS as SCHEDULE_TABS
from .words import resolve

HERE = Path(__file__).resolve().parent
# Pages run only the Archive's own code. The 3D viewer's glTF loader reads embedded textures
# through blob: URLs, with fetch() as well as <img>, so both allow blob:.
POLICY = "; ".join(("default-src 'self'", "script-src 'self' 'unsafe-inline'", "style-src 'self' 'unsafe-inline'",
                    "img-src 'self' data: blob:", "connect-src 'self' blob:", "media-src 'self'", "frame-ancestors 'none'",
                    "form-action 'self'", "base-uri 'none'"))
CACHED = {"Cache-Control": "private, max-age=86400"}


def sections() -> list[tuple[str, str, str]]:
    """The tabs every page shows: (key, name, link)."""
    return [("home", t("archive.menu.home"), "/"), ("story", t("archive.menu.story"), "/story"),
            ("characters", t("archive.menu.characters"), "/characters"), ("records", t("archive.menu.records"), "/records"),
            ("movies", t("archive.menu.movies"), "/movies"), ("gallery", t("archive.menu.gallery"), "/gallery"),
            ("music", t("archive.menu.music"), "/music"), ("schedule", t("archive.menu.schedule"), "/schedule")]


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
    with _builders_lock:
        key = Path(db_path).resolve()
        builder = _builders.get(key)
        if builder is None or (builder.revision, builder.master) != (revision, master) and not builder.state["running"]:
            builder = _builders[key] = Builder(revision, master, db_path, scenario)
        elif scenario is not None and builder.scenario is None:
            builder.scenario = scenario
        return builder


def create_app(revision: Path, master: Path, data_dir: Path, static_dir: Path, decode=None, sound=None, model=None,
               motion=None, scenario=None, original=True, language: Path | None = None) -> FastAPI:
    """decode(bundle, target_png, max_side), sound(bundle, target_ogg) and model(actor_folder, target_glb) return
    "" or an error; so do motion(clip_bundle, actor_folder, target_json) and scenario(event_map_folder,
    target_json). Without them, no images, sound or 3D, and no speakers or quest chapters. original says whether
    master is the game's own master data; patched master data moves the Schedule's dates. language is the
    language pack the server applies (its translation/active.json): the Archive's own words follow it."""
    data_dir.mkdir(parents=True, exist_ok=True)
    db_path = data_dir / "archive.db"
    builder = shared_builder(revision, master, db_path, scenario)
    archive = Archive(db_path, revision)
    textures = Textures(revision / "assetbundle", data_dir / "images", decode)
    sounds = Sounds(revision / "assetbundle", data_dir / "sounds", sound)
    models = Models(revision / "assetbundle", data_dir / "models", model)
    motions = Motions(revision / "assetbundle", data_dir / "motions", motion)
    templates = archive_templates(HERE / "templates")
    bunker_text.install(templates)  # Bunker's own text, in the chosen language
    # The WebView keeps static files across app updates; their URLs change with their content instead.
    own = sorted(p for p in (HERE / "static").rglob("*") if p.is_file() and "vendor" not in p.parts)
    static_version = hashlib.sha256(b"".join(p.read_bytes() for p in own)).hexdigest()[:12]
    pod_css = Path(static_dir) / "css" / "automata.css"
    pod_version = hashlib.sha256(pod_css.read_bytes()).hexdigest()[:12] if pod_css.is_file() else "0"
    templates.env.globals.update(kind_name=kind_name, images=decode is not None, sounds=sound is not None,
                                 asset=lambda path: f"/archive-static/{path}?v={static_version}",
                                 pod_css=f"/static/css/automata.css?v={pod_version}",
                                 img=lambda size, path: f"/media/image/{size}/{path}?v={VERSION}",
                                 snd=lambda path: f"/media/audio/{path}?v={VERSION}",
                                 mdl=lambda asset: f"/media/model/{asset}.glb?v={VERSION}",
                                 mtn=lambda asset, clip: f"/media/motion/{asset}/{clip}.json?v={VERSION}",
                                 has_model=lambda asset: model is not None and models.has(asset))

    app = FastAPI(title="Archive", docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def chosen_language(request, call_next):
        # The pack the server applies may change while the Archive is open: cheap when it has not.
        if language is not None:
            try:
                bunker_text.reload(language)
            except Exception:  # never a reason not to show a page: English it is
                pass
        return await call_next(request)
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")
    app.mount("/archive-static", StaticFiles(directory=str(HERE / "static")), name="archive-static")

    @app.middleware("http")
    async def headers(request, call_next):
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = POLICY
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    def page(request: Request, name: str, active: str, **values):
        values.update(request=request, active=active, theme=request.cookies.get("lunar_theme", ""), sections=sections())
        return templates.TemplateResponse(request, name, values)

    def need_index(request: Request):
        if not builder.ready():
            raise HTTPException(status_code=307, headers={"Location": "/setup"})

    @app.get("/")
    def home(request: Request):
        if not builder.ready():
            return RedirectResponse("/setup")
        return page(request, "home.html", "home")

    @app.get("/setup")
    def setup(request: Request):
        if builder.ready():
            return RedirectResponse("/")
        if not builder.state["running"] and not builder.state["error"]:
            builder.start()
        return page(request, "setup.html", "home", state=builder.state)

    @app.post("/setup/retry")
    def retry():
        builder.state["error"] = ""
        builder.start()
        return RedirectResponse("/setup", status_code=303)

    @app.get("/api/status")
    def status():
        return JSONResponse({**builder.state, "ready": builder.ready()})

    @app.get("/story")
    def story(request: Request, tab: str = "main"):
        need_index(request)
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
        number, title = archive.chapter_label(season, chapter)
        return page(request, "scenes.html", "story", heading=number, title=title, crumb=archive.season_title(season),
                    scenes=archive.scenes(area="main", season=season, chapter=chapter))

    @app.get("/story/{kind}/{grp}")
    def group(request: Request, kind: str, grp: str):
        need_index(request)
        if kind not in KINDS:
            raise HTTPException(404)
        name = archive.group_title(kind, grp)
        return page(request, "scenes.html", "story", heading=name or t("archive.story.kind_code", kind=kind_name(kind), code=grp.upper()),
                    title=kind_name(kind) if name else "", crumb=kind_name(kind), scenes=archive.scenes(kind=kind, grp=grp))

    @app.get("/scene/{scene_id}")
    def scene(request: Request, scene_id: int):
        need_index(request)
        found = archive.scene(scene_id)
        if not found:
            raise HTTPException(404)
        if found["area"] == "main":
            number, title = archive.chapter_label(found["season"], found["chapter"])
            back, place = f"/story/main/{found['season']}/{found['chapter']}", number
        else:
            back = f"/story/{found['kind']}/{found['grp']}"
            place = archive.group_title(found["kind"], found["grp"]) or kind_name(found["kind"])
        return page(request, "reader.html", "story", scene=found, back=back, place=place)

    @lru_cache(maxsize=1)
    def weapon_listing(template, model_label, weapons):
        return template.render(weapons=weapons, model_label=model_label)

    @app.get("/records")
    def records(request: Request, tab: str = "weapons", q: str = ""):
        need_index(request)
        values = {"tab": tab, "q": q}
        if tab == "weapons":
            # Recheck live assets, then reuse the listing while its displayed values match.
            rows = archive.weapons(available_models=viewable_assets, formatted=True)
            weapons = tuple((w["asset"], w["name"], w["story_count"], tuple(w["stories"]), w["art"], w["has_model"])
                            for w in rows)
            values.update(weapon_count=len(rows), entries=weapon_listing(
                templates.get_template("_record_weapons.html"), t("archive.characters.view_3d"), weapons))
        elif tab == "reports":
            values["groups"] = archive.formatted_reports()
        elif tab == "archives":
            values["items"] = archive.lost_archives()
        elif tab == "memoirs":
            values["groups"] = archive.memoirs()
        else:
            values["items"] = archive.debris()
        return page(request, "records.html", "records", **values)

    @app.get("/movies")
    def movies(request: Request, play: str = ""):
        need_index(request)
        groups = archive.movies()
        current = next((m for g in groups for m in g["items"] if m["file"] == play), None)
        return page(request, "movies.html", "movies", groups=groups, current=current)

    @app.get("/media/movie/{name}")
    def movie_file(name: str):
        target = (revision / "resources" / name).resolve()
        if target.parent != (revision / "resources").resolve() or target.suffix != ".mp4" or not target.is_file():
            raise HTTPException(404)
        return FileResponse(target, media_type="video/mp4")

    def viewable_assets(assets):
        return models.available(assets) if model is not None else set()

    def character_tabs():
        return (("playable", t("archive.characters.playable")), ("companions", t("archive.characters.companions")),
                ("cast", t("archive.characters.cast")), ("enemies", t("archive.characters.enemies")))

    @app.get("/characters")
    def characters(request: Request, tab: str = "playable"):
        need_index(request)
        values = {"tab": tab, "tabs": character_tabs()}
        if tab == "playable":
            values["characters"] = archive.characters()
        elif tab == "companions":
            values["companions"] = archive.companions(cards_only=True)
        elif tab in Archive.MODEL_TABS:
            # The models the viewer can show, by section; the families nobody names last.
            families = archive.model_families(tab, available=viewable_assets)
            values["groups"] = [{"name": Archive.model_section(s), "families": [f for f in families if f["section"] == s]}
                                for s in Archive.MODEL_TABS[tab] + ("Unnamed",)]
        else:
            raise HTTPException(404)
        return page(request, "characters.html", "characters", **values)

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
        found = archive.character(character_id, full_art=False)
        if not found:
            raise HTTPException(404)
        return page(request, "character.html", "characters", character=found)

    @app.get("/costume/{asset}")
    def costume(request: Request, asset: str):
        need_index(request)
        found = archive.costume(asset, sibling_art=False)
        if not found:
            raise HTTPException(404)
        return page(request, "costume.html", "characters", costume=found)

    @app.get("/viewer/{asset}")
    def viewer(request: Request, asset: str):
        need_index(request)
        if model is None or not models.has(asset):
            raise HTTPException(404)
        if asset.startswith("wp"):
            name = archive.weapon_name(asset)
            if not name:
                raise HTTPException(404)
            return page(request, "viewer.html", "records", subject=asset, heading=name, siblings=[],
                        crumbs=[("/records?tab=weapons", t("archive.records.weapons")), (f"/records?tab=weapons&q={asset}", name)], motions=[])
        def own_motions():
            return archive.motions(asset) if motion is not None and motions.ready(asset) else []

        if asset.startswith("cm"):
            found = archive.companion(asset)
            if not found:
                raise HTTPException(404)
            return page(request, "viewer.html", "characters", subject=asset, heading=found["name"], siblings=[],
                        crumbs=[("/characters?tab=companions", t("archive.characters.companions")), (f"/companion/{asset}", found["name"])],
                        motions=own_motions())
        if not asset.startswith("ch"):
            found = archive.model(asset, available=viewable_assets)
            if not found:
                raise HTTPException(404)
            family, tab = found["family"], found["tab"]
            return page(request, "viewer.html", "characters", subject=asset, heading=found["model"]["label"],
                        crumbs=[(f"/characters?tab={tab}", t("archive.characters.enemies") if tab == "enemies" else t("archive.characters.cast")),
                                (f"/characters?tab={tab}#{family['family']}", family["name"])],
                        siblings=[(m["asset"], m["label"]) for m in family["models"]], motions=own_motions(),
                        sibling_title=t("archive.characters.look"))
        found = archive.costume(asset, sibling_art=False)
        if not found:
            raise HTTPException(404)
        character = found["character"]
        available = viewable_assets(c["asset"] for c in character["costumes"])
        return page(request, "viewer.html", "characters", subject=asset, heading=found["name"],
                    crumbs=[("/characters", t("archive.menu.characters")), (f"/characters/{character['id']}", character["name"])],
                    siblings=[(c["asset"], c["name"]) for c in character["costumes"] if c["asset"] in available],
                    motions=archive.motions(asset) if motion is not None else [])

    @app.get("/media/model/{asset}.glb")
    def model_file(asset: str):
        try:
            glb = models.glb(asset)
        except FileNotFoundError:
            raise HTTPException(404)
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        return FileResponse(glb, media_type="model/gltf-binary", headers=CACHED)

    @app.get("/media/motion/{asset}/{clip}.json")
    def motion_file(asset: str, clip: str):
        try:
            data = motions.json(asset, clip)
        except FileNotFoundError:
            raise HTTPException(404)
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        return FileResponse(data, media_type="application/json", headers=CACHED)

    @app.get("/gallery")
    def gallery(request: Request, tab: str = "stills"):
        need_index(request)
        if tab not in Archive.GALLERY_TABS:
            raise HTTPException(404)
        return page(request, "gallery.html", "gallery", tab=tab, tabs=archive.gallery_tabs(), groups=archive.gallery(tab))

    @app.get("/gallery/{category}/{grp}")
    def gallery_group(request: Request, category: str, grp: str):
        need_index(request)
        found = archive.gallery_images(category, grp)
        if not found:
            raise HTTPException(404)
        return page(request, "gallery_group.html", "gallery", category=category, tabs=archive.gallery_tabs(),
                    label=archive.group_label(category, grp), groups=found)

    @app.get("/image")
    def image(request: Request, path: str):
        need_index(request)
        found = archive.image(path)
        if not found:
            raise HTTPException(404)
        return page(request, "image.html", "gallery", image=found, tabs=archive.gallery_tabs())

    @app.get("/media/image/{size}/{path:path}")
    def image_file(size: str, path: str):
        if size not in SIZES:
            raise HTTPException(404)
        try:
            png = textures.png(path, size)
        except FileNotFoundError:
            raise HTTPException(404)
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        return FileResponse(png, media_type="image/png", headers=CACHED)

    @lru_cache(maxsize=1)
    def music_tracks(version):
        # Track buttons and locations depend only on the current index and language.
        return templates.get_template("_music_tracks.html").render(groups=archive.music())

    @app.get("/music")
    def music(request: Request):
        need_index(request)
        return page(request, "music.html", "music", tracks=music_tracks(archive.localized_index_version()))

    @app.get("/media/audio/{path:path}")
    def audio_file(path: str):
        try:
            ogg = sounds.ogg(path)
        except FileNotFoundError:
            raise HTTPException(404)
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        return FileResponse(ogg, media_type="audio/ogg", headers=CACHED)

    @lru_cache(maxsize=len(SCHEDULE_TABS))
    def schedule_entries(tab, version):
        groups = archive.schedule(tab).listing(tab)
        return templates.get_template("_schedule_entries.html").render(tab=tab, groups=groups)

    @app.get("/schedule")
    def schedule(request: Request, tab: str = "timeline"):
        need_index(request)
        if tab not in dict(SCHEDULE_TABS):
            raise HTTPException(404)
        return page(request, "schedule.html", "schedule", tab=tab, tabs=resolve(SCHEDULE_TABS),
                    entries=schedule_entries(tab, archive.localized_index_version()), original=original)

    @app.get("/schedule/{kind}/{ident}")
    def schedule_entry(request: Request, kind: str, ident: int):
        need_index(request)
        tabs = {"summon": "summons", "event": "events", "shop": "shops"}
        if kind not in tabs:
            raise HTTPException(404)
        tab = tabs[kind]
        found = archive.schedule(tab).find(tab, ident)
        if not found:
            # Pod Programs' timeline links by id; one the Archive doesn't list opens its tab.
            return RedirectResponse(f"/schedule?tab={tabs[kind]}")
        return page(request, f"schedule_{kind}.html", "schedule", item=found, tabs=dict(resolve(SCHEDULE_TABS)), tab=tabs[kind])

    @app.get("/search")
    def search(request: Request, q: str = ""):
        need_index(request)
        return page(request, "search.html", "home", q=q, results=archive.search(q))

    return app
