"""Frame rate, resolution, screen area and texture size for the game, applied the next time it opens.

Writes tools/display.conf, which the game's process reads before Unity starts
(DisplayPatch.java on Android). That process writes tools/display.status:
"ok", or "error=<reason>" when the game could not be changed.
"""

from __future__ import annotations

from typing import Annotated
from urllib.parse import urlencode

import bunker_text
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from lunar_base.web import config
from pod_template_cache import page_templates as templates

router = APIRouter()
# Each choice: its value in display.conf, and its words' key in Bunker's catalogue (bunker_text: translated as the page is drawn).
# Unlimited is the most reincomp's players take. A phone's own limit is its screen (DisplayPatch.frameRate, LunarDisplay.m),
# also in an app from before this choice, which reads the number.
UNLIMITED = ("1000", "pods.display.option.fps_unlimited")
FPS = [
    ("30", "pods.display.option.fps_30"),
    ("60", "pods.display.option.fps_60"),
    ("90", "pods.display.option.fps_90"),
    ("120", "pods.display.option.fps_120"),
    ("max", "pods.display.option.fps_max"),
    UNLIMITED,
]
RESOLUTIONS = [
    ("540", "pods.display.option.res_540"),
    ("640", "pods.display.option.res_640"),
    ("default", "pods.display.option.res_default"),
    ("1080", "pods.display.option.res_1080"),
    ("1440", "pods.display.option.res_1440"),
    ("native", "pods.display.option.res_native"),
    # Above the screen's own (render_supersample.c): drawn larger and shrunk to the screen, for smoother edges.
    ("native150", "pods.display.option.res_native150"),
    ("native200", "pods.display.option.res_native200"),
]
SCREENS = [("full", "pods.display.option.screen_full"), ("safe", "pods.display.option.screen_safe")]
# Unity's texture-mipmap-skip-level, on the game's command line (DisplayPatch.unityArguments): each
# step halves the width and height of every texture with mipmaps; menus have none.
TEXTURES = [
    ("full", "pods.display.option.textures_full"),
    ("half", "pods.display.option.textures_half"),
    ("quarter", "pods.display.option.textures_quarter"),
]
# Keep the chosen rate unless the player opts into idle or heat pacing (render_pace.c).
IDLE = [("off", "pods.display.option.keep_rate"), ("on", "pods.display.option.idle_on")]
HEAT = [("off", "pods.display.option.keep_rate"), ("on", "pods.display.option.heat_on")]
# The game's effects (render_effects.c): each costs GPU time every frame, more at high resolutions.
EFFECT = [("on", "pods.display.option.effect_on"), ("off", "pods.display.option.effect_off")]
EFFECTS = ("shadows", "reflections", "bloom")
# Below the screen's own resolution the picture is stretched to the screen. Android can use FSR 1 or
# SGSR instead (render_scale.c); iPhone and iPad MetalFX (LunarUpscale.m), which ios_runtime puts in their place.
UPSCALE = [
    ("off", "pods.display.option.upscale_off"),
    ("fsr", "pods.display.option.upscale_fsr"),
    ("sgsr", "pods.display.option.upscale_sgsr"),
]
UPSCALE_IOS = [("metalfx", "pods.display.option.upscale_metalfx")]
# In a window of another shape (an iPad's Stage Manager window, an external display such as a TV)
# the picture is stretched to it; iPhone and iPad can keep its shape with black bars instead
# (LunarWindow.m, LunarUpscale.m), which ios_runtime offers.
# A card with the frame rate, frame times and resolution in a corner of the game (frame_stats.c), on every platform.
FRAME_STATS = [
    (corner, "pods.display.option.frame_stats_" + corner) for corner in ("off", "top_left", "top_right", "bottom_left", "bottom_right")
]
WINDOW = [("stretch", "pods.display.option.window_stretch")]
WINDOW_IOS = [("fit", "pods.display.option.window_fit")]
DEFAULTS = {
    "fps": "30",
    "resolution": "default",
    "screen": "full",
    "textures": "full",
    "idle": "off",
    "heat": "off",
    "shadows": "on",
    "reflections": "on",
    "bloom": "on",
    "upscale": "off",
    "window": "stretch",
    "frame_stats": "off",
}
# As defined here, before ios_runtime or a Windows or Linux player changes them: android_platforms.py's tables.
ANDROID = {
    "fps": FPS,
    "resolution": RESOLUTIONS,
    "screen": SCREENS,
    "textures": TEXTURES,
    "idle": IDLE,
    "heat": HEAT,
    **dict.fromkeys(EFFECTS, EFFECT),
    "upscale": UPSCALE,
    "window": WINDOW,
    "frame_stats": FRAME_STATS,
    "defaults": dict(DEFAULTS),
}


