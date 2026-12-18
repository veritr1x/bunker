package masterdata

// StockCredit links a previously paid stack to its original saved slot.
type StockCredit struct {
	Slot, Count int32
	// Nonzero only when old levels were folded into a single final box.
	Level int32
}

// recordedStock replaces every occurrence of a verified pickup, including
// duplicate filler rows. Unverified items stay in their previous pools.
func recordedStock(level EventLevel, id int32, japanese bool) EventLevel {
	row := recordedPrizes(id, japanese)
	// Global players reported two-star, optional March medals. The rest
	// of this Global panel is not visible in the Japanese recording.
	medalsOnly := !japanese && (id == 300001 || id == 300002)
	if medalsOnly {
		row = []BoxPrize{{Type: 6, Id: 7009, Count: 25, Stock: 5}}
	}
	level = replacePickups(level, row, medalsOnly)
	if japanese && id == 300007 {
		level.ReplenishOnTargets = true
		level.Chance = .30 // 200 finite draws at 0.15% each before any draws
		auroraUnlimited(level.Unlimited)
	}
	return level
}

// Use a stable slot outside the old template indices, even if a prize
// changes position or the old level merges with another one.
func restoredSlot(p BoxPrize) int32 {
	return p.Type*1_000_000 + p.Id + 1
}

func replacePickups(level EventLevel, row []BoxPrize, partial bool) EventLevel {
	if len(row) == 0 {
		return level
	}

	type key struct{ kind, id int32 }
	pickups := make(map[key]*BoxPrize, len(row))
	for i := range row {
		p := &row[i]
		p.SavedSlot = restoredSlot(*p)
		pickups[key{p.Type, p.Id}] = p
	}
	rest := level.Items[:0]
	for _, old := range level.Items {
		if p := pickups[key{old.Type, old.Id}]; p != nil {
			p.Previous = append(p.Previous, StockCredit{Slot: old.SavedSlot - 1, Count: old.Count})
			continue
		}
		if !partial {
			old.Main, old.Target = false, false
		}
		rest = append(rest, old)
	}
	level.Items = append(row, rest...)
	unlimited := level.Unlimited[:0]
	for _, p := range level.Unlimited {
		if pickups[key{p.Type, p.Id}] == nil {
			unlimited = append(unlimited, p)
		}
	}
	level.Unlimited = unlimited
	return level
}

// The JP level 7 Details screen shows two medium enhancements at 9.45%
// each and two stones at 0.70% each. These are respectively 27 and 2
// parts of the 200-part unlimited pool (70% of all draws). Split the other
// 142 parts in the same estimated ratios as before, without rounding.
func auroraUnlimited(pool []BoxPrize) {
	var other int32
	for _, p := range pool {
		switch p.Id {
		case 100002, 200002, 300010, 300011:
		default:
			other += p.Weight
		}
	}
	for i := range pool {
		p := &pool[i]
		switch p.Id {
		case 100002, 200002:
			p.Count, p.Weight = 3, 27*other
		case 300010, 300011:
			p.Weight = 2 * other
		default:
			p.Weight *= 142
		}
	}
}

