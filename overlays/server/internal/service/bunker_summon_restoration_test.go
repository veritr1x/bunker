package service

import (
	"context"
	"fmt"
	"math"
	"net/http/httptest"
	"slices"
	"strings"
	"testing"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/gacha"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// Exercise the applied rules with the original Global catalog and a new user.
// Check the actual draws as well as the available items before duplicate protection.
func TestRestoredSummons(t *testing.T) {
	entries, handler := catalogById(t)
	if japaneseMaster(t) {
		t.Skip("Global campaign IDs")
	}
	check := func(id int32, items []masterdata.GachaPoolItem, want []int32) {
		t.Helper()
		var got []int32
		for _, item := range items {
			if item.RarityType == model.RaritySSRare && item.PossessionType == int32(model.PossessionTypeCostume) {
				got = append(got, item.PossessionId)
			}
		}
		slices.Sort(got)
		if !slices.Equal(got, want) {
			t.Errorf("summon %d: four-star costumes %v, want %v", id, got, want)
		}
	}
	hunter := handler.Pool.BannerPools[9000059]
	if hunter == nil || entries[9000059].BannerAssetName != "limited_9017" {
		t.Fatal("missing Hunter Summons")
	}
	check(9000059, hunter.Featured, []int32{33000, 33003})

	var user store.UserState
	user.EnsureMaps()
	for id, want := range map[int32][]int32{
		430: {32016, 33003, 34015},
		431: {32014, 33015, 35011},
		432: {32005, 33010, 34028, 35013},
		463: {31004, 31010, 32000, 32003, 32004, 32012, 33000, 33002, 33014, 33018, 34002, 34003, 34005, 34031, 35001, 35003, 35006},
		464: {32005, 32014, 32016, 33003, 33010, 33015, 34015, 34028, 35011, 35013},
		465: {31008, 31014, 33012, 35009},
		466: {31009, 33006, 33016, 34016, 35014},
	} {
		e := entries[id]
		pool := handler.Pool.BannerPools[id]
		if e.BannerAssetName != fmt.Sprintf("limited_%d", id) || pool == nil || len(e.PricePhases) != 1 {
			t.Fatalf("summon %d: missing art, pool or price", id)
		}
		check(id, pool.CostumesByRarity[model.RaritySSRare], want)
		p := e.PricePhases[0]
		rule, ok := masterdata.PhaseRuleFor(p.PhaseId)
		if !ok || p.DrawCount != 10 {
			t.Fatalf("summon %d: missing 10x rule", id)
		}
		if id <= 432 {
			if e.MedalConsumableItemId != 8132 || e.StartDatetime != entries[430].StartDatetime || e.EndDatetime != entries[430].EndDatetime ||
				!rule.Feat4 || rule.Rate != 2 || p.Price != 3000 || p.PriceType != model.PriceTypePaidGem {
				t.Fatalf("Black Friday group %d: phase %+v, rule %+v", id, p, rule)
			}
			user.Gem.PaidGem = 3000
			out, err := handler.HandleDraw(&user, e, p.PhaseId, 1)
			if err != nil || user.Gem.PaidGem != 0 || len(out.Items) != 10 || out.MedalBonus != 10 ||
				len(out.Bonuses) != 1 || out.Bonuses[0].PossessionId != 501001 || out.Bonuses[0].Count != 2 {
				t.Fatalf("Black Friday group %d: charge or rewards incorrect (%v)", id, err)
			}
			continue
		}
		if rule.Guar != "r3w" {
			t.Fatalf("anniversary %d: no 3★ in the last slot: %+v", id, rule)
		}
		if p.Price != 0 || p.LimitExecCount != 7 || !rule.Total || e.GachaAutoResetType != model.GachaAutoResetNone || e.InformationId != 960 {
			t.Fatalf("anniversary %d: phase %+v, rule %+v", id, p, rule)
		}
		for i := 0; i < 7; i++ {
			out, err := handler.HandleDraw(&user, e, p.PhaseId, 1)
			if err != nil || len(out.Items) != 10 {
				t.Fatalf("anniversary %d draw %d: %v", id, i+1, err)
			}
		}
		// The whole-run limit must survive a change of day.
		st := user.Ext.GachaExec[p.PhaseId]
		st.Day -= 86400000
		user.Ext.GachaExec[p.PhaseId] = st
		if gacha.ExecCount(&user, e, p.PhaseId) != 7 {
			t.Fatalf("anniversary %d lost its count overnight", id)
		}
		if _, err := handler.HandleDraw(&user, e, p.PhaseId, 1); err == nil {
			t.Fatalf("anniversary %d allowed eight draws", id)
		}
	}
}

// The 280-free gala. Six JP rate tables give a ★★★ or better last slot and a
// pool that stops at December 2022: 53 characters in all.
func TestAppreciationGala(t *testing.T) {
	entries, h := catalogById(t)
	total := 0
	for id, want := range map[int32]int{528: 17, 529: 10, 530: 4, 531: 5, 536: 9, 537: 8, 538: 53} {
		e, bp := entries[id], h.Pool.BannerPools[id]
		if bp == nil || len(e.PricePhases) != 1 {
			t.Fatalf("summon %d: missing pool or price", id)
		}
		p := e.PricePhases[0]
		rule, ok := masterdata.PhaseRuleFor(p.PhaseId)
		if !ok || rule.Guar != "r3w" || p.DrawCount != 10 || p.Price != 0 || p.LimitExecCount != 4 {
			t.Fatalf("summon %d: phase %+v, rule %+v", id, p, rule)
		}
		got := len(bp.CostumesByRarity[model.RaritySSRare])
		if got != want {
			t.Fatalf("summon %d: %d four-star characters, want %d", id, got, want)
		}
		if id != 538 {
			total += got
		}
	}
	if total != 53 {
		t.Fatalf("%d characters over the six weeks", total)
	}
}

// The normal pool, the tenth-slot guarantee, the game button and the daily
// badge must all describe the same offer. Exercise the limits on fresh saves.
func TestSunMoonAndThousandDay(t *testing.T) {
	entries, h := catalogById(t)
	if japaneseMaster(t) {
		t.Skip("Global notices")
	}
	want := []int32{31010, 31018, 31026, 32012, 32014, 32017, 32021, 33014, 33018, 33020, 33022, 33024, 34021, 34027, 34031, 34034, 34036, 34038, 35021, 35022, 35025, 35026, 35027, 35028}
	for _, id := range []int32{502, 575} {
		e := entries[id]
		bp := h.Pool.BannerPools[id]
		if bp == nil || e.BannerAssetName != fmt.Sprintf("limited_%d", id) || len(e.PricePhases) != 1 || e.MedalConsumableItemId != 0 || len(e.PromotionItems) == 0 {
			t.Fatalf("summon %d missing pool, panel or price, or has an unrelated medal", id)
		}
		p := e.PricePhases[0]
		rule, ok := masterdata.PhaseRuleFor(p.PhaseId)
		if !ok || p.DrawCount != 10 || p.FixedCount != 1 {
			t.Fatal(id, p, rule)
		}
		count := 100
		if id == 502 {
			count = 3
			if e.InformationId != 1125 || e.PoolThrough != 1684375200000 || p.PriceType != model.PriceTypePaidGem || p.Price != 3000 || !rule.Total || p.LimitExecCount != 3 || e.GachaAutoResetType != model.GachaAutoResetNone || len(bp.CostumesByRarity[model.RaritySRare]) != 0 {
				t.Fatal(id, p, rule)
			}
			for _, items := range [][]masterdata.GachaPoolItem{bp.CostumesByRarity[model.RaritySSRare], gacha.GuaranteeCandidates(bp, h.Pool, rule)} {
				var got []int32
				for _, it := range items {
					got = append(got, it.PossessionId)
				}
				slices.Sort(got)
				if !slices.Equal(got, want) {
					t.Fatalf("Sun and Moon pool %v, want %v", got, want)
				}
			}
			for _, tier := range gacha.BannerTiers(bp, 1) {
				if tier.RarityType == model.RaritySRare && tier.PossessionType != int32(model.PossessionTypeWeapon) {
					t.Fatal("three-star roll would fall back to four stars")
				}
			}
		} else {
			if e.InformationId != 1427 || e.PoolThrough != 1698825600000 || p.Price != 0 || p.LimitExecCount != 1 || e.GachaAutoResetType != model.GachaAutoResetDaily || len(bp.Featured) != 0 {
				t.Fatal(id, p, rule)
			}
			for rarity, items := range h.Pool.StandardCostumesByRarity {
				var expected []masterdata.GachaPoolItem
				for _, item := range items {
					if item.Since <= e.PoolThrough {
						expected = append(expected, item)
					}
				}
				if !slices.Equal(bp.CostumesByRarity[rarity], expected) {
					t.Fatal("incorrect opening roster", rarity)
				}
			}
		}
		for _, items := range bp.WeaponsByRarity {
			for _, it := range items {
				if it.Since > e.PoolThrough {
					t.Fatal(id, "future weapon", it)
				}
			}
		}
		if e.MaxDraws != int32(count*10) {
			t.Fatal(id, "draw cap", e.MaxDraws)
		}
		var u store.UserState
		u.EnsureMaps()
		u.Gem.PaidGem = 12000
		enabled := func() bool { return buildProtoPricePhases(e, nil, &u)[0].IsEnabled }
		reject := func(phase, exec int32) {
			t.Helper()
			paid, draws := u.Gem.PaidGem, u.Gacha.BannerStates[id].DrawCount
			if _, err := h.HandleDraw(&u, e, phase, exec); err == nil || u.Gem.PaidGem != paid || u.Gacha.BannerStates[id].DrawCount != draws {
				t.Fatal(id, "invalid draw accepted or charged", phase, exec)
			}
		}
		reject(p.PhaseId, 2)
		reject(p.PhaseId+1, 1)
		for i := 0; i < count; i++ {
			if !enabled() {
				t.Fatal(id, "disabled early", i)
			}
			out, err := h.HandleDraw(&u, e, p.PhaseId, 1)
			if err != nil || len(out.Items) != 10 {
				t.Fatal(id, i, err)
			}
			for slot, it := range out.Items {
				if it.PossessionId == 0 {
					t.Fatal(id, "empty result", slot)
				}
				if id == 502 && (slot == 9 || it.PossessionType == int32(model.PossessionTypeCostume)) && !slices.Contains(want, it.PossessionId) {
					t.Fatal("invalid Sun and Moon result", slot, it)
				}
			}
			if id == 575 {
				if enabled() {
					t.Fatal(id, "still enabled after daily draw")
				}
				reject(p.PhaseId, 1)
			}
			st := u.Ext.GachaExec[p.PhaseId]
			st.Day -= 86400000
			u.Ext.GachaExec[p.PhaseId] = st
		}
		reject(p.PhaseId, 1)
		if enabled() || u.Gem.PaidGem != 12000-int32(count)*p.Price || u.Gacha.BannerStates[id].DrawCount != e.MaxDraws {
			t.Fatal(id, "final balance or limit", u.Gem)
		}
		if id == 575 && len(freeSummonBadges([]store.GachaCatalogEntry{e}, &u, 1698825600000)) > 0 {
			t.Fatal("badge after 1,000 draws")
		}
	}
}

// Group membership comes from the JP volume panels and GL/JP exchanges.
// Each February group has 13 costumes. August only has limited costumes.
func TestFestivalVolumes(t *testing.T) {
	es, h := catalogById(t)
	first := int32(9000082)
	if japaneseMaster(t) {
		first = 139
	}
	var u store.UserState
	u.EnsureMaps()
	u.Gem.FreeGem = 100000
	for _, v := range []struct {
		id, base, medal, ceiling int32
		want                     []int32
	}{
		{first, first, 8029, 200, []int32{31008, 31010, 32005, 33000, 33003, 33011, 34003, 34009, 34014, 34017, 35001, 35002, 35006}},
		{140, first, 8029, 200, []int32{31005, 32003, 32004, 32009, 33002, 33005, 33009, 34001, 34013, 34016, 35003, 35009, 35011}},
		{141, first, 8029, 200, []int32{31004, 31009, 32000, 32006, 32007, 32008, 33006, 33007, 33010, 34002, 34005, 34015, 34018}},
		{195, 195, 8088, 150, []int32{31011, 33007, 34013, 34017}},
		{196, 195, 8088, 150, []int32{32007, 32009, 32011, 34021}},
		{197, 195, 8088, 150, []int32{32013, 34014, 34018, 34019, 34020}},
	} {
		e := es[v.id]
		bp := h.Pool.BannerPools[v.id]
		if bp == nil || e.StartDatetime != es[v.base].StartDatetime || e.EndDatetime != es[v.base].EndDatetime || e.CeilingCount != v.ceiling || e.MedalConsumableItemId != v.medal || e.GachaAutoResetType != model.GachaAutoResetNone || len(e.PromotionItems) == 0 || e.PoolThrough <= 0 {
			t.Fatalf("festival %d missing panel, price window or medal", v.id)
		}
		if v.id != v.base && (e.InformationId != 1500000000+v.id || e.BannerAssetName != fmt.Sprintf("limited_%d", v.id)) {
			t.Fatal("routing", v.id)
		}
		var got []int32
		for _, x := range bp.CostumesByRarity[model.RaritySSRare] {
			got = append(got, x.PossessionId)
		}
		slices.Sort(got)
		if !slices.Equal(got, v.want) {
			t.Fatalf("festival %d got %v, want %v", v.id, got, v.want)
		}
		for _, weapons := range bp.WeaponsByRarity {
			for _, w := range weapons {
				if w.Since > e.PoolThrough {
					t.Fatal("future weapon", v.id, w)
				}
			}
		}
		phases := e.PricePhases
		draw := func(p store.GachaPricePhaseEntry) {
			t.Helper()
			before := u.ConsumableItems[v.medal]
			res, err := h.HandleDraw(&u, e, p.PhaseId, 1)
			if err != nil || int32(len(res.Items)) != p.DrawCount || res.MedalBonus != p.DrawCount || u.ConsumableItems[v.medal]-before != p.DrawCount {
				t.Fatalf("phase %d medal or result count, err %v", p.PhaseId, err)
			}
			for slot, x := range res.Items {
				if x.PossessionId == 0 || (slot == 9 && x.RarityType < model.RaritySRare) || (x.RarityType == model.RaritySSRare && x.PossessionType == int32(model.PossessionTypeCostume) && !slices.Contains(v.want, x.PossessionId)) {
					t.Fatal("invalid festival result", v.id, slot, x)
				}
			}
		}
		for _, p := range phases {
			rule, ok := masterdata.PhaseRuleFor(p.PhaseId)
			if !ok || rule.Rate != 2 || (p.DrawCount == 10 && (rule.Guar != "r3w" || p.FixedCount != 1)) {
				t.Fatal("festival rate or minimum", v.id, p, rule)
			}
		}
		if v.medal == 8029 {
			if len(phases) != 5 {
				t.Fatal("missing choices", v.id, phases)
			}
			p := phases[0]
			if p.Price != 0 || p.DrawCount != 10 || !masterdata.TotalLimit(p.PhaseId) || p.LimitExecCount != 1 {
				t.Fatal("free ten", v.id, p)
			}
			// Exercise both menu creation and the refreshed banner returned by Draw.
			checkButtons := func(used bool) {
				t.Helper()
				for _, tc := range []struct{ singles, tens, single, ten int32 }{
					{0, 0, 1, 2}, {1, 0, 3, 2}, {0, 1, 1, 4}, {17, 96, 3, 4},
				} {
					u.ConsumableItems[1002], u.ConsumableItems[1003] = tc.singles, tc.tens
					ten := tc.ten
					if !used {
						ten = 0
					}
					menu := toProtoGachaFor(e, nil, u).GachaPricePhase
					if len(menu) != 2 || !menu[0].IsEnabled || !menu[1].IsEnabled ||
						menu[0].GachaPricePhaseId != phases[tc.single].PhaseId || menu[1].GachaPricePhaseId != phases[ten].PhaseId {
						t.Fatalf("festival %d, used=%v, tickets=%+v: %v", v.id, used, tc, menu)
					}
				}
				u.ConsumableItems[1002], u.ConsumableItems[1003] = 0, 0
			}
			checkButtons(false)
			if v.id == 9000082 {
				var prior store.UserState
				prior.EnsureMaps()
				prior.Ext.GachaExec = map[int32]store.GachaExecState{p.PhaseId: {Day: 1, Count: 1}}
				if _, err := h.HandleDraw(&prior, e, p.PhaseId, 1); err == nil {
					t.Fatal("legacy free draw reset")
				}
			}
			if _, err := h.HandleDraw(&u, e, p.PhaseId, 2); err == nil {
				t.Fatal("free batch accepted", v.id)
			}
			draw(p)
			checkButtons(true)
			st := u.Ext.GachaExec[p.PhaseId]
			st.Day -= 86400000
			u.Ext.GachaExec[p.PhaseId] = st
			if _, err := h.HandleDraw(&u, e, p.PhaseId, 1); err == nil {
				t.Fatal("free draw reset overnight", v.id)
			}
			checkButtons(true)
			phases = phases[1:]
		}
		if len(phases) != 4 {
			t.Fatal("regular options", v.id, phases)
		}
		menu := buildProtoPricePhases(e, nil, &u)
		if len(menu) < 2 || menu[0].Price != 300 || menu[1].Price != 3000 || !menu[0].IsEnabled || !menu[1].IsEnabled {
			t.Fatal("gem buttons", v.id, menu)
		}
		for i, p := range phases {
			if p.Price != []int32{300, 3000, 1, 1}[i] || p.PriceId != []int32{0, 0, 1002, 1003}[i] || p.DrawCount != []int32{1, 10, 1, 10}[i] || p.LimitExecCount != 0 {
				t.Fatal("regular prices", v.id, p)
			}
		}
		u.ConsumableItems[1002], u.ConsumableItems[1003] = 1, 1
		tickets := buildProtoPricePhases(e, nil, &u)
		if len(tickets) < 2 || tickets[0].PriceId != 1002 || tickets[1].PriceId != 1003 {
			t.Fatal("ticket buttons", v.id, tickets)
		}
		for _, p := range phases {
			draw(p)
		}
		draw(phases[1])
		if u.ConsumableItems[1002] != 0 || u.ConsumableItems[1003] != 0 {
			t.Fatal("ticket debit", v.id)
		}
	}
	if u.Gem.FreeGem != 62200 || u.ConsumableItems[8029] != 126 || u.ConsumableItems[8088] != 96 {
		t.Fatal("shared medals or gem charge", u.Gem, u.ConsumableItems[8029], u.ConsumableItems[8088])
	}
}

func TestAutomataVolumes(t *testing.T) {
	es, h := catalogById(t)
	var u store.UserState
	u.EnsureMaps()
	u.Gem.PaidGem = 40000
	for _, id := range []int32{513001, 512001} {
		e := es[id]
		want := map[int32][]int32{512001: {34010, 34011, 34012}, 513001: {31000, 34000, 35000}}[id]
		if len(e.PricePhases) != 5 || e.MedalConsumableItemId != 8033 || e.CeilingCount != 200 || e.StartDatetime != es[513001].StartDatetime || e.EndDatetime != es[513001].EndDatetime || e.BannerAssetName != fmt.Sprintf("step_up_%d", 1025002-id) || !masterdata.StepLoopsDone(id, 1) {
			t.Fatal("wrong volume", id)
		}
		var got []int32
		for _, item := range h.Pool.BannerPools[id].CostumesByRarity[model.RaritySSRare] {
			got = append(got, item.PossessionId)
		}
		slices.Sort(got)
		if !slices.Equal(got, want) {
			t.Fatal("wrong characters", id, got)
		}
		reject := func(i int) {
			t.Helper()
			before := u.Gem.PaidGem
			if _, err := h.HandleDraw(&u, e, e.PricePhases[i].PhaseId, 1); err == nil || u.Gem.PaidGem != before {
				t.Fatal("invalid step or charge", id, i+1)
			}
		}
		reject(4)
		for i, p := range e.PricePhases {
			if p.StepNumber != int32(i+1) || p.Price != 3000 || p.PriceType != model.PriceTypePaidGem || p.DrawCount != 10 || p.LimitExecCount != 1 {
				t.Fatal("step", id, p)
			}
			if i > 0 {
				reject(i - 1)
			}
			if i == 2 && id == 513001 {
				// An upgrade must resume a partial first volume with its original ID.
				if u.Gacha.BannerStates[id].StepNumber != 3 || u.Gacha.BannerStates[512001].DrawCount != 0 {
					t.Fatal("cross-volume progress")
				}
			}
			result, err := h.HandleDraw(&u, e, p.PhaseId, 1)
			if err != nil || len(result.Items) != 10 || result.MedalBonus != 10 || len(result.Bonuses) != []int{2, 2, 3, 3, 1}[i] {
				t.Fatal(id, i, err)
			}
			for slot, item := range result.Items {
				if (item.RarityType == model.RaritySSRare || i == 4 && slot == 9) && (item.PossessionType != int32(model.PossessionTypeCostume) || !slices.Contains(want, item.PossessionId)) {
					t.Fatal(id, i, slot, item)
				}
			}
		}
		reject(0)
		bs := u.Gacha.BannerStates[id]
		for _, p := range buildProtoPricePhases(e, &bs, &u) {
			if p.IsEnabled {
				t.Fatal("completed step enabled", id)
			}
		}
	}
	if u.Gem.PaidGem != 10000 || u.ConsumableItems[8033] != 100 || u.Materials[501001] != 0 || u.Materials[322002] != 2 || u.Materials[300024] != 2 || u.Materials[300023] != 2 || u.ConsumableItems[2003] != 360 {
		t.Fatal("charges or bonus totals", u.Gem, u.ConsumableItems[8033], u.Materials[501001], u.Materials[322002], u.ConsumableItems[2003])
	}
}

func TestVolumeNotices(t *testing.T) {
	pack := &Notices{byID: map[int32]*notice{1509000082: {Body: "Can be used 1 time per day.", Publish: 1}, 1500000195: {Publish: 2}, 1500513001: {Publish: 3}}}
	links := map[string]int32{}
	pack.addFestivalVolumes(links)
	if len(links) != 5 || len(pack.list) != 5 || pack.byID[1509000082].Body == "Can be used 1 time per day." {
		t.Fatal("volume notices", links)
	}
	for _, id := range []int32{140, 141, 196, 197, 512001} {
		n := pack.byID[links[fmt.Sprint(id)]]
		if n == nil || n.Id != 1500000000+id || n.Title == "" || n.Body == "" || n.Publish == 0 {
			t.Fatalf("missing volume details %d: %+v", id, n)
		}
	}
}

// The notice lists every weapon owner; the panels show two. Standalone weapons must
// also match the affinity and have been released by the campaign start.
func TestElementalSummons(t *testing.T) {
	es, h := catalogById(t)
	jp := japaneseMaster(t)
	for _, v := range []struct {
		id, affinity     int32
		start, end       int64
		costumes, paired []int32
		weapons          []int32
	}{
		{72, 5, 1634090400000, 1635148799000, []int32{32000, 32003}, []int32{320081, 320111}, []int32{320001, 320031, 320091, 320101, 320121, 320131}},
		{73, 6, 1634090400000, 1635148799000, []int32{33003, 33002, 33000}, []int32{330021, 330011, 330001}, []int32{330031, 330041, 330071, 330081, 330101, 330111, 330151}},
		{74, 3, 1634090400000, 1635148799000, []int32{34001, 34002, 34003, 34005}, []int32{340121, 340151, 340161, 340071}, []int32{340001, 340051, 340061, 340081, 340111, 340141, 340201, 340211}},
		{75, 1, 1634090400000, 1635148799000, []int32{35001, 35002, 35003}, []int32{350161, 350141, 350061}, []int32{350001, 350031, 350041, 350051, 350101, 350131, 350151}},
		{87, 5, 1637546400000, 1638431999000, []int32{32004, 32005, 32003, 32000}, []int32{320051, 320141, 320111, 320081}, []int32{320001, 320031, 320061, 320091, 320101, 320121, 320131}},
		{88, 6, 1637546400000, 1638431999000, []int32{33003, 33009, 33002, 33000}, []int32{330021, 330211, 330011, 330001}, []int32{330031, 330041, 330071, 330081, 330101, 330111, 330151, 330181, 330221}},
		{89, 3, 1637546400000, 1638431999000, []int32{34001, 34002, 34003, 34005}, []int32{340121, 340151, 340161, 340071}, []int32{340001, 340051, 340061, 340081, 340111, 340141, 340201, 340211}},
		{90, 1, 1637546400000, 1638431999000, []int32{35006, 35002, 35003, 35001}, []int32{350121, 350141, 350061, 350161}, []int32{350001, 350021, 350031, 350041, 350051, 350101, 350131, 350151}},
	} {
		e, exists := es[v.id]
		if jp {
			if _, content := es[9100001]; content {
				start := int64(1632535200000)
				if v.id >= 87 {
					start = 1633917600000
				}
				if !exists || e.InformationId != 0 || e.PoolThrough != start || len(e.PricePhases) < 2 || len(h.Pool.FeaturedByGacha[v.id].Costumes) != len(v.costumes) {
					t.Fatal("JP elemental lineup", v.id)
				}
			} else if exists || len(h.Pool.FeaturedByGacha[v.id].Costumes) > 0 {
				t.Fatal("Global lineup on Japanese master", v.id)
			}
			continue
		}
		bp := h.Pool.BannerPools[v.id]
		if !exists || bp == nil || e.BannerAssetName != fmt.Sprintf("limited_%d", v.id) || e.PoolThrough != v.start || e.InformationId != 1500000000+v.id || len(e.PromotionItems) == 0 || len(e.PricePhases) != 4 || e.MaxDraws != 0 || e.MedalConsumableItemId != 0 || e.GachaAutoResetType != model.GachaAutoResetNone {
			t.Fatal("invalid elemental banner", v.id)
		}
		fs := h.Pool.FeaturedByGacha[v.id]
		if len(fs.Costumes) != len(v.costumes) || len(fs.Weapons) != len(v.weapons) || len(bp.Featured) != len(v.costumes)+len(v.weapons) {
			t.Fatal("missing pickups", v.id)
		}
		for i, c := range fs.Costumes {
			if c.PossessionId != v.costumes[i] || h.Pool.CostumeWeaponMap[c.PossessionId] != v.paired[i] || masterdata.ElementOf(c) != v.affinity || c.RarityType != model.RaritySSRare {
				t.Fatal("costume pairing", v.id, c)
			}
		}
		for i, w := range fs.Weapons {
			if w.PossessionId != v.weapons[i] || masterdata.ElementOf(w) != v.affinity || w.RarityType != model.RaritySSRare || h.Pool.IsCharacterWeapon(w.PossessionId) {
				t.Fatal("standalone pickup", v.id, w)
			}
		}
		for _, m := range []map[int32][]masterdata.GachaPoolItem{bp.WeaponsByRarity, bp.CostumesByRarity} {
			for _, items := range m {
				for _, it := range items {
					if it.Since > v.start {
						t.Fatal("future item", v.id, it)
					}
				}
			}
		}
		var u store.UserState
		u.EnsureMaps()
		if e.PricePhases[2].PriceId != model.ConsumableIdPremiumTicket || e.PricePhases[3].PriceId != model.ConsumableIdPremiumTicketTen {
			t.Fatal("missing premium ticket options", v.id)
		}
		u.Gem.FreeGem = 6600
		for i, p := range e.PricePhases[:2] {
			n := []int{1, 10}[i]
			rule, ok := masterdata.PhaseRuleFor(p.PhaseId)
			if !ok || p.PriceType != model.PriceTypeGem || int(p.Price) != 300*n || int(p.DrawCount) != n || p.LimitExecCount != 0 || p.FixedCount != int32(i) || i == 1 && (rule.Guar != "r3w" || p.FixedRarityMin != model.RaritySRare) {
				t.Fatal("wrong price or limit", v.id, p)
			}
			featured := map[int32]bool{}
			otherElement := false
			for _, r := range japaneseRates(p, bp, h.Pool, false) {
				if r.percent > 0 && r.featured {
					featured[r.item.PossessionId] = true
				}
				if r.percent > 0 && !r.featured && masterdata.ElementOf(r.item) != v.affinity {
					otherElement = true
				}
			}
			if !otherElement || len(featured) != len(bp.Featured) {
				t.Fatal("rate table", v.id, len(featured), len(bp.Featured))
			}
			for _, item := range bp.Featured {
				if !featured[item.PossessionId] {
					t.Fatal("missing from rates", v.id, item)
				}
			}
			for range 2 {
				out, err := h.HandleDraw(&u, e, p.PhaseId, 1)
				if err != nil || len(out.Items) != n || out.MedalBonus != 0 || len(out.Bonuses) != 0 || n == 10 && out.Items[9].RarityType < model.RaritySRare {
					t.Fatal("invalid results", v.id, err)
				}
			}
		}
		if u.Gem.FreeGem != 0 || u.Gacha.BannerStates[v.id].DrawCount != 22 {
			t.Fatal("debit or repeatability", v.id, u.Gem)
		}
	}
}

func TestElementalDetails(t *testing.T) {
	s := &Notices{byID: map[int32]*notice{1500000071: {Publish: 1634090400000}, 1509000011: {Publish: 1637546400000}}}
	links := map[string]int32{}
	s.addElementalDetails(links)
	s.addElementalDetails(links)
	if len(links) != 8 || len(s.list) != 0 {
		t.Fatal("duplicate or missing detail pages")
	}
	for _, id := range []int32{72, 73, 74, 75, 87, 88, 89, 90} {
		n := s.byID[links[fmt.Sprint(id)]]
		if n == nil || n.Id != 1500000000+id || n.Title == "" || n.Body == "" || n.Publish == 0 {
			t.Fatal("missing elemental details", id)
		}
	}
}

// Both notices say "no featured characters or weapons". The limited
// illustration on #492 applies to the last slot, not the regular nine.
func TestJumpstartSummons(t *testing.T) {
	es, h := catalogById(t)
	for _, v := range []struct {
		id, notice, n int32
		hours, start  int64
		cards         []int32
	}{
		{491, 1064, 1, 24, 1680228000000, []int32{34031, 35020, 31015, 31004}},
		{492, 1072, 10, 48, 1680487200000, []int32{34027, 34026, 33013}},
	} {
		e, ok := es[v.id]
		if japaneseMaster(t) {
			if _, content := es[9100001]; content {
				if !ok || e.InformationId != 0 || e.PoolThrough != v.start || e.JumpstartHours != v.hours || e.MaxDraws != v.n {
					t.Fatal("JP Jumpstart terms", v.id)
				}
			} else if ok {
				t.Fatal("Global Jumpstart on Japanese master", v.id)
			}
			continue
		}
		bp := h.Pool.BannerPools[v.id]
		if !ok || e.JumpstartHours != v.hours || e.PoolThrough != v.start || e.InformationId != v.notice || e.BannerAssetName != fmt.Sprintf("limited_%d", v.id) || len(e.PricePhases) != 1 || e.MaxDraws != v.n || e.GachaAutoResetType != model.GachaAutoResetNone || e.MedalConsumableItemId != 0 || bp == nil || len(bp.Featured) != 0 {
			t.Fatal("Jumpstart catalog", v.id)
		}
		p := e.PricePhases[0]
		if p.PriceType != model.PriceTypePaidGem || p.Price != 300*v.n || p.DrawCount != v.n || p.FixedCount != 1 || p.FixedRarityMin != model.RaritySSRare || p.LimitExecCount != 1 || !masterdata.TotalLimit(p.PhaseId) {
			t.Fatal("Jumpstart price", p)
		}
		wanted := map[int32]bool{}
		for _, c := range h.Pool.StandardCostumesByRarity[model.RaritySSRare] {
			if c.Since <= v.start {
				wanted[c.PossessionId] = true
			}
		}
		if len(wanted) != 48 || wanted[34027] {
			t.Fatal("regular pool", len(wanted))
		}
		for _, m := range []map[int32][]masterdata.GachaPoolItem{bp.CostumesByRarity, bp.WeaponsByRarity} {
			for _, tier := range m {
				for _, it := range tier {
					if it.Since > v.start || it.PossessionId == 34027 {
						t.Fatal("regular slot", v.id, it)
					}
				}
			}
		}
		if v.id == 492 {
			wanted[34027], wanted[34026] = true, true // limited; slot ten only
		}
		for _, id := range v.cards {
			if !wanted[id] || h.Pool.CostumeWeaponMap[id] == 0 {
				t.Fatal("portrait missing", v.id, id)
			}
		}
		if len(e.PromotionItems) != len(v.cards) {
			t.Fatal("promotion cards", v.id, len(e.PromotionItems))
		}
		rates := japaneseRates(p, bp, h.Pool, true)
		if len(rates) != len(wanted) {
			t.Fatal("slot candidates", v.id, len(rates))
		}
		for _, r := range rates {
			if !wanted[r.item.PossessionId] || r.featured || math.Abs(r.percent-100/float64(len(rates))) > 1e-7 {
				t.Fatal("guaranteed rate", r)
			}
			delete(wanted, r.item.PossessionId)
		}
		var u store.UserState
		u.EnsureMaps()
		u.Gem.FreeGem = 20000
		if _, err := h.HandleDraw(&u, e, p.PhaseId, 1); err == nil || u.Gem.FreeGem != 20000 {
			t.Fatal("accepted free gems")
		}
		u.Gem.PaidGem = 10000
		if _, err := h.HandleDraw(&u, e, p.PhaseId, 2); err == nil {
			t.Fatal("accepted batch")
		}
		if _, err := h.HandleDraw(&u, e, p.PhaseId+1, 1); err == nil {
			t.Fatal("accepted wrong phase")
		}
		res, err := h.HandleDraw(&u, e, p.PhaseId, 1)
		if err != nil || len(res.Items) != int(v.n) || u.Gem.PaidGem != 10000-p.Price || u.Gem.FreeGem != 20000 {
			t.Fatal("draw", v.id, err)
		}
		last := res.Items[v.n-1]
		if last.PossessionType != int32(model.PossessionTypeCostume) || last.RarityType != model.RaritySSRare {
			t.Fatal("guarantee", last)
		}
		wantTickets := int32(0)
		if v.id == 492 {
			wantTickets = 50
		}
		st := u.Ext.GachaExec[p.PhaseId]
		st.Day -= 86400000
		u.Ext.GachaExec[p.PhaseId] = st
		if _, err := h.HandleDraw(&u, e, p.PhaseId, 1); err == nil || u.Gem.PaidGem != 10000-p.Price || u.ConsumableItems[2003] != wantTickets {
			t.Fatal("cap or bonus", v.id)
		}
	}
}

func TestJumpstartMenuAndPayment(t *testing.T) {
	// Set the actual calendar before building the catalog. The second
	// campaign starts three days after the first, not when the pack changes.
	const done = int64(1680490800000)
	setClock(t, done+3600000)
	h, users := harness(t)
	if japaneseMaster(t) {
		t.Skip("Global only")
	}
	svc := NewGachaServiceServer(users, users, h)
	u := &users.user
	u.EnsureMaps()
	u.Gem.PaidGem = 10000
	delete(u.Tutorials, masterdata.LoadoutTutorial)
	ctx := context.Background()
	check := func(a, b bool) {
		t.Helper()
		list, err := svc.GetGachaList(ctx, &pb.GetGachaListRequest{GachaLabelType: []int32{model.GachaLabelPremium}})
		if err != nil {
			t.Fatal(err)
		}
		byID, err := svc.GetGacha(ctx, &pb.GetGachaRequest{GachaId: []int32{491, 492}})
		if err != nil {
			t.Fatal(err)
		}
		for id, want := range map[int32]bool{491: a, 492: b} {
			e := findCatalogEntry(h.Get().GachaEntries, id)
			if e == nil || e.StartDatetime != map[int32]int64{491: 1680228000000, 492: 1680487200000}[id] || e.EndDatetime != 1714456800000 {
				t.Fatal("campaign dates", id)
			}
			listed := false
			for _, g := range list.Gacha {
				if g.GachaId == id {
					listed = true
					if g.StartDatetime.AsTime().UnixMilli() != done || g.EndDatetime.AsTime().UnixMilli() != done+e.JumpstartHours*3600000 {
						t.Fatal("wrong menu timer", id)
					}
				}
			}
			direct := byID.Gacha[id]
			if listed != want || (direct != nil) != want {
				t.Fatal("visibility", id, listed, direct != nil, want)
			}
			if !want {
				before := u.Gem.PaidGem
				if _, err := svc.Draw(ctx, &pb.DrawRequest{GachaId: id, GachaPricePhaseId: e.PricePhases[0].PhaseId, ExecCount: 1}); err == nil || before != u.Gem.PaidGem {
					t.Fatal("stale payment", id)
				}
			}
		}
	}
	check(false, false)
	progress := store.TutorialProgressState{TutorialType: masterdata.LoadoutTutorial, ProgressPhase: masterdata.LoadoutTutorialDone}
	u.Tutorials[masterdata.LoadoutTutorial] = progress
	check(false, false)
	progress.LatestVersion = done
	u.Tutorials[masterdata.LoadoutTutorial] = progress
	check(true, true)
	for _, id := range []int32{491, 492} {
		e := *findCatalogEntry(h.Get().GachaEntries, id)
		end := done + e.JumpstartHours*3600000
		for _, now := range []int64{done - 1, done, end - 1, end, end + 1} {
			if _, _, ok := masterdata.JumpstartWindow(e, u, now); ok != (now >= done && now < end) {
				t.Fatal("boundary", id, now)
			}
		}
		prior := store.CloneUserState(*u)
		prior.Tutorials[masterdata.LoadoutTutorial] = store.TutorialProgressState{ProgressPhase: masterdata.LoadoutTutorialDone, LatestVersion: e.StartDatetime - 1}
		if _, _, ok := masterdata.JumpstartWindow(e, &prior, e.StartDatetime); ok {
			t.Fatal("retroactive unlock", id)
		}
		e.EndDatetime = done + 1800000
		if _, err := h.Get().GachaHandler.HandleDraw(u, e, e.PricePhases[0].PhaseId, 1); err == nil {
			t.Fatal("closed payment", id)
		}
	}
	setClock(t, done+24*3600000)
	check(false, true)
	setClock(t, done+48*3600000)
	check(false, false)
	if u.Gem.PaidGem != 10000 || u.ConsumableItems[2003] != 0 {
		t.Fatal("balance changed")
	}
}

// The three 48-hour revisions are exclusive by tutorial timestamp.
// They share neither stock nor unlock state in Everything Open.
func TestEarlyJumpstartSummons(t *testing.T) {
	es, h := catalogById(t)
	var u store.UserState
	u.EnsureMaps()
	u.Gem.FreeGem = 10000
	for _, id := range []int32{42, 411} {
		e, ok := es[id]
		bp := h.Pool.BannerPools[id]
		if japaneseMaster(t) {
			if _, content := es[9100001]; content {
				if !ok || bp == nil || e.InformationId != 0 || e.PoolThrough != map[int32]int64{42: 1623031200000, 411: 1662688800000}[id] || e.JumpstartHours != 48 || e.MaxDraws != 10 {
					t.Fatal("JP launch terms", id)
				}
			} else if ok || bp != nil {
				t.Fatal("Global-only", id)
			}
			continue
		}
		if !ok || e.JumpstartHours != 48 || e.JumpstartUntil != 0 || e.MaxDraws != 10 || e.BannerAssetName != fmt.Sprintf("limited_%d", id) || len(e.PricePhases) != 1 || e.GachaAutoResetType != model.GachaAutoResetNone || e.MedalConsumableItemId != 0 || bp == nil || len(bp.Featured) != 0 {
			t.Fatal("entry", id)
		}
		p := e.PricePhases[0]
		if p.Price != 3000 || p.DrawCount != 10 || p.LimitExecCount != 1 || !masterdata.TotalLimit(p.PhaseId) || p.PriceType != model.PriceTypePaidGem || p.FixedRarityMin != model.RaritySSRare || p.FixedCount != 1 {
			t.Fatal("phase", id, p)
		}
		count := 13
		if id == 411 {
			count = 44
		}
		rates := japaneseRates(p, bp, h.Pool, true)
		if len(rates) != count {
			t.Fatal("candidate count", id, len(rates))
		}
		eligible := map[int32]bool{}
		for _, r := range rates {
			if r.featured || r.item.PossessionType != int32(model.PossessionTypeCostume) || r.item.RarityType != model.RaritySSRare || eligible[r.item.PossessionId] || math.Abs(r.percent-100/float64(count)) > 1e-7 {
				t.Fatal("slot ten", id, r)
			}
			eligible[r.item.PossessionId] = true
		}
		for _, r := range japaneseRates(p, bp, h.Pool, false) {
			if r.featured || r.item.PossessionId == 34027 {
				t.Fatal("regular slots", id, r)
			}
		}
		pairs := map[int32]int32{33000: 330001, 34001: 340121, 35006: 350121}
		if id == 411 {
			pairs = map[int32]int32{34027: 340491, 34026: 340461, 33013: 330321}
		}
		if len(e.PromotionItems) != 3 {
			t.Fatal("missing cards", id)
		}
		for _, c := range e.PromotionItems {
			if !eligible[c.PossessionId] || pairs[c.PossessionId] == 0 || h.Pool.CostumeWeaponMap[c.PossessionId] != pairs[c.PossessionId] || c.IsTarget {
				t.Fatal("illustration", id, c)
			}
		}
		u.Gem.PaidGem = 0
		if _, err := h.HandleDraw(&u, e, p.PhaseId, 1); err == nil || u.Gem.FreeGem != 10000 {
			t.Fatal("free gems", id)
		}
		u.Gem.PaidGem = 9000
		if _, err := h.HandleDraw(&u, e, p.PhaseId+1, 1); err == nil {
			t.Fatal("wrong phase", id)
		}
		if _, err := h.HandleDraw(&u, e, p.PhaseId, 2); err == nil {
			t.Fatal("batch", id)
		}
		out, err := h.HandleDraw(&u, e, p.PhaseId, 1)
		if err != nil || len(out.Items) != 10 || !eligible[out.Items[9].PossessionId] || out.MedalBonus != 0 {
			t.Fatal("draw", id, err)
		}
		st := u.Ext.GachaExec[p.PhaseId]
		st.Day -= 86400000
		u.Ext.GachaExec[p.PhaseId] = st
		if _, err := h.HandleDraw(&u, e, p.PhaseId, 1); err == nil || u.Gem.PaidGem != 6000 || u.Gem.FreeGem != 10000 {
			t.Fatal("limit", id)
		}
		if u.ConsumableItems[2003] != map[int32]int32{42: 0, 411: 50}[id] {
			t.Fatal("skip tickets", id)
		}
	}
}

func TestEarlyJumpstartRefresh(t *testing.T) {
	es, h := catalogById(t)
	if japaneseMaster(t) {
		t.Skip("Global only")
	}
	const changed = int64(1637285400000)
	e := es[42]
	for _, when := range []int64{changed - 1, changed, 1662688800000} {
		bp := h.Pool.BannerPools[42].AsOf(when)
		expected := map[int32]int32{32000: 40, 32003: 40, 33000: 40, 33002: 40, 34001: 40, 34002: 40, 34003: 40, 34005: 40, 35001: 40, 35003: 40, 22000: 30, 22001: 30, 23000: 30, 23001: 30, 24000: 30, 24001: 30, 24002: 30, 25000: 30, 25001: 30}
		if when >= changed {
			for c, w := range map[int32]int32{31004: 310191, 32004: 320051, 35006: 350121, 21000: 210161, 22002: 220051} {
				if h.Pool.CostumeWeaponMap[c] != w {
					t.Fatal("notice 175 weapon", c)
				}
				expected[c] = int32(c/10000+1) * 10
			}
		}
		for stars, items := range bp.CostumesByRarity {
			for _, it := range items {
				if expected[it.PossessionId] != stars {
					t.Fatal("unexpected costume", when, it)
				}
				delete(expected, it.PossessionId)
			}
		}
		if len(expected) > 0 {
			t.Fatal("missing", when, expected)
		}
		for _, items := range bp.WeaponsByRarity {
			for _, it := range items {
				if it.Since > e.PoolThrough {
					t.Fatal("late weapon", it)
				}
			}
		}
	}
}

func TestEarlyJumpstartHandover(t *testing.T) {
	const hour = int64(3600000)
	for _, v := range []struct {
		before, after int32
		at            int64
	}{{42, 411, 1662688800000}, {411, 492, 1680487200000}} {
		setClock(t, v.at+hour)
		h, users := harness(t)
		if japaneseMaster(t) {
			t.Skip("Global only")
		}
		server := NewGachaServiceServer(users, users, h)
		ctx := context.Background()
		u := &users.user
		u.EnsureMaps()
		u.Gem.PaidGem = 10000
		for _, done := range []int64{0, v.at - 48*hour, v.at - 1, v.at, v.at + 2*hour} {
			u.Tutorials[masterdata.LoadoutTutorial] = store.TutorialProgressState{ProgressPhase: masterdata.LoadoutTutorialDone, LatestVersion: done}
			res, err := server.GetGacha(ctx, &pb.GetGachaRequest{GachaId: []int32{42, 411, 492}})
			if err != nil {
				t.Fatal(err)
			}
			list, err := server.GetGachaList(ctx, &pb.GetGachaListRequest{GachaLabelType: []int32{model.GachaLabelPremium}})
			if err != nil {
				t.Fatal(err)
			}
			wanted := int32(0)
			if done == v.at-1 {
				wanted = v.before
			}
			if done == v.at {
				wanted = v.after
			}
			for _, id := range []int32{42, 411, 492} {
				present := false
				for _, g := range list.Gacha {
					if g.GachaId == id {
						present = true
					}
				}
				g := res.Gacha[id]
				if present != (id == wanted) || (g != nil) != present {
					t.Fatal("visibility", done, id, wanted)
				}
				e := findCatalogEntry(h.Get().GachaEntries, id)
				if present {
					if g.StartDatetime.AsTime().UnixMilli() != done || g.EndDatetime.AsTime().UnixMilli() != done+48*hour {
						t.Fatal("partial timer", id)
					}
					for _, now := range []int64{done, done + 48*hour - 1, done + 48*hour} {
						if _, _, ok := masterdata.JumpstartWindow(*e, u, now); ok != (now < done+48*hour) {
							t.Fatal("expiry", id, now)
						}
					}
				} else {
					if _, err := server.Draw(ctx, &pb.DrawRequest{GachaId: id, GachaPricePhaseId: e.PricePhases[0].PhaseId, ExecCount: 1}); err == nil || u.Gem.PaidGem != 10000 {
						t.Fatal("cached button", id)
					}
				}
			}
		}
	}
}

func TestFreeFestivalSummons(t *testing.T) {
	es, h := catalogById(t)
	e, ok := es[65]
	bp := h.Pool.BannerPools[65]
	if japaneseMaster(t) {
		if _, content := es[9100001]; content {
			for _, id := range []int32{59, 65} {
				entry := es[id]
				if entry.PoolThrough != 1629252000000 || entry.InformationId != 0 || entry.MedalConsumableItemId != 8007 || len(entry.PricePhases) == 0 {
					t.Fatal("JP festival", id)
				}
				for _, p := range entry.PricePhases {
					r, _ := masterdata.PhaseRuleFor(p.PhaseId)
					if r.Rate != 2 || (id == 65 && (p.Price != 0 || p.DrawCount != 10 || !masterdata.TotalLimit(p.PhaseId))) {
						t.Fatal("JP festival phase", p)
					}
				}
			}
		} else if ok || bp != nil {
			t.Fatal("Global-only offer leaked into Japan")
		}
		return
	}
	if !ok || bp == nil || len(bp.Featured) != 0 || len(e.PricePhases) != 1 || e.MaxDraws != 10 || e.GachaAutoResetType != model.GachaAutoResetNone || e.InformationId != 1500000065 || e.BannerAssetName != "limited_65" {
		t.Fatal("free festival entry")
	}
	if e.MedalConsumableItemId != 8007 || es[59].MedalConsumableItemId != 8007 || len(es[59].PricePhases) != 4 || e.PoolThrough != 1629338400000 {
		t.Fatal("shared exchange or regular offer")
	}
	p := e.PricePhases[0]
	rule, ok := masterdata.PhaseRuleFor(p.PhaseId)
	if !ok || p.Price != 0 || p.DrawCount != 10 || p.LimitExecCount != 1 || !masterdata.TotalLimit(p.PhaseId) || rule.Rate != 2 || p.FixedCount != 1 || p.FixedRarityMin != model.RaritySRare {
		t.Fatal("festival terms", p)
	}
	pairs := map[int32]int32{34013: 340281, 32007: 320171, 34014: 340291, 33007: 330191}
	if len(e.PromotionItems) != len(pairs) {
		t.Fatal("missing illustrated characters")
	}
	for _, card := range e.PromotionItems {
		if card.IsTarget || pairs[card.PossessionId] == 0 || pairs[card.PossessionId] != h.Pool.CostumeWeaponMap[card.PossessionId] {
			t.Fatal("illustration", card)
		}
	}
	for _, fixed := range []bool{false, true} {
		var sum, four, weight float64
		roster := map[int32]bool{}
		for _, r := range japaneseRates(p, bp, h.Pool, fixed) {
			if r.featured || r.percent <= 0 || (fixed && r.item.RarityType < model.RaritySRare) || r.item.Since > e.PoolThrough {
				t.Fatal("invalid rate", r)
			}
			sum += r.percent
			if r.item.RarityType != model.RaritySSRare {
				continue
			}
			four += r.percent
			if r.item.PossessionType == int32(model.PossessionTypeCostume) {
				if weight != 0 && math.Abs(weight-r.percent) > 1e-7 {
					t.Fatal("unexpected rate up", r)
				}
				weight = r.percent
				roster[r.item.PossessionId] = true
			}
		}
		if len(roster) != 13 || math.Abs(sum-100) > 1e-6 || (!fixed && math.Abs(four-10) > 0.01) {
			t.Fatal("rates", fixed, roster, four, sum)
		}
		for _, id := range []int32{32000, 32003, 33000, 33002, 34002, 34003, 34005, 35001, 35003, 34013, 32007, 34014, 33007} {
			if !roster[id] {
				t.Fatal("missing costume", id)
			}
		}
	}
	var u store.UserState
	u.EnsureMaps()
	if _, err := h.HandleDraw(&u, e, p.PhaseId, 2); err == nil {
		t.Fatal("batch allowed")
	}
	out, err := h.HandleDraw(&u, e, p.PhaseId, 1)
	if err != nil || len(out.Items) != 10 || out.Items[9].RarityType < model.RaritySRare || out.MedalBonus != 10 || u.ConsumableItems[8007] != 10 {
		t.Fatal("free draw", err)
	}
	st := u.Ext.GachaExec[p.PhaseId]
	st.Day -= 86400000
	u.Ext.GachaExec[p.PhaseId] = st
	if _, err := h.HandleDraw(&u, e, p.PhaseId, 1); err == nil || u.ConsumableItems[8007] != 10 || u.Gacha.BannerStates[59].DrawCount != 0 || u.Gem.FreeGem != 0 || u.Gem.PaidGem != 0 {
		t.Fatal("free use reset or regular stock changed")
	}
}

// "Previously released Abyssal characters can only appear in Step 1", and
// the step's tenth slot has no featured rate (notice 1405 and its like). The
// Rates page lists each step, so the later steps do not show them.
func TestAbyssalMultiStepRates(t *testing.T) {
	es, h := catalogById(t)
	old := bunkerHolder
	bunkerHolder = loadMaster(t)
	t.Cleanup(func() { bunkerHolder = old })
	// Both original catalogs use these IDs, in release order. Each adds
	// one character to the first step's guaranteed set.
	for n, id := range []int32{570001, 584001, 590001, 602001, 603001, 609001} {
		abyssal := 14 + n
		e, bp := es[id], h.Pool.BannerPools[id]
		if bp == nil || len(e.PricePhases) != 4 {
			t.Fatal("summon", id)
		}
		set := map[int32]bool{}
		first, _ := masterdata.PhaseRuleFor(e.PricePhases[0].PhaseId)
		for _, c := range first.Set {
			set[c] = true
		}
		for i, p := range e.PricePhases {
			earlier, plain := 0, 0
			for _, r := range japaneseRates(p, bp, h.Pool, false) {
				if r.item.RarityType != model.RaritySSRare || r.featured {
					continue
				}
				plain++
				if r.item.PossessionType == int32(model.PossessionTypeCostume) && set[r.item.PossessionId] {
					earlier++
				}
			}
			if i == 0 && (earlier != abyssal-1 || plain <= earlier) || i > 0 && plain != 0 {
				t.Fatal("regular slots", id, i+1, earlier, plain)
			}
			slot := japaneseRates(p, bp, h.Pool, true)
			switch i {
			case 0:
				if len(slot) != abyssal {
					t.Fatal("step 1 slot", id, len(slot))
				}
				for _, r := range slot {
					if !set[r.item.PossessionId] || math.Abs(r.percent-100/float64(abyssal)) > 1e-7 {
						t.Fatal("step 1 slot", id, r)
					}
				}
			case 3:
				if len(slot) != 1 || !slot[0].featured || !set[slot[0].item.PossessionId] || math.Abs(slot[0].percent-100) > 1e-7 {
					t.Fatal("step 4 slot", id, slot)
				}
			}
		}
		for _, lang := range []string{"en", "ja"} {
			page := httptest.NewRecorder()
			path := fmt.Sprintf("/web/%s/gacha-details?gachaId=%d&tab=Rate", lang, id)
			serveGachaDetailsPage(page, httptest.NewRequest("GET", path, nil))
			if body := page.Body.String(); page.Code != 200 || strings.Count(body, "<details>") < 7 || !strings.Contains(body, "Step 4") {
				t.Fatal("rates page", lang, id, page.Code, strings.Count(body, "<details>"))
			}
		}
	}
}

func TestCountdownDailyOffers(t *testing.T) {
	es, h := catalogById(t)
	japan := japaneseMaster(t)
	var u store.UserState
	u.EnsureMaps()
	for _, id := range []int32{162, 499, 500} {
		e, ok := es[id]
		if !ok || len(e.PricePhases) != 1 || e.JapanDaily != japan || e.GachaAutoResetType != model.GachaAutoResetDaily {
			t.Fatal("daily terms", id)
		}
		p := e.PricePhases[0]
		bp := h.Pool.BannerPools[id]
		if p.Price != 0 || p.FixedRarityMin != model.RaritySRare || p.FixedCount != 1 || p.LimitExecCount != 1 || masterdata.TotalLimit(p.PhaseId) || len(bp.Featured) != 0 {
			t.Fatal("price, minimum or stock", id, p)
		}
		if _, err := h.HandleDraw(&u, e, p.PhaseId, 2); err == nil {
			t.Fatal("accepted batch", id)
		}
		if _, err := h.HandleDraw(&u, e, p.PhaseId+1, 1); err == nil {
			t.Fatal("accepted wrong phase", id)
		}
		for _, fixed := range []bool{false, true} {
			if !fixed && id == 162 {
				continue
			}
			total, four, chars := 0.0, 0.0, 0
			eligible := map[int32]bool{}
			for _, rate := range japaneseRates(p, bp, h.Pool, fixed) {
				it := rate.item
				if rate.featured || it.Since > e.PoolThrough || rate.percent <= 0 || fixed && it.RarityType < model.RaritySRare {
					t.Fatal("unexpected rate", id, it)
				}
				if id == 162 && it.PossessionType != int32(model.PossessionTypeWeapon) {
					t.Fatal("weapon only", it)
				}
				eligible[it.PossessionId] = true
				total += rate.percent
				if it.RarityType == model.RaritySSRare {
					four += rate.percent
					if it.PossessionType == int32(model.PossessionTypeCostume) {
						if (id == 499) != (it.CharacterId < 1020) || h.Pool.CostumeWeaponMap[it.PossessionId] == 0 {
							t.Fatal("wrong story", id, it)
						}
						chars++
					}
				}
			}
			if math.Abs(total-100) > 1e-6 || chars != map[int32]int{162: 0, 499: 41, 500: 8}[id] || eligible[34038] {
				t.Fatal("pool", id, total, four, chars)
			}
			if id == 162 {
				for _, wid := range h.Pool.CostumeWeaponMap {
					if eligible[wid] {
						t.Fatal("character weapon", wid)
					}
				}
				for _, card := range e.PromotionItems {
					if !eligible[card.PossessionId] {
						t.Fatal("illustrated weapon missing", card)
					}
				}
			}
		}
	}
	use := func(id int32, allowed bool) {
		t.Helper()
		e := es[id]
		p := e.PricePhases[0]
		if buildProtoPricePhases(e, nil, &u)[0].IsEnabled != allowed {
			t.Fatal("picker stock", id, allowed)
		}
		out, err := h.HandleDraw(&u, e, p.PhaseId, 1)
		if allowed != (err == nil) {
			t.Fatal("execution", id, allowed, err)
		}
		if allowed && (len(out.Items) != int(p.DrawCount) || out.Items[len(out.Items)-1].RarityType < model.RaritySRare) {
			t.Fatal("wrong size or minimum", id)
		}
	}
	for day := 0; day < 11; day++ {
		id := int32(499)
		if day >= 5 {
			id = 500
		}
		use(162, true)
		use(162, false)
		use(id, true)
		use(499, false)
		use(500, false)
		for key, state := range u.Ext.GachaExec {
			state.Day -= 86400000
			u.Ext.GachaExec[key] = state
		}
	}
	use(499, false)
	use(500, false)
	use(162, true)
	if u.Gem.PaidGem != 0 || u.Gem.FreeGem != 0 || u.Gacha.BannerStates[499].DrawCount != 50 || u.Gacha.BannerStates[500].DrawCount != 60 {
		t.Fatal("balances or shared count")
	}
}

func TestCountdownJapanesePools(t *testing.T) {
	es, h := catalogById(t)
	if !japaneseMaster(t) {
		t.Skip("Japanese selection")
	}
	if _, ok := es[9100137]; !ok {
		t.Skip("pristine master")
	}
	for _, id := range []int32{136, 9100137, 56, 68, 77, 79, 92, 110, 120} {
		e := es[id]
		if e.PoolThrough == 0 || len(e.PricePhases) == 0 {
			t.Fatal("no dated pool", id)
		}
		p := e.PricePhases[0]
		bp := h.Pool.BannerPools[id]
		water := id == 136 || id == 9100137
		if !masterdata.TotalLimit(p.PhaseId) || (!water && p.LimitExecCount != 5) {
			t.Fatal("campaign stock", id)
		}
		for _, fixed := range []bool{false, true} {
			rates := japaneseRates(p, bp, h.Pool, fixed)
			total := 0.0
			for _, r := range rates {
				if r.item.Since > e.PoolThrough || (!water && r.item.RarityType == model.RaritySSRare && !r.featured) {
					t.Fatal("ineligible result", id, r)
				}
				total += r.percent
			}
			if math.Abs(total-100) > 1e-6 || (water && fixed && len(rates) != 5) {
				t.Fatal("slot distribution", id, total, len(rates))
			}
		}
	}
}
