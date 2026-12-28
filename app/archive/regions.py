"""Select installed game bundles, independently of the Bunker interface language."""

import contextvars
import json
from pathlib import Path

LANGUAGES = ("en", "ja", "ko")
# The game was never voiced in Korean: voice/ko is the Japanese dub again, for the game's Korean text.
VOICES = ("en", "ja")
# What the reader of this request chose to read and to hear: (text, voice), each a language or "".
# None outside a request, where the index's own language is used.
CHOICE = contextvars.ContextVar("archive_game_language", default=None)

# English translations of JP quest.event.chapter_title entries missing in
# Global. All four Golden Week chapters refer to a single text key.
EVENT_TITLE_FALLBACKS = {
    10: "All Days Unlocked · Enhancement Materials",
    993: "Golden Week Challenge Quest",
    400010: "Countdown Quest",
    400046: "Enemy Academy April Fools’ Quest",
}


def language_root(bundles: Path, family: str, preferred="en") -> Path:
    """Use Global's original English catalogue when present and JP's when it is the only one."""
    base = bundles / family
    choices = dict.fromkeys((preferred, *LANGUAGES))
    return next((base / key for key in choices if key in LANGUAGES and (base / key).is_dir()), base / "en")


def voice_folder(bundles: Path, language: str) -> Path:
    """Where a voice language's files are. Japanese is voice/ko in files that have no voice/ja."""
    folder = bundles / "voice" / language
    return bundles / "voice" / "ko" if language == "ja" and not folder.is_dir() else folder


def installed(bundles: Path, family: str) -> tuple[str, ...]:
    """The languages the game files have for text or voice."""
    if family == "voice":
        return tuple(key for key in VOICES if voice_folder(bundles, key).is_dir())
    return tuple(key for key in LANGUAGES if (bundles / family / key).is_dir())


_revision_override: tuple[Path, Path] | None = None


def set_revision_root(asset_root: Path, revision: Path) -> None:
    """Let a standalone player keep the extracted revision beside its executable."""
    global _revision_override  # noqa: PLW0603 - one installed game per process
    _revision_override = (asset_root, revision)


def revision_root(asset_root: Path) -> Path:
    """Revision 0 of the imported files; some dumps keep it under an android/ or ios/ folder."""
    if _revision_override and asset_root == _revision_override[0]:
        return _revision_override[1]
    revision = asset_root / "assets" / "revisions" / "0"
    for platform in ("android", "ios"):
        if (revision / platform / "assetbundle").is_dir():
            return revision / platform
    return revision


def game_text(revisions: Path, extractor) -> Path:
    """Keep the upstream resolver for its other supported layouts."""
    for platform in ("", "android", "ios"):
        root = language_root(revisions / "0" / platform / "assetbundle", "text")
        if root.is_dir():
            return root
    return extractor.resolve_text_root(revisions, "0")


def art_variants(*paths):
    """Prefer all variants in one language before trying another. Only vary the UI language folder."""
    for language in LANGUAGES:
        for path in paths:
            if not path:
                continue
            if language == "en":
                yield path
            elif path.startswith("ui/") and "/en/" in path:
                yield path.replace("/en/", "/" + language + "/", 1)


# These JP-only poster IDs have surviving Japanese artwork from a later rerun.
_JP_RERUN_POSTERS = {520: 577, 523: 559, 525: 579}

# These JP-only IDs use the approved reconstructions if a dump lacks the original.
_JP_RECREATED_POSTERS = (518, 529, 533)

# These daily quests have their own folder. Other numbers may identify
# different content there, so only use the matches confirmed on both masters.
_DAILY_POSTERS = {1011, 1012, 1014, 1015, 1016, 1017, 1020, 1021, 1023, 1024, 1035, 1036}


# Dengeki Online, 5 May 2021, https://dengekionline.com/articles/78422/images/7/
# Shared campaign illustration for the seven weekday quests. The numbered
# posters, when installed, take precedence over this schedule illustration.
_STATIC = Path(__file__).with_name("static")
GOLDEN_WEEK_2021 = _STATIC / "nier-day-gw-2021.jpg"
# JP #400010, August 6–18. The quest notice at 1:59 and door at 2:02
# show the same campaign. The separate login_bonus_930 is unrelated.
# https://www.youtube.com/watch?v=RLgjYCHhw3g&t=119s
COUNTDOWN_NOTICE = _STATIC / "half-anniversary-countdown-2021.jpg"
_QUEST_ART = _STATIC / "quest_art"
_DOORS = (930, *range(91101, 91108))
# 993 and 996-998 are Golden Week 2022: the 2023 rerun art (1028, 1029, 1030,
# 1031) without "Vol. N", as recorded that week. No door strips were found.
_CAMPAIGNS = {n: _QUEST_ART / f"event_banner_{n}.png" for n in (*_JP_RECREATED_POSTERS, *_DOORS, 993, 996, 997, 998)}
CAMPAIGN_DOORS = {f"event_mom_banner_{n}": _QUEST_ART / f"event_mom_banner_{n}.png" for n in _DOORS}
CAMPAIGN_IMAGES = {
    image.name: image
    for image in (
        GOLDEN_WEEK_2021,
        COUNTDOWN_NOTICE,
        *_CAMPAIGNS.values(),
        *CAMPAIGN_DOORS.values(),
    )
}


