package service

import (
	"archive/zip"
	"encoding/json"
	"fmt"
	"html"
	"io"
	"log"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"sync"

	"lunar-tear/server/internal/bunkertext"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/store"
)

// Notices serves the game's Notices screen (/information/) from Bunker's
// notice pack: a zip holding notices.json and img/<key>.webp, built from the
// official notices recovered from archives. The game opens /information/ for
// the list and /information/?informationId=N for one notice. Notices appear
// once the game clock reaches their publish date. With the Original calendar
// the clock runs in the loop's dates and the notices keep the live service's,
// so each comes out when the loop reaches its date moved into the loop
// (UseCalendar), as it did in the live game.
type Notices struct {
	path string
	now  func() int64
	// offset: how far the calendar moved the live service's dates into this
	// loop; view: how far the original-dates view moves them back (gametime).
	offset, view func() int64

	mu     sync.Mutex
	loaded bool
	zip    *noticeArchive
	files  map[string]*zip.File
	list   []*notice
	byID   map[int32]*notice
	jpOnly map[int32]*notice // opt-in articles keyed by summon ID, never replayed
	gacha  map[int32]int32   // summon -> its notice
	summon map[int32][]int32 // notice -> its summons
	linked map[int32][]int32 // notice -> summons the catalog links to it (LinkSummons)
}

// packLinkFixes corrects summon links the published notice pack gets wrong
// (the pack never replaces a link, so they are fixed as it loads):
//   - 416, Abstract Ruler Summons: notice 733, not its paid twin's 734.
//   - 428, Subjugation Conquest Summons (Nov. 3-13, 2022): notice 801, not
//     839, Paid Only: Yuletide Snowfall (438) from Nov. 29.
//
// Their notices then offer only their own summons' details.
var packLinkFixes = map[int32]int32{416: 733, 428: 801}

// LinkSummons adds the summons the catalog links to a notice (summon ->
// notice), so their notice offers their Summons Details as well.
func (s *Notices) LinkSummons(links map[int32]int32) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.linked = map[int32][]int32{}
	for g, n := range links {
		s.linked[n] = append(s.linked[n], g)
	}
	for _, ids := range s.linked {
		sort.Slice(ids, func(i, j int) bool { return ids[i] < ids[j] })
	}
}

type notice struct {
	Id         int32  `json:"id"`
	Type       int32  `json:"type"`
	Title      string `json:"title"`
	Publish    int64  `json:"publish"`
	Postscript int64  `json:"postscript"`
	Thumb      string `json:"thumb"`
	Body       string `json:"body"`
	Asset      string `json:"asset"`
}

// The archive kept a single article per campaign. Give each
// restored volume its own terms and Details link, using the original date.
func (s *Notices) addFestivalVolumes(links map[string]int32) {
	if links == nil {
		return
	}
	const feb = "Each volume includes one free ten-draw. Further draws cost 300 gems for one or 3,000 gems for ten. Premium summon tickets are accepted. All three volumes share the same medals."
	const aug = "Only the listed limited-time costumes can appear as four-star characters. Use premium summon tickets or spend 300 gems for one draw or 3,000 gems for ten. Exchange 150 medals from any of the three volumes for a limited costume."
	const rates = " The four-star rate is doubled. Each ten-draw guarantees at least one three-star or higher result."
	if first := s.byID[1509000082]; first != nil {
		first.Body = strings.Replace(first.Body, "Can be used 1 time per day.", feb+rates, 1)
	}
	if first := s.byID[1500000195]; first != nil {
		first.Body = "<section><h3>Four-star characters</h3><p>Levania, Noelle and Argo</p><p>" + aug + rates + "</p></section>" + first.Body
	}
	for _, v := range []struct {
		id, first           int32
		asset, group, terms string
	}{
		{140, 1509000082, "limited_140", "Noelle, Fio, Lars and 063y", feb + rates},
		{141, 1509000082, "limited_141", "Akeha, Griff, Argo and F66x", feb + rates},
		{196, 1500000195, "limited_196", "Yuletide Girl, Celebratory Witch, Celebratory Captain and New Year's Prisoner", aug + rates},
		{197, 1500000195, "limited_197", "New Year's Exile, Celebratory Exile, Celebratory Hunter, Yuletide Assassin and Celebratory Gunman", aug + rates},
		{512001, 1500513001, "step_up_513001", "2P, Fio and Akeha in their crossover costumes",
			"Each step costs 3,000 paid gems for ten draws. Every four-star result is one of these three costumes. Step five guarantees one. Complete the five steps once per volume. Each step awards ten Automata Crossover shards and two Zenith’s Brilliance pieces."},
	} {
		first := s.byID[v.first]
		id := 1500000000 + v.id
		key := strconv.Itoa(int(v.id))
		if first == nil || s.byID[id] != nil || links[key] != 0 {
			continue
		}
		n := &notice{Id: id, Type: 3, Title: masterdata.SummonTitle(v.asset), Publish: first.Publish}
		n.Body = "<section><h3>Four-star characters</h3><p>" + html.EscapeString(v.group) + "</p><h3>Summons details</h3><p>" + html.EscapeString(v.terms) + "</p></section>"
		s.list = append(s.list, n)
		s.byID[id] = n
		links[key] = id
	}
}

