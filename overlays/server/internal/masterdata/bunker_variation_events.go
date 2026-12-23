package masterdata

import "strings"

// The original calendar carries the run's level IDs in the acquisition
// routes. Each decade of IDs is a separate ticket color with its own save.
// Keep the old banner ID (and any progress paid with any color) on Bronze.
// New colors must never interpret Bronze counters as their own.
func variationTiers(template EventSummon, byLevel map[int32][]EntityMPossessionAcquisitionRoute, rarity map[int32]int32, shared map[int32]BoxPrize) []EventSummon {
	set := template.Base / 1000
	if set < 302 || set > 340 || set == 320 || set == 326 || len(byLevel[302001]) == 0 {
		return nil // standalone modes and calendars generated before the new routes
	}
	notices := map[int32]int32{
		316: 682, 318: 756, 321: 857, 322: 918, 323: 1015, 324: 1116, 325: 1122, 327: 1176,
		328: 1218, 329: 1244, 330: 1254, 331: 1310, 332: 1323, 333: 1381, 334: 1391,
		335: 1397, 336: 1432, 337: 1489, 338: 1511, 339: 1570, 340: 1598,
	}
	var tiers []EventSummon
	for color, ticket := range template.Tickets {
		box := template // preserve the run and any delayed volume opening
		box.Base += int32(color) * 10
		box.Tickets = []int32{ticket}
		box.Levels, box.Assets = nil, nil
		box.OwnPool, box.Notice = true, notices[set]
		box.Src = "Original Variation routes, guide and recorded pickups. Unverified quantities and rates estimated."
		// A truncated route table must not turn a regular level into
		// the replenishment level or publish only some ticket colors.
		count := []int32{7, 8, 4}[color]
		if set == 311 && color == 1 {
			count = 6
		} else if set >= 332 {
			count = 5
		}
		for id := box.Base; id < box.Base+count; id++ {
			rows := byLevel[id]
			if len(rows) == 0 {
				return nil
			}
			last := id == box.Base+count-1
			var old EventLevel
			if color == 0 && len(box.Levels) < len(template.Levels) {
				old = template.Levels[len(box.Levels)]
			}
			level := variationLevel(rows, old, last, rarity)
			if old.Chance > 0 {
				// Preserve existing probabilities, including Blazing Mage
				// level 5, which used to have two more levels after it.
				level.Chance = old.Chance
			}
			pickups := variationPickups(id, level.Items, rows)
			level = replacePickups(level, pickups, false)
			// Keep the existing relative draw weights of shared materials
			// still listed in the restored pool. The others use rarity.
			for i, p := range level.Unlimited {
				if prior, ok := shared[p.Id]; ok && p.Type == prior.Type {
					level.Unlimited[i] = prior
				}
			}
			if id == 332005 {
				creditRemovedLevels(&level, template.Levels)
			}
			box.Levels = append(box.Levels, level)
			box.Assets = append(box.Assets, strings.Split(rows[0].RelationValue, "/")[1])
		}
		tiers = append(tiers, box)
	}
	return tiers
}

// Older Blazing Mage saves can be on level 6 or 7. Match both featured
// and ordinary prizes by item and paid quantity at the saved level.
// Replenishment clears the counters and normalizes the saved level to 5.
func creditRemovedLevels(level *EventLevel, old []EventLevel) {
	for i := range level.Items {
		p := &level.Items[i]
		// Even an ordinary prize must not count its old index twice.
		p.SavedSlot = restoredSlot(*p)
		p.Previous = nil
		for n := 4; n < len(old); n++ {
			for slot, q := range old[n].Items {
				if q.Type == p.Type && q.Id == p.Id {
					p.Previous = append(p.Previous, StockCredit{Slot: int32(slot), Count: q.Count, Level: int32(n + 1)})
				}
			}
		}
	}
}

