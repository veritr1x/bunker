"""Offline Android host for the vendored Lunar Base UI and master-data patcher.

Desktop process execution is replaced by the same grant engine linked into JNI.
Paths are supplied by our private Android service, never inferred from the host.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib
import io
import json
import logging
import os
import secrets
import shutil
import socket
import sqlite3
import sys
import threading
from datetime import UTC, datetime
from pathlib import Path

import bunker_language
import bunker_text
import bunker_warm
import pod_file_cache
from archive.regions import game_text
from bunker_text import t
from pod_database import database_uri

log = logging.getLogger("bunker.tools")
_server = None
_thread = None
_base_url = ""
_token = ""
_native = None
# The game's texture decoder (bundle, target PNG, longest side) -> "" or an error,
# set by each platform's start: banner art for the Schedule page's timeline.
TEXTURE = None
# The game's world map reader (bundle, target JSON) -> "" or an error, set by the second
# screen's start (second_runtime.py): a chapter map's placement and a level's points.
WORLD_MAP = None
# Texture packs (Pod Programs › Texture packs): one request to the server's own code (mobile.Packs),
# a dict in and a dict out, set by each platform's start; None where there is no bridge.
PACKS = None
_data_root = None
_asset_root = None
_report = lambda message: None


def cli(module, arguments):
    """Call a bundled CLI in-process. Requests are serialized by our middleware."""
    old = sys.argv
    output = io.StringIO()
    try:
        sys.argv = [module.__name__, *map(str, arguments)]
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            try:
                module.main()
            except SystemExit as exc:
                if exc.code not in (None, 0):
                    raise RuntimeError(output.getvalue()[-2000:] or str(exc)) from exc
    finally:
        sys.argv = old
    return output.getvalue()


# Beside the names prepare_data extracts: the game text's summon titles, by art ("gacha.title.<art>").
GAME_TITLES = "gacha_titles.json"


def read_json(path, default=None):
    """A JSON file's value, or default when it is missing or damaged."""
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return default


def write_json(path, value, **options):
    """Writes through a temporary file, so a crash never leaves a half-written file."""
    path = Path(path)
    pending = path.with_name(path.name + ".tmp")
    pending.write_text(json.dumps(value, **options))
    pending.replace(path)


# Fingerprints kept on disk: the master data, its copies and candidates; the oldest go first.
_KEPT_FINGERPRINTS = 64
_fingerprints = {"path": None, "kept": None}
_fingerprints_lock = threading.Lock()


def keep_fingerprints(path):
    """Keep fingerprints in this file from one run to the next (configure())."""
    with _fingerprints_lock:
        _fingerprints.update(path=Path(path), kept=None)


def _kept_fingerprints():
    # {path: [the file's identity, its digest]}; anything else in the file counts as nothing kept.
    kept = _fingerprints["kept"]
    if kept is None:
        kept = {}
        with contextlib.suppress(OSError, ValueError):
            was = json.loads(_fingerprints["path"].read_text(encoding="utf-8"))
            if isinstance(was, dict):
                kept = {name: entry for name, entry in was.items() if isinstance(entry, list) and len(entry) == 2}
        _fingerprints["kept"] = kept
    return kept


def fingerprint(path):
    """Return the SHA-256 hex digest of a file's bytes, read once while the file stays as it is.

    The master data is asked for at every start and by several pages each time they open, and the phone starts
    Pod Programs in a new process at every opening: the digest is kept in memory and, once configure() names
    a file, on disk, under the file's identity (pod_file_cache.version).
    """
    path = Path(path)
    stamp = pod_file_cache.version(path)
    name = str(path)
    if stamp is not None and _fingerprints["path"] is not None:
        with _fingerprints_lock:
            was = _kept_fingerprints().get(name)
        if was and was[0] == list(stamp) and isinstance(was[1], str):
            return was[1]
    digest = pod_file_cache.read(path, pod_file_cache.sha256)
    if digest is None:  # as before for a file that cannot be read: the error says why
        return hashlib.sha256(path.read_bytes()).hexdigest()
    value = digest.hex()
    if stamp is not None and _fingerprints["path"] is not None and pod_file_cache.version(path) == stamp:
        with _fingerprints_lock:
            kept = _kept_fingerprints()
            kept.pop(name, None)
            kept[name] = [list(stamp), value]
            while len(kept) > _KEPT_FINGERPRINTS:
                kept.pop(next(iter(kept)))
            # Not being able to keep it only costs the next run the reading.
            with contextlib.suppress(OSError):
                pending = _fingerprints["path"].with_name(_fingerprints["path"].name + ".tmp")
                pending.write_text(json.dumps(kept), encoding="utf-8")
                pending.replace(_fingerprints["path"])
    return value


