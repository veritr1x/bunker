"""Display and Controller kept on the computer, per platform, for the devices that play on it.

Only with Pod Programs served to other devices (desktop_runtime.py --listen). On a phone, and on a computer's own
player, android_display and android_controller write the files the game beside them reads, as they always have.
The platforms are Android, iOS (iPhone and iPad), and reincomp's players on Windows and Linux.

Each platform's settings are in the save folder, where the server hands them to the devices
(mobile/devices.go, GET /bunker/settings/<platform>), and each device's launcher writes them where its game reads
them before Play:

    <data>/platforms/<platform>/display.conf, controller.conf    these pages
    <data>/client-days.generation    one more each time the game's day markers are to be cleared
                                     (android_calendar.mark_client_days_reset); a device that sees another number
                                     than last time clears them before its game starts

The pages take ?platform=, chosen at first from the browser's User-Agent.
"""

from __future__ import annotations

import contextlib
from pathlib import Path
from urllib.parse import urlencode

import android_calendar
import android_controller
import android_display
import bunker_text
from bunker_http import LegacyAdapter
from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse
from lunar_base.web import config

PLATFORMS, DESKTOP = android_display.PLATFORMS, android_display.DESKTOP
options, defaults = android_display.options, android_display.defaults


def names():
    """Return the display names of the supported platforms."""
    return {
        "android": bunker_text.t("pods.platform.android"),
        "ios": bunker_text.t("pods.platform.ios"),
        "windows": bunker_text.t("pods.platform.windows"),
        "linux": bunker_text.t("pods.platform.linux"),
    }


def folder(platform):
    """Return the settings folder for a platform."""
    return Path(config.GAME_DB_PATH).parent / "platforms" / platform


def chosen(request, asked):
    """Return the requested platform if valid, otherwise infer it from the user agent."""
    if asked in PLATFORMS:
        return asked
    return from_agent(request.headers.get("user-agent", ""))


def from_agent(agent):
    """The platform a browser says it runs on.

    Android's says Linux too, and WebKitGTK's (reincomp's Linux window) says Safari but X11, so the
    order matters; WebView2 says Windows.
    """
    if "Android" in agent:
        return "android"
    if any(name in agent for name in ("iPhone", "iPad", "iPod")):
        return "ios"
    if "Windows" in agent:
        return "windows"
    if "X11" in agent or "Linux" in agent:
        return "linux"
    return "ios" if any(name in agent for name in ("Macintosh", "CFNetwork", "Darwin")) else "android"


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_name(path.name + ".tmp")
    pending.write_text(text, encoding="utf-8")
    pending.replace(path)


def read_display(platform):
    """Read a platform's display settings, filling defaults for missing or invalid lines."""
    try:
        lines = (folder(platform) / "display.conf").read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError):
        lines = ()
    return android_display.parse(lines, options(platform), defaults(platform))


def write_display(platform, choices, scene=None):
    """Write validated display settings for a platform to its display.conf. A setting not in choices is kept."""
    lines = android_display.conf_lines(read_display(platform), options(platform), choices)
    path = folder(platform) / "display.conf"
    _write(path, lines + android_display.scene_lines(path, scene))


def generation_path():
    """Return the path of the client-days generation counter."""
    return Path(config.GAME_DB_PATH).parent / "client-days.generation"


def count_client_days():
    """One more generation; Pod Programs make one change at a time (android_runtime's serial lock)."""
    try:
        generation = int(generation_path().read_text().strip() or 0)
    except (OSError, ValueError):
        generation = 0
    _write(generation_path(), f"{generation + 1}\n")


router = APIRouter()


def _redirect(path, platform, **kwargs):
    return RedirectResponse(path + "?" + urlencode({"platform": platform, **kwargs}), status_code=303)


def _saved(platform):
    return bunker_text.t("pods.platform.saved", platform=names()[platform])


@router.get("/display")
def display_view(request: Request, platform: str = "", message: str = "", error: str = ""):
    """Render the display settings page for the chosen platform."""
    platform = chosen(request, platform)
    return android_display.templates.TemplateResponse(
        request,
        "display.html",
        {
            **android_display.scene_options(folder(platform) / "display.conf"),
            "active": "display",
            "settings": read_display(platform),
            "offered": options(platform),
            "result": None,
            "platform": platform,
            "platforms": names().items(),
            "message": message,
            "error": error,
        },
    )


