package missions

import (
	"slices"

	"lunar-tear/server/internal/store"
)

// runScore is the score of the subjugation or exploration run this request
// finished, when it counts for the rule: a boss (bh) or exploration (ex) of
// the rule, and for a subjugation that names characters (ch), a deck with
// every one of them (upstream's boss_score_with_loadout). An exploration
// counts for any exploration of the same group, as upstream does.
func (cat *Catalog) runScore(r Rule, before, after *store.UserState) (int64, bool) {
	switch r.Kind {
	case "big_hunt_score":
		run := after.LatestBigHuntRun
		if run.FinishDatetime == 0 || run.FinishDatetime == before.LatestBigHuntRun.FinishDatetime {
			return 0, false
		}
		if len(r.Bosses) > 0 && !slices.Contains(r.Bosses, run.BigHuntBossId) {
			return 0, false
		}
		// The battle detail is saved before the finish request and cleared by it.
		infos := before.BigHuntBattleDetail.CostumeBattleInfo
		for _, ch := range r.Characters {
			if !slices.ContainsFunc(infos, func(i store.BigHuntCostumeBattleInfo) bool { return cat.costumeChar[i.CostumeId] == ch }) {
				return 0, false
			}
		}
		return run.Score, true
	case "explore_score":
		run := after.LatestExploreRun
		if run.FinishDatetime == 0 || run.FinishDatetime == before.LatestExploreRun.FinishDatetime {
			return 0, false
		}
		if len(r.Explores) > 0 && !slices.ContainsFunc(r.Explores, func(id int32) bool {
			return id == run.ExploreId || cat.exploreGroups[id] != 0 && cat.exploreGroups[id] == cat.exploreGroups[run.ExploreId]
		}) {
			return 0, false
		}
		return int64(run.Score), true
	}
	return 0, false
}
