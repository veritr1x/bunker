"""Pod Programs on a computer: the Android tools runtime, beside bunker-server.

    uv run python app/desktop_runtime.py --data <save folder> --assets <game files folder>
        --tools <folder for Pod Programs' own files> --control <bunker-server's control URL>
        [--port N] [--original-master <unpatched master data>]

The control token is read from BUNKER_CONTROL_TOKEN. Run Python in UTF-8 mode
(PYTHONUTF8=1): the tools write text files without naming an encoding. Saves are edited by the
server's own code, through its control endpoint (cmd/bunker-server/control.go):
the server stops around a change and starts again after it, sending the game
back to its title screen when the change needs it.

Prints {"url": ..., "token": ...} on one line once the pages are served, then
runs until standard input closes. The pages want the cookie lunar_tools=<token>.

For the devices that play on this computer (bunker-server -listen), --listen <address> serves the pages there
too (0.0.0.0: every network), at 8090 plus --port-offset (bunker-server's -port-offset) unless --port is given,
without the cookie: only a network you trust (LAN, VPN) should reach it. They answer at this computer's
addresses and its own name; --name <host> (repeatable) adds another it is reached by. The Archive is then
served on the next port, its index beside the save folder (<data>/../archive), and the second screen at
/second/map; each device's launcher forwards those two ports here. Display and Controller are kept per platform
(android_platforms.py), and each device fetches its own from bunker-server before Play.
"""

from __future__ import annotations

import argparse
import contextlib
import http.client
import inspect
import json
import os
import secrets
import shutil
import socket
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import android_runtime
import bunker_warm
from bunker_http.serve import serve_in_thread

_control = ""
_token = ""
# One request to the server at a time: an edit never overlaps a pause or resume.
_lock = threading.Lock()


def _call(path, body=None, method="POST"):
    """One control request. The answer as text, or raises OSError."""
    request = urllib.request.Request(  # noqa: S310 - control URL is the trusted local bunker-server
        _control + path,
        data=body if body is not None else (b"" if method == "POST" else None),
        method=method,
        headers={"X-Bunker-Token": _token},
    )
    with _lock, urllib.request.urlopen(request, timeout=600) as response:  # noqa: S310 - control URL is the trusted local bunker-server
        return response.read().decode()


def _result(path, body=None):
    """A control request that answers {"ok", "error"}: "" or the error."""
    try:
        answer = json.loads(_call(path, body))
    except (OSError, ValueError) as error:
        return f"The server did not answer: {error}"
    return "" if answer.get("ok") else str(answer.get("error") or "The server refused.")


# Deck Builder sends its fights (deckbuilder.sim.compiled) in hundreds of small requests, and a new connection
# costs each one several milliseconds: they share one kept connection. A fights request changes nothing, so it
# is sent again when the kept connection turns out to be closed; a save's edit never is.
_FIGHTS = '{"action": "fights"'
_fights = None  # (control URL, http.client.HTTPConnection)


def _call_fights(body):
    """A fights request on the kept connection. The answer as text, or raises OSError."""
    global _fights  # noqa: PLW0603 - the kept connection
    with _lock:
        for again in (True, False):
            if _fights is None or _fights[0] != _control:
                url = urllib.parse.urlsplit(_control)
                _fights = (_control, http.client.HTTPConnection(url.hostname, url.port, timeout=600))
            connection = _fights[1]
            try:
                connection.request("POST", "/edit", body, {"X-Bunker-Token": _token})
                response = connection.getresponse()
                text = response.read().decode()
            except (http.client.HTTPException, OSError) as error:
                connection.close()
                _fights = None
                if not again:
                    raise OSError(str(error)) from error
                continue
            if response.status != 200:
                raise OSError(f"HTTP {response.status}")
            return text
    raise OSError("no answer")


def _edit(data_root, asset_root, request):
    # The server uses its own save and game files: the two roots are not sent.
    try:
        if request.startswith(_FIGHTS):
            return _call_fights(request.encode())
        return _call("/edit", request.encode())
    except OSError as error:
        return json.dumps({"ok": False, "error": f"The server did not answer: {error}"})


def _live():
    try:
        return json.loads(_call("/status", method="GET")).get("state") == "running"
    except (OSError, ValueError):
        return False


def _version():
    """Return this build's Bunker version from the VERSION file beside app/ (its first line, "Bunker 2.14.0"), else ""."""
    try:
        words = (Path(__file__).resolve().parent.parent / "VERSION").read_text(encoding="utf-8").split("\n", 1)[0].split()
    except OSError:
        return ""
    return words[-1] if words else ""


