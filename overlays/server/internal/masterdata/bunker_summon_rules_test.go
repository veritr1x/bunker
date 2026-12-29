package masterdata

import (
	"fmt"
	"sort"
	"strings"
	"testing"

	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

func basicEntry(id int32) store.GachaCatalogEntry {
	return store.GachaCatalogEntry{GachaId: id, GachaModeType: model.GachaModeBasic, GachaAutoResetType: model.GachaAutoResetNone,
		PricePhases: buildPremiumBasicPricePhases(id)}
}

func TestSummonRulePricesARegularSummon(t *testing.T) {
	rules := map[int32]summonRule{489: {Steps: []ruleStep{
		{Draws: 1, Price: 300, Cur: "gems"},
		{Draws: 10, Price: 3000, Cur: "paid", Limit: 5, Guar: "r3w"},
	}}}
	got := applySummonRules([]store.GachaCatalogEntry{basicEntry(489)}, rules)[0]
	if len(got.PricePhases) != 4 {
		t.Fatalf("phases: %+v", got.PricePhases)
	}
	one, ten, ticket, tenTicket := got.PricePhases[0], got.PricePhases[1], got.PricePhases[2], got.PricePhases[3]
	if one.PhaseId != 4891 || one.Price != 300 || one.PriceType != model.PriceTypeGem || one.DrawCount != 1 || one.FixedCount != 0 {
		t.Fatalf("single draw: %+v", one)
	}
	if ten.PhaseId != 4892 || ten.Price != 3000 || ten.PriceType != model.PriceTypePaidGem || ten.DrawCount != 10 ||
		ten.LimitExecCount != 5 || ten.FixedRarityMin != model.RaritySRare || ten.FixedCount != 1 {
		t.Fatalf("ten draws: %+v", ten)
	}
	// The premium ticket draw the game data gives a regular summon stays.
	if ticket.PhaseId != 4893 || ticket.PriceType != model.PriceTypeConsumableItem || ticket.PriceId != model.ConsumableIdPremiumTicket {
		t.Fatalf("ticket draw: %+v", ticket)
	}
	if tenTicket.PhaseId != 4894 || tenTicket.PriceId != model.ConsumableIdPremiumTicketTen || tenTicket.DrawCount != 10 || tenTicket.FixedCount != 1 {
		t.Fatalf("ten-ticket draw: %+v", tenTicket)
	}
}

func TestSummonRulePricesAStepUp(t *testing.T) {
	entry := store.GachaCatalogEntry{GachaId: 533001, GachaModeType: model.GachaModeStepup, MaxStepNumber: 5,
		PricePhases: buildStepUpPricePhases(533001, 5, nil)}
	rules := map[int32]summonRule{533001: {Steps: []ruleStep{
		{Step: 1, Draws: 10, Price: 3000, Cur: "paid", Guar: "r4w"},
		{Step: 2, Draws: 10, Price: 0, Cur: "free", Guar: "r3w"},
		{Step: 3, Draws: 10, Price: 3000, Cur: "paid", Guar: "r4c"},
	}}}
	got := applySummonRules([]store.GachaCatalogEntry{entry}, rules)[0]
	if got.MaxStepNumber != 3 || len(got.PricePhases) != 3 {
		t.Fatalf("steps: max %d, phases %+v", got.MaxStepNumber, got.PricePhases)
	}
	for i, p := range got.PricePhases {
		if p.StepNumber != int32(i+1) || p.LimitExecCount != 1 || p.PhaseId != 533001*10+int32(i+1) {
			t.Fatalf("step %d: %+v", i+1, p)
		}
	}
	if s2 := got.PricePhases[1]; s2.Price != 0 || s2.PriceType != model.PriceTypeGem {
		t.Fatalf("free step: %+v", s2)
	}
	if s1 := got.PricePhases[0]; s1.PriceType != model.PriceTypePaidGem || s1.FixedRarityMin != model.RaritySSRare || s1.FixedCount != 1 {
		t.Fatalf("step 1: %+v", s1)
	}
}

func TestSummonRuleOfTheWrongShapeIsIgnored(t *testing.T) {
	// Steps for a summon the game data has as a regular one (its step pages
	// have no art), and plain draws for a step-up: both keep their prices.
	basic := basicEntry(10)
	step := store.GachaCatalogEntry{GachaId: 11, GachaModeType: model.GachaModeStepup, MaxStepNumber: 5, PricePhases: buildStepUpPricePhases(11, 5, nil)}
	rules := map[int32]summonRule{
		10: {Steps: []ruleStep{{Step: 1, Draws: 10, Price: 1500, Cur: "paid"}}},
		11: {Steps: []ruleStep{{Draws: 10, Price: 3000, Cur: "gems"}}},
	}
	got := applySummonRules([]store.GachaCatalogEntry{basic, step}, rules)
	if got[0].PricePhases[1].Price != model.PremiumMultiPullPrice || got[1].MaxStepNumber != 5 || got[1].PricePhases[0].StepNumber != 1 {
		t.Fatalf("changed: %+v / %+v", got[0].PricePhases, got[1].PricePhases)
	}
}

func TestSummonRuleDailyAndGuarantees(t *testing.T) {
	rules := map[int32]summonRule{7: {Steps: []ruleStep{
		{Draws: 10, Price: 0, Cur: "free", Daily: true, Guar: "set10:feat"},
		{Draws: 10, Price: 3000, Cur: "gems", Guar: "none"},
	}}}
	got := applySummonRules([]store.GachaCatalogEntry{basicEntry(7)}, rules)[0]
	if got.GachaAutoResetType != model.GachaAutoResetDaily || got.GachaAutoResetPeriod != 1 {
		t.Fatalf("daily: %+v", got)
	}
	if p := got.PricePhases[0]; p.LimitExecCount != 1 || p.FixedRarityMin != model.RaritySSRare || p.FixedCount != 1 {
		t.Fatalf("daily free ★4: %+v", p)
	}
	if p := got.PricePhases[1]; p.FixedCount != 0 {
		t.Fatalf("nothing guaranteed: %+v", p)
	}
}

func TestEmbeddedSummonRulesAreValid(t *testing.T) {
	rules, err := loadSummonRules()
	if err != nil {
		t.Fatal(err)
	}
	if len(rules) < 150 {
		t.Fatalf("only %d summon rules", len(rules))
	}
	for id, r := range rules {
		lineup := r.Featured != nil || r.W4Ability != 0 || len(r.W4) > 0
		window := r.Start > 0 && r.End > r.Start // only its notice's window (a summon the game data prices)
		if (len(r.Steps) == 0 && !lineup && !window) || len(r.Steps) > 9 {
			t.Fatalf("summon %d: %d steps, featured %v", id, len(r.Steps), r.Featured)
		}
		stepped := len(r.Steps) > 0 && r.Steps[0].Step > 0
		for i, s := range r.Steps {
			if s.Draws <= 0 || s.Price < 0 || priceTypeOf(s.Cur) == model.PriceTypeUnknown {
				t.Fatalf("summon %d step %d: %+v", id, i, s)
			}
			if stepped && s.Step != int32(i+1) {
				t.Fatalf("summon %d: steps out of order: %+v", id, r.Steps)
			}
		}
	}
}

// The game data dates some summons by their 3-day home banner. Their notice
// window (original time) runs them as long as they ran, moved to the loop by
// the calendar; with the calendar off every summon is open anyway.
func TestNoticeWindowRunsTheSummon(t *testing.T) {
	rules := map[int32]summonRule{524: {Start: 1_000, End: 9_000}}
	entries := []store.GachaCatalogEntry{
		{GachaId: 524, StartDatetime: 1_500, EndDatetime: 3_000},
		{GachaId: 525, StartDatetime: 1_500, EndDatetime: 3_000},
	}
	got := applyNoticeWindows(append([]store.GachaCatalogEntry(nil), entries...), rules, 100, true)
	if got[0].StartDatetime != 1_100 || got[0].EndDatetime != 9_100 || got[1].StartDatetime != 1_500 || got[1].EndDatetime != 3_000 {
		t.Fatalf("calendar on: %+v", got)
	}
	got = applyNoticeWindows(append([]store.GachaCatalogEntry(nil), entries...), rules, 0, false)
	if got[0].StartDatetime != 1_500 || got[0].EndDatetime != 3_000 {
		t.Fatalf("calendar off: %+v", got[0])
	}
}

// namesAGroup: a guarantee that names a group of costumes ("set10:abyssal",
// "r4c:season1", "r4c_unowned:Saryu"), not an element or the featured ones.
func namesAGroup(guar string) bool {
	kind, group, ok := strings.Cut(guar, ":")
	if !ok || group == "feat" {
		return false
	}
	if _, element := ElementByName(strings.ToLower(group)); element {
		return false
	}
	return kind != "r4w"
}

// A guarantee of one character's costumes ("a ★★★★ Witch you have not yet
// obtained") lists them; without the list the slot gives any ★4 character.
// The Healer & Support summons' "feat4" draws from their lineup.
func TestEmbeddedSummonsNameTheirLineups(t *testing.T) {
	file, err := loadSummonRulesFile()
	if err != nil {
		t.Fatal(err)
	}
	check := func(id int32, steps []ruleStep) {
		for _, s := range steps {
			if namesAGroup(s.Guar) && len(s.Set) == 0 {
				t.Errorf("summon %d: %s without a set", id, s.Guar)
			}
		}
	}
	for id, r := range file.Rules {
		check(id, r.Steps)
	}
	for _, n := range file.New {
		check(n.Id, n.Steps)
	}
	// The Appreciation Gala: seven free summons, 40 draws each (notice 1239).
	gala := map[int32]bool{}
	for _, n := range file.New {
		if n.Notice == 1239 {
			gala[n.Id] = true
			if s := n.Steps[0]; s.Cur != "free" || s.Draws != 10 || s.Limit != 4 {
				t.Errorf("Gala summon %d: %+v", n.Id, s)
			}
			if f := file.Rules[n.Id].Featured; f == nil || !f.Only || len(f.Costumes) == 0 {
				t.Errorf("Gala summon %d has no series lineup", n.Id)
			}
		}
	}
	if len(gala) != 7 {
		t.Errorf("%d Gala summons", len(gala))
	}
	// The festivals' three volumes (notices 1602 and 1658): each with a
	// lineup of limited-time characters and the 10% ★4 rate.
	volumes := map[int32]bool{}
	for _, n := range file.New {
		volumes[n.Id] = true
	}
	for _, id := range []int32{606, 607, 608, 614, 615, 616} {
		r := file.Rules[id]
		if id != 606 && id != 614 && !volumes[id] {
			t.Errorf("festival volume %d missing", id)
		}
		if r.Featured == nil || !r.Featured.Only || len(r.Steps) == 0 || r.Steps[0].Rate != 2 {
			t.Errorf("festival summon %d: %+v", id, r)
		}
	}
	for _, id := range []int32{506, 507} {
		if f := file.Rules[id].Featured; f == nil || len(f.Costumes) == 0 || len(f.Weapons) == 0 {
			t.Errorf("Healer & Support summon %d has no lineup", id)
		}
	}
}

func featuredPool() *GachaCatalog {
	c1 := GachaPoolItem{PossessionType: int32(model.PossessionTypeCostume), PossessionId: 1001, RarityType: model.RaritySSRare, CharacterId: 1}
	c2 := GachaPoolItem{PossessionType: int32(model.PossessionTypeCostume), PossessionId: 1002, RarityType: model.RaritySSRare, CharacterId: 2}
	w1 := GachaPoolItem{PossessionType: int32(model.PossessionTypeWeapon), PossessionId: 2001, RarityType: model.RaritySSRare}
	w2 := GachaPoolItem{PossessionType: int32(model.PossessionTypeWeapon), PossessionId: 2002, RarityType: model.RaritySSRare}
	return &GachaCatalog{
		CostumeById:      map[int32]GachaPoolItem{1001: c1, 1002: c2},
		WeaponById:       map[int32]GachaPoolItem{2001: w1, 2002: w2},
		CostumeWeaponMap: map[int32]int32{1001: 2001},
		FeaturedByGacha:  map[int32]FeaturedSet{5: {Costumes: []GachaPoolItem{c2}}, 6: {Costumes: []GachaPoolItem{c2}}},
	}
}

func TestRuleFeaturedReplacesTheGameDataLineup(t *testing.T) {
	pool := featuredPool()
	pool.applyRuleFeatured(map[int32]summonRule{5: {Featured: &ruleFeatured{Costumes: []int32{1001, 9999}, Weapons: []int32{2001, 2002}}}})
	fs := pool.FeaturedByGacha[5]
	if len(fs.Costumes) != 1 || fs.Costumes[0].PossessionId != 1001 {
		t.Fatalf("costumes: %+v", fs.Costumes)
	}
	// 2001 comes with costume 1001 (BuildBannerPools adds it); listing it again would double its weight.
	if len(fs.Weapons) != 1 || fs.Weapons[0].PossessionId != 2002 {
		t.Fatalf("weapons: %+v", fs.Weapons)
	}
	if got := pool.FeaturedByGacha[6]; len(got.Costumes) != 1 || got.Costumes[0].PossessionId != 1002 {
		t.Fatalf("a summon without a rule changed: %+v", got)
	}
}

// The Appreciation Gala's free summons give ★4 characters of one costume
// series only (notice 1239); ★3 characters and weapons stay as usual.
func TestOnlyLineupIsTheBannersFourStarCharacters(t *testing.T) {
	pool := featuredPool()
	pool.applyRuleFeatured(map[int32]summonRule{7: {Featured: &ruleFeatured{Costumes: []int32{1002}, Only: true}}})
	sr := GachaPoolItem{PossessionType: int32(model.PossessionTypeCostume), PossessionId: 1003, RarityType: model.RaritySRare}
	pool.StandardCostumesByRarity = map[int32][]GachaPoolItem{model.RaritySSRare: {pool.CostumeById[1001]}, model.RaritySRare: {sr}}
	pool.StandardWeaponsByRarity = map[int32][]GachaPoolItem{model.RaritySSRare: {pool.WeaponById[2002]}}
	entries := []store.GachaCatalogEntry{{GachaId: 7}, {GachaId: 8}}
	pool.BuildBannerPools(entries)
	ApplyPanelPromotions(entries, pool)
	bp := pool.BannerPools[7]
	if c := bp.CostumesByRarity[model.RaritySSRare]; len(c) != 1 || c[0].PossessionId != 1002 {
		t.Fatalf("★4 characters: %+v", c)
	}
	if len(bp.CostumesByRarity[model.RaritySRare]) != 1 || len(bp.WeaponsByRarity[model.RaritySSRare]) != 1 {
		t.Fatalf("★3 characters or weapons changed: %+v", bp)
	}
	if c := pool.BannerPools[8].CostumesByRarity[model.RaritySSRare]; len(c) != 1 || c[0].PossessionId != 1001 {
		t.Fatalf("another summon changed: %+v", c)
	}
}

func TestRuleFeaturedWithUnknownItemsKeepsTheLineup(t *testing.T) {
	pool := featuredPool()
	pool.applyRuleFeatured(map[int32]summonRule{5: {Featured: &ruleFeatured{Costumes: []int32{9999}}}})
	if got := pool.FeaturedByGacha[5]; len(got.Costumes) != 1 || got.Costumes[0].PossessionId != 1002 {
		t.Fatalf("lineup replaced by nothing: %+v", got)
	}
}

func TestOutsideSourceLineupKeepsTheFeaturedWeapons(t *testing.T) {
	pool := featuredPool()
	w2 := pool.WeaponById[2002]
	pool.FeaturedByGacha[5] = FeaturedSet{Costumes: []GachaPoolItem{pool.CostumeById[1002]}, Weapons: []GachaPoolItem{w2}}
	// Outside sources name characters only: the weapons stay.
	pool.applyRuleFeatured(map[int32]summonRule{5: {Featured: &ruleFeatured{Costumes: []int32{1001}, Src: "web: social post"}}})
	if fs := pool.FeaturedByGacha[5]; len(fs.Costumes) != 1 || fs.Costumes[0].PossessionId != 1001 || len(fs.Weapons) != 1 || fs.Weapons[0].PossessionId != 2002 {
		t.Fatalf("outside source: %+v", fs)
	}
	// A notice lists the whole lineup: no weapons listed means none featured.
	pool.applyRuleFeatured(map[int32]summonRule{5: {Featured: &ruleFeatured{Costumes: []int32{1002}, Src: "notice 1"}}})
	if fs := pool.FeaturedByGacha[5]; len(fs.Costumes) != 1 || fs.Costumes[0].PossessionId != 1002 || len(fs.Weapons) != 0 {
		t.Fatalf("notice: %+v", fs)
	}
}

func TestSummonRuleBonusItems(t *testing.T) {
	entry := store.GachaCatalogEntry{GachaId: 527001, GachaModeType: model.GachaModeStepup, MaxStepNumber: 3, PricePhases: buildStepUpPricePhases(527001, 3, nil)}
	rules := map[int32]summonRule{527001: {Steps: []ruleStep{
		{Step: 1, Draws: 10, Price: 3000, Cur: "paid", Items: []ruleItem{{Type: 6, Id: 2003, Count: 100}, {Type: 5, Id: 200004, Count: 2180}}},
		{Step: 2, Draws: 10, Price: 3000, Cur: "paid"},
		{Step: 3, Draws: 10, Price: 3000, Cur: "paid", Items: []ruleItem{{Type: 5, Id: 311003, Count: 10}}},
	}}}
	got := applySummonRules([]store.GachaCatalogEntry{entry}, rules)[0]
	b := got.PricePhases[0].Bonuses
	if len(b) != 2 || b[0] != (store.GachaBonusEntry{PossessionType: 6, PossessionId: 2003, Count: 100}) || b[1].PossessionId != 200004 || b[1].Count != 2180 {
		t.Fatalf("step 1 bonuses: %+v", b)
	}
	if len(got.PricePhases[1].Bonuses) != 0 || len(got.PricePhases[2].Bonuses) != 1 {
		t.Fatalf("steps 2/3 bonuses: %+v / %+v", got.PricePhases[1].Bonuses, got.PricePhases[2].Bonuses)
	}
}

// A volume of a summon runs with the first (its pair) but keeps a lineup of
// its own (Story Completion Festival Vol. 2 and 3, notice 1658).
func TestAddedSummonKeepsItsOwnLineup(t *testing.T) {
	pool := featuredPool()
	file := summonRulesFile{
		Rules: map[int32]summonRule{7: {Featured: &ruleFeatured{Costumes: []int32{1001}}}},
		New:   []newSummon{{Id: 7, Pair: 5}, {Id: 8, Pair: 5}},
	}
	pool.applyRuleFeatured(file.Rules)
	pool.applyNewFeatured(file)
	if c := pool.FeaturedByGacha[7].Costumes; len(c) != 1 || c[0].PossessionId != 1001 {
		t.Fatalf("volume with its own lineup: %+v", c)
	}
	if c := pool.FeaturedByGacha[8].Costumes; len(c) != 1 || c[0].PossessionId != 1002 {
		t.Fatalf("twin without one: %+v", c)
	}
}

func TestPaidTwinsJoinTheCatalog(t *testing.T) {
	regular := basicEntry(489)
	regular.GachaMedalId, regular.MedalConsumableItemId, regular.CeilingCount, regular.SortOrder = 77, 7700, 200, 5000
	regular.StartDatetime, regular.EndDatetime = 1_680_000_000_000, 1_681_000_000_000 // the twin runs with it
	taken := basicEntry(9)
	file := summonRulesFile{New: []newSummon{
		{Id: 490, Asset: "limited_490", Pair: 489, Start: 1_680_000_000_000, End: 1_681_000_000_000, Notice: 1078,
			Steps: []ruleStep{{Draws: 10, Price: 3000, Cur: "paid", Limit: 5, Guar: "r3w"}}},
		{Id: 565001, Asset: "step_up_565001", Pair: 565, Start: 1_690_000_000_000, End: 1_691_000_000_000, Notice: 1152,
			Steps: []ruleStep{{Step: 1, Draws: 10, Price: 1500, Cur: "paid"}, {Step: 2, Draws: 10, Price: 3000, Cur: "paid", Guar: "set10:feat"}}},
		{Id: 9, Asset: "limited_9", Pair: 489, Start: 1, End: 2, Steps: []ruleStep{{Draws: 10, Price: 1, Cur: "paid"}}},
	}}
	got := addNewSummons([]store.GachaCatalogEntry{regular, taken}, file, 0)
	byId := map[int32]store.GachaCatalogEntry{}
	for _, e := range got {
		byId[e.GachaId] = e
	}
	if len(got) != 4 || byId[9].PricePhases[1].Price != model.PremiumMultiPullPrice {
		t.Fatalf("an id the game data already uses was replaced, or a twin is missing: %d entries", len(got))
	}
	twin := byId[490]
	if twin.BannerAssetName != "limited_490" || twin.StartDatetime != 1_680_000_000_000 || twin.EndDatetime != 1_681_000_000_000 ||
		twin.GachaMedalId != 77 || twin.MedalConsumableItemId != 7700 || twin.CeilingCount != 200 || twin.SortOrder != 5000 ||
		twin.InformationId != 1078 || twin.GachaModeType != model.GachaModeBasic || !twin.IsUserGachaUnlock {
		t.Fatalf("twin: %+v", twin)
	}
	if len(twin.PricePhases) != 1 || twin.PricePhases[0].PriceType != model.PriceTypePaidGem || twin.PricePhases[0].LimitExecCount != 5 {
		t.Fatalf("twin draws: %+v", twin.PricePhases)
	}
	step := byId[565001]
	if step.GachaModeType != model.GachaModeStepup || step.MaxStepNumber != 2 || step.GroupId != 565001 || len(step.PricePhases) != 2 ||
		step.PricePhases[1].StepNumber != 2 || step.GachaMedalId != 0 {
		t.Fatalf("step-up twin without a regular summon: %+v", step)
	}
	if r, ok := PhaseRuleFor(step.PricePhases[1].PhaseId); !ok || r.Guar != "set10:feat" {
		t.Fatalf("step 2 rule: %+v %v", r, ok)
	}
}

func TestPaidTwinDatesFollowTheCalendar(t *testing.T) {
	file := summonRulesFile{New: []newSummon{{Id: 490, Asset: "limited_490", Start: 1000, End: 2000, Steps: []ruleStep{{Draws: 10, Price: 3000, Cur: "paid"}}}}}
	got := addNewSummons(nil, file, 500)
	if got[0].StartDatetime != 1500 || got[0].EndDatetime != 2500 {
		t.Fatalf("dates with a calendar shift of 500: %d-%d", got[0].StartDatetime, got[0].EndDatetime)
	}
}

func TestPaidTwinsShareTheirRegularLineup(t *testing.T) {
	pool := featuredPool()
	pool.applyNewFeatured(summonRulesFile{New: []newSummon{{Id: 490, Pair: 5}, {Id: 491, Pair: 404}}})
	if got := pool.FeaturedByGacha[490]; len(got.Costumes) != 1 || got.Costumes[0].PossessionId != 1002 {
		t.Fatalf("twin lineup: %+v", got)
	}
	if _, ok := pool.FeaturedByGacha[491]; ok {
		t.Fatal("a twin without a regular summon got a lineup")
	}
}

// A twin without its own window (no notice) runs with its regular summon.
func TestPaidTwinWithoutAWindowRunsWithItsRegularSummon(t *testing.T) {
	regular := basicEntry(34)
	regular.StartDatetime, regular.EndDatetime = 5_000, 9_000 // already moved by the calendar
	file := summonRulesFile{New: []newSummon{{Id: 35, Asset: "limited_35", Pair: 34, Steps: []ruleStep{{Draws: 10, Price: 3000, Cur: "paid", Limit: 5}}}}}
	got := addNewSummons([]store.GachaCatalogEntry{regular}, file, 1_000)
	if len(got) != 2 || got[1].StartDatetime != 5_000 || got[1].EndDatetime != 9_000 {
		t.Fatalf("twin dates: %+v", got)
	}
	// Without a regular summon there is nothing to run with: not added.
	file.New[0].Pair = 99
	if got := addNewSummons([]store.GachaCatalogEntry{regular}, file, 0); len(got) != 1 {
		t.Fatalf("a twin without dates or a regular summon was added: %+v", got)
	}
}

// A summon paid with a specific ticket (★★★★ Premium Summon Ticket, 1006).
func TestTicketSummon(t *testing.T) {
	file := summonRulesFile{New: []newSummon{{Id: 970001, Asset: "confirm_ssr", Start: 1, End: 2,
		Steps: []ruleStep{{Draws: 1, Price: 1, Cur: "ticket", Ticket: 1006, Guar: "r4"}}}}}
	got := addNewSummons(nil, file, 0)
	if len(got) != 1 {
		t.Fatalf("entries: %+v", got)
	}
	// Always open, so listed after the summons of the day.
	if got[0].SortOrder != ticketSummonSortOrder {
		t.Fatalf("ticket summon sort order %d", got[0].SortOrder)
	}
	p := got[0].PricePhases[0]
	if p.PriceType != model.PriceTypeConsumableItem || p.PriceId != 1006 || p.Price != 1 || p.DrawCount != 1 ||
		p.FixedRarityMin != model.RaritySSRare || p.FixedCount != 1 {
		t.Fatalf("ticket draw: %+v", p)
	}
}

// With the calendar off every summon in the game data is open (1999-2099);
// the added summons are too, and a twin always runs with its regular summon.
func TestNewSummonsFollowTheCalendarMode(t *testing.T) {
	regular := basicEntry(489)
	regular.StartDatetime, regular.EndDatetime = 946598400000, 4102444799000
	file := summonRulesFile{New: []newSummon{
		{Id: 490, Asset: "limited_490", Pair: 489, Start: 1_680_000_000_000, End: 1_681_000_000_000, Steps: []ruleStep{{Draws: 10, Price: 3000, Cur: "paid"}}},
		{Id: 124, Asset: "limited_124", Start: 1_640_998_800_000, End: 1_641_175_199_999, Steps: []ruleStep{{Draws: 10, Price: 0, Cur: "free"}}},
	}}
	off := addNewSummonsFor([]store.GachaCatalogEntry{regular}, file, 0, false)
	if off[1].StartDatetime != regular.StartDatetime || off[1].EndDatetime != regular.EndDatetime {
		t.Fatalf("twin with the calendar off: %d-%d", off[1].StartDatetime, off[1].EndDatetime)
	}
	if off[2].StartDatetime > 1_000_000_000_000 || off[2].EndDatetime < 4_000_000_000_000 {
		t.Fatalf("summon without a regular one, calendar off: %d-%d", off[2].StartDatetime, off[2].EndDatetime)
	}
	// Calendar on: the twin still runs with its (moved) regular summon; the other keeps its window, moved.
	regular.StartDatetime, regular.EndDatetime = 1_680_100_000_000+7000, 1_681_200_000_000+7000
	on := addNewSummonsFor([]store.GachaCatalogEntry{regular}, file, 7000, true)
	if on[1].StartDatetime != regular.StartDatetime || on[2].StartDatetime != 1_640_998_800_000+7000 {
		t.Fatalf("calendar on: twin %d, other %d", on[1].StartDatetime, on[2].StartDatetime)
	}
}

// Some summons' art has no panel (appeal/) in the client: only a banner, or
// an appeal_background like the chapter summons'. The festival style then
// draws an empty panel with no summon button; they use the normal style.
func TestPlainSummonsUseTheNormalStyle(t *testing.T) {
	file := summonRulesFile{New: []newSummon{
		{Id: 970003, Asset: "confirm_60005", Plain: true, Start: 1000, End: 2000, Steps: []ruleStep{{Draws: 1, Price: 1, Cur: "ticket", Ticket: 1205, Guar: "r4:fire"}}},
		{Id: 970001, Asset: "confirm_ssr", Start: 1000, End: 2000, Steps: []ruleStep{{Draws: 1, Price: 1, Cur: "ticket", Ticket: 1006, Guar: "r4"}}},
	}}
	byId := map[int32]store.GachaCatalogEntry{}
	for _, e := range addNewSummons(nil, file, 0) {
		byId[e.GachaId] = e
	}
	if e := byId[970003]; e.BannerAssetName != "confirm_60005" || e.GachaDecorationType != model.GachaDecorationNormal {
		t.Fatalf("plain summon: %q style %d", e.BannerAssetName, e.GachaDecorationType)
	}
	if e := byId[970001]; e.GachaDecorationType != model.GachaDecorationFestival {
		t.Fatalf("summon with a panel: style %d", e.GachaDecorationType)
	}
}

// A prize box (Mama's Dream) is the client's box summon: its screen is the
// box panel with the prizes' stock.
func TestPrizeBoxIsABoxSummon(t *testing.T) {
	file := summonRulesFile{New: []newSummon{{Id: 200001, Asset: "common_200001", Plain: true, Start: 1000, End: 2000,
		Steps:  []ruleStep{{Draws: 1, Price: 1, Cur: "ticket", Ticket: 6064}},
		Prizes: []Prize{{Name: "Gems", Type: 12, Qty: 100, Stock: 5}}}}}
	got := addNewSummons(nil, file, 0)
	if len(got) != 1 || got[0].GachaModeType != model.GachaModeBox {
		t.Fatalf("prize box: %+v", got)
	}
}

// A summon missing from the game data that reran an earlier one (the last
// weekly summons, 04-30-2023) takes that summon's shards and lineup but keeps
// its own dates.
func TestLineupFromAnEarlierSummon(t *testing.T) {
	weekly := basicEntry(10094)
	weekly.GachaMedalId, weekly.MedalConsumableItemId, weekly.CeilingCount = 61, 6100, 150
	weekly.StartDatetime, weekly.EndDatetime = 1_000, 2_000
	file := summonRulesFile{New: []newSummon{{Id: 10107, Asset: "limited_10094", Lineup: 10094, Start: 5_000, End: 6_000,
		Steps: []ruleStep{{Draws: 1, Price: 300, Cur: "gems"}, {Draws: 10, Price: 3000, Cur: "gems", Guar: "r3w"}}}}}
	var rerun store.GachaCatalogEntry
	for _, e := range addNewSummons([]store.GachaCatalogEntry{weekly}, file, 0) {
		if e.GachaId == 10107 {
			rerun = e
		}
	}
	if rerun.StartDatetime != 5_000 || rerun.EndDatetime != 6_000 || rerun.GachaMedalId != 61 || rerun.MedalConsumableItemId != 6100 || rerun.CeilingCount != 150 {
		t.Fatalf("rerun: %+v", rerun)
	}
	pool := &GachaCatalog{FeaturedByGacha: map[int32]FeaturedSet{10094: {Costumes: []GachaPoolItem{{PossessionId: 34001}}}}}
	pool.applyNewFeatured(file)
	if fs := pool.FeaturedByGacha[10107]; len(fs.Costumes) != 1 || fs.Costumes[0].PossessionId != 34001 {
		t.Fatalf("rerun lineup: %+v", fs)
	}
}

// A plain summon's panel is only its promotion cards (no appeal images in
// the client): an element ticket summon shows ★4s of its element, newest
// first, without making them featured (the draw odds stay the pool's).
func TestPlainSummonPanelShowsItsElement(t *testing.T) {
	defer SetElementsForTest(nil, nil)
	SetElementsForTest(map[int32]int32{2001: 2, 2002: 5, 2003: 2}, map[int32]int32{1001: 2, 1002: 2, 1003: 5, 1009: 2})
	ss := model.RaritySSRare
	c := func(id int32) GachaPoolItem {
		return GachaPoolItem{PossessionType: int32(model.PossessionTypeCostume), PossessionId: id, RarityType: ss}
	}
	w := func(id int32) GachaPoolItem {
		return GachaPoolItem{PossessionType: int32(model.PossessionTypeWeapon), PossessionId: id, RarityType: ss}
	}
	pool := &GachaCatalog{
		// 1009 (Fire) is in the data but no summon ever featured it: not released.
		StandardCostumesByRarity: map[int32][]GachaPoolItem{ss: {c(1001), c(1002), c(1003), c(1009)}},
		StandardWeaponsByRarity:  map[int32][]GachaPoolItem{ss: {w(2001), w(2002), w(2003)}},
		FeaturedByGacha: map[int32]FeaturedSet{45: {Costumes: []GachaPoolItem{c(1001), c(1002), c(1003)},
			Weapons: []GachaPoolItem{w(2001), w(2002), w(2003)}}},
	}
	pool.CostumeWeaponMap = map[int32]int32{1001: 2001, 1002: 2003}
	file := summonRulesFile{New: []newSummon{
		{Id: 970003, Asset: "confirm_60005", Plain: true, Start: 1, End: 2, Steps: []ruleStep{{Draws: 1, Price: 1, Cur: "ticket", Ticket: 1205, Guar: "r4:fire"}}},
		{Id: 970008, Asset: "confirm_ssr_chara_fire", Plain: true, Start: 1, End: 2, Steps: []ruleStep{{Draws: 1, Price: 1, Cur: "ticket", Ticket: 1203, Guar: "r4c:fire"}}},
	}}
	entries := addNewSummons(nil, file, 0)
	ApplyPanelPromotions(entries, pool)
	ids := func(e store.GachaCatalogEntry) []int32 {
		var out []int32
		for _, p := range e.PromotionItems {
			out = append(out, p.PossessionId)
		}
		return out
	}
	byId := map[int32]store.GachaCatalogEntry{}
	for _, e := range entries {
		byId[e.GachaId] = e
	}
	if got := ids(byId[970003]); fmt.Sprint(got) != "[1002 1001 2003 2001]" {
		t.Fatalf("Fire ★4 summon cards: %v", got)
	}
	if got := ids(byId[970008]); fmt.Sprint(got) != "[1002 1001]" {
		t.Fatalf("Fire ★4 character summon cards: %v", got)
	}
	// The client draws a costume card with its weapon (the card's bonus), as
	// on the summons that have art.
	if p := byId[970003].PromotionItems[0]; !p.IsTarget || p.BonusPossessionType != int32(model.PossessionTypeWeapon) || p.BonusPossessionId != 2003 {
		t.Fatalf("costume card: %+v", p)
	}
	if _, ok := pool.FeaturedByGacha[970003]; ok {
		t.Fatal("cards made featured")
	}
}

// Mama's Dream is an event summon: the client's box screen (appeal_background
// and the stock lines) on the Event tab, which an event summon unlocks.
func TestPrizeBoxIsOnTheEventTab(t *testing.T) {
	file := summonRulesFile{New: []newSummon{{Id: 200001, Asset: "common_200001", Plain: true, Start: 1, End: 2,
		Steps:  []ruleStep{{Draws: 1, Price: 1, Cur: "ticket", Ticket: 6064}},
		Prizes: []Prize{{Name: "Gems", Type: 12, Qty: 100, Stock: 5}}}}}
	got := addNewSummons(nil, file, 0)
	if len(got) != 1 || got[0].GachaLabelType != model.GachaLabelEvent || got[0].GachaModeType != model.GachaModeBox {
		t.Fatalf("prize box: %+v", got)
	}
}

// A summon whose banner art shows its characters shows those on its panel,
// in the banner's order: the Fire ★4 banner has 31026, 31014 and 31023.
func TestPlainSummonPanelShowsItsBannerCharacters(t *testing.T) {
	defer SetElementsForTest(nil, nil)
	SetElementsForTest(nil, map[int32]int32{1001: 2, 1002: 2, 1003: 2})
	ss := model.RaritySSRare
	c := func(id int32) GachaPoolItem {
		return GachaPoolItem{PossessionType: int32(model.PossessionTypeCostume), PossessionId: id, RarityType: ss}
	}
	pool := &GachaCatalog{
		StandardCostumesByRarity: map[int32][]GachaPoolItem{ss: {c(1001)}},
		CostumesByRarity:         map[int32][]GachaPoolItem{ss: {c(1001), c(1002), c(1003)}},
		CostumeById:              map[int32]GachaPoolItem{1001: c(1001), 1002: c(1002), 1003: c(1003)},
		CostumeWeaponMap:         map[int32]int32{1003: 2003},
		FeaturedByGacha:          map[int32]FeaturedSet{},
	}
	file := summonRulesFile{New: []newSummon{{Id: 970003, Asset: "confirm_60005", Plain: true, Cards: []int32{1003, 1001, 1002}, Start: 1, End: 2,
		Steps: []ruleStep{{Draws: 1, Price: 1, Cur: "ticket", Ticket: 1205, Guar: "r4:fire"}}}}}
	entries := addNewSummons(nil, file, 0)
	ApplyPanelPromotions(entries, pool)
	var got []int32
	for _, p := range entries[0].PromotionItems {
		got = append(got, p.PossessionId)
	}
	if fmt.Sprint(got) != "[1003 1001 1002]" || entries[0].PromotionItems[0].BonusPossessionId != 2003 {
		t.Fatalf("banner characters: %v %+v", got, entries[0].PromotionItems)
	}
}

// The Mama's Dream prize boxes are on the Event tab, which shows To Quests;
// it goes to the daily quest that gave their tickets (event chapter 0 opened
// the plain Event Quests list).
func TestPrizeBoxSummonsLinkToTheirTicketQuest(t *testing.T) {
	file, err := loadSummonRulesFile()
	if err != nil {
		t.Fatal(err)
	}
	want := map[int32]int32{200001: 11, 200002: 400062, 200003: 400063}
	for _, e := range addNewSummonsFor(nil, file, 0, false) {
		if chapter, ok := want[e.GachaId]; ok {
			if e.RelatedEventQuestChapterId != chapter {
				t.Errorf("summon %d links to event chapter %d, want %d", e.GachaId, e.RelatedEventQuestChapterId, chapter)
			}
			delete(want, e.GachaId)
		}
	}
	if len(want) != 0 {
		t.Fatalf("summons not added: %v", want)
	}
}

// A rerun borrows its lineup's medal only if that medal's exchange shop is
// open for the rerun: 10107 and 10108 reran in May 2023 with medals whose
// shops ran in March, and their Exchange opened the exchange with no shop.
func TestRerunBorrowsAMedalOnlyWithItsShopOpen(t *testing.T) {
	defer func() { medalShopOpen = nil }()
	src := store.GachaCatalogEntry{GachaId: 10094, GachaMedalId: 94, MedalConsumableItemId: 8578, CeilingCount: 200}
	file := summonRulesFile{New: []newSummon{{Id: 10107, Lineup: 10094, Start: 5_000, End: 6_000,
		Steps: []ruleStep{{Cur: "gems", Draws: 1, Price: 300}}}}}
	rerun := func() store.GachaCatalogEntry {
		for _, e := range addNewSummonsFor([]store.GachaCatalogEntry{src}, file, 100, true) {
			if e.GachaId == 10107 {
				return e
			}
		}
		t.Fatal("rerun not added")
		return store.GachaCatalogEntry{}
	}
	medalShopOpen = func(item int32, start, end int64) bool { return item == 8578 && start == 5_100 && end == 6_100 }
	if e := rerun(); e.GachaMedalId != 94 || e.MedalConsumableItemId != 8578 {
		t.Fatalf("shop open: medal %d/%d", e.GachaMedalId, e.MedalConsumableItemId)
	}
	medalShopOpen = func(int32, int64, int64) bool { return false }
	if e := rerun(); e.GachaMedalId != 0 || e.MedalConsumableItemId != 0 {
		t.Fatalf("shop closed: medal %d/%d, want none", e.GachaMedalId, e.MedalConsumableItemId)
	}
}

func TestMedalShopWindowsCoverARun(t *testing.T) {
	open := medalShopOpenFrom(map[int32][][2]int64{8578: {{1_000, 2_000}, {5_000, 9_000}}})
	if !open(8578, 5_500, 8_000) || open(8578, 1_500, 5_500) || open(8579, 5_500, 8_000) {
		t.Fatal("wrong coverage")
	}
}

// A summon with no promotion cards shows the characters its appeal art shows
// (art_cards): otherwise its panel has one page, which the client's arrows
// turn onto itself and leave empty. Summons with cards keep theirs.
func TestArtCardsFillSummonsWithoutCards(t *testing.T) {
	ss := model.RaritySSRare
	c := func(id int32) GachaPoolItem {
		return GachaPoolItem{PossessionType: int32(model.PossessionTypeCostume), PossessionId: id, RarityType: ss}
	}
	pool := &GachaCatalog{
		CostumeById:      map[int32]GachaPoolItem{1001: c(1001), 1002: c(1002)},
		CostumeWeaponMap: map[int32]int32{1002: 2002},
		WeaponById:       map[int32]GachaPoolItem{3001: {PossessionType: int32(model.PossessionTypeWeapon), PossessionId: 3001, RarityType: ss}},
	}
	entries := []store.GachaCatalogEntry{
		{GachaId: 554},
		{GachaId: 557, PromotionItems: []store.GachaPromotionItem{{PossessionType: 1, PossessionId: 9}}},
		{GachaId: 600},
		{GachaId: 468},
	}
	applyArtCards(entries, map[int32][]int32{554: {1002, 1001, 7777}, 557: {1001}, 468: {3001}}, pool)
	if w := entries[3].PromotionItems; len(w) != 1 || w[0].PossessionId != 3001 || w[0].PossessionType != int32(model.PossessionTypeWeapon) {
		t.Fatalf("weapon art card: %+v", w)
	}
	var got []int32
	for _, p := range entries[0].PromotionItems {
		got = append(got, p.PossessionId)
	}
	if fmt.Sprint(got) != "[1002 1001]" || entries[0].PromotionItems[0].BonusPossessionId != 2002 || entries[0].PromotionItems[0].IsTarget {
		t.Fatalf("art cards: %v %+v", got, entries[0].PromotionItems)
	}
	if len(entries[1].PromotionItems) != 1 || entries[1].PromotionItems[0].PossessionId != 9 || len(entries[2].PromotionItems) != 0 {
		t.Fatalf("others changed: %+v %+v", entries[1].PromotionItems, entries[2].PromotionItems)
	}
}

// Notice 962 requires the Barrier skill on all four-star results.
// A character's paired weapon must also qualify. Three-star slots stay unchanged.
func TestWeaponAbilityLineup(t *testing.T) {
	ss, s := model.RaritySSRare, model.RaritySRare
	w := func(id, r int32) GachaPoolItem {
		return GachaPoolItem{PossessionType: int32(model.PossessionTypeWeapon), PossessionId: id, RarityType: r}
	}
	pool := &GachaCatalog{
		CostumeWeaponMap: map[int32]int32{98: 3, 99: 1},
		WeaponById:       map[int32]GachaPoolItem{1: w(1, ss), 2: w(2, ss), 3: w(3, ss), 4: w(4, s), 5: w(5, ss)},
		WeaponsByRarity:  map[int32][]GachaPoolItem{ss: {w(1, ss), w(2, ss), w(3, ss)}, s: {w(4, s)}}, // 5: restricted, in no pool
		BannerPools: map[int32]*BannerPool{468: {
			WeaponsByRarity:  map[int32][]GachaPoolItem{ss: {w(1, ss), w(3, ss)}, s: {w(4, s)}},
			CostumesByRarity: map[int32][]GachaPoolItem{ss: {{PossessionId: 98, RarityType: ss}, {PossessionId: 99, RarityType: ss}}},
		}},
	}
	abilities := map[int32][]int32{1: {2000003, 9150004}, 2: {2000111, 9150004}, 3: {2000111, 9150014}, 4: {9150002}, 5: {9150004}}
	pool.applyWeaponLineups(map[int32]weaponLineup{468: {Ability: 9150004}}, abilities)
	bp := pool.BannerPools[468]
	var got []int32
	for _, it := range bp.WeaponsByRarity[ss] {
		got = append(got, it.PossessionId)
	}
	sort.Slice(got, func(i, j int) bool { return got[i] < got[j] })
	if fmt.Sprint(got) != "[1 2]" || len(bp.WeaponsByRarity[s]) != 1 || len(bp.CostumesByRarity[ss]) != 1 || bp.CostumesByRarity[ss][0].PossessionId != 99 {
		t.Fatalf("lineup: %v ★3 %v ★4 chars %v", got, bp.WeaponsByRarity[s], bp.CostumesByRarity[ss])
	}
}

// A summon whose ★4 weapons are a listed selection (w4: the Healer & Support
// summons, the exchange's weapons of their elements) gives only those.
func TestListedWeaponLineup(t *testing.T) {
	ss := model.RaritySSRare
	w := func(id int32) GachaPoolItem {
		return GachaPoolItem{PossessionType: int32(model.PossessionTypeWeapon), PossessionId: id, RarityType: ss}
	}
	pool := &GachaCatalog{
		WeaponById:      map[int32]GachaPoolItem{1: w(1), 2: w(2), 3: w(3)},
		WeaponsByRarity: map[int32][]GachaPoolItem{ss: {w(1), w(2), w(3)}},
		BannerPools:     map[int32]*BannerPool{9505061: {WeaponsByRarity: map[int32][]GachaPoolItem{ss: {w(1)}}}},
	}
	pool.applyWeaponLineups(map[int32]weaponLineup{9505061: {Ids: []int32{3, 2, 404}}}, nil)
	var got []int32
	for _, it := range pool.BannerPools[9505061].WeaponsByRarity[ss] {
		got = append(got, it.PossessionId)
	}
	if fmt.Sprint(got) != "[2 3]" {
		t.Fatalf("listed lineup: %v", got)
	}
}

// An added summon's rules entry can name its notice too; an added summon's
// w4ability is ignored when the game data already has that summon.
func TestRuleNoticeOnAddedSummonAndLineupOnlyWhenAdded(t *testing.T) {
	file := summonRulesFile{
		Rules: map[int32]summonRule{970050: {Src: "x", Notice: 4242}},
		New: []newSummon{
			{Id: 970050, Asset: "limited_970050", Start: 1, End: 2, Notice: 1, Steps: []ruleStep{{Draws: 10, Price: 3000, Cur: "paid"}}},
			{Id: 71, Asset: "limited_71", Start: 1, End: 2, W4Ability: 9150004, Steps: []ruleStep{{Draws: 10, Price: 3000, Cur: "paid"}}},
		},
	}
	entries := addNewSummons([]store.GachaCatalogEntry{{GachaId: 71}}, file, 0)
	for _, e := range entries {
		if e.GachaId == 970050 && e.InformationId != 4242 {
			t.Errorf("added summon notice %d", e.InformationId)
		}
	}
	if _, ok := newWeaponLineups(file, []store.GachaCatalogEntry{{GachaId: 71}})[71]; ok {
		t.Error("w4ability applied to the game data's summon 71")
	}
}

// A later volume of a notice, or a summon that gave another's shard, gets the
// medal its art names from the summon the game data gives it to, once that
// medal's exchange is open as it starts.
func TestAddedSummonGetsTheMedalItsArtNames(t *testing.T) {
	first := basicEntry(443)
	first.GachaMedalId, first.MedalConsumableItemId, first.CeilingCount = 8138, 8138, 150
	twin := basicEntry(489)
	twin.GachaMedalId, twin.MedalConsumableItemId = 77, 7700
	file := summonRulesFile{New: []newSummon{
		{Id: 444, Asset: "limited_444", Start: 1000, End: 2000, Medal: 8138, Steps: []ruleStep{{Draws: 10, Price: 3000, Cur: "gems"}}},
		{Id: 546, Asset: "limited_546", Start: 1500, End: 2500, Medal: 8138, Steps: []ruleStep{{Draws: 10, Cur: "free", Limit: 1}}},
		{Id: 600, Asset: "limited_600", Start: 3000, End: 4000, Medal: 8138, Steps: []ruleStep{{Draws: 10, Cur: "free"}}},
		{Id: 601, Asset: "limited_601", Start: 1000, End: 2000, Medal: 9999, Steps: []ruleStep{{Draws: 10, Cur: "free"}}},
		{Id: 490, Asset: "limited_490", Pair: 489, Medal: 8138, Steps: []ruleStep{{Draws: 10, Price: 3000, Cur: "paid"}}},
		{Id: 506, Asset: "limited_506", Start: 1000, End: 2000, Medal: 8170, Steps: []ruleStep{{Draws: 10, Price: 3000, Cur: "gems"}}},
	}}
	saved, savedRows := medalShopOpen, medalRows
	t.Cleanup(func() { medalShopOpen, medalRows = saved, savedRows })
	medalShopOpen = medalShopOpenFrom(map[int32][][2]int64{8138: {{900, 2200}}, 8170: {{1000, 9000}}}) // 8138 closes before 546 ends
	// No summon in the catalog gives 8170: it comes from its own row.
	medalRows = map[int32]EntityMGachaMedal{8170: {GachaMedalId: 8170, ConsumableItemId: 8170, CeilingCount: 100}}
	byId := map[int32]store.GachaCatalogEntry{}
	for _, e := range addNewSummonsFor([]store.GachaCatalogEntry{first, twin}, file, 0, true) {
		byId[e.GachaId] = e
	}
	if e := byId[444]; e.GachaMedalId != 8138 || e.MedalConsumableItemId != 8138 || e.CeilingCount != 150 {
		t.Fatalf("Vol. 2: %+v", e)
	}
	if e := byId[546]; e.MedalConsumableItemId != 8138 {
		t.Fatalf("a run that outlasts its exchange lost the medal: %+v", e)
	}
	if e := byId[600]; e.MedalConsumableItemId != 0 {
		t.Fatalf("a summon starting after its exchange closed got the medal: %+v", e)
	}
	if e := byId[601]; e.MedalConsumableItemId != 0 {
		t.Fatalf("a medal no summon has was given: %+v", e)
	}
	if e := byId[490]; e.MedalConsumableItemId != 7700 {
		t.Fatalf("a twin's own medal was replaced: %+v", e)
	}
	if e := byId[506]; e.GachaMedalId != 8170 || e.MedalConsumableItemId != 8170 || e.CeilingCount != 100 {
		t.Fatalf("a medal only its m_gacha_medal row has: %+v", e)
	}
}

// The summons fixed from their banner art: medals the art names, and prices
// the art states (Paid Gems Only, free 10x once, free 10x every day).
func TestEmbeddedSummonsMatchTheirArt(t *testing.T) {
	file, err := loadSummonRulesFile()
	if err != nil {
		t.Fatal(err)
	}
	byId := map[int32]newSummon{}
	for _, n := range file.New {
		byId[n.Id] = n
	}
	medals := map[int32]int32{444: 8138, 445: 8138, 450: 8142, 451: 8142, 473: 8153, 474: 8153, 476: 8154,
		59: 8007, 123: 8021, 467: 8148, 471: 8151, 531001: 8087, 546: 8197,
		// Paid-only twins with notices of their own that name the shard.
		417: 8105, 424: 8109, 425: 8109, 438: 8134, 488: 8161, 534001: 8092, 551001: 8147, 557001: 8154, 558001: 8154, 560001: 8162,
		// The shard audit: the medal their notice (506, 507, their reruns, 10107, 10108) or art names.
		506: 8170, 507: 8170, 10107: 8591, 10108: 8592, 554: 8205, 523001: 8064, 563001: 8165, 900003: 8012,
		9505061: 8170, 9505062: 8170, 9505071: 8170, 9505072: 8170, 581001: 8198, 582001: 8198, 586001: 8204, 587001: 8204}
	for id, item := range medals {
		if byId[id].Medal != item {
			t.Errorf("summon %d: medal %d, want %d", id, byId[id].Medal, item)
		}
	}
	for _, id := range []int32{186, 194, 405} {
		for _, s := range byId[id].Steps {
			if s.Cur != "paid" {
				t.Errorf("summon %d (Paid Gems Only): a %s step", id, s.Cur)
			}
		}
	}
	if s := byId[554].Steps; len(s) != 1 || s[0].Cur != "free" || s[0].Draws != 10 || s[0].Limit != 1 {
		t.Errorf("summon 554 (10 free summons): %+v", s)
	}
	// "Perform a 10x summon for 2,000 gems", a bonus "five times only" (Advanced
	// Handbook) or "20 times only" (Piece: Black Pearl).
	for id, limit := range map[int32]int32{9000021: 5, 9000034: 20, 9000046: 5, 9000060: 20, 9000069: 5, 9000091: 5, 9000100: 5, 9000104: 5} {
		if s := byId[id].Steps; len(s) != 1 || s[0].Cur != "gems" || s[0].Price != 2000 || s[0].Draws != 10 || s[0].Limit != limit || len(s[0].Items) != 1 {
			t.Errorf("summon %d (10x for 2,000 gems, %d times): %+v", id, limit, s)
		}
	}
	// The element summons: "Perform a 10x summon for 1,500 paid gems".
	for _, id := range []int32{43, 52, 60, 85, 9000007} {
		if s := file.Rules[id].Steps; len(s) != 1 || s[0].Cur != "paid" || s[0].Price != 1500 || s[0].Draws != 10 {
			t.Errorf("summon %d (10x for 1,500 paid gems): %+v", id, s)
		}
	}
	if s := file.Rules[9000082].Steps; len(s) != 5 || s[0].Cur != "free" || s[0].Daily || !s[0].Total || s[0].Limit != 1 {
		t.Errorf("summon 9000082 (a 10x summon for free): %+v", s)
	}
	if s := byId[9002].Steps; len(s) != 2 || s[1].Limit != 10 || len(s[1].Items) != 1 {
		t.Errorf("summon 9002 (Advanced Handbook x2, 10 times only): %+v", s)
	}
	for _, id := range []int32{600, 601, 602, 603, 604, 605, 609, 610} {
		if s := byId[id].Steps; len(s) != 1 || s[0].Cur != "free" || !s[0].Daily || s[0].Draws != 10 {
			t.Errorf("summon %d (x10 free per day): %+v", id, s)
		}
	}
}

// A summon at its usual price is not shown as a sale: the client strikes
// through any regular price but 0.
func TestNoSaleWithoutADiscount(t *testing.T) {
	entries := []store.GachaCatalogEntry{{GachaId: 1, PricePhases: []store.GachaPricePhaseEntry{
		{Price: 300, RegularPrice: 300}, {Price: 3000, RegularPrice: 3000}, {Price: 1, RegularPrice: 1},
		{Price: 0, RegularPrice: 0}, {Price: 2000, RegularPrice: 3000}}}}
	got := withoutFalseSales(entries)[0].PricePhases
	for i, want := range []int32{0, 0, 0, 0, 3000} {
		if got[i].RegularPrice != want {
			t.Errorf("phase %d (price %d): regular price %d, want %d", i, got[i].Price, got[i].RegularPrice, want)
		}
	}
}

func TestElementalWindows(t *testing.T) {
	file, err := loadSummonRulesFile()
	if err != nil {
		t.Fatal(err)
	}
	defer SetPhaseRulesForTest(nil)
	var series []newSummon
	for _, n := range file.New {
		if n.Id >= 72 && n.Id <= 75 || n.Id >= 87 && n.Id <= 90 {
			series = append(series, n)
		}
	}
	if len(series) != 8 {
		t.Fatalf("got %d elemental banners", len(series))
	}
	file.New = series
	const offset = 86400000
	for _, replay := range []bool{true, false} {
		entries := addNewSummonsFor(nil, file, offset, replay)
		if len(entries) != 8 {
			t.Fatal("missing elemental window")
		}
		for _, e := range entries {
			start, end := int64(1634090400000), int64(1635148799000)
			if e.GachaId >= 87 {
				start, end = 1637546400000, 1638431999000
			}
			if e.PoolThrough != start {
				t.Fatal("pool cutoff shifted", e.GachaId)
			}
			if replay {
				start += offset
				end += offset
			} else {
				start, end = alwaysOpenStart, alwaysOpenEnd
			}
			if e.StartDatetime != start || e.EndDatetime != end {
				t.Fatal("incorrect Global window", e.GachaId, e.StartDatetime, e.EndDatetime)
			}
		}
	}
	file.omitGlobalOnly()
	if len(file.New) != 0 {
		t.Fatal("Global-only offer still present")
	}
}

func TestEarlyJumpstartCalendarOffset(t *testing.T) {
	file, err := loadSummonRulesFile()
	if err != nil {
		t.Fatal(err)
	}
	defer SetPhaseRulesForTest(nil)
	var early []newSummon
	for _, n := range file.New {
		if n.Id == 42 || n.Id == 411 {
			early = append(early, n)
		}
	}
	const offset = int64(159 * 7 * 86400000)
	file.New = early
	entries := addNewSummonsFor(nil, file, offset, true)
	if len(entries) != 2 {
		t.Fatal("early Jumpstart count", len(entries))
	}
	for _, e := range entries {
		want := map[int32][2]int64{42: {1627509600000, 1662688800000}, 411: {1662688800000, 1680487200000}}[e.GachaId]
		if e.PoolThrough != want[0] || e.StartDatetime != want[0]+offset || e.JumpstartUntil != want[1]+offset || e.EndDatetime != want[1]+offset+48*3600000 {
			t.Fatal("replay window", e.GachaId)
		}
	}
}

func TestFreeFestivalCalendar(t *testing.T) {
	file, err := loadSummonRulesFile()
	if err != nil {
		t.Fatal(err)
	}
	defer SetPhaseRulesForTest(nil)
	var festival []newSummon
	for _, n := range file.New {
		if n.Id == 59 || n.Id == 65 {
			festival = append(festival, n)
		}
	}
	const offset = int64(159 * 7 * 86400000)
	file.New = festival
	entries := addNewSummonsFor(nil, file, offset, true)
	if len(entries) != 2 {
		t.Fatal("missing half-year offer")
	}
	for _, e := range entries {
		if e.StartDatetime != 1629338400000+offset || e.EndDatetime != 1629597599000+offset {
			t.Fatal("replay window", e.GachaId)
		}
		if e.GachaId == 65 && e.PoolThrough != 1629338400000 {
			t.Fatal("shifted pool cutoff", e.PoolThrough)
		}
	}
	file.omitGlobalOnly()
	if _, exists := file.Rules[65]; exists || len(file.ArtCards[65]) != 0 || len(file.New) != 1 || file.New[0].Id != 59 {
		t.Fatal("festival regional selection")
	}
}

func TestCountdownCalendarWindows(t *testing.T) {
	const offset = int64(159 * 7 * 86400000)
	defer SetPhaseRulesForTest(nil)
	for _, jp := range []bool{false, true} {
		file, err := loadSummonRulesFile()
		if err != nil {
			t.Fatal(err)
		}
		var free []newSummon
		for _, n := range file.New {
			if n.Id == 162 || n.Id == 499 || n.Id == 500 {
				if jp {
					n.Start, n.End = n.JPStart, n.JPEnd
				}
				free = append(free, n)
			}
		}
		file.New = free
		rows := addNewSummonsFor(nil, file, offset, true)
		if len(rows) != 3 {
			t.Fatal(len(rows))
		}
		if rows[0].EndDatetime-rows[0].StartDatetime+1000 != 12*86400000 ||
			rows[1].EndDatetime+1000 != rows[2].StartDatetime ||
			rows[1].PoolThrough != 1683684000000 || rows[2].PoolThrough != rows[1].PoolThrough ||
			rows[2].EndDatetime-rows[1].StartDatetime+1000 != 10*86400000 ||
			rows[1].SharedDrawId != 500 || rows[2].SharedDrawId != 499 {
			t.Fatal("regional dates or shared stock", jp)
		}
	}
}
