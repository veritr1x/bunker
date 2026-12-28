package gacha

import (
	"maps"
	"os"
	"slices"
	"strings"
	"testing"

	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/masterdata/memorydb"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/utils"
)

// Run with a generated calendar, in a fresh process for each master.
func TestCalendarVariationBoxes(t *testing.T) {
	checkVariationBoxes(t, os.Getenv("REINCOMP_TEST_CALENDAR"), false)
}

func TestOpenVariationBoxes(t *testing.T) {
	checkVariationBoxes(t, os.Getenv("BUNKER_TEST_OPEN_MASTER"), true)
}

func checkVariationBoxes(t *testing.T, path string, latest bool) {
	t.Helper()
	if path == "" {
		t.Skip("requires a generated regional master")
	}
	if err := memorydb.Init(path); err != nil {
		t.Fatal(err)
	}
	catalog := map[int32]store.GachaCatalogEntry{}
	for _, e := range masterdata.AddEventSummons(nil) {
		catalog[e.GachaId] = e
	}
	routes, err := utils.ReadTable[masterdata.EntityMPossessionAcquisitionRoute]("m_possession_acquisition_route")
	if err != nil {
		t.Fatal(err)
	}
	type key = variationKey
	want := map[int32]map[key]bool{}
	for _, r := range routes {
		if r.AcquisitionRouteType != 3 {
			continue
		}
		if r.RouteId >= 300001 && r.RouteId <= 340005 && strings.HasPrefix(r.RelationValue, "2/event_") {
			base := r.RouteId - r.RouteId%10 + 1
			box, ok := catalog[base]
			if !ok || box.StartDatetime != r.StartDatetime || box.EndDatetime != r.EndDatetime {
				t.Fatalf("level %d acquisition dates do not match box %d", r.RouteId, base)
			}
			ev, _, ok := masterdata.EventSummonFor(base)
			art := strings.Split(r.RelationValue, "/")[1]
			if !ok || int(r.RouteId-base) >= len(ev.Assets) || ev.Assets[r.RouteId-base] != art || box.BannerAssetName != ev.Assets[0] {
				t.Fatalf("level %d should show %s in box %d", r.RouteId, art, base)
			}
		}
		if want[r.RouteId] == nil {
			want[r.RouteId] = map[key]bool{}
		}
		want[r.RouteId][key{r.PossessionType, r.PossessionId}] = true
	}
	if latest {
		for _, base := range []int32{300001, 301001, 317001, 317011, 317021, 319001, 319011, 319021} {
			if _, ok := catalog[base]; ok {
				t.Fatalf("first-run box %d in Everything", base)
			}
		}
		links, err := utils.ReadTable[masterdata.EntityMEventQuestLink]("m_event_quest_link")
		if err != nil {
			t.Fatal(err)
		}
		for _, link := range links {
			if link.EventQuestLinkId == 7 {
				checkVariationTiers(t, catalog, want, link.PossessionId == 11, true)
				return
			}
		}
		t.Fatal("missing regional event link")
	}
	user := store.SeedUserState(1, "u", 0, model.DefaultPlatform)
	user.Gacha.BannerStates[329001] = store.GachaBannerState{BoxNumber: 4, BoxDrewCounts: map[int32]int32{0: 1}}
	h := testHandler()
	total := 0
	for _, spec := range []struct{ base, chapter, ticket, levels int32 }{
		{300001, 300, 1007, 7}, {301001, 301, 6001, 7},
		{317001, 317, 6029, 7}, {317011, 317, 6030, 8}, {317021, 317, 6031, 4},
		{319001, 317, 6029, 4}, {319011, 317, 6030, 4}, {319021, 317, 6031, 3},
	} {
		entry := catalog[spec.base]
		if entry.InformationId == 0 {
			t.Fatalf("no notice for box %d", spec.base)
		}
		box, _, ok := masterdata.EventSummonFor(spec.base)
		if !ok || !box.OwnPool || len(box.Levels) != int(spec.levels) || len(entry.PricePhases) != 2 || entry.PricePhases[0].PriceId != spec.ticket || entry.PricePhases[1].PriceId != spec.ticket {
			t.Fatalf("box %d has incorrect levels or tickets", spec.base)
		}
		start := entry.StartDatetime
		if spec.chapter == 317 {
			days := int64(0)
			if spec.base >= 319001 {
				days = 7
			}
			if start != catalog[317001].StartDatetime+days*86400000 || entry.EndDatetime != catalog[317001].EndDatetime {
				t.Fatalf("box %d release", spec.base)
			}
		}
		ch, open, _ := masterdata.EventSummonRunAt(spec.base, start)
		if !open || ch != spec.chapter {
			t.Fatalf("box %d links to %d", spec.base, ch)
		}
		for _, at := range []int64{start - 1, entry.EndDatetime} {
			if _, open, _ := masterdata.EventSummonRunAt(spec.base, at); open {
				t.Fatalf("box %d open outside run", spec.base)
			}
		}
		clear(user.ConsumableItems)
		cost := int32(1)
		if spec.chapter == 317 {
			cost = 5
		}
		user.ConsumableItems[spec.ticket+1] = 50
		if _, err := h.HandleDraw(user, entry, entry.PricePhases[0].PhaseId, 1); err == nil {
			t.Fatal("accepted wrong ticket")
		}
		for i, phase := range entry.PricePhases {
			draws := []int32{1, 10}[i]
			if phase.DrawCount != draws || phase.Price != cost*draws || phase.RegularPrice != phase.Price {
				t.Fatalf("box %d phase %d price %d for %d draws", spec.base, i, phase.Price, phase.DrawCount)
			}
			user.ConsumableItems[spec.ticket] = phase.Price - 1
			if _, err := h.HandleDraw(user, entry, phase.PhaseId, 1); err == nil || user.ConsumableItems[spec.ticket] != phase.Price-1 {
				t.Fatalf("box %d accepted an underfunded draw or charged for it", spec.base)
			}
			user.ConsumableItems[spec.ticket] = phase.Price
			res, err := h.HandleDraw(user, entry, phase.PhaseId, 1)
			if err != nil || len(res.Items) != int(phase.DrawCount) {
				t.Fatalf("box %d draw: %v", spec.base, err)
			}
			if user.ConsumableItems[spec.ticket] != 0 || user.ConsumableItems[spec.ticket+1] != 50 {
				t.Fatal("incorrect ticket charge")
			}
		}
		for i, l := range box.Levels {
			id := box.Base + int32(i)
			got := map[key]bool{}
			stock := map[int32]int32{}
			targets := 0
			for j, p := range l.Items {
				slot := eventPrizeSlot(j, p)
				if stock[slot] != 0 || p.Stock <= 0 {
					t.Fatalf("invalid stock %d slot %d", id, slot)
				}
				stock[slot] = p.Stock
				got[key{p.Type, p.Id}] = true
				if p.Target {
					targets++
				}
			}
			for _, p := range l.Unlimited {
				got[key{p.Type, p.Id}] = true
			}
			if !maps.Equal(got, want[id]) || len(l.Unlimited) == 0 || len(stock) == 0 || (targets == 0 && i < len(box.Levels)-1) {
				t.Fatalf("level %d, %d prizes vs %d, %d targets", id, len(got), len(want[id]), targets)
			}
			total += len(got)
			bs := store.GachaBannerState{BoxNumber: int32(i + 1), BoxDrewCounts: stock}
			for _, p := range drawEventBox(&bs, box, []masterdata.BoxPrize{{Type: 5, Id: -1}}, 10) {
				if !got[key{p.PossessionType, p.PossessionId}] {
					t.Fatalf("level %d paid unlisted item %v", id, p)
				}
			}
			user.Gacha.BannerStates[box.Base] = bs
			if err := resetEventBox(user, box); err != nil {
				t.Fatal(err)
			}
		}
	}
	if bs := user.Gacha.BannerStates[329001]; bs.BoxNumber != 4 || bs.BoxDrewCounts[0] != 1 {
		t.Fatal("first run changed Aurora rerun progress")
	}
	rerunCost := int32(5) // Global; the Japanese price of these sets is unknown
	if total == 1505 {
		rerunCost = 1
	}
	for id, ticket := range map[int32]int32{329001: 6055, 331001: 6061, 324001: 6042} {
		e := catalog[id]
		ch, open, _ := masterdata.EventSummonRunAt(id, e.StartDatetime)
		if !open || ch < 10000000 || len(e.PricePhases) != 2 || e.PricePhases[0].PriceId != ticket || e.PricePhases[0].Price != rerunCost {
			t.Fatalf("changed rerun %d", id)
		}
	}
	if total != 1514 && total != 1505 {
		t.Fatalf("%d level prizes", total)
	}
	checkRecordedStock(t, total == 1505)
	checkVariationTiers(t, catalog, want, total == 1505, false)
	t.Logf("8 boxes, 44 levels, %d level prizes", total)
}

