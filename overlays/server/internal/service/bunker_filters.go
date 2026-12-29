package service

// The single-player game and server share the save directory. Requests only
// describe rows already shown by Unity. No prices, availability or saves are
// changed, and no network endpoint or player identifier is exposed.
import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"log"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"

	"lunar-tear/server/internal/gametime"
	md "lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/runtime"
	"lunar-tear/server/internal/store"
)

type filterStore interface {
	SharedDeviceID() (string, error)
	GetUserByUUID(string) (int64, error)
	LoadUser(int64) (store.UserState, error)
}

// Keep these bit groups in sync with filter_options.h and GameFilterOptions.
// A record is a single offer, quest or draw option, not the union of a tab.
const (
	fAffordable = 1 << iota
	fRemaining
	fMissingCostume
	fFour
	fPity
	fUncleared
	fMissions
	fCurrency
	fMissingWeapon
	fFree
	fSale
	fLimited
	fGems
	fWeapons
	fCostumes
	fMaterials
	fItems
	fCompanions
	fOther
	fNormal
)
const (
	fCost    = 1 << 23
	fForce   = 1 << 27
	fHasPity = 1 << 31
)

type filterKey struct{ kind, id int32 }
type filterNames map[filterKey]string

// Positive kinds are possession types. Reruns share their original title ID.
const filterQuestTitle = -1

type filterRequest struct{ id, category int32 }
type filterSnapshot struct {
	cat               *runtime.Catalogs
	u                 *store.UserState
	now               int64
	calendar          bool
	names             filterNames
	text              *gameText
	costumes, weapons map[int32]bool
	out               bytes.Buffer
}

func readFilterNames(dir, tools string) filterNames {
	// Mobile passes its private tools folder. Switch keeps Pod Programs
	// beside the save, while desktop players have a separate pods folder.
	var root string
	for _, candidate := range []string{tools, dir, filepath.Join(dir, "..", "pods"), filepath.Join(dir, "..", "tools")} {
		if candidate == "" {
			continue
		}
		path := filepath.Join(candidate, "names")
		if info, err := os.Stat(path); err == nil && info.IsDir() {
			root = path
			break
		}
	}
	names := filterNames{}
	if root == "" {
		return names
	}
	for k, file := range map[int32]string{
		1: "costumes", 2: "weapons", 3: "companions", 4: "parts", 5: "materials", 6: "consumables",
		13: "important_items", 14: "thoughts", filterQuestTitle: "event_quests",
	} {
		raw, err := os.ReadFile(filepath.Join(root, file+".json"))
		if err != nil {
			continue
		}
		var data struct {
			Records []struct {
				ID        int32
				Name      string
				Character string `json:"character_name"`
				TextKey   string `json:"matched_text_key"`
			}
		}
		if json.Unmarshal(raw, &data) != nil {
			continue
		}
		for _, r := range data.Records {
			if k == filterQuestTitle {
				if _, err := fmt.Sscanf(r.TextKey, "quest.event.chapter_title.%d", &r.ID); err != nil {
					continue
				}
			}
			if r.Name != "" {
				names[filterKey{k, r.ID}] = strings.TrimSpace(r.Character + " " + r.Name)
			}
		}
	}
	return names
}

func KeepGameFilters(ctx context.Context, dir string, users filterStore, holder *runtime.Holder, toolsDir func() string) {
	input := filepath.Join(dir, "filter-request")
	output := filepath.Join(dir, "filter-rows.tsv")
	ready := filepath.Join(dir, "filter-ready")
	os.Remove(input)
	os.Remove(output)
	if err := os.WriteFile(ready, []byte("1"), 0600); err != nil {
		return
	}
	go func() {
		tick := time.NewTicker(180 * time.Millisecond)
		defer tick.Stop()
		defer os.Remove(ready)
		var names filterNames
		for {
			select {
			case <-ctx.Done():
				return
			case <-tick.C:
				if _, err := os.Stat(input); err != nil {
					continue
				}
				raw, err := os.ReadFile(input)
				if err != nil {
					continue
				}
				os.Remove(input)
				token, kind, rows := parseFilterRequest(raw)
				if len(rows) == 0 {
					continue
				}
				uuid, err := users.SharedDeviceID()
				if err != nil || uuid == "" {
					continue
				}
				id, err := users.GetUserByUUID(uuid)
				if err != nil {
					continue
				}
				u, err := users.LoadUser(id)
				if err != nil {
					continue
				}
				if names == nil {
					names = readFilterNames(dir, toolsDir())
				}
				result := gameFilterRows(token, kind, rows, holder.Get(), &u, names)
				if ctx.Err() != nil {
					return
				}
				if err = os.WriteFile(output+".tmp", result, 0600); err == nil {
					err = os.Rename(output+".tmp", output)
				}
				if err != nil {
					log.Printf("filter rows: %v", err)
				}
			}
		}
	}()
}