def update_game_data(version=None):
    """Build the game data again once after an update, with this build's Content patcher.

    The phones' launchers do this before their server starts (android_patcher.update_for). A computer keeps the game
    data it has across updates, so data made before a patcher fix kept the fault: Library stories named "unknown".
    The server is running by now: it stops for the change and starts again after it, as for a change made on a page
    (android_runtime.pause_game). True when it ran.
    """
    version = _version() if version is None else version
    if not version:
        return False
    import android_patcher  # noqa: PLC0415 - avoids circular import with android_patcher

    try:
        if android_patcher.updated_file().read_text().strip() == version:
            return False  # done for this version: the server is left alone
    except OSError:
        pass
    live = _live()
    if live:
        error = _result("/pause")
        if error:
            print(f"Game data not updated: {error}", file=sys.stderr, flush=True)
            return False
    try:
        return android_patcher.update_for(version)
    except Exception as error:  # Pod Programs must still open; the next start tries again
        print(f"Game data not updated: {error}", file=sys.stderr, flush=True)
        return False
    finally:
        if live:
            error = _result("/resume?title=1")
            if error:
                print(f"The server did not start again after the game data was updated: {error}", file=sys.stderr, flush=True)


def _texture(bundle, target, size):
    return _result("/texture", json.dumps({"bundle": str(bundle), "target": str(target), "size": int(size)}).encode())


def _convert(path, **fields):
    """A converter's control request: "" or the error.

    Not behind _lock: a converter neither edits the save nor stops the server, and the Archive's index
    takes a while, which an edit should not wait for.
    """
    request = urllib.request.Request(  # noqa: S310 - control URL is the trusted local bunker-server
        _control + path, data=json.dumps({k: str(v) for k, v in fields.items()}).encode(), method="POST", headers={"X-Bunker-Token": _token}
    )
    try:
        with urllib.request.urlopen(request, timeout=600) as response:  # noqa: S310 - control URL is the trusted local bunker-server
            answer = json.loads(response.read().decode())
    except (OSError, ValueError) as error:
        return f"The server did not answer: {error}"
    return "" if answer.get("ok") else str(answer.get("error") or "The server refused.")


def _packs(request):
    """One texture-pack request (android_runtime.PACKS), through the server's control endpoint.

    Not behind _lock: the page asks for an import's progress while a change may be waiting on the server.
    """
    call = urllib.request.Request(  # noqa: S310 - control URL is the trusted local bunker-server
        _control + "/packs", data=json.dumps(request).encode(), method="POST", headers={"X-Bunker-Token": _token}
    )
    try:
        with urllib.request.urlopen(call, timeout=600) as response:  # noqa: S310 - control URL is the trusted local bunker-server
            return json.loads(response.read().decode())
    except (OSError, ValueError) as error:
        return {"ok": False, "error": {"code": "server", "detail": str(error)}}


def converters():
    """The Archive's converters (android_archive.android_converters), through the server's control endpoint."""
    return {
        "decode": _texture,
        "sound": lambda bundle, target: _convert("/audio", bundle=bundle, target=target),
        "model": lambda actor, target: _convert("/model", actor=actor, target=target),
        "motion": lambda clip, actor, target: _convert("/motion", clip=clip, actor=actor, target=target),
        "scenario": lambda folder, target: _convert("/scenario", folder=folder, target=target),
    }


def _address(host, port):
    return "http://" + ("[" + host + "]" if ":" in host else host) + ":" + str(port)


def _bind(host, port):
    sock = socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET)
    sock.bind((host, int(port)))
    return sock


def _serve(app, sock, name):
    """Serves app on sock in a thread; returns once it answers."""
    serve_in_thread(app, sock, name=name)


