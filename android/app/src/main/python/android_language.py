"""Pod Programs › Language: play in a language the game never had.

The choice is a copy of the chosen pack at <assetRoot>/translation/active.json, which the server
applies as it starts (overlays/server/internal/translation). Choosing goes through Pod Programs'
game guard like any change: the server stops, the pack is set, the server starts again with it and
the game goes back to its title screen.
"""

from __future__ import annotations

from urllib.parse import urlencode

import bunker_text
import pod_file_cache
from bunker_language import ENGLISH_TEXTS, MAX_PACK_BYTES, SHIPPED_DIR, Languages, PackError, for_config, read_pack
from bunker_text import number, t, t_count
from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import JSONResponse, RedirectResponse
from lunar_base.web import config
from pod_template_cache import page_templates as templates

router = APIRouter()
SHIPPED = SHIPPED_DIR


def languages() -> Languages:
    """Return the language pack manager for the configured directories."""
    return for_config(config, SHIPPED)


def text_languages() -> set[str]:
    """Return the languages with game text present in the revisions directory."""
    revision = config.REVISIONS_DIR / "0"
    return {lang for tree in ("", "android", "ios") for lang in ("en", "ja") if (revision / tree / "assetbundle" / "text" / lang).is_dir()}


def japanese(status: dict) -> bool:
    """Whether the server's status or game files indicate Japanese."""
    # A shared multilingual dump serves both clients. The server identifies
    # the active region from its master even when the pack is off.
    return status.get("sourceLanguage") == "ja" or text_languages() == {"ja"}


def supported() -> bool:
    """Whether any supported game text languages are present."""
    return bool(text_languages())


def texts(n: int) -> str:
    """Format a count of texts in the chosen language, such as "1 text" or "2,345 texts"."""
    return t_count("pods.language.texts", n, count=number(n))


def describes(status: dict, current: str, packs) -> bool:
    """Whether the server's status (from its last start) is about the current choice, or about one made before it."""
    state = status.get("state")
    if current == "en":
        return state == "off"
    if current == "other" or (state == "failed" and not status.get("language")):
        return True  # nothing to compare: a pack the page does not list, or one the server could not read
    if state == "off":
        return False  # a pack was chosen since the server last started
    pack = next((p for p in packs if f"{p.source}:{p.language}" == current), None)
    if pack is None or status.get("language") != pack.language or (status.get("version") or "") != (pack.version or ""):
        return False
    # Different files can share a language and version, especially during review.
    if status.get("packHash"):
        digest = pod_file_cache.read(pack.path, pod_file_cache.sha256)
        return digest is not None and digest.hex() == status["packHash"]
    return True


def status_line(status: dict, current: str = "", packs=()) -> str:
    """Return the human-readable status line for the language page."""
    if not describes(status, current, packs):
        return t("pods.language.waiting")
    name = status.get("name") or status.get("language")
    state = status.get("state")
    if state == "building":
        return t("pods.language.building", name=name)
    if state == "ready":
        kept = len(status.get("skipped") or [])
        bundles = status.get("bundles", 0)
        files = t_count("pods.language.text_files", bundles, count=number(bundles))
        if kept:
            if japanese(status):
                message = t("pods.language.kept_original", name=name, files=files, kept=number(kept))
            else:
                message = t("pods.language.ready_kept", name=name, files=files, kept=number(kept))
        else:
            message = t("pods.language.ready", name=name, files=files)
        if status.get("pendingList"):
            message += " " + t("pods.language.next_list")
        return message
    error = status["error"] if "error" in status else t("pods.language.unknown_error")
    if state == "failed" and not name:
        return t("pods.language.unreadable", error=error)
    if state == "failed":
        return t("pods.language.not_applied", name=name, error=error)
    return ""


@router.get("/language")
def view(request: Request, message: str = "", error: str = ""):
    """Render the language settings page with the current pack and server status."""
    langs = languages()
    langs.refresh()  # a revised shipped pack, if launchers did not already bring it in
    packs = langs.packs()  # read once: a full pack is tens of MB
    status = langs.status()
    current = langs.active(packs)
    return templates.TemplateResponse(
        request,
        "language.html",
        {
            "english_texts": ENGLISH_TEXTS,
            "max_pack_bytes": MAX_PACK_BYTES,
            "active": "language",
            "packs": packs,
            "current": current,
            "status": status,
            "status_line": status_line(status, current, packs),
            "japanese": japanese(status),
            "status_state": status.get("state") if describes(status, current, packs) else "waiting",
            "supported": supported(),
            "texts": texts,
            "message": message,
            "error": error,
        },
    )