type variationKey struct{ kind, id int32 }

func TestVariationCompanionAndDuplicate(t *testing.T) {
	user := store.SeedUserState(1, "u", 0, model.DefaultPlatform)
	h := testHandler()
	h.Granter.CompanionDuplicateExchange = map[int32][]store.DuplicateExchange{
		47: {{PossessionType: model.PossessionTypeConsumableItem, PossessionId: 2, Count: 100}},
	}
	// The Puppets rerun gives the original companion again.
	wins := []DrawnItem{{PossessionType: 3, PossessionId: 39, Count: 1},
		{PossessionType: 3, PossessionId: 47, Count: 1}, {PossessionType: 3, PossessionId: 47, Count: 1}}
	h.grantItems(user, wins, 1, 0)
	if len(user.Companions) != 2 || user.ConsumableItems[2] != 100 {
		t.Fatal("missing Variation companion or duplicate exchange")
	}
}

func checkVariationTiers(t *testing.T, catalog map[int32]store.GachaCatalogEntry, want map[int32]map[variationKey]bool, japanese, latest bool) {
	t.Helper()
	// The ticket columns are in original Bronze, Silver, Gold order.
	tickets := map[int32][]int32{
		302: {6002}, 303: {6003}, 304: {6004}, 305: {6005}, 306: {6006}, 307: {6007}, 308: {6008}, 309: {6009}, 310: {6010},
		311: {6011, 6012}, 312: {6013, 6014}, 313: {6015, 6016}, 314: {6017, 6018, 6019}, 315: {6020, 6021, 6022},
		316: {6023, 6024, 6025}, 318: {6026, 6027, 6028}, 321: {6033, 6034, 6035}, 322: {6036, 6037, 6038},
		323: {6039, 6040, 6041}, 324: {6042, 6043, 6044}, 325: {6046, 6047, 6048}, 327: {6049, 6050, 6051},
		328: {6052, 6053, 6054}, 329: {6055, 6056, 6057}, 330: {6058, 6059, 6060}, 331: {6061, 6062, 6063},
		332: {6065}, 333: {6066}, 334: {6066}, 335: {6066}, 336: {6067}, 337: {6068}, 338: {6068}, 339: {6070}, 340: {6071},
	}
	// Guide denominators, including optional rewards. 332 excludes the
	// unsupported Ruby win and places Adamant in the level both masters list.
	totals := map[int32]int32{303: 203, 304: 211, 305: 211, 329: 544, 331: 372, 332: 115, 333: 155, 334: 94, 335: 98, 336: 156, 337: 156, 338: 110, 339: 156, 340: 156}
	user := store.SeedUserState(1, "u", 0, model.DefaultPlatform)
	h := testHandler()
	weights := make(map[int32]int32)
	for _, p := range masterdata.EventSummonUnlimited() {
		if p.Type == 5 {
			weights[p.Id] = p.Weight
		}
	}
	boxes, levels := 0, 0
	for set, ids := range tickets {
		var handbooks, stock int32
		cost := int32(1)
		switch set {
		case 312, 313, 314, 315, 316, 318, 321:
			cost = 5
		case 322, 323, 324, 325, 327, 328, 329, 330, 331:
			if !japanese {
				cost = 5
			}
		}
		for color, ticket := range ids {
			base := set*1000 + int32(color)*10 + 1
			entry := catalog[base]
			box, _, ok := masterdata.EventSummonFor(base)
			count := []int{7, 8, 4}[color]
			if set == 311 && color == 1 {
				count = 6
			}
			if set >= 332 {
				count = 5
			}
			if !ok || !box.OwnPool || len(box.Levels) != count || len(box.Tickets) != 1 || box.Tickets[0] != ticket || len(entry.PricePhases) != 2 {
				t.Fatalf("incorrect tier %d", base)
			}
			if _, _, ok := masterdata.EventSummonFor(base + int32(count)); ok {
				t.Fatalf("extra level in %d", base)
			}
			parent := catalog[set*1000+1]
			if entry.StartDatetime != parent.StartDatetime || entry.EndDatetime != parent.EndDatetime {
				t.Fatalf("tier window %d", base)
			}
			chapter := box.Chapter
			if !latest && (set == 324 || set == 329 || set == 331) {
				chapter += 10_000_000
			}
			if ch, open, _ := masterdata.EventSummonRunAt(base, entry.StartDatetime); !open || ch != chapter {
				t.Fatalf("tier %d links to %d, want %d", base, ch, chapter)
			}
			if set >= 316 && entry.InformationId == 0 {
				t.Fatalf("missing archived notice for %d", base)
			}
			if delay := map[int32]int64{334: 7, 335: 14, 338: 14}[set]; delay != 0 && entry.StartDatetime != catalog[box.Chapter*1000+1].StartDatetime+delay*86400000 {
				t.Fatalf("volume start %d", base)
			}
			clear(user.ConsumableItems)
			bronze := set*1000 + 1
			if color > 0 {
				user.Gacha.BannerStates[bronze] = store.GachaBannerState{
					BoxNumber: 4, DrawCount: 86, BoxDrewCounts: map[int32]int32{2: 6},
				}
			}
			for i, phase := range entry.PricePhases {
				draws := []int32{1, 10}[i]
				if phase.PriceId != ticket || phase.Price != cost*draws || phase.RegularPrice != phase.Price || phase.DrawCount != draws {
					t.Fatalf("price %d %+v", base, phase)
				}
				user.ConsumableItems[ticket] = phase.Price - 1
				if _, err := h.HandleDraw(user, entry, phase.PhaseId, 1); err == nil || user.ConsumableItems[ticket] != phase.Price-1 {
					t.Fatalf("underfunded draw %d", base)
				}
				user.ConsumableItems[ticket] = phase.Price
				result, err := h.HandleDraw(user, entry, phase.PhaseId, 1)
				if err != nil || len(result.Items) != int(draws) || user.ConsumableItems[ticket] != 0 {
					t.Fatalf("draw %d %v", base, err)
				}
			}
			if color > 0 {
				old := user.Gacha.BannerStates[bronze]
				if old.BoxNumber != 4 || old.DrawCount != 86 || old.BoxDrewCounts[2] != 6 || user.Gacha.BannerStates[base].DrawCount != 11 {
					t.Fatalf("ticket %d changed the shared save", ticket)
				}
			}
			for i, l := range box.Levels {
				id := base + int32(i)
				levels++
				chance := .35
				if i+1 == count && set != 332 {
					chance = .30
				}
				if l.Chance != chance || len(l.Unlimited) == 0 || len(l.Items) == 0 {
					t.Fatalf("invalid pools %d", id)
				}
				got := map[variationKey]bool{}
				bs := store.GachaBannerState{BoxNumber: int32(i + 1), BoxDrewCounts: map[int32]int32{}}
				if EventCanAdvance(bs, box) {
					t.Fatalf("empty level %d", id)
				}
				for j, p := range l.Items {
					slot := eventPrizeSlot(j, p)
					if p.Count <= 0 || p.Stock <= 0 || bs.BoxDrewCounts[slot] != 0 || p.Target && !p.Main {
						t.Fatalf("invalid prize %d %+v", id, p)
					}
					bs.BoxDrewCounts[slot] = p.Stock
					got[variationKey{p.Type, p.Id}] = true
					if p.Main {
						stock += p.Stock
					}
					if p.Type == 5 && p.Id == 311003 {
						handbooks += p.Count * p.Stock
					}
				}
				for _, p := range l.Unlimited {
					if w, ok := weights[p.Id]; ok && p.Type == 5 && p.Weight != w {
						t.Fatalf("changed shared weight at %d for %d", id, p.Id)
					}
					got[variationKey{p.Type, p.Id}] = true
				}
				if !maps.Equal(got, want[id]) || len(got) != len(l.Items)+len(l.Unlimited) {
					t.Fatalf("wrong or duplicate prize at %d", id)
				}
				user.Gacha.BannerStates[base] = bs
				if err := resetEventBox(user, box); err != nil || user.Gacha.BannerStates[base].BoxNumber != int32(min(i+2, count)) {
					t.Fatalf("reset %d: %v", id, err)
				}
			}
			boxes++
		}
		expected := totals[set]
		if set >= 316 && set <= 330 && expected == 0 {
			expected = 541
		}
		if expected != 0 && stock != expected {
			t.Fatalf("set %d featured stock %d, want %d", set, stock, expected)
		}
		expected = 10
		if set >= 316 && set != 334 && set != 335 && set != 338 {
			expected = 20
		}
		if handbooks != expected {
			t.Fatalf("set %d has %d handbooks, want %d", set, handbooks, expected)
		}
	}
	if boxes != 66 || levels != 417 {
		t.Fatalf("%d boxes %d levels", boxes, levels)
	}
	checkEarlyPanels(t)
	t.Logf("Verified %d Variation tiers and %d levels", boxes, levels)
	checkVariationUpgrade(t, japanese, latest)
}

