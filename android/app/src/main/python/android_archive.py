"""Host for the Archive: its own private loopback server, separate from Pod Programs.

Android calls start() through Chaquopy; iOS calls it from ios_runtime with its
own converters.

The Archive only reads the imported game files and master data, so it runs
beside Lunar Tear and the game; nothing is stopped and the save is never opened.
"""

from __future__ import annotations

import gc
import importlib
import json
import secrets
import socket
import sys
import threading
import time
from pathlib import Path

import bunker_text

_server = None
_thread = None
_base_url = ""
_token = ""


def active_pack(asset_root: Path) -> Path:
    """The language pack the server applies (bunker_language: the translation folder beside assets/)."""
    return asset_root / "translation" / "active.json"


def revision_root(asset_root: Path) -> Path:
    """Revision 0 of the imported files; some dumps keep it under an android/ or ios/ folder."""
    revision = asset_root / "assets" / "revisions" / "0"
    for platform in ("android", "ios"):
        if (revision / platform / "assetbundle").is_dir():
            return revision / platform
    return revision


def packaged(name: str) -> Path:
    """A bundled package's folder. Chaquopy unpacks templates and styles on first import, so import first."""
    return Path(importlib.import_module(name).__file__).resolve().parent


def android_converters():
    """Textures, sounds, models and story scenes convert in the Go library, reached through Java."""
    from java import jclass  # noqa: PLC0415 - Chaquopy Java bridge is Android-only

    native = jclass("org.veritr1x.bunker.NativeBridge")
    return {
        "decode": native.texture,
        "sound": native.audio,
        "model": native.model,
        "motion": native.motion,
        "scenario": native.scenario,
    }


def original_master(asset_root: Path, archive_root: Path) -> tuple[Path, bool]:
    """The game's own master data, which Pod Programs keeps beside the Archive's folder.

    Pod Programs keeps it in files/tools on Android or LunarTools on iOS once it has started;
    otherwise the master data in use is returned, which a patch may change.
    """
    for tools in ("tools", "LunarTools"):
        origin = archive_root.parent / tools / "patcher" / "origin.bin.e"
        if origin.is_file():
            return origin, True
    return asset_root / "assets" / "release" / "20240404193219.bin.e", False


def _tools_on_path():
    """Lunar Base's extract_names and dump_masterdata, which the Archive's index imports."""
    tools = str(packaged("tools"))
    if tools not in sys.path:
        sys.path.insert(0, tools)


def _builder(asset_root: str, archive_root: str, scenario=None):
    """The Archive's index builder for these game files, or None when there is no game text to index."""
    _tools_on_path()
    from archive import app as archive_app  # noqa: PLC0415 - imported after _tools_on_path sets up the tools package

    master, _ = original_master(Path(asset_root), Path(archive_root))
    revision = revision_root(Path(asset_root))
    from archive.regions import language_root  # noqa: PLC0415 - deferred until the index builder is needed

    if not language_root(revision / "assetbundle", "text").is_dir() or not master.is_file():
        return None
    return archive_app.shared_builder(revision, master, Path(archive_root) / "archive.db", scenario)


def index_status(asset_root: str, archive_root: str) -> str:
    """JSON: possible (there are game files to index), ready (the index is current), running, done, total, step, error.

    The launcher asks from its own process: the step is in the language of the pack in use (read again here).
    """
    bunker_text.reload(active_pack(Path(asset_root)))
    builder = _builder(asset_root, archive_root)
    if builder is None:
        return json.dumps({"possible": False, "ready": False, "running": False, "done": 0, "total": 0, "step": "", "error": ""})
    return json.dumps({"possible": True, **builder.status()})


_ANDROID = object()


def build_index(asset_root: str, archive_root: str, scenario=_ANDROID) -> str:
    """The launcher, before it starts the game: builds the index when it is missing or out of date. Returns index_status."""
    bunker_text.reload(active_pack(Path(asset_root)))  # the steps the build reports, in the pack's language
    if scenario is _ANDROID:
        scenario = None
        if _builder(asset_root, archive_root) is not None:
            scenario = android_converters()["scenario"]
    builder = _builder(asset_root, archive_root, scenario)
    if builder is not None and not builder.ready():
        builder.start()
    return index_status(asset_root, archive_root)


