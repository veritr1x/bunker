"""Tools on iOS: the Android tools runtime, inside the game process.

LunarTear.framework starts Python only when Tools opens and calls start() and
stop() here. Saves are edited by the Go server's LunarEdit, which is already
loaded in this process.
"""

from __future__ import annotations
from Crypto.Util import _raw_api
import hashlib
import importlib
import zipfile

import contextlib
import ctypes
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import sqlite3
import sys
import threading
from urllib.parse import unquote, urlparse


def _fix_pycryptodome():
    # iOS keeps each compiled library in Frameworks/ and leaves a .fwork file
    # naming it. pycryptodome loads its libraries by path, so follow that link.

    original = _raw_api.load_pycryptodome_raw_lib
    packages = Path(_raw_api.__file__).parents[2]

    def load(name, cdecl):
        parts = name.split(".")
        link = packages.joinpath(*parts[:-1], parts[-1] + ".abi3.fwork")
        if link.is_file():
            return _raw_api.load_lib(str(Path(sys.executable).parent / link.read_text().strip()), cdecl)
        return original(name, cdecl)

    _raw_api.load_pycryptodome_raw_lib = load


_fix_pycryptodome()

import android_runtime  # noqa: E402  (needs the fix above first)
import android_archive  # noqa: E402
from bunker_http.serve import serve_in_thread  # noqa: E402
from bunker_text import t  # noqa: E402

_process = ctypes.CDLL(None)
_process.LunarEdit.argtypes = [ctypes.c_char_p] * 3
_process.LunarEdit.restype = ctypes.c_void_p
_process.LunarToolsReport.argtypes = [ctypes.c_char_p]
_process.LunarLog.argtypes = [ctypes.c_char_p]
_process.LunarLog.restype = None
_process.free.argtypes = [ctypes.c_void_p]
# The Archive's converters, in the same Go library (server/cmd/android-bridge).
for _name, _count in (("LunarTexture", 2), ("LunarAudio", 2), ("LunarModel", 2), ("LunarMotion", 3), ("LunarScenario", 2)):
    getattr(_process, _name).argtypes = [ctypes.c_char_p] * _count
    getattr(_process, _name).restype = ctypes.c_void_p
_process.LunarTexture.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int]
# Texture packs: one request to the Go library's own code (mobile.Packs), JSON in and out.
_process.LunarPacks.argtypes = [ctypes.c_char_p] * 2
_process.LunarPacks.restype = ctypes.c_void_p

# Go and Python each include their own SQLite. Never let both use a save at once.
_save_lock = threading.Lock()
_connect = sqlite3.connect
_server = _thread = None
_state = {}


def _report(message):
    _process.LunarToolsReport(str(message).encode())


def _edit(data_root, asset_root, request):
    with _save_lock:
        pointer = _process.LunarEdit(str(data_root).encode(), str(asset_root).encode(), request.encode())
    # Go returns a C string that the caller frees.
    try:
        return ctypes.string_at(pointer).decode()
    finally:
        _process.free(pointer)


def _ensure_readable(path):
    """Let a read-only connection open a WAL database that has no -wal file.

    Go's SQLite deletes game.db-wal and -shm when it closes the save, and
    backups keep the WAL flag without those files. Apple's SQLite cannot open
    such a database read-only, but it keeps both files after a read-write
    connection closes, so one brief read-write open restores them.
    """
    if not os.path.isfile(path) or os.path.exists(path + "-wal"):
        return
    with open(path, "rb") as handle:
        if handle.read(20)[18:20] != b"\x02\x02":  # file format versions 2 mean WAL
            return
    # SQLite opens the file lazily; a query makes it create the files.
    with contextlib.closing(_connect(path)) as connection:
        connection.execute("PRAGMA schema_version").fetchone()


def _connect_readable(database, *args, **kwargs):
    if kwargs.get("uri") and str(database).startswith("file:"):
        parsed = urlparse(str(database))
        if "mode=ro" in parsed.query.split("&"):
            with _save_lock:
                _ensure_readable(unquote(parsed.path))
    return _connect(database, *args, **kwargs)


