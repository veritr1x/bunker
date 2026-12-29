package service

import (
	"database/sql"
	"encoding/json"
	"fmt"
	"html"
	"io"
	"math"
	"net/http/httptest"
	"os"
	"path/filepath"
	"slices"
	"sort"
	"strconv"
	"strings"
	"testing"

	"lunar-tear/server/internal/bunkertext"
	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/utils"
)

// boxPage is the page the game opens from a box summon's "i" button.
func boxPage(t *testing.T, url string) string {
	t.Helper()
	s := &OctoHTTPServer{}
	rec := httptest.NewRecorder()
	r := httptest.NewRequest("GET", url, nil)
	s.handleWebAPI(rec, r, r.URL.Path)
	page, _ := io.ReadAll(rec.Body)
	return string(page)
}

// The "i" button on a box summon opens /web/<lang>/gacha/box, not an empty page.
func TestBoxSummonInfoIsNotEmpty(t *testing.T) {
	if page := boxPage(t, "/web/en/gacha/box?gachaId=200001&nowPlayingId=200001&userId=1"); !strings.Contains(page, "<h1 class=caps>Summons details</h1>") {
		t.Fatalf("box page:\n%s", page)
	}
}

func TestChapterBoxPageShowsCurrentMonth(t *testing.T) {
	holder, users := harness(t)
	previous, previousUsers := bunkerHolder, webUsers
	bunkerHolder, webUsers = holder, users
	t.Cleanup(func() { bunkerHolder, webUsers = previous, previousUsers })
	setClock(t, 1_800_000_000_000)
	archiveText(t, map[string]string{"material.name.321101": "Recalling Light: Rion", "material.name.322002": "Zenith's Brilliance"})
	u := &users.user
	u.EnsureMaps()
	u.Ext.BoxMonth = map[int32]int64{}
	for _, entry := range holder.Get().GachaEntries {
		if len(entry.BoxContents) == 0 {
			continue
		}
		id := entry.GachaId
		url := fmt.Sprintf("/web/en/gacha/box?gachaId=%d&nowPlayingId=%d", id, id)
		var total int32
		draws := map[int32]int32{}
		for _, c := range entry.BoxContents {
			total += c.Count
			draws[c.PossessionId] = c.Count
		}
		last := entry.BoxContents[len(entry.BoxContents)-1].PossessionId
		if id == model.ChapterGachaIdBase {
			last = 321101
		}
		draws[last]--
		u.Ext.BoxMonth[id] = gametime.NowMillis()
		u.Gacha.BannerStates[id] = store.GachaBannerState{GachaId: id, BoxDrewCounts: draws}
		page := boxPage(t, url+"&userId=1")
		if !strings.Contains(page, fmt.Sprintf("1 of %d left", total)) || strings.Count(page, " left") != len(entry.BoxContents)+1 ||
			strings.Contains(page, "1970/01/01") {
			t.Fatalf("chapter %d: wrong totals or missing rows: %.1400s", id, page)
		}
		if id == model.ChapterGachaIdBase {
			for _, want := range []string{"Recalling Light: Rion</td><td class=n>1 of 6 left", "Zenith&#39;s Brilliance</td><td class=n>0 of 1 left"} {
				if !strings.Contains(page, want) {
					t.Errorf("Dark Memory missing %q", want)
				}
			}
			if strings.Index(page, "Recalling Light: Rion") > strings.Index(page, "Zenith&#39;s Brilliance") {
				t.Error("remaining item should precede exhausted items")
			}
			if unknown := boxPage(t, url); !strings.Contains(unknown, "stock ") || strings.Contains(unknown, " left") {
				t.Error("reported personal counts without a save")
			}
		}
		u.Ext.BoxMonth[id] -= 40 * 86400000
		if fresh := boxPage(t, url+"&userId=1"); !strings.Contains(fresh, fmt.Sprintf("%d of %d left", total, total)) ||
			strings.Contains(fresh, ">0 of ") || len(u.Gacha.BannerStates[id].BoxDrewCounts) == 0 {
			t.Fatalf("chapter %d: stale or mutated box after rollover", id)
		}
	}
}

// An event summon's box page lists every level's prizes, its targets, the
// player's level and what is left in it, and the shared prizes; not the
// premium pool's rates.
func TestEventSummonBoxPage(t *testing.T) {
	holder, users := harness(t)
	bunkerHolder = holder
	defer func() { bunkerHolder = nil }()
	users.user.EnsureMaps()
	users.user.Gacha.BannerStates[329001] = store.GachaBannerState{GachaId: 329001, BoxNumber: 2, BoxDrewCounts: map[int32]int32{0: 1}}
	SetWebUsers(users)
	defer SetWebUsers(nil)
	entry, _ := resolveGachaId(holder.Get().GachaEntries, 329002)
	oldNotice := entry.InformationId
	defer func() { entry.InformationId = oldNotice }()
	entry.InformationId = 10
	box, _, _ := masterdata.EventSummonFor(entry.GachaId)
	archiveText(t, map[string]string{"gacha.title." + box.Assets[1]: "Event Level Two"})
	SetNotices(NewNotices(writeNoticePack(t), func() int64 { return 5_000 }))
	defer SetNotices(nil)
	r := httptest.NewRequest("GET", "/web/en/gacha/box?gachaId=329001&gachaId=329002&nowPlayingId=329002&userId=1", nil)
	w := httptest.NewRecorder()
	(&OctoHTTPServer{}).handleWebAPI(w, r, r.URL.Path)
	page := w.Body.String()
	if w.Code != 200 || w.Header().Get("Cache-Control") != "no-store" || !strings.Contains(page, "informationId=10") ||
		!strings.Contains(page, "Level 2 · your level · ") || strings.Index(page, "your level") > strings.Index(page, "<h2>Level 1") {
		t.Fatalf("expected live level 2 first with notice link, got %d %.1400s", w.Code, page)
	}
	for _, want := range []string{"<h1>Event Level Two</h1>", "<h2>Level 1</h2>", "<h2>Level 7", "your level", "0 of 1 left", "target", "<h2>Shared prizes</h2>", "35%"} {
		if !strings.Contains(page, want) {
			t.Fatalf("missing %q in:\n%s", want, page)
		}
	}
	if strings.Contains(page, "<h2>All items</h2>") || strings.Contains(page, "<h2>Featured</h2>") {
		t.Fatal("event summon shows the premium pool's rates")
	}
}

// Mama's Dream draws only from its prizes: no premium pool rates.
func TestPrizeBoxPageHasNoPoolRates(t *testing.T) {
	holder, _ := harness(t)
	bunkerHolder = holder
	defer func() { bunkerHolder = nil }()
	for _, url := range []string{"/web/en/gacha/box?gachaId=200001&nowPlayingId=200001", "/web/en/gacha-details?gachaId=200001"} {
		page := boxPage(t, url)
		if !strings.Contains(page, "<h2>Prizes</h2>") || strings.Contains(page, "<h2>All items</h2>") || strings.Contains(page, "<h2>Featured</h2>") {
			t.Fatalf("%s:\n%s", url, page)
		}
	}
}

// An event summon's dates are its event's run: the one open now, else the
// next, else the last; never a start from one run and an end from another.
func TestEventSummonPeriod(t *testing.T) {
	day := int64(24 * 60 * 60 * 1000)
	runs := [][2]int64{{100 * day, 110 * day}, {300 * day, 290 * day}, {200 * day, 215 * day}}
	for _, c := range []struct {
		now  int64
		want string
	}{
		{105 * day, "1970/04/11 – 1970/04/21"}, // open now
		{150 * day, "1970/07/20 – 1970/08/04"}, // the next
		{400 * day, "1970/07/20 – 1970/08/04"}, // the last
	} {
		if got := eventPeriodHTML(bunkertext.For("en"), runs, c.now); !strings.Contains(got, c.want) {
			t.Errorf("now day %d: %s, want %s", c.now/day, got, c.want)
		}
	}
	if got := eventPeriodHTML(bunkertext.For("en"), [][2]int64{{300 * day, 290 * day}}, 0); !strings.Contains(got, "Opens when its event runs") {
		t.Errorf("no run: %s", got)
	}
}

// The "i" button opens the summon's notice when it has one; the Rates button
// (tab=Rate) keeps the summon's details.
func TestBoxSummonInfoOpensItsNotice(t *testing.T) {
	holder, _ := harness(t)
	bunkerHolder = holder
	defer func() { bunkerHolder = nil }()
	SetNotices(NewNotices(writeNoticePack(t), func() int64 { return 5_000 }))
	defer SetNotices(nil)
	s := &OctoHTTPServer{}
	rec := httptest.NewRecorder()
	r := httptest.NewRequest("GET", "/web/en/gacha/box?gachaId=613&nowPlayingId=613&userId=1", nil)
	s.handleWebAPI(rec, r, r.URL.Path)
	if loc := rec.Header().Get("Location"); rec.Code != 302 || loc != "/en/information/?informationId=10&isIngame=1" {
		t.Fatalf("i button: %d %q", rec.Code, loc)
	}
	if page := boxPage(t, "/web/en/gacha/box?gachaId=613&nowPlayingId=613&tab=Rate"); !strings.Contains(page, "<h1 class=caps>Summons details</h1>") && !strings.Contains(page, "<h2>Cost</h2>") {
		t.Fatalf("Rates button:\n%.300s", page)
	}
}

// archiveText stands in for the Archive's English text until the test ends.
func archiveText(t *testing.T, text map[string]string) {
	t.Helper()
	dir := t.TempDir()
	db, err := sql.Open("sqlite", filepath.Join(dir, "archive.db"))
	if err != nil {
		t.Fatal(err)
	}
	db.Exec(`CREATE TABLE text (key TEXT PRIMARY KEY, value TEXT)`)
	for k, v := range text {
		db.Exec(`INSERT INTO text VALUES (?, ?)`, k, v)
	}
	db.Close()
	saved := archivePaths
	archivePaths = []string{filepath.Join(dir, "archive.db")}
	t.Cleanup(func() { archivePaths = saved })
}