def serve_others(
    app,
    data_root,
    asset_root,
    tools_root,
    listen,
    port,
    names=(),
    *,
    archive_factory=None,
    archive_converters=None,
    original_master_provider=None,
    platform_install=None,
    platform_router=None,
    day_reset_hook=None,
    second_tabs_router=None,
    second_map_router=None,
    second_battle_router=None,
    world_map=None,
):
    """--listen: the Archive on the port after Pod Programs', and the second screen's pages in Pod Programs.

    Composition is explicit: callers/tests may inject the Archive factory/converters/original-master provider,
    platform router/hook, second-screen routers and world-map converter instead of monkey-patching modules.
    Returns the platform day-reset disposer when one was installed.
    """
    import android_archive  # noqa: PLC0415 - import only when --listen serving is composed
    import second_battle  # noqa: PLC0415 - import only when --listen serving is composed
    import second_map  # noqa: PLC0415 - import only when --listen serving is composed
    import second_tabs  # noqa: PLC0415 - import only when --listen serving is composed
    from bunker_http import LegacyAdapter  # noqa: PLC0415 - import only when --listen serving is composed
    from fastapi.responses import RedirectResponse  # noqa: PLC0415 - import only when --listen serving is composed

    if original_master_provider is None:
        fallback_original = android_archive.original_master

        def master_provider(assets, root):
            # The game's own master data, which Pod Programs keep in --tools.
            origin = Path(tools_root) / "patcher" / "origin.bin.e"
            return (origin, True) if origin.is_file() else fallback_original(assets, root)
    else:
        master_provider = original_master_provider
    # Beside the save folder, where the server reads the game's names from the index (service.SetArchiveRoot).
    root = Path(data_root).resolve().parent / "archive"
    factory = android_archive.create_app if archive_factory is None else archive_factory
    archive_converters = converters() if archive_converters is None else archive_converters
    try:
        parameters = inspect.signature(factory).parameters.values()
    except (TypeError, ValueError) as exc:
        raise TypeError("Archive factory must accept original_master_provider= (provider-aware factory required)") from exc
    accepts_provider = any(
        (p.name == "original_master_provider" and p.kind in (inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY))
        or p.kind is inspect.Parameter.VAR_KEYWORD
        for p in parameters
    )
    if not accepts_provider:
        raise TypeError("Archive factory must accept original_master_provider= (provider-aware factory required)")
    sock = _bind(listen, port + 1 if port else 0)
    archive_port = sock.getsockname()[1]
    try:
        # The index is built when the Archive is first opened (its setup page), not as this starts.
        archive = factory(
            Path(asset_root), root, "", "", archive_converters, served=True, names=names, original_master_provider=master_provider
        )
    except Exception:
        sock.close()
        raise

    def open_programs(request):
        # Keep the hostname the other device used to reach the Archive.
        return RedirectResponse(_address(request.url.hostname or "127.0.0.1", port) + "/", status_code=303)

    archive_routes = LegacyAdapter(archive)
    if port:
        archive.state.programs_url = "/bunker/programs"
        archive_routes.add_route(archive.state.programs_url, open_programs, methods=["GET"])
    _serve(archive, sock, "lunar-archive")

    def open_archive(request):
        # Pod Programs' links into the Archive: the apps open them themselves; a browser goes to its port.
        query = "?" + request.url.query if request.url.query else ""
        return RedirectResponse(
            _address(request.url.hostname or "127.0.0.1", archive_port) + "/" + request.path_params.get("path", "") + query, status_code=303
        )

    routes = LegacyAdapter(app)
    routes.add_route("/bunker/archive", open_archive, methods=["GET"])
    routes.add_route("/bunker/archive/{path:path}", open_archive, methods=["GET"])
    # Display and Controller for each platform, which each device fetches from the server before Play.
    platform_dispose = None
    if platform_install is not None:
        installed = platform_install(app)
        if callable(installed):
            platform_dispose = installed
    else:
        import android_platforms  # noqa: PLC0415 - defer default platform installer until --listen setup

        platform_dispose = android_platforms.install(app, platform_router=platform_router, day_reset_hook=day_reset_hook)
    # The second screen: the same pages as on a phone's lower display (second_runtime.py), without live values.
    android_runtime.WORLD_MAP = (
        world_map if world_map is not None else (lambda bundle, target: _convert("/worldmap", bundle=bundle, target=target))
    )

    def router_of(source):
        return getattr(source, "router", source)

    routes.adopt_routes(router_of(second_tabs.router if second_tabs_router is None else second_tabs_router), exclude_paths={"/"})
    routes.include_router(router_of(second_map.router if second_map_router is None else second_map_router))
    routes.include_router(router_of(second_battle.router if second_battle_router is None else second_battle_router))
    return platform_dispose


