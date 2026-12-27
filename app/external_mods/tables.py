"""The final layer of Bunker's reversible master-data transformation."""

import shutil
import tempfile
from collections import defaultdict
from contextvars import ContextVar
from operator import itemgetter
from pathlib import Path

import msgpack

# Reapply uses the candidate selection. Publish it only after the rebuild succeeds.
candidate = ContextVar("external_mod_patches", default=None)

# The client binary-searches these indexes. Appending an ID below the
# current maximum can make even a perfectly valid battle invisible.
_QUEST_INDEXES = {
    "m_quest": ("QuestId",),
    "m_quest_first_clear_reward_group": ("QuestFirstClearRewardGroupId", "QuestFirstClearRewardType", "SortOrder"),
    "m_quest_schedule_correspondence": ("QuestId", "QuestScheduleId"),
    "m_quest_scene": ("QuestSceneId",),
    "m_quest_scene_battle": ("QuestSceneId",),
    "m_battle_quest_scene_bgm_set_group": ("QuestSceneId",),
    "m_battle_quest_scene_bgm": ("QuestSceneId", "StartWaveNumber"),
    "m_event_quest_chapter": ("EventQuestChapterId",),
    "m_event_quest_sequence_group": ("EventQuestSequenceGroupId", "DifficultyType"),
    "m_event_quest_sequence": ("EventQuestSequenceId", "SortOrder"),
    "m_asset_background": ("AssetBackgroundId",),
    "m_battle_group": ("BattleGroupId", "WaveNumber"),
    "m_battle": ("BattleId",),
    "m_battle_rental_deck": ("BattleGroupId",),
    "m_battle_npc_deck": ("BattleNpcId", "DeckType", "BattleNpcDeckNumber"),
    "m_battle_npc_deck_character": ("BattleNpcId", "BattleNpcDeckCharacterUuid"),
    "m_battle_npc_deck_character_type": ("BattleNpcId", "BattleNpcDeckCharacterUuid"),
    "m_battle_npc_deck_character_drop_category": ("BattleNpcId", "BattleNpcDeckCharacterUuid"),
    "m_battle_npc_costume": ("BattleNpcId", "BattleNpcCostumeUuid"),
    "m_battle_npc_costume_active_skill": ("BattleNpcId", "BattleNpcCostumeUuid"),
    "m_battle_npc_weapon": ("BattleNpcId", "BattleNpcWeaponUuid"),
    "m_battle_npc_weapon_skill": ("BattleNpcId", "BattleNpcWeaponUuid", "SlotNumber"),
    "m_battle_npc_weapon_ability": ("BattleNpcId", "BattleNpcWeaponUuid", "SlotNumber"),
}


def operations(active):
    """Flatten active mods' patches into (mod ID, patch) pairs in order."""
    return [(mod["id"], patch) for mod in active for patch in mod["patches"]]


def selected():
    """Return live patch operations from the candidate selection or saved state."""
    if candidate.get() is not None:
        return candidate.get()
    from lunar_base.web import config  # noqa: PLC0415 - Lunar Base web config is generated at runtime

    from . import state  # noqa: PLC0415 - deferred to avoid circular import through external_mods package init

    return operations(state(config.DATA_DIR)["active"])


def _check(kind, value):
    if kind == "string":
        return isinstance(value, str)
    if kind == "bool":
        return type(value) is bool
    if kind == "float":
        return type(value) in (int, float) and -3.4e38 <= value <= 3.4e38
    bits = 64 if kind == "long" else 32  # int and enum columns
    return type(value) is int and -(1 << (bits - 1)) <= value < (1 << (bits - 1))


def _order_quests(rows, table, names):
    try:
        indexes = [names[k][0] for k in _QUEST_INDEXES[table]]
        quest = names["QuestId"][0] if table == "m_event_quest_sequence" else None
    except KeyError as exc:
        raise ValueError(f"Missing index column {exc.args[0]}") from exc
    key = itemgetter(*indexes)
    seen, entries = set(), set()
    for row in rows:
        if key(row) in seen:
            if len(indexes) > 1:
                raise ValueError(f"Duplicate slot in group {row[indexes[0]]}")
            raise ValueError(f"ID {key(row)} already exists")
        seen.add(key(row))
        if quest is not None:
            entry = row[indexes[0]], row[quest]
            if entry in entries:
                raise ValueError(f"Duplicate quest in sequence {entry[0]}")
            entries.add(entry)
    rows.sort(key=key)


