package userdata

// Tables for Bunker's save additions (store.ExtState). The file name sorts
// last so these projections replace the empty placeholders registered earlier.

import (
	"log"
	"maps"
	"slices"
	"sort"

	"lunar-tear/server/internal/bunkercache"
	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/utils"
)

func init() {
	register("IUserLimitedOpen", func(user store.UserState) string {
		// Limited-time offers: with everything open, for their sale periods
		// (masterdata.LimitedOffers); with the Original calendar, each from its trigger.
		const targetShop, targetShopItemCell = 1, 5
		offers, shops := masterdata.LimitedOffers()
		rows := make([]map[string]any, 0, len(offers)+len(shops))
		row := func(kind, id int32, open, close int64) {
			rows = append(rows, map[string]any{"userId": user.UserId, "limitedOpenTargetType": kind, "targetId": id,
				"openDatetime": open, "closeDatetime": close, "latestVersion": open})
		}
		shopIds := make([]int32, 0, len(shops))
		for id := range shops {
			shopIds = append(shopIds, id)
		}
		sort.Slice(shopIds, func(i, j int) bool { return shopIds[i] < shopIds[j] })
		for _, id := range shopIds {
			row(targetShop, id, shops[id].OpenDatetime, shops[id].CloseDatetime)
		}
		calendar := gametime.CurrentCalendar() != nil
		for _, o := range offers {
			if !calendar {
				row(targetShopItemCell, o.ShopItemCellId, o.OpenDatetime, o.CloseDatetime)
				continue
			}
			// With the Original calendar an offer opens on its trigger (service.OpenLimitedOffers).
			if w, ok := user.Ext.LimitedOpens[o.ShopItemCellId]; ok {
				row(targetShopItemCell, o.ShopItemCellId, w.Open, w.Close)
			}
		}
		s, _ := utils.EncodeJSONMaps(rows...)
		return s
	})
	register("IUserMissionPassPoint", func(user store.UserState) string {
		ids := sortedKeys(user.Ext.MissionPass)
		rows := make([]map[string]any, 0, len(ids))
		for _, id := range ids {
			p := user.Ext.MissionPass[id]
			rows = append(rows, map[string]any{
				"userId":                       user.UserId,
				"missionPassId":                p.MissionPassId,
				"point":                        p.Point,
				"premiumRewardReceivedLevel":   p.PremiumRewardReceivedLevel,
				"noPremiumRewardReceivedLevel": p.NoPremiumRewardReceivedLevel,
				"latestVersion":                p.LatestVersion,
			})
		}
		s, _ := utils.EncodeJSONMaps(rows...)
		return s
	})
	register("IUserPossessionAutoConvert", func(user store.UserState) string {
		rows := make([]map[string]any, 0, len(user.Ext.AutoConverts))
		for _, c := range user.Ext.AutoConverts {
			rows = append(rows, map[string]any{
				"userId":           user.UserId,
				"possessionType":   c.PossessionType,
				"possessionId":     c.PossessionId,
				"fromCount":        c.FromCount,
				"toPossessionType": c.ToPossessionType,
				"toPossessionId":   c.ToPossessionId,
				"toCount":          c.ToCount,
				"convertDatetime":  c.ConvertDatetime,
				"latestVersion":    c.LatestVersion,
			})
		}
		s, _ := utils.EncodeJSONMaps(rows...)
		return s
	})
	register("IUserCostumeLevelBonusReleaseStatus", func(user store.UserState) string {
		s, _ := utils.EncodeJSONMaps(levelBonusRecords(user)...)
		return s
	})
	// The Arena's tables are upstream's projections (proj_pvp.go) since Bunker
	// moved to upstream's Arena.
}

func sortedKeys[V any](m map[int32]V) []int32 {
	ids := make([]int32, 0, len(m))
	for id := range m {
		ids = append(ids, id)
	}
	sort.Slice(ids, func(i, j int) bool { return ids[i] < ids[j] })
	return ids
}

type levelBonusTables struct {
	bonusId map[int32]int32   // CostumeId -> CostumeLevelBonusId
	levels  map[int32][]int32 // CostumeLevelBonusId -> bonus levels, ascending
}

var levelBonuses = bunkercache.Value(func() levelBonusTables {
	t := levelBonusTables{bonusId: map[int32]int32{}, levels: map[int32][]int32{}}
	costumes, err := utils.ReadTable[masterdata.EntityMCostume]("m_costume")
	if err != nil {
		log.Printf("[userdata] m_costume: %v", err)
	}
	for _, c := range costumes {
		t.bonusId[c.CostumeId] = c.CostumeLevelBonusId
	}
	bonuses, err := utils.ReadTable[masterdata.EntityMCostumeLevelBonus]("m_costume_level_bonus")
	if err != nil {
		log.Printf("[userdata] m_costume_level_bonus: %v", err)
	}
	for _, b := range bonuses {
		t.levels[b.CostumeLevelBonusId] = append(t.levels[b.CostumeLevelBonusId], b.Level)
	}
	for _, l := range t.levels {
		sort.Slice(l, func(i, j int) bool { return l[i] < l[j] })
	}
	return t
})

