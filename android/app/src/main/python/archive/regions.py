"""Select installed game bundles, independently of the Bunker interface language."""
from pathlib import Path

LANGUAGES = ("en", "ja", "ko")


def language_root(bundles: Path, family: str, preferred="en") -> Path:
    """Use Global's original English catalogue when present and JP's when it is the only one."""
    base = bundles / family
    choices = dict.fromkeys((preferred, *LANGUAGES))
    return next((base / key for key in choices if key in LANGUAGES and (base / key).is_dir()), base / "en")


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


# Four JP Record reruns still name posters removed from the final resource
# dump. The original posters are the same events, verified by chapter title.
_ORIGINAL_POSTERS = {518: 503, 525: 507, 529: 508, 533: 513}


def event_art(banner, language="en"):
    def variants(number):
        yield f"quest/{language}/banner/event_banner_{number:03d}"
        yield f"quest/{language}/list_banner/event_list_banner_{number}"

    yield from variants(banner)
    if banner in _ORIGINAL_POSTERS:
        yield from variants(_ORIGINAL_POSTERS[banner])


def event_bundles(banner):
    return tuple(f"ui/{path}.assetbundle" for path in event_art(banner))