// Guide tables and recorded stock are listed in docs/variation-stock.md.
// The route takes precedence over a copied guide label. In particular, some
// Silver levels award weapon enhancement and others character enhancement.
func variationPickups(id int32, items []BoxPrize, rows []EntityMPossessionAcquisitionRoute) []BoxPrize {
	set, n := id/1000, id%1000
	prize := func(t, item, count, stock int32) BoxPrize {
		return BoxPrize{Type: t, Id: item, Count: count, Stock: stock, Main: true, Target: true}
	}
	mat := func(id, count, stock int32) BoxPrize { return prize(5, id, count, stock) }
	item := func(id, count, stock int32) BoxPrize { return prize(6, id, count, stock) }
	gem := func(count, stock int32) BoxPrize { return prize(12, 0, count, stock) }
	book := func(count, stock int32) BoxPrize { return mat(311003, count, stock) }
	pearl := mat(312002, 1, 1)
	if n >= 11 {
		switch id {
		// The first Silver box has only six levels, with its own counters.
		case 311011:
			return []BoxPrize{mat(401003, 10, 5), mat(401002, 10, 7), mat(100004, 10, 3)}
		case 311012:
			return []BoxPrize{mat(401003, 10, 5), mat(401002, 10, 10), mat(100004, 15, 10)}
		case 311013:
			return []BoxPrize{mat(401003, 10, 5), mat(401002, 10, 10), mat(100004, 20, 10)}
		case 311014:
			return []BoxPrize{mat(401003, 10, 5), mat(401002, 10, 10), mat(100004, 20, 10), pearl}
		case 311015:
			return []BoxPrize{mat(401003, 10, 5), mat(401002, 10, 13), mat(100004, 20, 10), mat(312002, 1, 2)}
		case 311016:
			return []BoxPrize{item(3001, 5, 5), item(1, 5000, 10)}
		// The resurrected Witch re-bundled several stacks.
		case 331011:
			return []BoxPrize{mat(401003, 20, 2), mat(401002, 10, 5), mat(100004, 30, 1)}
		case 331012:
			return []BoxPrize{mat(401003, 10, 5), mat(401002, 10, 5), mat(100004, 30, 1)}
		case 331014:
			return []BoxPrize{book(1, 1), mat(401003, 10, 5), mat(401002, 10, 7), mat(100004, 5, 30), mat(312002, 1, 2)}
		case 331015:
			return []BoxPrize{book(1, 2), mat(401003, 10, 5), mat(401002, 20, 5), mat(200004, 40, 5), mat(300024, 1, 1)}
		case 331016:
			return []BoxPrize{book(1, 2), mat(401003, 10, 5), mat(401002, 10, 13), mat(200004, 40, 5), mat(300024, 1, 3)}
		case 331017:
			return []BoxPrize{book(1, 5), mat(401003, 20, 3), mat(401002, 10, 15), mat(100004, 30, 10), mat(300023, 1, 2)}
		case 331018:
			return []BoxPrize{item(3001, 5, 5), item(1, 10000, 10)}
		case 331021:
			return []BoxPrize{mat(401003, 20, 4), mat(401002, 20, 8), mat(100004, 25, 10), item(1006, 1, 1)}
		case 331022:
			return []BoxPrize{mat(401003, 20, 6), mat(401002, 25, 10), mat(100004, 20, 15), mat(300024, 2, 2), mat(300023, 1, 2)}
		case 331023:
			return []BoxPrize{mat(401003, 20, 10), mat(401002, 20, 15), mat(100004, 20, 25), mat(312003, 1, 1)}
		case 331024:
			return []BoxPrize{item(3001, 2, 5), item(1, 10000, 25)}
		}
		// These guides share the November Silver/Gold layout. Before
		// Cascading Mage, Silver didn't include the extra ten handbooks.
		row := recordedPrizes(317000+n, false)
		if set < 316 && n >= 14 && n <= 17 {
			row = row[1:]
		}
		if (set < 316 || set == 318) && (n == 15 || n == 16) {
			for i := range row {
				if row[i].Id == 200004 {
					row[i].Id = 100004
				}
			}
		}
		return row
	}

	if set == 334 || set == 335 || set == 338 {
		// The extra volumes share one ticket with Vol. 1, never its stock.
		switch n {
		case 1:
			return []BoxPrize{mat(321007, 10, 3), mat(321010, 10, 3), mat(321009, 10, 3), mat(321008, 10, 3), mat(321011, 10, 3)}
		case 2:
			return []BoxPrize{mat(300024, 1, 1), mat(501002, 1, 2), mat(501001, 1, 2), pearl, book(5, 1)}
		case 3:
			return []BoxPrize{mat(501002, 1, 3), mat(501001, 1, 3), book(5, 1), mat(300023, 1, 1), mat(300024, 1, 1)}
		case 4:
			if set == 338 {
				return []BoxPrize{mat(315001, 1, 5), item(1002, 1, 3), mat(315002, 1, 10), mat(325001, 1, 5), item(1006, 1, 1)}
			}
			first := mat(315002, 2, 5)
			if set == 334 {
				first = prize(14, 79100832, 1, 1) // Crossover Vigor Chunk, also in Their Stage
			}
			return []BoxPrize{first, mat(315001, 1, 5), item(1002, 1, 1), mat(300023, 1, 1)}
		}
	}
	if set == 324 && n >= 2 {
		// The 2023 rerun awards Sturdy Black Crystals and Rubies.
		switch n {
		case 2:
			return []BoxPrize{mat(312026, 1, 1), mat(401003, 10, 1), mat(401002, 50, 1), gem(50, 1), mat(321007, 5, 1)}
		case 3:
			return []BoxPrize{mat(312026, 1, 1), book(1, 1), mat(401003, 10, 1), mat(401002, 50, 1), gem(50, 2)}
		case 4, 5:
			return []BoxPrize{mat(312026, 1, 1), book(1, 2), gem(50, 2), item(2001, 1, 1), mat(321007, 5, 1)}
		case 6:
			return recordedPrizes(317006, false)
		case 7:
			return []BoxPrize{mat(321007, 1, 1), mat(302024, 3, 1), mat(302012, 6, 1), mat(200004, 5, 6)}
		}
	}
	var featured []BoxPrize
	for _, p := range items {
		if p.Main {
			featured = append(featured, p)
		}
	}
	if id == 332004 {
		// Both masters put Adamant here. The guide places it in level 3.
		// Its ten units were in the previous level of the old template.
		return append(featured, mat(325001, 1, 10))
	}
	if set >= 316 {
		return featured
	}
	return earlyVariationPickups(set, n, rows, featured)
}