// Bronze levels 3 to 6 of the 2021-22 volumes and the first Silver box, as
// stack size and winning draws in the order of the recorded panels.
func checkEarlyPanels(t *testing.T) {
	t.Helper()
	type panel [][2]int32
	slabs := panel{{1, 1}, {1, 1}, {10, 1}, {10, 5}, {10, 10}}
	middle := panel{{1, 1}, {1, 2}, {10, 10}, {1, 1}, {1, 5}}
	single := []panel{slabs, middle, middle, {{1, 5}, {10, 10}, {1, 1}, {1, 5}, {1, 100}}}
	// From 312 one draw costs five tickets and pays the stacks together.
	slabs = panel{{1, 1}, {1, 1}, {10, 1}, {50, 1}, {50, 2}}
	middle5 := panel{{1, 1}, {1, 2}, {50, 2}, {1, 1}, {5, 1}}
	stacked := []panel{slabs, middle5, middle5, {{1, 5}, {50, 2}, {1, 1}, {5, 1}, {5, 20}}}
	want := map[int32]panel{
		306003: {{1, 1}, {1, 1}, {10, 10}, {1, 1}, {1, 5}}, 306004: middle, 306005: middle,
		306006: {{1, 5}, {1, 10}, {10, 10}, {1, 1}, {1, 5}},
		311011: {{10, 5}, {10, 7}, {10, 3}}, 311012: {{10, 5}, {10, 10}, {15, 10}},
		311013: {{10, 5}, {10, 10}, {20, 10}}, 311014: {{10, 5}, {10, 10}, {20, 10}, {1, 1}},
		311015: {{10, 5}, {10, 13}, {20, 10}, {1, 2}}, 311016: {{5, 5}, {5000, 10}},
	}
	for set := int32(307); set <= 315; set++ {
		row := single
		if set >= 312 {
			row = stacked
		}
		for i, p := range row {
			want[set*1000+3+int32(i)] = p
		}
	}
	for id, p := range want {
		box, n, _ := masterdata.EventSummonFor(id)
		var got panel
		for _, item := range box.Levels[n-1].Items {
			if item.Main {
				got = append(got, [2]int32{item.Count, item.Stock})
				required := item.Type == 2 || item.Id == 311003 || item.Id == 401003 || id > 311010 && id < 311020
				if item.Target != required {
					t.Fatalf("level %d badge on %d", id, item.Id)
				}
			}
		}
		if !slices.Equal(got, p) {
			t.Fatalf("level %d shows %v, want %v", id, got, p)
		}
	}
}

