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
		user.ConsumableItems[spec.ticket+1] = 10
		if _, err := h.HandleDraw(user, entry, entry.PricePhases[0].PhaseId, 1); err == nil {
			t.Fatal("accepted wrong ticket")
		}
		user.ConsumableItems[spec.ticket] = 11
		for _, phase := range entry.PricePhases {
			res, err := h.HandleDraw(user, entry, phase.PhaseId, 1)
			if err != nil || len(res.Items) != int(phase.DrawCount) {
				t.Fatalf("box %d draw: %v", spec.base, err)
			}
		}
		if user.ConsumableItems[spec.ticket] != 0 || user.ConsumableItems[spec.ticket+1] != 10 {
			t.Fatal("incorrect ticket charge")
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
			if !maps.Equal(got, want[id]) || len(l.Unlimited) == 0 || len(stock) == 0 || (targets == 0) != (i == len(box.Levels)-1) {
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
		if !open || ch < 10000000 || len(e.PricePhases) != 6 || e.PricePhases[0].PriceId != ticket {
			t.Fatalf("changed rerun %d", id)
		}
	}
	if total != 1514 && total != 1505 {
		t.Fatalf("%d level prizes", total)
	}
	t.Logf("8 boxes, 44 levels, %d level prizes", total)
}