# The same keys are used in the local and remote player profiles, including
# older desktop profiles which stored scene color under the hdr_ prefix.
SCENE_LEVELS = {
    "hdr_peak": (400, 400, 4000),
    "hdr_paper": (160, 80, 400),
    "hdr_ui": (140, 80, 400),
    "hdr_color": (100, 0, 200),
    "hdr_hue": (0, -180, 180),
    "hdr_warmth": (0, -100, 100),
    "hdr_contrast": (100, 50, 150),
    "hdr_midtones": (100, 50, 150),
    "shadow_strength": (100, 0, 150),
    "shadow_detail": (0, 0, 100),
}
SCENE_CHOICES = {"hdr": ("off", "on"), "shadow_map": ("0", "2048", "4096")}


def scene_form(
    hdr: str = Form(None),
    hdr_peak: str = Form(None),
    hdr_paper: str = Form(None),
    hdr_ui: str = Form(None),
    hdr_color: str = Form(None),
    hdr_hue: str = Form(None),
    hdr_warmth: str = Form(None),
    hdr_contrast: str = Form(None),
    hdr_midtones: str = Form(None),
    shadow_map: str = Form(None),
    shadow_strength: str = Form(None),
    shadow_detail: str = Form(None),
):
    """Collect the scene color and shadow form fields that were submitted."""
    return {key: value for key, value in locals().items() if value is not None}


SceneForm = Annotated[dict, Depends(scene_form)]


def _valid_scene(key, value):
    if key in SCENE_CHOICES:
        return value in SCENE_CHOICES[key]
    if key in SCENE_LEVELS and isinstance(value, str) and len(value) <= 5:
        _, low, high = SCENE_LEVELS[key]
        try:
            return str(int(value)) == value and low <= int(value) <= high
        except ValueError:
            pass
    return False


def _stored_scene(path):
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError):
        lines = ()
    saved = {}
    for line in lines:
        key, _, value = line.partition("=")
        if _valid_scene(key.strip(), value.strip()):
            saved[key.strip()] = value.strip()
    return saved


def scene_options(path):
    """Return the scene settings and choices for the display page."""
    choices = {key: options[0] for key, options in SCENE_CHOICES.items()}
    choices.update({key: str(level[0]) for key, level in SCENE_LEVELS.items()})
    choices.update(_stored_scene(path))
    return {"scene": choices, "scene_levels": SCENE_LEVELS, "shadow_options": EFFECT}


def scene_lines(path, changes):
    """Build display.conf scene lines from stored settings and validated changes."""
    # Preserve settings when a pre-upgrade form is submitted. Validate the
    # whole group before writing anything to the temporary file.
    saved = _stored_scene(path)
    for key, value in (changes or {}).items():
        if not _valid_scene(key, value):
            raise ValueError(bunker_text.t("pods.display.unknown_setting"))
        saved[key] = value
    return "".join(f"{key}={saved[key]}\n" for key in (*SCENE_CHOICES, *SCENE_LEVELS) if key in saved)


def conf_path():
    """Path of the display.conf settings file."""
    return config.DATA_DIR / "display.conf"


def read_settings(path=None):
    """Read display settings from path, or return defaults when it cannot be read."""
    try:
        lines = (path or conf_path()).read_text().splitlines()
    except OSError:
        lines = ()
    return parse_settings(lines)


def parse_settings(lines):
    """Read the supported choices from one snapshot of display.conf."""
    settings = dict(DEFAULTS)
    allowed = {
        "fps": dict(FPS),
        "resolution": dict(RESOLUTIONS),
        "screen": dict(SCREENS),
        "textures": dict(TEXTURES),
        "idle": dict(IDLE),
        "heat": dict(HEAT),
        **{name: dict(EFFECT) for name in EFFECTS},
        "upscale": dict(UPSCALE),
        "window": dict(WINDOW),
        "frame_stats": dict(FRAME_STATS),
    }
    for line in lines:
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if key in allowed and value in allowed[key]:
            settings[key] = value
    return settings


