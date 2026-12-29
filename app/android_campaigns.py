"""Manual Content campaigns. Reuse the game's regional reruns, changing only their dates."""

from collections import defaultdict
from typing import NamedTuple

import msgpack
import pod_file_cache
from bunker_text import t
from patcher import patch_masterdata as pm

# (effect type, target type, target value). A group with more than one target
# or a specific quest, costume, weapon or memoir isn't a general campaign.
QUEST = {(3, 1, 0): "stamina", (1, 2, 1): "main", (1, 3, 4): "daily", (1, 3, 5): "guerrilla", (1, 3, 3): "dungeon"}
ENHANCE = {(1, 0): "costume", (2, 0): "weapon", (3, 0): "memoir"}


# Specific reruns are intentionally pinned. Other runs can cover fewer stages
# or pay for the same clear a second time. These IDs match both editions.
DARK_MEMORY = {441: 1000, 742: 2000, 770: 9000}
LIGHT = range(744, 765)
MEDALS = (*range(698, 701), *range(772, 790))
ITEM_KEYS = {**dict.fromkeys(LIGHT, "lights"), **dict.fromkeys(MEDALS, "medals"), 561: "karma", 497: "dream"}
KARMA_QUESTS = tuple((7, quest) for quest in range(330001, 330008))
# Campaign -> event chapter, or 0 for a whole quest category. The last four
# target specific stages, whose chapter is not in the target row.
MATERIALS = {107: 506, 125: 0, 215: 0, 625: 0, 658: 581, 659: 582, 660: 339, 767: 0, 381: 564, 464: 300, 496: 330, 626: 507}
SCOPES = {(2, 1): "main", **{(3, k): str(k) for k in (*range(1, 11), 12)}}
TARGETS = {11: "character", 13: "costume", 22: "element", 23: "weapon"}
EXTRAS = {(1, 2, 200, 2, 1): "count_main", (6, 2, 500, 3, 5): "count_guerrilla", (3, 4, 2000, 2, 1): "gold"}


class Run(NamedTuple):
    ident: int
    rate: int
    start: int
    end: int
    selectable: bool
    targets: tuple
    items: tuple


def _quest(ident, kind, rate, target):
    if kind == 1 and DARK_MEMORY.get(ident) == rate and all(t == 7 for t, _ in target):
        return "dark"
    if kind == 5 and rate == 1000:
        return f"items_{ident}" if ident in MATERIALS else ITEM_KEYS.get(ident)
    if len(target) != 1:
        return None
    if kind == 3 and rate == 500 and target[0] in SCOPES:
        return "stamina_" + SCOPES[target[0]]
    return QUEST.get((kind, *target[0])) or EXTRAS.get((ident, kind, rate, *target[0]))


def _runs(rows, targets, effects, cfg, items):
    groups = defaultdict(list)
    for group, _, kind, value, *_ in targets:
        groups[group].append((kind, value))
    # Collapse reruns of the exact same set, including groups with a new ID.
    signatures = {g: tuple(sorted(v)) for g, v in groups.items()}
    canonical = {signatures[g]: g for g in sorted(groups, reverse=True)}
    bonuses = {r[0]: r[1:4] for r in effects or ()}
    for row in rows:
        target = signatures.get(row[cfg["tg_col"]])
        if row[cfg["user_status_col"]] != 1 or not target:
            continue
        rewards = ()
        if effects is None:
            key = ENHANCE.get(target[0]) if len(target) == 1 else None
            scope = target[0][0]
            if scope in TARGETS and all(k == scope for k, _ in target):
                key = f"enhance_{scope}_{canonical[target]}"
            kind, rate = row[2:4]
            if kind not in (1, 2):
                continue
            # Early JP runs replace the base chance. Always select an additive rerun.
            if kind == 1:
                rate -= 200
            selectable = kind == 2
        else:
            kind, rate, group = bonuses.get(row[cfg["eff_group_col"]], (None, None, None))
            key = _quest(row[0], kind, rate, target)
            if kind == 5:
                rewards = tuple(items[group])
                if not rewards:
                    continue
                # All three Mama's Dream tickets share a name. Only 6064 pays for the 2.5-year box.
                if key == "dream" and (target != KARMA_QUESTS or rewards != ((6, 6064, 1),)):
                    continue
            selectable = True
        if key:
            start = row[cfg["start_col"]]
            # These three valid JP campaigns are parked in 2099 on Global.
            offered = selectable and (start < pm.FOREVER or key in EXTRAS.values())
            yield key, Run(row[0], rate, start, row[cfg["end_col"]], offered, target, rewards)