// LevelBonusReleased is the highest level bonus a costume at this level has released (0: none).
func LevelBonusReleased(costumeId, level int32) int32 {
	t := levelBonuses()
	var released int32
	for _, l := range t.levels[t.bonusId[costumeId]] {
		if l <= level {
			released = l
		}
	}
	return released
}

// levelBonusRecords: for each owned costume with a released level bonus, the
// highest bonus released and the highest the player has seen. The game shows
// the bonus popup while the first is above the second. Bonuses at level 1 come
// with the costume and count as seen.
func levelBonusRecords(user store.UserState) []map[string]any {
	best, version := costumeBonusLevels(user)
	ids := sortedKeys(best)
	rows := make([]map[string]any, 0, len(ids))
	for _, id := range ids {
		released := LevelBonusReleased(id, best[id])
		if released == 0 {
			continue
		}
		confirmed, ok := user.CostumeLevelBonusSeenLevels[id]
		if !ok {
			confirmed = LevelBonusReleased(id, 1)
		}
		rows = append(rows, map[string]any{
			"userId":                 user.UserId,
			"costumeId":              id,
			"lastReleasedBonusLevel": released,
			"confirmedBonusLevel":    confirmed,
			"latestVersion":          version[id],
		})
	}
	return rows
}

// costumeBonusLevels is, per costume id, the level its bonuses are released
// to and its newest change: the highest level owned, or the level kept from an
// official dump for a costume the player no longer has (ExtState.LevelBonusKept).
func costumeBonusLevels(user store.UserState) (level map[int32]int32, version map[int32]int64) {
	level, version = map[int32]int32{}, map[int32]int64{}
	for _, c := range user.Costumes {
		level[c.CostumeId] = max(level[c.CostumeId], c.Level)
		version[c.CostumeId] = max(version[c.CostumeId], c.LatestVersion, c.AcquisitionDatetime)
	}
	for id, kept := range user.Ext.LevelBonusKept {
		level[id] = max(level[id], kept)
	}
	return level, version
}

// bunkerChangedTables lists the client tables for ExtState that changed.
func bunkerChangedTables(before, after *store.UserState) []string {
	var out []string
	if !mapsEqualSimple(before.Ext.MissionPass, after.Ext.MissionPass) {
		out = append(out, "IUserMissionPassPoint")
	}
	if !mapsEqualSimple(before.Ext.LimitedOpens, after.Ext.LimitedOpens) {
		out = append(out, "IUserLimitedOpen")
	}
	if !slices.Equal(before.Ext.AutoConverts, after.Ext.AutoConverts) {
		out = append(out, "IUserPossessionAutoConvert")
	}
	if !maps.Equal(before.CostumeLevelBonusSeenLevels, after.CostumeLevelBonusSeenLevels) || !costumeLevelsEqual(before, after) {
		out = append(out, "IUserCostumeLevelBonusReleaseStatus")
	}
	out = append(out, costumeChangedTables(before, after)...)
	out = append(out, viewerChangedTables(before, after)...)
	return out
}

func costumeLevelsEqual(before, after *store.UserState) bool {
	if len(before.Costumes) != len(after.Costumes) {
		return false
	}
	for id, c := range after.Costumes {
		if b, ok := before.Costumes[id]; !ok || b.Level != c.Level {
			return false
		}
	}
	return true
}

func bunkerKeyFields(table string) []string {
	switch table {
	case "IUserMissionPassPoint":
		return []string{"userId", "missionPassId"}
	case "IUserPossessionAutoConvert":
		return []string{"userId", "possessionType", "possessionId"}
	case "IUserEventQuestDailyGroupCompleteReward":
		return []string{"userId"}
	case "IUserQuestSceneChoice":
		return []string{"userId", "questSceneChoiceGroupingId"}
	case "IUserQuestSceneChoiceHistory":
		return []string{"userId", "questSceneChoiceEffectId"}
	case "IUserQuestReplayFlowRewardGroup":
		return []string{"userId", "questReplayFlowRewardGroupId"}
	case "IUserCostumeLevelBonusReleaseStatus":
		return []string{"userId", "costumeId"}
	case "IUserPvpStatus", "IUserPvpDefenseDeck":
		return []string{"userId"}
	case "IUserPvpWeeklyResult":
		return []string{"userId", "pvpWeeklyVersion"}
	}
	if keys := viewerKeyFields(table); keys != nil {
		return keys
	}
	return costumeDerivedKeyFields(table)
}