def configure(data_root, asset_root, tools_root, native, reporter=None):
    """Configure Bunker's runtime paths, native bridge and web services."""
    global _native, _data_root, _asset_root, _report  # noqa: PLW0603 - runtime bridge state is patched by tests
    _native = native
    _data_root, _asset_root = str(data_root), str(asset_root)
    _report = reporter or (lambda message: None)
    os.environ["LUNAR_TEAR_DIR"] = str(asset_root)
    from lunar_base.web import config  # noqa: PLC0415 - Lunar Base: reads runtime paths after LUNAR_TEAR_DIR is set

    config.GAME_DB_PATH = Path(data_root) / "game.db"
    config.DATA_DIR = Path(tools_root)
    config.BACKUP_DIR = config.DATA_DIR / "backups"
    config.MASTERDATA_DIR = config.DATA_DIR / "masterdata"
    config.NAMES_DIR = config.DATA_DIR / "names"
    config.ASSETS_DIR = Path(asset_root) / "assets"
    config.RELEASE_DIR = config.ASSETS_DIR / "release"
    config.REVISIONS_DIR = config.ASSETS_DIR / "revisions"
    config.OTHER_LUNAR_TEAR_DIRS = []
    config.SHIM_LUNAR_TEAR_REF = "Bundled Android server (9e88aeb)"
    config.find_master_data_bin = lambda: config.RELEASE_DIR / "20240404193219.bin.e"
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    bunker_text.keep_compiled(config.DATA_DIR / "templates")
    keep_fingerprints(config.DATA_DIR / "fingerprints.json")
    sys.path.insert(0, str(config.ROOT / "tools"))
    adapt_services()
    return config