def _catalogue(toc, blob, *, defaults=False):
    def table(name):
        rows = pm._load_decoded_table(toc, blob, name)  # noqa: SLF001 - shared patcher decoder
        if rows is None:
            raise ValueError(t("pods.patcher.missing_table", table=name))
        return rows

    result = defaultdict(list)
    items = defaultdict(list)
    if "m_quest_campaign_target_item_group" in toc:
        for group, _, kind, ident, n in table("m_quest_campaign_target_item_group"):
            items[group].append((kind, ident, n))
    for family, cfg in pm.CAMPAIGN_CFG.items():
        name = f"m_{family}_campaign"
        targets = table(cfg["target_table"])
        effects = table(cfg["effect_table"]) if cfg["effect_table"] else None
        rows = table(name)
        if defaults:
            # Run the same deduplication as a normal build, including the
            # region's permanent campaigns and future placeholder rows.
            def baseline(data, targets=targets, effects=effects, cfg=cfg):
                pm.patch_campaign_dedup(data, targets, effects, cfg, pm.FOREVER)
                return msgpack.unpackb(data, raw=True)

            rows = pm.apply_to_table(toc, blob, {}, name, baseline)
        for key, run in _runs(rows, targets, effects, cfg, items):
            result[key].append(run)
    return dict(result)


def _original(stream):
    from android_calendar import read_master  # noqa: PLC0415 - calendar imports the patcher

    return _catalogue(*read_master(stream.name), defaults=True)


def _installed(stream):
    from android_calendar import read_master  # noqa: PLC0415 - calendar imports the patcher

    return _catalogue(*read_master(stream.name))


def _active(runs, now):
    return max((r.rate for r in runs if r.start <= now < r.end), default=0)


def _options(runs):
    return sorted({r.rate for r in runs if r.selectable and (0 < r.rate <= 2000 or r.rate == 9000)})


def _labels():
    return {
        "stamina": (t("pods.campaign.stamina"), t("pods.campaign.stamina_info"), "010301"),
        "memoir": (t("pods.campaign.memoir"), t("pods.campaign.memoir_info"), "020203"),
        "costume": (t("pods.campaign.costume"), t("pods.campaign.costume_info"), "020201"),
        "weapon": (t("pods.campaign.weapon"), t("pods.campaign.weapon_info"), "020202"),
        "main": (t("pods.campaign.main"), t("pods.campaign.main_info"), "010102"),
        "daily": (t("pods.campaign.daily"), t("pods.campaign.daily_info"), "010103"),
        "guerrilla": (t("pods.campaign.guerrilla"), t("pods.campaign.guerrilla_info"), "010103"),
        "dungeon": (t("pods.campaign.dungeon"), t("pods.campaign.dungeon_info"), "010103"),
    }