func checkVariationUpgrade(t *testing.T, japanese, latest bool) {
	t.Helper()
	find := func(id, kind, item int32) masterdata.BoxPrize {
		t.Helper()
		box, n, _ := masterdata.EventSummonFor(id)
		for _, p := range box.Levels[n-1].Items {
			if p.Type == kind && p.Id == item && p.Main {
				return p
			}
		}
		t.Fatalf("%d lacks %d/%d", id, kind, item)
		return masterdata.BoxPrize{}
	}
	medals := map[int32]int32{304: 7004, 305: 7005, 306: 7006, 307: 7007, 308: 7008, 309: 7009, 311: 7010, 312: 7011, 313: 7012, 315: 7013, 316: 7015, 318: 7016}
	if japanese {
		medals = map[int32]int32{304: 7001, 305: 7002, 306: 7004, 307: 7005, 308: 7006, 309: 7007, 310: 7008, 311: 7009, 312: 7010, 313: 7011, 314: 7012, 315: 7013, 316: 7015, 318: 7016}
	}
	for set, item := range medals {
		for n := int32(1); n <= 2; n++ {
			find(set*1000+n, 6, item)
		}
	}
	for _, id := range []int32{321015, 321016} {
		find(id, 5, 200004)
	}
	find(315001, 3, 39)
	if !latest {
		find(317001, 3, 47)
	}
	find(324001, 3, 47)
	find(324002, 5, 312026)
	find(324004, 5, 321007)
	find(334004, 14, 79100832)
	if p := find(335004, 5, 315002); p.Count != 2 || p.Stock != 5 {
		t.Fatal("Nelgel Dark Karma Stone stacks")
	}
	if p := find(338004, 6, 1002); p.Stock != 3 {
		t.Fatal("Tempestuous premium tickets")
	}
	// The previous shared box stored a Heavy Black Crystal at index 0
	// and a slab at index 1. Only the matching slab can be exhausted.
	bs := store.GachaBannerState{BoxNumber: 2, BoxDrewCounts: map[int32]int32{0: 1, 1: 1}}
	if EventPrizeLeft(bs, 0, find(324002, 5, 312026)) != 1 || EventPrizeLeft(bs, 0, find(324002, 5, 401003)) != 0 {
		t.Fatal("rerun counter remap")
	}
	// Both old Karma Stone rows pay toward the same five wins.
	bs = store.GachaBannerState{BoxNumber: 4, BoxDrewCounts: map[int32]int32{0: 1, 2: 2}}
	if EventPrizeLeft(bs, 0, find(334004, 5, 315001)) != 2 {
		t.Fatal("lost earlier Karma Stones")
	}
	gold := find(332005, 6, 1)
	stamina := find(332005, 6, 3001)
	mage, _, _ := masterdata.EventSummonFor(332005)
	final := mage.Levels[4]
	user := store.SeedUserState(1, "u", 0, model.DefaultPlatform)
	for _, tc := range []struct{ level, goldSlot, staminaSlot, materialSlot int32 }{{5, 2, 3, 10}, {6, 1, 2, 9}, {7, 0, 1, 8}} {
		bs = store.GachaBannerState{BoxNumber: tc.level, BoxDrewCounts: map[int32]int32{
			tc.goldSlot: 12, tc.staminaSlot: 7, tc.materialSlot: 6, tc.materialSlot + 1: 4,
		}}
		if EventPrizeLeft(bs, 0, gold) != 9 || EventPrizeLeft(bs, 1, stamina) != 4 {
			t.Fatalf("level %d lost progress", tc.level)
		}
		for i, p := range final.Items {
			if p.Id == 100003 && EventPrizeLeft(bs, i, p) != p.Stock-6 {
				t.Fatalf("level %d misapplied material credit", tc.level)
			}
		}
		box := masterdata.EventSummon{Levels: []masterdata.EventLevel{{Chance: 1, Items: []masterdata.BoxPrize{gold}}}}
		got := drawEventBox(&bs, box, nil, 10)
		if len(got) != 9 || got[0].Count != 8000 || got[1].Count != 10000 || EventPrizeLeft(bs, 0, gold) != 0 {
			t.Fatalf("level %d repaid partial stack", tc.level)
		}
		for i, p := range final.Items {
			bs.BoxDrewCounts[eventPrizeSlot(i, p)] += EventPrizeLeft(bs, i, p)
		}
		user.Gacha.BannerStates[mage.Base] = bs
		if err := resetEventBox(user, mage); err != nil {
			t.Fatal(err)
		}
		fresh := user.Gacha.BannerStates[mage.Base]
		if fresh.BoxNumber != 5 || len(fresh.BoxDrewCounts) != 0 || EventCanAdvance(fresh, mage) {
			t.Fatalf("level %d did not replenish at level 5", tc.level)
		}
	}
}