// The early regional runs have different monthly medals. In Global,
// Tempestuous Dynast and Blazing Blossom omit that prize altogether.
func earlyVariationPickups(set, n int32, rows []EntityMPossessionAcquisitionRoute, featured []BoxPrize) []BoxPrize {
	var weapon, second, medal, stone int32
	var parts []int32
	for _, r := range rows {
		id := r.PossessionId
		switch {
		case r.PossessionType == 2 && id >= 300000:
			weapon = id
		case r.PossessionType == 2:
			second = id
		case r.PossessionType == 6 && id >= 7000 && id < 7100:
			medal = id
		case r.PossessionType == 5 && id >= 321007 && id <= 321011:
			stone = id
		case r.PossessionType == 5 && id >= 302001 && id <= 302024 && id%2 == 0:
			parts = append(parts, id)
		}
	}
	var row []BoxPrize
	add := func(t, id, count, stock int32, target bool) {
		row = append(row, BoxPrize{Type: t, Id: id, Count: count, Stock: stock, Main: true, Target: target})
	}
	if n == 7 {
		if len(parts) != 2 || stone == 0 {
			return featured
		}
		// The early guides give individual wins. Later Bronze finales
		// group the same quantities into stacks of three and five.
		add(5, stone, 1, 1, false)
		for _, id := range parts {
			if set < 312 {
				add(5, id, 1, 3, false)
			} else {
				add(5, id, 3, 1, false)
			}
		}
		if set < 312 {
			add(5, 200004, 1, 30, false)
		} else {
			add(5, 200004, 5, 6, false)
		}
		return row
	}
	if weapon != 0 {
		add(2, weapon, 1, 1, true)
	}
	if set <= 305 {
		if second != 0 {
			add(2, second, 1, n+1, true)
		}
		if n >= 3 {
			add(5, 311003, 1, []int32{1, 2, 2, 5}[n-3], true)
		}
		add(12, 0, 10, []int32{5, 5, 10, 10, 10, 10}[n-1], false)
		if medal != 0 {
			count := int32(20)
			if medal == 7005 { // Global Cascading Blossom
				count = 40
			}
			add(6, medal, count, 5, false)
		} else {
			add(6, 2001, 1, 1, false)
		}
		add(6, 3001, 1, []int32{10, 10, 15, 15, 20, 20}[n-1], false)
		return row
	}
	if n > 2 {
		// Every Japanese panel in this range was recorded. Volumes from
		// 312 on hold the same quantities in fewer, larger stacks.
		gems, stones := [2]int32{10, 10}, [2]int32{1, 5}
		enhancement, slabs := [2]int32{1, 100}, [2]int32{10, 5}
		if set >= 312 {
			gems, stones = [2]int32{50, 2}, [2]int32{5, 1}
			enhancement, slabs = [2]int32{5, 20}, [2]int32{50, 1}
		}
		add(5, 311003, 1, []int32{1, 2, 2, 5}[n-3], true)
		if n == 3 && set != 306 {
			add(5, 401003, 10, 1, true)
			add(5, 401002, slabs[0], slabs[1], false)
			add(12, 0, gems[0], gems[1], false)
			return row
		}
		if n == 6 && set == 306 {
			add(6, 3002, 1, 10, false)
		}
		add(12, 0, gems[0], gems[1], false)
		add(6, 2001, 1, 1, false)
		if stone != 0 {
			add(5, stone, stones[0], stones[1], false)
		}
		if n == 6 && set != 306 {
			add(5, 200004, enhancement[0], enhancement[1], false)
		}
		return row
	}
	if set == 306 {
		add(6, medal, 20, 5, false)
		add(12, 0, 10, 5, false)
		add(6, 2001, 1, 1, false)
		add(5, stone, 1, 5, false)
		return row
	}
	if set == 315 && n == 1 {
		add(3, 39, 1, 1, true)
	}
	add(5, 401003, 10, 1, true)
	if set < 312 {
		add(5, 401002, 10, 5, false)
		if medal != 0 {
			add(6, medal, 20, 5, false)
		}
		add(12, 0, 10, 5, false)
	} else {
		add(5, 401002, 50, 1, false)
		if medal != 0 {
			add(6, medal, 100, 1, false)
		}
		if set != 315 || n != 1 {
			add(12, 0, 50, 1, false)
		}
	}
	return row
}