// An event summon's cost names each of its tickets.
func TestEventSummonCostNamesItsTickets(t *testing.T) {
	holder, _ := harness(t)
	bunkerHolder = holder
	defer func() { bunkerHolder = nil }()
	box, _, _ := masterdata.EventSummonFor(329001)
	text := map[string]string{}
	rows, _ := utils.ReadTable[masterdata.EntityMConsumableItem]("m_consumable_item")
	for _, c := range rows {
		for i, ticket := range box.Tickets {
			if c.ConsumableItemId == ticket {
				text[fmt.Sprintf("consumable_item.name.%d%03d", c.AssetCategoryId, c.AssetVariationId)] = fmt.Sprintf("Ticket Tier %d", i+1)
			}
		}
	}
	if len(text) != len(box.Tickets) {
		t.Fatalf("tickets %v: %d named", box.Tickets, len(text))
	}
	archiveText(t, text)
	page := boxPage(t, "/web/en/gacha-details?gachaId=329001")
	for i := range box.Tickets {
		if want := fmt.Sprintf("10 × Ticket Tier %d", i+1); !strings.Contains(page, want) {
			t.Fatalf("missing %q in:\n%.2000s", want, page)
		}
	}
}

// A summon without a title in the game text is named by its notice.
func TestSummonTitleFromItsNotice(t *testing.T) {
	holder, _ := harness(t)
	bunkerHolder = holder
	defer func() { bunkerHolder = nil }()
	SetNotices(NewNotices(writeNoticePack(t), func() int64 { return 5_000 }))
	defer SetNotices(nil)
	archiveText(t, nil)
	if page := boxPage(t, "/web/en/gacha-details?gachaId=613"); !strings.Contains(page, "<h1>Abstract Savior Summons</h1>") {
		t.Fatalf("%.600s", page)
	}
}

// The DQX crossover's free summons (554) show the three characters its appeal
// art shows, so its panel has more than one page. It gives Shard (DQX ONLINE -
// All), so they come featured from that exchange, as on the paid summon (566).
// The Healer & Support reruns feature their exchange's offers of their
// attribute at their start (notices 1300, 1620).
func TestFreeSummonShowsItsArtCharacters(t *testing.T) {
	holder, _ := harness(t)
	c := holder.Get()
	for _, e := range c.GachaEntries {
		if e.GachaId != 554 {
			continue
		}
		got := map[int32]bool{}
		for _, p := range e.PromotionItems {
			if p.BonusPossessionId == 0 {
				t.Fatalf("554 card without its weapon: %+v", p)
			}
			got[p.PossessionId] = true
		}
		if len(got) != 3 || !got[32032] || !got[33029] || !got[34044] {
			t.Fatalf("554 cards: %+v", e.PromotionItems)
		}
		if e.MedalConsumableItemId != 8205 {
			t.Fatalf("554 medal %d, want 8205", e.MedalConsumableItemId)
		}
		elements := func(id int32) map[int32]bool {
			out := map[int32]bool{}
			for _, it := range c.GachaPool.FeaturedByGacha[id].Costumes {
				out[masterdata.ElementOf(it)] = true
			}
			return out
		}
		for id, first := range map[int32]int32{9505061: 506, 9505062: 506, 9505071: 507, 9505072: 507} {
			fs, want := c.GachaPool.FeaturedByGacha[id], elements(first)
			if len(fs.Costumes) == 0 || len(want) == 0 {
				t.Fatalf("%d: nothing featured", id)
			}
			for _, it := range append(fs.Costumes, fs.Weapons...) {
				if !want[masterdata.ElementOf(it)] {
					t.Errorf("%d features %d, not of %d's attributes", id, it.PossessionId, first)
				}
			}
		}
		if n := len(c.GachaPool.FeaturedByGacha[9505062].Costumes); n <= len(c.GachaPool.FeaturedByGacha[9505061].Costumes) {
			t.Errorf("the February rerun has %d characters, no more than August's", n)
		}
		return
	}
	t.Fatal("no summon 554")
}

// The barrier weapon summons (notice 962, Vol. 1-3): every ★4 weapon has the
// volume's rank 4 barrier skill, the weapons their art shows among them.
func TestBarrierWeaponSummons(t *testing.T) {
	holder, _ := harness(t)
	c := holder.Get()
	for id, want := range map[int32][]int32{468: {320131, 350201, 350391}, 469: {330361, 330281, 340331}, 470: {320251, 350311, 340511}} {
		bp := c.GachaPool.BannerPools[id]
		if bp == nil {
			t.Fatalf("no summon %d", id)
		}
		lineup := map[int32]bool{}
		for _, w := range bp.WeaponsByRarity[40] {
			lineup[w.PossessionId] = true
		}
		if len(lineup) < 70 {
			t.Fatalf("%d: %d ★4 weapons", id, len(lineup))
		}
		for _, w := range want {
			if !lineup[w] {
				t.Errorf("%d: art weapon %d not in its lineup", id, w)
			}
		}
		for _, e := range c.GachaEntries {
			if e.GachaId == id && len(e.PromotionItems) != 3 {
				t.Errorf("%d: cards %+v", id, e.PromotionItems)
			}
		}
	}
}

// Summons whose art or notice names a lineup no longer draw from the standard
// pool alone: Bloody daily free summon, Abyssal Weapon, a fire weapon
// summon, the Healer & Support summons.
func TestSummonLineupsFromArtAndNotices(t *testing.T) {
	holder, _ := harness(t)
	c := holder.Get()
	ss := int32(40)
	bp := func(id int32) *masterdata.BannerPool {
		b := c.GachaPool.BannerPools[id]
		if b == nil {
			t.Fatalf("no summon %d", id)
		}
		return b
	}
	if l := bp(456).CostumesByRarity[ss]; len(l) != 10 {
		t.Errorf("456 ★4 characters: %d, want the 10 Bloody costumes", len(l))
	}
	if l := bp(424).CostumesByRarity[ss]; len(l) != 1 || l[0].PossessionId != 32020 {
		t.Errorf("424 ★4 characters: %+v", l)
	}
	if len(bp(71).Featured) == 0 {
		t.Error("71 has no featured fire weapons")
	}
	for _, f := range bp(71).Featured {
		if masterdata.ElementOf(f) != 2 {
			t.Errorf("71 featured %d is not fire", f.PossessionId)
		}
	}
	// The exchange's offers when each rerun started: 2023-08-18, then 2024-02-18.
	// Eleven weapons in each offer come with their characters. They must
	// never also roll as standalone weapons (notices 1300 and 1620).
	for id, total := range map[int32]int{9505071: 29, 9505072: 33} {
		b := bp(id)
		cs, ws := b.CostumesByRarity[ss], b.WeaponsByRarity[ss]
		if len(cs) != 11 || len(ws)+len(cs) != total || len(b.Featured) != 0 {
			t.Errorf("%d: %d paired, %d standalone, %d boosted", id, len(cs), len(ws), len(b.Featured))
		}
		for _, w := range ws {
			if c.GachaPool.IsCharacterWeapon(w.PossessionId) {
				t.Errorf("%d offers paired weapon %d alone", id, w.PossessionId)
			}
		}
	}
	for _, e := range c.GachaEntries {
		if e.GachaId == 9505061 {
			if r, _ := masterdata.PhaseRuleFor(e.PricePhases[0].PhaseId); r.Guar != "r4" || e.GachaAutoResetType == 0 {
				t.Errorf("9505061: guarantee %q reset %d", r.Guar, e.GachaAutoResetType)
			}
		}
	}
}

// Step-up summons take their steps from their art: 525001 was one 50x pull
// in the game data; 522001 has three steps, not five; bonuses and guarantees
// are per step.
func TestStepUpsFromArt(t *testing.T) {
	holder, _ := harness(t)
	want := map[int32]int32{514001: 4, 519001: 3, 522001: 3, 525001: 4, 9000016: 5, 9000054: 5, 9000073: 5}
	for _, e := range holder.Get().GachaEntries {
		n, ok := want[e.GachaId]
		if !ok {
			continue
		}
		delete(want, e.GachaId)
		if e.MaxStepNumber != n || len(e.PricePhases) != int(n) {
			t.Errorf("%d: %d steps, %d phases, want %d", e.GachaId, e.MaxStepNumber, len(e.PricePhases), n)
			continue
		}
		if e.GachaId == 514001 {
			first := e.PricePhases[0]
			if r, _ := masterdata.PhaseRuleFor(first.PhaseId); r.Guar != "r4" || len(first.Bonuses) != 2 || first.Price != 3000 {
				t.Errorf("514001 step 1: %+v %q", first, r.Guar)
			}
		}
	}
	if len(want) > 0 {
		t.Errorf("missing step-ups %v", want)
	}
}

// Added summons take their steps from their own entries: Abyssal Weapon's
// ★4 rate x1.5, the Bloody daily summon free once a day.
func TestAddedSummonStepsFromArt(t *testing.T) {
	holder, _ := harness(t)
	for _, e := range holder.Get().GachaEntries {
		switch e.GachaId {
		case 424:
			if r, _ := masterdata.PhaseRuleFor(e.PricePhases[0].PhaseId); r.Rate != 1.5 || !r.Feat4 {
				t.Errorf("424 rule %+v", r)
			}
		case 456:
			if len(e.PricePhases) != 1 || e.PricePhases[0].Price != 0 || e.GachaAutoResetType == 0 {
				t.Errorf("456 phases %+v reset %d", e.PricePhases, e.GachaAutoResetType)
			}
		}
	}
}

// Summons recovered from their art and the event guide's dates: the DQX
// Oathbound Exile step-up, the New Year Countdown Vol. 2, the 220 free summons.
func TestRecoveredSummons(t *testing.T) {
	holder, _ := harness(t)
	c := holder.Get()
	got := map[int32]bool{}
	for _, e := range c.GachaEntries {
		switch e.GachaId {
		case 586001:
			if e.MaxStepNumber != 3 {
				t.Errorf("586001: %d steps", e.MaxStepNumber)
			}
		case 450:
			if r, _ := masterdata.PhaseRuleFor(e.PricePhases[0].PhaseId); r.Rate != 1.5 || !r.Feat4 {
				t.Errorf("450 rule %+v", r)
			}
		case 144:
			if e.PricePhases[0].Price != 0 || len(e.PromotionItems) != 3 {
				t.Errorf("144: %+v cards %d", e.PricePhases, len(e.PromotionItems))
			}
		}
		got[e.GachaId] = true
	}
	for _, id := range []int32{123, 413, 417, 473, 474, 438, 444, 445, 467, 471, 546, 476, 144, 450, 451, 557001, 558001, 560001, 563001, 523001, 531001, 581001, 582001, 586001, 587001, 900003} {
		if !got[id] {
			t.Errorf("summon %d missing", id)
		}
	}
	if bp := c.GachaPool.BannerPools[586001]; bp == nil || len(bp.Featured) == 0 {
		t.Error("586001 features nothing")
	}
}

