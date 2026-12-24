package masterdata

import (
	"slices"

	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/utils"
)

const AllInOneID int32 = 9800001
const AllInOneAsset = "bunker_all"
const AllInOneTitle = "Bunker's All in One"

// All in One uses the Library catalog, including event, story and exchange
// costumes. Each collectible contributes exactly one slot, regardless of rarity.
func (pool *GachaCatalog) LoadAllInOnePool(q *QuestCatalog) error {
	costumes, err := utils.ReadTable[EntityMCatalogCostume]("m_catalog_costume")
	if err != nil {
		return err
	}
	weapons, err := utils.ReadTable[EntityMCatalogWeapon]("m_catalog_weapon")
	if err != nil {
		return err
	}
	stages, err := utils.ReadTable[EntityMWeaponEvolutionGroup]("m_weapon_evolution_group")
	if err != nil {
		return err
	}
	excluded := storyWeapons(q, stages)
	items := make([]GachaPoolItem, 0, len(costumes)+len(weapons))
	groups := make(map[[2]int32]int32, len(costumes)+len(weapons))
	seen := make(map[int32]bool)
	for _, row := range costumes {
		c, ok := q.CostumeById[row.CostumeId]
		if !ok || seen[c.CostumeId] {
			continue
		}
		seen[c.CostumeId] = true
		items = append(items, GachaPoolItem{
			PossessionType: int32(model.PossessionTypeCostume), PossessionId: c.CostumeId,
			RarityType: c.RarityType, CharacterId: c.CharacterId,
		})
		if c.CostumeId == twoPCostume {
			groups[[2]int32{int32(model.PossessionTypeCostume), c.CostumeId}] = twoPCharacter
		}
	}
	for _, row := range weapons {
		w, ok := q.WeaponById[row.WeaponId]
		if !ok || excluded[w.WeaponId] {
			continue
		}
		excluded[w.WeaponId] = true
		items = append(items, GachaPoolItem{
			PossessionType: int32(model.PossessionTypeWeapon), PossessionId: w.WeaponId, RarityType: w.RarityType,
		})
		groups[[2]int32{int32(model.PossessionTypeWeapon), w.WeaponId}] = w.WeaponType
	}
	pool.AllInOne = items
	pool.allInOneGroups = groups
	pool.allInOneWeapons = revealWeapons(q, stages)
	return nil
}

// 2P shares 2B's character ID, but the game names and pictures 2P on its own.
const twoPCostume, twoPCharacter int32 = 34010, 100001

// AllInOneGroup is the character of a costume, or the type of a weapon: what
// the player chooses by before any exact item.
func (pool *GachaCatalog) AllInOneGroup(item GachaPoolItem) int32 {
	if group, ok := pool.allInOneGroups[[2]int32{item.PossessionType, item.PossessionId}]; ok {
		return group
	}
	return item.CharacterId
}

// AllInOneFor is the part of the pool the player chose, each item once. A
// choice nothing is left of (items missing from this game version) is
// everything, as no draw may come up empty.
func (pool *GachaCatalog) AllInOneFor(c store.AllInOneChoice) []GachaPoolItem {
	var chosen []GachaPoolItem
	for _, item := range pool.AllInOne {
		group := pool.AllInOneGroup(item)
		if slices.ContainsFunc(c.Picks, func(p store.AllInOnePick) bool {
			return p.Kind == item.PossessionType && p.Group == group &&
				(len(p.Items) == 0 || slices.Contains(p.Items, item.PossessionId))
		}) {
			chosen = append(chosen, item)
		}
	}
	if len(chosen) == 0 {
		return pool.AllInOne
	}
	return chosen
}

