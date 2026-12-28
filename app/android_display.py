"""Frame rate, resolution, screen area and texture size for the game, applied the next time it opens.

Writes tools/display.conf, which the game's process reads before Unity starts
(DisplayPatch.java on Android). That process writes tools/display.status:
"ok", or "error=<reason>" when the game could not be changed.
"""

from __future__ import annotations

from typing import Annotated, NamedTuple
from urllib.parse import urlencode

import bunker_text
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from lunar_base.web import config
from pod_template_cache import page_templates as templates

router = APIRouter()
PHONES = ("android", "ios")
DESKTOP = ("windows", "linux")  # reincomp's players
PLATFORMS = PHONES + DESKTOP


class Choice(NamedTuple):
    """One value of a setting."""

    value: str
    words: str  # their key in Bunker's catalogue
    platforms: tuple = PLATFORMS  # whose game takes it


class Setting(NamedTuple):
    """One line of display.conf."""

    default: str
    choices: list
    platforms: tuple = PLATFORMS
    desktop: str = ""  # the default of reincomp's players, where it is another
    optional: bool = False  # the line is left out at the default


def _choices(name, *values, platforms=PLATFORMS):
    return [Choice(value, f"pods.display.option.{name}_{value}", platforms) for value in values]


NOT_LINUX = ("android", "ios", "windows")  # reflections, bloom and idle follow the game there

# Every setting of every platform's game, in display.conf's order. Each platform has the part its game takes (options):
# this device's own page, and android_platforms.py's for the devices that play on a computer's server. A new setting
# needs its row here, its words in translations/bunker/en.json and its place in display.html.
# Not here: scene colour and shadows (SCENE_LEVELS below, the same on every platform), and what works only where the
# player runs its own server (reincomp's desktop_display.py): its graphics cards and preparing shaders.
SETTINGS = {
    # Unlimited (1000) is the most reincomp's players take. A phone's own limit is its screen (DisplayPatch.frameRate,
    # LunarDisplay.m), also in an app from before this choice, which reads the number.
    "fps": Setting(
        "30",
        [
            *_choices("fps", "30", "60", "90", "120"),
            *_choices("fps", "144", "165", platforms=DESKTOP),
            *_choices("fps", "max"),
            Choice("1000", "pods.display.option.fps_unlimited"),
        ],
        desktop="144",
    ),
    "resolution": Setting(
        "default",
        [
            *_choices("res", "540", "640"),
            *_choices("res", "default", platforms=PHONES),
            *_choices("res", "720", "900", platforms=DESKTOP),
            *_choices("res", "1080", "1440"),
            *_choices("res", "2160", platforms=DESKTOP),
            *_choices("res", "native"),
            # Above the screen's own (render_supersample.c): drawn larger and shrunk to the screen, for smoother edges.
            *_choices("res", "native150", "native200", platforms=PHONES),
        ],
        desktop="1080",
    ),
    "screen": Setting("full", [*_choices("screen", "full"), *_choices("screen", "safe", platforms=PHONES)]),
    # Unity's texture-mipmap-skip-level, on the game's command line (DisplayPatch.unityArguments), which iOS has no
    # part in: each step halves the width and height of every texture with mipmaps; menus have none.
    "textures": Setting(
        "full",
        [*_choices("textures", "full"), *_choices("textures", "half", "quarter", platforms=("android", *DESKTOP))],
    ),
    # Keep the chosen rate unless the player opts into idle or heat pacing (render_pace.c).
    "idle": Setting("off", [Choice("off", "pods.display.option.keep_rate"), *_choices("idle", "on", platforms=NOT_LINUX)]),
    "heat": Setting("off", [Choice("off", "pods.display.option.keep_rate"), *_choices("heat", "on", platforms=PHONES)]),
    # The game's effects (render_effects.c): each costs GPU time every frame, more at high resolutions.
    "shadows": Setting("on", _choices("effect", "on", "off")),
    "reflections": Setting("on", [*_choices("effect", "on"), *_choices("effect", "off", platforms=NOT_LINUX)]),
    "bloom": Setting("on", [*_choices("effect", "on"), *_choices("effect", "off", platforms=NOT_LINUX)]),
    # Below the screen's own resolution the picture is stretched to the screen. Android can use FSR 1 or SGSR instead
    # (render_scale.c), iPhone and iPad MetalFX (LunarUpscale.m), and reincomp's players FSR or DLSS.
    "upscale": Setting(
        "off",
        [
            *_choices("upscale", "off"),
            *_choices("upscale", "fsr", "sgsr", platforms=("android",)),
            *_choices("upscale", "metalfx", platforms=("ios",)),
            *_choices("upscale", "fsr31", platforms=DESKTOP),
            *_choices("upscale", "fsr4", platforms=("windows",)),
            *_choices("upscale", "dlss", platforms=DESKTOP),
        ],
    ),
    # In a window of another shape (an iPad's Stage Manager window, an external display such as a TV) the picture is
    # stretched to it; iPhone and iPad can keep its shape with black bars instead (LunarWindow.m, LunarUpscale.m).
    "window": Setting("stretch", [*_choices("window", "stretch"), *_choices("window", "fit", platforms=("ios",))]),
    # A card with the frame rate, frame times and resolution in a corner of the game (frame_stats.c).
    "frame_stats": Setting("off", _choices("frame_stats", "off", "top_left", "top_right", "bottom_left", "bottom_right"), optional=True),
    "supersample": Setting("off", _choices("supersample", "off", "150", "200"), DESKTOP, optional=True),
    "fsr_quality": Setting("1", _choices("fsr_quality", "0", "1", "2", "3", "4"), DESKTOP),
    "fsr_sharpness": Setting("20", [Choice(str(n), "") for n in range(101)], DESKTOP),
    "window_mode": Setting("windowed", _choices("window", "windowed", "borderless", "exclusive"), DESKTOP),
    "vsync": Setting("off", _choices("vsync", "off", "on"), DESKTOP, optional=True),
    "texture_compression": Setting("on", _choices("texture_compression", "on", "off"), DESKTOP, optional=True),
    "renderer": Setting("gpu", _choices("renderer", "gpu", "software"), DESKTOP, optional=True),
}