// Twins the notices tell apart: Bunker's paid Abyssal Assassin is 413 (its
// art), 474 is Abyssal Festival Vol. 3; 416 is the regular Abstract Ruler
// summon and 417 the paid one; 428 is the Subjugation Conquest Summons.
func TestSummonTwinsFromNotices(t *testing.T) {
	holder, _ := harness(t)
	c := holder.Get()
	only := func(id int32, want ...int32) {
		got := map[int32]bool{}
		for _, x := range c.GachaPool.BannerPools[id].CostumesByRarity[40] {
			got[x.PossessionId] = true
		}
		if len(got) != len(want) {
			t.Errorf("%d: %d ★4 characters, want %v", id, len(got), want)
		}
		for _, w := range want {
			if !got[w] {
				t.Errorf("%d: no %d", id, w)
			}
		}
	}
	only(474, 32020, 33017, 31019)
	only(473, 34032, 32015, 32019)
	only(445, 32013, 31017, 34027)
	for _, e := range c.GachaEntries {
		r, _ := masterdata.PhaseRuleFor(e.PricePhases[0].PhaseId)
		switch e.GachaId {
		case 413, 417:
			if e.PricePhases[0].PriceType != 3 || e.PricePhases[0].LimitExecCount != 10 {
				t.Errorf("%d: %+v", e.GachaId, e.PricePhases[0])
			}
		case 416:
			if e.PricePhases[0].Price != 300 {
				t.Errorf("416 is not the regular summon: %+v", e.PricePhases)
			}
		case 428:
			if r.Rate != 2 || len(e.PricePhases[0].Bonuses) != 4 {
				t.Errorf("428: %+v %+v", r, e.PricePhases[0])
			}
		case 449:
			if r.Rate != 1.5 {
				t.Errorf("449 rate %v", r.Rate)
			}
		}
	}
}

// A summon's rule can name its notice over the notice pack's link: the
// regular Abstract Ruler summon (416) opens notice 733, not the paid one's.
func TestRuleNamesTheSummonsNotice(t *testing.T) {
	holder, _ := harness(t)
	for _, e := range holder.Get().GachaEntries {
		switch e.GachaId {
		case 416:
			if e.InformationId != 733 {
				t.Errorf("416 notice %d", e.InformationId)
			}
		case 428:
			if e.InformationId != 801 {
				t.Errorf("428 notice %d", e.InformationId)
			}
		}
	}
}

// Summons Details takes a summon's title from summon_rules.json's titles
// over the game text where that text is wrong (416's says it is the paid
// one) or missing or Japanese.
func TestSummonTitlesFixed(t *testing.T) {
	holder, _ := harness(t)
	bunkerHolder = holder
	defer func() { bunkerHolder = nil }()
	archiveText(t, map[string]string{"gacha.title.limited_416": "Paid Only: Abstract Ruler Summons"})
	for id, want := range map[string]string{"416": "Abstract Ruler Summons", "428": "Subjugation Conquest Summons", "586001": "Paid Only: Oathbound Exile Multi-Step Summons"} {
		if page := boxPage(t, "/web/en/gacha-details?gachaId="+id); !strings.Contains(page, "<h1>"+want+"</h1>") {
			t.Errorf("%s: %.400s", id, page[strings.Index(page, "<body>"):])
		}
	}
}

// When an active language pack translates a verified summon title key, Summons
// Details uses that localized title while preserving summon_rules.json's
// corrected identities for swapped or mismatched assets (e.g. 416/417/428).
func TestSummonTitlePrefersActivePackOverSummonRules(t *testing.T) {
	holder, _ := harness(t)
	bunkerHolder = holder
	defer func() { bunkerHolder = nil }()
	activePack(t, map[string]any{
		"format":   1,
		"language": "zh-Hans",
		"name":     "简体中文",
		"game": map[string]any{
			"gacha.title.limited_416": "付费限定 形而上之统治者召唤",
			"gacha.title.limited_417": "形而上之统治者召唤",
			"gacha.title.limited_428": "付费限定 讨伐战攻略支援召唤",
			"gacha.title.limited_469": "虚光想忆攻略支援 结界武器必得召唤 Vol.2",
		},
	})
	for _, tc := range []struct {
		id     string
		want   string
		forbid string
	}{
		{"416", "<h1>形而上之统治者召唤</h1>", "付费限定"},
		{"417", "<h1>付费限定 形而上之统治者召唤</h1>", ""},
		{"428", "<h1>Subjugation Conquest Summons</h1>", "付费限定"},
		{"469", "<h1>虚光想忆攻略支援 结界武器必得召唤 Vol.2</h1>", ""},
		{"586001", "<h1>Paid Only: Oathbound Exile Multi-Step Summons</h1>", ""},
	} {
		page := boxPage(t, "/web/en/gacha-details?gachaId="+tc.id)
		if !strings.Contains(page, tc.want) {
			t.Errorf("%s: want %q in %.400s", tc.id, tc.want, page[strings.Index(page, "<body>"):])
		}
		if tc.forbid != "" && strings.Contains(page, tc.forbid) {
			t.Errorf("%s: unexpectedly contained %q in %.400s", tc.id, tc.forbid, page[strings.Index(page, "<body>"):])
		}
	}
}

