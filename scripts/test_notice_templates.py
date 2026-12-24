"""Validate base selection without carrying over unrelated run facts."""

import json
import zipfile
from pathlib import Path
from types import SimpleNamespace

import build_notice_templates as templates
import pytest

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "inputs/bunker-notices-complete-generated.zip"
EXACT_AND_CAMPAIGN = sorted({**templates.EXACT, **templates.CAMPAIGN}.items())


@pytest.fixture(scope="class")
def corpus():
    with zipfile.ZipFile(PACK) as z:
        pack = json.loads(z.read("notices.json"))
    notices = {n["id"]: n for n in pack["notices"]}
    return SimpleNamespace(pack=pack, notices=notices, entries=templates.target_records())


def adapted(corpus, g, base_id):
    entry = corpus.entries[g]
    n = corpus.notices[templates.SYNTH + g]
    mapping = {}
    return templates.adapt(n, entry, corpus.notices[base_id], mapping), mapping


@pytest.mark.skipif(not PACK.exists(), reason="Requires local notice/evidence inputs.")
class TestNoticeTemplates:
    @pytest.mark.parametrize(("g", "n"), EXACT_AND_CAMPAIGN, ids=[str(g) for g, _ in EXACT_AND_CAMPAIGN])
    def test_exact_and_campaign_matches_validate_all_seventeen(self, corpus, g, n):
        assert templates.validate_direct(g, corpus.entries[g], corpus.notices[n])

    def test_exact_and_campaign_matches_cover_seventeen_pairs(self):
        assert len(EXACT_AND_CAMPAIGN) == 17

    def test_wrong_free_campaign_is_rejected_even_when_the_format_matches(self, corpus):
        with pytest.raises(AssertionError):
            templates.validate_direct(601, corpus.entries[601], corpus.notices[903])

    def test_free_crossover_must_use_its_explicit_campaign_section(self, corpus):
        with pytest.raises(StopIteration):
            templates.validate_direct(554, corpus.entries[554], corpus.notices[1411])

    def test_date_parser_handles_year_rollover(self, corpus):
        start, end = templates.date_pairs("Dec. 31 18:00 - Jan. 15 17:59 PST", 2022)[0]
        assert "2022" in templates.common.date(start)
        assert "2023" in templates.common.date(end)

    def test_premium_ticket_payment_option_does_not_make_a_normal_banner_a_ticket_notice(self, corpus):
        r = corpus.entries[38]["record"]
        assert templates.payment(corpus.entries[38]["title"], r) == "gems"
        assert templates.family(corpus.entries[38]["title"], r) == "premium"

    def test_replicant_original_price_is_kept(self, corpus):
        n, m = adapted(corpus, 8, 1050)
        assert "200 shards" in n["body"]
        assert "reference rerun uses 150" not in n["body"]
        assert "reference rerun uses 150" in "".join(m["player_ui_removed_html"])
        assert "Duration" in n["body"]
        assert "exchange" in m["adapted_section_order"]

    def test_griff_does_not_gain_later_bloody_costume(self, corpus):
        entry = corpus.entries[10030]
        nid = entry["record"]["reference_notice_id"]
        n, _ = adapted(corpus, 10030, nid)
        assert "Bloody Captain" not in n["body"]
        assert "Estimated Period" in n["body"]
        assert "inferred" not in n["body"]

    def test_source_rewards_and_images_are_not_carried_over(self, corpus):
        entry = corpus.entries[34]
        original = corpus.notices[templates.SYNTH + 34]
        base = {
            "id": 999,
            "title": "Template source",
            "body": (
                "<section><h3>Duration</h3><p>Jan. 1 0:00 - Jan. 2 0:00 PST</p>"
                "<h3>Summons Details</h3><p>DIFFERENT REWARD x999</p>"
                '<img src="img/WRONG_ART.webp"><h3>Notes</h3></section>'
            ),
        }
        n = templates.adapt(original, entry, base, {})
        assert "DIFFERENT REWARD" not in n["body"]
        assert "WRONG_ART" not in n["body"]
        assert "Jan. 2 0:00" not in n["body"]
        assert n.get("thumb") == original.get("thumb")

    def test_event_uses_original_section_order_without_source_bonuses(self, corpus):
        n, m = adapted(corpus, 302001, 1015)
        assert "howto" in m["adapted_section_order"]
        assert "eventbox" in m["adapted_section_order"]
        assert "Blackbird Greatsword" in n["body"]
        assert "Quest Bonus: Resonant" not in n["body"]
        assert "not presented as original event facts" not in n["body"]
        assert "not presented as original event facts" in "".join(m["player_ui_removed_html"])

    def test_unknown_art_and_dates_remain_unknown(self, corpus):
        n, m = adapted(corpus, 70, 962)
        assert "2099" not in n["body"]
        assert "<img" not in n["body"]
        assert "Placeholder dates" not in n["body"]
        assert "Placeholder dates" in "".join(m["player_ui_removed_html"])

    def test_payment_conflict_still_withholds_disputed_cost(self, corpus):
        n, m = adapted(corpus, 405, 989)
        assert "disputed cost table is omitted" not in n["body"]
        assert "disputed cost table is omitted" in "".join(m["player_ui_removed_html"])
        assert "3000" not in n["body"]

    def test_default_ticket_label_uses_native_premium_ticket_not_stamina_item(self, corpus):
        n, m = adapted(corpus, 38, 1012)
        assert "Premium Summon Ticket" in n["body"]
        assert "Small Stamina Recovery" not in n["body"]
        assert m["target_data_corrections"][0]["corrected"] == "Premium Summon Ticket"

    def test_monthly_schedule_and_new_run_facts_are_not_inferred_from_base(self, corpus):
        n, _ = adapted(corpus, 124, 903)
        assert "maximum of x200" not in n["body"]
        assert "per day" not in n["body"]
        assert not n["title"].startswith("[")