@router.post("/display")
def display_save(choices: android_display.DisplayForm, platform: str = Form(...), scene: android_display.SceneForm = None):
    """Save display settings from the submitted form and redirect back."""
    if platform not in PLATFORMS:
        return _redirect("/display", "android", error=bunker_text.t("pods.platform.unknown"))
    try:
        write_display(platform, choices, scene)
    except Exception as exc:
        return _redirect("/display", platform, error=str(exc))
    return _redirect("/display", platform, message=_saved(platform))


@router.get("/controller")
def controller_view(request: Request, platform: str = "", pad: str = "xbox", message: str = "", error: str = ""):
    """Render the controller settings page for the chosen platform."""
    platform = chosen(request, platform)
    settings = android_controller.read_settings(folder(platform) / "controller.conf")
    # The DualSense touchpad moves the cursor on iPhone, iPad (ios_runtime) and Windows; the players on Windows
    # and Linux have a key for each button too.
    page = android_controller.page(pad, settings, touchpad=platform in ("ios", "windows"), keys=platform in DESKTOP)
    return android_controller.templates.TemplateResponse(
        request,
        "controller.html",
        {
            **page,
            "platform": platform,
            "platforms": names().items(),
            "message": message,
            "error": error,
            "bindings": android_controller.input_bindings.editor(folder(platform) / "controller.conf", platform),
        },
    )


@router.post("/controller")
def controller_save(
    platform: str = Form(...),
    pad: str = Form("xbox"),
    gamepad: str | None = Form(None),
    cursor_speed: str = Form("normal"),
    dead_zone: str = Form("normal"),
    direct_buttons: str = Form("on"),
    walk_toggle: str = Form("on"),
    touchpad: str = Form("on"),
    ring_fade: str = Form("on"),
    native_movement: str | None = Form(None),
    bindings: str | None = Form(None),
):
    """Save controller settings from the submitted form and redirect back."""
    pad = pad if pad in android_controller.PADS else "xbox"
    if platform not in PLATFORMS:
        return _redirect("/controller", "android", pad=pad, error=bunker_text.t("pods.platform.unknown"))
    try:
        folder(platform).mkdir(parents=True, exist_ok=True)
        android_controller.write_settings(
            folder(platform) / "controller.conf",
            bindings=bindings,
            device=platform,
            cursor_speed=cursor_speed,
            dead_zone=dead_zone,
            direct_buttons=direct_buttons,
            walk_toggle=walk_toggle,
            touchpad=touchpad,
            ring_fade=ring_fade,
            native_movement=native_movement,
            gamepad=gamepad,
        )
    except Exception as exc:
        return _redirect("/controller", platform, pad=pad, error=str(exc))
    return _redirect("/controller", platform, pad=pad, message=_saved(platform))


def install(app, *, platform_router=None, day_reset_hook=None, register_day_reset=True):
    """Pod Programs served to other devices: these pages replace the phone's Display and Controller.

    The day markers' generation is counted with each clearing. Returns the day-reset hook's disposer
    (also stored as ``app.state.day_reset_disposer`` when the app has state). Installing again on the
    same app disposes its previous registration first, so repeated installs replace rather than
    accumulate hooks.
    """
    composer = app if hasattr(app, "prepend_router") else LegacyAdapter(app)
    composer.prepend_router(router if platform_router is None else platform_router)
    state = getattr(app, "state", None)
    holder = app if state is None else state
    previous = getattr(holder, "day_reset_disposer", None)
    if callable(previous):
        previous()
    with contextlib.suppress(AttributeError, TypeError):
        holder.day_reset_disposer = None
    disposer = None
    if register_day_reset:
        disposer = android_calendar.register_client_days_reset_hook(count_client_days if day_reset_hook is None else day_reset_hook)
        with contextlib.suppress(AttributeError, TypeError):
            holder.day_reset_disposer = disposer
    return disposer