// Self-contained regression suite (runs without external master data or pack
// files) verifying corrected summon identities for 416, 417, 428 and all other
// swapped/mismatched assets under Italian and Simplified Chinese packs, partial
// pack fallbacks, Japanese-only campaigns, and /web/ja & /web/ko isolation.
func TestSummonTitlePreservesCorrectedIdentities(t *testing.T) {
	// Every key mapped by verifiedSummonTitleAssets must correspond to an entry
	// in summon_rules.json so the mapping cannot drift silently.
	for asset, target := range verifiedSummonTitleAssets {
		if masterdata.SummonTitle(asset) == "" {
			t.Errorf("verifiedSummonTitleAssets[%q] -> %q has no summon_rules.json title", asset, target)
		}
		if target == "" {
			t.Errorf("verifiedSummonTitleAssets[%q] has empty target asset", asset)
		}
	}

	t.Run("italian_pack_416_417_428_and_mismatches", func(t *testing.T) {
		activePack(t, map[string]any{
			"format":   1,
			"language": "it",
			"name":     "Italiano",
			"game": map[string]any{
				"gacha.title.limited_150":    "Evocazioni crossover NieR:Automata Vol. 1",
				"gacha.title.limited_151":    "Evocazioni crossover NieR:Automata Vol. 2",
				"gacha.title.limited_152":    "Evocazioni Lacrima Girl",
				"gacha.title.limited_153":    "Solo a pagamento: Evocazioni Lacrima Girl",
				"gacha.title.limited_163":    "Evocazioni Lacrima Girl",
				"gacha.title.limited_164":    "Solo a pagamento: Evocazioni Lacrima Girl",
				"gacha.title.limited_408":    "Evocazioni Lacrima Monster",
				"gacha.title.limited_416":    "Solo a pagamento: Evocazioni Abstract Ruler",
				"gacha.title.limited_417":    "Evocazioni Abstract Ruler",
				"gacha.title.limited_428":    "Solo a pagamento: Evocazioni Yuletide Snowfall",
				"gacha.title.step_up_515001": "Solo a pagamento: Evocazioni multi-step crossover NieR Replicant ver.1.22",
				"gacha.title.step_up_530001": "Evocazioni multi-step del mese",
				"gacha.title.step_up_560001": "Solo a pagamento: Evocazioni crossover SINoALICE: il ritorno",
				"gacha.title.step_up_563001": "Solo a pagamento: Evocazioni multi-step conquista Fate Boards con personaggio specifico",
				"gacha.title.step_up_568001": "Solo a pagamento: Evocazioni multi-step Abyssal Belle",
				"gacha.title.step_up_900003": "Mezzo anniversario versione inglese: Evocazioni multi-step solo a pagamento",
			},
		})
		gt := &gameText{lang: "en", words: bunkertext.For("en")}
		cases := []struct {
			id     int32
			asset  string
			want   string
			forbid string
		}{
			{416, "limited_416", "Evocazioni Abstract Ruler", "Solo a pagamento"},
			{417, "limited_417", "Solo a pagamento: Evocazioni Abstract Ruler", ""},
			{428, "limited_428", "Subjugation Conquest Summons", "Yuletide Snowfall"},
			{150, "limited_151", "Evocazioni crossover NieR:Automata Vol. 1", "Vol. 2"},
			{151, "limited_150", "Evocazioni crossover NieR:Automata Vol. 2", "Vol. 1"},
			{150, "limited_150", "Evocazioni crossover NieR:Automata Vol. 1", "Vol. 2"},
			{151, "limited_151", "Evocazioni crossover NieR:Automata Vol. 2", "Vol. 1"},
			{152, "limited_152", "Solo a pagamento: Evocazioni Lacrima Girl", ""},
			{153, "limited_153", "Evocazioni Lacrima Girl", "Solo a pagamento"},
			{163, "limited_163", "Fractured Weapon Summons", "Lacrima Girl"},
			{164, "limited_164", "Paid Only: Fractured Weapon Summons", "Lacrima Girl"},
			{524001, "step_up_524001", "Evocazioni multi-step del mese", ""},
			{560001, "step_up_560001", "Solo a pagamento: Evocazioni multi-step crossover NieR Replicant ver.1.22", "SINoALICE"},
			{563001, "step_up_563001", "Solo a pagamento: Evocazioni crossover SINoALICE: il ritorno", "Fate Boards"},
			{568001, "step_up_568001", "Solo a pagamento: Evocazioni multi-step conquista Fate Boards con personaggio specifico", "Abyssal Belle"},
			{569001, "step_up_569001", "Solo a pagamento: Evocazioni multi-step Abyssal Belle", ""},
			{900003, "step_up_900003", "Paid Only: Lacrima Soldier Multi-Step Summons", "Mezzo anniversario"},
			{408, "limited_408", "Evocazioni Lacrima Monster", ""},
		}
		for _, tc := range cases {
			got := resolveSummonTitle(gt, store.GachaCatalogEntry{GachaId: tc.id, BannerAssetName: tc.asset})
			if got != tc.want {
				t.Errorf("it %d (%s) = %q, want %q", tc.id, tc.asset, got, tc.want)
			}
			if tc.forbid != "" && strings.Contains(got, tc.forbid) {
				t.Errorf("it %d (%s) = %q unexpectedly contains %q", tc.id, tc.asset, got, tc.forbid)
			}
		}
	})

	t.Run("zh_hans_pack_416_417_428_and_mismatches", func(t *testing.T) {
		activePack(t, map[string]any{
			"format":   1,
			"language": "zh-Hans",
			"name":     "简体中文",
			"game": map[string]any{
				"gacha.title.limited_150":    "《尼尔：机械纪元》联动召唤 Vol. 1",
				"gacha.title.limited_151":    "《尼尔：机械纪元》联动召唤 Vol. 2",
				"gacha.title.limited_152":    "彩泪光之少女召唤",
				"gacha.title.limited_153":    "付费限定 彩泪光之少女召唤",
				"gacha.title.limited_163":    "彩泪光之少女召唤",
				"gacha.title.limited_164":    "付费限定 彩泪光之少女召唤",
				"gacha.title.limited_416":    "付费限定 形而上之统治者召唤",
				"gacha.title.limited_417":    "形而上之统治者召唤",
				"gacha.title.limited_428":    "付费限定 讨伐战攻略支援召唤",
				"gacha.title.step_up_515001": "付费限定 《尼尔：人工生命 ver.1.22》联动阶梯召唤",
				"gacha.title.step_up_530001": "月末阶梯召唤",
				"gacha.title.step_up_560001": "《死亡爱丽丝》付费限定 复刻联动阶梯召唤",
				"gacha.title.step_up_563001": "付费限定 因果之盘攻略支援 精选角色必得阶梯召唤",
				"gacha.title.step_up_568001": "付费限定 深渊镜之丽人阶梯召唤",
				"gacha.title.step_up_579001": "抗战戏曲 机械人偶之队长 付费限定阶梯召唤",
				"gacha.title.step_up_580001": "抗战戏曲 机械人偶之猎人 付费限定阶梯召唤",
				"gacha.title.step_up_581001": "抗战戏曲 机械人偶之兵器 付费限定阶梯召唤",
				"gacha.title.step_up_582001": "抗战戏曲 付费限定阶梯召唤",
				"gacha.title.step_up_900003": "英文版半周年纪念 付费限定：阶梯召唤",
			},
		})
		gt := &gameText{lang: "en", words: bunkertext.For("en")}
		cases := []struct {
			id     int32
			asset  string
			want   string
			forbid string
		}{
			{416, "limited_416", "形而上之统治者召唤", "付费限定"},
			{417, "limited_417", "付费限定 形而上之统治者召唤", ""},
			{428, "limited_428", "Subjugation Conquest Summons", "付费限定"},
			{150, "limited_151", "《尼尔：机械纪元》联动召唤 Vol. 1", "Vol. 2"},
			{151, "limited_150", "《尼尔：机械纪元》联动召唤 Vol. 2", "Vol. 1"},
			{150, "limited_150", "《尼尔：机械纪元》联动召唤 Vol. 1", "Vol. 2"},
			{151, "limited_151", "《尼尔：机械纪元》联动召唤 Vol. 2", "Vol. 1"},
			{152, "limited_152", "付费限定 彩泪光之少女召唤", ""},
			{153, "limited_153", "彩泪光之少女召唤", "付费限定"},
			{163, "limited_163", "Fractured Weapon Summons", "彩泪光"},
			{164, "limited_164", "Paid Only: Fractured Weapon Summons", "彩泪光"},
			{524001, "step_up_524001", "月末阶梯召唤", ""},
			{560001, "step_up_560001", "付费限定 《尼尔：人工生命 ver.1.22》联动阶梯召唤", "死亡爱丽丝"},
			{563001, "step_up_563001", "《死亡爱丽丝》付费限定 复刻联动阶梯召唤", "因果之盘"},
			{568001, "step_up_568001", "付费限定 因果之盘攻略支援 精选角色必得阶梯召唤", "深渊镜"},
			{569001, "step_up_569001", "付费限定 深渊镜之丽人阶梯召唤", ""},
			{580001, "step_up_580001", "抗战戏曲 机械人偶之队长 付费限定阶梯召唤", "猎人"},
			{581001, "step_up_581001", "抗战戏曲 机械人偶之猎人 付费限定阶梯召唤", "兵器"},
			{582001, "step_up_582001", "抗战戏曲 机械人偶之兵器 付费限定阶梯召唤", ""},
			{900003, "step_up_900003", "Paid Only: Lacrima Soldier Multi-Step Summons", "半周年"},
		}
		for _, tc := range cases {
			got := resolveSummonTitle(gt, store.GachaCatalogEntry{GachaId: tc.id, BannerAssetName: tc.asset})
			if got != tc.want {
				t.Errorf("zh-Hans %d (%s) = %q, want %q", tc.id, tc.asset, got, tc.want)
			}
			if tc.forbid != "" && strings.Contains(got, tc.forbid) {
				t.Errorf("zh-Hans %d (%s) = %q unexpectedly contains %q", tc.id, tc.asset, got, tc.forbid)
			}
		}
	})

	t.Run("partial_pack_fallback_preserves_identity", func(t *testing.T) {
		activePack(t, map[string]any{
			"format":   1,
			"language": "zh-Hans",
			"name":     "简体中文",
			"game": map[string]any{
				"gacha.title.limited_416": "付费限定 形而上之统治者召唤",
			},
		})
		gt := &gameText{lang: "en", words: bunkertext.For("en")}
		if got := resolveSummonTitle(gt, store.GachaCatalogEntry{GachaId: 416, BannerAssetName: "limited_416"}); got != "Abstract Ruler Summons" {
			t.Errorf("416 without limited_417 key = %q, want Abstract Ruler Summons", got)
		}
		if got := resolveSummonTitle(gt, store.GachaCatalogEntry{GachaId: 417, BannerAssetName: "limited_417"}); got != "付费限定 形而上之统治者召唤" {
			t.Errorf("417 with limited_416 key = %q, want paid-only localized title", got)
		}

		activePack(t, map[string]any{
			"format":   1,
			"language": "zh-Hans",
			"name":     "简体中文",
			"game": map[string]any{
				"gacha.title.limited_417": "形而上之统治者召唤",
			},
		})
		gt = &gameText{lang: "en", words: bunkertext.For("en")}
		if got := resolveSummonTitle(gt, store.GachaCatalogEntry{GachaId: 416, BannerAssetName: "limited_416"}); got != "形而上之统治者召唤" {
			t.Errorf("416 with limited_417 key = %q, want regular localized title", got)
		}
		if got := resolveSummonTitle(gt, store.GachaCatalogEntry{GachaId: 417, BannerAssetName: "limited_417"}); got != "Paid Only: Abstract Ruler Summons" {
			t.Errorf("417 without limited_416 key = %q, want Paid Only: Abstract Ruler Summons", got)
		}
	})

	t.Run("japanese_campaign_terms_preserved", func(t *testing.T) {
		activePack(t, map[string]any{
			"format":   1,
			"language": "zh-Hans",
			"name":     "简体中文",
			"game": map[string]any{
				"gacha.title.limited_04": "不应覆盖的标题",
			},
		})
		gt := &gameText{lang: "en", words: bunkertext.For("en")}
		jpEntry := store.GachaCatalogEntry{
			GachaId:          9100004,
			BannerAssetName:  "limited_04",
			JapaneseCampaign: true,
		}
		if got := resolveSummonTitle(gt, jpEntry); got != "Abstract Prisoner Summons" {
			t.Errorf("JapaneseCampaign 9100004 = %q, want Abstract Prisoner Summons", got)
		}
	})

	t.Run("ja_ko_and_no_pack_isolation", func(t *testing.T) {
		archiveText(t, map[string]string{
			"gacha.title.limited_416": "Paid Only: Abstract Ruler Summons",
			"gacha.title.limited_417": "Abstract Ruler Summons",
			"gacha.title.limited_428": "Paid Only: Yuletide Snowfall Summons",
		})
		activePack(t, map[string]any{
			"format":   1,
			"language": "zh-Hans",
			"name":     "简体中文",
			"game": map[string]any{
				"gacha.title.limited_416": "付费限定 形而上之统治者召唤",
				"gacha.title.limited_417": "形而上之统治者召唤",
				"gacha.title.limited_428": "付费限定 讨伐战攻略支援召唤",
				"gacha.title.limited_469": "虚光想忆攻略支援 结界武器必得召唤 Vol.2",
			},
		})
		cases := []struct {
			id    int32
			asset string
			want  string
		}{
			{150, "limited_151", "NieR:Automata Crossover Summons Vol. 1"},
			{151, "limited_150", "NieR:Automata Crossover Summons Vol. 2"},
			{150, "limited_150", "NieR:Automata Crossover Summons Vol. 1"},
			{151, "limited_151", "NieR:Automata Crossover Summons Vol. 2"},
			{416, "limited_416", "Abstract Ruler Summons"},
			{417, "limited_417", "Paid Only: Abstract Ruler Summons"},
			{428, "limited_428", "Subjugation Conquest Summons"},
			{469, "limited_469", "Recollections of Dusk Conquest Barrier-Guaranteed Summons Vol. 2"},
		}
		for _, lang := range []string{"ja", "ko"} {
			gt := openGameText()
			gt.words = bunkertext.For(lang)
			for _, tc := range cases {
				if got := resolveSummonTitle(gt, store.GachaCatalogEntry{GachaId: tc.id, BannerAssetName: tc.asset}); got != tc.want {
					t.Errorf("lang=%s %d (%s) = %q, want %q", lang, tc.id, tc.asset, got, tc.want)
				}
			}
			gt.close()
		}

		// Plain English with no active pack must preserve summon_rules.json even
		// when the Archive DB holds swapped/mismatched game-text keys.
		bunkertext.SetActive("")
		gt := openGameText()
		defer gt.close()
		for _, tc := range cases {
			if got := resolveSummonTitle(gt, store.GachaCatalogEntry{GachaId: tc.id, BannerAssetName: tc.asset}); got != tc.want {
				t.Errorf("no-pack en %d (%s) = %q, want %q", tc.id, tc.asset, got, tc.want)
			}
		}
	})
}