// The two home articles cover all five elements. Give each restored
// banner its own detail link, without duplicating the campaign in News.
func (s *Notices) addElementalDetails(links map[string]int32) {
	if links == nil {
		return
	}
	for _, v := range []struct {
		id, campaign int32
		weapons      string
	}{
		{72, 1500000071, "Silversnow Fang and Bloodroot Vase"},
		{73, 1500000071, "Three-Wing Sword, Blade of Judgment and Wretched Blade"},
		{74, 1500000071, "Cryptolith Staff, Stratocratic Providence, Type-4O Fists and Core Half-Pike"},
		{75, 1500000071, "Antinomy Sword, Cruel Adoration and Outlaw's Gun"},
		{87, 1509000011, "Si'F-06, Bloodroot Vase, Silversnow Fang and Woundcloak Gun"},
		{88, 1509000011, "Iron Abandonment, Three-Wing Sword, Blade of Judgment and Wretched Blade"},
		{89, 1509000011, "Cryptolith Staff, Stratocratic Providence, Type-4O Fists and Core Half-Pike"},
		{90, 1509000011, "Aloof Gauntlets, Antinomy Sword, Cruel Adoration and Outlaw's Gun"},
	} {
		base := s.byID[v.campaign]
		key := strconv.Itoa(int(v.id))
		id := 1500000000 + v.id
		if base == nil || s.byID[id] != nil || links[key] != 0 {
			continue
		}
		title := masterdata.SummonTitle("limited_" + key)
		body := "<section><h3>Featured character weapons</h3><p>" + html.EscapeString(v.weapons) +
			"</p><h3>Summons details</h3><p>Spend 300 gems for one draw or 3,000 gems for ten. Each ten guarantees at least one three-star or higher weapon. Other elements can also appear.</p></section>"
		s.byID[id] = &notice{Id: id, Type: 3, Title: title, Publish: base.Publish, Body: body}
		links[key] = id
	}
}

// Recovered panels have no independent Global articles in the notice pack.
func (s *Notices) addDailyPanelDetails(links map[string]int32) {
	if links == nil {
		return
	}
	for _, row := range []struct {
		id   int32
		body string
	}{
		{162, "One free standalone weapon per day, three stars or higher. No character weapons or individual rate-ups. Resets at midnight PST."},
		{499, "Volume 1 covers The Girl and the Monster for four-star character results. Volume 2 begins May 14."},
		{500, "Volume 2 covers The Sun and the Moon for four-star character results."},
	} {
		key := fmt.Sprint(row.id)
		id := 1500000000 + row.id
		if links[key] != 0 || s.byID[id] != nil {
			continue
		}
		body := row.body
		published := int64(1647331200000)
		if row.id != 162 {
			published = 1683684000000
			body += " One free ten-draw per day, up to 110 draws shared by both volumes. A four-star character is not guaranteed. The last draw is three stars or higher."
		}
		s.byID[id] = &notice{Id: id, Type: 3, Title: masterdata.SummonTitle("limited_" + key), Publish: published, Body: "<section><p>" + body + "</p></section>"}
		links[key] = id
	}
}

// The free festival has a distinct stock counter and no surviving article.
func (s *Notices) addFreeFestivalDetails(links map[string]int32) {
	const id = 1500000065
	if links == nil || links["65"] != 0 || s.byID[id] != nil {
		return
	}
	s.byID[id] = &notice{Id: id, Type: 3, Title: masterdata.SummonTitle("limited_65"), Publish: 1629338400000,
		Body: "<section><h3>Half-Year Anniversary</h3><p>One free ten-draw per save. Four-star results have double their usual rate. Celebratory Argo, Gayle, Griff and Noelle each have the same chance as any other four-star character.</p>" +
			"<p>Receive ten Half-Year Anniversary shards for the shared exchange. This free draw does not use the gem summons.</p>" +
			"<p>The tenth draw is three stars or higher. See Rates for the selection.</p></section>"}
	links["65"] = id
}

// #411 has its own art and activation text but no surviving Global
// article. Keep the purchase terms on the summon's info page.
func (s *Notices) addEarlyJumpstartDetails(links map[string]int32) {
	const id = 1500000411
	if links == nil || links["411"] != 0 || s.byID[id] != nil {
		return
	}
	s.byID[id] = &notice{Id: id, Type: 3, Title: masterdata.SummonTitle("limited_411"), Publish: 1662688800000,
		Body: "<section><h3>48-hour summons</h3><p>One ten-draw for 3,000 paid gems. The tenth slot guarantees a four-star character with their weapon. You also receive 50 Skip Tickets. No character or weapon has a featured rate.</p>" +
			"<p>Summer Witch Saryu can appear in the tenth slot. See Rates for the full selection.</p></section>"}
	links["411"] = id
}

// The original limited_9017 panel names four-star Gayle and shows both
// costumes. An earlier version advertised the event reward.
func correctHunterNotice(n *notice) {
	if n.Id != 1509000059 || n.Title != "Guardian Hunter Summons" {
		return
	}
	head, rest, found := strings.Cut(n.Body, "<h4>Characters</h4>")
	_, tail, end := strings.Cut(rest, "</section>")
	if !found || !end || !strings.Contains(rest, "Gayle (Guardian Hunter)") {
		return
	}
	n.Title = "Hunter Summons"
	n.Body = strings.ReplaceAll(head, "Guardian Hunter Summons", n.Title) +
		`<h4>Characters</h4><p>★★★★ Gayle (Bloody Hunter) — Three-Wing Sword</p>` +
		`<p>★★★★ Gayle (Abstract Hunter) — Wretched Blade</p></section>` + tail
}

