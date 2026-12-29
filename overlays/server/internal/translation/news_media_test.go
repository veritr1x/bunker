package translation

import (
	"bytes"
	"encoding/json"
	"os"
	"path/filepath"
	"slices"
	"testing"

	"lunar-tear/server/internal/masterdata/memorydb"
)

func TestMamaNewsGlobalMedia(t *testing.T) {
	r := bannerRoots(t)
	for _, lang := range []string{"en", "ko"} {
		addTemplate(t, r, newsCardTemplate(lang).Template, "prm315", make([]byte, 120*61*16))
	}
	// Simulate upgrading from a Global list cache without news entries.
	tr := New(r.asset, r.data, "android")
	cache := filepath.Join(filepath.Dir(tr.buildsDir), "list-cache.json")
	stat, err := os.Stat(tr.listPath)
	if err != nil {
		t.Fatal(err)
	}
	stale, _ := json.Marshal(listInfo{Size: stat.Size(), ModTime: stat.ModTime().UnixNano(), MD5: "old"})
	if err := writeFileAtomic(cache, stale, 0644); err != nil {
		t.Fatal(err)
	}
	tr.Start()
	tr.wait()
	if tr.News == nil || tr.News.Card != 99 || !tr.News.Images[99] || !tr.News.Images[315] {
		t.Fatalf("Global did not rebuild the news cache: %+v", tr.News)
	}
	for _, lang := range []string{"en", "ko"} {
		path := bannerBundlePath(tr.assetsRevision, newsCardTemplate(lang).Template)
		original, err := os.ReadFile(path)
		if err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(path, original[:1], 0600); err != nil {
			t.Fatal(err)
		}
		info, err := readListInfo(tr.listPath, cache, englishTextPrefix)
		if err != nil {
			t.Fatal(err)
		}
		m := tr.newsMedia(info.News)
		if m.Images[315] || m.Card != 99 {
			t.Fatalf("incomplete %s slide accepted: %+v", lang, m)
		}
		if err := os.WriteFile(path, original, 0600); err != nil {
			t.Fatal(err)
		}
		if !tr.newsMedia(info.News).Images[315] {
			t.Fatal("restored slide still missing")
		}
	}
}

func TestMamaNewsGlobalMovieAliases(t *testing.T) {
	dir := t.TempDir()
	tr := &Translator{assetsRevision: dir}
	entries := []Entry{
		{Path: "mv_prm001.mp4", Size: 4},
		{Path: "mv_prm031.mp4", Size: 4},
		{Path: "mv_prm031_en.mp4", Size: 4},
		{Path: "mv_prm031_ko.mp4", Size: 4},
	}
	for _, name := range []string{"mv_prm001.mp4", "mv_prm031.mp4", "mv_prm031_ko.mp4"} {
		if err := writeFileAtomic(filepath.Join(dir, "resources", name), []byte("data"), 0600); err != nil {
			t.Fatal(err)
		}
	}
	if m := tr.newsMedia(entries); !m.Movies[1] || m.Movies[31] {
		t.Fatalf("unrelated locale masked missing movie: %+v", m)
	}
	if err := os.WriteFile(filepath.Join(dir, "info.json"), []byte(`[{"from-name":"mv_prm031_en.mp4","to-name":"mv_prm031_ko.mp4","to-revision":0}]`), 0600); err != nil {
		t.Fatal(err)
	}
	if !tr.newsMedia(entries).Movies[31] {
		t.Fatal("ignored the shared movie")
	}
	if err := os.Remove(filepath.Join(dir, "resources", "mv_prm031_ko.mp4")); err != nil {
		t.Fatal(err)
	}
	if tr.newsMedia(entries).Movies[31] {
		t.Fatal("used a movie with a missing redirect target")
	}
}

func TestMamaNewsMediaSnapshot(t *testing.T) {
	r := bannerRoots(t)
	card := newsCardTemplate("ja")
	addTemplate(t, r, card.Template, "prm315", make([]byte, 120*61*16))
	tr := New(r.asset, r.data, "android")
	tr.UseJapaneseText()
	tr.Start()
	tr.wait()
	if tr.News == nil || tr.News.Card != 99 || !tr.News.Images[99] || !tr.News.Images[315] || !tr.News.Images[316] {
		t.Fatalf("expected original, notice card and map, got %+v", tr.News)
	}
	h := tr.Wrap(next(r))
	_, entries := listOf(t, get(t, h, listURL))
	found := false
	for _, e := range entries {
		if e.Path != card.Path {
			continue
		}
		raw := get(t, h, "/rrrrr/unso-1-assetbundle/"+e.ObjectID+"?generation=1&alt=media")
		b := openBanner(t, raw, e.Path)
		if !bytes.Equal(b.nodes[1].data, newsCardPixels()) || !bytes.Contains(b.nodes[0].data, []byte("prm099")) {
			t.Fatal("bad notice slide")
		}
		found = true
	}
	if !found {
		t.Fatal("card not available to the player")
	}
}