def start(
    data_root,
    asset_root,
    tools_root,
    original_master="",
    port=0,
    controller="",
    listen="",
    names=(),
    *,
    app_factory=None,
    archive_factory=None,
    archive_converters=None,
    original_master_provider=None,
    platform_install=None,
    platform_router=None,
    day_reset_hook=None,
    second_tabs_router=None,
    second_map_router=None,
    second_battle_router=None,
    world_map=None,
):
    """Prepare the editors and serve them on loopback, or on listen for other devices too.

    Returns the url and token.
    """
    patcher = Path(tools_root) / "patcher"
    patcher.mkdir(parents=True, exist_ok=True)
    origin = patcher / "origin.bin.e"
    if not origin.exists() and original_master and Path(original_master).is_file():
        pending = patcher / "origin.pending"
        shutil.copyfile(original_master, pending)
        pending.replace(origin)
    config = android_runtime.configure(
        data_root, asset_root, tools_root, _edit, lambda message: print(message, file=sys.stderr, flush=True)
    )
    config.SHIM_LUNAR_TEAR_REF = "bunker-server"
    android_runtime.TEXTURE = _texture
    android_runtime.PACKS = _packs
    # The data tools print what they wrote; standard output is kept for the one line main() prints.
    with contextlib.redirect_stdout(sys.stderr):
        android_runtime.prepare_data()
    android_runtime.game_live = _live
    with contextlib.redirect_stdout(sys.stderr):
        update_game_data()
    # A change the game reads only as it starts cannot be made while the game is open here.
    android_runtime.close_game = lambda: "Close the game, make this change from the Bunker, then start the game again."
    android_runtime.pause_game = lambda: _result("/pause")
    android_runtime.resume_game = lambda title=True: _result("/resume?title=" + ("1" if title else "0"))
    sock = _bind(listen or "127.0.0.1", port)
    # On every network this computer itself still opens the pages on loopback.
    url = _address(
        {"": "127.0.0.1", "0.0.0.0": "127.0.0.1", "::": "::1"}.get(listen, listen),  # noqa: S104 - loopback alias, not bind
        sock.getsockname()[1],
    )
    token = secrets.token_urlsafe(32)
    # Without --listen the call is as it was: reincomp's players wrap create_app(token, origin).
    if app_factory is None:
        app = android_runtime.create_app(token, url, served=True, names=names) if listen else android_runtime.create_app(token, url)
    else:
        app = app_factory(token, url, served=True, names=names) if listen else app_factory(token, url)
    app.state.desktop_pods = True
    # The player says whether it has the controller's direct buttons and keys (android_controller.platform).
    if controller:  # a host may also have set it on the app it wraps (reincomp's desktop_services.py)
        app.state.desktop_controller = controller
    if listen:
        injected = {
            name: value
            for name, value in (
                ("archive_factory", archive_factory),
                ("archive_converters", archive_converters),
                ("original_master_provider", original_master_provider),
                ("platform_install", platform_install),
                ("platform_router", platform_router),
                ("day_reset_hook", day_reset_hook),
                ("second_tabs_router", second_tabs_router),
                ("second_map_router", second_map_router),
                ("second_battle_router", second_battle_router),
                ("world_map", world_map),
            )
            if value is not None
        }
        serve_others(app, data_root, asset_root, tools_root, listen, sock.getsockname()[1], names, **injected)
    try:
        _serve(app, sock, "lunar-tools")
    except RuntimeError as exc:
        raise RuntimeError("Pod Programs did not start.") from exc
    bunker_warm.start(config)
    return {"url": url, "token": token}


def arguments(argv=None):
    """Build the argument parser and return it with the parsed arguments."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", required=True)
    parser.add_argument("--assets", required=True)
    parser.add_argument("--tools", required=True)
    parser.add_argument("--control", required=True)
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--original-master", default="")
    # Given by a player that has the controller's direct buttons and keys: the Controller page is shown for it.
    parser.add_argument("--controller", choices=("windows", "linux"), default="")
    # For the devices that play on this computer (see above).
    parser.add_argument("--listen", default="")
    parser.add_argument("--port-offset", type=int, default=0)
    parser.add_argument("--name", action="append", default=[])
    return parser, parser.parse_args(argv)


def main():
    """Run Pod Programs from command-line arguments until standard input closes."""
    global _control, _token  # noqa: PLW0603 - module-level control endpoint state
    parser, args = arguments()
    # Progress messages hold text a Windows console code page cannot encode.
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    _control = args.control.rstrip("/")
    _token = os.environ.get("BUNKER_CONTROL_TOKEN", "")
    if not _token:
        parser.error("BUNKER_CONTROL_TOKEN is not set")
    port = args.port or (8090 + args.port_offset if args.listen else 0)
    if args.listen and not 0 < port < 65535:
        parser.error(f"Pod Programs' port {port} and the Archive's after it must be below 65536")
    print(
        json.dumps(start(args.data, args.assets, args.tools, args.original_master, port, args.controller, args.listen, args.name)),
        flush=True,
    )
    sys.stdin.read()


if __name__ == "__main__":
    main()