func parseFilterRequest(raw []byte) (int64, int, []filterRequest) {
	var token int64
	var kind, count int
	in := bufio.NewReader(bytes.NewReader(raw))
	if _, err := fmt.Fscan(in, &token, &kind, &count); err != nil || token <= 0 || kind < 1 || kind > 4 || count < 1 || count > 2048 {
		return 0, 0, nil
	}
	rows := make([]filterRequest, count)
	for i := range rows {
		if _, err := fmt.Fscan(in, &rows[i].id, &rows[i].category); err != nil {
			return 0, 0, nil
		}
	}
	return token, kind, rows
}

func gameFilterRows(token int64, kind int, rows []filterRequest, cat *runtime.Catalogs, u *store.UserState, names filterNames) []byte {
	f := filterSnapshot{cat: cat, u: u, now: gametime.NowMillis(), calendar: gametime.CurrentCalendar() != nil, names: names, text: openGameText(), costumes: map[int32]bool{}, weapons: map[int32]bool{}}
	defer f.text.close()
	for _, c := range u.Costumes {
		f.costumes[c.CostumeId] = true
	}
	for _, w := range u.Weapons {
		f.weapons[w.WeaponId] = true
	}
	for id, w := range u.WeaponNotes {
		if w.FirstAcquisitionDatetime > 0 {
			f.weapons[id] = true
		}
	}
	mode := 0
	if f.calendar {
		mode = 1
	}
	fmt.Fprintf(&f.out, "%d\t%d\t%d\n", token, mode, f.now)
	switch kind {
	case 1:
		for i, r := range rows {
			f.summon(i, r.id)
		}
	case 2:
		f.quests(rows, false)
	case 3, 4:
		if kind == 4 {
			f.exchangeSources(rows, table[md.EntityMEventQuestChapter]("m_event_quest_chapter"), table[md.EntityMEventQuestLink]("m_event_quest_link"))
		}
		f.shops(rows)
	}
	return f.out.Bytes()
}

func (f *filterSnapshot) add(i int, flags uint32, end int64, names ...string) {
	if end <= f.now || end >= neverEnds {
		end = 0
	}
	search := strings.ToLower(strings.Join(strings.Fields(strings.Join(names, " ")), " "))
	fmt.Fprintf(&f.out, "%d\t%d\t%d\t%s\n", i, flags, end, search)
}

func (f *filterSnapshot) reward(kind, id int32, flags *uint32) string {
	if kind >= 7 && kind <= 10 {
		kind -= 6
	}
	key := filterKey{kind, id}
	switch model.PossessionType(kind) {
	case model.PossessionTypeFreeGem, model.PossessionTypePaidGem:
		*flags |= fGems
		return "gems"
	case model.PossessionTypeCostume:
		*flags |= fCostumes
		if !f.costumes[id] {
			*flags |= fMissingCostume
		}
	case model.PossessionTypeWeapon:
		*flags |= fWeapons
		if !f.weapons[id] {
			*flags |= fMissingWeapon
		}
	case model.PossessionTypeMaterial:
		*flags |= fMaterials
	case model.PossessionTypeConsumableItem:
		*flags |= fItems
	case model.PossessionTypeCompanion:
		*flags |= fCompanions
	default:
		*flags |= fOther
	}
	name, ok := f.names[key]
	if !ok {
		name = possessionName(f.text, kind, id)
		f.names[key] = name
	}
	return name + " #" + strconv.Itoa(int(id))
}

