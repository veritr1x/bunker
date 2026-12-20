"""Check generated pages do not turn partial native data into historical claims."""

import copy
import json
from pathlib import Path

import build_remaining_summon_notices as generated
import pytest

ROOT = Path(__file__).resolve().parents[1]
PATH = ROOT / "inputs/remaining-summon-notice-evidence.json"
DATA = json.loads(PATH.read_text(encoding="utf-8")) if PATH.exists() else None
ROWS = {r["gacha_id"]: r for r in DATA["generated"]} if DATA else {}


@pytest.mark.skipif(not DATA, reason="Requires local native/history evidence, which contains game data.")
class TestGeneratedNotices:
    @pytest.mark.parametrize("gacha_id", sorted(ROWS), ids=str)
    def test_all_203_evidence_records_validate(self, gacha_id):
        generated.validate_record(ROWS[gacha_id])

    def test_evidence_has_203_records(self):
        assert len(ROWS) == 203

    def test_every_generated_page_is_explicitly_labelled(self):
        for r in ROWS.values():
            if r.get("direct_notice_id"):
                continue
            page = generated.make_notice(r, "native" if r["native_banner"] else None)
            assert not page["title"].startswith("[")
            assert "original announcement text has not been recovered" in page["body"]

    def test_historical_roster_contamination_is_rejected(self):
        r = copy.deepcopy(ROWS[10003])
        r["exchange"]["lineup"].append({"costume_id": 35011, "price": 150})
        with pytest.raises(AssertionError):
            generated.validate_record(r)

    def test_early_two_character_weekly_retains_snapshot_roster(self):
        page = generated.make_notice(ROWS[10003], "native")
        assert "Argo" in page["body"]
        assert "Noelle" in page["body"]
        assert "Fractured Traveler" in page["body"]
        assert "Bloody Weapon" not in page["body"]
        assert "options visible in that snapshot" in page["body"]

    def test_shared_automata_exchange_is_not_a_featured_volume_pool(self):
        for g in [45, 46, 150, 151, 513001]:
            text = generated.make_notice(ROWS[g], "native")["body"]
            assert "shared by several banners or volumes" in text
            assert "does not establish this banner’s featured characters" in text

    def test_original_run_dates_resolve_final_master_conflicts(self):
        for g in [10073, 10074]:
            r = ROWS[g]
            assert r["direct_notice_id"] == 906
            assert not r["date_conflict"]
            assert r["historical_schedule_match"]["end_minute"] // 60000 == (r["exchange"]["conversion"] - 172800000) // 60000
            with pytest.raises(AssertionError):
                generated.make_notice(r, "native")

    def test_wrong_conversion_cannot_be_used_for_direct_schedule_link(self):
        r = copy.deepcopy(ROWS[10073])
        r["exchange"]["conversion"] += 172800000
        r["exchange"]["medal_raw"][4] += 172800000
        with pytest.raises(AssertionError):
            generated.validate_record(r)

    def test_placeholder_dates_and_missing_images_are_not_fabricated(self):
        for g in [60, 70, 85, 160]:
            r = ROWS[g]
            page = generated.make_notice(r, "native" if r["native_banner"] else None)
            assert "2099" not in page["body"]
            assert page["publish"] == generated.LAUNCH
        for g in [70, 85, 160]:
            page = generated.make_notice(ROWS[g], None)
            assert "thumb" not in page
            assert "<img" not in page["body"]

    def test_missing_historical_snapshot_is_not_called_verified(self):
        for g in [94, 9000035]:
            text = generated.make_notice(ROWS[g], "native")["body"]
            assert "final native master" in text
            assert "period-specific availability remains unverified" in text

    def test_reconstructed_event_boxes_are_not_original_reward_claims(self):
        events = [r for r in ROWS.values() if "event" in r]
        assert len(events) == 14
        for r in events:
            text = generated.make_notice(r, "native")["body"]
            assert "Bunker’s reconstructed box rewards" in text
            assert "not presented as original event facts" in text
        assert "Advanced Handbook" in generated.make_notice(ROWS[302001], "native")["body"]
        assert "Item 311003" not in generated.make_notice(ROWS[302001], "native")["body"]

    def test_ticket_cost_uses_its_specific_native_ticket(self):
        text = generated.make_notice(ROWS[970009], "native")["body"]
        assert "Argo Guaranteed Summons Ticket" in text
        assert "Premium Summon Ticket" not in text

    def test_free_banner_conflicts_do_not_publish_gem_costs(self):
        for g in [456, 457, 554, 600, 601, 602, 603, 604, 605, 609, 610]:
            text = generated.make_notice(ROWS[g], "native")["body"]
            assert "Payment configuration needs review" in text
            assert "disputed cost table is omitted" in text
            assert "3000" not in text
            assert "Bunker summon options" not in text

    def test_paid_banner_conflict_does_not_publish_unrestricted_gem_price(self):
        text = generated.make_notice(ROWS[405], "native")["body"]
        assert "Paid gems only" in text
        assert "does not restrict all options to paid gems" in text
        assert "Bunker summon options" not in text

    def test_stale_japanese_title_uses_verified_english_native_banner(self):
        title = generated.make_notice(ROWS[580001], "native")["title"]
        assert "Mechanical Captain" in title
        assert "Hunter" not in title

    def test_free_bonus_step_in_paid_sequence_is_not_a_payment_conflict(self):
        r = ROWS[9000086]
        assert {s["cur"] for s in r["bunker_configuration"]["steps"]} == {"paid", "free"}
        assert not r["configuration_conflicts"]
        assert "Bunker summon options" in generated.make_notice(r, "native")["body"]

    def test_generated_pages_do_not_replace_prior_125_repairs(self):
        old = json.loads((ROOT / "inputs/summon-notice-repair-evidence.json").read_text(encoding="utf-8"))
        prior = {r["gacha_id"] for r in old["direct"] + old["reconstructed"]}
        assert not (prior & ROWS.keys())
        assert len(prior | ROWS.keys()) == 328