// Follow main-quest rewards on all difficulties, including the opening scene.
// Dark weapons have several independently catalogued stages in one evolution
// group. Exclude the entire family without losing unrelated subquest weapons.
func storyWeapons(q *QuestCatalog, stages []EntityMWeaponEvolutionGroup) map[int32]bool {
	weapons := map[int32]bool{}
	collect := func(kind, id int32) {
		switch model.PossessionType(kind) {
		case model.PossessionTypeWeapon, model.PossessionTypeWeaponEnhanced:
			weapons[id] = true
		}
	}
	rewards := func(group int32) {
		for _, r := range q.FirstClearRewardsByGroupId[group] {
			collect(r.PossessionType, r.PossessionId)
		}
	}
	for id := range q.MainQuestChapterIdByQuestId {
		rewards(q.QuestById[id].QuestFirstClearRewardGroupId)
		for _, sw := range q.FirstClearRewardSwitchesByQuestId[id] {
			rewards(sw.QuestFirstClearRewardGroupId)
		}
		for _, scene := range q.SceneIdsByQuestId[id] {
			for _, r := range q.SceneGrantsBySceneId[scene] {
				collect(r.PossessionType, r.PossessionId)
			}
		}
	}
	groups := map[int32]bool{}
	for _, stage := range stages {
		if weapons[stage.WeaponId] {
			groups[stage.WeaponEvolutionGroupId] = true
		}
	}
	for _, stage := range stages {
		if groups[stage.WeaponEvolutionGroupId] {
			weapons[stage.WeaponId] = true
		}
	}
	return weapons
}

// The client looks up each costume's weapon to build the preview and reveal.
// The All in One grant path never awards this display reference as a bonus.
func (pool *GachaCatalog) AllInOneDisplayWeapon(costumeID int32) int32 {
	return pool.allInOneWeapons[costumeID]
}

// Reborn costumes point at the final five-star Dark weapon. Unity cannot
// reveal a five-star weapon in a summon. Use the first four-star stage of
// that same weapon for presentation only, without changing any other banner.
func revealWeapons(q *QuestCatalog, stages []EntityMWeaponEvolutionGroup) map[int32]int32 {
	family := make(map[int32]int32)
	fourStar := make(map[int32]EntityMWeaponEvolutionGroup)
	for _, stage := range stages {
		group := stage.WeaponEvolutionGroupId
		family[stage.WeaponId] = group
		if q.WeaponById[stage.WeaponId].RarityType == model.RaritySSRare {
			if old, ok := fourStar[group]; !ok || stage.EvolutionOrder < old.EvolutionOrder {
				fourStar[group] = stage
			}
		}
	}
	refs := CostumeWeaponPairings()
	for costume, weapon := range refs {
		if q.WeaponById[weapon].RarityType == model.RarityLegend {
			refs[costume] = fourStar[family[weapon]].WeaponId
		}
	}
	return refs
}

// Emil (Puzzling Oddity), 2B (Shattered Battler), Zero (Progenitor Sister).
var allInOneCards = [...]int32{22004, 24008, 21002}

// Register after the calendar and custom offer filters. Keep the art and pool
// ready even when the mod is off so the next Summons request can enable it.
func WithAllInOne(entries []store.GachaCatalogEntry, pool *GachaCatalog) []store.GachaCatalogEntry {
	if pool == nil || len(pool.AllInOne) == 0 {
		return entries
	}
	for _, e := range entries {
		if e.GachaId == AllInOneID {
			return entries
		}
	}
	offer := store.GachaCatalogEntry{
		GachaDecorationType: model.GachaDecorationFestival,
		GachaId:             AllInOneID, GroupId: AllInOneID, BannerAssetName: AllInOneAsset,
		GachaLabelType: model.GachaLabelPremium, GachaModeType: model.GachaModeBasic,
		GachaAutoResetType: model.GachaAutoResetNone, IsUserGachaUnlock: true,
		UnlockConditionType: model.GachaUnlockNone, SortOrder: -100000000,
		StartDatetime: 1, EndDatetime: 4102444799000,
	}
	// Only present drawable costumes. Cards have no featured rate.
	available := map[int32]bool{}
	for _, item := range pool.AllInOne {
		if item.PossessionType == int32(model.PossessionTypeCostume) {
			available[item.PossessionId] = true
		}
	}
	for _, id := range allInOneCards {
		if available[id] {
			offer.PromotionItems = append(offer.PromotionItems, store.GachaPromotionItem{
				PossessionType: int32(model.PossessionTypeCostume), PossessionId: id,
				BonusPossessionType: int32(model.PossessionTypeWeapon), BonusPossessionId: pool.AllInOneDisplayWeapon(id),
			})
		}
	}
	for _, n := range []int32{1, 10} {
		offer.PricePhases = append(offer.PricePhases, store.GachaPricePhaseEntry{
			PhaseId:   AllInOneID*model.PhaseIdMultiplier + int32(len(offer.PricePhases)) + 1,
			PriceType: model.PriceTypeGem, DrawCount: n,
		})
	}
	return append([]store.GachaCatalogEntry{offer}, entries...)
}