// Correct only the affected pages in the pinned pack. The old exchange
// shortcuts for Pure Hills and Town of Deceit named unrelated currencies.
// Both July Chamber of Prayer banners inherited March's weapon table.
func correctEventRewards(n *notice) {
	switch n.Id {
	case 1600000036:
		n.Body = strings.ReplaceAll(n.Body, "City of Discontent Medals", "Replicant Medals")
	case 1600000328:
		n.Body = strings.ReplaceAll(n.Body, "Seat of Shadow Medals", "Replicant Medals")
	case 1600000132, 1600000376:
		n.Body = strings.ReplaceAll(n.Body, "Subjugation Battle Coins", "Town of Deceit Medals")
	case 1600000424, 1600000425:
		// GL 20220728183142. The first weapon grants Bronze only. The
		// others grant every tier dropped at the chosen difficulty.
		head, table, ok := strings.Cut(n.Body, "<tbody>")
		rows, tail, end := strings.Cut(table, "</tbody>")
		if !ok || !end || !strings.Contains(rows, "Cryptolith Spear") {
			return
		}
		n.Body = head + `<tbody>
<tr><th>Muguet Lumière</th><td>Bronze</td><td>+1</td><td>+3</td><td>+5</td><td>+7</td><td>+10</td></tr>
<tr><th>Hungering Arms</th><td rowspan="3">All tiers dropped by the quest</td><td rowspan="3">+5</td><td rowspan="3">+11</td><td rowspan="3">+17</td><td rowspan="3">+23</td><td rowspan="3">+30</td></tr>
<tr><th>Aloof Bullet</th></tr>
<tr><th>Snakeheart Blade</th></tr>
</tbody>` + tail
	}
}

// UseCalendar sets the calendar's offset and the original-dates view offset
// (gametime.CalendarOffset, gametime.ViewOffset); without it both are 0.
func (s *Notices) UseCalendar(offset, view func() int64) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.offset, s.view = offset, view
}

// original is the game clock in the live service's dates, which the notices
// keep; shown moves a notice's date to the one the game shows.
func (s *Notices) original() int64 {
	s.mu.Lock()
	offset := s.offset
	s.mu.Unlock()
	if offset == nil {
		return s.now()
	}
	return s.now() - offset()
}

func (s *Notices) shown(ms int64) int64 {
	s.mu.Lock()
	offset, view := s.offset, s.view
	s.mu.Unlock()
	if offset != nil {
		ms += offset()
	}
	if view != nil {
		ms -= view()
	}
	return ms
}

// sortTime is when the notice last changed as of now: its postscript once
// the game clock has reached it, else its publish date.
func (n *notice) sortTime(now int64) int64 {
	if n.Postscript > n.Publish && n.Postscript <= now {
		return n.Postscript
	}
	return n.Publish
}

// NoticePackPath finds the notice pack under assetRoot: notices/notices.zip,
// or else the place notices/source.txt names (a zip and the folder inside it
// holding the pack: the Android launcher points at assets/notices/ in the
// game's own APK rather than copying it out).
func NoticePackPath(assetRoot string) string {
	dir := filepath.Join(assetRoot, "notices")
	copied := filepath.Join(dir, "notices.zip")
	if _, err := os.Stat(copied); err == nil {
		return copied
	}
	if b, err := os.ReadFile(filepath.Join(dir, "source.txt")); err == nil {
		lines := strings.Split(strings.TrimSpace(string(b)), "\n")
		archive := strings.TrimSuffix(lines[0], "\r")
		if archive != "" {
			if len(lines) > 1 && strings.TrimSpace(lines[1]) != "" {
				return archive + "!" + strings.TrimSpace(lines[1])
			}
			return archive
		}
	}
	return copied
}

// NewNotices serves the pack at path ("file.zip", or "file.zip!folder/" for a
// pack inside a larger zip); now gives the game clock in Unix ms.
func NewNotices(path string, now func() int64) *Notices {
	return &Notices{path: path, now: now}
}

type noticeArchive struct {
	*zip.Reader
	io.Closer
}

func openNoticeArchive(name string) (*noticeArchive, error) {
	f, err := openAssetFile(name)
	if err != nil {
		return nil, err
	}
	info, err := f.Stat()
	if err != nil {
		f.Close()
		return nil, err
	}
	reader, err := zip.NewReader(f, info.Size())
	if err != nil {
		f.Close()
		return nil, err
	}
	return &noticeArchive{reader, f}, nil
}

