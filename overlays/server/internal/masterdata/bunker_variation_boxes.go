package masterdata

import "strings"

// withVariationBoxes restores the ticket boxes for the playable editions.
// The live master's routes identify each level, artwork and prize, including materials
// absent from the final master. The two volumes do not share stock.
func withVariationBoxes(f eventSummonsFile, routes []EntityMPossessionAcquisitionRoute, rarity map[int32]int32, latest bool) eventSummonsFile {
	byLevel := map[int32][]EntityMPossessionAcquisitionRoute{}
	for _, r := range routes {
		if r.AcquisitionRouteType == acquisitionRouteSummon && strings.HasPrefix(r.RelationValue, "2/event_") {
			byLevel[r.RouteId] = append(byLevel[r.RouteId], r)
		}
	}
	if latest && len(byLevel[302001]) == 0 {
		return f // Older installations without the restored level routes.
	}
	// Small Stamina Recovery is present in the first JP box only. Calendar
	// replay can shift dates, so use the regional routes to identify it.
	japanese := false
	for _, r := range byLevel[300001] {
		if r.PossessionType == 6 && r.PossessionId == 3001 {
			japanese = true
		}
	}
	prior := map[int32]EventSummon{}
	for _, box := range f.Events {
		prior[box.Base] = box
	}
	var restored []EventSummon
	firstRuns := []struct{ chapter, base, ticket, levels, day int32 }{
		{300, 300001, 1007, 7, 0},
		{301, 301001, 6001, 7, 0},
		{317, 317001, 6029, 7, 0}, {317, 317011, 6030, 8, 0}, {317, 317021, 6031, 4, 0},
		{317, 319001, 6029, 4, 7}, {317, 319011, 6030, 4, 7}, {317, 319021, 6031, 3, 7},
	}
	if latest {
		firstRuns = nil
	}
	for _, spec := range firstRuns {
		box := EventSummon{Chapter: spec.chapter, Base: spec.base, Run: 1, OpensDays: spec.day,
			Tickets: []int32{spec.ticket}, OwnPool: true, Src: "First-run routes and recorded pickups, remaining stock and odds estimated"}
		box.Notice = map[int32]int32{300: 1600091051, 301: 1600000214, 317: 812, 319: 822}[spec.base/1000]
		template := prior[spec.base]
		if spec.base == 300001 {
			// The prior build used 329001 for both runs. Its saved stock
			// stays with the rerun. The new 300001 starts at level one.
			template = prior[329001]
		}
		for n := int32(0); n < spec.levels; n++ {
			rows := byLevel[spec.base+n]
			if len(rows) == 0 {
				return f
			}
			var old EventLevel
			if int(n) < len(template.Levels) {
				old = template.Levels[n]
			}
			box.Assets = append(box.Assets, strings.Split(rows[0].RelationValue, "/")[1])
			level := variationLevel(rows, old, n+1 == spec.levels, rarity)
			box.Levels = append(box.Levels, recordedStock(level, spec.base+n, japanese))
		}
		restored = append(restored, box)
	}
	shared := make(map[int32]BoxPrize, len(f.Unlimited))
	for _, p := range f.Unlimited {
		if p.Type == 5 {
			shared[p.Id] = p
		}
	}
	for _, box := range f.Events {
		switch box.Base {
		case 301001, 317001, 319001:
			continue // Original-only, restored above when those chapters are present.
		case 329001:
			box.Run = 2
		case 324001:
			box.Notice = 1116
		}
		if latest && (box.Base == 324001 || box.Base == 329001 || box.Base == 331001) {
			// The final edition is the only row, at the base chapter ID.
			box.Run = 1
		}
		if tiers := variationTiers(box, byLevel, rarity, shared); len(tiers) != 0 {
			restored = append(restored, tiers...)
			continue
		}
		restored = append(restored, box)
	}
	for i := range restored {
		box := &restored[i]
		if rows := byLevel[box.Base]; box.OwnPool && len(rows) > 0 {
			box.routeWindow = [2]int64{rows[0].StartDatetime, rows[0].EndDatetime}
		}
	}
	f.Events = restored
	return f
}

// Build the prior estimates first so recordedStock can credit old draws.
// Keep only prizes actually listed at this level and retain their
// original stock slots even if an unrelated prize before them was removed.
// New prizes get fresh slots so a previous draw cannot consume a new item.
func variationLevel(rows []EntityMPossessionAcquisitionRoute, old EventLevel, last bool, rarity map[int32]int32) EventLevel {
	level := EventLevel{Chance: .35}
	if last {
		level.Chance = .30
	}
	type key struct{ kind, id int32 }
	listed := map[key]bool{}
	for _, r := range rows {
		listed[key{r.PossessionType, r.PossessionId}] = true
	}
	kept := map[key]bool{}
	for i, p := range old.Items {
		k := key{p.Type, p.Id}
		if listed[k] {
			p.SavedSlot = int32(i + 1)
			level.Items = append(level.Items, p)
			kept[k] = true
		}
	}
	slot := int32(len(old.Items))
	for _, r := range rows {
		if kept[key{r.PossessionType, r.PossessionId}] {
			continue
		}
		p := BoxPrize{Type: r.PossessionType, Id: r.PossessionId, Count: 1, Stock: 1, Main: true, Target: !last}
		switch {
		case p.Type == 6 && p.Id == 1:
			p.Count, p.Stock, p.Main, p.Target = 1000, 16, last, false
		case p.Type == 6 && p.Id == 3001:
			p.Stock, p.Main, p.Target = 5, last, false
		case p.Type == 6 && (p.Id == 7009 || p.Id == 7010 || p.Id == 7017):
			p.Count = 100 // previous estimate, also the original November stack
		case p.Type == 5 && r.RouteId >= 332001:
			// Consolidated levels list many materials beyond their
			// pickups. Only the featured table can promote these to
			// finite stock. In particular, small and medium slabs
			// are not extra targets for these levels.
			p.Stock, p.Weight, p.Main, p.Target = 0, chapterBoxCounts[rarity[p.Id]], false, false
			level.Unlimited = append(level.Unlimited, p)
			continue
		case p.Type == 5:
			switch p.Id {
			case 401003:
				p.Count = 10
			case 401002:
				p.Count = 50
			case 401001:
				p.Count = 100
			case 311003, 312002, 312003, 312026, 501002:
				// One handbook, weapon material or Black Pearl piece.
			default:
				level.Unlimited = append(level.Unlimited, BoxPrize{Type: p.Type, Id: p.Id, Count: 1, Weight: chapterBoxCounts[rarity[p.Id]]})
				continue
			}
		}
		slot++
		p.SavedSlot = slot
		level.Items = append(level.Items, p)
	}
	return level
}
