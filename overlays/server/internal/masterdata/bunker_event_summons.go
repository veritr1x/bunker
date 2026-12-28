package masterdata

import (
	_ "embed"
	"encoding/json"
	"fmt"
	"log"
	"sort"
	"strings"
	"sync"

	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/utils"
)

// Event summons: each story event's box summon on the Summons screen's Event
// tab, drawn with the tickets its quests drop. The game data has the events,
// their tickets and a summon id per level (340001, 340002, ...; art
// event_340_01, ...), but not what the boxes held: the client fetched that
// from the game's web API. summon_events.json holds each level's main prizes
// as an event guide lists them where it does, else the event's weapons and
// Advanced Handbooks, and filler and odds after the one box on record (the
// JP Variation: Aurora Dynast, 2021). Calendar and Content masters with
// first-run quests use the dated levels and independent ticket tiers.
//
//go:embed summon_events.json
var eventSummonsJSON []byte

// BoxPrize is one prize in an event summon level: what it gives (Count each),
// how many the level holds (Stock; 0 for the unlimited pool), and whether it
// is a main prize (shown on the level's page) and a target (drawing every
// target lets the player level up).
type BoxPrize struct {
	// SavedSlot is the old stock index plus one, for restored boxes whose
	// contents changed. Zero keeps the normal position in Items.
	SavedSlot int32 `json:"-"`
	// Previous records the old stack sizes when a pickup replaces one
	// or more estimated rows. Only the current level carries progress.
	Previous []StockCredit `json:"-"`
	Type     int32         `json:"t"`
	Id       int32         `json:"id"`
	Count    int32         `json:"n"`
	Stock    int32         `json:"stock"`
	Target   bool          `json:"target"`
	Main     bool          `json:"main"`
	// Weight is an unlimited prize's share of the unlimited draws; 0 counts as
	// 10, a common material's (chapterBoxCounts), so the shared pool is drawn
	// alike as before and a level's own rarer prizes come up less often.
	Weight int32 `json:"weight,omitempty"`
}

// EventLevel is one level's box: a draw takes one of its prizes with
// probability Chance (every remaining one alike), else an unlimited prize
// (the shared pool's or the level's own).
type EventLevel struct {
	// Early boxes could be replenished after collecting all marked prizes.
	ReplenishOnTargets bool       `json:"-"`
	Chance             float64    `json:"chance"`
	Items              []BoxPrize `json:"items"`
	// Unlimited is the level's own unlimited prizes, drawn alike with the
	// shared pool: the materials the game lists for the level
	// (withListedPrizes), which the reconstructed box lacks.
	Unlimited []BoxPrize `json:"unlimited,omitempty"`
}

// EventSummon is one event's summon: its levels in order; the last one
// replenishes once emptied. An event can have several: one per run when a
// rerun brought its own (Run), and the Vol. 2 and Vol. 3 summons added
// partway through a run (OpensDays).
type EventSummon struct {
	// OwnPool restricts a restored box to the items listed for that level.
	OwnPool bool  `json:"-"`
	Notice  int32 `json:"-"`
	Chapter int32 `json:"chapter"`
	// Chapters are further quest chapters the summon is open with, as with
	// Chapter (the once-per-day quests that drop one ticket).
	Chapters []int32 `json:"chapters,omitempty"`
	// Run is the run (1 for the first) the summon is open in; 0: every run.
	Run int32 `json:"run,omitempty"`
	// OpensDays is the days into a run the summon opens.
	OpensDays int32        `json:"opens_days,omitempty"`
	Base      int32        `json:"base"`
	Assets    []string     `json:"assets"`
	Tickets   []int32      `json:"tickets"`
	Levels    []EventLevel `json:"levels"`
	Src       string       `json:"src"`
	// Restored Variation routes carry the exact, already shifted draw window.
	routeWindow [2]int64
}

type eventSummonsFile struct {
	Unlimited []BoxPrize    `json:"unlimited"`
	Events    []EventSummon `json:"events"`
}

func loadEventSummonsFile() (eventSummonsFile, error) {
	var f eventSummonsFile
	if err := json.Unmarshal(eventSummonsJSON, &f); err != nil {
		return f, fmt.Errorf("summon_events.json: %w", err)
	}
	return f, nil
}

var eventSummons struct {
	sync.RWMutex
	file   eventSummonsFile
	byBase map[int32]int
	runs   map[int32][]eventRun // by summon id: the event's chapter rows
}