// load opens the pack on first use. A missing or broken pack is retried on
// the next request, so a pack copied in later is picked up.
func (s *Notices) load() bool {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.loaded {
		return true
	}
	// A standalone pack or its parent directory may itself contain '!'.
	// Try the literal filename first, then each possible archive boundary.
	archive := s.path
	prefix := ""
	z, err := openNoticeArchive(archive)
	for err != nil {
		i := strings.LastIndexByte(archive, '!')
		if i < 0 {
			break
		}
		archive, prefix = s.path[:i], s.path[i+1:]
		z, err = openNoticeArchive(archive)
	}
	if err != nil {
		return false
	}
	files := map[string]*zip.File{}
	for _, f := range z.File {
		if name, ok := strings.CutPrefix(f.Name, prefix); ok {
			files[name] = f
		}
	}
	var index struct {
		Notices []*notice        `json:"notices"`
		JPOnly  []*notice        `json:"jpOnly"`
		Gacha   map[string]int32 `json:"gacha"`
	}
	if f := files["notices.json"]; f != nil {
		if r, err := f.Open(); err == nil {
			err = json.NewDecoder(r).Decode(&index)
			r.Close()
			if err != nil {
				log.Printf("[Notices] %s: %v", s.path, err)
			}
		}
	}
	if len(index.Notices) == 0 {
		z.Close()
		return false
	}
	s.zip, s.files, s.list = z, files, index.Notices
	s.byID = make(map[int32]*notice, len(index.Notices))
	for _, n := range index.Notices {
		correctEventRewards(n)
		correctHunterNotice(n)
		s.byID[n.Id] = n
	}
	s.addFestivalVolumes(index.Gacha)
	s.addElementalDetails(index.Gacha)
	s.addEarlyJumpstartDetails(index.Gacha)
	s.addFreeFestivalDetails(index.Gacha)
	s.addDailyPanelDetails(index.Gacha)
	sort.SliceStable(s.list, func(i, j int) bool { return s.list[i].Publish > s.list[j].Publish })
	s.gacha, s.summon = map[int32]int32{}, map[int32][]int32{}
	for k, v := range index.Gacha {
		if id, err := strconv.Atoi(k); err == nil {
			if fixed, ok := packLinkFixes[int32(id)]; ok {
				v = fixed
			}
			s.gacha[int32(id)] = v
			s.summon[v] = append(s.summon[v], int32(id))
		}
	}
	for _, ids := range s.summon {
		sort.Slice(ids, func(i, j int) bool { return ids[i] < ids[j] })
	}
	s.jpOnly = make(map[int32]*notice, len(index.JPOnly))
	for _, n := range index.JPOnly {
		if n != nil && n.Id > japaneseInfoBase && n.Type == 3 && n.Publish == 0 && s.byID[n.Id] == nil {
			normalizeGrabBag(n)
			s.jpOnly[n.Id-japaneseInfoBase] = n
		}
	}
	s.loaded = true
	log.Printf("[Notices] %d notices from %s", len(s.list), s.path)
	return true
}

// One synced pack used "Lucky Bag" instead of the English title on the artwork.
// Keep japaneseNotice's strict title check for every other article.
func normalizeGrabBag(n *notice) {
	volume := n.Id - japaneseInfoBase - 9100124
	if volume >= 1 && volume <= 3 && n.Asset == fmt.Sprintf("limited_%d", 124+volume) &&
		n.Title == fmt.Sprintf("Paid-Only New Year's Lucky Bag Summons Vol. %d", volume) {
		n.Title = strings.Replace(n.Title, "Lucky Bag", "Grab Bag", 1)
		n.Body = strings.ReplaceAll(n.Body, "Lucky Bag", "Grab Bag")
	}
}

// PackFile is a file of the notice pack (os.ErrNotExist when it has none),
// for the files Bunker keeps there besides the notices (banners/).
func (s *Notices) PackFile(name string) ([]byte, error) {
	if !s.load() {
		return nil, os.ErrNotExist
	}
	s.mu.Lock()
	f := s.files[name]
	s.mu.Unlock()
	if f == nil {
		_, paths := optionalImageIndex()
		if path, ok := paths[name]; ok {
			return optionalArt.ReadFile(path)
		}
		return nil, os.ErrNotExist
	}
	r, err := f.Open()
	if err != nil {
		return nil, err
	}
	defer r.Close()
	return io.ReadAll(io.LimitReader(r, 16<<20))
}

// GachaNotice is the notice that announced a summon, or 0.
func (s *Notices) GachaNotice(gachaId int32) int32 {
	if !s.load() {
		return 0
	}
	return s.gacha[gachaId]
}

// noticePath matches the Notices pages under the game's language
// (/en/information/), or without one.
var noticePath = regexp.MustCompile(`^(?:/[a-z]{2}(?:-[A-Za-z]+)?)?/information(/.*)?$`)
var noticeImage = regexp.MustCompile(`^/img/([A-Za-z0-9_-]+)\.webp$`)

// IsNoticePath says whether path belongs to the Notices pages.
func IsNoticePath(path string) bool { return noticePath.MatchString(path) }

func (s *Notices) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	m := noticePath.FindStringSubmatch(r.URL.Path)
	if m == nil {
		http.NotFound(w, r)
		return
	}
	if img := noticeImage.FindStringSubmatch(m[1]); img != nil {
		s.serveImage(w, img[1])
		return
	}
	if m[1] != "" && m[1] != "/" {
		http.NotFound(w, r)
		return
	}
	w.Header().Set("Content-Type", "text/html; charset=utf-8")
	w.Header().Set("Cache-Control", "no-store")
	if serveJapanesePage(w, r, s) {
		return
	}
	words := bunkertext.For(noticeLanguage(r.URL.Path))
	if !s.load() {
		w.Write([]byte(noticePage(words, words.T("ingame.notices.title", nil), `<p class="empty">`+say(words, "ingame.notices.not_included", nil)+`</p>`)))
		return
	}
	q := r.URL.Query()
	if id := q.Get("informationId"); id != "" {
		s.serveDetail(w, words, noticeLanguage(r.URL.Path), id, q.Get("tab"))
		return
	}
	s.serveList(w, words, q.Get("tab"))
}

