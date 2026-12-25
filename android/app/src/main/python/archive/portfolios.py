"""Data for illustrated Archive pages. Never change the cached source records."""

from __future__ import annotations

from urllib.parse import quote

from bunker_text import t, t_count

from .content import kind_name
from .locations import LOCATIONS


def cast(archive, art):
    """Related story groups, a matching illustration and the canonical cast order."""
    people = archive.characters()
    reports = {
        r["CharacterId"]: r["ReportAssetId"] for r in archive.master("m_report") if r.get("ReportNumber") == 1 and r.get("ReportAssetId")
    }
    groups = {}
    for kind in ("cid", "eid", "lid", "sid"):
        for entry in archive.sub_groups(kind):
            if entry["title"]:
                groups.setdefault(entry["title"], []).append(
                    {"label": kind_name(kind), "href": "/story/" + kind + "/" + quote(entry["grp"])}
                )
    for i, report in enumerate(archive.reports()):
        groups.setdefault(report["character"], []).append(
            {"label": t("archive.records.reports"), "href": "/records?tab=reports&group=" + str(i)}
        )

    result = {}
    for i, player in enumerate(people):
        ident = player["id"]
        portrait = player.get("icon") or ""
        asset = portrait.split("/")[-1].split("_")[0]
        full = archive.costume_art(asset) if asset else None
        report = art.get(f"report{reports[ident]:06d}_full") if ident in reports else None
        result[ident] = dict(
            **player,
            subject=asset,
            full=full or portrait,
            backdrop=report,
            links=groups.get(player["name"], []),
            position=i + 1,
            count=len(people),
            previous=people[i - 1]["id"] if i else None,
            next=people[i + 1]["id"] if i + 1 < len(people) else None,
        )
    return result