def unchanged(response):
    """The game's language did not change: the game plays on (android_runtime.changed_game)."""
    response.headers["X-Bunker-Unchanged"] = "1"
    return response


def _choice_files(langs):
    """The files a choice writes (the active pack, the shipped choice), as they are now: path → bytes or None."""
    return {path: (path.read_bytes() if path.is_file() else None) for path in (langs.active_path, langs.choice_path) if path}


def _put_back(files):
    for path, data in files.items():
        if data is None:
            path.unlink(missing_ok=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)


@router.post("/language")
def choose(choice: str = Form("")):  # noqa: PLR0911 - route returns a redirect for each outcome
    """Apply the chosen language pack and redirect with the outcome."""
    if not choice:
        return unchanged(redirect(error=t("pods.language.choose_first")))
    if choice != "en" and not supported():  # Restoring the original stays possible, to clear a pack left from other game files
        return redirect(error=t("pods.language.no_text"))
    langs = languages()
    import android_challenges as challenges  # noqa: PLC0415 - deferred until a language choice applies game texts

    if choice == langs.active():
        # In use: the game data is tried again (a rebuild that failed before, a master imported since).
        try:
            rebuilt = challenges.reapply_texts()
        except Exception as exc:
            return redirect(error=t("pods.language.apply_failed", error=str(exc)))
        response = redirect(message=t("pods.language.in_use"))
        return response if rebuilt else unchanged(response)
    before = _choice_files(langs)
    try:
        langs.choose(choice)
    except PackError as exc:
        return redirect(error=str(exc))
    bunker_text.reload()  # Bunker's own pages follow the choice at once
    try:
        challenges.reapply_texts()  # the game data's texts (shop lines, gift texts…) follow it too
    except Exception as exc:
        _put_back(before)
        bunker_text.reload()
        return redirect(error=t("pods.language.apply_failed", error=str(exc)))
    import android_runtime  # noqa: PLC0415 - deferred until a language change needs the runtime next step

    if choice == "en":
        if japanese(langs.status()):
            return redirect(message=t("pods.language.chose_original", next=android_runtime.next_step()))
        return redirect(message=t("pods.language.chose_english", next=android_runtime.next_step()))
    return redirect(message=t("pods.language.pack_set", next=android_runtime.next_step()))


@router.post("/language/preview")
def preview_pack(pack: UploadFile = File(...)):  # noqa: B008 - FastAPI file dependency marker
    """Describe a proposed file using the real loader's checks without installing it."""
    try:
        info = read_pack(pack.file.read(MAX_PACK_BYTES + 1))
    except PackError as exc:
        return unchanged(JSONResponse({"error": str(exc)}))
    return unchanged(
        JSONResponse(
            {
                "language": info.language,
                "name": info.name,
                "version": info.version,
                "texts": info.texts,
                "percent": info.percent,
            }
        )
    )


@router.post("/language/load")
def load(pack: UploadFile = File(...)):  # noqa: B008 - FastAPI file dependency marker
    """Load an uploaded language pack and redirect with the result."""
    data = pack.file.read(MAX_PACK_BYTES + 1)
    try:
        info = languages().load(data)
    except PackError as exc:
        return redirect(error=str(exc))
    return redirect(message=t("pods.language.loaded", name=info.name, texts=texts(info.texts)))


@router.post("/language/remove")
def remove(language: str = Form(...)):
    """Remove a loaded language pack and redirect with the result."""
    langs = languages()
    in_use = langs.active() == f"loaded:{language}"
    try:
        langs.remove(language)
    except PackError as exc:
        return redirect(error=str(exc))
    if in_use:
        bunker_text.reload()
        import android_challenges as challenges  # noqa: PLC0415 - deferred until removing a pack reapplies game texts

        try:
            challenges.reapply_texts()  # back to the game data's own English
        except Exception as exc:
            return redirect(error=t("pods.language.apply_failed", error=str(exc)))
        import android_runtime  # noqa: PLC0415 - deferred until a language change needs the runtime next step

        if japanese(langs.status()):
            message = (
                t("pods.language.removed", language=language) + " " + t("pods.language.chose_original", next=android_runtime.next_step())
            )
            return redirect(message=message)
        return redirect(message=t("pods.language.removed_in_use", language=language, next=android_runtime.next_step()))
    return unchanged(redirect(message=t("pods.language.removed", language=language)))


def redirect(**kwargs):
    """Redirect to the language page with the given query parameters."""
    return RedirectResponse("/language?" + urlencode(kwargs), status_code=303)