# The standalone Switch uses this same local form. Keep its capabilities
# separate from PLATFORMS, which also defines the remote server's profiles.
# Full HD reserves a 1920x1080 window on the next launch.
SWITCH_OPTIONS = {
    "fps": ("30", "60"),
    "resolution": ("540", "640", "default", "1080"),
    "screen": ("full",),
    "shadows": ("on", "off"),
    "reflections": ("on", "off"),
    "bloom": ("on", "off"),
    "frame_stats": ("off", "top_left", "top_right", "bottom_left", "bottom_right"),
}


def options(platform):
    """The settings a platform's game takes, each with its choices there; one choice is written, not shown."""
    if platform == "switch":
        return {
            key: [(c.value, c.words) for c in SETTINGS[key].choices if c.value in values]
            for key, values in SWITCH_OPTIONS.items()
        }
    return {
        key: [(choice.value, choice.words) for choice in setting.choices if platform in choice.platforms]
        for key, setting in SETTINGS.items()
        if platform in setting.platforms
    }


def defaults(platform):
    """What a platform's game does with nothing saved."""
    return {key: (platform in DESKTOP and SETTINGS[key].desktop) or SETTINGS[key].default for key in options(platform)}


PLATFORM = "android"  # the local player sets this to "ios" or "switch" at startup
# For the Display page of reincomp 1.12.1 and older, which puts its own choices in DEFAULTS, FPS, RESOLUTIONS and UPSCALE
# and shows the rest. Anything newer takes options() and defaults().
DEFAULTS = defaults(PLATFORM)
FPS, RESOLUTIONS, UPSCALE, TEXTURES, IDLE, EFFECT, FRAME_STATS = map(
    options(PLATFORM).get, ("fps", "resolution", "upscale", "textures", "idle", "shadows", "frame_stats")
)