// The original pickup counters give independent finite stock totals. An
// optional pickup contributes to the total without blocking level advancement.
func checkRecordedStock(t *testing.T, japanese bool) {
	t.Helper()
	expected := map[int32][]int32{
		317001: {11, 11, 14, 15, 7, 29, 9},
		317011: {12, 13, 16, 25, 28, 33, 43, 25},
		317021: {49, 73, 101, 55},
		319001: {13, 13, 13, 9},
		319011: {12, 13, 17, 25},
		319021: {49, 68, 55},
	}
	if japanese {
		expected[300001] = []int32{19, 20, 28, 29, 34, 19, 27}
		expected[301001] = []int32{19, 20, 28, 29, 34, 36}
		checkAuroraReplenishment(t)
	}
	for base, totals := range expected {
		box, _, _ := masterdata.EventSummonFor(base)
		for i, want := range totals {
			id := base + int32(i)
			l := box.Levels[i]
			bs := store.GachaBannerState{BoxNumber: int32(i + 1), BoxDrewCounts: map[int32]int32{}}
			count := int32(0)
			seen := map[[2]int32]bool{}
			for j, p := range l.Items {
				key := [2]int32{p.Type, p.Id}
				if seen[key] || p.Target && !p.Main {
					t.Fatalf("level %d duplicate pickup or hidden requirement %v", id, key)
				}
				if !p.Main {
					continue
				}
				seen[key] = true
				count += p.Stock
				required := true
				if id != 300007 && (base == 300001 || base == 301001) {
					required = p.Type == 2 || p.Id == 311003
				} else if id == 317005 && p.Id == 2001 {
					required = false
				}
				if required != p.Target {
					t.Fatalf("level %d target %v", id, p)
				}
				if p.Target {
					bs.BoxDrewCounts[eventPrizeSlot(j, p)] = p.Stock
				}
			}
			for _, p := range l.Unlimited {
				if seen[[2]int32{p.Type, p.Id}] {
					t.Fatalf("level %d unlimited pickup %v", id, p)
				}
			}
			if count != want {
				t.Fatalf("level %d pickup stock %d want %d", id, count, want)
			}
			if i+1 < len(box.Levels) && !EventCanAdvance(bs, box) {
				t.Fatalf("level %d optional prizes blocked progress", id)
			}
			if i+1 == len(box.Levels) && id != 300007 && len(bs.BoxDrewCounts) < len(l.Items) && EventCanAdvance(bs, box) {
				t.Fatalf("level %d replenished before empty", id)
			}
		}
	}
	check := func(id, kind, item, count, stock int32, main, target bool) masterdata.BoxPrize {
		t.Helper()
		box, num, ok := masterdata.EventSummonFor(id)
		if !ok {
			t.Fatalf("missing level %d", id)
		}
		for _, p := range box.Levels[num-1].Items {
			if p.Id == item && p.Type == kind {
				if p.Stock != stock || p.Count != count || p.Main != main || p.Target != target {
					t.Fatalf("level %d incorrect prize %+v", id, p)
				}
				return p
			}
		}
		t.Fatalf("level %d missing prize %d", id, item)
		return masterdata.BoxPrize{}
	}
	for i := int32(0); i < 2; i++ {
		check(317001+i, 6, 7017, 100, 1, true, true)
		if japanese {
			check(300001+i, 2, 250141, 1, 2+i, true, true)
			check(301001+i, 2, 220071, 1, 2+i, true, true)
		} else {
			p := check(300001+i, 6, 7009, 25, 5, false, false)
			checkPreviousPayout(t, p, 100, 25)
			check(301001+i, 6, 7010, 100, 1, true, true)
		}
	}
	for i := int32(0); i < 3; i++ {
		p := check(319001+i, 5, 501002, 5, 1, true, true)
		checkPreviousPayout(t, p, 1, 4)
	}
	check(319001, 5, 401003, 7, 1, true, true)
	check(319002, 5, 401003, 10, 1, true, true)
	check(319002, 5, 401002, 50, 1, true, true)
	check(317016, 5, 401002, 10, 13, true, true)
	check(317023, 5, 100004, 10, 50, true, true)
	check(319023, 6, 1, 5000, 50, true, true)
}