def write_settings(
    fps,
    resolution,
    screen,
    path=None,
    textures="full",
    idle="off",
    heat="off",
    shadows="on",
    reflections="on",
    bloom="on",
    upscale="off",
    window="stretch",
    scene=None,
    frame_stats="off",
):
    """Validate and atomically write display settings, preserving other scene settings."""
    if (
        fps not in dict(FPS)
        or resolution not in dict(RESOLUTIONS)
        or screen not in dict(SCREENS)
        or textures not in dict(TEXTURES)
        or idle not in dict(IDLE)
        or heat not in dict(HEAT)
        or any(v not in dict(EFFECT) for v in (shadows, reflections, bloom))
        or upscale not in dict(UPSCALE)
        or window not in dict(WINDOW)
        or frame_stats not in dict(FRAME_STATS)
    ):
        raise ValueError(bunker_text.t("pods.display.unknown_setting"))
    path = path or conf_path()
    pending = path.with_name(path.name + ".tmp")
    pending.write_text(
        f"fps={fps}\nresolution={resolution}\nscreen={screen}\ntextures={textures}\nidle={idle}\nheat={heat}\n"
        f"shadows={shadows}\nreflections={reflections}\nbloom={bloom}\nupscale={upscale}\nwindow={window}\n"
        + (f"frame_stats={frame_stats}\n" if frame_stats != "off" else "")
        + scene_lines(path, scene)
    )
    pending.replace(path)


def last_result():
    """What happened the last time the game opened with these choices, or None."""
    try:
        text = (config.DATA_DIR / "display.status").read_text().strip()
    except OSError:
        return None
    if text == "ok":
        return {"ok": True}
    error = text.removeprefix("error=")
    # What the iOS launcher knows is written as a code, shown in the page's language; anything else as it is.
    return {"ok": False, "error": KNOWN_FAILURES[error]() if error in KNOWN_FAILURES else error}


KNOWN_FAILURES = {"il2cpp-missing": lambda: bunker_text.t("pods.display.il2cpp_missing")}


@router.get("/display")
def view(request: Request, message: str = "", error: str = ""):
    """Show the display settings page with its options and last result."""
    # The options' words are catalogue keys: display.html translates them (t(title)).
    return templates.TemplateResponse(
        request,
        "display.html",
        {
            **scene_options(conf_path()),
            "active": "display",
            "settings": read_settings(),
            "fps_options": FPS,
            "resolution_options": RESOLUTIONS,
            "screen_options": SCREENS,
            "texture_options": TEXTURES,
            "idle_options": IDLE,
            "heat_options": HEAT,
            "effect_options": EFFECT,
            "upscale_options": UPSCALE,
            "window_options": WINDOW,
            "frame_stats_options": FRAME_STATS,
            "result": last_result(),
            "message": message,
            "error": error,
        },
    )


@router.post("/display")
def save(
    fps: str = Form(...),
    resolution: str = Form(...),
    screen: str = Form("full"),
    textures: str = Form("full"),
    idle: str = Form("off"),
    heat: str = Form("off"),
    shadows: str = Form("on"),
    reflections: str = Form("on"),
    bloom: str = Form("on"),
    upscale: str = Form("off"),
    window: str = Form("stretch"),
    scene: SceneForm = None,
    frame_stats: str = Form("off"),
):
    """Validate and save the submitted display settings."""
    try:
        write_settings(
            fps,
            resolution,
            screen,
            textures=textures,
            idle=idle,
            heat=heat,
            shadows=shadows,
            reflections=reflections,
            bloom=bloom,
            upscale=upscale,
            window=window,
            scene=scene,
            frame_stats=frame_stats,
        )
        # The status describes the previous choices until the game opens again.
        (config.DATA_DIR / "display.status").unlink(missing_ok=True)
    except Exception as exc:
        return redirect(error=str(exc))
    return redirect(message=bunker_text.t("pods.runtime.saved", next=bunker_text.t("pods.runtime.deploy")))


def redirect(**kwargs):
    """Redirect back to the display page with the given query parameters."""
    return RedirectResponse("/display?" + urlencode(kwargs), status_code=303)
