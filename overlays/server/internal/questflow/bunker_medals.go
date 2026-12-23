package questflow

import "lunar-tear/server/internal/model"

// eventMedalBase maps the medal variants two event chapters drop to the medal
// their exchange takes. Chapter 508 (Coffin of Repose) drops 53 and 54 but its
// shop 6005 takes 22; chapter 513 (Rhythm's Citadel) drops 63, 64 and 65 but
// its shop 6010 takes 29. JP reruns instead link directly to shops
// 6025 and 6030, which accept the original variant IDs.
// The same mapping as the Lunar Tear Comfort Mod by NavHobbyDev (MIT).
var eventMedalBase = map[int32]int32{53: 22, 54: 22, 63: 29, 64: 29, 65: 29}

func (h *QuestHandler) chapterMedals(chapter int32, drops []RewardGrant) []RewardGrant {
	// Check the link on the exact chapter copy. The first run and rerun
	// can both be open, with different prices and currencies.
	switch chapter % 10_000_000 {
	case 508:
		if chapterLinkOf(h, chapter) == 43 { // shop 6025
			return drops
		}
	case 513:
		if chapterLinkOf(h, chapter) == 50 { // shop 6030
			return drops
		}
	}
	return spendableMedals(drops)
}

// spendableMedals turns those variants in a quest's drops into the medal the
// event's shop takes, one for one.
func spendableMedals(drops []RewardGrant) []RewardGrant {
	for i, d := range drops {
		if d.PossessionType != model.PossessionTypeConsumableItem {
			continue
		}
		if base, ok := eventMedalBase[d.PossessionId]; ok {
			drops[i].PossessionId = base
		}
	}
	return drops
}
