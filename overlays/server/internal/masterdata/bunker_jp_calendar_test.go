package masterdata

import (
	"slices"
	"testing"

	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

func TestDatedJPSummonWindows(t *testing.T) {
	file, err := loadSummonRulesFile()
	if err != nil {
		t.Fatal(err)
	}
	const shift = 260 * 7 * 86400000
	start := int64(gametime.JapanLaunch) + shift
	home := func(id int32, asset string) EntityMMomBanner {
		return EntityMMomBanner{DestinationDomainType: model.MomBannerDomainGacha,
			DestinationDomainId: id, BannerAssetName: asset, StartDatetime: start, EndDatetime: start + 86400000}
	}
	rows := []EntityMMomBanner{home(194, "limited_415")}
	for id, asset := range datedJPSummons {
		rows = append(rows, home(id, asset))
	}
	invalid := home(415, "limited_415")
	invalid.EndDatetime = start
	rows = append(rows, invalid, home(415, "limited_456"))
	file.matchDatedJPSummons(rows, shift)
	seen := 0
	for _, n := range file.New {
		if _, ok := datedJPSummons[n.Id]; !ok {
			continue
		}
		seen++
		if !n.PoolAtStart || n.JPStart != gametime.JapanLaunch || n.JPEnd != n.JPStart+86400000 {
			t.Errorf("wrong historical window for %d", n.Id)
		}
		p := n.Steps[0]
		switch n.Id {
		case 194, 415, 486, 494, 534, 554:
			if !p.Total || p.Daily {
				t.Errorf("%d must retain its cap across days", n.Id)
			}
		case 576, 586, 587:
			if p.Guar != "set_unowned_equal" {
				t.Errorf("%d lost its selection rule", n.Id)
			}
		case 519001, 522001, 525001, 527001, 533001, 539001, 576001:
			if file.Rules[n.Id].Loops != 1 {
				t.Errorf("%d must stop after the last step", n.Id)
			}
		case 514001:
			if file.Rules[n.Id].Loops != 4 {
				t.Error("Arena must stop after four cycles")
			}
		case 534001:
			if file.Rules[n.Id].Loops != 0 {
				t.Error("534001 must allow another cycle")
			}
		case 595, 596:
			if p.Guar != "set10" || len(p.Set) != map[int32]int{595: 2, 596: 3}[n.Id] {
				t.Errorf("%d lost its guaranteed tenth-slot selection", n.Id)
			}
		default:
			if !n.japanDaily || !p.Daily {
				t.Errorf("%d must follow the Japanese reset", n.Id)
			}
		}
	}
	if seen != 31 {
		t.Fatalf("matched %d offers", seen)
	}
}

func TestJPPreAnniversarySummon(t *testing.T) {
	file, err := loadSummonRulesFile()
	if err != nil {
		t.Fatal(err)
	}
	const shift = 260 * 7 * 86400000
	const start, end = 1659578400000, 1660096799000
	home := EntityMMomBanner{DestinationDomainType: model.MomBannerDomainGacha,
		DestinationDomainId: 194, BannerAssetName: "limited_194", StartDatetime: start + shift, EndDatetime: end + shift}
	file.matchDatedJPSummons([]EntityMMomBanner{home}, shift)
	for _, n := range file.New {
		if n.Id != 194 {
			continue
		}
		if n.JPStart != start || n.JPEnd != end || n.PoolThrough != 1655737199999 || len(n.Steps) != 1 {
			t.Fatal("wrong pre-anniversary window, pool cutoff or number of prices")
		}
		s := n.Steps[0]
		if s.Cur != "paid" || s.Price != 3000 || s.Draws != 10 || s.Limit != 10 || !s.Total || s.Daily ||
			n.japanDaily || s.Rate != 2 || s.Guar != "r3w" {
			t.Fatalf("wrong pre-anniversary terms: %+v", s)
		}
		featured := file.Rules[194].Featured
		if featured == nil || featured.Only || featured.None || len(featured.Weapons) != 0 ||
			!slices.Equal(featured.Costumes, []int32{31008, 31010, 31014, 31015, 32008, 32012, 32014}) {
			t.Fatalf("unexpected pickup list: %+v", featured)
		}
		want := map[int32]int32{401001: 300, 401002: 200, 401003: 20, 402001: 300, 402002: 200, 402003: 20, 311003: 2}
		for _, item := range s.Items {
			if item.Type != int32(model.PossessionTypeMaterial) || item.Count <= 0 || want[item.Id] != item.Count {
				t.Fatalf("unexpected pre-anniversary bonus: %+v", item)
			}
			delete(want, item.Id)
		}
		if len(want) != 0 {
			t.Fatalf("missing bonuses: %v", want)
		}
		return
	}
	t.Fatal("missing pre-anniversary summon")
}

func TestSpecialJPSummonRules(t *testing.T) {
	file, err := loadSummonRulesFile()
	if err != nil {
		t.Fatal(err)
	}
	const shift = 260 * 7 * 86400000
	const start = 1690815600000
	var homes []EntityMMomBanner
	for id, asset := range datedJPSummons {
		homes = append(homes, EntityMMomBanner{DestinationDomainType: model.MomBannerDomainGacha,
			DestinationDomainId: id, BannerAssetName: asset, StartDatetime: start + shift, EndDatetime: 1691074799000 + shift})
	}
	file.matchDatedJPSummons(homes, shift)
	seen := 0
	for _, n := range file.New {
		switch n.Id {
		case 534, 554, 514001, 519001, 525001:
		default:
			continue
		}
		seen++
		if n.JPStart != start || !n.PoolAtStart {
			t.Errorf("bad window for %d", n.Id)
		}
		r := file.Rules[n.Id]
		p := n.Steps[0]
		last := n.Steps[len(n.Steps)-1]
		switch n.Id {
		case 534:
			if n.JPEnd != 1694397599000 || p.Cur != "paid" || p.Price != 500 || p.Limit != 1 || !p.Total || len(p.Set) != 63 {
				t.Error("newcomer guarantee, limit or draw dates changed")
			}
		case 554:
			if n.Lineup != 566 || n.Medal != 8205 || p.Draws != 10 || p.Price != 0 || !p.Total || p.Limit != 1 {
				t.Error("free DQX ten must use the shared exchange once")
			}
		case 514001:
			if r.Loops != 4 || len(n.Steps) != 4 || !last.costumesOnlyFour || p.costumesOnlyFour ||
				len(r.Featured.Costumes) != 6 || len(r.Featured.Weapons) != 5 {
				t.Error("Arena pickups or four-cycle cap changed")
			}
		case 519001:
			if r.Loops != 1 || len(n.Steps) != 3 || p.Guar != "r4" || !last.costumesOnlyFour ||
				len(last.Set) != 21 || !r.Featured.Only {
				t.Error("Crossover Conquest must keep the Rush and Leap selection")
			}
		case 525001:
			if r.Loops != 1 || len(n.Steps) != 4 || !r.Featured.None || last.Guar != "r4c" {
				t.Error("new chapter draw must use one four-step cycle without pickups")
			}
		}
	}
	if seen != 5 {
		t.Fatalf("matched %d special offers", seen)
	}
}

func TestJPSupportDraws(t *testing.T) {
	file, err := loadSummonRulesFile()
	if err != nil {
		t.Fatal(err)
	}
	const shift = 260 * 7 * 86400000
	cases := map[int32]struct {
		start, end, cutoff int64
		second             string
		finalItem, count   int32
	}{
		522001: {1654221600000, 1655085599000, 0, "", 501001, 5},
		527001: {1662948000000, 1663552799000, 1658390399999, "r3w", 322002, 1},
		533001: {1661133600000, 1661738399000, 0, "r3w", 501002, 5},
	}
	var homes []EntityMMomBanner
	for id, tc := range cases {
		homes = append(homes, EntityMMomBanner{DestinationDomainType: model.MomBannerDomainGacha,
			DestinationDomainId: id, BannerAssetName: datedJPSummons[id], StartDatetime: tc.start + shift, EndDatetime: tc.end + shift})
	}
	file.matchDatedJPSummons(homes, shift)
	for _, n := range file.New {
		tc, ok := cases[n.Id]
		if !ok {
			continue
		}
		delete(cases, n.Id)
		r := file.Rules[n.Id]
		if n.JPStart != tc.start || n.JPEnd != tc.end || n.PoolThrough != tc.cutoff || !n.PoolAtStart || r.Loops != 1 || len(n.Steps) != 3 {
			t.Fatalf("%d: wrong dates, cutoff or cycle", n.Id)
		}
		for j, s := range n.Steps {
			if s.Step != int32(j+1) || s.Draws != 10 || s.Price != 3000 || s.Cur != "paid" || s.Guar != []string{"r4", tc.second, "r4c"}[j] ||
				s.costumesOnlyFour != (j == 2 && n.Id != 522001) {
				t.Errorf("%d step %d: wrong price or guarantee", n.Id, j+1)
			}
		}
		last := n.Steps[2].Items
		if len(last) == 0 || last[len(last)-1] != (ruleItem{Type: 5, Id: tc.finalItem, Count: tc.count}) {
			t.Errorf("%d: wrong final bonus: %v", n.Id, last)
		}
		if n.Id == 533001 {
			if r.Featured == nil || len(r.Featured.Costumes) != 5 || len(r.Featured.Weapons) != 12 {
				t.Error("missing Barrier weapon lineup")
			}
		} else if r.Featured == nil || !r.Featured.None {
			t.Errorf("%d has unintended pickups", n.Id)
		}
	}
	if len(cases) != 0 {
		t.Fatalf("missing JP support summons: %v", cases)
	}
}

func TestJPDuskBarrierPoolHasNoPickupBoost(t *testing.T) {
	previous := gametime.CurrentCalendar()
	t.Cleanup(func() { gametime.SetCalendar(previous) })
	gametime.SetCalendar(&gametime.Calendar{LaunchMillis: gametime.JapanLaunch, LoopWeekCount: gametime.JapanLoopWeeks})
	const id = 533001
	bp := &BannerPool{
		CostumesByRarity: map[int32][]GachaPoolItem{model.RaritySSRare: {{PossessionId: 99}}},
		WeaponsByRarity:  map[int32][]GachaPoolItem{model.RaritySRare: {{PossessionId: 88}}},
		Featured: []GachaPoolItem{
			{PossessionType: int32(model.PossessionTypeCostume), PossessionId: 31011, RarityType: model.RaritySSRare},
			{PossessionType: int32(model.PossessionTypeWeapon), PossessionId: 42, RarityType: model.RaritySSRare},
		},
	}
	pool := GachaCatalog{BannerPools: map[int32]*BannerPool{id: bp}}
	pool.restrictDatedJPSummons([]store.GachaCatalogEntry{{GachaId: id, BannerAssetName: datedJPSummons[id], PoolThrough: 1661133600000}})
	c, w := bp.CostumesByRarity[model.RaritySSRare], bp.WeaponsByRarity[model.RaritySSRare]
	if len(c) != 1 || c[0].PossessionId != 31011 || len(w) != 1 || w[0].PossessionId != 42 {
		t.Fatal("Dusk must use only the selected four-star rewards")
	}
	if len(bp.Featured) != 0 || bp.CostumesOnlyFour || len(bp.WeaponsByRarity[model.RaritySRare]) != 1 {
		t.Fatal("Dusk selection must not boost pickups, suppress standalone weapons or change lower tiers")
	}
}

func TestJPSeriesFollowsEachWeeksCutoff(t *testing.T) {
	previous := gametime.CurrentCalendar()
	t.Cleanup(func() { gametime.SetCalendar(previous) })
	jp := gametime.Calendar{LaunchMillis: gametime.JapanLaunch, LoopWeekCount: gametime.JapanLoopWeeks}
	entry := func(id int32, through int64) store.GachaCatalogEntry {
		return store.GachaCatalogEntry{GachaId: id, BannerAssetName: datedJPSummons[id], PoolThrough: through}
	}
	entries := []store.GachaCatalogEntry{entry(610, 300), entry(603, 100), entry(604, 200), entry(456, 80)}
	for _, c := range []*gametime.Calendar{nil, {}} {
		gametime.SetCalendar(c)
		if IsDatedJPSummon(entries[0]) {
			t.Fatal("active outside the JP calendar")
		}
	}
	gametime.SetCalendar(&jp)
	if !IsDatedJPSummon(entries[0]) || IsDatedJPSummon(entry(610, 0)) || IsDatedJPSummon(store.GachaCatalogEntry{GachaId: 194, BannerAssetName: "limited_415", PoolThrough: 300}) {
		t.Fatal("expected only dated JP offers with matching artwork")
	}
	pool := GachaCatalog{
		CostumeById: map[int32]GachaPoolItem{}, CostumeWeaponMap: map[int32]int32{},
		eventCostumes: map[int32]bool{4: true}, FeaturedByGacha: map[int32]FeaturedSet{},
		BannerPools: map[int32]*BannerPool{610: {CostumesByRarity: map[int32][]GachaPoolItem{model.RaritySRare: {{PossessionId: 88}}}}},
	}
	for id := int32(1); id <= 6; id++ {
		pool.CostumeById[id] = GachaPoolItem{PossessionId: id, RarityType: model.RaritySSRare}
		if id != 5 {
			pool.CostumeWeaponMap[id] = id + 1000
		}
	}
	emblems := map[int32]int32{1: 21, 2: 21, 3: 19, 4: 19, 5: 19, 6: 1}
	since := map[int64]int64{1: 100, 2: 101, 3: 200, 4: 20, 5: 20, 6: 20}
	pool.applyCountdownSeries(entries, emblems, since)
	pool.restrictDatedJPSummons(entries)
	tiers := pool.BannerPools[610].CostumesByRarity
	if got := tiers[model.RaritySSRare]; len(got) != 2 || got[0].PossessionId != 1 || got[1].PossessionId != 3 {
		t.Fatalf("finale must contain only eligible weekly costumes, got %v", got)
	}
	if tiers[model.RaritySRare][0].PossessionId != 88 {
		t.Fatal("changed a lower tier")
	}
}

func TestJPCalendarPlacements(t *testing.T) {
	const newYear, changeover = 1640962800000, 1662688800000
	windows := map[int32][2]int64{
		9100015: {1616209200000, 1617159599000},
		93:      {1634695200000, changeover},
		// No recording or post shows the Grab Bags, so only Everything Open
		// has them, with the pool of New Year 2022.
		9100125: {newYear}, 9100126: {newYear}, 9100127: {newYear},
		9604001: {1639965600000, changeover},
	}
	for _, calendar := range []bool{true, false} {
		file, err := loadSummonRulesFile()
		if err != nil {
			t.Fatal(err)
		}
		file.addJapaneseCampaigns(calendar)
		seen := map[int32]bool{}
		for _, n := range file.New {
			want, ok := windows[n.Id]
			if !ok {
				continue
			}
			if calendar && want[1] == 0 {
				t.Fatal("the calendar opened a Grab Bag", n.Id)
			}
			if !calendar {
				if n.PoolThrough != want[0] {
					t.Fatalf("Content release cutoff for %d = %d, want %d", n.Id, n.PoolThrough, want[0])
				}
				want = [2]int64{alwaysOpenStart, alwaysOpenEnd}
			}
			if seen[n.Id] || !n.regional || n.PoolAtStart != calendar || [2]int64{n.Start, n.End} != want {
				t.Fatalf("calendar=%t, wrong or duplicate campaign %d (%d–%d)", calendar, n.Id, n.Start, n.End)
			}
			seen[n.Id] = true
			if n.Id == 9604001 {
				if n.JumpstartHours != 48 || len(n.Steps) != 3 || file.Rules[n.Id].Loops != 1 || n.Steps[2].Guar != "r4c" {
					t.Fatal("wrong Jumpstart cycle")
				}
			} else if len(n.Steps) != 1 || !n.Steps[0].Total || n.Steps[0].Limit != 1 || n.Steps[0].Daily {
				t.Fatalf("expected one draw per run for %d", n.Id)
			}
		}
		if want := map[bool]int{true: len(windows) - 3, false: len(windows)}[calendar]; len(seen) != want {
			t.Fatalf("calendar=%t, missing campaigns in %v", calendar, seen)
		}
	}
}

func summonRulesNew(t *testing.T) []newSummon {
	t.Helper()
	file, err := loadSummonRulesFile()
	if err != nil {
		t.Fatal(err)
	}
	return file.New
}

func TestCalendarHomeRestorations(t *testing.T) {
	file, err := loadSummonRulesFile()
	if err != nil {
		t.Fatal(err)
	}
	const shift = 260 * 7 * 86400000
	start := int64(gametime.JapanLaunch + shift)
	var rows []EntityMMomBanner
	add := func(home, id int32, asset string) {
		rows = append(rows, EntityMMomBanner{MomBannerId: home, DestinationDomainType: model.MomBannerDomainGacha, DestinationDomainId: id, BannerAssetName: asset, StartDatetime: start, EndDatetime: start + 86400000})
	}
	for _, rule := range japaneseRules {
		if rule.ArchiveHome > 0 {
			add(rule.ArchiveHome, rule.Id, rule.Asset)
		}
	}
	for id, asset := range map[int32]string{84: "limited_84", 501001: "step_up_501001", 511001: "step_up_511001", 200001: "common_200001", 200002: "common_200002", 200003: "common_200003"} {
		add(1, id, asset)
	}
	if len(rows) != 19 {
		t.Fatalf("expected 19 home offers, got %d", len(rows))
	}
	file.matchDatedJPSummons(rows, shift)
	file.restoreJPWeeks([]EntityMGachaMedal{
		{ShopTransitionGachaId: 10016, ConsumableItemId: 8063},
		{ShopTransitionGachaId: 10107, ConsumableItemId: 8591},
		{ShopTransitionGachaId: 10108, ConsumableItemId: 8592},
	}, map[int32]int64{8063: start}, shift)
	found := map[int32]newSummon{}
	for _, n := range file.New {
		if n.JPStart == gametime.JapanLaunch {
			if _, ok := found[n.Id]; ok {
				t.Fatal("duplicate", n.Id)
			}
			found[n.Id] = n
		}
	}
	for _, row := range rows {
		n := found[row.DestinationDomainId]
		if n.Asset != row.BannerAssetName || n.JPEnd != gametime.JapanLaunch+86400000 || len(n.Steps) == 0 {
			t.Fatalf("wrong campaign for %d", row.DestinationDomainId)
		}
	}
	if _, ok := found[10016]; ok {
		t.Fatal("weekly offer opened without a dated conversion")
	}
	for _, id := range []int32{93, 9100015, 9100125, 9100126, 9100127, 9604001, 9002, 9000016, 9000086} {
		if _, ok := found[id]; ok {
			t.Fatal("unexpected window", id)
		}
	}
	// The JP Mama's Dream screens show their own gem stock. The other prizes
	// weigh as much more, so the odds stay as Global's.
	base := map[int32]newSummon{}
	for _, n := range summonRulesNew(t) {
		base[n.Id] = n
	}
	for id, want := range map[int32][]int32{200001: {3, 30, 500, 3000, 5000}, 200002: {3, 30, 500, 3000, 30000}, 200003: {3, 30, 300, 3000, 30000}} {
		var stock []int32
		for i, p := range found[id].Prizes {
			if p.Stock > 0 {
				stock = append(stock, p.Stock)
			} else if p.Weight != base[id].Prizes[i].Weight*5 {
				t.Fatal("prize weight", id, p)
			}
		}
		if !slices.Equal(stock, want) || base[id].Prizes[0].Stock != 1 {
			t.Fatal("gem stock", id, stock)
		}
	}
	black := found[501001].Steps
	for k, s := range black {
		if s.Cur != "paid" || s.Price != []int32{1500, 3000, 3000, 3000, 3000}[k] || s.Draws != 10 {
			t.Fatal("Black Friday phase", s)
		}
	}
	if black[1].Rate != 2 || black[3].Rate != 2 || black[2].Guar != "r4" || black[4].Guar != "set10" || len(black[4].Set) != 9 || !slices.Equal(black[3].fourStarCostumes, black[4].Set) {
		t.Fatal("Black Friday guarantees")
	}
	bp := &BannerPool{CostumesByRarity: map[int32][]GachaPoolItem{model.RaritySSRare: {{PossessionId: 31008}, {PossessionId: 31005}}}}
	restricted := bp.ForPhase(PhaseRule{fourStarCostumes: black[3].fourStarCostumes})
	if got := restricted.CostumesByRarity[model.RaritySSRare]; len(got) != 1 || got[0].PossessionId != 31008 || len(bp.CostumesByRarity[model.RaritySSRare]) != 2 {
		t.Fatal("step 4 leaked its restrictions")
	}
	if file.Rules[511001].Loops != 1 {
		t.Fatal("anniversary loop")
	}
	for k, s := range found[511001].Steps {
		if s.Guar != "r4any:"+[]string{"fire", "wind", "dark", "water", "light"}[k] || s.Rate != 2 {
			t.Fatal("anniversary guarantee", k)
		}
	}
}

func TestJPWeeklyExchangeWindows(t *testing.T) {
	file, err := loadSummonRulesFile()
	if err != nil {
		t.Fatal(err)
	}
	const shift = 260 * 7 * 86400000
	start := int64(gametime.JapanLaunch + shift)
	end := start + 7*86400000
	opens := map[int32]int64{}
	var medals []EntityMGachaMedal
	for id, item := range map[int32]int32{10016: 8063, 10107: 8591, 10108: 8592} {
		opens[item] = start
		medals = append(medals, EntityMGachaMedal{ShopTransitionGachaId: id, ConsumableItemId: item, AutoConvertDatetime: end + rerunEndBeforeConvert})
	}
	file.restoreJPWeeks(medals, opens, shift)
	count := 0
	for _, n := range file.New {
		if n.Id != 10016 && n.Id != 10107 && n.Id != 10108 {
			continue
		}
		count++
		f := file.Rules[n.Id].Featured
		if n.JPStart != start-shift || n.JPEnd != end-shift || !n.PoolAtStart || f == nil || !f.Only || len(f.Costumes) != map[int32]int{10016: 6, 10107: 4, 10108: 4}[n.Id] {
			t.Fatalf("wrong weekly campaign %d", n.Id)
		}
	}
	if count != 3 {
		t.Fatalf("expected 3 weekly campaigns, got %d", count)
	}
}

func TestJPContentUsesArchivedRulesWithoutMovingWindows(t *testing.T) {
	file, err := loadSummonRulesFile()
	if err != nil {
		t.Fatal(err)
	}
	file.applyJPHomeRules(nil, 0)
	seen := 0
	for _, n := range file.New {
		if !matchesDatedJPSummon(n.Id, n.Asset) {
			continue
		}
		seen++
		e := store.GachaCatalogEntry{GachaId: n.Id, BannerAssetName: n.Asset, PoolThrough: n.PoolThrough, JapanTerms: n.jpTerms}
		if !e.JapanTerms || !IsDatedJPSummon(e) || n.JPHomeStart <= 0 || n.PoolThrough > n.JPHomeStart {
			t.Errorf("missing or late JP cutoff for %d", n.Id)
		}
		switch n.Id {
		case 514001:
			if !n.Steps[3].costumesOnlyFour || file.Rules[n.Id].Loops != 4 {
				t.Fatal("missing Arena rules")
			}
		case 456, 457:
			if !n.japanDaily {
				t.Fatal("wrong reset")
			}
		}
	}
	if seen != len(datedJPSummons) {
		t.Fatal("incomplete Content rule coverage", seen)
	}
}

func TestJPCampaignWindowsDoNotImportGlobalOnlyDraws(t *testing.T) {
	file, err := loadSummonRulesFile()
	if err != nil {
		t.Fatal(err)
	}
	rows := map[int32]newSummon{}
	for _, n := range withoutGlobalWindows(file).New {
		rows[n.Id] = n
	}
	for _, id := range []int32{9001, 900003, 9000008, 9000025, 9000073, 9000104} {
		if _, ok := rows[id]; ok {
			t.Errorf("Global-only campaign %d entered JP Calendar", id)
		}
	}
	for _, id := range []int32{506, 507} {
		first, second, third := rows[id], rows[9500001+10*id], rows[9500002+10*id]
		if first.JPStart != 1684720800000 || first.JPEnd+1000 != second.JPStart ||
			second.JPStart != 1692284400000 || second.JPEnd+1000 != third.JPStart ||
			third.JPStart != 1708182000000 || third.JPEnd != 1714456799000 {
			t.Errorf("shop 8170 inventory windows for %d", id)
		}
	}
	if n := rows[575]; n.JPEnd+1000-n.JPStart != 100*86400000 || n.MaxDraws != 1000 {
		t.Fatal("expected 100 JP daily tens")
	}
}
