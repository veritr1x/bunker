package gacha

import (
	"maps"
	"os"
	"testing"

	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/masterdata/memorydb"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/utils"
)

// Run with a generated calendar, in a fresh process for each master.
func TestCalendarVariationBoxes(t *testing.T) {
	path := os.Getenv("REINCOMP_TEST_CALENDAR")
	if path == "" {
		t.Skip("requires a generated calendar")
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
	type key struct{ kind, id int32 }
	want := map[int32]map[key]bool{}
	for _, r := range routes {
		if r.AcquisitionRouteType != 3 {
			continue
		}
		if want[r.RouteId] == nil {
			want[r.RouteId] = map[key]bool{}
		}
		want[r.RouteId][key{r.PossessionType, r.PossessionId}] = true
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
	for id, ticket := range map[int32]int32{329001: 6055, 331001: 6061, 324001: 6042} {
		e := catalog[id]
		ch, open, _ := masterdata.EventSummonRunAt(id, e.StartDatetime)
		if !open || ch < 10000000 || len(e.PricePhases) != 6 || e.PricePhases[0].PriceId != ticket || e.PricePhases[0].Price != 1 {
			t.Fatalf("changed rerun %d", id)
		}
	}
	if total != 1514 && total != 1505 {
		t.Fatalf("%d level prizes", total)
	}
	checkRecordedStock(t, total == 1505)
	t.Logf("8 boxes, 44 levels, %d level prizes", total)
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