func TestMissingMamaNewsFiles(t *testing.T) {
	dir := t.TempDir()
	tr := &Translator{assetsRevision: dir, japanese: true}
	entries := []Entry{
		{Path: jpNewsPrefix + "118", Size: 7},
		{Path: "mv_prm016.mp4", Size: 7},
		{Path: "mv_prm017_en.mp4", Size: 7},
		{Path: "mv_prm017_ko.mp4", Size: 7},
	}
	file := filepath.Join(dir, "resources", "mv_prm017_ko.mp4")
	if err := os.MkdirAll(filepath.Dir(file), 0755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(file, []byte("content"), 0644); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, "resources", "mv_prm016.mp4"), []byte("cut"), 0644); err != nil {
		t.Fatal(err)
	}
	m := tr.newsMedia(entries)
	if len(m.Images) != 0 || m.Card != 0 || m.Movies[16] || !m.Movies[17] {
		t.Fatalf("wrong available files: %+v", m)
	}
}

func readNews(t *testing.T, path string) ([][8]int64, [][5]int) {
	t.Helper()
	r, err := memorydb.OpenReader(path)
	if err != nil {
		t.Fatal(err)
	}
	defer r.Close()
	news, err := memorydb.ReadFrom[[8]int64](r, "m_dokan")
	if err != nil {
		t.Fatal(err)
	}
	pages, err := memorydb.ReadFrom[[5]int](r, "m_dokan_content_group")
	if err != nil {
		t.Fatal(err)
	}
	return news, pages
}

func TestRealGlobalMamaNews(t *testing.T) {
	path, pack := os.Getenv("BUNKER_TEST_MASTER"), os.Getenv("HOME_STRIPS")
	if path == "" || pack == "" {
		t.Skip("set BUNKER_TEST_MASTER, HOME_STRIPS and ARCHIVE_DUMP")
	}
	dir := t.TempDir()
	tr := &Translator{assetsRevision: dumpRevision(t), bannersDir: filepath.Join(dir, "banners")}
	list := filepath.Join(tr.assetsRevision, "list.bin")
	info, err := readListInfo(list, filepath.Join(dir, "cache.json"), englishTextPrefix)
	if err != nil {
		t.Fatal(err)
	}
	files := map[string][]byte{}
	for _, lang := range []string{"en", "ko"} {
		p := filepath.Join("promotion", lang, "prm218.astc")
		raw, err := os.ReadFile(filepath.Join(pack, p))
		if err != nil {
			t.Fatal(err)
		}
		files["web/bunker/"+filepath.ToSlash(p)] = raw
	}
	tr.banners, err = buildBanners(tr.assetsRevision, list, info.MD5, tr.bannersDir, noticePack(files), nil)
	if err != nil {
		t.Fatal(err)
	}
	media := tr.newsMedia(info.News)
	if media.Card != 99 {
		t.Fatal("expected notice card in English and Korean")
	}
	src, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	healthy, err := memorydb.ClientMaster(src)
	if err != nil {
		t.Fatal(err)
	}
	client, err := memorydb.ClientMasterWithNews(src, media)
	if err != nil || !bytes.Equal(healthy, client) {
		t.Fatalf("complete Global catalog unexpectedly replaced media: %v", err)
	}
	file := filepath.Join(dir, "download.bin.e")
	if err := os.WriteFile(file, client, 0600); err != nil {
		t.Fatal(err)
	}
	runs, pages := readNews(t, file)
	groups := map[int]bool{}
	count := 0
	for _, r := range runs {
		if r[3] < r[4] && r[3] < 4000000000000 {
			groups[int(r[5])] = true
			count++
		}
	}
	if count == 0 {
		t.Fatal("no scheduled Global announcements")
	}
	// Drop every original image and movie, including the anniversary art.
	// Then lose the notice card as well. Never change saves or captions.
	for _, card := range []int{99, 0} {
		empty := &memorydb.MamaNewsMedia{Images: map[int]bool{}, Card: card}
		if card != 0 {
			empty.Images[card] = true
		}
		data, err := memorydb.ClientMasterWithNews(src, empty)
		if err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(file, data, 0600); err != nil {
			t.Fatal(err)
		}
		got, slides := readNews(t, file)
		if len(got) != len(runs) || len(slides) != len(pages) {
			t.Fatal("missing media changed the number of pages")
		}
		for i, r := range runs {
			if card == 0 && r[3] < r[4] && r[3] < 4000000000000 {
				r[4] = r[3]
			}
			if got[i] != r {
				t.Fatalf("wrong window for announcement %d, card %d", r[0], card)
			}
		}
		for i, p := range pages {
			if card != 0 && groups[p[0]] {
				p[2], p[3] = card, 0
			}
			if slides[i] != p {
				t.Fatalf("wrong Global slide %v, want %v", slides[i], p)
			}
		}
	}
	t.Logf("%d Global announcements checked with all media, only a fallback and no media", count)
}