def plates(archive, collection, art, people=None, written=False, *, available=None):
    """Compose section indexes from the same groups and counts as Browse all."""
    key = collection["key"]
    contents = {b["tab"]: b for b in collection["buckets"]}
    rows = []

    def plate(item, caption, *, name=None, image=None, background=None, model=None, months=None):
        return {
            "name": name or item["label"],
            "href": item["href"],
            "detail": caption,
            "art": image if image is not None else item.get("art"),
            "background": background,
            "model": model,
            "months": months,
        }

    def row(label, tiles):
        if tiles:
            rows.append({"label": label, "tiles": tiles})

    def count(tab):
        return sum(g["count"] for g in contents[tab]["groups"])

    def first(tab):
        return next((g["art"] for g in contents[tab]["groups"] if g["art"]), "")

    def total(n):
        return t_count("common.visual.entry_count", n)

    def album(group):
        return plate(group, t_count("archive.gallery.image_count", group["count"]))

    def join(*parts):
        return " · ".join(s for s in parts if s)

    def season_art(n):
        # Match the Cage's three campaign locations in the photo gallery.
        return photo({1: 3024202, 2: 3022302, 3: 3025204}.get(n)) or art.get(("stills", "season" + str(n)))

    def photo(n):
        return art.get("photo" + str(n))

    seasons = {archive.music_section(i): i + 1 for i in range(3)}
    if key == "story":
        campaign, stories = [], []
        if written:
            for item in contents["recollections"]["groups"]:
                number = seasons.get(item["label"])
                title = archive.season_title(number) if number else None
                tile = plate(
                    item, join(item["detail"], total(item["count"])), name=title, image=season_art(number) if number else item["art"]
                )
                (campaign if number else stories).append(tile)
        else:
            by_season = {s["season"]: s for s in archive.main_chapters()}
            for item in contents["main"]["groups"]:
                season = by_season[int(item["id"])]
                n = sum(ch["scenes"] for ch in season["chapters"])
                campaign.append(
                    plate(
                        item,
                        join(t_count("archive.story.chapter_count", item["count"]), t_count("archive.story.scene_count", n)),
                        name=season["title"],
                        image=season_art(season["season"]),
                    )
                )
            groups = {item["id"]: item for tab in ("sub", "side") for item in contents[tab]["groups"]}
            for kind in ("cid", "eid", "lid", "sid", "vid"):
                item = groups.get(kind)
                if item:
                    n = sum(s["scenes"] for s in archive.sub_groups(kind))
                    groups_label = (
                        t_count("archive.story.event_count", item["count"])
                        if kind == "vid"
                        else t_count("archive.story.character_count", item["count"])
                    )
                    stories.append(plate(item, join(groups_label, t_count("archive.story.scene_count", n))))
        row(t("archive.visual.main_story"), campaign)
        row(t("archive.visual.stories"), stories)
    elif key == "characters":
        cast_tiles, models = [], []
        members = list(people.values())
        for group in contents["playable"]["groups"]:
            selected = [p for p in members if collection["tags"].get(str(p["id"])) == group["id"]]
            if not selected:
                continue
            hero = selected[0]
            detail = join(
                t_count("archive.story.character_count", len(selected)),
                t_count("archive.characters.costume_count", sum(p["costumes"] for p in selected)),
            )
            cast_tiles.append(plate(group, detail, image=hero["full"], background=hero["backdrop"] or ""))
        pets = contents["companions"]
        if pets["groups"]:
            pet = next(iter(archive.companions()), {})
            cast_tiles.append(
                plate(
                    pets,
                    t_count("common.visual.companion_count", count("companions")),
                    image=pet.get("full") or first("companions"),
                    background="",
                )
            )
        for tab in ("cast", "enemies"):
            bucket = contents[tab]
            if bucket["groups"]:
                models.append(
                    plate(
                        bucket,
                        join(
                            t_count("common.visual.group_count", len(bucket["groups"])),
                            t_count("archive.characters.look_count", count(tab)),
                        ),
                        model=bucket["preview"],
                        background="",
                    )
                )
        candidates = [p for p in members if p.get("subject")]
        installed = available(p["subject"] for p in candidates) if available and candidates else set()
        ready = [p for p in candidates if p["subject"] in installed]
        if ready:
            # The viewer opens on the first of them and offers the rest, so the tile counts them all.
            launch = ready[0]
            models.append(
                plate(
                    {"label": t("archive.characters.three_d"), "href": "/viewer/" + launch["subject"]},
                    t_count("archive.story.character_count", len(ready)),
                    image=launch["full"],
                    background=launch["backdrop"] or "",
                )
            )
        row(t("archive.visual.casts"), cast_tiles)
        row(t("archive.visual.models"), models)
        row(
            t("archive.viewer.objects"),
            [
                plate(contents[tab], total(count(tab)), model=contents[tab]["preview"], background="")
                for tab in ("props", "scenery")
                if tab in contents
            ],
        )
    elif key == "records":
        row(
            t("archive.visual.docs"),
            [
                plate(contents["reports"], total(count("reports")), image=first("reports")),
                plate(contents["archives"], total(count("archives")), image=art.get(("library", "cage_memory"))),
            ],
        )
        row(
            t("archive.visual.equipment"),
            [
                plate(
                    contents[tab],
                    join(total(count(tab)), t_count("common.visual.group_count", len(contents[tab]["groups"]))),
                    image=first(tab),
                    background="",
                )
                for tab in ("weapons", "memoirs", "debris")
            ],
        )
    elif key == "movies":
        main, announcements, more = [], [], []
        for g in contents[""]["groups"]:
            n = seasons.get(g["label"])
            label = t_count("archive.movies.movie_count", g["count"])
            if n:
                main.append(plate(g, label, name=archive.season_title(n), image=season_art(n) or g["art"]))
            elif g["label"] in (t("archive.movies.title_screen"), t("archive.movies.other_clips"), t("archive.movies.in_the_app")):
                more.append(plate(g, label, image=g["art"] or photo(3025204)))
            else:
                announcements.append(plate(g, label, image=g["art"] or photo(3024201)))
        row(t("archive.visual.main_story"), main)
        row(t("archive.visual.announcements"), announcements)
        row(t("archive.visual.extras"), more)
    elif key == "gallery":
        stills = []
        for group in contents.get("stills", {}).get("groups", []):
            n = group["id"].removeprefix("season")
            stills.append(
                plate(
                    group,
                    t_count("archive.gallery.image_count", group["count"]),
                    name=archive.season_title(int(n)) if n.isdigit() else None,
                )
            )
        row(t("archive.gallery.stills"), stills)
        lib = {g["id"]: g for g in contents.get("library", {}).get("groups", [])}
        event_plates = []
        if "events" in contents:
            event_plates.append(
                plate(
                    contents["events"],
                    join(
                        t_count("common.visual.album_count", len(contents["events"]["groups"])),
                        t_count("archive.gallery.image_count", count("events")),
                    ),
                    image=first("events"),
                )
            )
        event_plates.extend(album(lib.pop(k)) for k in ("event_quest_type_06", "content", "limit_content") if k in lib)
        row(t("archive.visual.art"), event_plates)
        row(
            t("archive.visual.illustrations"),
            [album(lib.pop(k)) for k in ("event_quest_type_01", "report", "cage_memory", "stained_glass") if k in lib],
        )
        row(t("archive.visual.covers"), [album(g) for g in lib.values()] + [album(g) for g in contents.get("photos", {}).get("groups", [])])
    elif key == "music":
        main, themes, other = [], [], []
        extra = {
            archive.music_section(i): picture
            for i, picture in enumerate(
                (art.get(("library", "event_quest_type_06")), art.get(("library", "event_quest_type_01")), photo(3021304)), 3
            )
        }
        for item, tracks in zip(contents[""]["groups"], archive.music(), strict=True):
            n = seasons.get(item["label"])
            parts = sum(len(track["parts"]) for track in tracks["tracks"])
            label = join(t_count("archive.music.track_count", item["count"]), t_count("common.visual.part_count", parts))
            if n:
                main.append(plate(item, label, name=archive.season_title(n), image=season_art(n)))
            elif item["label"] in extra:
                themes.append(plate(item, label, image=extra[item["label"]]))
            else:
                other.append(plate(item, label, image=photo(3020302 if not other else 3026203)))
        row(t("archive.visual.main_story"), main)
        row(t("archive.visual.stories"), themes)
        row(t("archive.visual.battle"), other)
    elif key == "schedule":
        row(
            t("archive.visual.timeline"),
            [
                plate(contents[k], total(count(k)), image=photo(scene) or first(k))
                for k, scene in (("timeline", 3024202), ("events", 3022304), ("summons", 3026201), ("shops", 3022302))
            ],
        )
        event_pictures = {
            "Record": photo(3022301),
            "Variation": art.get(("library", "content")),
            "Remnant": photo(3026204),
            "Daily": photo(3022301),
            "Guerrilla": photo(3026201),
            "Character Quest": art.get(("library", "event_quest_type_06")),
            "Hidden": photo(3018103),
            "Special": photo(3025201),
            "Abyss Tower": photo(3024201),
            "Chambers of Dusk": art.get(("library", "limit_content")),
            "Fate Board": photo(3021304),
        }
        row(
            t("archive.visual.event_types"),
            [plate(g, total(g["count"]), image=event_pictures.get(g["id"]) or g["art"]) for g in contents["events"]["groups"]],
        )
        for k, heading in (("summons", t("archive.visual.summon_years")), ("shops", t("archive.visual.shop_years"))):
            years, other = {}, []
            for item in contents[k]["groups"]:
                y, _, m = item["id"].partition("-")
                if y.isdigit() and m.isdigit() and 1 <= int(m) <= 12:
                    years.setdefault(y, [0] * 12)[int(m) - 1] += item["count"]
                else:
                    other.append(plate(item, total(item["count"]), image=""))
            tiles = []
            peak = max((max(months) for months in years.values()), default=1) or 1
            for year, months in years.items():
                tiles.append(
                    plate(
                        {"label": year, "href": contents[k]["href"] + "&year=" + year},
                        total(sum(months)),
                        months=[{"value": n, "height": round(n * 100 / peak)} for n in months],
                    )
                )
            row(heading, tiles + other)
        row(t("archive.visual.more"), [plate(contents[k], total(count(k)), image=first(k)) for k in ("banners", "other")])
    return rows