def adapt_services():
    """Install Android service hooks for backups, restore and editing shims."""
    from lunar_base.web import config  # noqa: PLC0415 - uses runtime-configured Lunar Base web config
    from lunar_base.web.services import backup_service, service_control  # noqa: PLC0415 - Lunar Base services read runtime-configured paths

    service_control.available = lambda: False
    service_control.unavailable_reason = lambda: t("pods.runtime.cannot_stop_server")
    service_control.is_active = lambda: False
    # Restore is offered while the game runs: restoring is a change the game
    # guard asks to close the game for (install_game_guard), not a reason to
    # disable the button because the game's server is listening.
    backup_service.detect_lunar_tear_running = lambda: ""
    # The desktop tool uses second-resolution filenames, which collide on a
    # fast sequence of edits. Retain every snapshot with microsecond precision.
    # Bunker's own reasons (REASONS): switching players is backed up like any
    # other edit; the server takes a snapshot before a new Bunker version first
    # opens the save (backup_<time>_update.db: it keeps the newest three itself,
    # the ordinary retention leaves them alone); Pod Programs › Gift, Deck
    # Builder, Story Jump and Mission Editor back the save up before each change
    # (android_gift.send, android_deckbuilder.write, android_story.jump,
    # android_arena.set_points, android_missions.set_missions).
    for reason in REASONS:
        if reason not in backup_service.VALID_REASONS:
            backup_service.VALID_REASONS = (*backup_service.VALID_REASONS, reason)
    # Each backup's reason, in the chosen language as the page is drawn (BackupInfo.reason_display).
    backup_service.reason_label = reason_label

    def prune(n):
        ordinary = [b for b in backup_service.list_backups() if b.reason != "update"]
        for b in ordinary[n:]:
            with contextlib.suppress(OSError):
                b.path.unlink()
        return max(0, len(ordinary) - n)

    backup_service.prune_to_last_n = prune

    def backup(reason="manual"):
        if reason not in backup_service.VALID_REASONS:
            raise ValueError(t("pods.runtime.bad_backup_reason"))
        from lunar_base.web import config  # noqa: PLC0415 - uses runtime-configured Lunar Base web config

        if not config.GAME_DB_PATH.is_file():
            raise FileNotFoundError(t("pods.runtime.no_save"))
        backup_service.ensure_dirs()
        timestamp = datetime.now(tz=UTC).astimezone().strftime("%Y-%m-%dT%H-%M-%S-%f")
        dest = config.BACKUP_DIR / f"backup_{timestamp}-{secrets.token_hex(8)}_{reason}.db"
        pending = dest.with_suffix(".partial")
        try:
            with (
                contextlib.closing(sqlite3.connect(database_uri(config.GAME_DB_PATH, "mode=ro"), uri=True)) as source,
                contextlib.closing(sqlite3.connect(pending)) as target,
            ):
                source.backup(target)
            info = backup_service._info_from_path(dest, pending.stat())  # noqa: SLF001 - shared backup helper
            pending.replace(dest)
        finally:
            pending.unlink(missing_ok=True)
        backup_service.prune_to_last_n(config.BACKUP_RETENTION)
        return info

    backup_service.create_backup = backup

    def swap(path):
        from lunar_base.web import config  # noqa: PLC0415 - uses runtime-configured Lunar Base web config

        target = config.GAME_DB_PATH
        stage = target.with_suffix(".restore-tmp")
        try:
            with contextlib.closing(sqlite3.connect(database_uri(path, "mode=ro"), uri=True)) as source:
                if source.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise ValueError(t("pods.runtime.backup_damaged"))
                if source.execute("SELECT count(*) FROM sqlite_master WHERE name='users'").fetchone()[0] != 1:
                    raise ValueError(t("pods.runtime.not_a_backup"))
                # A SQLite backup includes WAL content and produces a standalone file.
                stage.unlink(missing_ok=True)
                with contextlib.closing(sqlite3.connect(stage)) as output:
                    source.backup(output)
            if target.exists():
                with contextlib.closing(sqlite3.connect(target)) as current:
                    busy, _, _ = current.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
                    if busy:
                        raise ValueError(t("pods.runtime.save_in_use"))
            for suffix in ("-wal", "-shm"):
                Path(str(target) + suffix).unlink(missing_ok=True)
            with stage.open("r+b") as handle:
                os.fsync(handle.fileno())
            stage.replace(target)
        finally:
            stage.unlink(missing_ok=True)

    backup_service._swap_database = swap  # noqa: SLF001 - shared backup hook

    def restore(filename, *, manage_server=False):
        from lunar_base.web import config  # noqa: PLC0415 - uses runtime-configured Lunar Base web config

        source = (config.BACKUP_DIR / filename).resolve()
        if source.parent != config.BACKUP_DIR.resolve() or not source.is_file():
            raise FileNotFoundError(t("pods.runtime.snapshot_not_found"))
        blocker = backup_service.detect_lunar_tear_running()
        if blocker:
            raise backup_service.RestoreBlocked(blocker)
        info = backup_service._info_from_path(source)  # noqa: SLF001 - shared backup helper
        # Protect the selected oldest snapshot from retention pruning when the
        # pre-restore snapshot is created.
        selected = config.DATA_DIR / "restore-selected.db"
        try:
            shutil.copyfile(source, selected)
            if config.GAME_DB_PATH.exists():
                backup("pre-restore")
            swap(selected)
            return backup_service.RestoreResult(source=info, steps=(t("pods.runtime.previous_save_backed_up"),), server_restarted=False)
        finally:
            selected.unlink(missing_ok=True)

    backup_service.restore_backup = restore
    for name, error in (
        ("grant", "GrantError"),
        ("costume", "CostumeError"),
        ("weapon", "WeaponError"),
        ("upgrade", "UpgradeError"),
        ("memoir", "MemoirError"),
    ):
        module = importlib.import_module("lunar_base.web.services." + name + "_service")
        exception = getattr(module, error)

        def invoke(payload, *, timeout=300, exception=exception):
            result = json.loads(_native(_data_root, _asset_root, json.dumps(dict(payload, backup_dir=str(config.BACKUP_DIR)))))
            if not result.get("ok"):
                raise exception(result.get("error", t("pods.runtime.edit_failed")))
            return result

        module._ensure_shim_available = lambda: None  # noqa: SLF001 - shared service hook
        module._invoke_shim = invoke  # noqa: SLF001 - shared service hook