def _edit(rows, columns, patch, table=None):
    names = {name: (i, kind) for i, kind, name in columns}

    def cells(fields, ranges=None):
        result = {}
        for key, value in fields.items():
            if key not in names:
                raise ValueError(f"Unknown column {key}")
            index, kind = names[key]
            if ranges is not None and isinstance(value, dict):
                lo, hi = value.get("min"), value.get("max")
                if kind not in ("int", "long") or any(bound is not None and not _check(kind, bound) for bound in (lo, hi)):
                    raise ValueError(f"{key} needs integer bounds matching its column")
                ranges.append((index, lo, hi))
                continue
            if not _check(kind, value):
                raise ValueError(f"{key} needs a {kind} value")
            result[index] = float(value) if kind == "float" else value
        return result

    adding = bool(patch["insert"]) or patch["clone"]
    updates = cells(patch["insert"] or patch["set"])
    # Validate changes to keys as well as inserts, without publishing a partial edit.
    indexed = table in _QUEST_INDEXES
    candidate_rows = list(rows) if indexed else rows
    if patch["insert"]:
        if set(updates) != set(range(len(names))):
            raise ValueError("An insert needs every column")
        row = [updates[i] for i in range(len(names))]
    else:
        ranges, scales = [], []
        match = cells(patch["match"], ranges)
        for name, factor in patch.get("scale", {}).items():
            if name not in names or names[name][1] not in ("int", "long"):
                raise ValueError(f"{name} needs an integer column to scale")
            index, kind = names[name]
            scales.append((index, kind, name, factor))
        matches = [
            pos
            for pos, r in enumerate(rows)
            if all(i < len(r) and r[i] == v for i, v in match.items())
            and all(i < len(r) and (lo is None or r[i] >= lo) and (hi is None or r[i] <= hi) for i, lo, hi in ranges)
        ]
        if not matches:
            raise ValueError("No rows match")
        if patch["clone"] and len(matches) != 1:
            raise ValueError("A clone needs exactly one source row")
        for pos in matches:
            row = list(rows[pos])
            for i, value in updates.items():
                if i >= len(row):
                    raise ValueError("Column missing from this edition")
                row[i] = value
            for i, kind, name, factor in scales:
                if i >= len(row) or type(row[i]) is not int:
                    raise ValueError(f"Missing integer in {name}")
                # Integer arithmetic even for 64-bit dates. Nearest ties go up.
                divisor = factor["divide"]
                bias = {"down": 0, "nearest": divisor // 2, "up": divisor - 1}[factor["rounding"]]
                result = (row[i] * factor["by"] + bias) // divisor
                if not _check(kind, result):
                    raise ValueError(f"Scaling {name} exceeds the {kind} range")
                row[i] = result
            if not adding:
                candidate_rows[pos] = row
    if adding:
        if table == "m_quest_first_clear_reward_group" and patch.get("encounter"):
            group = names["QuestFirstClearRewardGroupId"][0]
            if row[names["SortOrder"][0]] == 1 and any(r[group] == row[group] for r in rows):
                raise ValueError(f"First-clear group {row[group]} already exists")
        if not indexed and any(r and r[0] == row[0] for r in rows):
            raise ValueError(f"ID {row[0]} already exists")
        candidate_rows.append(row)
    if indexed:
        _order_quests(candidate_rows, table, names)
        rows[:] = candidate_rows


def apply(toc, blob, changed):
    """Apply selected patches to master-data tables and validate encounter references."""
    from . import effects, encounters  # noqa: PLC0415 - deferred to avoid package import-order cycle

    effects.validate_cast(toc, blob, changed)
    grouped = defaultdict(list)
    for mod, patch in selected():
        grouped[patch["table"]].append((mod, patch))
    if not grouped:
        return
    # The mod tools load this package without Bunker's patcher and table tools; only a rebuild in the app needs them.
    from patcher import patch_masterdata  # noqa: PLC0415
    from tools import dump_masterdata  # noqa: PLC0415

    schemas = dump_masterdata.load_schemas()
    for table, edits in grouped.items():
        if table not in toc or table not in schemas:
            raise ValueError(f"{edits[0][0]} needs unavailable table {table}")

        def mutate(raw, edits=edits, table=table):
            rows = msgpack.unpackb(raw, raw=False)
            for mod, patch in edits:
                try:
                    _edit(rows, schemas[table][1], patch, table)
                except ValueError as exc:
                    raise ValueError(f"{mod} / {table} · {exc}") from exc
            return msgpack.packb(rows, use_bin_type=True, use_single_float=True)

        patch_masterdata.apply_to_table(toc, blob, changed, table, mutate)
    encounters.check_references(toc, blob, changed, grouped)


def rebuild(patches, publish):
    """Use Bunker's clean copies, including calendar files. Keep rollback copies until commit."""
    import android_challenges as challenges  # noqa: PLC0415 - deferred to avoid circular import with android_challenges
    import android_patcher  # noqa: PLC0415 - deferred Android runtime dependency until rebuild
    import android_runtime  # noqa: PLC0415 - deferred Android runtime dependency until rebuild
    from lunar_base.web import config  # noqa: PLC0415 - Lunar Base web config is generated at runtime

    folder = android_patcher.folder()
    loaded, copies = challenges._loaded_files(), challenges._copies()  # noqa: SLF001 - shared internal cache helpers
    files = set(loaded) | set(copies.values())
    # Bunker omits missing originals from _copies(). Never apply a second
    # layer to an already transformed master or a calendar variant.
    missing = (challenges._state().get("copies") or {}).keys() - copies.keys()  # noqa: SLF001 - shared internal copy state
    if missing and any(android_runtime.fingerprint(path) in missing for path in loaded):
        raise ValueError("The clean master copy is missing. Restore a clean snapshot in Content first.")
    receipt = challenges.applied_challenges()
    master = config.find_master_data_bin()
    if receipt.get("master") == android_runtime.fingerprint(master) and selected() and challenges.unchallenged_master() == master:
        raise ValueError("The clean master copy is missing. Restore a clean snapshot in Content first.")
    files.update([folder / "active.json", folder / "challenges.json"])
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        backups = {}
        for i, path in enumerate(files):
            backups[path] = shutil.copyfile(path, Path(tmp) / str(i)) if path.is_file() else None
        token = candidate.set(patches)
        try:
            challenges.reapply()
            publish()
        except (Exception, SystemExit):
            for path, backup in backups.items():
                if backup:
                    pending = path.with_name(path.name + ".rollback")
                    shutil.copyfile(backup, pending)
                    pending.replace(path)
                else:
                    path.unlink(missing_ok=True)
            candidate.reset(token)
            token = None
            try:
                android_runtime.prepare_data()
            except SystemExit as exc:
                raise ValueError(str(exc)) from exc
            raise
        finally:
            if token is not None:
                candidate.reset(token)