// Exercise the complete Japanese calendar with the player's catalog, not
// just a list of IDs. Allow fuller installations to keep original art.
func TestRealJapaneseMamaNews(t *testing.T) {
	path := os.Getenv("BUNKER_TEST_MASTER_JP")
	if path == "" {
		t.Skip("set BUNKER_TEST_MASTER_JP and ARCHIVE_DUMP")
	}
	dir := t.TempDir()
	tr := &Translator{assetsRevision: dumpRevision(t), bannersDir: filepath.Join(dir, "banners"), japanese: true}
	list := filepath.Join(tr.assetsRevision, "list.bin")
	info, err := readListInfo(list, filepath.Join(dir, "cache.json"), japaneseTextPrefix)
	if err != nil {
		t.Fatal(err)
	}
	tr.banners, err = buildBanners(tr.assetsRevision, list, info.MD5, tr.bannersDir, nil, nil)
	if err != nil {
		t.Fatal(err)
	}
	m := tr.newsMedia(info.News)
	input, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	client, err := memorydb.ClientMasterWithNews(input, m)
	if err != nil {
		t.Fatal(err)
	}
	copyPath := filepath.Join(dir, "client.bin.e")
	if err := os.WriteFile(copyPath, client, 0600); err != nil {
		t.Fatal(err)
	}
	before, orig := readNews(t, path)
	after, pages := readNews(t, copyPath)
	if !slices.Equal(before, after) || len(orig) != len(pages) {
		t.Fatal("changed announcement schedule or page count")
	}
	checked, changed, still := 0, 0, 0
	for _, n := range after {
		if n[2] != 1 || n[3] >= n[4] || n[3] >= 4000000000000 {
			continue
		}
		fixed := false
		for i, p := range pages {
			if p[0] != int(n[5]) {
				continue
			}
			checked++
			if m.Images[p[2]] == m.Movies[p[3]] {
				t.Fatalf("news %d has no unique usable media on page %v", n[0], p)
			}
			o := orig[i]
			if o == p {
				continue
			}
			if o[0] != p[0] || o[1] != p[1] || o[4] != p[4] || m.Images[o[2]] || m.Movies[o[3]] || p[3] != 0 {
				t.Fatalf("unexpected change, news %d: %v -> %v", n[0], o, p)
			}
			fixed = true
			if o[3] != 0 {
				still++
			}
		}
		if fixed {
			changed++
		}
	}
	if checked == 0 || len(m.Movies) == 0 {
		t.Fatal("no Japanese announcements or movies checked")
	}
	t.Logf("%d daily page references, %d announcements repaired, %d missing movies shown as stills", checked, changed, still)

	// Simulate losing the generated bundle as well. Every remaining
	// playable run must resolve, and only runs that needed the card may
	// disappear. No caption, movie or confirmation is fabricated.
	if m.Card == 0 {
		return
	}
	needsCard := map[int]bool{}
	for _, p := range pages {
		if p[2] == m.Card {
			needsCard[p[0]] = true
		}
	}
	delete(m.Images, m.Card)
	m.Card = 0
	without, err := memorydb.ClientMasterWithNews(input, m)
	if err != nil {
		t.Fatal(err)
	}
	noCardPath := filepath.Join(dir, "without-card.bin.e")
	if err := os.WriteFile(noCardPath, without, 0600); err != nil {
		t.Fatal(err)
	}
	runs, remaining := readNews(t, noCardPath)
	if len(runs) != len(before) || len(remaining) != len(orig) {
		t.Fatal("missing fallback changed row counts")
	}
	skipped := 0
	for i, n := range before {
		if n[2] == 1 && n[3] < n[4] && needsCard[int(n[5])] {
			n[4] = n[3]
			skipped++
		}
		if runs[i] != n {
			t.Fatalf("incorrect display interval without fallback, news %d", n[0])
		}
	}
	for i, p := range pages {
		if !needsCard[p[0]] && remaining[i] != p {
			t.Fatalf("losing the fallback changed a playable page: %v", p)
		}
	}
	t.Logf("without the notice card, %d runs bypassed and %d repaired using their own pictures", skipped, changed-skipped)
}
