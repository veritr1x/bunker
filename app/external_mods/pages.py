"""Routes inside the authenticated, serialized local Pod Programs app only."""

from zipfile import BadZipFile

from fastapi import HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse
from fastapi.templating import Jinja2Templates
from pydantic.v1 import StrictBool, StrictStr

from . import ROOT, activate, catalog, install_pack, remove_pack, updates
from .manifest import MOBILE, PLATFORM, PLATFORMS, Id, Model, Scalar

SHARED_TEMPLATES = ROOT.parent / "lunar_base" / "web" / "templates"


class Selection(Model):
    id: Id
    enabled: StrictBool
    values: dict[Id, Scalar]
    digest: StrictStr
    trust: StrictStr = ""


class Version(Model):
    id: Id
    digest: StrictStr
    prior: StrictStr


def local(request):
    """Reject cross-origin requests to the External Mods manager endpoints."""
    if request.headers.get("origin") != str(request.base_url).rstrip("/"):
        raise HTTPException(403, "Open External Mods inside Pod Programs.")


def install(app, tools, platform=PLATFORM):
    """Register the External Mods pages and their request guards on the app."""
    if getattr(app.state, "served", False):
        return
    if platform not in PLATFORMS:
        raise ValueError(f"Unknown player platform {platform}")
    # Only Apply changes the cached files used by the running game.
    safe = {"/external-mods/import", "/external-mods/restore"}
    if platform in MOBILE:
        safe.add("/external-mods/remove")
    guard = getattr(app.state, "game_guard", None)
    if guard is not None:
        guard.register_safe_paths(*safe)
    templates = Jinja2Templates(directory=[str(ROOT), str(SHARED_TEMPLATES)])
    import bunker_text  # noqa: PLC0415 - the mod tools load this module without the app

    bunker_text.install(templates)
    # Match the manifest order on both first render and Refresh.
    templates.env.policies["json.dumps_kwargs"] = {"sort_keys": False}

    app.state.external_mods = True

    @app.get("/external-mods")
    def manager(request: Request):
        return templates.TemplateResponse(
            request,
            "manager.html",
            {
                "active": "external-mods",
                "data": catalog(tools, platform),
            },
        )

    @app.get("/external-mods/library")
    def refresh():
        return catalog(tools, platform)

    @app.post("/external-mods/import")
    def upload(request: Request, file: UploadFile, review: str = ""):
        if review:
            local(request)
        try:
            return {"id": install_pack(tools, file.file, platform, review=review)}
        except updates.ReviewError as exc:
            return exc.info
        except (BadZipFile, OSError, ValueError, RuntimeError, RecursionError) as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/external-mods/restore")
    def restore(request: Request, row: dict):
        local(request)
        try:
            item = Version.parse_obj(row)
            updates.restore(tools, item.id, item.digest, item.prior, platform)
        except (OSError, ValueError, RuntimeError) as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"id": item.id}

    if platform in MOBILE:

        @app.post("/external-mods/remove")
        def remove(request: Request, row: dict):
            local(request)
            try:
                selection = Selection.parse_obj(row)
                remove_pack(tools, selection.id, selection.digest, platform, prior=request.query_params.get("prior", ""))
            except (OSError, ValueError, RuntimeError) as exc:
                raise HTTPException(400, str(exc)) from exc
            return {"removed": selection.id}

    @app.post("/external-mods/apply")
    def apply(request: Request, rows: list[dict]):
        # Native permission is local to this installation. Require a same-origin JSON POST.
        local(request)
        try:
            changed = activate(tools, [Selection.parse_obj(row) for row in rows], platform)
        except (OSError, ValueError, RuntimeError, SystemExit) as exc:
            raise HTTPException(400, str(exc)) from exc
        return JSONResponse({"rebuilt": changed}, headers={} if changed else {"X-Bunker-Unchanged": "1"})