def _offered():
    """The choices on this device's own page."""
    if PLATFORM in ("ios", "switch"):
        return options(PLATFORM)
    return {**options(PLATFORM), "fps": FPS, "resolution": RESOLUTIONS, "upscale": UPSCALE}


async def display_form(request: Request):
    """Collect the settings that were submitted. One that is not on the page is not among them."""
    return {key: value for key, value in (await request.form()).items() if key in SETTINGS}


DisplayForm = Annotated[dict, Depends(display_form)]


def parse(lines, offered, settings):
    """Return settings with what display.conf's lines say, where it is offered."""
    settings = dict(settings)
    for line in lines:
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if key in offered and value in dict(offered[key]):
            settings[key] = value
    return settings


def conf_lines(settings, offered, choices):
    """Build display.conf's lines from settings and the changes to them, which must be offered."""
    for key, value in choices.items():
        if key not in offered or value not in dict(offered[key]):
            raise ValueError(bunker_text.t("pods.display.unknown_setting"))
    settings = {**settings, **choices}
    return "".join(f"{key}={settings[key]}\n" for key in offered if not SETTINGS[key].optional or settings[key] != SETTINGS[key].default)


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


def scene_options(path, platform=None):
    """Return the scene settings and choices for the display page."""
    choices = {key: options[0] for key, options in SCENE_CHOICES.items()}
    choices.update({key: str(level[0]) for key, level in SCENE_LEVELS.items()})
    choices.update(_stored_scene(path))
    return {"scene": choices, "scene_levels": SCENE_LEVELS, "scene_grading": platform != "switch"}


def scene_lines(path, changes, platform=None):
    """Build display.conf scene lines from stored settings and validated changes."""
    # Preserve settings when a pre-upgrade form is submitted. Validate the
    # whole group before writing anything to the temporary file.
    saved = _stored_scene(path)
    # Switch can change the light and its shadow atlas in Unity. HDR, scene
    # colour and dark detail require the separate output pass it lacks.
    if platform == "switch":
        supported = {"shadow_map", "shadow_strength"}
        if changes and not supported.issuperset(changes):
            raise ValueError(bunker_text.t("pods.display.unknown_setting"))
        saved = {key: value for key, value in saved.items() if key in supported}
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
    return parse(lines, _offered(), DEFAULTS)


def write_settings(fps, resolution, screen, path=None, scene=None, **choices):
    """Validate and atomically write display settings, preserving other scene settings. The rest get their defaults."""
    lines = conf_lines(DEFAULTS, _offered(), {"fps": fps, "resolution": resolution, "screen": screen, **choices})
    path = path or conf_path()
    pending = path.with_name(path.name + ".tmp")
    pending.write_text(lines + scene_lines(path, scene, PLATFORM))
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
            **scene_options(conf_path(), PLATFORM),
            "active": "display",
            "settings": read_settings(),
            "offered": _offered(),
            "result": last_result(),
            "message": message,
            "error": error,
        },
    )


@router.post("/display")
def save(choices: DisplayForm, fps: str = Form(...), resolution: str = Form(...), scene: SceneForm = None):
    """Validate and save the submitted display settings."""
    try:
        write_settings(**{"screen": "full", **choices, "fps": fps, "resolution": resolution}, scene=scene)
        # The status describes the previous choices until the game opens again.
        (config.DATA_DIR / "display.status").unlink(missing_ok=True)
    except Exception as exc:
        return redirect(error=str(exc))
    # Neither the Switch nor iOS player has a Deploy button.
    step = "pods.runtime.restart_ios" if PLATFORM in ("switch", "ios") else "pods.runtime.deploy"
    return redirect(message=bunker_text.t("pods.runtime.saved", next=bunker_text.t(step)))


def redirect(**kwargs):
    """Redirect back to the display page with the given query parameters."""
    return RedirectResponse("/display?" + urlencode(kwargs), status_code=303)
