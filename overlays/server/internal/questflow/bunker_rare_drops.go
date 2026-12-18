package questflow

import (
	"lunar-tear/server/internal/campaign"
	"lunar-tear/server/internal/model"
)

// Rare drops a quest screen shows but the live game rarely dropped. Bunker
// pays every shown drop on each clear (pickupDrops), which made Zenith's
// Brilliance certain on every Dark Memory run. nierrein.guide gives the
// purple slot of a daily Dark quest a 0.5% chance, 60% of it Zenith's
// Brilliance ("4000 dailies runs to get 12"), players reported 0.2-0.3%:
// about 1 in 333 runs. Drop rate bonuses raise it (boostedHit). Only Dark
// Memory quests show it (EventQuestType 7, END_CONTENTS: 189 quests in the
// master data); another quest that shows it pays it as shown.
var rareDropOneIn = map[int32]int64{
	322002: 333, // Zenith's Brilliance
}

// rollRareDrops keeps each shown rare drop of a Dark Memory quest only when
// its roll hits; other drops, and other quests' drops, pass through.
func rollRareDrops(drops []RewardGrant, target campaign.QuestTarget, boost dropBoost, roll func(int64) int64) []RewardGrant {
	if target.QuestType != campaign.QuestTypeEventQuest || target.EventQuestType != eventQuestTypeEndContents {
		return drops
	}
	out := drops[:0:0]
	for _, d := range drops {
		if oneIn, ok := rareDropOneIn[d.PossessionId]; ok && d.PossessionType == model.PossessionTypeMaterial {
			if !boostedHit(oneIn, boost.of(d.PossessionType, d.PossessionId), roll) {
				continue
			}
		}
		out = append(out, d)
	}
	return out
}