// noticeLanguage is the game's language in a Notices path (/ja/information/: ja), en without one.
func noticeLanguage(path string) string {
	if lang, _, ok := strings.Cut(strings.TrimPrefix(path, "/"), "/"); ok && lang != "information" {
		return panelLanguage(lang)
	}
	return "en"
}

// say is a catalogue text, escaped for HTML text and double-quoted attributes (an apostrophe stays one).
func say(words *bunkertext.Texts, key string, params map[string]string) string {
	return escText.Replace(words.T(key, params))
}

var escText = strings.NewReplacer("&", "&amp;", "<", "&lt;", ">", "&gt;", `"`, "&#34;")

func (s *Notices) serveImage(w http.ResponseWriter, key string) {
	if !s.load() {
		w.WriteHeader(http.StatusNotFound)
		return
	}
	f := s.files["img/"+key+".webp"]
	if f == nil {
		w.WriteHeader(http.StatusNotFound)
		return
	}
	rc, err := f.Open()
	if err != nil {
		w.WriteHeader(http.StatusInternalServerError)
		return
	}
	defer rc.Close()
	w.Header().Set("Content-Type", "image/webp")
	w.Header().Set("Content-Length", strconv.FormatUint(f.UncompressedSize64, 10))
	w.Header().Set("Cache-Control", "max-age=31536000, immutable")
	io.Copy(w, rc)
}

// The game's three tabs: News (everything), Events and Issues.
var noticeTabs = []struct {
	key, label string // label: a catalogue key
	types      map[int32]bool
}{
	{"update", "ingame.notices.tab.news", nil},
	{"event", "ingame.notices.tab.events", map[int32]bool{1: true, 2: true, 3: true, 4: true, 11: true}},
	{"bug", "ingame.notices.tab.issues", map[int32]bool{5: true}},
}

// noticeBadge is the label (a catalogue key) and colour the game gave each notice type.
func noticeBadge(t int32) (string, string) {
	switch t {
	case 1:
		return "ingame.notices.badge.update", "light"
	case 2:
		return "ingame.notices.badge.event", "light"
	case 3:
		return "ingame.notices.badge.summons", "light"
	case 4:
		return "ingame.notices.badge.campaign", "light"
	case 5:
		return "ingame.notices.badge.issue", "red"
	case 6:
		return "ingame.notices.badge.maintenance", "red"
	case 7:
		return "ingame.notices.badge.information", "dark"
	case 9:
		return "ingame.notices.badge.letter", "dark"
	case 11:
		return "ingame.notices.badge.mission", "light"
	}
	return "ingame.notices.badge.other", "dark"
}

func badgeHTML(words *bunkertext.Texts, t int32) string {
	label, tone := noticeBadge(t)
	return `<span class="badge ` + tone + `">` + say(words, label, nil) + `</span>`
}

// dateHTML is the notice's date (and postscript, once now in the live
// service's dates has reached it), each moved by shown to the date the game shows.
func dateHTML(words *bunkertext.Texts, n *notice, now int64, shown func(int64) int64) string {
	if n.Id > japaneseInfoBase && n.Publish == 0 && n.Asset != "" {
		return "JP only"
	}
	s := `<time data-ms="` + strconv.FormatInt(shown(n.Publish), 10) + `"></time>`
	if n.Postscript > 0 && n.Postscript <= now {
		const slot = "\x00"
		post := say(words, "ingame.notices.postscript", map[string]string{"date": slot})
		s += ` <span class="post">` + strings.Replace(post, slot, `<time data-ms="`+strconv.FormatInt(shown(n.Postscript), 10)+`"></time>`, 1) + `</span>`
	}
	return s
}

func tabIndex(key string) int {
	for i, t := range noticeTabs {
		if t.key == key {
			return i
		}
	}
	return 0
}

func tabsHTML(words *bunkertext.Texts, current int) string {
	var b strings.Builder
	b.WriteString(`<nav class="tabs">`)
	for i, t := range noticeTabs {
		cls := ""
		if i == current {
			cls = ` class="on"`
		}
		fmt.Fprintf(&b, `<a%s href="?tab=%s">%s</a>`, cls, t.key, say(words, t.label, nil))
	}
	b.WriteString(`</nav>`)
	return b.String()
}

func (s *Notices) serveList(w http.ResponseWriter, words *bunkertext.Texts, tabKey string) {
	tab := tabIndex(tabKey)
	now := s.original()
	var b strings.Builder
	b.WriteString(tabsHTML(words, tab))
	b.WriteString(`<main class="list">`)
	news, hide := s.japaneseNews(tab)
	var visible []*notice
	for _, n := range s.list {
		if hide[n.Id] {
			continue
		}
		if n.Publish <= now && (noticeTabs[tab].types == nil || noticeTabs[tab].types[n.Type]) {
			visible = append(visible, n)
		}
	}
	sort.SliceStable(visible, func(i, j int) bool { return visible[i].sortTime(now) > visible[j].sortTime(now) })
	shown := 0
	for _, n := range append(news, visible...) {
		shown++
		thumb := ""
		if n.Thumb != "" {
			thumb = `<img class="thumb" loading="lazy" src="img/` + n.Thumb + `.webp" alt="">`
		}
		fmt.Fprintf(&b, `<a class="row" href="?informationId=%d&amp;tab=%s"><div class="row-head">%s<span class="date">%s</span></div><div class="row-body">%s<span class="title">%s</span></div><span class="arrow"></span></a>`,
			n.Id, noticeTabs[tab].key, badgeHTML(words, n.Type), dateHTML(words, n, now, s.shown), thumb, html.EscapeString(n.Title))
	}
	if shown == 0 {
		b.WriteString(`<p class="empty">` + say(words, "ingame.notices.empty", nil) + `</p>`)
	}
	b.WriteString(`</main>`)
	w.Write([]byte(noticePage(words, words.T("ingame.notices.title", nil), b.String())))
}