# Same source table as the server's missing Japanese replay strips.
HOME_BANNERS = json.loads((_QUEST_ART / "home_banners.json").read_bytes())
CAMPAIGN_IMAGES.update((name, _QUEST_ART / name) for name in HOME_BANNERS.values() if name.endswith(".png"))

# Japanese display copy for the restored home placements. The master supplies
# the row, link and period. Never infer a destination from a numeric suffix.
JP_HOME_TITLES = {
    "shop_mom_banner_911_01": "期間限定パック",
    "item_921": "十二章準備応援ログインボーナス",
    "mission_mom_banner_922": "ニーアの日 Half Anniversary 前夜祭 イベントミッション",
    "campaign_919": "1202107期ママメダル イベントマラソン",
    "mission_mom_banner_919": "1202107期ママメダル ミッション",
    "shop_mom_banner_930": "Half Anniversary カウントダウンパック",
    "mission_mom_banner_950": "「タタリガミの碑」解放応援ミッション",
    "mission_mom_banner_975": "1202202期ママメダル ミッション",
    "mission_mom_banner_974": "ニーアの日 1st Anniversary 直前ミッション",
    "mission_mom_banner_981": "1202203期ママメダル ミッション",
    "shop_mom_banner_984": "プレミアムパック",
    "shop_mom_banner_985": "ママの1st Anniversary感謝祭パック",
    "campaign_987": "1202204期ママメダル イベントマラソン",
    "event_mom_banner_994": "奈落の塔：五方解禁",
}


def home_bundle(asset):
    """Use the game's lookup key for the picker as well as the Archive."""
    return f"ui/mom_banner/ja/mom_banner_{asset}.assetbundle"


JP_HOME_IMAGES = {home_bundle(asset): CAMPAIGN_IMAGES[HOME_BANNERS[asset]] for asset in JP_HOME_TITLES}


# Shared with Content. Restrict the media route to the packaged card names.
_SUMMON_DIR = _STATIC.parent.parent / "campaign_art"
SUMMON_IMAGES = {
    image.stem: image
    for pattern in ("limited_*.webp", "limited_*.png", "step_up_*.png")
    for image in _SUMMON_DIR.glob(pattern)
}
CAMPAIGN_IMAGES.update((image.name, image) for image in SUMMON_IMAGES.values())


def event_campaign(banner):
    """The campaign image for an event banner when its art exists."""
    image = _CAMPAIGNS.get(banner)
    if image and not image.is_file():
        image = COUNTDOWN_NOTICE if banner == 930 else GOLDEN_WEEK_2021 if banner > 91100 else None
    return image if image and image.is_file() else None


def event_art(banner, language="en"):
    """Yield candidate art paths for an event banner, including verified original posters."""

    def variants(number, locale=language):
        yield f"quest/{locale}/banner/event_banner_{number:03d}"
        yield f"quest/{locale}/list_banner/event_list_banner_{number}"

    if banner in _JP_RECREATED_POSTERS and language != "ja":
        yield from variants(banner, "ja")
    yield from variants(banner)
    if banner in _JP_RERUN_POSTERS:
        # Check the JP original before any substitute, even in a mixed pack.
        if language != "ja":
            yield from variants(banner, "ja")
        yield from variants(_JP_RERUN_POSTERS[banner], "ja")
        if language != "ja":
            yield from variants(_JP_RERUN_POSTERS[banner])
    if banner in _DAILY_POSTERS:
        yield f"quest/{language}/daily_banner/event_daily_banner_{banner}"
        yield f"quest/{language}/mom_banner/event_mom_banner_{banner}"


def event_poster_path(banner):
    """Use the first candidate as the picker and calendar URL to avoid stale first-run thumbnails."""
    return f"ui/{next(event_art(banner))}.assetbundle" if banner else ""


def event_bundles(banner):
    """Return the bundle paths for an event banner."""
    return tuple(f"ui/{path}.assetbundle" for path in event_art(banner))