def _adapt_patcher():
    import android_calendar  # noqa: PLC0415 - deferred until Tools runtime adapts modules
    import android_display  # noqa: PLC0415 - deferred until Tools runtime adapts modules
    import android_mods  # noqa: PLC0415 - deferred until Tools runtime adapts modules
    import android_patcher  # noqa: PLC0415 - deferred until Tools runtime adapts modules

    for module in (android_patcher, android_display, android_calendar, android_mods):
        redirect = module.redirect

        def ios_redirect(redirect=redirect, **kwargs):
            # In the language shown now (Bunker's catalogue): there is no Deploy on iPhone and iPad.
            if "message" in kwargs:
                kwargs["message"] = kwargs["message"].replace(t("pods.runtime.deploy"), t("pods.runtime.restart_ios"))
            return redirect(**kwargs)

        module.redirect = ios_redirect
    # The DualSense touchpad moves the cursor on iPhone and iPad (LunarPad.m).
    import android_controller  # noqa: PLC0415 - deferred until Tools runtime adapts modules

    android_controller.TOUCHPAD = True
    # Texture size goes to Unity on the game's command line, which only Android's launcher sets.
    android_display.TEXTURES = android_display.TEXTURES[:1]
    # Upscaling: MetalFX on iPhone and iPad (LunarUpscale.m) in place of Android's FSR 1 and SGSR.
    android_display.UPSCALE = android_display.UPSCALE[:1] + android_display.UPSCALE_IOS
    # A window of another shape (Stage Manager, a TV): stretch, or keep the game's shape (LunarWindow.m).
    android_display.WINDOW = android_display.WINDOW[:1] + android_display.WINDOW_IOS


def _prepare(data_root, asset_root, tools_root, original_master):
    sqlite3.connect = _connect_readable
    patcher = Path(tools_root) / "patcher"
    patcher.mkdir(parents=True, exist_ok=True)
    origin = patcher / "origin.bin.e"
    if not origin.exists() and Path(original_master).is_file():
        pending = patcher / "origin.pending"
        shutil.copyfile(original_master, pending)
        os.replace(pending, origin)
    config = android_runtime.configure(data_root, asset_root, tools_root, _edit, _report)
    config.SHIM_LUNAR_TEAR_REF = "Bundled iOS server (9e88aeb)"
    android_runtime.TEXTURE = lambda bundle, target, size: _go(_process.LunarTexture, bundle, target, int(size))
    android_runtime.PACKS = lambda request: json.loads(_go(_process.LunarPacks, asset_root, json.dumps(request)))
    android_runtime.prepare_data()


def layer_game_data(data_root, asset_root, tools_root, original_master):
    """After the launcher imported master data by itself (LunarLauncher.m): the game data with its layers (Mods ›
    Challenges, the language pack's texts), as Pod Programs would build it. True when it built them."""
    _prepare(data_root, asset_root, tools_root, original_master)
    import android_challenges  # noqa: PLC0415 - deferred until game data is updated

    return android_challenges.reapply_texts()


def update_data(data_root, asset_root, tools_root, original_master, version):
    """Before the server starts after an update (LunarLauncher.m): the game data
    for this build, the calendar's or a preset's (android_patcher.update_for)."""
    _prepare(data_root, asset_root, tools_root, original_master)
    android_runtime.refresh_language()
    import android_patcher  # noqa: PLC0415 - deferred until Tools runtime adapts modules

    updated = android_patcher.update_for(version)  # a preset or calendar rebuild brings the texts too
    try:
        import android_challenges  # noqa: PLC0415 - deferred until game data is updated

        android_challenges.reapply_texts()  # a revised shipped pack's game data texts
    except Exception:  # noqa: BLE001 — the update stands; Pod Programs › Language can try again
        android_runtime.log.exception("Game data texts not updated")
    return updated