// eventRun is one run of an event: its chapter row (the first run's, or a
// copy the Original calendar adds for a rerun) and its dates.
type eventRun struct {
	chapter    int32
	start, end int64
	drawEnd    int64
}

// EventSummonRunAt is the event run open at nowMillis for an event summon (its
// chapter row, for To Quests) and whether one is; isEvent is false for other
// summons. A run stays open for the summons' grace after it ends.
func EventSummonRunAt(gachaId int32, nowMillis int64) (chapter int32, open, isEvent bool) {
	eventSummons.RLock()
	defer eventSummons.RUnlock()
	runs, isEvent := eventSummons.runs[gachaId]
	// A run that is on comes first: back-to-back chapters (Chapters) would
	// otherwise give the one before during its grace.
	for _, r := range runs {
		if r.start <= nowMillis && nowMillis < r.end {
			return r.chapter, true, true
		}
	}
	for _, r := range runs {
		if r.start <= nowMillis && nowMillis < r.drawEnd {
			return r.chapter, true, true
		}
	}
	return 0, false, isEvent
}

func setEventSummons(f eventSummonsFile) {
	eventSummons.Lock()
	defer eventSummons.Unlock()
	eventSummons.file = f
	eventSummons.byBase = map[int32]int{}
	for i, e := range f.Events {
		eventSummons.byBase[e.Base] = i
	}
}

// EventSummonFor is the event summon a summon id belongs to, and the level the
// id stands for (1 for the event's own id).
func EventSummonFor(gachaId int32) (EventSummon, int32, bool) {
	eventSummons.RLock()
	defer eventSummons.RUnlock()
	for level := int32(1); level <= 9; level++ {
		if i, ok := eventSummons.byBase[gachaId-level+1]; ok {
			e := eventSummons.file.Events[i]
			if int(level) <= len(e.Levels) {
				return e, level, true
			}
			return EventSummon{}, 0, false
		}
	}
	return EventSummon{}, 0, false
}

// EventSummonRuns gives full draw windows, including time after the quests close.
func EventSummonRuns(gachaId int32) [][2]int64 {
	eventSummons.RLock()
	defer eventSummons.RUnlock()
	out := make([][2]int64, 0, len(eventSummons.runs[gachaId]))
	for _, r := range eventSummons.runs[gachaId] {
		out = append(out, [2]int64{r.start, r.drawEnd})
	}
	return out
}

// EventSummonUnlimited is the unlimited prizes every event summon shares.
func EventSummonUnlimited() []BoxPrize {
	eventSummons.RLock()
	defer eventSummons.RUnlock()
	return eventSummons.file.Unlimited
}

// Default draw window after an event ends when no exact route is available.
const eventSummonGrace = 2 * 24 * 60 * 60 * 1000

// chapterRunStep: the Original calendar gives an event's later runs chapter
// rows of their own, the chapter + n * chapterRunStep (android_calendar.py
// COPY_STEP).
const chapterRunStep = 10_000_000

// eventRuns is an event chapter's runs: its own row and the rows the Original
// calendar gives its later runs, in date order; and when the first opens and
// the last closes.
func eventRuns(chapters map[int32]EntityMEventQuestChapter, chapter int32) (runs []eventRun, start, end int64, ok bool) {
	for id, c := range chapters {
		if id%chapterRunStep != chapter {
			continue
		}
		runs = append(runs, eventRun{chapter: id, start: c.StartDatetime, end: c.EndDatetime})
		if !ok || c.StartDatetime < start {
			start = c.StartDatetime
		}
		if !ok || c.EndDatetime > end {
			end = c.EndDatetime
		}
		ok = true
	}
	sortEventRuns(runs)
	return runs, start, end, ok
}

// Content mode opens the original and rerun together. Map iteration order
// must never decide which run receives the first set of tickets.
func sortEventRuns(runs []eventRun) {
	sort.Slice(runs, func(i, j int) bool {
		if runs[i].start == runs[j].start {
			return runs[i].chapter < runs[j].chapter
		}
		return runs[i].start < runs[j].start
	})
}