func (s *Notices) serveDetail(w http.ResponseWriter, words *bunkertext.Texts, lang, id, tabKey string) {
	tab := tabIndex(tabKey)
	v, _ := strconv.Atoi(id)
	n := s.byID[int32(v)]
	now := s.original()
	if n == nil || n.Publish > now {
		w.WriteHeader(http.StatusNotFound)
		w.Write([]byte(noticePage(words, words.T("ingame.notices.title", nil), tabsHTML(words, tab)+`<main><a class="back" href="?tab=`+noticeTabs[tab].key+`" aria-label="`+say(words, "ingame.notices.back", nil)+`"></a><p class="empty">`+say(words, "ingame.notices.unavailable", nil)+`</p></main>`)))
		return
	}
	s.mu.Lock()
	summons := append(append([]int32(nil), s.summon[n.Id]...), s.linked[n.Id]...)
	s.mu.Unlock()
	s.renderNotice(w, words, lang, tab, n, summons)
}

func (s *Notices) renderNotice(w http.ResponseWriter, words *bunkertext.Texts, lang string, tab int, n *notice, summons []int32) {
	now := s.original()
	// Bunker's Summons Details (costs, exchange, pool) for the summons this notice announced.
	var details strings.Builder
	shown := map[int32]bool{}
	for _, g := range summons {
		if shown[g] {
			continue
		}
		shown[g] = true
		fmt.Fprintf(&details, `<a class="other-link-btn" href="/web/%s/gacha-details?gachaId=%d">%s</a>`, lang, g, say(words, "ingame.notices.summons_details", nil))
	}
	body := fmt.Sprintf(`%s<main class="detail"><header><a class="back" href="?tab=%s" aria-label="%s"></a><div class="head-text">%s<h1>%s</h1></div><span class="date">%s</span></header><article>%s%s</article></main>`,
		tabsHTML(words, tab), noticeTabs[tab].key, say(words, "ingame.notices.back", nil), badgeHTML(words, n.Type), html.EscapeString(n.Title), dateHTML(words, n, now, s.shown), details.String(), n.Body)
	w.Write([]byte(noticePage(words, n.Title, body)))
}

// noticePage is a Notices page. Its chrome is in the pack's language; a notice's own words (recovered
// from the live service) stay as they were written, so its article says it is English.
func noticePage(words *bunkertext.Texts, title, body string) string {
	body = strings.Replace(body, "<article>", `<article lang="en">`, 1)
	return `<!DOCTYPE html><html lang="` + html.EscapeString(words.Language()) + `"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no,viewport-fit=cover"><title>` +
		html.EscapeString(title) + `</title><style>` + noticeCSS + `</style></head><body>` + body + `<script>` + noticeJS + `</script></body></html>`
}

// noticeJS shows dates in the device's time zone, as the game did, and opens
// notices in place: the game's web view hands any page load from a tapped
// link to the system browser, so links fetch the next page and swap it in
// (with the page's own history for Back), as the original notice app did.
const noticeJS = `
(function(){
var pad=function(n){return (n<10?'0':'')+n};
var lang=document.documentElement.lang||'en';
function dates(){document.querySelectorAll('time[data-ms]').forEach(function(t){var d=new Date(+t.dataset.ms);
if(lang!=='en'){try{t.textContent=d.toLocaleString(lang,{year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'});return}catch(e){}}
t.textContent=pad(d.getMonth()+1)+'/'+pad(d.getDate())+'/'+d.getFullYear()+' '+pad(d.getHours())+':'+pad(d.getMinutes())})}
function show(url,push,y){
  fetch(url,{cache:'no-store'}).then(function(r){return r.text()}).then(function(text){
    var page=new DOMParser().parseFromString(text,'text/html');
    if(push){history.replaceState({y:window.scrollY,n:(history.state&&history.state.n)||0},'');history.pushState({y:0,n:((history.state&&history.state.n)||0)+1},'',url)}
    document.title=page.title;document.head.innerHTML=page.head.innerHTML;document.body.innerHTML=page.body.innerHTML;dates();window.scrollTo(0,y||0);
  }).catch(function(){});
}
document.addEventListener('click',function(e){
  var a=e.target.closest('a[href]'),b=e.target.closest('[data-informationid]');
  if(a){e.preventDefault();
    if(a.classList.contains('back')&&history.state&&history.state.n>0){history.back();return}
    show(a.getAttribute('href'),true);return}
  if(b&&/^\d+$/.test(b.dataset.informationid))show('?informationId='+b.dataset.informationid,true);
});
window.addEventListener('popstate',function(e){show(location.href,false,e.state&&e.state.y)});
dates();
})();
`