// Each pickup is a stack size and a number of winning draws. Keep the order
// on the original level tab. The red labels mark the prizes required to advance.
// Sources and timestamps are listed in docs/variation-stock.md.
func recordedPrizes(id int32, japanese bool) []BoxPrize {
	prize := func(kind, item, count, stock int32) BoxPrize {
		return BoxPrize{Type: kind, Id: item, Count: count, Stock: stock, Main: true, Target: true}
	}
	mat := func(item, count, stock int32) BoxPrize { return prize(5, item, count, stock) }
	item := func(item, count, stock int32) BoxPrize { return prize(6, item, count, stock) }
	gems := func(count, stock int32) BoxPrize { return prize(12, 0, count, stock) }
	books := func(stock int32) BoxPrize { return mat(311003, 1, stock) }
	explorer := item(2001, 1, 1)
	optional := func(p BoxPrize) BoxPrize { p.Target = false; return p }

	if japanese && id == 300007 {
		// All twelve finite rows, including the eight below the pickups.
		row := []BoxPrize{
			mat(321010, 1, 1), mat(302002, 1, 3), mat(302014, 1, 3), mat(200004, 1, 20),
			mat(100005, 1, 15), mat(200005, 1, 15), mat(200003, 1, 50),
			mat(302001, 1, 6), mat(302013, 1, 6), item(3002, 1, 1), item(3001, 1, 5), item(1, 500, 75),
		}
		for i := 4; i < len(row); i++ {
			row[i].Main, row[i].Target = false, false
		}
		return row
	}

	// The 2021 Japanese boxes predate the Global slab and Mama Medal prizes.
	if japanese && (id/1000 == 300 || id/1000 == 301) {
		weapon, secondary := int32(340031), int32(250141)
		if id/1000 == 301 {
			weapon, secondary = 310131, 220071
		}
		n := id % 1000
		if n < 1 || n > 6 {
			return nil
		}
		var row []BoxPrize
		if n <= 5 {
			row = append(row, prize(2, weapon, 1, 1))
		}
		if n <= 2 {
			row = append(row, prize(2, secondary, 1, n+1))
		} else {
			row = append(row, books([]int32{1, 2, 2, 5}[n-3]))
		}
		gem := optional(gems(10, []int32{5, 5, 10, 10, 10, 10}[n-1]))
		if id == 300006 {
			return append(row, optional(explorer), gem, optional(item(3002, 1, 3)))
		}
		return append(row, gem, optional(explorer), optional(item(3001, 1, []int32{10, 10, 15, 15, 20, 20}[n-1])))
	}

	// Puppets Parrah-Noya. Both regional masters list the same items.
	crystal := mat(312026, 1, 1)
	ruby := mat(321007, 5, 1)
	medals := item(7017, 100, 1)
	xlWeapon := func(count, stock int32) BoxPrize { return mat(200004, count, stock) }
	largeSlab := func(stock int32) BoxPrize { return mat(401003, 10, stock) }
	mediumSlab := func(stock int32) BoxPrize { return mat(401002, 10, stock) }
	xlCharacter := func(count, stock int32) BoxPrize { return mat(100004, count, stock) }
	switch id {
	case 317001:
		return []BoxPrize{prize(2, 310491, 1, 1), prize(3, 47, 1, 1), mat(330013, 35, 7), medals, gems(50, 1)}
	case 317002:
		return []BoxPrize{crystal, largeSlab(1), mat(330013, 35, 7), medals, gems(50, 1)}
	case 317003:
		return []BoxPrize{crystal, books(1), largeSlab(1), mat(330014, 25, 9), gems(50, 2)}
	case 317004:
		return []BoxPrize{crystal, books(2), gems(50, 2), mat(330014, 25, 9), ruby}
	case 317005:
		return []BoxPrize{crystal, books(2), gems(50, 2), optional(explorer), ruby}
	case 317006:
		return []BoxPrize{books(5), gems(50, 2), explorer, ruby, xlWeapon(5, 20)}
	case 317007, 319004:
		return []BoxPrize{mat(321007, 1, 1), mat(302024, 3, 1), mat(302012, 3, 1), xlWeapon(5, 6)}
	case 319001, 319002, 319003:
		row := []BoxPrize{mat(501002, 5, 1), mat(330016, 30, 5), mat(330015, 40, 5)}
		if id == 319003 {
			return append(row, ruby, explorer)
		}
		large := int32(7)
		if id == 319002 {
			large = 10
		}
		return append(row, mat(401003, large, 1), mat(401002, 50, 1))
	case 317011, 319011:
		return []BoxPrize{largeSlab(4), mediumSlab(5), xlCharacter(10, 3)}
	case 317012, 319012:
		return []BoxPrize{largeSlab(5), mediumSlab(5), xlCharacter(10, 3)}
	case 317013:
		return []BoxPrize{largeSlab(5), mediumSlab(5), xlCharacter(10, 5), mat(312002, 1, 1)}
	case 317014:
		return []BoxPrize{books(1), largeSlab(5), mediumSlab(7), xlCharacter(15, 10), mat(312002, 1, 2)}
	case 317015:
		return []BoxPrize{books(2), largeSlab(5), mediumSlab(10), xlWeapon(20, 10), mat(300024, 1, 1)}
	case 317016:
		return []BoxPrize{books(2), largeSlab(5), mediumSlab(13), xlWeapon(20, 10), mat(300024, 1, 3)}
	case 317017:
		return []BoxPrize{books(5), largeSlab(6), mediumSlab(15), xlCharacter(20, 15), mat(300023, 1, 2)}
	case 319013:
		return []BoxPrize{largeSlab(5), mediumSlab(5), xlCharacter(10, 5), mat(300024, 1, 1), mat(300023, 1, 1)}
	case 317018, 319014:
		return []BoxPrize{item(3001, 5, 5), item(1, 5000, 20)}
	case 317021, 319021:
		return []BoxPrize{largeSlab(8), mediumSlab(15), xlCharacter(10, 25), item(1006, 1, 1)}
	case 317022:
		return []BoxPrize{largeSlab(12), mediumSlab(25), xlCharacter(10, 30), mat(300024, 1, 4), mat(300023, 1, 2)}
	case 317023:
		return []BoxPrize{largeSlab(20), mediumSlab(30), xlCharacter(10, 50), mat(312003, 1, 1)}
	case 319022:
		return []BoxPrize{largeSlab(12), mediumSlab(25), xlCharacter(10, 30), mat(312003, 1, 1)}
	case 317024, 319023:
		return []BoxPrize{item(3001, 2, 5), item(1, 5000, 50)}
	}
	return nil
}