// End-to-end HTTP details page regression test against real master data for
// 416, 417, 428 and other swapped/mismatched assets under both Italian and
// Simplified Chinese packs.
func TestSummonTitleCorrectedIdentitiesEndToEnd(t *testing.T) {
	holder, _ := harness(t)
	bunkerHolder = holder
	defer func() { bunkerHolder = nil }()

	t.Run("italian_pack", func(t *testing.T) {
		activePack(t, map[string]any{
			"format":   1,
			"language": "it",
			"name":     "Italiano",
			"game": map[string]any{
				"gacha.title.limited_150":    "Evocazioni crossover NieR:Automata Vol. 1",
				"gacha.title.limited_151":    "Evocazioni crossover NieR:Automata Vol. 2",
				"gacha.title.limited_152":    "Evocazioni Lacrima Girl",
				"gacha.title.limited_153":    "Solo a pagamento: Evocazioni Lacrima Girl",
				"gacha.title.limited_163":    "Evocazioni Lacrima Girl",
				"gacha.title.limited_164":    "Solo a pagamento: Evocazioni Lacrima Girl",
				"gacha.title.limited_416":    "Solo a pagamento: Evocazioni Abstract Ruler",
				"gacha.title.limited_417":    "Evocazioni Abstract Ruler",
				"gacha.title.limited_428":    "Solo a pagamento: Evocazioni Yuletide Snowfall",
				"gacha.title.step_up_515001": "Solo a pagamento: Evocazioni multi-step crossover NieR Replicant ver.1.22",
				"gacha.title.step_up_530001": "Evocazioni multi-step del mese",
				"gacha.title.step_up_560001": "Solo a pagamento: Evocazioni crossover SINoALICE: il ritorno",
				"gacha.title.step_up_563001": "Solo a pagamento: Evocazioni multi-step conquista Fate Boards con personaggio specifico",
				"gacha.title.step_up_568001": "Solo a pagamento: Evocazioni multi-step Abyssal Belle",
			},
		})
		for _, tc := range []struct {
			id     string
			want   string
			forbid string
		}{
			{"416", "Evocazioni Abstract Ruler", "Solo a pagamento"},
			{"417", "Solo a pagamento: Evocazioni Abstract Ruler", ""},
			{"428", "Subjugation Conquest Summons", "Yuletide Snowfall"},
			// The IDs identify the same volumes even though the art differs by region.
			{"150", "Evocazioni crossover NieR:Automata Vol. 1", "Vol. 2"},
			{"151", "Evocazioni crossover NieR:Automata Vol. 2", "Vol. 1"},
			{"152", "Solo a pagamento: Evocazioni Lacrima Girl", ""},
			{"153", "Evocazioni Lacrima Girl", "Solo a pagamento"},
			{"163", "Fractured Weapon Summons", "Lacrima Girl"},
			{"164", "Paid Only: Fractured Weapon Summons", "Lacrima Girl"},
		} {
			page := boxPage(t, "/web/en/gacha-details?gachaId="+tc.id)
			gotH1 := extractHTMLTag(page, "<h1>", "</h1>")
			if gotH1 != html.EscapeString(tc.want) {
				t.Errorf("it gachaId=%s <h1>=%q, want %q", tc.id, gotH1, html.EscapeString(tc.want))
			}
			if tc.forbid != "" && strings.Contains(gotH1, tc.forbid) {
				t.Errorf("it gachaId=%s <h1>=%q unexpectedly contains %q", tc.id, gotH1, tc.forbid)
			}
		}
	})

	t.Run("zh_hans_pack", func(t *testing.T) {
		activePack(t, map[string]any{
			"format":   1,
			"language": "zh-Hans",
			"name":     "简体中文",
			"game": map[string]any{
				"gacha.title.limited_150": "《尼尔：机械纪元》联动召唤 Vol. 1",
				"gacha.title.limited_151": "《尼尔：机械纪元》联动召唤 Vol. 2",
				"gacha.title.limited_152": "彩泪光之少女召唤",
				"gacha.title.limited_153": "付费限定 彩泪光之少女召唤",
				"gacha.title.limited_163": "彩泪光之少女召唤",
				"gacha.title.limited_164": "付费限定 彩泪光之少女召唤",
				"gacha.title.limited_416": "付费限定 形而上之统治者召唤",
				"gacha.title.limited_417": "形而上之统治者召唤",
				"gacha.title.limited_428": "付费限定 讨伐战攻略支援召唤",
			},
		})
		for _, tc := range []struct {
			id     string
			want   string
			forbid string
		}{
			{"416", "形而上之统治者召唤", "付费限定"},
			{"417", "付费限定 形而上之统治者召唤", ""},
			{"428", "Subjugation Conquest Summons", "付费限定"},
			{"150", "《尼尔：机械纪元》联动召唤 Vol. 1", "Vol. 2"},
			{"151", "《尼尔：机械纪元》联动召唤 Vol. 2", "Vol. 1"},
			{"152", "付费限定 彩泪光之少女召唤", ""},
			{"153", "彩泪光之少女召唤", "付费限定"},
			{"163", "Fractured Weapon Summons", "彩泪光"},
			{"164", "Paid Only: Fractured Weapon Summons", "彩泪光"},
		} {
			page := boxPage(t, "/web/en/gacha-details?gachaId="+tc.id)
			gotH1 := extractHTMLTag(page, "<h1>", "</h1>")
			if gotH1 != html.EscapeString(tc.want) {
				t.Errorf("zh-Hans gachaId=%s <h1>=%q, want %q", tc.id, gotH1, html.EscapeString(tc.want))
			}
			if tc.forbid != "" && strings.Contains(gotH1, tc.forbid) {
				t.Errorf("zh-Hans gachaId=%s <h1>=%q unexpectedly contains %q", tc.id, gotH1, tc.forbid)
			}
		}
	})
}

// Active language pack translations for summon titles and prize box items apply
// to English clients only and must never leak onto /web/ja or /web/ko pages.
func TestSummonTitleAndPrizeSectionIsolateJapaneseAndKoreanPages(t *testing.T) {
	holder, _ := harness(t)
	bunkerHolder = holder
	defer func() { bunkerHolder = nil }()
	SetWebUsers(nil)
	archiveText(t, map[string]string{
		"gacha.title.limited_416":     "Paid Only: Abstract Ruler Summons",
		"gem.name":                    "Gems",
		"material.name.312003":        "Black Pearl",
		"material.name.315001":        "Karma Stone",
		"consumable_item.name.201003": "Skip Ticket",
	})
	activePack(t, map[string]any{
		"format":   1,
		"language": "zh-Hans",
		"name":     "简体中文",
		"bunker": map[string]any{
			"ingame.summons.prizes":    "奖品",
			"ingame.summons.cost":      "消耗",
			"ingame.summons.unlimited": "不限",
			"ingame.panels.gems":       "宝石",
			"ingame.panels.item":       "道具 {id}",
		},
		"game": map[string]any{
			"gacha.title.limited_416":     "付费限定 形而上之统治者召唤",
			"gacha.title.limited_417":     "形而上之统治者召唤",
			"gacha.title.limited_428":     "付费限定 讨伐战攻略支援召唤",
			"gacha.title.limited_469":     "虚光想忆攻略支援 结界武器必得召唤 Vol.2",
			"gem.name":                    "宝石",
			"material.name.312003":        "黑珍珠",
			"material.name.315001":        "天命石",
			"consumable_item.name.201003": "跳过券",
		},
	})

	// Sanity check: English client pages DO receive the active zh-Hans pack
	// (with corrected identities for 416/417/428).
	for _, tc := range []struct {
		id     string
		want   []string
		forbid string
	}{
		{"416", []string{`<html lang="zh-Hans">`, "<h1>形而上之统治者召唤</h1>", "<h2>消耗</h2>"}, "付费限定"},
		{"417", []string{`<html lang="zh-Hans">`, "<h1>付费限定 形而上之统治者召唤</h1>", "<h2>消耗</h2>"}, ""},
		{"428", []string{`<html lang="zh-Hans">`, "<h1>Subjugation Conquest Summons</h1>", "<h2>消耗</h2>"}, "付费限定"},
		{"469", []string{`<html lang="zh-Hans">`, "<h1>虚光想忆攻略支援 结界武器必得召唤 Vol.2</h1>", "<h2>消耗</h2>"}, ""},
	} {
		enBanner := boxPage(t, "/web/en/gacha-details?gachaId="+tc.id)
		for _, want := range tc.want {
			if !strings.Contains(enBanner, want) {
				t.Fatalf("/web/en %s missing %q:\n%.600s", tc.id, want, enBanner)
			}
		}
		if tc.forbid != "" && strings.Contains(enBanner, tc.forbid) {
			t.Fatalf("/web/en %s unexpectedly contained %q:\n%.600s", tc.id, tc.forbid, enBanner)
		}
	}
	enPrize := boxPage(t, "/web/en/gacha-details?gachaId=200001")
	for _, want := range []string{`<html lang="zh-Hans">`, "<h2>奖品</h2>", "宝石 ×", "黑珍珠 ×", "天命石 ×", "跳过券 ×", "不限"} {
		if !strings.Contains(enPrize, want) {
			t.Fatalf("/web/en 200001 missing %q:\n%.1200s", want, enPrize)
		}
	}

	leaks := []string{"付费限定", "形而上", "虚光想忆", "奖品", "消耗", "不限", "宝石", "黑珍珠", "天命石", "跳过券"}
	for _, lang := range []string{"ja", "ko"} {
		for _, tc := range []struct {
			url  string
			want []string
		}{
			{
				url:  "/web/" + lang + "/gacha-details?gachaId=416",
				want: []string{`<html lang="en">`, "<h1>Abstract Ruler Summons</h1>", "<h2>Cost</h2>"},
			},
			{
				url:  "/web/" + lang + "/gacha-details?gachaId=417",
				want: []string{`<html lang="en">`, "<h1>Paid Only: Abstract Ruler Summons</h1>", "<h2>Cost</h2>"},
			},
			{
				url:  "/web/" + lang + "/gacha-details?gachaId=428",
				want: []string{`<html lang="en">`, "<h1>Subjugation Conquest Summons</h1>", "<h2>Cost</h2>"},
			},
			{
				url:  "/web/" + lang + "/gacha-details?gachaId=469",
				want: []string{`<html lang="en">`, "<h1>Recollections of Dusk Conquest Barrier-Guaranteed Summons Vol. 2</h1>", "<h2>Cost</h2>"},
			},
			{
				url:  "/web/" + lang + "/gacha-details?gachaId=200001",
				want: []string{`<html lang="en">`, "<h2>Prizes</h2>", "Gems ×", "Black Pearl ×", "Karma Stone ×", "Skip Ticket ×", "unlimited"},
			},
			{
				url:  "/web/" + lang + "/gacha/box?gachaId=200001&nowPlayingId=200001",
				want: []string{`<html lang="en">`, "<h2>Prizes</h2>", "Gems ×", "Skip Ticket ×"},
			},
		} {
			page := boxPage(t, tc.url)
			for _, want := range tc.want {
				if !strings.Contains(page, want) {
					t.Errorf("%s missing %q:\n%.1000s", tc.url, want, page)
				}
			}
			for _, bad := range leaks {
				if strings.Contains(page, bad) {
					t.Errorf("%s leaked zh-Hans pack text %q:\n%.1000s", tc.url, bad, page)
				}
			}
		}
	}
}

