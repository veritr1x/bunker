"""Content › Welcome Back. The web form chooses a package, never its contents."""

import json
import sqlite3
from contextlib import closing

import android_gift as gift
import android_players
from bunker_text import t
from lunar_base.web import config
from pod_database import database_uri

DAY = 86400000


def _packages():
    # Global notices 626, 763, 928, 1128, 1240 and 1287. Both editions use
    # the same possession IDs. The gift shim applies the player's item mods.
    m, c, gems = gift.MATERIAL, gift.CONSUMABLE, gift.FREE_GEM
    fund = {}
    for days, amount, rare in ((30, 3000, 0), (90, 4000, 1), (180, 5000, 2), (270, 7000, 3), (360, 10000, 3)):
        items = [(gems, 0, amount), (c, 2003, amount // 10), (c, 3001, amount // 10)]
        if rare:
            items.extend([(c, 1006, rare), (m, 312003, rare), (m, 322002, rare), (m, 311003, rare * 10)])
        items.extend((m, jewel, amount // 100) for jewel in range(321007, 321012))
        items.extend([(m, 100004, amount), (m, 200004, amount), (c, 1, amount * 1000)])
        fund[days] = items
    slabs = {
        days: [(m, 401003, 1045 * n), (m, 401002, 1690 * n), (m, 401001, 5475 * n), (c, 1, 46000 * n)]
        for days, n in zip(range(30, 181, 30), (1, 2, 3, 5, 7, 9), strict=True)
    }
    return {
        3: (t("pods.campaign.fund"), fund),
        4: (t("pods.campaign.october"), {28: [(gems, 0, 1500)]}),
        5: (t("pods.campaign.january"), {28: [(gems, 0, 1500)]}),
        6: (t("pods.campaign.may"), {30: [(gems, 0, 1500)]}),
        7: (t("pods.campaign.gala"), {280: [(gems, 0, 28000)]}),
        8: (t("pods.campaign.slabs"), slabs),
    }


def _player(now):
    user = android_players.device_player()
    if not user:
        return None
    with closing(sqlite3.connect(database_uri(config.GAME_DB_PATH, "mode=ro"), uri=True)) as db:
        profile = db.execute("SELECT name FROM user_profile WHERE user_id=?", (user,)).fetchone()
        data = db.execute("SELECT data FROM user_bunker_ext WHERE user_id=?", (user,)).fetchone()
        current = db.execute(
            "SELECT comeback_campaign_id, comeback_datetime FROM user_comeback_campaign WHERE user_id=?", (user,)
        ).fetchone()
    ext = json.loads(data[0]) if data else {}
    campaign, since = current or (0, 0)
    end = since + (14 if campaign == 1 else 7) * DAY
    active = bool(campaign and since and now < end)
    cards = ext.get("eventLoginBonuses", {})
    claims = ext.get("welcomeClaims", {})
    if cards.get("97", {}).get("CurrentStampNumber"):
        claims["7"] = 280
    return {
        "user": str(user),
        "name": profile[0] if profile and profile[0] else t("common.player_n", id=user),
        "since": since,
        "end": end if active else now + 7 * DAY,
        "active": active,
        "manual": active and campaign == 2 and ext.get("manualWelcome") == since,
        "stamps": cards.get("24", {}).get("CurrentStampNumber", 0),
        "claims": claims,
    }


def view(now):
    """Prepare the selected player’s campaign and tier previews without touching the save."""
    try:
        player = _player(now)
    except (sqlite3.Error, ValueError, TypeError, AttributeError):
        return None
    if not player:
        return None
    packages = []
    for ident, (name, tiers) in _packages().items():
        choices = []
        for days, items in tiers.items():
            choices.append(
                {
                    "value": f"{ident}-{days}",
                    "name": t("pods.campaign.days", n=days),
                    "items": [[gift._name(k, i), n] for k, i, n in items],  # noqa: SLF001 - shared possession names
                    "selected": player["claims"].get(str(ident)) == days,
                }
            )
        packages.append({"name": name, "tiers": choices, "claimed": str(ident) in player["claims"]})
    return {**player, "packages": packages}


def apply(user, since, choice, now):
    """Revalidate the selection and send one edit through the shared gift shim."""
    player = _player(now)
    if not player or player["user"] != str(user) or player["since"] != since:
        raise ValueError(t("pods.campaign.stale"))
    spec = {"action": choice, "since": since}
    grants = []
    if choice == "start":
        if player["active"]:
            raise ValueError(t("pods.campaign.stale"))
    elif choice == "stop":
        if not player["manual"]:
            raise ValueError(t("pods.campaign.stale"))
    else:
        choices = {f"{i}-{d}": (i, d, items) for i, (_, tiers) in _packages().items() for d, items in tiers.items()}
        if choice not in choices:
            raise ValueError(t("pods.campaign.invalid"))
        ident, days, items = choices[choice]
        if str(ident) in player["claims"]:
            raise ValueError(t("pods.campaign.already_sent"))
        spec.update(action="claim", campaign=ident, tier=days)
        grants = [{"possession_type": k, "possession_id": i, "count": n} for k, i, n in items]
    gift.apply_welcome(user, spec, grants)
    return t("pods.campaign.sent") if grants else t("pods.campaign.updated")