// summonRuns is the runs an event summon is open in: its chapters' runs, only
// the one it belongs to (Run), each from OpensDays in; and when the first
// opens and the last closes. ok is false when the calendar lacks its run.
func summonRuns(chapters map[int32]EntityMEventQuestChapter, ev EventSummon) (runs []eventRun, start, end int64, ok bool) {
	for _, chapter := range append([]int32{ev.Chapter}, ev.Chapters...) {
		more, _, _, _ := eventRuns(chapters, chapter)
		runs = append(runs, more...)
	}
	sortEventRuns(runs)
	if ev.Run > 0 {
		if int(ev.Run) > len(runs) {
			return nil, 0, 0, false
		}
		runs = runs[ev.Run-1 : ev.Run]
	}
	const day = int64(24 * 60 * 60 * 1000)
	for i := range runs {
		r := &runs[i]
		r.start += int64(ev.OpensDays) * day
		// Most draws close two days later. JP Blazing Daemon had 44 hours.
		// Reject stale routes from other calendars and keep disabled runs closed.
		r.drawEnd = r.end + eventSummonGrace
		if r.start >= r.end {
			r.drawEnd = r.end
		} else if r.start == ev.routeWindow[0] && ev.routeWindow[1] >= r.end && ev.routeWindow[1] <= r.drawEnd {
			r.drawEnd = ev.routeWindow[1]
		}
		if i == 0 || r.start < start {
			start = r.start
		}
		if i == 0 || r.drawEnd > end {
			end = r.drawEnd
		}
	}
	return runs, start, end, len(runs) > 0
}

// AddEventSummons adds each event's summon for its event's dates (as the game
// data has them, so the Original calendar moves them with the event).
func AddEventSummons(entries []store.GachaCatalogEntry) []store.GachaCatalogEntry {
	f, err := loadEventSummonsFile()
	if err != nil {
		log.Printf("event summons off: %v", err)
		return entries
	}
	rows, err := utils.ReadTable[EntityMEventQuestChapter]("m_event_quest_chapter")
	if err != nil {
		log.Printf("event summons off: m_event_quest_chapter: %v", err)
		return entries
	}
	chapters := make(map[int32]EntityMEventQuestChapter, len(rows))
	for _, c := range rows {
		chapters[c.EventQuestChapterId] = c
	}
	rarity := materialRarity()
	f = withListedPrizes(f, eventSummonListed(), rarity)
	latest := chapters[300].EventQuestLinkId == 100
	if latest || (chapters[300].EventQuestLinkId == 5 && chapters[300+chapterRunStep].EventQuestLinkId == 100) {
		routes, err := utils.ReadTable[EntityMPossessionAcquisitionRoute]("m_possession_acquisition_route")
		if err != nil {
			log.Printf("Variation summon routes: %v", err)
		} else {
			f = withVariationBoxes(f, routes, rarity, latest)
		}
	}
	f = withFeaturedLastLevels(f)
	setEventSummons(f)
	before := len(entries)
	entries = addEventSummons(entries, f, chapters)
	log.Printf("event summons: %d events", len(entries)-before)
	return entries
}

func addEventSummons(entries []store.GachaCatalogEntry, f eventSummonsFile, chapters map[int32]EntityMEventQuestChapter) []store.GachaCatalogEntry {
	taken := map[int32]bool{}
	for _, e := range entries {
		taken[e.GachaId] = true
	}
	allRuns := map[int32][]eventRun{}
	defer func() {
		eventSummons.Lock()
		eventSummons.runs = allRuns
		eventSummons.Unlock()
	}()
	for _, ev := range f.Events {
		if _, ok := chapters[ev.Chapter]; !ok || taken[ev.Base] || len(ev.Levels) == 0 || len(ev.Tickets) == 0 {
			continue
		}
		runs, start, end, ok := summonRuns(chapters, ev)
		if !ok {
			continue
		}
		allRuns[ev.Base] = runs
		e := store.GachaCatalogEntry{
			GachaId:             ev.Base,
			InformationId:       ev.Notice,
			GachaLabelType:      model.GachaLabelEvent,
			GachaModeType:       model.GachaModeBox,
			GachaAutoResetType:  model.GachaAutoResetNone,
			IsUserGachaUnlock:   true,
			StartDatetime:       start,
			EndDatetime:         end,
			GachaDecorationType: model.GachaDecorationNormal,
			SortOrder:           ev.Chapter,
			BannerAssetName:     ev.Assets[0],
			GroupId:             ev.Base,
			// Listed only while a run is on, and To Quests opens that run
			// (service: bunkerGachaUnlockedFor, eventSummonLink).
			UnlockConditionType:        model.GachaUnlockEventRun,
			RelatedEventQuestChapterId: ev.Chapter,
		}
		phase := int32(1)
		cost := int32(1)
		if ev.OwnPool {
			// Prices belong to the summon set, including its tier. Chapter
			// 317 also has a later run with different tickets (set 324).
			switch ev.Base / 1000 {
			case 312, 313, 314, 315, 316, 317, 318, 319, 321:
				cost = 5
			case 322, 323, 324, 325, 327, 328, 329, 330, 331:
				// Global players reported five tickets a draw from Blazing
				// Daemon (May 2022) and still during 329 and 330 (July 2023),
				// and nobody a return to one before the merged tickets (332).
				// The Japanese price of these sets is unknown.
				if !isJapaneseMaster() {
					cost = 5
				}
			}
		}
		for _, ticket := range ev.Tickets {
			for _, draws := range []int32{1, 10} {
				e.PricePhases = append(e.PricePhases, store.GachaPricePhaseEntry{
					PhaseId:      ev.Base*model.PhaseIdMultiplier + phase,
					PriceType:    model.PriceTypeConsumableItem,
					PriceId:      ticket,
					Price:        draws * cost,
					RegularPrice: draws * cost,
					DrawCount:    draws,
				})
				phase++
			}
		}
		entries = append(entries, e)
	}
	return entries
}