# Backup reasons as players read them (BackupInfo.reason_display): lunar-base's and Bunker's.
REASONS = {
    "manual": "pods.backup.reason.manual",
    "auto": "pods.backup.reason.auto",
    "item-editor": "pods.backup.reason.item_editor",
    "costume-editor": "pods.backup.reason.costume_editor",
    "weapon-editor": "pods.backup.reason.weapon_editor",
    "upgrade-manager": "pods.backup.reason.upgrade_manager",
    "memoir-editor": "pods.backup.reason.memoir_editor",
    "pre-restore": "pods.backup.reason.pre_restore",
    "player-switch": "pods.backup.reason.player_switch",
    "player-delete": "pods.backup.reason.player_delete",
    "update": "pods.backup.reason.update",
    "gift": "pods.backup.reason.gift",
    "deck builder": "pods.backup.reason.deck_builder",
    "story jump": "pods.backup.reason.story_jump",
    "story rewind": "pods.backup.reason.story_rewind",
    "arena points": "pods.backup.reason.arena_points",
    "mission editor": "pods.backup.reason.mission_editor",
}


def reason_label(reason):
    """A backup's reason in the chosen language; an unknown one as its file names it."""
    return t(REASONS[reason]) if reason in REASONS else reason


@contextlib.contextmanager
def _preparing():
    """One process prepares the game's tables at a time.

    On Android Pod Programs and the second screen (second_runtime.py) each run this in their own process, and one
    must not clear the other's half-made folder. Where there is no fcntl (Windows) there is one process, and nothing
    to wait for.
    """
    from lunar_base.web import config  # noqa: PLC0415 - uses runtime-configured Lunar Base web config

    try:
        import fcntl  # noqa: PLC0415 - POSIX-only module, unavailable on Windows
    except ImportError:
        yield
        return
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    with (config.DATA_DIR / "prepare.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def prepare_data(*, single_process=False):
    """Prepare the unpacked tables. A standalone host has one startup and no flock."""
    with contextlib.nullcontext() if single_process else _preparing():
        _prepare_data()
        import android_patcher  # noqa: PLC0415 - avoids circular import with android_patcher

        android_patcher.register_builder()


def _prepare_data():
    from lunar_base.web import config  # noqa: PLC0415 - uses runtime-configured Lunar Base web config
    from tools import dump_masterdata, extract_names  # noqa: PLC0415 - imported after configure adds bundled tools to sys.path

    master = config.find_master_data_bin()
    if not master.is_file():
        raise FileNotFoundError(t("pods.runtime.import_master_first"))
    marker = config.DATA_DIR / "catalog-version.json"
    revision = config.REVISIONS_DIR / "0" / "android" / "list.bin"
    if not revision.exists():
        revision = config.REVISIONS_DIR / "0" / "list.bin"
    signature = {"master": fingerprint(master), "catalog": fingerprint(revision) if revision.exists() else None, "format": 6}
    text_root = game_text(config.REVISIONS_DIR, extract_names)
    if text_root.name != "en":
        signature["text"] = text_root.name
    if read_json(marker) == signature:
        return
    _report(t("pods.runtime.reading_data"))
    # Decode every table and fail if any table is malformed; the desktop CLI
    # otherwise prints errors and exits successfully with an incomplete catalog.
    import msgpack  # noqa: PLC0415 - heavy decoder loaded only when rebuilding the catalog
    from Crypto.Cipher import AES  # noqa: PLC0415 - heavy decoder loaded only when rebuilding the catalog
    from Crypto.Util.Padding import unpad  # noqa: PLC0415 - heavy decoder loaded only when rebuilding the catalog

    decoded = unpad(
        AES.new(bytes.fromhex(dump_masterdata.DEFAULT_KEY), AES.MODE_CBC, bytes.fromhex(dump_masterdata.DEFAULT_IV)).decrypt(
            master.read_bytes()
        ),
        AES.block_size,
    )
    try:
        toc = msgpack.unpackb(decoded, raw=False, strict_map_key=False)
        blob = b""
    except msgpack.ExtraData as exc:
        toc, blob = exc.unpacked, exc.extra
    schemas = dump_masterdata.load_schemas()
    stage = config.DATA_DIR / "masterdata.pending"
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir()
    for table, (offset, length) in toc.items():
        rows = dump_masterdata.decompress_table(blob, offset, length)
        if table in schemas:
            name, columns = schemas[table]
            rows = dump_masterdata.rows_to_dicts(rows, columns)
            name += "Table"
        else:
            name = table
        (stage / (name + ".json")).write_text(json.dumps(rows, ensure_ascii=False))
    shutil.rmtree(config.MASTERDATA_DIR, ignore_errors=True)
    stage.rename(config.MASTERDATA_DIR)
    _report(t("pods.runtime.preparing_names"))
    config.NAMES_DIR.mkdir(exist_ok=True)
    kinds = (
        "consumables",
        "materials",
        "important_items",
        "costumes",
        "characters",
        "weapons",
        "companions",
        "thoughts",
        "parts",
        "parts_groups",
        "event_quests",
        "main_quests",
        "gacha_banners",
        "shops",
    )
    for kind in kinds:
        if kind in extract_names.KIND_CONFIG:
            extract_names.extract_kind(kind, config.MASTERDATA_DIR, text_root, config.NAMES_DIR)
    # Every summon title of the game text, by art: Content names the summons no home banner opens by them
    # (android_content._game_titles). Format 5 has it.
    titles = extract_names.load_bundle_entries(text_root, "gacha_title", [""])
    write_json(config.NAMES_DIR / GAME_TITLES, {k: v for k, v in sorted(titles.items()) if k.startswith("gacha.title.")})
    for name in ("names", "costume", "weapon", "karma", "upgrade", "memoir"):
        importlib.reload(importlib.import_module("lunar_base.web.services." + name + "_service"))
    adapt_services()
    write_json(marker, signature)


# Pod Programs opens while the game keeps running. These changes are read by
# the server or the game later (summon rates and roulette before each draw,
# mods as each is used,
# display at the next launch, the timeline's filter, a backup copied with
# SQLite's online backup), so they need nothing closed.
LIVE_SAFE = frozenset(
    (
        "/gacha",
        "/gacha/roulette",
        "/gacha/preset",
        "/mods",
        "/mods/preset",
        "/display",
        "/controller",
        "/patcher/calendar/timeline",
        "/backups/create",
        "/story/preview",  # a dry run on a copy of the save, from the tables the running server serves
        "/language/preview",
        "/language/load",  # a loaded pack is only kept; choosing it is the change
        # a texture pack is added beside the game and stays off; switching it on is the change
        "/textures/add-link",
        "/textures/upload",
        "/textures/upload/finish",
        "/textures/upload/discard",
        "/textures/cancel",
        "/textures/discard",
    )
)
# These change what the game reads only as it launches: they move its clock
# back (the calendar turned off, "Show original dates"), and the game keeps
# day markers in memory that only a fresh start clears (client-days.reset,
# GameProcessProvider, LunarLauncher.m). The game is closed first, without
# asking (ServerService.closeGameForTools, or the iOS launcher).
CLOSES = frozenset(("/patcher/calendar/view", "/patcher/calendar/off", "/patcher/new-day", "/patcher/calendar/next-day"))
# Any other change edits the save, the master data or the calendar, which the
# server reads as it starts and the game as it signs in: the server stops for
# the change and starts again after it (pause_game, resume_game), and the game
# goes back to its title screen to sign in again (interceptor.ReturnToTitle).
# The game keeps running throughout.

# Set as Pod Programs starts: whether the game and its server are running, a
# call that stops them, and the two around a change beside the game (each
# returns "" or an error). Without them, nothing runs.
game_live = lambda: False
close_game = lambda: ""
pause_game = lambda: ""
resume_game = lambda title=True: ""


def _live():
    return game_live()


def _close():
    return close_game()


def _pause():
    return pause_game()


def _resume(title=True):
    return resume_game(title)


def changed_game(response):
    """Whether a change's response may have changed what the game loads.

    Delegates to the shared core guard semantics (X-Bunker-Unchanged, X-Bunker-Keep-Playing, 4xx/5xx, and error
    redirects keep the game playing).
    """
    from bunker_http import changed_game as core_changed_game  # noqa: PLC0415 - deferred so runtime helpers avoid the HTTP core

    return core_changed_game(response)


# Served to other devices (desktop_runtime.py --listen), a change in CLOSES cannot close the game on them: it is
# made as any other, and its message asks for the game to be restarted on each device, whose launcher clears the
# day markers before that start. The core guard keeps that per-request context (bunker_http.RESTART_DEVICES).
def next_step():
    """How a change reaches the game, for the message after it."""
    from bunker_http import GameGuard, GameHooks, GuardTexts  # noqa: PLC0415 - deferred so runtime helpers avoid the HTTP core

    guard = GameGuard(texts=GuardTexts(t=t), control=GameHooks(live_fn=_live))
    return guard.next_step()


def _game_guard(live, close, pause, resume):
    from bunker_http import GameGuard, GameHooks, GuardTexts  # noqa: PLC0415 - deferred so runtime helpers avoid the HTTP core

    return GameGuard(
        texts=GuardTexts(t=t),
        control=GameHooks(live_fn=live, close_fn=close, pause_fn=pause, resume_fn=resume),
        safe_paths=lambda: LIVE_SAFE,
        closes_paths=lambda: CLOSES,
        logger=log,
    )


def install_game_guard(app, live, close, pause=_pause, resume=_resume):
    """Install the Pod Programs game guard on the app, reusing an existing one."""
    from bunker_http import GameGuard, install_guard  # noqa: PLC0415 - deferred so runtime helpers avoid the HTTP core

    guard = getattr(app.state, "game_guard", None)
    if not isinstance(guard, GameGuard):
        guard = _game_guard(live, close, pause, resume)
        app.state.game_guard = guard
    install_guard(app, guard, served=bool(getattr(app.state, "served", False)))


def create_app(token, origin, served=False, names=()):
    """Create the Pod Programs app.

    served: for other devices too (desktop_runtime.py --listen), without the cookie (the owner's LAN or VPN is
    trusted), by this computer's address, its own name or one of names (android_archive.known_host); a change must
    still come from the pages themselves (Origin http://<Host>).
    """
    # Generated Lunar Base routes (lunar_base.web.app's lunar_base/web/routes modules) still construct Jinja2Templates at
    # import time; Pods' own route modules get t() from pod_template_cache.LazyTemplates on first use.
    from fastapi.responses import RedirectResponse  # noqa: PLC0415 - deferred until the web app is created
    from lunar_base.web import config  # noqa: PLC0415 - uses runtime-configured Lunar Base web config
    from starlette.concurrency import run_in_threadpool  # noqa: PLC0415 - deferred until the web app is created

    bunker_text.install_everywhere()
    import android_arena  # noqa: PLC0415 - deferred until app creation after bunker_text.install_everywhere()
    import android_calendar  # noqa: PLC0415 - deferred until app creation after bunker_text.install_everywhere()
    import android_controller  # noqa: PLC0415 - deferred until app creation after bunker_text.install_everywhere()
    import android_deckbuilder  # noqa: PLC0415 - deferred until app creation after bunker_text.install_everywhere()
    import android_display  # noqa: PLC0415 - deferred until app creation after bunker_text.install_everywhere()
    import android_gacha  # noqa: PLC0415 - deferred until app creation after bunker_text.install_everywhere()
    import android_gift  # noqa: PLC0415 - deferred until app creation after bunker_text.install_everywhere()
    import android_items  # noqa: PLC0415 - deferred until app creation after bunker_text.install_everywhere()
    import android_language  # noqa: PLC0415 - deferred until app creation after bunker_text.install_everywhere()
    import android_missions  # noqa: PLC0415 - deferred until app creation after bunker_text.install_everywhere()
    import android_mods  # noqa: PLC0415 - deferred until app creation after bunker_text.install_everywhere()
    import android_players  # noqa: PLC0415 - deferred until app creation after bunker_text.install_everywhere()
    import android_story  # noqa: PLC0415 - deferred until app creation after bunker_text.install_everywhere()
    import android_textures  # noqa: PLC0415 - deferred until app creation after bunker_text.install_everywhere()
    import bunker_ui  # noqa: PLC0415 - deferred until app creation after bunker_text.install_everywhere()
    from android_patcher import router  # noqa: PLC0415 - avoids circular import with android_patcher
    from bunker_http import (  # noqa: PLC0415 - deferred until app creation after bunker_text.install_everywhere()
        PODS_CSP,
        AppConfig,
        AppFactory,
        ErrorConfig,
        LocalAuth,
        RequestStateConfig,
        SecurityConfig,
        ServedAuth,
        StaticConfig,
        is_static,
        middleware_from_dispatch,
        reload_middleware,
        serialize_requests,
    )
    from lunar_base.web.app import create_app as base_app  # noqa: PLC0415 - Lunar Base: deferred until app creation after bunker_text.install_everywhere()

    def is_media(request):
        path = request.url.path
        return request.method in ("GET", "HEAD") and (path.startswith("/program-art/") or is_static(request))

    # Only resolve a bare editor shortcut. Explicit /users/... links keep
    # their requested player and each editor keeps its own route format.
    editor_routes = {
        "/weapons": "edit/weapons",
        "/costumes": "edit/costumes",
        "/items": "edit/items",
        "/upgrades": "upgrades",
        "/memoirs": "memoirs",
    }

    async def editor_shortcuts(request, call_next):
        editor = editor_routes.get(request.url.path)
        if request.method == "GET" and editor:
            player = await run_in_threadpool(android_players.device_player)
            if player is not None:
                return RedirectResponse(f"/users/{player}/{editor}", status_code=303)
        return await call_next(request)

    guard = _game_guard(_live, _close, _pause, _resume)

    def install_pods_guard(app):
        # Keep the module-level hook seam: desktop_services wraps this call to add
        # its calendar restart middleware around the core game guard.
        install_game_guard(app, _live, _close)

    auth = ServedAuth.for_names(names=names) if served else LocalAuth.for_origin(origin=origin, cookie_name="lunar_tools", token=token)
    factory = AppFactory(
        AppConfig(
            name="PodPrograms",
            auth=auth,
            security=SecurityConfig(csp=PODS_CSP),
            errors=ErrorConfig(t=t, catch_unhandled=True),
            static=StaticConfig(web_root=config.ROOT / "lunar_base" / "web" / "static", mount_legacy=True),
            request_state=RequestStateConfig(visual=lambda request: not is_media(request) and bunker_ui.enabled(request)),
            guard=guard,
            guard_installer=install_pods_guard,
            # The temporary Phase 4 serializer must stay outermost inside the
            # auth/header band so it encloses language reload and shortcuts.
            inner_middleware=(
                serialize_requests(bypass=is_media, bypass_slots=3),
                # The pack the server applies may have changed (Pod Programs › Language, an update): cheap when not.
                reload_middleware(
                    skip=is_static,
                    reload=bunker_text.reload,
                    on_error=lambda exc: log.warning("Bunker's text stays as it was: %s", exc),
                ),
                middleware_from_dispatch(editor_shortcuts),
            ),
        )
    )
    factory.set_state("bunker_factory", factory)
    factory.set_state("game_guard", guard)
    factory.adopt_legacy_app(base_app(), include_mounts=False)
    factory.include_router(router)
    factory.include_router(android_calendar.router)
    factory.include_router(android_display.router)
    factory.include_router(android_controller.router)
    factory.include_router(android_gacha.router)
    factory.include_router(android_gift.router)
    factory.include_router(android_language.router)
    factory.include_router(android_textures.router)
    factory.include_router(android_deckbuilder.router)
    factory.include_router(android_mods.router)
    factory.include_router(android_story.router)
    factory.include_router(android_arena.router)
    factory.include_router(android_items.router)
    factory.include_router(android_missions.router)
    factory.install(android_players.install)
    factory.install(bunker_ui.install)
    return factory.build()


def start(data_root, asset_root, tools_root, reporter, lunar=""):
    """Start the embedded Pod Programs server and return its URL and token JSON.

    lunar: this device plays on a Lunar Tear server, and this is the address of the forwarder's programs on
    it. data_root is then the folder of the copy of the save, and the programs run as android_lunar says.
    """
    global _server, _thread, _base_url, _token, TEXTURE, PACKS  # noqa: PLW0603 - runtime server/bridge state
    if _thread and _thread.is_alive():
        return json.dumps({"url": _base_url, "token": _token})
    global game_live, close_game, pause_game, resume_game  # noqa: PLW0603 - runtime game hooks are patched by tests
    from java import jclass  # noqa: PLC0415 - Chaquopy Java bridge is Android-only

    native = jclass("org.veritr1x.bunker.NativeBridge")
    service = jclass("org.veritr1x.bunker.ServerService")
    game_live = lambda: bool(service.gameLive())
    close_game = lambda: str(service.closeGameForTools())
    pause_game = lambda: str(service.pauseForTools())
    # only logged: in English (Java's references put in words)
    resume_game = lambda title=True: str(service.inEnglish(service.resumeForTools(bool(title))))
    TEXTURE = native.texture
    PACKS = lambda request: json.loads(str(native.packs(str(asset_root), json.dumps(request))))
    if lunar:
        # No server of this device's runs, and no page changes the save: nothing is closed or paused.
        game_live = lambda: False
        close_game = pause_game = lambda: ""
        resume_game = lambda title=True: ""
    config = configure(data_root, asset_root, tools_root, native.edit, reporter.report)
    prepare_data()

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    _base_url = "http://127.0.0.1:" + str(sock.getsockname()[1])
    _token = secrets.token_urlsafe(32)
    app = create_app(_token, _base_url)
    from external_mods import pages  # noqa: PLC0415 - route module loaded only when starting the server

    pages.install(app, Path(tools_root), "android")
    if lunar:
        import android_lunar  # noqa: PLC0415 - only a device on a Lunar Tear server loads it

        android_lunar.install(app, str(lunar))
        android_lunar.refresh()  # the pages show the save as the server has it now
    # The game on this phone flies its camera (free_cam.c): Pod Programs > Mods offers the switch.
    app.state.free_camera = True
    app.state.story_buttons = True
    app.state.real_time_battles = "touch"
    from bunker_http.serve import serve_in_thread  # noqa: PLC0415 - server helper loaded after create_app imports the HTTP core

    try:
        _server, _thread = serve_in_thread(app, sock, name="lunar-tools")
    except RuntimeError as exc:
        raise RuntimeError(t("pods.runtime.could_not_start")) from exc
    bunker_warm.start(config)
    return json.dumps({"url": _base_url, "token": _token})


def update_data(data_root, asset_root, tools_root, version):
    """Update the game data for this build before the server starts after an update (ServerService).

    The calendar's or a preset's data is handled by android_patcher.update_for.
    """
    from java import jclass  # noqa: PLC0415 - Chaquopy Java bridge is Android-only

    configure(data_root, asset_root, tools_root, jclass("org.veritr1x.bunker.NativeBridge").edit)
    prepare_data()
    refresh_language()
    import android_patcher  # noqa: PLC0415 - avoids circular import with android_patcher

    updated = android_patcher.update_for(version)  # a preset or calendar rebuild brings the texts too
    try:
        import android_challenges  # noqa: PLC0415 - avoids circular import with android_challenges/android_patcher

        android_challenges.reapply_texts()  # a revised shipped pack's game data texts
    except Exception:
        log.exception("Game data texts not updated")
    return updated


def layer_game_data(data_root, asset_root, tools_root):
    """Layer game data after the launcher imported master data by itself (ServerService).

    Adds the layers (Mods › Challenges, the language pack's texts) as Pod Programs would build them. True when it
    built them.
    """
    from java import jclass  # noqa: PLC0415 - Chaquopy Java bridge is Android-only

    configure(data_root, asset_root, tools_root, jclass("org.veritr1x.bunker.NativeBridge").edit)
    prepare_data()
    import android_challenges  # noqa: PLC0415 - avoids circular import with android_challenges/android_patcher

    return android_challenges.reapply_texts()


def refresh_language():
    """Replace the active copy of a chosen shipped language pack revised by this build.

    Runs before the server starts and applies it (Pod Programs › Language).
    """
    from lunar_base.web import config  # noqa: PLC0415 - uses runtime-configured Lunar Base web config

    try:
        if bunker_language.for_config(config).refresh():
            log.info("Language pack updated for this build")
    except OSError as exc:
        log.warning("Language pack not updated: %s", exc)


def stop():
    """Stop the embedded Pod Programs server and wait for its thread to finish."""
    global _server, _thread  # noqa: PLW0603 - runtime server state is patched by tests
    if _server:
        _server.should_exit = True
    if _thread:
        _thread.join(120)
        if _thread.is_alive():
            raise RuntimeError(t("pods.runtime.editor_finishing"))
    _server = _thread = None
    if "android_lunar" in sys.modules:
        sys.modules["android_lunar"].leave()