// End-to-end verification using a self-contained representative subset of the
// real zh-Hans language pack format (banner titles + all 19 prize box items).
func TestSummonTitleAndPrizeSectionWithRealZhHansPackSubset(t *testing.T) {
	holder, _ := harness(t)
	bunkerHolder = holder
	defer func() { bunkerHolder = nil }()
	SetWebUsers(nil)
	activePack(t, map[string]any{
		"format":   1,
		"language": "zh-Hans",
		"name":     "简体中文",
		"version":  "test-subset",
		"bunker": map[string]any{
			"ingame.panels.gems":         "宝石",
			"ingame.panels.item":         "道具 {id}",
			"ingame.summons.cost":        "消耗",
			"ingame.summons.prizes":      "奖品",
			"ingame.summons.prizes_info": "每次召唤获得 1 件奖品；限量奖品按剩余数量加权抽取。",
			"ingame.summons.stock":       "库存 {n}",
			"ingame.summons.unlimited":   "不限",
		},
		"game": map[string]any{
			"gacha.title.limited_416":     "付费限定 形而上之统治者召唤",
			"gacha.title.limited_417":     "形而上之统治者召唤",
			"gacha.title.limited_428":     "付费限定 讨伐战攻略支援召唤",
			"gacha.title.limited_469":     "虚光想忆攻略支援 结界武器必得召唤 Vol.2",
			"gacha.title.limited_546":     "舞台剧《寄叶》联动纪念 10次免费召唤",
			"gem.name":                    "宝石",
			"consumable_item.name.201003": "跳过券",
			"material.name.300023":        "熟练之印",
			"material.name.300024":        "至高之印",
			"material.name.302113":        "至高憧憬",
			"material.name.311003":        "某种技术书：上级",
			"material.name.312003":        "黑珍珠",
			"material.name.312101":        "思念多结晶",
			"material.name.313203":        "真暗觉醒石",
			"material.name.314001":        "真实诗片",
			"material.name.315001":        "天命石",
			"material.name.315002":        "真暗天命石",
			"material.name.321007":        "红宝石",
			"material.name.321008":        "海蓝宝石",
			"material.name.321009":        "祖母绿",
			"material.name.321010":        "黄玉",
			"material.name.321011":        "坦桑石",
			"material.name.322002":        "天顶光华",
			"material.name.325001":        "精金",
		},
		"master": map[string]any{},
	})

	for id, want := range map[string]string{
		"416":    "<h1>形而上之统治者召唤</h1>",
		"417":    "<h1>付费限定 形而上之统治者召唤</h1>",
		"428":    "<h1>Subjugation Conquest Summons</h1>",
		"469":    "<h1>虚光想忆攻略支援 结界武器必得召唤 Vol.2</h1>",
		"546":    "<h1>舞台剧《寄叶》联动纪念 10次免费召唤</h1>",
		"586001": "<h1>Paid Only: Oathbound Exile Multi-Step Summons</h1>",
	} {
		page := boxPage(t, "/web/en/gacha-details?gachaId="+id)
		if !strings.Contains(page, want) {
			t.Errorf("gachaId=%s missing %q:\n%.600s", id, want, page)
		}
	}

	// All three real prize boxes (68 entries, 19 unique items) must localize cleanly.
	for _, tc := range []struct {
		gachaId string
		want    []string
	}{
		{"200001", []string{"<h2>奖品</h2>", "宝石 ×", "跳过券 ×", "黑珍珠 ×", "天命石 ×", "天顶光华 ×", "某种技术书：上级 ×", "精金 ×", "不限"}},
		{"200002", []string{"<h2>奖品</h2>", "宝石 ×", "跳过券 ×", "真暗天命石 ×", "真暗觉醒石 ×", "真实诗片 ×", "红宝石 ×", "坦桑石 ×"}},
		{"200003", []string{"<h2>奖品</h2>", "宝石 ×", "跳过券 ×", "熟练之印 ×", "至高之印 ×", "至高憧憬 ×", "思念多结晶 ×", "真暗天命石 ×"}},
	} {
		page := boxPage(t, "/web/en/gacha-details?gachaId="+tc.gachaId)
		for _, want := range tc.want {
			if !strings.Contains(page, want) {
				t.Errorf("prize box %s missing %q:\n%s", tc.gachaId, want, page)
			}
		}
		for _, englishLeak := range []string{"Gems ×", "Skip Ticket ×", "Black Pearl ×", "Karma Stone ×", "Dark Karma Stone ×", "Zenith&#39;s Brilliance ×", "道具 "} {
			if strings.Contains(page, englishLeak) {
				t.Errorf("prize box %s leaked %q:\n%s", tc.gachaId, englishLeak, page)
			}
		}
	}
}

// Localized summon titles must be HTML-escaped, and empty packs, blank values,
// or unknown summon IDs must fall back gracefully without blank headings.
func TestSummonTitleEscapesHTMLAndFallsBackOnEmptyPack(t *testing.T) {
	holder, _ := harness(t)
	bunkerHolder = holder
	defer func() { bunkerHolder = nil }()

	t.Run("html_escaping", func(t *testing.T) {
		activePack(t, map[string]any{
			"format":   1,
			"language": "zh-Hans",
			"name":     "简体中文",
			"game": map[string]any{
				"gacha.title.limited_417": `<script>alert("x")</script> & <Ruler>`,
			},
		})
		page := boxPage(t, "/web/en/gacha-details?gachaId=416")
		if strings.Contains(page, "<script>alert") {
			t.Fatalf("unescaped script tag in summon title:\n%.800s", page)
		}
		want := "<h1>&lt;script&gt;alert(&#34;x&#34;)&lt;/script&gt; &amp; &lt;Ruler&gt;</h1>"
		if !strings.Contains(page, want) {
			t.Fatalf("missing escaped title %q:\n%.800s", want, page)
		}
	})

	t.Run("empty_pack_and_blank_title", func(t *testing.T) {
		activePack(t, map[string]any{
			"format":   1,
			"language": "zh-Hans",
			"name":     "简体中文",
			"bunker":   map[string]any{},
			"game":     map[string]any{"gacha.title.limited_416": "", "gacha.title.limited_417": ""},
			"master":   map[string]any{},
		})
		for id, want := range map[string]string{
			"416": "<h1>Abstract Ruler Summons</h1>",
			"417": "<h1>Paid Only: Abstract Ruler Summons</h1>",
			"428": "<h1>Subjugation Conquest Summons</h1>",
		} {
			page := boxPage(t, "/web/en/gacha-details?gachaId="+id)
			if strings.Contains(page, "<h1></h1>") || !strings.Contains(page, want) {
				t.Errorf("empty pack gachaId=%s want %q:\n%.600s", id, want, page)
			}
		}
	})

	t.Run("unknown_gacha_id", func(t *testing.T) {
		activePack(t, map[string]any{
			"format":   1,
			"language": "zh-Hans",
			"name":     "简体中文",
			"bunker": map[string]any{
				"ingame.summons.title":   "召唤详情",
				"ingame.summons.missing": "本地服务器未收录该召唤。",
			},
		})
		page := boxPage(t, "/web/en/gacha-details?gachaId=99999999")
		if !strings.Contains(page, "<h1 class=caps>召唤详情</h1><p>本地服务器未收录该召唤。</p>") {
			t.Fatalf("unknown gacha with pack:\n%s", page)
		}
		activePack(t, map[string]any{
			"format":   1,
			"language": "zh-Hans",
			"name":     "简体中文",
			"bunker":   map[string]any{},
		})
		plain := boxPage(t, "/web/en/gacha-details?gachaId=99999999")
		if strings.Contains(plain, "<h1 class=caps></h1>") || !strings.Contains(plain, "<h1 class=caps>Summons details</h1><p>") {
			t.Fatalf("unknown gacha with empty pack:\n%s", plain)
		}
	})
}

func extractHTMLTag(page, openTag, closeTag string) string {
	start := strings.Index(page, openTag)
	if start < 0 {
		return ""
	}
	start += len(openTag)
	end := strings.Index(page[start:], closeTag)
	if end < 0 {
		return ""
	}
	return page[start : start+end]
}

func htmlBody(t *testing.T, url, page string) string {
	t.Helper()
	idx := strings.Index(page, "<body>")
	if idx < 0 {
		t.Fatalf("%s missing <body>:\n%.600s", url, page)
	}
	return page[idx:]
}

func packSectionStrings(section map[string]json.RawMessage) map[string]string {
	out := make(map[string]string, len(section))
	for k, v := range section {
		var s string
		if json.Unmarshal(v, &s) == nil && s != "" {
			out[k] = s
		}
	}
	return out
}

