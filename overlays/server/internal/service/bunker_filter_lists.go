package service

import (
	"fmt"
	"strconv"
	"strings"

	md "lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// The first Exchange row reserves bits 16..19 for restoring saved filters.
// Only send the (larger) offer and quest details when a choice needs them.
const (
	restorePremium = 1 << (16 + iota)
	restoreQuests
	premiumDetails
	questDetails
)

const (
	sourceRow    = -2
	sourceDetail = -3
)

func (f *filterSnapshot) questSource(c md.EntityMEventQuestChapter) {
	textID := c.NameEventQuestTextId
	if textID == 0 {
		textID = c.EventQuestChapterId
	}
	title := f.names[filterKey{filterQuestTitle, textID}]
	if title == "" {
		title = f.text.text("quest.event.chapter_title." + strconv.Itoa(int(textID)))
	}
	fmt.Fprintf(&f.out, "-2\t2\t%d\t%d\t%s\n", c.EventQuestChapterId, c.EventQuestType, strings.Join(strings.Fields(title), " "))
}

// Before the ordinary offers, report which current Premium or Subquest rows
// lead to each exchange. Negative slots are ignored by older detail readers.
// A shared shop gets one link per source, regardless of its number of offers.
func (f *filterSnapshot) exchangeSources(rows []filterRequest, chapters []md.EntityMEventQuestChapter, links []md.EntityMEventQuestLink) {
	if len(rows) == 0 {
		return
	}
	request := rows[0].category
	medals := map[int32][]int32{}
	seen := bannerSeen{}
	for _, e := range f.cat.GachaEntries {
		if e.GachaLabelType != model.GachaLabelPremium || !gachaActiveAt(e, f.now) || !gachaUnlockedFor(e, f.u) ||
			!seen.first(md.SummonRunKey(e.GachaId, e.BannerAssetName)) {
			continue
		}
		if request&restorePremium != 0 {
			slot := sourceRow
			if request&premiumDetails != 0 {
				slot = sourceDetail
			}
			f.drawOptions(slot, e.GachaId, &e)
		}
		if id := e.MedalConsumableItemId; id > 0 {
			medals[id] = append(medals[id], e.GachaId)
		}
	}
	shops := map[int32]int32{}
	for _, link := range links {
		if link.DestinationDomainType == 3 && link.EventQuestLinkId > 0 { // Exchange shortcut
			shops[link.EventQuestLinkId] = link.DestinationDomainId
		}
	}
	events := map[int32][]int32{}
	var quests []filterRequest
	for _, c := range chapters {
		if c.StartDatetime > f.now || f.now >= c.EndDatetime {
			continue
		}
		if request&restoreQuests != 0 {
			if request&questDetails != 0 {
				quests = append(quests, filterRequest{c.EventQuestChapterId, c.EventQuestType})
			} else {
				f.questSource(c)
			}
		}
		if id := shops[c.EventQuestLinkId]; id > 0 {
			events[id] = append(events[id], c.EventQuestChapterId)
		}
	}
	if len(quests) != 0 {
		f.quests(quests, true)
	}
	if request&(restorePremium|restoreQuests) != 0 {
		f.out.WriteString("-4\t0\t0\t\n")
	}
	for i, row := range rows {
		for _, id := range events[row.id] {
			fmt.Fprintf(&f.out, "-1\t%d\t2\t%d\n", i, id)
		}
		linked := map[int32]bool{}
		for _, cell := range f.cat.Shop.ExchangeShopCells[row.id] {
			item := f.cat.Shop.Items[cell.ShopItemId]
			if item.PriceType != model.PriceTypeConsumableItem || linked[item.PriceId] {
				continue
			}
			linked[item.PriceId] = true
			for _, id := range medals[item.PriceId] {
				fmt.Fprintf(&f.out, "-1\t%d\t1\t%d\n", i, id)
			}
		}
	}
}

func filterBand(value, low, mid, high int32) uint32 {
	switch {
	case value < low:
		return 1
	case value < mid:
		return 2
	case value < high:
		return 4
	default:
		return 8
	}
}

// Prices in the original platform table are decimal strings, even though
// the generated model declares int32. Use the same yen tiers as the store.
type filterPayment struct {
	_                      struct{} `msgpack:",array"`
	ID, Platform, Currency int32
	Price                  string
}

func (f *filterSnapshot) shops(rows []filterRequest) {
	shop := f.cat.Shop
	tabs := map[int32]md.EntityMShop{}
	for _, s := range table[md.EntityMShop]("m_shop") {
		tabs[s.ShopId] = s
	}
	groups := map[int32][]md.EntityMShopItemCellGroup{}
	for _, g := range table[md.EntityMShopItemCellGroup]("m_shop_item_cell_group") {
		groups[g.ShopItemCellGroupId] = append(groups[g.ShopItemCellGroupId], g)
	}
	cells := map[int32][]int32{}
	for _, c := range table[md.EntityMShopItemCell]("m_shop_item_cell") {
		cells[c.ShopItemCellId] = append(cells[c.ShopItemCellId], c.ShopItemId)
	}
	terms := map[int32]md.EntityMShopItemCellTerm{}
	for _, t := range table[md.EntityMShopItemCellTerm]("m_shop_item_cell_term") {
		terms[t.ShopItemCellTermId] = t
	}
	prices := map[int32]int32{}
	for _, p := range table[filterPayment]("m_platform_payment_price") {
		if v, err := strconv.ParseFloat(p.Price, 64); err == nil && (p.Platform == 2 || prices[p.ID] == 0) {
			prices[p.ID] = int32(v)
		}
	}
	limited := map[int32]bool{}
	offers, _ := md.LimitedOffers()
	for _, o := range offers {
		limited[o.ShopItemCellId] = true
	}
	for i, row := range rows {
		s, ok := tabs[row.id]
		if !ok {
			continue
		}
		for _, g := range groups[s.ShopItemCellGroupId] {
			end := s.EndDatetime
			if t, ok := terms[g.ShopItemCellTermId]; ok {
				if f.now < t.StartDatetime || (t.EndDatetime > 0 && f.now >= t.EndDatetime) {
					continue
				}
				if t.EndDatetime > 0 && t.EndDatetime < end {
					end = t.EndDatetime
				}
			}
			if limited[g.ShopItemCellId] && f.calendar {
				w := f.u.Ext.LimitedOpens[g.ShopItemCellId]
				if f.now < w.Open || f.now >= w.Close {
					continue
				}
				end = min(end, w.Close)
			}
			for _, id := range cells[g.ShopItemCellId] {
				item, ok := shop.Items[id]
				if !ok || shop.ClosedRecordItems[id] != 0 {
					continue
				}
				var flags uint32
				names := []string{"#" + strconv.Itoa(int(id))}
				if limited[g.ShopItemCellId] || (end > f.now && end < neverEnds) {
					flags |= fLimited
				}
				if item.ShopPromotionType == 3 || item.RegularPrice > item.Price && item.PriceType != model.PriceTypePlatformPayment {
					flags |= fSale
				}
				bought := f.u.ShopItems[id]
				stock := shop.LimitedStock[item.ShopItemLimitedStockId]
				if !exceedsShopStock(shop, f.u, id, 1) || stock.Expired(bought.BoughtCount, bought.LatestBoughtCountChangedDatetime, f.now) {
					flags |= fRemaining
				}
				if item.PriceType == model.PriceTypeConsumableItem {
					if f.u.ConsumableItems[item.PriceId] > 0 {
						flags |= fCurrency
					}
					var dummy uint32
					names = append(names, f.reward(6, item.PriceId, &dummy))
				}
				if flags&fRemaining != 0 && f.canPay(item.PriceType, item.PriceId, item.Price) {
					flags |= fAffordable
				}
				price := item.Price
				if item.PriceType == model.PriceTypePlatformPayment {
					var found bool
					price, found = prices[item.PriceId]
					if !found {
						price = -1
					}
				}
				if price == 0 {
					flags |= fFree
				}
				if price > 0 {
					flags |= filterBand(price, 1000, 3000, 6000) * fCost
				}
				if name := f.text.text("shop.item.name." + strconv.Itoa(int(item.NameShopTextId))); name != "" {
					names = append(names, name)
				}
				for _, r := range shop.Contents[id] {
					names = append(names, f.reward(r.PossessionType, r.PossessionId, &flags))
				}
				if len(shop.MissionPacks[id]) > 0 {
					names = append(names, "missions")
					flags |= fOther
				}
				f.add(i, flags, end, names...)
			}
		}
	}
}

func (f *filterSnapshot) quests(rows []filterRequest, sources bool) {
	cat := f.cat.Quest
	chapters := map[int32]md.EntityMEventQuestChapter{}
	byType := map[int32][]md.EntityMEventQuestChapter{}
	for _, c := range table[md.EntityMEventQuestChapter]("m_event_quest_chapter") {
		chapters[c.EventQuestChapterId] = c
		if c.StartDatetime <= f.now && f.now < c.EndDatetime {
			byType[c.EventQuestType] = append(byType[c.EventQuestType], c)
		}
	}
	seq := map[int32][]int32{}
	for _, s := range table[md.EntityMEventQuestSequence]("m_event_quest_sequence") {
		seq[s.EventQuestSequenceId] = append(seq[s.EventQuestSequenceId], s.QuestId)
	}
	groups := map[int32][]md.EntityMEventQuestSequenceGroup{}
	for _, g := range table[md.EntityMEventQuestSequenceGroup]("m_event_quest_sequence_group") {
		groups[g.EventQuestSequenceGroupId] = append(groups[g.EventQuestSequenceGroupId], g)
	}
	for i, row := range rows {
		matches := byType[row.category]
		if c, ok := chapters[row.id]; ok {
			matches = []md.EntityMEventQuestChapter{c}
		}
		for _, c := range matches {
			if sources {
				f.questSource(c)
				i = sourceDetail
			}
			for _, g := range groups[c.EventQuestSequenceGroupId] {
				for _, id := range seq[g.EventQuestSequenceId] {
					q, ok := cat.QuestById[id]
					if !ok {
						continue
					}
					var flags uint32
					if g.DifficultyType >= 1 && g.DifficultyType <= 4 {
						flags |= fNormal << (g.DifficultyType - 1)
					}
					if f.u.Quests[id].ClearCount == 0 {
						flags |= fUncleared
					}
					flags |= filterBand(q.Stamina, 1, 11, 21) * fCost
					if q.RecommendedDeckPower > 0 {
						flags |= filterBand(q.RecommendedDeckPower, 30001, 100001, 200001) * fForce
					}
					names := []string{"#" + strconv.Itoa(int(id))}
					for _, m := range cat.MissionIdsByQuestId[id] {
						if !f.u.QuestMissions[store.QuestMissionKey{QuestId: id, QuestMissionId: m}].IsClear {
							flags |= fMissions
						}
						for _, r := range cat.MissionRewardsByMissionId[m] {
							names = append(names, f.reward(r.PossessionType, r.PossessionId, &flags))
						}
					}
					for _, r := range cat.FirstClearRewardsByGroupId[q.QuestFirstClearRewardGroupId] {
						names = append(names, f.reward(r.PossessionType, r.PossessionId, &flags))
					}
					for _, drop := range cat.PickupRewardIdsByGroupId[q.QuestPickupRewardGroupId] {
						if r, ok := cat.BattleDropRewardById[drop]; ok {
							names = append(names, f.reward(r.PossessionType, r.PossessionId, &flags))
						}
					}
					if q.Gold > 0 {
						names = append(names, "gold")
						flags |= fItems
					}
					f.add(i, flags, c.EndDatetime, strings.Join(names, " "))
				}
			}
		}
	}
}