def known_host(host: str, names=()) -> bool:
    """Whether a served page was asked for at this computer.

    This matches an IP address, its own name, or a name given with --name. A page elsewhere whose
    own name is made to lead here (DNS rebinding) is not.
    """
    from bunker_http import known_host as core_known_host  # noqa: PLC0415 - deferred so launcher helpers avoid the HTTP core

    return core_known_host(host, names)


def create_app(
    asset_root: Path,
    archive_root: Path,
    token: str,
    origin: str,
    converters=None,
    served=False,
    names=(),
    *,
    original_master_provider=None,
    language=None,
):
    """The Archive. served: for other devices too, as Pod Programs (android_runtime.create_app)."""
    from archive import app as archive_module  # noqa: PLC0415 - deferred until the Archive app is created
    from bunker_http import (  # noqa: PLC0415 - deferred until the Archive app is created
        ARCHIVE_CSP,
        AppConfig,
        AppFactory,
        ErrorConfig,
        LocalAuth,
        SecurityConfig,
        ServedAuth,
        StaticConfig,
    )

    provider = original_master if original_master_provider is None else original_master_provider
    master, original = provider(asset_root, archive_root)
    language_pack = active_pack(asset_root) if language is None else language
    web_static = packaged("lunar_base.web") / "static"
    parent = asset_root if archive_root.name == "LunarArchive" else archive_root.parent
    if served:
        # The desktop server has already configured the location of its data directory.
        from lunar_base.web import config  # noqa: PLC0415 - uses runtime-configured Lunar Base web config

        summon_list = config.GAME_DB_PATH.parent / "summon-list.json"
        auth = ServedAuth.for_names(names=names)
    else:
        summon_list = parent / "saves" / "summon-list.json"
        auth = LocalAuth.for_origin(origin=origin, cookie_name="lunar_archive", token=token)
    factory = AppFactory(
        AppConfig(
            name="Archive",
            auth=auth,
            security=SecurityConfig(csp=ARCHIVE_CSP),
            errors=ErrorConfig(t=bunker_text.t, catch_unhandled=False),
            static=StaticConfig(web_root=web_static, archive_root=archive_module.HERE / "static", mount_legacy=True),
            inner_middleware=(archive_module.language_reload(language_pack),),
        )
    )
    factory.set_state("summon_list", summon_list)
    archive_module.install_archive_app(
        factory.app,
        factory.static_prefix,
        revision_root(asset_root),
        master,
        archive_root,
        original=original,
        **(converters or android_converters()),
    )
    return factory.build()


def start(asset_root: str, archive_root: str, converters=None) -> str:
    """Start the Archive's loopback server and return its URL and token as JSON."""
    global _server, _thread, _base_url, _token  # noqa: PLW0603 - module-level server state
    if _thread and _thread.is_alive():
        return json.dumps({"url": _base_url, "token": _token})
    _tools_on_path()
    import uvicorn  # noqa: PLC0415 - server dependency loaded only when starting the server

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    _base_url = "http://127.0.0.1:" + str(sock.getsockname()[1])
    _token = secrets.token_urlsafe(32)
    app = create_app(Path(asset_root), Path(archive_root), _token, _base_url, converters)
    _server = uvicorn.Server(uvicorn.Config(app, log_config=None, access_log=False, loop="asyncio", http="h11", lifespan="off"))
    _thread = threading.Thread(target=lambda: _server.run(sockets=[sock]), name="lunar-archive", daemon=True)
    _thread.start()
    for _ in range(500):
        if _server.started:
            return json.dumps({"url": _base_url, "token": _token})
        if not _thread.is_alive():
            break
        time.sleep(0.02)
    sock.close()
    raise RuntimeError(bunker_text.t("archive.setup.could_not_start"))


def stop():
    """Stop the Archive's server thread and release the app's tables."""
    global _server, _thread  # noqa: PLW0603 - module-level server state
    if _server:
        _server.should_exit = True
    if _thread:
        _thread.join(30)
    _server = _thread = None
    gc.collect()  # free the app's tables now, reference cycles included
