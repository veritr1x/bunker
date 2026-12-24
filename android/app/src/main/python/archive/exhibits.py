"""Visual Archive directory. Counts and links come from this install's read-only index."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from urllib.parse import quote, urlencode

from bunker_text import number, t, t_count

from .content import kind_name
from .objects import object_rows, object_tabs
from .schedule import TABS
from .words import resolve


def _buckets(rows, key):
    groups = defaultdict(list)
    for row in rows:
        groups[key(row)].append(row)
    return groups


def _first(rows, field):
    return next((row[field] for row in rows if row.get(field)), "")


def debris_type(key):
    """The art key encodes the category even when a translation changes the suffix."""
    code = int(key or 0)
    if code < 50000:
        return "fragment"
    if code < 100000:
        return "clump"
    return "insight" if 300000 <= code < 400000 else "chunk"


def images(archive):
    """Index by the album, chapter or subject the picture actually belongs to."""
    art = {}
    with archive.db() as db:
        for row in db.execute("SELECT category, grp, name, path, section, sort FROM image ORDER BY sort, name"):
            category, group, name, path, section, order = row
            art.setdefault(name, path)
            art.setdefault((category, group), path)
            if category == "stills":
                art.setdefault((group, order), path)
            if category == "library":
                art.setdefault((group, section), path)
    return art


def _family_name(rows):
    names = Counter(re.split(r"[:：]", r["name"], maxsplit=1)[0].strip() for r in rows)
    name = names.most_common(1)[0][0]
    return name or rows[0]["asset"][:5]


def record_links(archive, records):
    """Search uses asset keys. Pod Programs uses master IDs. Link both to the same record."""
    reports = {str(r["ReportAssetId"]): r["ReportId"] for r in archive.master("m_report") if "ReportId" in r}
    memories = {str(r["CageMemoryAssetId"]): r["CageMemoryId"] for r in archive.master("m_cage_memory") if "CageMemoryId" in r}
    for row in records:
        parts = row["key"].split(".")
        if parts[0] == "weapon":
            tab = "weapons"
            key = next((s for s in parts if re.fullmatch(r"wp[0-9]{6}", s)), "")
            if key and "replace" in parts:
                key = "replace." + key
        elif parts[0] == "report":
            tab, key = "reports", reports.get(parts[-1])
        else:
            tab, key = "archives", memories.get(parts[-1])
        row["href"] = "/records?tab=" + tab + ("&q=" + quote(str(key)) if key else "")


def collection(archive, section, title, art, available, summons=None):
    """One inventory per section. Keep prose, game data and model files out of the cache."""
    buckets, tags, pictures = [], {}, {}
    cover = ""
    subtitle = title
    href = "/" + section
    facts = []
    primary = 0

    def bucket(tab, label):
        url = href + ("?" + urlencode({"tab": tab}) if tab else "")
        buckets.append({"tab": tab, "label": label, "href": url, "groups": []})

    def add(key, label, count, picture="", direct="", detail=""):
        current = buckets[-1]
        url = current["href"] + ("&" if current["tab"] else "?") + urlencode({"group": key})
        current["groups"].append(
            {"id": str(key), "label": label, "count": count, "art": picture or "", "href": direct or url, "detail": detail}
        )

    if section == "story":
        cover = art.get("photo3024202")
        subtitle = t("common.visual.cage")
        seasons = archive.main_chapters()
        with archive.db() as db:
            scenes, lines = db.execute("SELECT count(*), coalesce(sum(lines), 0) FROM scene").fetchone()
        chapters = sum(len(s["chapters"]) for s in seasons)
        facts = [
            t_count("archive.story.chapter_count", chapters),
            t_count("archive.story.scene_count", scenes),
            t_count("archive.story.line_count", lines),
        ]
        primary = 1
        bucket("main", t("archive.story.tab_main"))
        for season in seasons:
            k = season["season"]
            add(k, t("archive.story.season_named", n=k, title=season["title"]), len(season["chapters"]), art.get(("stills", f"season{k}")))
            for chapter in season["chapters"]:
                link = f"/story/main/{k}/{chapter['chapter']}"
                pictures[link] = art.get((f"season{k}", chapter["chapter"]), "")
        sub = {"eid": "content", "lid": "limit_content", "cid": "event_quest_type_06", "vid": "event_quest_type_01"}
        for tab, kinds, label in (("sub", list(sub), t("archive.story.tab_scenes")), ("side", ["sid"], t("archive.story.tab_side"))):
            bucket(tab, label)
            for kind in kinds:
                rows = archive.sub_groups(kind)
                for row in rows:
                    key = ("events", row["grp"]) if kind == "vid" else (sub.get(kind, "report"), row["title"])
                    link = f"/story/{kind}/{row['grp']}"
                    pictures[link] = art.get(key) or art.get((sub.get(kind), row["title"]), "")
                if rows:
                    add(kind, kind_name(kind), len(rows), pictures[f"/story/{kind}/{rows[0]['grp']}"])
        bucket("recollections", t("archive.story.tab_library"))
        for group in archive.recollections():
            rows = [entry for item in group["headings"] for entry in item["items"]]
            add(group["section"], group["name"], len(rows), _first(rows, "art"), detail=group["count"])
    elif section == "characters":
        people = archive.characters()
        buddies = archive.companions(cards_only=True)
        cast = {row["CharacterId"]: row.get("ListSettingCostumeGroupType") for row in archive.master("m_character")}
        bucket("playable", t("archive.characters.playable"))
        for person in people:
            tags[str(person["id"])] = "guests" if cast.get(person["id"]) == 2 else "main"
        for key, label in (("main", t("common.visual.original_cast")), ("guests", t("common.visual.guests"))):
            rows = [p for p in people if tags[str(p["id"])] == key]
            if rows:
                add(key, label, len(rows), _first(rows, "icon"))
        bucket("companions", t("archive.characters.companions"))
        families = _buckets(buddies, lambda c: c["asset"][:5])
        names = Counter(_family_name(g) for g in families.values())
        for key, group in families.items():
            label = _family_name(group)
            if names[label] > 1:
                label = group[0]["name"]
            add(key, label, len(group), _first(group, "card"))
        for tab, label in (("cast", t("archive.characters.cast")), ("enemies", t("archive.characters.enemies"))):
            bucket(tab, label)
            families = archive.model_families(tab, available=available)
            for group in families:
                if group["models"]:
                    # A family links to a list of looks, not to a renderable asset.
                    buckets[-1].setdefault("preview", group["models"][0]["asset"])
                    add(
                        group["family"],
                        group["name"],
                        len(group["models"]),
                        direct=f"/models/{tab}/" + quote(group["family"]),
                        detail=archive.model_section(group["section"]),
                    )
        for tab, label in object_tabs():
            objects = object_rows(tab, available)
            if objects:
                bucket(tab, label)
                bodies = {o["asset"] for o in objects}
                favorite = "prop-oa001001" if tab == "props" else "scenery-oa013001"
                buckets[-1]["preview"] = favorite if favorite in bodies else objects[0]["asset"]
                for group, items in _buckets(objects, lambda obj: obj["group"]).items():
                    add(group, group, len(items))
        facts = [
            t_count("archive.story.character_count", len(people)),
            t_count("archive.characters.costume_count", sum(p["costumes"] for p in people)),
            t_count("common.visual.companion_count", len(buddies)),
        ]
        cover = art.get("photo3022302")
        portrait = _first(people, "icon")
        if portrait:
            costume = portrait.replace("_portrait.", "_gacha.")
            pictures["portrait"] = costume if (archive.revision / "assetbundle" / costume).is_file() else portrait
    elif section == "records":
        cover = art.get("report100401_full")
        bucket("weapons", t("archive.records.weapons"))
        types = {
            "wp001": t("pods.second.battle.weapon.sword"),
            "wp002": t("pods.second.battle.weapon.spear"),
            "wp003": t("pods.second.battle.weapon.large_sword"),
            "wp004": t("pods.second.battle.weapon.fist"),
            "wp005": t("pods.second.battle.weapon.staff"),
            "wp006": t("pods.second.battle.weapon.gun"),
        }
        weapons = archive.weapons()
        for key, rows in sorted(_buckets(weapons, lambda w: w["asset"][:5]).items()):
            add(key, types.get(key, key), len(rows), _first(rows, "art"))
        bucket("reports", t("archive.records.reports"))
        for i, group in enumerate(archive.reports()):
            add(
                i,
                group["character"],
                len(group["items"]),
                art.get(("report", group["character"])),
                detail=t("archive.story.season", n=group["season"]),
            )
        bucket("archives", t("archive.records.archives"))
        for key, rows in _buckets(archive.lost_archives(), lambda r: r["season"]).items():
            add(key, t("archive.story.season", n=key), len(rows), _first(rows, "art"))
        bucket("memoirs", t("archive.records.memoirs"))
        for i, group in enumerate(archive.memoirs()):
            add(i, group["name"], len(group["items"]), _first(group["items"], "art"))
        bucket("debris", t("archive.records.debris"))
        debris = _buckets(archive.debris(), lambda row: debris_type(row["key"]))
        for key, label in (
            ("fragment", t("common.visual.fragments")),
            ("clump", t("common.visual.clumps")),
            ("chunk", t("common.visual.chunks")),
            ("insight", t("common.visual.insights")),
        ):
            if debris.get(key):
                add(key, label, len(debris[key]), _first(debris[key], "art"))
        total = sum(g["count"] for b in buckets for g in b["groups"])
        series = len(archive.memoirs())
        facts = [
            t_count("common.visual.entry_count", total),
            t_count("archive.records.weapon_count", len(weapons)),
            t_count("common.visual.series_count", series),
        ]
    elif section == "movies":
        groups = archive.movies()
        cover = art.get("movie001")
        total, size = 0, 0
        bucket("", title)
        for i, group in enumerate(groups):
            poster = ""
            for movie in group["items"]:
                total += 1
                size += movie.get("size", 0)
                match = re.match(r"mv_prm(\d+)", movie["file"])
                image = art.get("movie" + match.group(1)) if match else None
                if image:
                    pictures[movie["file"]] = image
                    poster = poster or image
            add(i, group["name"], len(group["items"]), poster)
        facts = [
            t_count("archive.movies.movie_count", total),
            t_count("common.visual.group_count", len(groups)),
            t("archive.movies.size", mb=number(round(size / 1048576))),
        ]
    elif section == "gallery":
        cover = art.get("photo3026201")
        total = 0
        for tab, label in archive.gallery_tabs().items():
            bucket(tab, label)
            for album in archive.gallery(tab):
                total += album["count"]
                album_url = "/gallery/" + tab + "/" + quote(album["grp"])
                add(album["grp"], album["label"], album["count"], album["cover"], direct=album_url)
        albums = sum(len(b["groups"]) for b in buckets)
        facts = [t_count("archive.gallery.image_count", total), t_count("common.visual.album_count", albums)]
    elif section == "music":
        cover = art.get("photo3020302")
        total, parts = 0, 0
        bucket("", title)
        for i, group in enumerate(archive.music()):
            tracks = group["tracks"]
            total += len(tracks)
            parts += sum(len(track["parts"]) for track in tracks)
            add(i, group["name"], len(tracks), art.get(("stills", f"season{i + 1}")))
        facts = [t_count("archive.music.track_count", total), t_count("common.visual.part_count", parts)]
    else:
        cover = art.get("photo3022304")
        totals = {}
        for tab, label in resolve(TABS):
            bucket(tab, label)
            groups = (summons if tab == "summons" and summons else archive.schedule(tab)).listing(tab)
            for group in groups:
                add(group["key"], group["label"], len(group["items"]), _first(group["items"], "art"))
            totals[tab] = sum(len(g["items"]) for g in groups)
        total = sum(totals.get(tab, 0) for tab in ("summons", "events", "shops"))
        facts = [
            t_count("common.visual.entry_count", total),
            t_count("archive.story.event_count", totals.get("events", 0)),
            t_count("common.visual.summon_count", totals.get("summons", 0)),
        ]

    count = sum(len(b["groups"]) for b in buckets)
    return {
        "key": section,
        "href": href,
        "title": title,
        "subtitle": subtitle,
        "facts": facts,
        "metric": facts[primary],
        "cover": cover or next((g["art"] for b in buckets for g in b["groups"] if g["art"]), ""),
        "buckets": buckets,
        "tags": tags,
        "pictures": pictures,
        "count": count,
    }