const noticeCSS = `
:root{--ink:#dbd6c5;--dim:#a39c90;--pink:#d29797;--bar:#c1bdae;--bar-ink:#4b4341;--line:#736b68;--panel:#2b2625;--panel-2:#332e2d;--tab:#736b68;--tab-on:#e3dfcc;--bg:#1b1918;color-scheme:dark}
*{box-sizing:border-box}
html,body{margin:0;background:var(--bg);color:var(--ink);font:13px/1.65 "Noto Sans","Hiragino Sans",system-ui,sans-serif;-webkit-text-size-adjust:100%}
a{color:inherit;text-decoration:none}
img{max-width:100%}
.tabs{position:sticky;top:0;z-index:5;display:flex;gap:2px;padding:6px 8px 7px;background:var(--bg);border-bottom:1px solid var(--line)}
.tabs a{flex:1;text-align:center;font-weight:700;font-size:13px;line-height:22px;background:var(--tab);color:#e6e2cf;clip-path:polygon(8px 0,calc(100% - 8px) 0,100% 50%,calc(100% - 8px) 100%,8px 100%,0 50%);box-shadow:inset 0 0 0 1px #b3b0a1}
.tabs a.on{background:var(--tab-on);color:var(--line)}
main{max-width:1000px;margin:0 auto;padding:8px 8px 32px}
.empty{color:var(--dim);text-align:center;margin:48px 0}
.badge{display:inline-block;min-width:112px;padding:0 14px;font-size:11px;font-weight:700;line-height:18px;text-align:center;white-space:nowrap;clip-path:polygon(0 0,calc(100% - 7px) 0,100% 50%,calc(100% - 7px) 100%,0 100%)}
.badge.light{background:#e6dfcf;color:#736b68}
.badge.red{background:var(--pink);color:#362e2d}
.badge.dark{background:#3b3433;color:var(--ink);box-shadow:inset 0 0 0 1px #8a817c}
.row{position:relative;display:block;margin-bottom:6px;padding:4px 26px 8px 6px;background:linear-gradient(135deg,rgba(255,255,255,.03) 25%,transparent 25%,transparent 50%,rgba(255,255,255,.03) 50%,rgba(255,255,255,.03) 75%,transparent 75%) 0 0/24px 24px,var(--panel);border:1px solid #4a4240;border-top-color:#5d5452}
.row:active{filter:brightness(1.15)}
.row-head{display:flex;justify-content:space-between;align-items:center;gap:8px}
.date{color:var(--ink);font-size:11px;white-space:nowrap}
.post{color:var(--pink)}
.row-body{display:flex;gap:10px;align-items:flex-start;margin-top:6px}
.thumb{width:108px;height:55px;object-fit:cover;object-position:left center;border:1px solid #8a817c;flex:none;background:#000}
.title{color:var(--pink);font-weight:700;font-size:14px;line-height:1.4}
.arrow{position:absolute;top:0;right:0;bottom:0;width:16px;background:var(--line)}
.arrow:after{content:"";position:absolute;top:50%;left:4px;width:6px;height:6px;margin-top:-4px;border:solid #e6e2cf;border-width:2px 2px 0 0;transform:rotate(45deg)}
.detail header{display:flex;gap:10px;align-items:flex-start;padding-bottom:10px;margin-bottom:12px;border-bottom:1px solid var(--line)}
.back{display:block;flex:none;width:36px;height:36px;border:2px solid var(--line);outline:1px solid #4b4341;background:#2b2625;position:relative}
.back:after{content:"";position:absolute;left:12px;top:11px;width:10px;height:10px;border:solid var(--ink);border-width:0 0 3px 3px;transform:rotate(45deg)}
main > .back{margin-bottom:8px}
.head-text{flex:1;min-width:0}
h1{margin:4px 0 0;font-size:15px;line-height:1.4;color:var(--ink)}
article{overflow-wrap:anywhere}
article section{margin-bottom:6px}
article p{margin:0 0 8px}
article .info-largeimage{margin:0 0 10px}
article .info-largeimage img{display:block;max-width:100%;width:auto;height:auto;margin:0 auto;border:1px solid #8a817c}
.notice-title-panel{margin:0 0 12px;padding:22px 16px;text-align:center;border:3px double #8a817c;background:linear-gradient(135deg,#332e2d,#1b1918 65%,#3b3433)}
article .notice-title-panel p{font-size:10px;letter-spacing:.24em;margin:0 0 8px;color:var(--dim)}
article .notice-title-panel h2{font-size:20px;line-height:1.4;margin:0;padding:0;border:0}
article img.stand-in{max-width:640px;margin:0 auto}
article h2{text-align:center;font-size:13px;margin:22px 0 12px;padding:2px 0;border-top:1px solid var(--line);border-bottom:1px solid var(--line)}
article h3{position:relative;margin:26px 0 12px;padding:3px 10px 2px 12px;font-size:12px;line-height:16px;background:var(--bar);color:var(--bar-ink)}
article h3:before{content:"";position:absolute;left:0;top:0;bottom:0;width:3px;background:var(--bar-ink)}
article h4{margin:10px 0 6px;padding:0 0 1px 14px;font-size:12px;border-bottom:1px solid #423b3a;position:relative}
article h4:before{content:"";position:absolute;left:1px;top:6px;width:7px;height:7px;background:var(--bar);transform:rotate(45deg)}
article h5{margin:6px 0 4px;font-size:12px;background:var(--bar-ink);border:1px solid var(--line);padding:0 6px}
article h6{margin:4px 0;font-size:11px;border-bottom:1px solid var(--bar-ink)}
article ul{margin:4px 0 8px;padding-left:18px}
.text-red{color:var(--pink)}
.al-center{text-align:center!important}
.holding-period{text-align:center;padding:6px 0 5px;margin:4px 0;background:linear-gradient(90deg,transparent,rgba(115,107,104,.55) 25%,rgba(115,107,104,.55) 75%,transparent)}
.information_table{margin:8px 0 14px;overflow-x:auto}
article table{width:100%!important;table-layout:auto;border-collapse:collapse;font-size:12px}
article th,article td{width:auto!important;overflow-wrap:normal;word-break:normal}
article th{background:var(--bar-ink);color:var(--ink);text-align:left;padding:2px 6px;border:1px solid var(--line)}
article td{border:1px solid var(--line);padding:2px 6px;vertical-align:middle}
article td img,article .weapon_icon,article .coin_icon{vertical-align:middle;max-height:48px}
article .weapon_icon,article .coin_icon{object-fit:contain}
article .gem_icon{width:auto!important;height:16px;vertical-align:-3px}
article img.star,article .star img{width:12px;vertical-align:-1px}
article .status_icon{width:12px;margin-right:4px;vertical-align:-1px}
.attention_content{color:var(--dim);font-size:12px}
.other-link-btn{display:block;width:fit-content;max-width:100%;margin:12px auto;padding:3px 26px;background:#e6dfcf;color:#736b68;font-size:12px;font-weight:700;text-align:center;cursor:pointer;clip-path:polygon(10px 0,calc(100% - 10px) 0,100% 50%,calc(100% - 10px) 100%,10px 100%,0 50%)}
.pickup_character-content,.pickup_weapon-content{border:1px solid var(--line);background:var(--panel-2);margin:8px 0;padding:6px}
.pickup_character-content > div,.pickup_weapon-content > div{display:flex;flex-wrap:wrap;gap:8px}
.pickup_character-chara_image_area{position:relative;flex:0 1 336px}
.pickup_character-status_area{flex:1 1 260px;min-width:0}
.chara_image{background-repeat:no-repeat;background-position:53px 100%;background-size:230px 213px}
.pickup_character-chara_image_area{min-height:300px}
.chara_profile{background:#b3b0a1;border:2px solid var(--line);color:var(--bar-ink);padding:2px 4px}
.character_name{background:var(--line);color:#e6e2cf;padding:0 4px;margin:0 4px;font-size:11px}
.awakening_icon{width:20px;vertical-align:middle}
.switch_button{display:none}
.type-a ul{list-style:none;padding:0;display:flex;flex-wrap:wrap;border-top:1px solid var(--line);border-left:1px solid var(--line)}
.type-a li{width:50%;border-right:1px solid var(--line);border-bottom:1px solid var(--line);padding:0 6px;font-size:11px;display:flex;align-items:center}
.status-value{margin-left:auto}
.skill_profile-block{display:flex;gap:8px;padding:4px 6px;border:1px solid var(--line);border-top:none}
.skill_icon,.skill_icon img{width:32px;height:32px;flex:none}
.skill_detile{flex:1;min-width:0}
.description{font-size:11px;line-height:1.35;color:var(--ink)}
.recast_time{background:var(--line);padding:0 4px;font-size:10px}
.mama_balloon{display:flex;gap:8px;align-items:flex-start;margin:8px 0}
.mama_img{width:56px;flex:none}
.balloon{background:#e6dfcf;color:var(--bar-ink);padding:6px 10px;border-radius:10px}
`