func checkAuroraReplenishment(t *testing.T) {
	t.Helper()
	box, _, _ := masterdata.EventSummonFor(300001)
	l := box.Levels[6]
	// Basis points from the untouched level's Details page in display order.
	bps := []int32{15, 45, 45, 300, 225, 225, 750, 90, 90, 15, 75, 1125}
	if l.Chance != .30 || len(l.Items) != len(bps) || len(l.Unlimited) != 20 {
		t.Fatalf("Aurora final pool %+v", l)
	}
	bs := store.GachaBannerState{BoxNumber: 7, BoxDrewCounts: map[int32]int32{}}
	for i, p := range l.Items {
		if p.Stock*15 != bps[i] || (p.Id == 1 && p.Count != 500) || (p.Id != 1 && p.Count != 1) {
			t.Fatalf("JP Aurora final prize %d: %+v", i, p)
		}
		if p.Target {
			if EventCanAdvance(bs, box) {
				t.Fatal("replenishment before all four pickups")
			}
			bs.BoxDrewCounts[eventPrizeSlot(i, p)] = p.Stock
		}
	}
	if !EventCanAdvance(bs, box) {
		t.Fatal("JP Aurora required non-pickups for replenishment")
	}
	var total int32
	for _, p := range l.Unlimited {
		if p.Weight <= 0 {
			t.Fatal("zero unlimited weight")
		}
		total += p.Weight
	}
	rates := map[int32]int32{100002: 945, 200002: 945, 300010: 70, 300011: 70}
	for _, p := range l.Unlimited {
		if odds, ok := rates[p.Id]; ok {
			if p.Weight*7000 != odds*total || (odds == 945 && p.Count != 3) {
				t.Fatalf("JP Aurora unlimited prize %+v", p)
			}
			delete(rates, p.Id)
		}
	}
	if len(rates) > 0 {
		t.Fatalf("missing observed odds %v", rates)
	}
}

// With just the converted prize left, check the exact credit, payment and
// exhaustion deterministically, without relying on a lucky draw.
func checkPreviousPayout(t *testing.T, p masterdata.BoxPrize, previous, remaining int32) {
	t.Helper()
	if len(p.Previous) != 1 || p.Previous[0].Count != previous {
		t.Fatalf("missing credit for %d: %+v", p.Id, p.Previous)
	}
	bs := store.GachaBannerState{BoxDrewCounts: map[int32]int32{p.Previous[0].Slot: 1}}
	box := masterdata.EventSummon{Levels: []masterdata.EventLevel{{Chance: 1, Items: []masterdata.BoxPrize{p}}}}
	if EventPrizeLeft(bs, 0, p) != 1 {
		t.Fatalf("wrong credit for %d", p.Id)
	}
	got := drawEventBox(&bs, box, nil, 2)
	if len(got) != 1 || got[0].Count != remaining || EventPrizeLeft(bs, 0, p) != 0 {
		t.Fatalf("incorrect remaining payout for %d: %v", p.Id, got)
	}
}
