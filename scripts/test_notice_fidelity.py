"""Cross-check reconstructed notices against captured game facts and native data."""

import json
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

import pytest
from audit_reconstructed_notice_fidelity import audit
from bs4 import BeautifulSoup
from rich_notice_content import RichNotices

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "inputs/bunker-notices-template-based.zip"


@dataclass
class FidelityArchive:
    pack: dict
    maps: list
    members: set
    runtime: list
    notices: dict

    def doc(self, g):
        return BeautifulSoup(self.notices[1500000000 + g]["body"], "html5lib")


@pytest.fixture(scope="class")
def archive():
    with zipfile.ZipFile(PACK) as z:
        pack = json.loads(z.read("notices.json"))
        maps = json.loads(z.read("templates/base-map.json"))["matches"]
        members = set(z.namelist())
        runtime = json.loads(z.read("templates/runtime-facts.json"))["entries"]
    notices = {n["id"]: n for n in pack["notices"]}
    return FidelityArchive(pack, maps, members, runtime, notices)


@pytest.mark.skipif(not PACK.is_file(), reason="Requires the locally built notice pack, which contains game data.")
class TestFidelity:
    def test_all_203_pages_have_no_unresolved_rendering_or_content_errors(self, archive):
        result = audit(archive.pack, archive.maps, archive.members)
        assert result["audited_pages"] == 203
        assert result["status_counts"] == {"pass": 202, "reviewed_payment_conflict": 1}
        assert result["reviewed_exception_ids"] == [405]

    def test_new_year_two_opportunities_keep_distinct_target_dates_and_one_use(self, archive):
        first = re.sub(r"\s+([.,])", r"\1", archive.doc(124).get_text(" ", strip=True))
        second = re.sub(r"\s+([.,])", r"\1", archive.doc(970124).get_text(" ", strip=True))
        assert "Jan 02, 2022 17:59:59 PST" in first
        assert "Jan 10, 2022 17:59:59 PST" in second
        for body in [first, second]:
            assert "free 10x summon" in body
            assert "It can be used once." in body
            assert "1 times" not in body
            assert "per day" not in body

    def test_elemental_tickets_keep_their_actual_element_and_illustrated_costumes(self, archive):
        body = archive.doc(970003).get_text(" ", strip=True)
        assert "★★★★ Fire weapon is guaranteed" in body
        assert "Characters Shown on the Banner" in body
        assert "About Summon Tickets" in body
        assert "Fire ★★★★ Guaranteed Summons Ticket" in body
        assert "Exchange Characters" not in body

    def test_sr_ticket_is_not_mislabelled_as_four_star(self, archive):
        n = archive.notices[1500970002]
        assert "★★★ Guaranteed" in n["title"]
        assert "★★★★ Guaranteed" not in n["title"]
        assert "★★★+ Premium Summon Ticket" in archive.doc(970002).get_text(" ", strip=True)

    def test_missing_art_uses_text_title_and_observed_paid_costs_without_fake_dates(self, archive):
        for g in [70, 85, 160]:
            doc = archive.doc(g)
            assert doc.select_one(".notice-title-panel")
            body = doc.get_text(" ", strip=True)
            assert "3,000 paid gems" in body
            assert "2099" not in body
        assert "★★★★ weapon is guaranteed" in archive.doc(160).get_text(" ", strip=True)

    def test_runtime_supplements_match_captured_cost_rows_and_not_sentinel_limits(self, archive):
        added = [m for m in archive.maps if m.get("fidelity", {}).get("phase_source") == "current_runtime_catalog"]
        assert len(added) >= 100
        for m in added:
            g = m["gacha_id"]
            actual = m["rich_content"]["configured_phase_facts"]
            source = archive.runtime[str(g)]["cost_rows"]
            assert len(actual) == len(source), g
            for a, s in zip(actual, source, strict=False):
                assert a["draws"] == s["draws"], g
                assert a.get("limit") != 999
                if s["price_text"].endswith("paid gems"):
                    assert a["cur"] == "paid"
                if s["price_text"] == "Free":
                    assert a["price"] == 0
        step = archive.doc(507001).get_text(" ", strip=True)
        assert "Step 5" in step
        assert "appearance-rate multiplier ×2" in step
        assert "Piece: Zenith's Brilliance" in step

    def test_complete_event_rewards_include_native_named_filler_and_target_stock(self, archive):
        body = archive.doc(302001).get_text(" ", strip=True)
        assert "View all rewards by level" in body
        assert "Small Stamina Recovery" in body
        assert "Gems" in body
        m = next(m for m in archive.maps if m["gacha_id"] == 302001)
        assert m["fidelity"]["full_box_reward_rows"] > 50

    def test_native_costume_bonus_is_restored_without_later_campaign_values(self, archive):
        m = next(m for m in archive.maps if m["gacha_id"] == 39)
        assert m["rich_content"]["native_event_costume_bonus_rows"] == [
            {"event_id": 508, "costume_id": 31005, "stat": "Attack", "percent_by_ascension": [50, 50, 50, 50, 50]}
        ]
        body = archive.doc(39).get_text(" ", strip=True)
        assert "+50%" in body
        for wrong in ["Black Pearl", "Passionflower", "Season 005", "+200%"]:
            assert wrong not in body

    def test_guarantee_count_and_element_are_not_discarded(self, archive):
        assert (
            RichNotices.guarantee({"guar": "r4c:fire", "guaranteed_count": 2}) == "At least 2 ★★★★ Fire character weapons are guaranteed."
        )

    def test_native_advertised_prices_override_generic_runtime_defaults(self, archive):
        for g in [43, 52, 60]:
            body = archive.doc(g).get_text(" ", strip=True)
            assert "1,500 paid gems" in body
            assert "3,000 paid gems" not in body
        body = archive.doc(9000034).get_text(" ", strip=True)
        for term in ["2,000 gems", "Piece: Black Pearl", "20 times"]:
            assert term in body

    def test_exchange_options_are_not_granted_as_free_summon_bonuses(self, archive):
        targets = [m for m in archive.maps if any("/limited_139/" in p for p in m.get("fidelity", {}).get("native_promotion_sources", []))]
        assert targets
        for m in targets:
            assert m["rich_content"]["configured_phase_facts"][0]["cur"] == "free"
            assert not m["rich_content"]["configured_phase_facts"][0].get("bonus_display")
            assert "Trade 50" in archive.doc(m["gacha_id"]).get_text(" ", strip=True)

    def test_native_step_rewards_round_limits_and_slots_survive(self, archive):
        body = archive.doc(507001).get_text(" ", strip=True)
        for phrase in ["Skip Ticket", "100", "Advanced Handbook", "3 times"]:
            assert phrase in body
        body = archive.doc(519001).get_text(" ", strip=True)
        assert "10th summon" in body
        assert "Topaz" in body
        assert "Tanzanite" in body

    def test_unrelated_catalog_guarantee_is_removed_from_nier_day_title(self, archive):
        n = archive.notices[1500000049]
        assert n["title"] == "NieR Day Bonus Summons"
        assert "Advanced Handbook" in archive.doc(49).get_text(" ", strip=True)
