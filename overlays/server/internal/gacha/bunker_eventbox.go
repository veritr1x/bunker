package gacha

import (
	"fmt"
	"math/rand"

	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/store"
)

// Event summons (masterdata.EventSummon): a box per level. The player's level
// is the banner state's BoxNumber (1 at first) and what they drew from it is
// BoxDrewCounts by prize index; both live on the event's own summon id.

// EventLevel is the level the player is on.
func EventLevel(bs store.GachaBannerState) int32 {
	return max(bs.BoxNumber, 1)
}

func eventLevel(bs store.GachaBannerState, box masterdata.EventSummon) masterdata.EventLevel {
	return box.Levels[min(int(EventLevel(bs)), len(box.Levels))-1]
}

// Credit already awarded quantities even when a recorded stack replaces
// multiple estimated prizes, or is smaller than the previous stack.
func previousQuantity(bs store.GachaBannerState, p masterdata.BoxPrize) int32 {
	var paid int32
	for _, prev := range p.Previous {
		if prev.Level == 0 || prev.Level == EventLevel(bs) {
			paid += bs.BoxDrewCounts[prev.Slot] * prev.Count
		}
	}
	return paid
}

// EventPrizeLeft is how many of a level prize are left.
func EventPrizeLeft(bs store.GachaBannerState, index int, p masterdata.BoxPrize) int32 {
	credited := previousQuantity(bs, p) / max(p.Count, 1)
	return max(p.Stock-credited-bs.BoxDrewCounts[eventPrizeSlot(index, p)], 0)
}

func eventPrizeSlot(index int, p masterdata.BoxPrize) int32 {
	if p.SavedSlot != 0 {
		return p.SavedSlot - 1
	}
	return int32(index)
}

// drawEventBox draws count prizes from the player's current level: one of
// the level's prizes with its Chance (every one left alike), else one from
// the unlimited pool and the level's own unlimited prizes.
func drawEventBox(bs *store.GachaBannerState, box masterdata.EventSummon, unlimited []masterdata.BoxPrize, count int) []DrawnItem {
	if bs.BoxDrewCounts == nil {
		bs.BoxDrewCounts = map[int32]int32{}
	}
	level := eventLevel(*bs, box)
	if box.OwnPool {
		unlimited = nil
	}
	unlimited = append(append([]masterdata.BoxPrize(nil), unlimited...), level.Unlimited...)
	out := make([]DrawnItem, 0, count)
	for range count {
		left := int32(0)
		for i, p := range level.Items {
			left += EventPrizeLeft(*bs, i, p)
		}
		var p masterdata.BoxPrize
		switch {
		case left > 0 && rand.Float64() < level.Chance:
			roll := rand.Int31n(left)
			for i, q := range level.Items {
				n := EventPrizeLeft(*bs, i, q)
				if roll < n {
					p = q
					slot := eventPrizeSlot(i, q)
					if bs.BoxDrewCounts[slot] == 0 {
						// Complete a partially paid stack on its first draw.
						p.Count -= previousQuantity(*bs, q) % max(q.Count, 1)
					}
					bs.BoxDrewCounts[slot]++
					break
				}
				roll -= n
			}
		case len(unlimited) > 0:
			p = weightedPrize(unlimited)
		default:
			continue
		}
		out = append(out, DrawnItem{PossessionType: p.Type, PossessionId: p.Id, Count: max(p.Count, 1)})
	}
	return out
}

// eventTargetsDrawn: every target of the current level is drawn.
func eventTargetsDrawn(bs store.GachaBannerState, box masterdata.EventSummon) bool {
	for i, p := range eventLevel(bs, box).Items {
		if p.Target && EventPrizeLeft(bs, i, p) > 0 {
			return false
		}
	}
	return true
}

// eventLevelEmpty: nothing is left of the current level's prizes.
func eventLevelEmpty(bs store.GachaBannerState, box masterdata.EventSummon) bool {
	for i, p := range eventLevel(bs, box).Items {
		if EventPrizeLeft(bs, i, p) > 0 {
			return false
		}
	}
	return true
}

// EventCanAdvance is the Level Up (or, on the last level, Prize
// Replenishment) button. Most last levels require every finite prize.
func EventCanAdvance(bs store.GachaBannerState, box masterdata.EventSummon) bool {
	if int(EventLevel(bs)) >= len(box.Levels) && !eventLevel(bs, box).ReplenishOnTargets {
		return eventLevelEmpty(bs, box)
	}
	return eventTargetsDrawn(bs, box)
}

// resetEventBox levels the player up, or replenishes the last level.
func resetEventBox(user *store.UserState, box masterdata.EventSummon) error {
	bs := user.Gacha.BannerStates[box.Base]
	if !EventCanAdvance(bs, box) {
		return fmt.Errorf("gacha %d: level %d is not done", box.Base, EventLevel(bs))
	}
	bs.GachaId = box.Base
	bs.BoxNumber = min(EventLevel(bs)+1, int32(len(box.Levels)))
	bs.BoxDrewCounts = map[int32]int32{}
	user.Gacha.BannerStates[box.Base] = bs
	return nil
}

// weightedPrize picks an unlimited prize by its Weight (0 counts as 10).
func weightedPrize(prizes []masterdata.BoxPrize) masterdata.BoxPrize {
	weight := func(p masterdata.BoxPrize) int32 {
		if p.Weight > 0 {
			return p.Weight
		}
		return 10
	}
	total := int32(0)
	for _, p := range prizes {
		total += weight(p)
	}
	roll := rand.Int31n(total)
	for _, p := range prizes {
		if roll < weight(p) {
			return p
		}
		roll -= weight(p)
	}
	return prizes[len(prizes)-1]
}
