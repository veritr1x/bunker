"""Read-side queries over the Archive index: what each page lists."""

from __future__ import annotations

import contextlib
import fnmatch
import html
import json
import os
import re
import sqlite3
import time
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import ClassVar

from bunker_memoirs import variation_groups
from bunker_text import game_texts, t, t_count
from bunker_text import language as text_language
from bunker_text import revision as text_revision
from pod_database import database_uri
from pod_file_cache import version

from . import track_titles
from .app_movies import SHAPES
from .media import MEDIA_FILES, MEDIA_WORKERS, catalog_root
from .memo import memo
from .objects import model_id
from .performances import SHARED_CLIPS, SHARED_RIGS, playable, story_label
from .regions import CHOICE, installed, language_root, voice_folder
from .schedule import Schedule, Stored, event_title, month_short
from .search_index import find_rows
from .words import clean, said

# The stories outside the main one: Dark Memories (end contents), Recollections of Dusk (limit contents),
# Character Quests, the "Record" events, and Side Stories.
KINDS = ("eid", "lid", "cid", "vid", "sid")


SUBTITLE_NAMES = {"en": "English", "ja": "日本語", "ko": "한국어"}  # as each language calls itself


def _media_rows(read, rows):
    """Check media in parallel while retaining the order of the catalog."""
    rows = list(rows)
    batch_size = max(1, (len(rows) + MEDIA_WORKERS - 1) // MEDIA_WORKERS)

    def read_batch(start):
        return [read(row) for row in rows[start : start + batch_size]]

    batches = MEDIA_FILES.map(read_batch, range(0, len(rows), batch_size))
    return [row for batch in batches for row in batch]


def kind_name(kind: str) -> str:
    """The game's own name for a kind of story; the code itself for one it does not have."""
    return {
        "eid": t("archive.story.dark_memories"),
        "lid": t("archive.story.recollections_of_dusk"),
        "cid": t("archive.story.character_quests"),
        "vid": t("archive.story.events"),
        "sid": t("archive.story.side_stories"),
    }.get(kind, kind)


def season_named(season: int, title: str) -> str:
    """Format a numbered season title with its localized name."""
    return t("archive.story.season_named", n=season, title=title)


# A few lines end in :<style="Dash>, a broken tag. Its colon goes with it.
_TAG = re.compile(r""":(?=<style="Dash"?>)|<(?!/?i>)/?[a-z][^<>]*>""", re.IGNORECASE)
_ITALIC = re.compile(r"(&lt;/?i&gt;)", re.IGNORECASE)
_ANY_TAG = re.compile(r""":(?=<style="Dash"?>)|</?[a-z][^<>]*>""", re.IGNORECASE)
_OPEN_ITALIC = re.compile(r"</?i(?![a-z>])", re.IGNORECASE)  # "</I." in one summary: a tag missing its ">"


def rich(text: str) -> str:
    """Game text as safe HTML: italics kept, other markup dropped, newlines kept."""
    if not text or "<" not in text:
        return html.escape(text or "", quote=False).replace("\n", "<br>")
    safe = html.escape(_TAG.sub("", _OPEN_ITALIC.sub(r"\g<0>>", text or "")), quote=False)
    parts = _ITALIC.split(safe)
    depth = 0
    # The captured tags occupy odd slots. Balance them even when a game string omits a closing tag.
    for i in range(1, len(parts), 2):
        tag = parts[i].lower()
        if tag == "&lt;i&gt;":
            parts[i] = "<i>"
            depth += 1
        elif tag == "&lt;/i&gt;":
            parts[i] = "</i>" if depth else ""
            if depth:
                depth -= 1
        else:
            parts[i] = tag
    return "".join(parts).replace("\n", "<br>") + "</i>" * depth


# A line break the game put in only to fit its narrow text box: the next line
# goes on with the sentence (it starts in lower case, or the line before ends
# in a lower-case word, or a comma after more than a greeting). Breaks after a
# sentence, before a "Label:" (a report's Sender:), symbols, digits and blank
# lines are the writer's own (letters, reports, lists, hex dumps) and stay.
_GOES_ON = re.compile(r"""(?:<i>|['"])?[a-z]""")
_GOES_ON_CAPITAL = re.compile(r"(?:<i>)?[A-Z—]")
_LABEL = re.compile(r"[A-Z][A-Za-z ]{0,20}:")  # "Sender: Commander"


def prose(text: str) -> str:
    """Story text as safe HTML (rich) that reflows to the screen.

    The game's mid-sentence line breaks become spaces.
    """
    if not text or "\n" not in text:
        return rich((text or "").rstrip())
    lines = text.split("\n")
    previous = lines[0].rstrip()
    parts = [previous]
    for raw in lines[1:]:
        current = raw.rstrip()
        line = current.lstrip()
        soft = False
        if previous and line:
            first = line[0]
            if "a" <= first <= "z" or (first in ("'", '"', "<") and _GOES_ON.match(line)):
                soft = True
            elif previous[-1].islower() or (previous.endswith(",") and len(previous) > 20):
                capital = "A" <= first <= "Z" or first == "—"
                if first == "<":
                    capital = _GOES_ON_CAPITAL.match(line)
                soft = capital and (":" not in line or not _LABEL.match(line))
        parts.append((" " if soft else "\n") + line)
        # The original line width includes its indentation when testing a comma.
        previous = current
    return rich("".join(parts))


def quoted(text: str) -> str:
    """Text in quotation marks, unless it already opens with one."""
    return text if text[:1] in ('"', "“", "「", "『") else f"“{text}”"


def plain(text: str, limit: int | None = None) -> str:
    """Game text as one line without markup; past limit, cut at a word and marked with an ellipsis."""
    if text and "<" in text:
        text = _ANY_TAG.sub("", _OPEN_ITALIC.sub(r"\g<0>>", text))
    text = " ".join((text or "").split())
    if limit and len(text) > limit:
        text = text[:limit].rsplit(" ", 1)[0].rstrip(",;:—-") + "…"
    return text


class Archive:
    def __init__(self, db_path: Path, revision: Path, app_movies=None):
        self.db_path, self.revision, self.app_movies = Path(db_path), Path(revision), app_movies
        self.art_root = os.fspath(self.revision / "assetbundle")
        # The index's own languages: its text, and the voice files its lines name.
        self.game_language = language_root(self.revision / "assetbundle", "text").name
        self.voice_language = language_root(self.revision / "assetbundle", "voice", self.game_language).name
        self.wal_path = self.db_path.with_name(self.db_path.name + "-wal")

    def _index_version(self):
        # The builder publishes by replacement. A live WAL can also hold committed changes.
        return version(self.db_path), version(self.wal_path)

    def localized_index_version(self):
        return self._index_version(), text_revision(), self.language("text"), self.language("voice")

    def languages(self, family: str) -> tuple[str, ...]:
        """The languages the game files have for "text" or "voice": what a reader can choose from."""
        return installed(self.revision / "assetbundle", family)

    @memo(version=_index_version)
    def _japanese_edition(self) -> bool:
        # As draws.edition: the first event banner leads to a different chapter on the two masters.
        return any(
            r.get("MomBannerId") == 1 and r.get("DestinationDomainType") == 21 and r.get("DestinationDomainId") == 10
            for r in self.master("m_mom_banner")
        )

    def edition_language(self, family: str) -> str:
        """What the pages use until the reader chooses: Japanese in the Japanese game, else the index's own."""
        own = self.voice_language if family == "voice" else self.game_language
        try:
            if own != "ja" and "ja" in self.languages(family) and self._japanese_edition():
                return "ja"
        except sqlite3.Error:  # no index yet
            pass
        return own

    def language(self, family: str) -> str:
        """The game language this request reads ("text") or hears ("voice")."""
        choice = CHOICE.get()
        if choice is None:
            return self.voice_language if family == "voice" else self.game_language
        chosen = choice[family == "voice"]
        return chosen if chosen and chosen in self.languages(family) else self.edition_language(family)

    def spoken(self, path: str | None) -> str | None:
        """A voice file in the language heard now; the index's own where the game has no such file."""
        heard, own = self.language("voice"), f"voice/{self.voice_language}/"
        if not path or heard == self.voice_language or not path.startswith(own):
            return path
        other = f"voice/{voice_folder(self.revision / 'assetbundle', heard).name}/{path[len(own) :]}"
        return other if (self.revision / "assetbundle" / other).is_file() else path

    @memo(version=localized_index_version)
    def speakers(self) -> dict[str, str]:
        """The names the index keeps in its own language (a line's speaker, a story's title) -> in the one read now."""
        shown = self.language("text")
        if shown == self.game_language:
            return {}
        with self.db(own=True) as db:
            return dict(
                db.execute(
                    "SELECT e.value, l.value FROM text e JOIN text_local l ON l.key = e.key AND l.lang = ? "
                    "WHERE e.key LIKE 'actor.object.name.%' OR e.key LIKE 'character.name.%' "
                    "OR e.key LIKE 'quest.event.chapter_title.%'",
                    (shown,),
                )
            )

    def titled(self, title: str | None) -> str | None:
        """A story's title from the index, in the language read now and with Bunker's own words put in."""
        return said(self.speakers().get(title, title))

    @contextlib.contextmanager
    def db(self, *, localized=False, own=False):
        """A read-only connection, closed when the block ends.

        Its game text is in the reader's language; localized adds the language pack's. own: as the index has it.
        """
        db = sqlite3.connect(database_uri(self.db_path, "mode=ro"), uri=True)
        db.row_factory = sqlite3.Row
        try:
            # Shadow the original tables only on this read connection. Previews, length
            # filters and search must all see the same text as the scene itself.
            # Every read is in the reader's game language, so a page never mixes two.
            shown = self.game_language if own else self.language("text")
            # A language pack translates what the pages show unasked, not another language the reader chose.
            game = game_texts() if localized and (CHOICE.get() is None or shown == self.edition_language("text")) else None
            if game or shown != self.game_language:

                def words(table, column):
                    found = column
                    if shown != self.game_language:  # one of regions.LANGUAGES
                        local = f"SELECT value FROM main.text_local WHERE lang = '{shown}' AND key = main.{table}.key"  # noqa: S608
                        found = f"COALESCE(({local}),{column})"
                    return f"translated(key,{found})" if game else found

                def translated(key, original):
                    value = game.get(key)
                    return clean(value) if value else original

                if game:
                    db.create_function("translated", 2, translated)
                db.execute(
                    f"CREATE TEMP VIEW line AS SELECT rowid AS rowid, scene, seq, {words('line', 'text')} AS text, "  # noqa: S608
                    "voice, key, speaker FROM main.line"
                )
                db.execute(
                    f"CREATE TEMP VIEW text AS SELECT rowid AS rowid, key, {words('text', 'value')} AS value, folder FROM main.text"  # noqa: S608
                )
            yield db
        finally:
            db.close()

    @memo(version=_index_version)
    def master(self, table: str) -> list[dict]:
        with self.db(own=True) as db:  # also read to find the reader's language
            row = db.execute("SELECT value FROM meta WHERE key=?", ("master:" + table,)).fetchone()
        return json.loads(row[0]) if row else []

    def text(self, key: str, default: str = "") -> str:
        with self.db(localized=True) as db:
            row = db.execute("SELECT value FROM text WHERE key=?", (key,)).fetchone()
        return row[0] if row else default

    def texts(self, prefix: str) -> dict[str, str]:
        with self.db(localized=True) as db:
            return dict(db.execute("SELECT key, value FROM text WHERE key >= ? AND key < ?", (prefix, prefix + "￿")).fetchall())

    def meta(self, key: str, default=None):
        with self.db() as db:
            row = db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row[0] if row else default

    # ---- Story ----------------------------------------------------------------
    def season_title(self, season: int, labels: dict[str, str] | None = None) -> str:
        key = f"quest.main.season_title.{season}"
        title = self.text(key) if labels is None else labels.get(key)
        return title or t("archive.story.season", n=season)

    def chapter_label(self, season: int, chapter: int, labels: dict[str, str] | None = None) -> tuple[str, str]:
        """Chapters regrouped by quest are route * 100 + order. Older Season 1 indexes use 'Ch. N' labels."""
        if chapter == 0:
            return t("archive.story.prologue"), ""
        if chapter == 99:
            return t("archive.story.other_scenes"), ""
        if labels is None and (chapter >= 100 or season == 1):
            labels = self.texts("quest.main.chapter_")
        if chapter >= 100:
            route, order = divmod(chapter, 100)
            number = labels.get(f"quest.main.chapter_number.{season}.{route}.{order}", "")
            title = labels.get(f"quest.main.chapter_title.{season}.{route}.{order}", "")
            return (number or t("archive.story.chapter", n=order)), (title if title != number else "")
        if season == 1:
            for key, label in labels.items():
                if key.startswith("quest.main.chapter_number.1.1.") and re.match(rf"Ch\. {chapter}\b", label):
                    return label, labels.get(key.replace("chapter_number", "chapter_title"), "")
        return t("archive.story.chapter", n=chapter), ""

    def main_chapters(self) -> list[dict]:
        with self.db(localized=True) as db:
            rows = db.execute("""
                WITH chapters AS (
                    SELECT season, chapter, count(*) scenes, sum(lines) lines FROM scene
                    WHERE area='main' GROUP BY season, chapter
                )
                SELECT c.*, (
                    SELECT line.text FROM scene JOIN line ON line.scene=scene.id
                    WHERE area='main' AND season=c.season AND chapter=c.chapter
                      AND kind != 'narration' AND length(line.text)>12 ORDER BY sort, seq LIMIT 1
                ) preview FROM chapters c ORDER BY c.season, c.chapter=99, c.chapter
            """).fetchall()
        labels = self.texts("quest.main.")
        seasons = {}
        for r in rows:
            season, chapter = r["season"], r["chapter"]
            if season not in seasons:
                seasons[season] = {"season": season, "title": self.season_title(season, labels), "chapters": []}
            number, title = self.chapter_label(season, chapter, labels)
            seasons[season]["chapters"].append(
                {
                    "chapter": chapter,
                    "number": number,
                    "title": title,
                    "scenes": r["scenes"],
                    "lines": r["lines"],
                    "preview": plain(r["preview"], 90),
                }
            )
        return list(seasons.values())

    def sub_groups(self, kind: str) -> list[dict]:
        with self.db(localized=True) as db:
            rows = db.execute(
                """
                WITH groups AS (
                    SELECT grp, season, count(*) scenes, sum(lines) lines, min(id) first FROM scene
                    WHERE kind=? GROUP BY grp
                )
                SELECT g.*, story_group.title, (
                    SELECT text FROM line WHERE scene=g.first AND length(text)>12 ORDER BY seq LIMIT 1
                ) preview FROM groups g LEFT JOIN story_group ON story_group.kind=? AND story_group.grp=g.grp
                ORDER BY g.season, g.grp
            """,
                (kind, kind),
            ).fetchall()
        return [{**dict(r), "title": self.titled(r["title"]), "preview": plain(r["preview"], 90)} for r in rows]

    def group_title(self, kind: str, grp: str) -> str:
        """The story's name (a character, an event), or "" when the index has none."""
        with self.db() as db:
            row = db.execute("SELECT title FROM story_group WHERE kind=? AND grp=?", (kind, grp)).fetchone()
        return self.titled(row[0]) if row else ""

    def scenes(self, *, area=None, season=None, chapter=None, kind=None, grp=None) -> list[dict]:
        where, args = [], []
        for column, value in (("area", area), ("season", season), ("chapter", chapter), ("kind", kind), ("grp", grp)):
            if value is not None:
                where.append(column + "=?")
                args.append(value)
        with self.db(localized=True) as db:
            rows = db.execute(
                "SELECT scene.*, (SELECT text FROM line WHERE line.scene=scene.id AND length(text)>3 "  # noqa: S608 - columns come from the fixed tuple above
                "ORDER BY seq LIMIT 1) preview FROM scene WHERE " + " AND ".join(where) + " ORDER BY grp, sort, name",
                args,
            ).fetchall()
        return [{**dict(r), "preview": plain(r["preview"], 100)} for r in rows]

    def scene(self, scene_id: int) -> dict | None:
        with self.db(localized=True) as db:
            row = db.execute("SELECT * FROM scene WHERE id=?", (scene_id,)).fetchone()
            if not row:
                return None
            names = self.speakers()
            lines = [
                {"text": r[0], "voice": self.spoken(r[1]), "speaker": names.get(r[2], r[2])}
                for r in db.execute("SELECT text, voice, speaker FROM line WHERE scene=? ORDER BY seq", (scene_id,))
            ]
            if row["area"] == "main":
                siblings = db.execute(
                    "SELECT id FROM scene WHERE area='main' AND season=? AND chapter=? ORDER BY grp, sort, name",
                    (row["season"], row["chapter"]),
                ).fetchall()
            else:
                siblings = db.execute(
                    "SELECT id FROM scene WHERE kind=? AND grp=? ORDER BY sort, name", (row["kind"], row["grp"])
                ).fetchall()
        ids = [s[0] for s in siblings]
        at = ids.index(scene_id)
        return {
            **dict(row),
            "lines": lines,
            "position": at + 1,
            "count": len(ids),
            "previous": ids[at - 1] if at > 0 else None,
            "next": ids[at + 1] if at + 1 < len(ids) else None,
        }

    def library_section(self, section: int) -> tuple[str, str]:
        """Return the name and unit of a Library section.

        Sections are numbered as in index.LIBRARY_SECTIONS: the three seasons, then events, Character Quests,
        Recollections of Dusk and Dark Memories.
        """
        if section < 3:
            return season_named(section + 1, self.season_title(section + 1)), "chapter"
        return (
            (t("archive.story.events"), "event"),
            (t("archive.story.character_quests"), "character"),
            (t("archive.story.recollections_of_dusk"), "character"),
            (t("archive.story.dark_memories"), "character"),
        )[section - 3]

    def recollections(self) -> list[dict]:
        """Return the Library's summaries as the game files them.

        Each season is filed by chapter, events by name, and the Character Quests, Recollections of Dusk and
        Dark Memories by character.
        """
        with self.db() as db:
            rows = db.execute(
                "SELECT section, heading, title, text, art FROM library ORDER BY section, heading_sort, heading, sort"
            ).fetchall()
        sections = []
        labels = {}
        for section, heading, title, text, art in rows:
            if section not in labels:
                labels[section] = self.library_section(section)
            name, unit = labels[section]
            if not sections or sections[-1]["name"] != name:
                sections.append({"section": section, "name": name, "unit": unit, "headings": []})
            label = said(heading)
            headings = sections[-1]["headings"]
            if not headings or headings[-1]["name"] != label:
                headings.append({"name": label, "items": []})
            headings[-1]["items"].append({"title": title, "text": text, "art": art})
        counts = {
            "chapter": lambda n: t_count("archive.story.chapter_count", n),
            "event": lambda n: t_count("archive.story.event_count", n),
            "character": lambda n: t_count("archive.story.character_count", n),
        }
        for section in sections:
            section["count"] = counts[section["unit"]](len(section["headings"]))
        return sections

    # ---- Records --------------------------------------------------------------
    @memo(version=_index_version)
    def weapon_rarities(self) -> dict[str, int]:
        """Use the catalogue step. Later evolutions and NPC copies reuse the same art."""
        ids = {row["WeaponId"] for row in self.master("m_catalog_weapon")}
        return {
            f"wp{row['WeaponType']:03d}{row['AssetVariationId']:03d}": row["RarityType"] // 10
            for row in self.master("m_weapon")
            if row["WeaponId"] in ids and row["WeaponCategoryType"] == 1 and row["RarityType"] > 0
        }

    @memo(version=localized_index_version)
    def memoir_events(self) -> dict[str, tuple[str, set[str]]]:
        """A Variation can feature pieces from several series, including earlier events."""
        names = self.texts("quest.event.chapter_title.")
        events = {}
        for chapter, groups in variation_groups(
            self.master("m_parts"), self.master("m_event_quest_display_item_group"), self.master("m_event_quest_chapter")
        ):
            ident = str(chapter)
            title = names.get("quest.event.chapter_title." + ident)
            if title:
                title = event_title(title).removeprefix("Variation: ")
            else:
                title = t("archive.schedule.numbered", kind=t("archive.schedule.variation"), n=ident)
            events[ident] = (title, set(map(str, groups)))
        return events

    def _weapon_stories(self) -> list[dict]:
        """The two Defective weapon stories have their own text and share the base weapon's media."""
        names = self.weapon_names()
        weapons = {}
        for key, value in self.texts("weapon.story.").items():
            parts = key.split(".")
            prefix = "replace." if parts[2] == "replace" else ""
            asset, index = parts[-2], parts[-1]
            # Skip placeholders ("-": wp004512) and a stray copy keyed wp00650529.
            if not index.isdigit() or not re.fullmatch(r"wp\d{6}", asset) or value.strip() in ("", "-"):
                continue
            weapon_id = prefix + asset
            if weapon_id not in weapons:
                weapons[weapon_id] = {"id": weapon_id, "asset": asset, "name": names.get(weapon_id) or asset, "stories": {}}
            weapons[weapon_id]["stories"][int(index)] = value

        ordered = sorted(weapons.values(), key=lambda weapon: weapon["name"])
        for weapon in ordered:
            stories = weapon["stories"]
            weapon["stories"] = [stories[i] for i in sorted(stories)]
        return ordered

    @memo(version=localized_index_version)
    def _formatted_weapon_stories(self) -> list[dict]:
        weapons = self._weapon_stories()
        labels = {}
        for weapon in weapons:
            stories = weapon["stories"]
            count = len(stories)
            if count not in labels:
                labels[count] = (t_count("archive.records.story_count", count), [t("archive.records.story", n=i + 1) for i in range(count)])
            weapon["story_count"], titles = labels[count]
            weapon["stories"] = [(title, prose(text)) for title, text in zip(titles, stories, strict=True)]
        return weapons

    def weapons(self, has_model=None, *, formatted=False, available_models=None) -> list[dict]:
        """Include current artwork and model availability each time the list opens."""
        root = catalog_root(self.art_root)
        weapons = self._formatted_weapon_stories() if formatted else self._weapon_stories()
        if available_models is not None:
            has_model = available_models(w["asset"] for w in weapons).__contains__

        def add_media(weapon):
            asset = weapon["asset"]
            entry = {**weapon, "art": self.weapon_art(asset, root=root)}
            if has_model is not None:
                entry["has_model"] = has_model(asset)
            return entry

        return _media_rows(add_media, weapons)

    def _available_art(self, path: str, *, root=None) -> str | None:
        return path if (Path(self.art_root if root is None else root) / path).is_file() else None

    def weapon_art(self, asset: str, *, root=None) -> str | None:
        path = f"ui/weapon/{asset}/{asset}_full.assetbundle"
        return self._available_art(path, root=root)

    def weapon_names(self, asset: str | None = None) -> dict[str, str]:
        """Map a weapon or replace.<weapon> key to its name.

        Keys end in the weapon's evolution step, which need not start at 1 (Hamelin Prototype Sword II is
        wp001043.5-7), so take the lowest.
        """
        found = {}
        prefix = f"weapon.name.{asset}." if asset is not None else "weapon.name."
        for key, value in self.texts(prefix).items():
            head, _, step = key.removeprefix("weapon.name.").rpartition(".")
            if step.isdigit() and value and (head not in found or int(step) < found[head][0]):
                found[head] = (int(step), value)
        return {head: value for head, (_, value) in found.items()}

    def weapon_name(self, asset: str) -> str:
        return self.weapon_names(asset).get(asset, "")

    def character_name(self, character_id, names=None) -> str:
        lookup = self.text if names is None else names.get
        name = lookup(f"character.name.{character_id}") or lookup(f"character.name.{character_id}.1")
        if name:
            return name
        # Story-only characters have no name of their own; their costume's name stands in.
        with self.db() as db:
            assets = [r[0] for r in db.execute("SELECT asset FROM costume WHERE character=? ORDER BY costume", (character_id,))]
        for asset in assets:
            costume = self.text(f"costume.name.{asset}")
            if costume and costume != "-":
                return costume
        return t("archive.characters.unnamed")

    @memo(version=localized_index_version)
    def formatted_reports(self) -> list[dict]:
        # Report bodies reflow across hundreds of pages of text. Keep the formatted
        # copy for this index and language alongside the Archive that owns it.
        groups = self.reports()
        for group in groups:
            for item in group["items"]:
                item["text"] = prose(item["text"])
        return groups

    def reports(self) -> list[dict]:
        texts = self.texts("report.")
        names = self.texts("character.name.")
        groups = {}
        for row in sorted(self.master("m_report"), key=lambda r: (r["MainQuestSeasonId"], r["CharacterId"], r["ReportNumber"])):
            asset = row["ReportAssetId"]
            body = texts.get(f"report.description.{asset}")
            if not body:
                continue
            key = row["MainQuestSeasonId"], row["CharacterId"]
            if key not in groups:
                groups[key] = {"season": key[0], "character": self.character_name(key[1], names), "items": []}
            groups[key]["items"].append(
                {
                    "key": row.get("ReportId", asset),
                    "title": texts.get(f"report.title.{asset}") or t("archive.records.report_number", n=f"{row['ReportNumber']:02d}"),
                    "text": body,
                }
            )
        return list(groups.values())

    def lost_archives(self) -> list[dict]:
        texts = self.texts("cage.memory.")
        out = []
        for row in sorted(self.master("m_cage_memory"), key=lambda r: (r["MainQuestSeasonId"], r["SortOrder"])):
            asset = row["CageMemoryAssetId"]
            body = texts.get(f"cage.memory.description.{asset}")
            if body:
                out.append(
                    {
                        "key": row.get("CageMemoryId", asset),
                        "season": row["MainQuestSeasonId"],
                        "title": texts.get(f"cage.memory.title.{asset}", str(asset)),
                        "text": body,
                    }
                )
        return out

    @memo(version=localized_index_version)
    def _record_texts(self, prefix):
        return self.texts(prefix)

    def debris(self) -> list[dict]:
        """Each Debris with its picture (ui/thought/thought<id>/thought<id>_standard)."""
        root = catalog_root(self.art_root)
        descriptions = self._record_texts("thought.description.")

        def entry(pair):
            key, name = pair
            number = key.rsplit(".", 1)[-1]
            art = f"ui/thought/thought{number}/thought{number}_standard.assetbundle"
            return {
                "key": number,
                "title": name,
                "text": descriptions.get(f"thought.description.{number}", ""),
                "art": self._available_art(art, root=root),
            }

        return _media_rows(entry, sorted(self._record_texts("thought.name.").items()))

    def memoirs(self) -> list[dict]:
        """Memoirs by series, in the game's order; each with its text and picture (ui/memory/memory<asset>)."""
        series = {r["PartsSeriesId"]: r for r in self.master("m_parts_series")}
        texts = self._record_texts("parts.group.")
        root = catalog_root(self.art_root)
        series_names = self._record_texts("parts.series.name.")
        groups = {}

        def entry(row):
            text = texts.get(f"parts.group.description.{row['PartsGroupId']}")
            name = texts.get(f"parts.group.name.{row['PartsGroupId']}")
            if not name or not text:
                return None
            asset = f"memory{row['PartsGroupAssetId']:03d}"
            directory = f"ui/memory/{asset}/{asset}"
            art = self._available_art(f"{directory}_full.assetbundle", root=root) or self._available_art(
                f"{directory}_standard.assetbundle", root=root
            )
            return {"key": row["PartsGroupId"], "title": name, "text": text, "art": art}

        rows = sorted(self.master("m_parts_group"), key=lambda r: (r["PartsSeriesId"], r["SortOrder"], r["PartsGroupId"]))
        for row, item in zip(rows, _media_rows(entry, rows), strict=True):
            if item is None:
                continue
            s = series.get(row["PartsSeriesId"], {})
            group = groups.setdefault(
                row["PartsSeriesId"],
                {
                    "name": series_names.get(f"parts.series.name.{s.get('PartsSeriesAssetId', row['PartsSeriesId'])}")
                    or t("archive.records.other"),
                    "items": [],
                },
            )
            group["items"].append(item)
        return list(groups.values())

    # ---- Movies ---------------------------------------------------------------
    def movie_files(self) -> dict[str, dict]:
        with self.db() as db:
            return {r["name"]: dict(r) for r in db.execute("SELECT * FROM movie")}

    def movie_path(self, name: str) -> Path | None:
        """The video a page asks for: one of the game files, or one inside the app."""
        folder = (self.revision / "resources").resolve()
        target = (folder / name).resolve()
        if target.parent == folder and target.suffix == ".mp4" and target.is_file():
            return target
        return self.app_movies.path(name) if self.app_movies else None

    @memo(version=_index_version)
    def _subtitled(self) -> dict[str, list[str]]:
        found = {}
        with self.db() as db:
            for r in db.execute("SELECT DISTINCT movie, lang FROM subtitle"):
                found.setdefault(r["movie"], []).append(r["lang"])
        return found

    def movie_subtitles(self, name: str) -> list[dict]:
        """The subtitles of one cut, first those in the language read now.

        A cut without any in that language has its words in the picture (mm03010101_en), so it gets none.
        """
        have = {}
        for movie in (name, self.movie_base(name)):
            for lang in self._subtitled().get(movie, ()):
                have.setdefault(lang, movie)
        shown = self.language("text")
        if shown not in have:
            return []
        order = dict.fromkeys((shown, *SUBTITLE_NAMES))
        return [{"lang": lang, "label": SUBTITLE_NAMES[lang], "movie": have[lang]} for lang in order if lang in have]

    def subtitle_track(self, movie: str, lang: str) -> str:
        """One movie's subtitles as WebVTT; "" when it has none."""

        def clock(seconds):
            hundredths = round(seconds * 100)
            return f"{hundredths // 360000:02d}:{hundredths // 6000 % 60:02d}:{hundredths // 100 % 60:02d}.{hundredths % 100:02d}0"

        with self.db() as db:
            rows = db.execute("SELECT start, finish, text FROM subtitle WHERE movie=? AND lang=? ORDER BY seq", (movie, lang)).fetchall()
        # A blank line ends a cue.
        cues = [
            f"{clock(r['start'])} --> {clock(r['finish'])}\n" + html.escape(re.sub(r"\s*\n\s*", "\n", r["text"].strip()), quote=False)
            for r in rows
        ]
        return "WEBVTT\n\n" + "\n\n".join(cues) + "\n" if cues else ""

    # A movie's files: plain, _en/_ko/_ja cuts, or <voice>voice_<text>text variants. English first.
    MOVIE_CUTS = ("_envoice_entext", "_en", "", "_javoice_entext", "_ja", "_envoice_kotext", "_javoice_kotext", "_ko")

    # The story movie each Library cutscene plays, by its asset number. The game names the file after the
    # chapter that unlocks the cutscene and its place among that chapter's cutscenes (mm + season + route +
    # chapter + part). mv_prm001 and up are other clips: the ones its announcements play.
    LIBRARY_MOVIES: ClassVar[dict[int, str]] = {
        1: "mm01010101",
        2: "mm01010701",
        4: "mm01011401",
        5: "mm01011402",
        6: "mm02010101",
        7: "mm02010401",
        8: "mm02020401",
        9: "mm02020801",
        10: "mm02010801",
        11: "mm02010802",
        12: "mm02010803",
        13: "mm02010804",
        14: "mm02010805",
        15: "mm03010101",
        16: "mm03010102",
        17: "mm03010103",
        18: "mm03010104",
        19: "mm03010501",
        20: "mm03010502",
        21: "mm03010503",
        22: "mm03010601",
        23: "mm03010801",
    }

    # The same footage under a second name -> the one to list. Season 2's scenes were released again with chapter 8,
    # and Season 3's have a second copy with the words in the picture.
    REPEATED_MOVIES: ClassVar[dict[str, str]] = {
        "mm02010601": "mm02010801",
        "mm02010602": "mm02010802",
        "mm02010603": "mm02010803",
        "mm02010604": "mm02010804",
        "mm02010605": "mm02010805",
        "mm02020601": "mm02020801",
        "mm03010105": "mm03010101",
        "mm03010106": "mm03010102",
        "mm03010107": "mm03010103",
        "mm03010504": "mm03010501",
        "mm03010505": "mm03010503",
        "mv_prm055": "mv_prm052",
    }

    # Clips the game's announcements give no words for -> who shows a skill in them, and in which costume (found by
    # the skill names in the picture).
    CLIP_COSTUMES: ClassVar[dict[str, tuple[tuple[int, str], ...]]] = {
        "mv_prm010": ((1019, "ch019003"), (1008, "ch008002")),
        "mv_prm012": ((1012, "ch012002"),),
        "mv_prm024": ((100001, "ch001003"), (1019, "ch019013"), (1015, "ch015012")),
        "mv_prm050": ((1015, "ch015002"), (1007, "ch007002"), (1009, "ch009002")),
        "mv_prm051": ((1022, "ch022004"), (1007, "ch007010"), (1008, "ch008013")),
        "mv_prm061": ((1016, "ch016002"), (1018, "ch018002"), (1017, "ch017002")),
        "mv_prm067": ((1031, "ch031002"), (1019, "ch019007"), (1015, "ch015006")),
    }

    def pick_movie(self, base: str, files: dict) -> dict | None:
        """Prefer the cut in the languages read and heard now and fall back to the available cuts."""
        text, voice = self.language("text"), self.language("voice")
        cuts = (f"_{voice}voice_{text}text",)
        if text == "ja":
            cuts += ("_ja", "", "_javoice_entext", "_javoice_kotext")
        elif text == "ko":
            cuts += ("_ko", "_envoice_kotext", "_javoice_kotext")
        cuts += self.MOVIE_CUTS
        for name in (base, *(again for again, first in self.REPEATED_MOVIES.items() if first == base)):
            for cut in cuts:
                if name + cut in files:
                    return files[name + cut]
        return None

    @staticmethod
    def movie_base(name: str) -> str:
        """mm01010801_envoice_entext -> mm01010801; the doubled mmmm02010101 is mm02010101."""
        name = re.sub(r"_(?:(?:en|ja|ko)voice_(?:en|ja|ko)text|en|ja|ko)$", "", name)
        return re.sub(r"^mmmm", "mm", name)

    @memo(version=localized_index_version)
    def movies(self) -> list[dict]:
        """Group movies into the Library's seasons, title screen, announcement clips and the app's own videos.

        Each season's Library cutscenes and story scenes come first, then the title-screen movies, then the
        clips the game's announcements played (summons, new areas, anniversaries) by year, titled by their
        caption, and the videos inside the app. Each movie once, in the game's language.
        """
        files = {}
        for name, f in self.movie_files().items():
            files[name] = f
            base = self.movie_base(name)
            if base != name and name.startswith("mmmm"):  # keep the doubled name findable under its real one
                files.setdefault("mm" + name[4:], f)
        names = {self.movie_base(n) for n in files}
        bases = sorted({self.REPEATED_MOVIES.get(n, n) for n in names})

        def entry(file, title, **more):
            return {"title": title, "file": file["file"], "size": file["size"], "subtitles": self.movie_subtitles(file["name"]), **more}

        season_groups = {}
        season_names = self.texts("quest.main.season_title.")
        movie_titles = self.texts("movie.title.name.")
        chapter_numbers = self.texts("quest.main.chapter_number.")

        def season_group(season):
            if season not in season_groups:
                title = self.season_title(season, season_names)
                season_groups[season] = {"name": season_named(season, title), "items": []}
            return season_groups[season]

        def story_place(base):
            """A story movie's season, chapter name and part; None for any other movie."""
            m = re.fullmatch(r"mm(\d\d)(\d\d)(\d\d)(\d\d)", base)
            if not m:
                return None
            season, route, order, part = (int(x) for x in m.groups())
            chapter = chapter_numbers.get(f"quest.main.chapter_number.{season}.{route}.{order}") or t("archive.story.chapter", n=order)
            return season, chapter, part

        assets = {m["MovieId"]: m["AssetId"] for m in self.master("m_movie")}
        used = set()
        # The Library's cutscenes: categories 1-3 are the seasons ("2020", "2021", and an unnamed 2022);
        # 101 is the title-screen movies.
        title_screen = {"name": t("archive.movies.title_screen"), "items": []}
        for row in sorted(self.master("m_library_movie"), key=lambda r: (r["LibraryMovieCategoryId"], r["SortOrder"])):
            asset = assets.get(row["MovieId"], row["MovieId"])
            base = f"mv{asset}" if asset >= 100 else self.LIBRARY_MOVIES.get(asset, "")
            file = self.pick_movie(base, files) if base else None
            if not file:
                continue
            used.add(base)
            category = row["LibraryMovieCategoryId"]
            title = movie_titles.get(f"movie.title.name.{row['TitleLibraryTextId']}") or (
                t("archive.movies.untitled_title_screen") if category >= 100 else base
            )
            item = entry(file, title, poster=f"movie{row['LibraryMovieId']:03d}")
            if place := story_place(base):
                item["when"] = place[1]
            (title_screen if category >= 100 else season_group(category))["items"].append(item)
        for base in bases:  # title-screen movies the Library does not list (mv103)
            if re.fullmatch(r"mv1\d\d", base) and base not in used and (file := self.pick_movie(base, files)):
                used.add(base)
                title = movie_titles.get(f"movie.title.name.{100000 + int(base[2:]) - 100}") or base
                title_screen["items"].append(entry(file, title))
        title_screen["items"].sort(key=lambda m: m["file"])
        # The story scenes the Library does not list, named by the chapter.
        for base in bases:
            place = story_place(base)
            if not place or base in used or not (file := self.pick_movie(base, files)):
                continue
            used.add(base)
            season, chapter, part = place
            season_group(season)["items"].append(entry(file, t("archive.movies.part", chapter=chapter, n=part)))
        groups = [season_groups[s] for s in sorted(season_groups)] + ([title_screen] if title_screen["items"] else [])
        # Announcements: the clip, its caption, and when it ran.
        captions = {r["DokanTextId"]: r["Text"] for r in self.master("m_dokan_text")}
        starts = {r["DokanContentGroupId"]: r["StartDatetime"] for r in self.master("m_dokan")}
        rows = {}
        for r in sorted(self.master("m_dokan_content_group"), key=lambda r: (r["DokanContentGroupId"], r["ContentIndex"])):
            rows.setdefault(r["DokanContentGroupId"], []).append(r)
        seen = Counter(plain(captions.get(r["DokanTextId"], "")) for group in rows.values() for r in group)
        characters = self.texts("character.name.")
        costumes = self.texts("costume.name.")
        named = {v for v in characters.values() if v and len(v) > 2}

        def caption(own, lines):
            # The most telling line: one naming a character ("a new costume for Dimos"), else one this pop-up
            # alone has, else the clip's own; the game reuses lines like "Summons have started" everywhere.
            candidates = [own] + [line for line in lines if line != own]
            candidates = [line for line in candidates if line not in ("", "-")]
            return max(candidates, key=lambda line: (any(n in line for n in named), seen[line] == 1), default="")

        def clip(base):
            """A clip without a caption: its characters, and their costumes."""
            cast = [
                (characters.get(f"character.name.{who}"), costumes.get("costume.name." + asset))
                for who, asset in self.CLIP_COSTUMES.get(base, ())
            ]
            return tuple(" · ".join(filter(None, words)) for words in zip(*cast, strict=True)) or ("", "")

        announced = {}
        for group, contents in sorted(rows.items(), key=lambda g: starts.get(g[0], 0)):
            lines = [plain(captions.get(r["DokanTextId"], "")) for r in contents]
            for r in contents:
                base = f"mv_prm{r['MovieId']:03d}"
                base = self.REPEATED_MOVIES.get(base, base)
                if not r["MovieId"] or base in used or base in announced or not (file := self.pick_movie(base, files)):
                    continue
                title = caption(plain(captions.get(r["DokanTextId"], "")), lines)
                start = starts.get(group, 0)
                year = time.gmtime(start / 1000).tm_year if start else 0
                first = re.match(r"(.+?[.!?])\s", title + " ")  # its first sentence carries it
                announced[base] = entry(
                    file,
                    plain(first.group(1) if first and len(first.group(1)) > 15 else title, 90) or clip(base)[0],
                    when=said(month_short(start)) if start and year < 2090 else clip(base)[1],
                    year=year if year < 2090 else 0,
                )
        by_year, others = {}, []
        for base, item in announced.items():
            if item["year"] and item["title"]:
                by_year.setdefault(item["year"], []).append(item)
            else:
                others.append((base, item))
        groups.extend({"name": t("archive.movies.announcements", year=year), "items": by_year[year]} for year in sorted(by_year))
        used.update(announced)
        others += [
            (b, entry(f, clip(b)[0], when=clip(b)[1]))
            for b in bases
            if b not in used and not b.startswith("mmmm") and (f := self.pick_movie(b, files))
        ]
        if others:  # clips no announcement dates or captions
            number = lambda base: int(re.sub(r"\D", "", base) or 0)
            groups.append(
                {
                    "name": t("archive.movies.other_clips"),
                    "items": [
                        {**item, "title": item["title"] or t("archive.movies.untitled_clip", n=number(base))}
                        for base, item in sorted(others, key=lambda o: o[0])
                    ],
                }
            )
        if inside := self.app_movies.files() if self.app_movies else {}:
            titles = {
                "picturebook_default.mp4": t("archive.movies.storybook"),
                "picturebook_student.mp4": t("archive.movies.storybook_student"),
                "winaura.mp4": t("archive.movies.victory"),
            }
            groups.append(
                {
                    "name": t("archive.movies.in_the_app"),
                    "items": [
                        {"title": titles[name], "file": name, "size": size, "subtitles": [], "shape": SHAPES[name]}
                        for name, size in inside.items()
                    ],
                }
            )
        return groups

    # ---- Search ---------------------------------------------------------------
    def search(self, query: str, limit: int = 60) -> dict:
        query = query.strip()
        if len(query) < 2:
            return {"lines": [], "records": []}
        with self.db(localized=True) as db:
            lines, records = find_rows(db, query, limit)
        return {"lines": [{**dict(r), "title": self.titled(r["title"])} for r in lines], "records": [dict(r) for r in records]}

    # ---- Characters -----------------------------------------------------------
    @memo(version=localized_index_version)
    def _playable_catalog(self):
        order = {r["CharacterId"]: r.get("SortOrder", 0) for r in self.master("m_character")}
        names = self.texts("character.name.")
        costumes = {}
        owners = {}
        with self.db() as db:
            rows = db.execute("""
                SELECT c.character, c.asset, c.rarity, c.costume, n.value AS name,
                       CASE WHEN d.key IS NULL THEN '' ELSE d.value END AS story
                FROM costume c
                LEFT JOIN text n ON n.key = 'costume.name.' || c.asset
                LEFT JOIN text d ON d.key = 'costume.description.' || c.asset
                ORDER BY c.character, c.costume
            """)
            for character_id, asset, rarity, costume_id, name, story in rows:
                outfits = costumes.setdefault(character_id, [])
                owners[asset] = character_id, len(outfits)
                outfits.append(
                    {
                        "asset": asset,
                        "costume_id": costume_id,
                        "name": name,
                        "rarity": rarity,
                        "story": story,
                        "portrait": f"ui/costume/{asset}/{asset}_portrait.assetbundle",
                    }
                )

        def own_name(character_id):
            key = f"character.name.{character_id}"
            return names.get(key) or names.get(key + ".1")

        roster = {}
        for character_id in sorted(costumes, key=lambda cid: (not own_name(cid), order.get(cid, 0), cid)):
            outfits = costumes[character_id]
            # Story-only characters take the first named costume in index order.
            name = own_name(character_id) or next(
                (c["name"] for c in outfits if c["name"] and c["name"] != "-"), t("archive.characters.unnamed")
            )
            for c in outfits:
                if not c["name"] or c["name"] == "-":
                    c["name"] = name
            roster[character_id] = {"id": character_id, "name": name, "costumes": outfits}
        return roster, owners

    def costume_index(self):
        """Iterate costume metadata without opening the full art or voice lists."""
        roster, _ = self._playable_catalog()
        for person in roster.values():
            for costume in person["costumes"]:
                yield person["name"], costume

    def characters(self) -> list[dict]:
        roster, _ = self._playable_catalog()
        return [
            {"id": c["id"], "name": c["name"], "costumes": len(c["costumes"]), "icon": c["costumes"][0]["portrait"]}
            for c in roster.values()
        ]

    @memo(version=localized_index_version)
    def _character_voices(self, character_id):
        with self.db() as db:
            rows = db.execute("SELECT kind, path FROM character_voice WHERE character=? ORDER BY seq", (character_id,)).fetchall()
        voices, counts = [], {}
        for kind, path in rows:
            counts[kind] = counts.get(kind, 0) + 1
            label = t("archive.characters.voice_numbered", kind=self.voice_kind(kind), n=counts[kind])
            voices.append({"label": label, "path": self.spoken(path)})
        return voices

    def character(self, character_id: int, *, full_art: bool = True) -> dict | None:
        roster, _ = self._playable_catalog()
        if character_id not in roster:
            return None
        return self._character_media(roster[character_id], full_art)

    def _character_media(self, entry, full_art):
        outfits = [{**c, "full": self.costume_art(c["asset"])} if full_art else c.copy() for c in entry["costumes"]]
        return {**entry, "costumes": outfits, "voices": [v.copy() for v in self._character_voices(entry["id"])]}

    @staticmethod
    def voice_kind(kind: str) -> str:
        """Out-of-game voice files carry no text; their name prefix says where the game plays them."""
        return {"pfv": t("archive.characters.profile"), "enh": t("archive.characters.upgrade"), "bkt": t("archive.characters.line")}.get(
            kind, kind
        )

    # ---- Music -------------------------------------------------------------------
    def music_section(self, section: int | None) -> str:
        """Return the display name of a music section.

        Sections follow index.MUSIC_SECTIONS: three seasons, character stories, events, side stories and battle.
        """
        if section is None:
            return t("archive.music.other")
        if section < 3:
            return season_named(section + 1, self.season_title(section + 1))
        return (
            t("archive.music.character_stories"),
            t("archive.music.events"),
            t("archive.music.side_stories"),
            t("archive.music.battle"),
        )[section - 3]

    def music(self) -> list[dict]:
        """Group the soundtrack by where each track is first heard.

        The game has no titles for tracks: each is filed under a season's chapter, a character's stories, an
        event, a side story, or battle; with the other places. A track the soundtrack albums name has that
        title and, for music from another game, that game (track_titles), in the language of the menus.
        """
        language = text_language()
        with self.db() as db:
            rows = db.execute("SELECT track, part, path FROM music ORDER BY track, part").fetchall()
            uses = db.execute("SELECT track, section, sort, place FROM music_use ORDER BY section, sort, place").fetchall()
        tracks = {}
        for r in rows:
            if r["track"] == "9999":
                continue  # 8 s of silence (3.9 KB of Vorbis) that maps play to stop the music
            tracks.setdefault(
                r["track"],
                {
                    "track": r["track"],
                    "title": track_titles.title(r["track"], language),
                    "source": track_titles.source(r["track"], language),
                    "album": track_titles.album(r["track"]),
                    "names": track_titles.names(r["track"]),
                    "parts": [],
                    "places": [],
                    "where": [],
                },
            )["parts"].append({"part": r["part"], "path": r["path"]})

        first, names = {}, {}

        def section_name(index):
            if index not in names:
                names[index] = self.music_section(index)
            return names[index]

        for r in uses:
            track, place = tracks.get(r["track"]), said(r["place"])
            if not track or place in track["places"]:
                continue
            first.setdefault(r["track"], (r["section"], r["sort"]))
            track["places"].append(place)
            # Every place, grouped by section, for the list a track opens.
            name = section_name(r["section"])
            if not track["where"] or track["where"][-1]["name"] != name:
                track["where"].append({"name": name, "places": []})
            track["where"][-1]["places"].append(place)
        sections = {}
        for track in sorted(
            tracks.values(), key=lambda x: (first.get(x["track"], (99, 0)), int(x["track"]) if x["track"].isdigit() else 0)
        ):
            name = section_name(first.get(track["track"], (None,))[0])
            sections.setdefault(name, {"name": name, "tracks": []})["tracks"].append(track)
        return list(sections.values())

    def costume_art(self, asset: str) -> str | None:
        """The costume's full art; a few costumes have only the large card."""
        for kind in ("full", "large"):
            path = f"ui/costume/{asset}/{asset}_{kind}.assetbundle"
            if (self.revision / "assetbundle" / path).is_file():
                return path
        return None

    def costume(self, asset: str, *, sibling_art: bool = True) -> dict | None:
        roster, owners = self._playable_catalog()
        if asset not in owners:
            return None
        character_id, at = owners[asset]
        found = self._character_media(roster[character_id], sibling_art)
        siblings = found["costumes"]
        if not sibling_art:
            siblings[at]["full"] = self.costume_art(asset)
        return {
            **siblings[at],
            "character": found,
            "position": at + 1,
            "count": len(siblings),
            "previous": siblings[at - 1]["asset"] if at > 0 else None,
            "next": siblings[at + 1]["asset"] if at + 1 < len(siblings) else None,
        }

    # ---- Companions ---------------------------------------------------------------
    @memo(version=localized_index_version)
    def _companion_catalog(self) -> dict[str, dict]:
        order = {r["CompanionId"]: r["SortOrder"] for r in self.master("m_catalog_companion")}
        names = self.texts("companion.name.")
        descriptions = self.texts("companion.description.")
        catalog = {}
        for row in sorted(self.master("m_companion"), key=lambda r: (order.get(r["CompanionId"], 1 << 40), r["CompanionId"])):
            asset = f"cm{row['ActorSkeletonId']:03d}{row['AssetVariationId']:03d}"
            name = names.get(f"companion.name.{asset}")
            if row["CompanionId"] in order and name and asset not in catalog:
                catalog[asset] = {"asset": asset, "name": name, "text": descriptions.get(f"companion.description.{asset}", "")}
        return catalog

    def _companion_art(self, companion: dict, *, card_only: bool = False, root=None) -> dict:
        asset = companion["asset"]

        def art(kind):
            path = f"ui/companion/{asset}/{asset}_{kind}.assetbundle"
            return self._available_art(path, root=root)

        standard = art("standard")
        if card_only:
            return {**companion, "card": standard or art("large")}
        full = art("full")
        large = art("large") if not (standard and full) else None
        return {**companion, "card": standard or large, "full": full or large}

    def companions(self, *, cards_only: bool = False) -> list[dict]:
        """The companions in catalogue order, with the art available in this revision."""
        root = catalog_root(self.art_root)
        return _media_rows(lambda c: self._companion_art(c, root=root, card_only=cards_only), self._companion_catalog().values())

    def companion(self, asset: str) -> dict | None:
        catalog = self._companion_catalog()
        if asset not in catalog:
            return None
        assets = list(catalog)
        at = assets.index(asset)
        return {
            **self._companion_art(catalog[asset]),
            "position": at + 1,
            "count": len(assets),
            "previous": assets[at - 1] if at else None,
            "next": assets[at + 1] if at + 1 < len(assets) else None,
        }

    # ---- Other models -------------------------------------------------------------
    # index.MODEL_SECTIONS, in order: the main cast, the other story characters, enemies.
    MODEL_SECTIONS = ("cast", "story", "enemies")
    MODEL_TABS: ClassVar[dict[str, tuple[str, ...]]] = {"cast": ("cast", "story"), "enemies": ("enemies",)}

    @staticmethod
    def model_section(section: str) -> str:
        """A MODEL_SECTIONS section's name, or "Unnamed"'s: the families nobody names."""
        return {
            "cast": t("archive.characters.main_cast"),
            "story": t("archive.characters.story_characters"),
            "enemies": t("archive.characters.enemies"),
            "Unnamed": t("archive.characters.unnamed"),
        }[section]

    @memo(version=_index_version)
    def _model_rows(self):
        with self.db() as db:
            return db.execute("SELECT * FROM model ORDER BY section, family, asset").fetchall()

    def model_families(self, tab: str, keep=lambda asset: True, *, selected_family: str | None = None, available=None) -> list[dict]:
        """Group a Characters tab's other models by family.

        Only models keep() allows are included; families are keyed and named like mt008: Multi-limb Type and its
        looks. Families the game never names come last, numbered, in an "Unnamed" section.
        """
        sections = {self.MODEL_SECTIONS.index(s) for s in self.MODEL_TABS[tab]}
        rows = [r for r in self._model_rows() if r["section"] in sections]
        if selected_family is not None:
            selected = [r for r in rows if r["family"] == selected_family]
            if any(not said(r["family_name"]) for r in selected):
                # Earlier unnamed families determine the number shown for this one.
                # Visibility can remove a whole family or leave it with one named look.
                stop = (selected[0]["section"], selected_family)
                preceding = {r["family"] for r in rows if (r["section"], r["family"]) < stop and not said(r["family_name"])}
                rows = [r for r in rows if r["family"] == selected_family or r["family"] in preceding]
            else:
                rows = selected
        out = []
        if available is not None:
            present = available(r["asset"] for r in rows)
            keep = present.__contains__
        for r in rows:
            if not keep(r["asset"]):
                continue
            if not out or out[-1]["family"] != r["family"]:
                out.append(
                    {
                        "family": r["family"],
                        "section": self.MODEL_SECTIONS[r["section"]],
                        "name": self.titled(r["family_name"]),
                        "models": [],
                    }
                )
            out[-1]["models"].append({"asset": r["asset"], "name": self.titled(r["name"])})
        unnamed = 0
        for family in out:
            if len(family["models"]) == 1 and family["models"][0]["name"]:
                family["name"] = family["models"][0]["name"]  # one look: its own name (Cursed God: Wind)
            if not family["name"]:
                unnamed += 1
                family["section"] = "Unnamed"
                family["name"] = t("archive.characters.enemy", n=unnamed) if tab == "enemies" else t("archive.characters.figure", n=unnamed)
            # Each look is named for itself where it can be, else numbered.
            names = [m["name"] or family["name"] for m in family["models"]]
            totals, seen = Counter(names), Counter()
            for model, name in zip(family["models"], names, strict=True):
                seen[name] += 1
                model["label"] = name if totals[name] == 1 else f"{name} · {seen[name]}"
        return [f for f in out if f["section"] != "Unnamed"] + [f for f in out if f["section"] == "Unnamed"]

    def model(self, asset: str, keep=lambda asset: True, *, available=None) -> dict | None:
        row = next((r for r in self._model_rows() if r["asset"] == asset), None)
        if not row:
            return None
        tab = next(name for name, sections in self.MODEL_TABS.items() if self.MODEL_SECTIONS[row["section"]] in sections)
        family = next(
            (f for f in self.model_families(tab, keep, selected_family=row["family"], available=available) if f["family"] == row["family"]),
            None,
        )
        model = next((m for m in family["models"] if m["asset"] == asset), None) if family else None
        return {"tab": tab, "family": family, "model": model} if model else None

    # ---- Gallery ----------------------------------------------------------------
    GALLERY_TABS = ("stills", "events", "library", "photos")

    @staticmethod
    def gallery_tabs() -> dict[str, str]:
        return {
            "stills": t("archive.gallery.stills"),
            "events": t("archive.gallery.event_scenes"),
            "library": t("archive.gallery.library_art"),
            "photos": t("archive.gallery.photos"),
        }

    @staticmethod
    def library_group(grp: str) -> str:
        """The Library art's groups, named for what they go with."""
        names = {
            "stained_glass": t("archive.gallery.stained_glass"),
            "report": t("archive.gallery.reports"),
            "cage_memory": t("archive.gallery.lost_archives"),
            "content": t("archive.story.dark_memories"),
            "limit_content": t("archive.story.recollections_of_dusk"),
            "event_quest_type_01": t("archive.story.events"),
            "event_quest_type_06": t("archive.story.character_quests"),
            "movie": t("archive.gallery.movie_covers"),
            "record": t("archive.gallery.record_covers"),
        }
        return names.get(grp) or grp.replace("_", " ").capitalize()

    def group_label(self, category: str, grp: str, event_titles: dict | None = None) -> str:
        if category == "stills":
            return t("archive.story.season", n=grp[6:]) if re.fullmatch(r"season\d+", grp) else grp
        if category == "library":
            return self.library_group(grp)
        if category == "photos":
            return t("archive.gallery.photos")
        title = self.group_title("vid", grp) if event_titles is None else self.titled(event_titles.get(grp))
        return title or t("archive.gallery.event", n=grp)

    def gallery(self, category: str) -> list[dict]:
        with self.db() as db:
            rows = db.execute(
                "SELECT grp, count(*) n, min(path) cover FROM image WHERE category=? GROUP BY grp ORDER BY grp", (category,)
            ).fetchall()
            event_titles = dict(db.execute("SELECT grp, title FROM story_group WHERE kind='vid'")) if category == "events" else None
        return [
            {"grp": r["grp"], "label": self.group_label(category, r["grp"], event_titles), "count": r["n"], "cover": r["cover"]}
            for r in rows
        ]

    def gallery_images(self, category: str, grp: str) -> list[dict]:
        """A group's pictures in order, gathered under their sections (a chapter, a part, a character)."""
        with self.db() as db:
            rows = [
                {**dict(r), "title": said(r["title"]), "section": said(r["section"])}
                for r in db.execute("SELECT * FROM image WHERE category=? AND grp=? ORDER BY sort, section, name", (category, grp))
            ]
        sections = []
        for r in rows:
            if not sections or sections[-1]["name"] != r["section"]:
                sections.append({"name": r["section"], "items": []})
            sections[-1]["items"].append(r)
        return sections

    def image(self, path: str) -> dict | None:
        with self.db() as db:
            row = db.execute("SELECT * FROM image WHERE path=?", (path,)).fetchone()
            if not row:
                return None
            names = [
                r[0]
                for r in db.execute(
                    "SELECT path FROM image WHERE category=? AND grp=? ORDER BY sort, section, name", (row["category"], row["grp"])
                )
            ]
        at = names.index(path)
        row = {**dict(row), "title": said(row["title"]), "section": said(row["section"])}
        heading = " · ".join(p for p in (row["section"], row["title"]) if p) or row["name"]
        first = max(0, min(at - 3, len(names) - 7))
        return {
            **row,
            "heading": heading,
            "label": self.group_label(row["category"], row["grp"]),
            "position": at + 1,
            "count": len(names),
            "nearby": list(enumerate(names[first : first + 7], first + 1)),
            "previous": names[at - 1] if at > 0 else None,
            "next": names[at + 1] if at + 1 < len(names) else None,
        }

    # ---- Schedule -----------------------------------------------------------------
    @memo(version=_index_version)
    def _legacy_schedule_tabs(self):
        # Split a legacy index once, keeping each tab as JSON until it is opened.
        with self.db() as db:
            return dict(db.execute("SELECT part.key, part.value FROM meta, json_each(meta.value) AS part WHERE meta.key='schedule'"))

    @memo(version=_index_version)
    def schedule(self, tab: str | None = None) -> Stored:
        """Read just the requested tab. Older indexes keep the complete Schedule in one row."""
        if tab is not None:
            stored = self.meta("schedule:" + tab)
            if stored is None:
                stored = self._legacy_schedule_tabs().get(tab)
            return Stored({tab: json.loads(stored)}) if stored is not None else self.schedule()
        with self.db() as db:
            tabs = {
                key[len("schedule:") :]: json.loads(value)
                for key, value in db.execute("SELECT key, value FROM meta WHERE key GLOB 'schedule:*' ORDER BY rowid")
            }
            if tabs:
                return Stored(tabs)
            legacy = db.execute("SELECT value FROM meta WHERE key='schedule'").fetchone()
            if legacy:
                return Stored(json.loads(legacy[0]))
        return self.compute_schedule()

    def compute_schedule(self) -> Stored:
        """Resolve titles and difficulties from the index, ignoring cached Schedule tabs."""
        with self.db() as db:
            costumes = [r[0] for r in db.execute("SELECT asset FROM costume")]
        return Stored.worked_out(
            Schedule(
                self.master,
                self.texts,
                lambda path: (self.revision / "assetbundle" / path).is_file(),
                self.weapon_names(),
                costumes,
                [c["asset"] for c in self.companions()],
            )
        )

    # ---- 3D motions -------------------------------------------------------------
    MOTION_GROUPS: ClassVar[dict[str, str]] = {"tw": "field", "bt": "battle", "pb": "story", "fc": "face"}

    @staticmethod
    @lru_cache(maxsize=256)
    def _motion_labels(family, filenames, language_version):
        # Each skeleton's looks share the same motion folder. Parse and translate
        # its file names once per listing and language, then filter by costume.
        phases = {
            "st": t("archive.characters.motion_start"),
            "lp": t("archive.characters.motion_loop"),
            "en": t("archive.characters.motion_end"),
        }
        labels = []
        for filename in filenames:
            clip = filename[: -len(".assetbundle")]
            m = re.fullmatch(rf"anim_(tw|bt|pb|fc)_{family}_(.+)", clip)
            if not m:
                continue
            parts = m.group(2).split("_")
            if parts[0] == "blend":
                continue  # An additive layer over a base motion moves no bones alone.
            costumes = tuple(w for w in parts if re.fullmatch(r"[a-z]{2}\d{6}", w))
            words = [w for w in parts if not w.isdigit() and w not in costumes and w not in phases]
            label = " ".join(words).capitalize() or m.group(2)
            numbers = [w.lstrip("0") or "0" for w in parts if w.isdigit()]
            if numbers and numbers != ["1"]:
                label += " " + ".".join(numbers)
            ending = [phases[w] for w in parts[-2:] if w in phases]
            if ending:
                label += f" ({', '.join(ending)})"
            if m.group(1) == "pb":
                label = story_label(parts, phases)
            labels.append((clip, m.group(1), label, costumes))
        return tuple(labels)

    def motions(self, asset: str) -> list[dict]:
        """Body and expression clips for a single installed look."""
        family = model_id(asset)[:5]
        root = self.revision / "assetbundle" / "3d" / "motion"
        out, own = [], set()
        for source in (family, SHARED_RIGS.get(family)):
            if not source:
                continue
            try:
                filenames = fnmatch.filter((p.name for p in (root / source / "general").iterdir()), "anim_*.assetbundle")
            except (FileNotFoundError, NotADirectoryError, PermissionError):
                continue
            filenames.sort(key=os.path.normcase)
            for clip, group, label, costumes in self._motion_labels(source, tuple(filenames), text_revision()):
                if source != family and (clip not in SHARED_CLIPS[family] or clip.replace(source, family, 1) in own):
                    continue
                if any(c != model_id(asset) for c in costumes) or not playable(asset, clip):
                    continue
                own.add(clip)
                out.append({"clip": clip, "group": self.MOTION_GROUPS[group], "label": label})
        # Names that still collide (rare spellings of one move) get a number each.
        seen = {}
        for m in out:
            key = (m["group"], m["label"])
            seen[key] = seen.get(key, 0) + 1
            if seen[key] > 1:
                m["label"] += f" · {seen[key]}"
        return sorted(out, key=lambda m: (("field", "battle", "story", "face").index(m["group"]), "_idle_" not in m["clip"], m["label"]))