def _describe(defaults):
    import android_gift as gift  # noqa: PLC0415 - shares the item and element catalogue
    import bunker_ui  # noqa: PLC0415

    labels = _labels()
    labels.update(
        {
            "dark": (t("pods.campaign.dark"), t("pods.campaign.dark_info"), "010103"),
            "count_main": (t("pods.campaign.count_main"), t("pods.campaign.count_info"), "010102"),
            "count_guerrilla": (t("pods.campaign.count_guerrilla"), t("pods.campaign.count_info"), "010103"),
            "gold": (t("pods.campaign.gold"), t("pods.campaign.gold_info"), "010102"),
            "lights": (t("pods.campaign.lights"), t("pods.campaign.lights_info"), "010501"),
            "karma": (t("pods.campaign.karma"), t("pods.campaign.karma_info"), "010501"),
            "dream": (t("pods.campaign.dream"), t("pods.campaign.dream_info"), "010501"),
        }
    )
    scopes = {
        "main": t("pods.campaign.main_story"),
        "1": t("pods.campaign.record"),
        "2": t("pods.campaign.variation"),
        "3": t("pods.campaign.dungeons"),
        "4": t("pods.campaign.daily_quests"),
        "5": t("pods.campaign.guerrilla_quests"),
        "6": t("pods.campaign.characters"),
        "7": t("pods.campaign.dark_memory"),
        "8": t("pods.campaign.daily_challenge"),
        "9": t("pods.campaign.special"),
        "10": t("pods.campaign.tower"),
        "12": t("pods.campaign.board"),
    }
    for suffix, scope in scopes.items():
        labels["stamina_" + suffix] = (t("pods.campaign.stamina_for", scope=scope), t("pods.campaign.scoped_info"), "010301")

    catalogues = {}

    def name(family, ident):
        if family == "element":
            return t("pods.campaign.element", element=gift._element(ident))  # noqa: SLF001 - shared element names
        if family not in catalogues:
            catalogues[family] = bunker_ui.names(family)
        rec = catalogues[family].get(ident, {})
        title = rec.get("name") or f"#{ident}"
        if family == "costume" and rec.get("character_name"):
            return f"{rec['character_name']} · {title}"
        return title

    if "medals" in defaults:
        events = ", ".join(name("event", i) for i in (584, 585, 587, 588, 589))
        labels["medals"] = (t("pods.campaign.medals"), t("pods.campaign.medals_info", events=events), "010501")
    broad = {125: scopes["3"], 215: scopes["main"], 625: scopes["1"], 767: scopes["5"]}
    for ident, event in MATERIALS.items():
        key = f"items_{ident}"
        if key in defaults:
            scope = broad[ident] if not event else name("event", event)
            rewards = ", ".join(f"{n} × {gift._name(k, i)}" for k, i, n in defaults[key][0].items)  # noqa: SLF001 - shared possession names
            labels[key] = (t("pods.campaign.materials_for", scope=scope), t("pods.campaign.reward_info", items=rewards), "010501")
    for key, runs in defaults.items():
        if not key.startswith("enhance_"):
            continue
        family = TARGETS[runs[0].targets[0][0]]
        members = list(dict.fromkeys(name(family, i) for _, i in runs[0].targets))
        title = " + ".join(members[:2])
        if len(members) > 2:
            title = t("pods.campaign.more", name=title, n=len(members) - 2)
        # Several historical weapon groups have similar names.
        labels[key] = (
            f"{title} · #{runs[0].ident}",
            t("pods.campaign.target_info", members=", ".join(members)),
            "020201" if family in ("character", "costume") else "020202",
        )
    return labels


def _kind(key):
    if key.startswith("stamina"):
        return "stamina"
    if key in ENHANCE.values() or key.startswith("enhance_"):
        return "memoir" if key == "memoir" else "glorious"
    if key in ITEM_KEYS.values() or key.startswith("items_"):
        return "items"
    if key.startswith("count_"):
        return "count"
    return "gold" if key == "gold" else "drop"


def _group(key):
    if key.startswith("enhance_"):
        return TARGETS[int(key.split("_")[1])]
    if key in ENHANCE.values():
        return "general"
    if key.startswith("stamina_"):
        return "scoped"
    if _kind(key) == "items":
        return "items"
    return "quests"


