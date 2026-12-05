"""Display and Controller kept on the computer, per platform, for the devices that play on it.

Only with Pod Programs served to other devices (desktop_runtime.py --listen). On a phone, and on a computer's own
player, android_display and android_controller write the files the game beside them reads, as they always have.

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

import os
from pathlib import Path
from urllib.parse import urlencode

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

import android_calendar
import android_controller
import android_display
import bunker_text
from web import config

PLATFORMS = ("android", "ios")


def names():
    return {"android": bunker_text.t("pods.platform.android"), "ios": bunker_text.t("pods.platform.ios")}


def options(platform):
    """The display choices a platform's game takes, in display.conf's order."""
    d = android_display
    table = {"fps": d.FPS, "resolution": d.RESOLUTIONS, "screen": d.SCREENS, "textures": d.TEXTURES, "idle": d.IDLE,
             "heat": d.HEAT, **{name: d.EFFECT for name in d.EFFECTS}, "upscale": d.UPSCALE, "window": d.WINDOW}
    if platform == "ios":  # as ios_runtime._adapt_patcher makes them on an iPhone or iPad
        table.update(textures=d.TEXTURES[:1], upscale=d.UPSCALE[:1] + d.UPSCALE_IOS, window=d.WINDOW[:1] + d.WINDOW_IOS)
    return table


def folder(platform):
    return Path(config.GAME_DB_PATH).parent / "platforms" / platform


def chosen(request, asked):
    if asked in PLATFORMS:
        return asked
    agent = request.headers.get("user-agent", "")
    return "ios" if any(name in agent for name in ("iPhone", "iPad", "Macintosh", "CFNetwork")) else "android"


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_name(path.name + ".tmp")
    pending.write_text(text, encoding="utf-8")
    os.replace(pending, path)


def read_display(platform):
    allowed = options(platform)
    try:
        lines = (folder(platform) / "display.conf").read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError):
        lines = ()
    settings = dict(android_display.DEFAULTS)
    for line in lines:
        key, _, value = line.partition("=")
        if key.strip() in allowed and value.strip() in dict(allowed[key.strip()]):
            settings[key.strip()] = value.strip()
    return settings


def write_display(platform, choices):
    allowed, settings = options(platform), read_display(platform)
    for key, value in choices.items():
        if key not in allowed or value not in dict(allowed[key]):
            raise ValueError(bunker_text.t("pods.display.unknown_setting"))
        settings[key] = value
    _write(folder(platform) / "display.conf", "".join(f"{key}={settings[key]}\n" for key in allowed))


def generation_path():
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
    platform = chosen(request, platform)
    table = options(platform)
    return android_display.templates.TemplateResponse(request, "display.html", {
        "active": "display", "settings": read_display(platform), "fps_options": table["fps"],
        "resolution_options": table["resolution"], "screen_options": table["screen"], "texture_options": table["textures"],
        "idle_options": table["idle"], "heat_options": table["heat"], "effect_options": table["shadows"],
        "upscale_options": table["upscale"], "window_options": table["window"], "result": None,
        "platform": platform, "platforms": names().items(), "message": message, "error": error})


@router.post("/display")
def display_save(platform: str = Form(...), fps: str = Form(...), resolution: str = Form(...), screen: str = Form("full"),
                 textures: str = Form("full"), idle: str = Form("on"), heat: str = Form("on"), shadows: str = Form("on"),
                 reflections: str = Form("on"), bloom: str = Form("on"), upscale: str = Form("off"), window: str = Form("stretch")):
    if platform not in PLATFORMS:
        return _redirect("/display", "android", error=bunker_text.t("pods.platform.unknown"))
    try:
        write_display(platform, dict(fps=fps, resolution=resolution, screen=screen, textures=textures, idle=idle, heat=heat,
                                     shadows=shadows, reflections=reflections, bloom=bloom, upscale=upscale, window=window))
    except Exception as exc:
        return _redirect("/display", platform, error=str(exc))
    return _redirect("/display", platform, message=_saved(platform))


@router.get("/controller")
def controller_view(request: Request, platform: str = "", pad: str = "xbox", message: str = "", error: str = ""):
    platform = chosen(request, platform)
    settings = android_controller.read_settings(folder(platform) / "controller.conf")
    # The DualSense touchpad moves the cursor on iPhone and iPad (ios_runtime).
    page = android_controller.page(pad, settings, touchpad=platform == "ios")
    return android_controller.templates.TemplateResponse(request, "controller.html", {
        **page, "platform": platform, "platforms": names().items(), "message": message, "error": error})


@router.post("/controller")
def controller_save(platform: str = Form(...), pad: str = Form("xbox"), cursor_speed: str = Form("normal"),
                    dead_zone: str = Form("normal"), direct_buttons: str = Form("on"), walk_toggle: str = Form("on"),
                    touchpad: str = Form("on"), ring_fade: str = Form("on")):
    pad = pad if pad in android_controller.PADS else "xbox"
    if platform not in PLATFORMS:
        return _redirect("/controller", "android", pad=pad, error=bunker_text.t("pods.platform.unknown"))
    try:
        folder(platform).mkdir(parents=True, exist_ok=True)
        android_controller.write_settings(folder(platform) / "controller.conf", cursor_speed=cursor_speed, dead_zone=dead_zone,
                                          direct_buttons=direct_buttons, walk_toggle=walk_toggle, touchpad=touchpad, ring_fade=ring_fade)
    except Exception as exc:
        return _redirect("/controller", platform, pad=pad, error=str(exc))
    return _redirect("/controller", platform, pad=pad, message=_saved(platform))


def install(app):
    """Pod Programs served to other devices: these pages in place of the phone's Display and Controller, and the
    day markers' generation counted with each clearing."""
    app.router.routes[0:0] = router.routes
    clear = android_calendar.mark_client_days_reset

    def mark_client_days_reset():
        clear()
        count_client_days()
    android_calendar.mark_client_days_reset = mark_client_days_reset