// SetEventSummonsForTest replaces the event summons (tests of other packages).
func SetEventSummonsForTest(events []EventSummon, unlimited []BoxPrize) {
	setEventSummons(eventSummonsFile{Events: events, Unlimited: unlimited})
}

// SetEventSummonRunsForTest sets an event summon's runs: chapter row -> start, end.
func SetEventSummonRunsForTest(gachaId int32, runs map[int32][2]int64) {
	eventSummons.Lock()
	defer eventSummons.Unlock()
	if eventSummons.runs == nil {
		eventSummons.runs = map[int32][]eventRun{}
	}
	var rs []eventRun
	for chapter, w := range runs {
		rs = append(rs, eventRun{chapter: chapter, start: w[0], end: w[1], drawEnd: w[1] + eventSummonGrace})
	}
	sort.Slice(rs, func(i, j int) bool { return rs[i].start < rs[j].start })
	eventSummons.runs[gachaId] = rs
}

// withListedPrizes is a copy of f whose levels also hold the materials the game
// lists for them (m_possession_acquisition_route, "2/event_<chapter>_<NN>/..."
// routes, by the level's summon id), as the level's own unlimited prizes, one
// each, weighted by rarity like the chapter boxes' counts. The box, its stock
// and targets stay as they were, so the pace to level up is unchanged. A material the level's box or the shared pool has already
// is left out.
func withListedPrizes(f eventSummonsFile, listed map[int32][]int32, rarity map[int32]int32) eventSummonsFile {
	shared := map[int32]bool{}
	for _, p := range f.Unlimited {
		shared[p.Id] = true
	}
	out := f
	out.Events = make([]EventSummon, len(f.Events))
	for i, e := range f.Events {
		e.Levels = append([]EventLevel(nil), e.Levels...)
		for n := range e.Levels {
			level := e.Levels[n]
			level.Unlimited = append([]BoxPrize(nil), level.Unlimited...)
			has := map[int32]bool{}
			for _, p := range append(append([]BoxPrize(nil), level.Items...), level.Unlimited...) {
				has[p.Id] = true
			}
			for _, id := range listed[e.Base+int32(n)] {
				weight := chapterBoxCounts[rarity[id]]
				if has[id] || shared[id] || weight == 0 {
					continue
				}
				has[id] = true
				level.Unlimited = append(level.Unlimited, BoxPrize{Type: int32(model.PossessionTypeMaterial), Id: id, Count: 1, Weight: weight})
			}
			e.Levels[n] = level
		}
		out.Events[i] = e
	}
	return out
}

// eventSummonListed is the materials the game lists for each event summon
// level, by the level's summon id.
func eventSummonListed() map[int32][]int32 {
	routes, err := utils.ReadTable[EntityMPossessionAcquisitionRoute]("m_possession_acquisition_route")
	if err != nil {
		log.Printf("[EventSummons] m_possession_acquisition_route: %v", err)
		return nil
	}
	sort.SliceStable(routes, func(i, j int) bool { return routes[i].SortOrder < routes[j].SortOrder })
	out := map[int32][]int32{}
	for _, r := range routes {
		if r.AcquisitionRouteType != acquisitionRouteSummon || !strings.HasPrefix(r.RelationValue, "2/") ||
			model.PossessionType(r.PossessionType) != model.PossessionTypeMaterial {
			continue
		}
		out[r.RouteId] = append(out[r.RouteId], r.PossessionId)
	}
	return out
}
