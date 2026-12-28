package masterdata

import (
	_ "embed"
	"encoding/json"
	"fmt"
	"log"
	"path/filepath"

	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/utils"
)

// Generated from the same regional histories and edition schedules as the
// Archive. Everything Open may omit all earlier copies of a returning event.
//
//go:embed filter_origins.json
var filterOriginsJSON []byte

var filterOrigins = func() map[string]map[string]int64 {
	var regions map[string]map[string]int64
	if err := json.Unmarshal(filterOriginsJSON, &regions); err != nil {
		log.Printf("filter: release history: %v", err)
	}
	return regions
}()

type filterTables struct {
	events   []EntityMEventQuestChapter
	chapters []EntityMMainQuestChapter
	shops    []EntityMShop
}

// The client has no dates on EventQuestChapterData. Added banners are also
// sent with an always-open window outside Calendar. Publish their original
// starts separately, before Content changes availability. Keys identify
// individual playable runs, including those that share art or a title.
func filterDates(entries []store.GachaCatalogEntry, file summonRulesFile, tables filterTables, jp bool, calendar *gametime.Calendar) map[string]int64 {
	dates := make(map[string]int64)
	launch := gametime.Launch + gametime.FirstSummons
	if jp {
		launch = gametime.JapanLaunch + gametime.JapanFirstSummons
	}
	// Calendar moves rotating tables into the active loop. Undo that shift
	// before comparing dates, including when "Show original dates" is on.
	var offset int64
	if calendar != nil {
		offset = calendar.LoopStart - calendar.LaunchTime()
		launch = calendar.LaunchTime() + calendar.FirstSummonsAfter()
		jp = calendar.Japanese()
	}
	history := filterOrigins["global"]
	if jp {
		history = filterOrigins["jp"]
	}
	known := func(start int64) bool {
		// Exclude the patcher's 2000-01-01 date and parked future rows.
		return start >= 946771200000 && start < afterService
	}
	// Bare keys keep the run date for existing clients. A first.* key
	// overrides it only when the same content has an earlier release.
	put := func(key string, start, first int64) {
		dates[key] = max(launch, start)
		if known(first) && max(launch, first) < dates[key] {
			dates["first."+key] = max(launch, first)
		}
	}
	debuts := make(map[int32]int64)
	for _, c := range tables.events {
		if start := c.StartDatetime - offset; known(start) {
			base := c.EventQuestChapterId % chapterRunStep
			if first := history[fmt.Sprintf("q%d", base)]; known(first) {
				start = min(first, start)
			}
			if debuts[base] == 0 || start < debuts[base] {
				debuts[base] = start
			}
		}
	}
	for _, c := range tables.events {
		if start := c.StartDatetime - offset; known(start) {
			id := c.EventQuestChapterId
			put(fmt.Sprintf("q%d", id), start, debuts[id%chapterRunStep])
		}
	}
	// Premium Shop and Exchange share m_shop and its unique ShopId. Tab
	// dates are independent of item refreshes and translated tab names.
	for _, shop := range tables.shops {
		if start := shop.StartDatetime - offset; known(start) {
			key := fmt.Sprintf("shop%d", shop.ShopId)
			put(key, start, history[key])
		}
	}
	story := make(map[int32]int64)
	for _, c := range tables.chapters {
		// Only chapters gated by the calendar have moved. Pre-launch
		// chapters retain their original timestamps.
		start := c.StartDatetime
		if calendar != nil && start >= calendar.LoopStart {
			start -= offset
		}
		if start > 0 && start < afterService {
			story[c.MainQuestChapterId] = max(launch, start)
		}
	}
	// The calendar catalog already contains the region's actual windows,
	// including paired summons. Only recover always-open windows outside it.
	var starts map[int32]int64
	if calendar == nil {
		starts = firstRuns(entries, file)
		for _, n := range file.New {
			if jp && known(n.JPHomeStart) {
				starts[n.Id] = n.JPHomeStart
			} else if jp && known(n.JPStart) {
				starts[n.Id] = n.JPStart
			}
		}
	}
	for _, e := range entries {
		id := e.GachaId
		start := e.StartDatetime - offset
		if calendar == nil {
			start = starts[id]
		}
		switch e.GachaLabelType {
		case model.GachaLabelChapter:
			start = story[e.RelatedMainQuestChapterId]
			if e.RelatedMainQuestChapterId == 0 {
				start = dates[fmt.Sprintf("q%d", e.RelatedEventQuestChapterId)]
			}
		case model.GachaLabelPremium:
			if r := file.Rules[id]; calendar == nil && !jp && known(r.Start) {
				start = r.Start
			}
		case model.GachaLabelEvent:
			// The client can be showing any level of this box.
		default:
			continue
		}
		if !known(start) {
			continue
		}
		key := fmt.Sprintf("s%d", id)
		first := history[key]
		if e.GachaLabelType == model.GachaLabelChapter && e.RelatedMainQuestChapterId == 0 {
			first = debuts[e.RelatedEventQuestChapterId%chapterRunStep]
		}
		put(key, start, first)
		if e.GachaLabelType == model.GachaLabelEvent {
			if box, _, ok := EventSummonFor(id); ok && box.Base == id {
				for level := 1; level < len(box.Levels); level++ {
					put(fmt.Sprintf("s%d", id+int32(level)), start, first)
				}
			}
		}
	}
	// Lineup explicitly names a prior summon. Pair alone just links
	// different draw options, and shared artwork can mean different pools.
	for _, n := range file.New {
		if n.Lineup == 0 {
			continue
		}
		key := fmt.Sprintf("s%d", n.Id)
		if start := dates[key]; start > 0 {
			put(key, start, dates[fmt.Sprintf("s%d", n.Lineup)])
		}
	}
	return dates
}

func writeFilterDates(dir string, entries []store.GachaCatalogEntry, file summonRulesFile) {
	events, err := utils.ReadTable[EntityMEventQuestChapter]("m_event_quest_chapter")
	if err != nil {
		log.Printf("filter: event dates: %v", err)
	}
	chapters, err := utils.ReadTable[EntityMMainQuestChapter]("m_main_quest_chapter")
	if err != nil {
		log.Printf("filter: chapter dates: %v", err)
	}
	shops, err := utils.ReadTable[EntityMShop]("m_shop")
	if err != nil {
		log.Printf("filter: shop dates: %v", err)
	}
	tables := filterTables{events: events, chapters: chapters, shops: shops}
	dates := filterDates(entries, file, tables, isJapaneseMaster(), gametime.CurrentCalendar())
	if err := writeContentJSON(filepath.Join(dir, "filter-dates.json"), dates); err != nil {
		log.Printf("filter: dates: %v", err)
	}
}