def photographs(art, report):
    """All the installed gallery photographs plus the current character's illustration."""
    choices = []
    if report:
        choices.append(("report", t("archive.records.reports"), report))
    for key, label, name in [
        ("day", t("archive.visual.day"), "photo3024202"),
        ("dusk", t("archive.visual.dusk"), "photo3022302"),
        ("night", t("archive.visual.night"), "photo3026202"),
    ]:
        if name in art:
            choices.append((key, label, art[name]))
    used = {p for _, _, p in choices}
    photos = sorted((key, path) for key, path in art.items() if isinstance(key, str) and key.startswith("photo") and key[5:].isdigit())
    for i, (name, path) in enumerate(photos, 1):
        if path not in used:
            choices.append((name, t("archive.gallery.photo", n=i), path))
    return choices


def backgrounds(installed, titles=None):
    """Offer only full 3D scenes from this installation, plus the built-in sets."""
    titles = titles or {}
    names = {
        "bg007001": t("archive.visual.courtyard"),
        "fd002003": titles.get("character.viewer.field.title.002") or t("archive.visual.palace"),
        "bg002001": t("archive.visual.aqueduct"),
        "fd007004": t("archive.visual.caldera"),
        "bg007004": t("archive.visual.snow"),
        "fd004002": t("archive.visual.laboratory"),
        "fd005003": t("archive.visual.quarters"),
        "fd900002": t("archive.visual.cosmos"),
        "bg007002": t("archive.visual.desert"),
        "fd007007": t("archive.visual.library_set"),
        "bg005001": t("archive.visual.sanctum"),
        "bg007003": t("archive.visual.tide"),
        "fd026001": t("archive.visual.network"),
        "bg007005": t("archive.visual.ruins"),
    }
    for key, (fallback, number, *_) in LOCATIONS.items():
        names[key] = (titles.get(f"character.viewer.field.title.{number:03}") if number else None) or fallback
    choices = [(key, names[key], True) for key in installed]
    choices.extend([("studio", t("archive.visual.studio"), False), ("plain", t("archive.visual.plain"), False)])
    return choices