def _amount(key, rate):
    if not rate:
        return t("pods.campaign.off")
    kind = _kind(key)
    if kind == "stamina":
        return t("pods.campaign.half")
    if kind == "memoir":
        return t("pods.campaign.points", n=rate // 10)
    if kind == "items":
        return t("pods.campaign.enabled")
    if kind == "count":
        return f"+{rate // 10}%"
    base = 200 if kind == "glorious" else 1000
    return f"×{1 + rate / base:g}"


def settings(origin, master, now):
    """Build both UIs from the original rates and the actual installed dates."""
    defaults = pod_file_cache.read(origin, _original)
    current = pod_file_cache.read(master, _installed)
    if not defaults or not current:
        raise ValueError(t("pods.patcher.load_original"))
    rows = []
    for key, (name, info, icon) in _describe(defaults).items():
        runs = defaults.get(key, [])
        installed = current.get(key, [])
        options = _options(runs)
        if not options or not installed:
            continue
        current_rate = _active(installed, now)
        rates = sorted({0, current_rate, *options})
        group = _group(key)
        art = []
        if group in ("character", "costume", "weapon"):
            art = [[group, i] for _, i in runs[0].targets[:3]]
        elif group == "items":
            art = [["material" if k == 5 else "consumable", i] for k, i, _ in runs[0].items[:3]]
        rows.append(
            {
                "key": key,
                "kind": _kind(key),
                "group": group,
                "art": art,
                "name": name,
                "info": info,
                "icon": icon,
                "default": _active(runs, now),
                "current": current_rate,
                "rates": rates,
                "labels": [_amount(key, rate) for rate in rates],
            }
        )
    return rows


def selection(fields, rows):
    """Require one supported rate per control. An absent field never turns a campaign off."""
    values = {f"{row['key']}={rate}": (row["key"], rate) for row in rows for rate in row["rates"]}
    selected = dict(values[field] for field in fields if field in values)
    if not rows or len(fields) != len(rows) or len(selected) != len(rows):
        raise ValueError(t("pods.campaign.invalid"))
    if selected.get("stamina") and any(v for k, v in selected.items() if k.startswith("stamina_")):
        raise ValueError(t("pods.campaign.scoped_info"))
    return {row["key"]: selected[row["key"]] for row in rows if selected[row["key"]] != row["default"]}


def patch(source, destination, origin, overrides, now, *, reset=False):
    """Reapply manual overrides to a new build, or edit the installed copy in place of rebuilding banners."""
    from android_calendar import read_master, write_master  # noqa: PLC0415 - calendar imports the patcher

    defaults = pod_file_cache.read(origin, _original)
    toc, blob = read_master(source)
    installed = _catalogue(toc, blob)
    if not defaults or not isinstance(overrides, dict) or overrides.keys() - defaults.keys():
        raise ValueError(t("pods.campaign.invalid"))
    dates = {"quest": {}, "enhance": {}}
    for key, runs in defaults.items():
        if key not in overrides and not reset:
            continue
        current = installed.get(key, [])
        # An imported master can reuse a row ID for a different set of
        # targets or rewards. Never activate a different campaign by mistake.
        if {(r.ident, r.rate, r.targets, r.items) for r in current} != {(r.ident, r.rate, r.targets, r.items) for r in runs}:
            raise ValueError(t("pods.campaign.invalid"))
        rate = overrides.get(key, _active(runs, now))
        if type(rate) is not int or rate not in [0, *_options(runs)]:
            raise ValueError(t("pods.campaign.invalid"))
        if _active(current, now) == rate and not (
            rate and key in ("medals", "lights") and any(not r.start <= now < r.end for r in current)
        ):
            continue
        updates = dates["enhance" if _kind(key) in ("glorious", "memoir") else "quest"]
        if key not in overrides:
            updates.update({r.ident: (r.start, r.end) for r in runs})
            continue
        # Expire competing runs (including JP replacement effects) so the
        # server's highest-active-rate rule cannot mask a lower selection.
        for run in current:
            if run.end > now:
                updates[run.ident] = (pm.PAST_START_MS, pm.EXPIRED_END_MS)
        if rate:
            picks = sorted(r.ident for r in runs if r.selectable and r.rate == rate)
            # One row per character or per medal stage, one rerun otherwise.
            for pick in picks if key in ("medals", "lights") else picks[:1]:
                updates[pick] = (pm.PAST_START_MS, pm.TARGET_END_MS)

    changed = {}
    for family, updates in dates.items():
        if updates:
            cfg = pm.CAMPAIGN_CFG[family]
            columns = (cfg["start_col"], cfg["end_col"])
            pm.apply_to_table(
                toc, blob, changed, f"m_{family}_campaign", lambda data, cols=columns, dates=updates: pm.set_dates(data, cols, dates)
            )
    write_master(toc, blob, changed, destination)