// Optional end-to-end integration test against a built full language pack JSON
// (e.g. from scripts/language_packs.py) and real master data. Follows the
// BUNKER_TEST_MASTER convention: skips cleanly when BUNKER_TEST_PACK is unset.
func TestSummonTitleAndPrizeSectionWithExternalPack(t *testing.T) {
	packPath := os.Getenv("BUNKER_TEST_PACK")
	if packPath == "" {
		t.Skip("set BUNKER_TEST_PACK to a built language pack JSON")
	}
	holder, _ := harness(t)
	bunkerHolder = holder
	t.Cleanup(func() { bunkerHolder = nil })
	SetWebUsers(nil)
	t.Cleanup(func() { SetWebUsers(nil) })
	SetNotices(nil)
	t.Cleanup(func() { SetNotices(nil) })

	rawBytes, err := os.ReadFile(packPath)
	if err != nil {
		t.Fatalf("read BUNKER_TEST_PACK %q: %v", packPath, err)
	}
	var raw struct {
		Format   int                        `json:"format"`
		Language string                     `json:"language"`
		Name     string                     `json:"name"`
		Version  string                     `json:"version"`
		Bunker   map[string]json.RawMessage `json:"bunker"`
		Game     map[string]json.RawMessage `json:"game"`
		Master   map[string]json.RawMessage `json:"master"`
	}
	if err := json.Unmarshal(rawBytes, &raw); err != nil {
		t.Fatalf("unmarshal BUNKER_TEST_PACK %q: %v", packPath, err)
	}
	if raw.Format != 1 || raw.Language == "" {
		t.Fatalf("invalid language pack metadata: format=%d language=%q", raw.Format, raw.Language)
	}
	packBunker := packSectionStrings(raw.Bunker)
	packGame := packSectionStrings(raw.Game)
	packMaster := packSectionStrings(raw.Master)

	bunkertext.SetActive(packPath)
	t.Cleanup(func() { bunkertext.SetActive("") })

	words := bunkertext.For("en")
	if len(packBunker) > 0 && words.Language() != raw.Language {
		t.Fatalf("bunkertext.For(en).Language() = %q, want %q", words.Language(), raw.Language)
	}
	wantHTMLLang := `<html lang="` + escText.Replace(words.Language()) + `">`

	// 1. Verify every summon_rules.json catalog banner against its true
	// corrected identity: only verified localized keys come from the active
	// pack, swapped assets resolve through their verified partner key, and
	// mismatched or untranslated assets preserve summon_rules.json's title.
	type localizedBanner struct {
		gachaID    int32
		asset      string
		ruleTitle  string
		packTitle  string
		hasCostSec bool
	}
	seenAssets := map[string]bool{}
	seenRuleBanners := 0
	localizedRuleBanners := 0
	fallbackRuleBanners := 0
	var isolatedBanners []localizedBanner

	for _, e := range holder.Get().GachaEntries {
		if e.JapaneseCampaign {
			continue
		}
		asset := summonTitleRuleAsset(e)
		ruleTitle := masterdata.SummonTitle(asset)
		if ruleTitle == "" || seenAssets[e.BannerAssetName] {
			continue
		}
		seenAssets[e.BannerAssetName] = true
		seenRuleBanners++

		page := boxPage(t, fmt.Sprintf("/web/en/gacha-details?gachaId=%d", e.GachaId))
		if !strings.Contains(page, wantHTMLLang) {
			t.Errorf("gachaId=%d (%s): missing %s", e.GachaId, e.BannerAssetName, wantHTMLLang)
		}
		gotH1 := extractHTMLTag(page, "<h1>", "</h1>")
		if strings.TrimSpace(gotH1) == "" {
			t.Errorf("gachaId=%d (%s): empty <h1>", e.GachaId, e.BannerAssetName)
			continue
		}
		verifiedKey := localizedSummonTitleKey(asset)
		var packTitle string
		if verifiedKey != "" {
			packTitle = packGame[verifiedKey]
		}
		if packTitle != "" {
			wantH1 := html.EscapeString(packTitle)
			if gotH1 != wantH1 {
				t.Errorf("gachaId=%d (%s, key=%s): <h1>=%q, want verified pack %q", e.GachaId, e.BannerAssetName, verifiedKey, gotH1, wantH1)
			}
			localizedRuleBanners++
			if packTitle != ruleTitle {
				isolatedBanners = append(isolatedBanners, localizedBanner{
					gachaID:    e.GachaId,
					asset:      e.BannerAssetName,
					ruleTitle:  ruleTitle,
					packTitle:  packTitle,
					hasCostSec: len(e.PricePhases) > 0,
				})
			}
		} else {
			wantH1 := html.EscapeString(ruleTitle)
			if gotH1 != wantH1 {
				t.Errorf("gachaId=%d (%s): <h1>=%q, want summon_rules fallback %q", e.GachaId, e.BannerAssetName, gotH1, wantH1)
			}
			fallbackRuleBanners++
		}
	}
	// Explicit regression checks for swapped/mismatched banners (416, 417, 428,
	// 150/151, 152/153, 163/164, 900003) against their true identities rather
	// than deriving expectations from raw BannerAssetName keys.
	h1For := func(id int32) string {
		return extractHTMLTag(boxPage(t, fmt.Sprintf("/web/en/gacha-details?gachaId=%d", id)), "<h1>", "</h1>")
	}
	for _, tc := range []struct {
		id       int32
		label    string
		goodKey  string // verified partner key in packGame, or "" if summon_rules.json must be preserved
		wrongKey string // swapped/mismatched raw key that must never appear
		fallback string
	}{
		{416, "regular Abstract Ruler", "gacha.title.limited_417", "gacha.title.limited_416", "Abstract Ruler Summons"},
		{417, "paid-only Abstract Ruler", "gacha.title.limited_416", "gacha.title.limited_417", "Paid Only: Abstract Ruler Summons"},
		{428, "Subjugation Conquest", "", "gacha.title.limited_428", "Subjugation Conquest Summons"},
		// Assert volume by ID independently of each region's banner assets.
		{150, "Automata Vol. 1", "gacha.title.limited_150", "gacha.title.limited_151", "NieR:Automata Crossover Summons Vol. 1"},
		{151, "Automata Vol. 2", "gacha.title.limited_151", "gacha.title.limited_150", "NieR:Automata Crossover Summons Vol. 2"},
		{152, "paid-only Lacrima Girl", "gacha.title.limited_153", "gacha.title.limited_152", "Paid Only: Lacrima Girl Summons"},
		{153, "regular Lacrima Girl", "gacha.title.limited_152", "gacha.title.limited_153", "Lacrima Girl Summons"},
		{163, "regular Fractured Weapon", "", "gacha.title.limited_163", "Fractured Weapon Summons"},
		{164, "paid-only Fractured Weapon", "", "gacha.title.limited_164", "Paid Only: Fractured Weapon Summons"},
		{900003, "paid-only Lacrima Soldier step-up", "", "gacha.title.step_up_900003", "Paid Only: Lacrima Soldier Multi-Step Summons"},
	} {
		want := tc.fallback
		if tc.goodKey != "" {
			if v := packGame[tc.goodKey]; v != "" {
				want = v
			}
		}
		got := h1For(tc.id)
		if got != html.EscapeString(want) {
			t.Errorf("gachaId=%d (%s): <h1>=%q, want %q", tc.id, tc.label, got, html.EscapeString(want))
		}
		if wrong := packGame[tc.wrongKey]; wrong != "" && wrong != want && got == html.EscapeString(wrong) {
			t.Errorf("gachaId=%d (%s) mislabeled with wrong key %s (%q)", tc.id, tc.label, tc.wrongKey, got)
		}
	}
	if seenRuleBanners == 0 {
		t.Fatal("no summon_rules.json banners found in master data catalog")
	}
	if localizedRuleBanners == 0 {
		t.Errorf("external pack %q localized 0 of %d summon_rules.json banner titles", packPath, seenRuleBanners)
	}
	t.Logf("External pack metadata: language=%s version=%s game=%d master=%d bunker=%d",
		raw.Language, raw.Version, len(packGame), len(packMaster), len(packBunker))
	t.Logf("Summon rules banners verified in catalog: total=%d, verified-pack-localized=%d, summon_rules-preserved=%d",
		seenRuleBanners, localizedRuleBanners, fallbackRuleBanners)

	// 2. Verify all prize boxes end-to-end: every prize entry renders with the
	// external pack's localized name (or clean fallback when a key is omitted),
	// with no blank names, no fallback anomalies, and no raw placeholder leaks.
	var prizeBoxIDs []int32
	seenBox := map[int32]bool{}
	for _, e := range holder.Get().GachaEntries {
		if _, ok := masterdata.PrizeBoxFor(e.GachaId); ok && !seenBox[e.GachaId] {
			seenBox[e.GachaId] = true
			prizeBoxIDs = append(prizeBoxIDs, e.GachaId)
		}
	}
	sort.Slice(prizeBoxIDs, func(i, j int) bool { return prizeBoxIDs[i] < prizeBoxIDs[j] })
	if len(prizeBoxIDs) == 0 {
		t.Fatal("no prize box summons found in master data catalog")
	}

	gt := openGameText()
	t.Cleanup(gt.close)

	wantPrizesHeading := "<h2>" + escText.Replace(words.T("ingame.summons.prizes", nil)) + "</h2>"
	rawPlaceholders := []string{"{id}", "{n}", "{left}", "{rate}", "{start}", "{end}"}
	consumableKeys := consumableTextKeys()

	totalEntries := 0
	localizedEntries := 0
	fallbackEntries := 0
	uniqueLocalized := map[string]string{}

	for _, gachaID := range prizeBoxIDs {
		prizes, ok := masterdata.PrizeBoxFor(gachaID)
		if !ok || len(prizes) == 0 {
			t.Fatalf("PrizeBoxFor(%d) returned empty/missing", gachaID)
		}
		url := fmt.Sprintf("/web/en/gacha-details?gachaId=%d", gachaID)
		page := boxPage(t, url)
		if !strings.Contains(page, wantHTMLLang) || !strings.Contains(page, wantPrizesHeading) {
			t.Fatalf("prize box %d missing %s or %s", gachaID, wantHTMLLang, wantPrizesHeading)
		}
		if strings.TrimSpace(extractHTMLTag(page, "<h1>", "</h1>")) == "" {
			t.Errorf("prize box %d rendered an empty <h1>", gachaID)
		}
		body := htmlBody(t, url, page)
		if strings.Contains(body, "<td> ×") {
			t.Errorf("prize box %d rendered a blank prize name", gachaID)
		}
		for _, ph := range rawPlaceholders {
			if strings.Contains(body, ph) {
				t.Errorf("prize box %d leaked raw template placeholder %q", gachaID, ph)
			}
		}

		for _, p := range prizes {
			totalEntries++
			idStr := strconv.Itoa(int(p.Id))
			localPlaceholder := words.T("ingame.panels.item", map[string]string{"id": idStr})
			enPlaceholder := "Item " + idStr

			var wantFromPack string
			switch model.PossessionType(p.Type) {
			case model.PossessionTypeFreeGem, model.PossessionTypePaidGem:
				if v := packGame["gem.name"]; v != "" {
					wantFromPack = v
				} else if v := packBunker["ingame.panels.gems"]; v != "" {
					wantFromPack = v
				}
			case model.PossessionTypeMaterial:
				wantFromPack = packGame["material.name."+idStr]
			case model.PossessionTypeConsumableItem:
				key := consumableKeys[p.Id]
				if key == "" {
					t.Errorf("prize box %d consumable id=%d has no m_consumable_item text key", gachaID, p.Id)
				} else {
					wantFromPack = packGame[key]
				}
			}

			resolved := prizeName(gt, p)
			if strings.TrimSpace(resolved) == "" {
				t.Errorf("prize box %d item (type=%d id=%d name=%q) resolved to blank", gachaID, p.Type, p.Id, p.Name)
				continue
			}
			if resolved == localPlaceholder || resolved == enPlaceholder {
				t.Errorf("prize box %d item (type=%d id=%d name=%q) leaked item placeholder %q", gachaID, p.Type, p.Id, p.Name, resolved)
				continue
			}
			if strings.Contains(body, html.EscapeString(localPlaceholder)) || strings.Contains(body, enPlaceholder) {
				t.Errorf("prize box %d HTML leaked item placeholder %q", gachaID, localPlaceholder)
			}

			if wantFromPack != "" {
				if resolved != wantFromPack {
					t.Errorf("prize box %d item (type=%d id=%d name=%q): got %q, want pack %q", gachaID, p.Type, p.Id, p.Name, resolved, wantFromPack)
				}
				localizedEntries++
				uniqueLocalized[fmt.Sprintf("%d:%d:%s", p.Type, p.Id, p.Name)] = resolved
			} else {
				if resolved != p.Name {
					t.Errorf("prize box %d untranslated item (type=%d id=%d): got %q, want fallback %q", gachaID, p.Type, p.Id, resolved, p.Name)
				}
				fallbackEntries++
			}

			wantCell := fmt.Sprintf("<td>%s ×%s</td>", html.EscapeString(resolved), html.EscapeString(words.Number(int64(p.Qty))))
			if !strings.Contains(body, wantCell) {
				t.Errorf("prize box %d HTML missing cell %q", gachaID, wantCell)
			}
		}
	}
	if localizedEntries == 0 {
		t.Errorf("external pack %q localized 0 of %d prize box entries", packPath, totalEntries)
	}
	t.Logf("Prize boxes verified end-to-end: boxes=%d, entries=%d, pack-localized=%d, fallback=%d, unique_localized=%d",
		len(prizeBoxIDs), totalEntries, localizedEntries, fallbackEntries, len(uniqueLocalized))

	// 3. Verify /web/ja and /web/ko isolation while the full external pack is active:
	// neither localized banner titles, localized prize names, nor pack bunker labels
	// may leak onto Japanese or Korean client pages.
	sort.Slice(isolatedBanners, func(i, j int) bool {
		return isolatedBanners[i].gachaID < isolatedBanners[j].gachaID
	})

	plainWords := bunkertext.For("ja")
	plainCostHeading := "<h2>" + escText.Replace(plainWords.T("ingame.summons.cost", nil)) + "</h2>"
	packCostHeading := "<h2>" + escText.Replace(words.T("ingame.summons.cost", nil)) + "</h2>"
	plainPrizesHeading := "<h2>" + escText.Replace(plainWords.T("ingame.summons.prizes", nil)) + "</h2>"
	plainUnlimited := ">" + escText.Replace(plainWords.T("ingame.summons.unlimited", nil)) + "</td>"
	packUnlimited := ">" + escText.Replace(words.T("ingame.summons.unlimited", nil)) + "</td>"

	isolatedPages := 0
	for _, lang := range []string{"ja", "ko"} {
		for _, sample := range isolatedBanners {
			url := fmt.Sprintf("/web/%s/gacha-details?gachaId=%d", lang, sample.gachaID)
			page := boxPage(t, url)
			isolatedPages++
			if !strings.Contains(page, `<html lang="en">`) {
				t.Errorf("%s missing <html lang=\"en\">", url)
			}
			if raw.Language != "en" && strings.Contains(page, wantHTMLLang) {
				t.Errorf("%s leaked active pack language %s", url, wantHTMLLang)
			}
			gotH1 := extractHTMLTag(page, "<h1>", "</h1>")
			wantH1 := html.EscapeString(sample.ruleTitle)
			if gotH1 != wantH1 {
				t.Errorf("%s <h1>=%q, want English %q", url, gotH1, wantH1)
			}
			body := htmlBody(t, url, page)
			if !strings.Contains(sample.ruleTitle, sample.packTitle) && strings.Contains(body, html.EscapeString(sample.packTitle)) {
				t.Errorf("%s leaked pack banner title %q", url, sample.packTitle)
			}
			if sample.hasCostSec {
				if !strings.Contains(body, plainCostHeading) {
					t.Errorf("%s missing %s", url, plainCostHeading)
				}
				if packCostHeading != plainCostHeading && strings.Contains(body, packCostHeading) {
					t.Errorf("%s leaked pack heading %s", url, packCostHeading)
				}
			}
		}

		for _, gachaID := range prizeBoxIDs {
			prizes, _ := masterdata.PrizeBoxFor(gachaID)
			urls := []string{
				fmt.Sprintf("/web/%s/gacha-details?gachaId=%d", lang, gachaID),
				fmt.Sprintf("/web/%s/gacha/box?gachaId=%d&nowPlayingId=%d", lang, gachaID, gachaID),
			}
			for _, url := range urls {
				page := boxPage(t, url)
				isolatedPages++
				if !strings.Contains(page, `<html lang="en">`) {
					t.Errorf("%s missing <html lang=\"en\">", url)
				}
				if raw.Language != "en" && strings.Contains(page, wantHTMLLang) {
					t.Errorf("%s leaked active pack language %s", url, wantHTMLLang)
				}
				body := htmlBody(t, url, page)
				if !strings.Contains(body, plainPrizesHeading) {
					t.Errorf("%s missing %s", url, plainPrizesHeading)
				}
				if wantPrizesHeading != plainPrizesHeading && strings.Contains(body, wantPrizesHeading) {
					t.Errorf("%s leaked pack heading %s", url, wantPrizesHeading)
				}
				hasUnlimited := false
				for _, p := range prizes {
					if p.Stock <= 0 {
						hasUnlimited = true
					}
					wantEnCell := fmt.Sprintf("<td>%s ×%s</td>", html.EscapeString(p.Name), html.EscapeString(plainWords.Number(int64(p.Qty))))
					if !strings.Contains(body, wantEnCell) {
						t.Errorf("%s missing English prize cell %q", url, wantEnCell)
					}
					if locName, ok := uniqueLocalized[fmt.Sprintf("%d:%d:%s", p.Type, p.Id, p.Name)]; ok && locName != p.Name {
						badCellPrefix := fmt.Sprintf("<td>%s ×", html.EscapeString(locName))
						if strings.Contains(body, badCellPrefix) {
							t.Errorf("%s leaked localized prize cell %q", url, badCellPrefix)
						}
					}
				}
				if hasUnlimited {
					if !strings.Contains(body, plainUnlimited) {
						t.Errorf("%s missing %s", url, plainUnlimited)
					}
					if packUnlimited != plainUnlimited && strings.Contains(body, packUnlimited) {
						t.Errorf("%s leaked pack unlimited label %s", url, packUnlimited)
					}
				}
			}
		}
	}
	t.Logf("Japanese/Korean isolation verified across %d pages (%d banners + %d prize boxes x 2 routes, x 2 locales) with full %s pack active",
		isolatedPages, len(isolatedBanners), len(prizeBoxIDs), raw.Language)
}