var (
	activeNoticesMu sync.RWMutex
	activeNotices   *Notices
)

// SetNotices makes summons link to their notices from this pack (nil: none).
func SetNotices(n *Notices) {
	activeNoticesMu.Lock()
	activeNotices = n
	activeNoticesMu.Unlock()
}

// summonNoticeHTML links Summons Details (the summon's "i" page) to the
// summon's notice, opened in place like the notices themselves; "" if none.
func summonNoticeHTML(words *bunkertext.Texts, lang string, entry store.GachaCatalogEntry) string {
	id := summonNotice(entry)
	activeNoticesMu.RLock()
	n := activeNotices
	activeNoticesMu.RUnlock()
	if id == 0 || n == nil {
		return ""
	}
	title := n.Title(id)
	if title == "" {
		return ""
	}
	return fmt.Sprintf(`<p><a class="notice-link" href="/%s/information/?informationId=%d">%s</a></p><script>%s</script>`,
		lang, id, say(words, "ingame.summons.notice", map[string]string{"title": title}), noticeJS)
}

// Title is a notice's title, or "" if the pack doesn't have it.
func (s *Notices) Title(id int32) string {
	if !s.load() {
		return ""
	}
	if id > japaneseInfoBase && s.jpOnly[id-japaneseInfoBase] != nil && bunkerHolder != nil {
		if entry := findCatalogEntry(bunkerHolder.Get().GachaEntries, id-japaneseInfoBase); entry != nil {
			if article := s.japaneseNotice(*entry); article != nil {
				return article.Title
			}
		}
	}
	if n := s.byID[id]; n != nil {
		return n.Title
	}
	return ""
}

// summonNotice is the notice id the game opens from a summon's page.
func summonNotice(entry store.GachaCatalogEntry) int32 {
	if entry.JapaneseCampaign || entry.GachaId == masterdata.AllInOneID {
		return japaneseInfoBase + entry.GachaId
	}
	if entry.InformationId != 0 {
		return entry.InformationId
	}
	activeNoticesMu.RLock()
	n := activeNotices
	activeNoticesMu.RUnlock()
	if n == nil {
		return 0
	}
	return n.GachaNotice(entry.GachaId)
}
