package masterdata

import (
	"fmt"
	"sort"

	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/utils"
)

// Memoir drops, as upstream Lunar Tear rolls them: a drop row keeps its own
// rank (PartsInitialLotteryId) and picks among the run of consecutive drop rows
// of one series, rarity and rank it belongs to (buildPartsRuns).

// PartsLotteryWeight is how many memoir drop rows of one rarity carry a rank.
type PartsLotteryWeight struct {
	InitialLotteryId int32
	Weight           int32
}

// buildPartsRuns groups consecutive memoir drop rows (by BattleDropRewardId)
// of the same parts series, rarity and PartsInitialLotteryId: each row of a run
// maps to the run's parts ids.
func buildPartsRuns(rewards []EntityMBattleDropReward, parts *PartsCatalog) map[int32][]int32 {
	if parts == nil {
		return map[int32][]int32{}
	}
	var partsRewards []EntityMBattleDropReward
	for _, r := range rewards {
		if model.PossessionType(r.PossessionType) == model.PossessionTypeParts {
			partsRewards = append(partsRewards, r)
		}
	}
	sort.Slice(partsRewards, func(i, j int) bool { return partsRewards[i].BattleDropRewardId < partsRewards[j].BattleDropRewardId })

	sameRun := func(prev, cur EntityMBattleDropReward) bool {
		p, c := parts.PartsById[prev.PossessionId], parts.PartsById[cur.PossessionId]

		return cur.BattleDropRewardId == prev.BattleDropRewardId+1 &&
			parts.PartsSeriesByGroupId[p.PartsGroupId] == parts.PartsSeriesByGroupId[c.PartsGroupId] &&
			p.RarityType == c.RarityType &&
			p.PartsInitialLotteryId == c.PartsInitialLotteryId
	}

	runByDropRewardId := make(map[int32][]int32, len(partsRewards))
	for start := 0; start < len(partsRewards); {
		end := start + 1
		for end < len(partsRewards) && sameRun(partsRewards[end-1], partsRewards[end]) {
			end++
		}

		run := make([]int32, 0, end-start)
		for _, r := range partsRewards[start:end] {
			run = append(run, r.PossessionId)
		}
		for _, r := range partsRewards[start:end] {
			runByDropRewardId[r.BattleDropRewardId] = run
		}

		start = end
	}

	return runByDropRewardId
}

// buildDropInitialLotteries counts, per memoir rarity, the drop rows carrying
// each PartsInitialLotteryId. Bunker's own memoir drops (listed drops, chapter
// memoirs) have no drop row; they draw a rank from this.
func buildDropInitialLotteries(rewards []EntityMBattleDropReward, parts *PartsCatalog) map[int32][]PartsLotteryWeight {
	out := map[int32][]PartsLotteryWeight{}
	if parts == nil {
		return out
	}
	counts := map[int32]map[int32]int32{}
	for _, r := range rewards {
		if model.PossessionType(r.PossessionType) != model.PossessionTypeParts {
			continue
		}
		p, ok := parts.PartsById[r.PossessionId]
		if !ok {
			continue
		}
		if counts[p.RarityType] == nil {
			counts[p.RarityType] = map[int32]int32{}
		}
		counts[p.RarityType][p.PartsInitialLotteryId]++
	}
	for rarity, byLottery := range counts {
		for lottery, n := range byLottery {
			out[rarity] = append(out[rarity], PartsLotteryWeight{InitialLotteryId: lottery, Weight: n})
		}
		sort.Slice(out[rarity], func(i, j int) bool { return out[rarity][i].InitialLotteryId < out[rarity][j].InitialLotteryId })
	}
	return out
}

// loadDungeonFloors maps each quest of a memories dungeon chapter
// (EventQuestType 3) to its floor, the quest's sort order in its sequence.
func loadDungeonFloors(eventChapters []EntityMEventQuestChapter) (map[int32]int32, error) {
	groups, err := utils.ReadTable[EntityMEventQuestSequenceGroup]("m_event_quest_sequence_group")
	if err != nil {
		return nil, fmt.Errorf("load event quest sequence group table: %w", err)
	}
	sequences, err := utils.ReadTable[EntityMEventQuestSequence]("m_event_quest_sequence")
	if err != nil {
		return nil, fmt.Errorf("load event quest sequence table: %w", err)
	}
	sequenceIdsByGroupId := map[int32][]int32{}
	for _, g := range groups {
		sequenceIdsByGroupId[g.EventQuestSequenceGroupId] = append(sequenceIdsByGroupId[g.EventQuestSequenceGroupId], g.EventQuestSequenceId)
	}
	sequencesById := map[int32][]EntityMEventQuestSequence{}
	for _, s := range sequences {
		sequencesById[s.EventQuestSequenceId] = append(sequencesById[s.EventQuestSequenceId], s)
	}
	floors := map[int32]int32{}
	for _, ec := range eventChapters {
		if ec.EventQuestType != eventQuestTypeDungeon {
			continue
		}
		for _, sequenceId := range sequenceIdsByGroupId[ec.EventQuestSequenceGroupId] {
			for _, s := range sequencesById[sequenceId] {
				floors[s.QuestId] = s.SortOrder
			}
		}
	}
	return floors, nil
}