func (f *filterSnapshot) canPay(kind, id, price int32) bool {
	switch kind {
	case model.PriceTypeGem:
		return int64(f.u.Gem.FreeGem)+int64(f.u.Gem.PaidGem) >= int64(price)
	case model.PriceTypePaidGem:
		return f.u.Gem.PaidGem >= price
	case model.PriceTypeConsumableItem:
		return f.u.ConsumableItems[id] >= price
	}
	return price == 0 && kind != model.PriceTypePlatformPayment
}

func (f *filterSnapshot) summon(i int, id int32) {
	e, _ := resolveGachaId(f.cat.GachaEntries, id)
	if e == nil {
		return
	}
	f.drawOptions(i, id, e)
}

func (f *filterSnapshot) drawOptions(i int, id int32, e *store.GachaCatalogEntry) {
	bs := f.u.Gacha.BannerStates[e.GachaId]
	phases := buildProtoPricePhases(*e, &bs, f.u)
	if i < 0 {
		// Mirror filter_offer using the prices after free and ticket overrides.
		tags := 0
		if e.GachaModeType == model.GachaModeStepup {
			tags |= 4
		}
		for _, p := range phases {
			if !p.IsEnabled {
				continue
			}
			switch {
			case p.Price == 0:
				tags |= 1
			case p.PriceType == model.PriceTypeConsumableItem:
				tags |= 256
			case p.PriceType == model.PriceTypeGem:
				tags |= 128
			case p.PriceType == model.PriceTypePaidGem:
				tags |= 2
			}
		}
		fmt.Fprintf(&f.out, "-2\t1\t%d\t%d\t%s\n", e.GachaId, tags, e.BannerAssetName)
		if i == sourceRow {
			return
		}
	}
	var flags uint32
	var names []string
	if e.MedalConsumableItemId != 0 && e.CeilingCount > 0 {
		flags |= fHasPity
		if f.u.ConsumableItems[e.MedalConsumableItemId] >= e.CeilingCount {
			flags |= fPity
		}
	}
	pool := f.cat.GachaPool
	fs := pool.FeaturedByGacha[e.GachaId]
	for _, items := range [][]md.GachaPoolItem{fs.Costumes, fs.Weapons} {
		for _, it := range items {
			names = append(names, f.reward(it.PossessionType, it.PossessionId, &flags))
		}
	}
	if e.GachaId == md.AllInOneID {
		for _, it := range pool.AllInOne {
			names = append(names, f.reward(it.PossessionType, it.PossessionId, &flags))
		}
	}
	for _, it := range e.BoxContents {
		names = append(names, f.reward(it.PossessionType, it.PossessionId, &flags))
	}
	if box, level, ok := md.EventSummonFor(id); ok && level > 0 && int(level) <= len(box.Levels) {
		for _, it := range box.Levels[level-1].Items {
			names = append(names, f.reward(it.Type, it.Id, &flags))
		}
	}
	end := e.EndDatetime
	if e.JumpstartHours > 0 {
		if _, close, ok := md.JumpstartWindow(*e, f.u, f.now); ok {
			end = close
		}
	}
	if len(phases) == 0 {
		f.add(i, flags, end, names...)
	}
	for _, p := range phases {
		current := flags
		if p.IsEnabled {
			current |= fRemaining
			if f.canPay(p.PriceType, p.PriceId, p.Price) {
				current |= fAffordable
			}
		}
		// The ticket and free draw rules can replace or reorder price
		// phases. Read the actual option presented to this player.
		fixed := p.GetGachaOddsFixedRarity()
		if fixed.GetFixedCount() > 0 && slotMin(store.GachaPricePhaseEntry{
			FixedRarityMin: fixed.GetFixedRarityTypeLowerLimit(),
		}) >= int32(model.RaritySSRare) {
			current |= fFour
		}
		terms := names
		for _, b := range p.GachaBonus {
			terms = append(terms, f.reward(b.PossessionType, b.PossessionId, &current))
		}
		if p.PriceType == model.PriceTypeConsumableItem {
			var dummy uint32
			terms = append(terms, f.reward(6, p.PriceId, &dummy))
		}
		f.add(i, current, end, terms...)
	}
}