// The box page's redirect keeps a language only when the path has one, and a
// notice title's "On Now" or "Updated" is dropped from a summon's title.
func TestBoxRedirectLanguageAndNoticeTitleSuffixes(t *testing.T) {
	if got := webLanguage("/web/gacha/box"); got != "en" {
		t.Errorf("no language segment: %q", got)
	}
	if got := webLanguage("/web/ja/gacha/box"); got != "ja" {
		t.Errorf("ja: %q", got)
	}
	for in, want := range map[string]string{"X Summons On Now": "X Summons", "X Summons Updated": "X Summons", "X Summons": "X Summons"} {
		if got := trimNoticeTitle(in); got != want {
			t.Errorf("%q -> %q", in, got)
		}
	}
}

// A guaranteed ★4 weapon may bring its character. Japan's Rates pages give
// that slot 40% with a character and 60% without, with or without an element.
func TestGuaranteedWeaponKeepsTheUsualSplit(t *testing.T) {
	holder, _ := harness(t)
	c := holder.Get()
	elements := []string{"fire", "water", "wind", "light", "dark"}
	want := map[int32][]int32{506: {0}, 507: {0}, 9505061: {0}, 9505062: {0}, 9505071: {0}, 9505072: {0},
		514001: {1}, 519001: {1}, 522001: {1}, 525001: {1}, 527001: {1}, 533001: {1}, 532001: {5}, 539001: {1, 2, 3, 4, 5},
		9000025: nil, 9000026: nil, 9000027: nil, 9000028: nil, 9000029: nil}
	seen := map[int32]int{}
	for _, e := range c.GachaEntries {
		steps, ok := want[e.GachaId]
		if !ok || e.JapaneseCampaign {
			continue
		}
		for _, p := range e.PricePhases {
			if len(steps) > 0 && steps[0] > 0 && !slices.Contains(steps, p.StepNumber) {
				continue
			}
			r, _ := masterdata.PhaseRuleFor(p.PhaseId)
			if p.FixedCount == 0 {
				continue
			}
			kind, element, narrow := strings.Cut(r.Guar, ":")
			if kind != "r4" && kind != "r4any" || narrow && !slices.Contains(elements, element) {
				t.Errorf("%d step %d: guarantee %q", e.GachaId, p.StepNumber, r.Guar)
				continue
			}
			attr, _ := masterdata.ElementByName(element)
			characters, total := 0.0, 0.0
			for _, v := range japaneseRates(p, c.GachaPool.BannerPools[e.GachaId], c.GachaPool, true) {
				if v.percent == 0 {
					continue
				}
				if v.item.RarityType != model.RaritySSRare || narrow && masterdata.ElementOf(v.item) != attr {
					t.Errorf("%d step %d can give %+v", e.GachaId, p.StepNumber, v.item)
				}
				total += v.percent
				if v.item.PossessionType == int32(model.PossessionTypeCostume) {
					characters += v.percent
				}
			}
			if math.Abs(total-100) > 1e-3 || math.Abs(characters-40) > 1e-3 {
				t.Errorf("%d step %d (%s): %.4f%% characters of %.4f%%", e.GachaId, p.StepNumber, r.Guar, characters, total)
			}
			seen[e.GachaId]++
		}
	}
	for id, steps := range want {
		if seen[id] < max(1, len(steps)) {
			t.Errorf("%d: checked %d phases", id, seen[id])
		}
	}
}