def _log_edits(app):
    """Log the outcome even when an edit is refused before LunarEdit runs.
    Record only the operation, HTTP status and numeric totals, never a player,
    cookie, weapon list, file path or arbitrary error text.
    """

    async def traced(scope, receive, send):
        path = scope.get("path", "")
        if path in ("/gift/room", "/gift/send"):
            action = path[1:]
        elif path.startswith("/users/") and path.endswith("/edit/weapons/grant_all_missing"):
            action = "grant_all_missing"
        else:
            return await app(scope, receive, send)

        status = None

        async def forward(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            elif message["type"] == "http.response.body" and status is not None:
                # These routes return a single JSON response. Log the status
                # alone if the response is empty, split or not JSON.
                line = f"[Pods] {action} HTTP {status}"
                with contextlib.suppress(ValueError):
                    result = json.loads(message.get("body", b""))
                    if isinstance(result, dict):
                        for key in ("room", "applied", "inventory_count"):
                            if type(result.get(key)) is int:
                                line += f" {key}={result[key]}"
                _process.LunarLog(line.encode())
                status = None
            await send(message)

        await app(scope, receive, forward)

    return traced


def start(data_root, asset_root, tools_root, original_master, lunar=""):
    """Prepare the editors and serve them on loopback. Returns url and token as JSON.

    lunar: this device plays on a Lunar Tear server, and this is the address of the forwarder's programs on
    it. data_root is then the folder of the copy of the save (android_lunar).
    """
    global _server, _thread
    if _thread and _thread.is_alive():
        return json.dumps(_state)
    _prepare(data_root, asset_root, tools_root, original_master)
    _adapt_patcher()
    _process.LunarToolsGameLive.restype = ctypes.c_int
    _process.LunarToolsCloseGame.restype = ctypes.c_void_p
    _process.LunarToolsPauseGame.restype = ctypes.c_void_p
    _process.LunarToolsResumeGame.restype = ctypes.c_void_p
    _process.LunarToolsResumeGame.argtypes = [ctypes.c_int]
    android_runtime.game_live = lambda: bool(_process.LunarToolsGameLive())
    android_runtime.close_game = _close_game
    android_runtime.pause_game = lambda: _launcher(_process.LunarToolsPauseGame)
    android_runtime.resume_game = lambda title=True: _launcher(_process.LunarToolsResumeGame, 1 if title else 0)
    if lunar:
        # No server of this device's runs, and no page changes the save: nothing is closed or paused.
        android_runtime.game_live = lambda: False
        android_runtime.close_game = android_runtime.pause_game = lambda: ""
        android_runtime.resume_game = lambda title=True: ""

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    url = "http://127.0.0.1:" + str(sock.getsockname()[1])
    token = secrets.token_urlsafe(32)
    app = android_runtime.create_app(token, url)
    from external_mods import pages  # noqa: PLC0415 - deferred until the app exists

    pages.install(app, Path(tools_root), "ios")
    if lunar:
        import android_lunar  # noqa: PLC0415 - only a device on a Lunar Tear server loads it

        android_lunar.install(app, str(lunar))
        android_lunar.refresh()  # the pages show the save as the server has it now
    # The game on this phone flies its camera (free_cam.c): Pod Programs > Mods offers the switch.
    app.state.free_camera = True
    app.state.real_time_battles = "touch"
    try:
        _server, _thread = serve_in_thread(_log_edits(app), sock, name="lunar-tools")
    except RuntimeError as exc:
        raise RuntimeError("It didn't start. Try again.") from exc
    _state.update(url=url, token=token)
    return json.dumps(_state)


def _close_game():
    """Before a change the game reads only as it launches: the launcher stops the game's server. "" or an error."""
    return _launcher(_process.LunarToolsCloseGame)


def _launcher(function, *arguments):
    """Calls a launcher export that returns "" or an error as a C string the caller frees."""
    pointer = function(*arguments)
    try:
        return ctypes.string_at(pointer).decode()
    finally:
        _process.free(pointer)


def _go(function, *arguments):
    """Calls a Go export that returns "" or an error as a C string the caller frees."""
    pointer = function(*(a if isinstance(a, int) else str(a).encode() for a in arguments))
    try:
        return ctypes.string_at(pointer).decode()
    finally:
        _process.free(pointer)


def _archive_converters():
    """Textures, sounds, models and story scenes convert in the Go library, in this process."""
    return dict(
        decode=lambda bundle, target, size: _go(_process.LunarTexture, bundle, target, int(size)),
        sound=lambda bundle, target: _go(_process.LunarAudio, bundle, target),
        model=lambda actor, target: _go(_process.LunarModel, actor, target),
        motion=lambda clip, actor, target: _go(_process.LunarMotion, clip, actor, target),
        scenario=lambda folder, target: _go(_process.LunarScenario, folder, target),
    )


def archive_start(asset_root, archive_root):
    """The Archive: read only, so it runs beside Lunar Tear and the game. Returns url and token as JSON."""
    return android_archive.start(asset_root, archive_root, _archive_converters())


def archive_build_index(asset_root, archive_root):
    """As the app starts: builds the Archive's index in the background when it is missing or out of
    date, beside the game. Returns its status as JSON (android_archive.index_status)."""
    return android_archive.build_index(asset_root, archive_root, scenario=_archive_converters()["scenario"])


def archive_index_status(asset_root, archive_root):
    return android_archive.index_status(asset_root, archive_root)


def archive_stop():
    """Stops the Archive's server when it closes: Python shares the game's process, and
    the Archive's tables would otherwise stay in its memory for the rest of the game."""
    android_archive.stop()
    return ""


def stop():
    global _server, _thread
    if _server:
        _server.should_exit = True
    if _thread:
        _thread.join(120)
        if _thread.is_alive():
            raise RuntimeError("An editor is still saving. Close Pod Programs again.")
    _server = _thread = None
    _state.clear()
    if "android_lunar" in sys.modules:
        sys.modules["android_lunar"].leave()


# The updater and the modules it imports (the game fixes it applies to UnityFramework).
UPDATER_MODULES = (
    "bunker_ios_update",
    "gimmick_capacity",
    "guerrilla_unlock",
    "remain_days",
    "scroll_snap",
    "text_buffer",
    "ios_regions",
    "ios_region_map",
)


def _file_sha256(path):

    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


@contextlib.contextmanager
def _release_updater(python_zip, sha_python):
    """The updater from the release being installed, read from its Python bundle (python/app/ in the
    zip), or None (a release without one, or one that doesn't load). Its modules stay in place while
    the update is built (it imports its game fixes as it goes), then the installed ones come back.
    The bundle is checked against the release's update.json first: code from it runs only when it
    is the release's."""

    if _file_sha256(python_zip) != sha_python:
        yield None
        return
    with zipfile.ZipFile(python_zip) as bundle:
        names = set(bundle.namelist())
    if not all(f"python/app/{name}.py" in names for name in UPDATER_MODULES):
        yield None
        return
    installed = {name: sys.modules.pop(name) for name in UPDATER_MODULES if name in sys.modules}
    path = os.path.join(python_zip, "python", "app")
    sys.path.insert(0, path)
    try:
        try:
            module = importlib.import_module("bunker_ios_update")
            for name in UPDATER_MODULES[1:]:
                importlib.import_module(name)
            if not callable(getattr(module, "build_ipa", None)):
                module = None
        except Exception:
            module = None
        if module is None:  # the installed modules for the fallback
            for name in UPDATER_MODULES:
                sys.modules.pop(name, None)
            sys.modules.update(installed)
        yield module
    finally:
        if path in sys.path:
            sys.path.remove(path)
        for name in UPDATER_MODULES:
            sys.modules.pop(name, None)
        sys.modules.update(installed)


def build_ipa_update(app_dir, framework_zip, python_zip, sha_framework, sha_python, output_ipa, notices_zip="", sha_notices=""):
    """The launcher's update: the next Bunker IPA, for the player's sideloading tool (bunker_ios_update.py).
    notices_zip is "" when the app keeps its notices.

    The release's own updater builds it, so a fix to the updater reaches the update that brings it:
    with the installed one, an app whose updater had a bug (dates before 1980, fixed in 1.10.3)
    could not update at all. The installed one is kept for a release without its updater."""
    with _release_updater(python_zip, sha_python) as updater:
        if updater is None:
            import bunker_ios_update as updater  # noqa: PLC0415 - choose the bundled updater at run time
        _report(
            "Building with the new version's updater…" if updater.__file__.startswith(python_zip) else "Building with this app's updater…"
        )
        return updater.build_ipa(
            app_dir, framework_zip, python_zip, sha_framework, sha_python, output_ipa, _report, notices_zip or None, sha_notices or None
        )
