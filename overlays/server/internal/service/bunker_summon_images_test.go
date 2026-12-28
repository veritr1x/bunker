package service

import (
	"bytes"
	"crypto/md5"
	"fmt"
	"image"
	"image/color"
	"image/png"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"testing"

	"golang.org/x/image/webp"

	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/translation"
	"lunar-tear/server/mobile/unityasset"
)

func TestBonusSummonImages(t *testing.T) {
	thumb, scene, logo, panel := strings.Repeat("a", 64), strings.Repeat("b", 64), strings.Repeat("c", 64), strings.Repeat("d", 64)
	n := &notice{Asset: "limited_80", Title: "Bonus Summons", Thumb: thumb,
		Body: fmt.Sprintf(`<img class="scene" alt="" src="img/%s.webp"><img class="headline" alt="Bonus Summons" src="img/%s.webp">
			<img src="img/%s.webp"><details class="summon-panels"><img alt="Bonus Summons" src="img/%s.webp"></details>`, scene, logo, thumb, panel)}
	s := &Notices{loaded: true, jpOnly: map[int32]*notice{80: n}}
	e := store.GachaCatalogEntry{JapaneseCampaign: true, GachaId: 80, BannerAssetName: "limited_80"}
	images := s.SummonImages([]store.GachaCatalogEntry{e})
	if len(images) != 4 || images["limited_80)banner"] != thumb || images["limited_80)title_logo"] != logo ||
		images["limited_80)mom_banner"] != scene || images["limited_80)appeal)0001"] != panel {
		t.Fatalf("wrong Bonus Summons images: %v", images)
	}
	closed, native, wrong := e, e, e
	closed.EndDatetime, native.JapaneseCampaign, wrong.BannerAssetName = 1, false, "limited_81"
	if len(s.SummonImages([]store.GachaCatalogEntry{closed, native, wrong})) != 0 {
		t.Fatal("gave an unrelated or closed summon the Bonus Summons images")
	}
}

func TestLegacyLuckyBagArticles(t *testing.T) {
	for volume := int32(1); volume <= 3; volume++ {
		id := 9100124 + volume
		entry := store.GachaCatalogEntry{GachaId: id, JapaneseCampaign: true, BannerAssetName: fmt.Sprintf("limited_%d", 124+volume)}
		old := fmt.Sprintf("Paid-Only New Year's Lucky Bag Summons Vol. %d", volume)
		n := notice{Id: japaneseInfoBase + id, Asset: entry.BannerAssetName, Title: old, Body: old + " / " + old}
		mismatch := n
		mismatch.Asset = "limited_99"
		normalizeGrabBag(&mismatch)
		if mismatch.Title != old || mismatch.Body != n.Body {
			t.Fatal("changed mismatched article")
		}
		normalizeGrabBag(&n)
		title, _, _ := masterdata.JapaneseTerms(entry)
		if title != fmt.Sprintf("Paid-Only New Year's Grab Bag Summons Vol. %d", volume) || n.Title != title || n.Body != title+" / "+title {
			t.Fatalf("volume %d does not match catalogue: %q", volume, n.Title)
		}
	}
}

// Use the shipped pack and an unmodified Android revision. Decode the actual
// bytes returned to Unity, including both Global languages and all step panels.
func TestRealRegionalSummonImages(t *testing.T) {
	dump, pack := os.Getenv("ARCHIVE_DUMP"), os.Getenv("BUNKER_TEST_NOTICES")
	if dump == "" || pack == "" {
		t.Skip("set ARCHIVE_DUMP and BUNKER_TEST_NOTICES for the Android resource check")
	}
	s := NewNotices(pack, nil)
	if !s.load() {
		t.Fatal("could not load notices")
	}
	defer s.zip.Close()
	var campaigns []store.GachaCatalogEntry
	for id, n := range s.jpOnly {
		entry := store.GachaCatalogEntry{JapaneseCampaign: true, GachaId: id, BannerAssetName: n.Asset}
		if s.japaneseNotice(entry) != n {
			title, _, _ := masterdata.JapaneseTerms(entry)
			t.Errorf("notice %d (%s) rejected: title %q, catalogue %q", n.Id, n.Asset, n.Title, title)
		}
		campaigns = append(campaigns, entry)
	}
	images := s.SummonImages(campaigns)
	if len(campaigns) != 26 || len(images) != 117 {
		t.Fatalf("%d offers, %d images", len(campaigns), len(images))
	}
	checkSummonBundles(t, s, dump, images, []string{"en", "ko"})
}

func TestOptionalJapaneseImages(t *testing.T) {
	dump, pack := os.Getenv("ARCHIVE_DUMP"), os.Getenv("BUNKER_TEST_NOTICES")
	if dump == "" || pack == "" {
		t.Skip("requires a local Android revision and notice pack")
	}
	s := NewNotices(pack, nil)
	if !s.load() {
		t.Fatal("notice pack")
	}
	defer s.zip.Close()
	var entries []store.GachaCatalogEntry
	for _, id := range []int32{69, 81, 101, 102, 103, 104, 105, 518001, 54, 131, 508001, 520001, 521001} {
		key := fmt.Sprintf("limited_%d", id)
		if id >= 500000 {
			key = fmt.Sprintf("step_up_%d", id)
		}
		e := store.GachaCatalogEntry{GachaId: id, BannerAssetName: key, JapaneseCampaign: true}
		entries = append(entries, e)
		e.EndDatetime = 1
		if len(s.SummonImages([]store.GachaCatalogEntry{e})) != 0 {
			t.Fatal("closed art", key)
		}
	}
	images := s.SummonImages(entries)
	if len(images) != 71 {
		t.Fatal("incomplete optional art", len(images))
	}
	checkSummonBundles(t, s, dump, images, []string{"en", "ja", "ko"})
}

// The Unity sprite writer requires NRGBA. A lossy WebP can preview correctly
// in a browser but never reach the carousel. Check this even without a dump.
func TestEmbeddedSummonArtwork(t *testing.T) {
	parts, _ := optionalImageIndex()
	if parts[masterdata.AllInOneAsset+")appeal)0001"] == "" {
		t.Fatal("missing All in One panel")
	}
	s := &Notices{loaded: true}
	for part, hash := range parts {
		data, err := s.PackFile("img/" + hash + ".webp")
		if err != nil {
			t.Fatalf("%s: %v", part, err)
		}
		img, err := webp.Decode(bytes.NewReader(data))
		if err != nil {
			t.Fatalf("%s: %v", part, err)
		}
		if _, ok := img.(*image.NRGBA); !ok || img.Bounds().Dx() > 700 || img.Bounds().Dy() > 512 {
			t.Errorf("%s: need lossless artwork within 700x512, got %T %v", part, img, img.Bounds())
		}
	}
}

func TestAllInOneSummonImages(t *testing.T) {
	dump := os.Getenv("ARCHIVE_DUMP")
	if dump == "" {
		t.Skip("set ARCHIVE_DUMP for the Android resource check")
	}
	s := &Notices{loaded: true}
	images := s.SummonImages([]store.GachaCatalogEntry{{GachaId: masterdata.AllInOneID}})
	checkSummonBundles(t, s, dump, images, []string{"en", "ja", "ko"})
}

func checkSummonBundles(t *testing.T, s *Notices, dump string, images map[string]string, languages []string) {
	t.Helper()
	root := t.TempDir()
	parent := filepath.Join(root, "assets", "revisions")
	if err := os.MkdirAll(parent, 0755); err != nil {
		t.Fatal(err)
	}
	link := filepath.Join(parent, "0")
	if runtime.GOOS == "windows" {
		// Directory junctions don't require Windows' symlink privilege.
		cmd := exec.Command("powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
			"$ErrorActionPreference = 'Stop'; New-Item -ItemType Junction -Path $env:TEST_REVISION -Target $env:ARCHIVE_DUMP | Out-Null")
		cmd.Env = append(os.Environ(), "TEST_REVISION="+link, "ARCHIVE_DUMP="+dump)
		if out, err := cmd.CombinedOutput(); err != nil {
			t.Fatalf("link test revision: %v: %s", err, out)
		}
	} else if err := os.Symlink(dump, link); err != nil {
		t.Fatal(err)
	}
	tr := translation.New(root, t.TempDir(), "android")
	tr.UseNoticePack(s.PackFile)
	tr.UseSummonImages(images)
	tr.Start()
	list, err := os.ReadFile(filepath.Join(dump, "list.bin"))
	if err != nil {
		t.Fatal(err)
	}
	h := tr.Wrap(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if !strings.HasPrefix(r.URL.Path, "/v1/list/") {
			t.Fatalf("asset not served: %s", r.URL.Path)
		}
		w.Write(list)
	}))
	get := func(path string) []byte {
		w := httptest.NewRecorder()
		h.ServeHTTP(w, httptest.NewRequest("GET", path, nil))
		if w.Code != 200 {
			t.Fatalf("%s returned %d", path, w.Code)
		}
		return w.Body.Bytes()
	}
	revision, entries, err := translation.ParseList(get("/v1/list/300116832/1817"))
	if err != nil || revision <= 1817 {
		t.Fatalf("list revision %d: %v", revision, err)
	}
	byPath := map[string]translation.Entry{}
	for _, e := range entries {
		if _, exists := byPath[e.Path]; exists && strings.HasPrefix(e.Path, "ui)gacha)") {
			t.Fatalf("duplicate summon image in served list: %s", e.Path)
		}
		byPath[e.Path] = e
	}
	for part, hash := range images {
		data, err := s.PackFile("img/" + hash + ".webp")
		if err != nil {
			t.Fatal(err)
		}
		img, err := webp.Decode(bytes.NewReader(data))
		if err != nil {
			t.Fatal(err)
		}
		paths := []string{}
		if part == "bunker_all)ch031001_gacha" {
			paths = append(paths, "ui)costume)ch031001)ch031001_gacha")
		} else {
			for _, lang := range languages {
				paths = append(paths, "ui)gacha)"+lang+")"+part)
			}
		}
		for _, path := range paths {
			e, ok := byPath[path]
			if !ok {
				t.Fatalf("missing %s", path)
			}
			raw := get("/rrrrr/unso-1-assetbundle/" + e.ObjectID + "?alt=media")
			if uint64(len(raw)) != e.Size || fmt.Sprintf("%x", md5.Sum(raw)) != e.MD5 {
				t.Fatalf("bad index for %s", path)
			}
			plain, err := unityasset.Unmask(raw, path)
			if err != nil {
				t.Fatal(err)
			}
			b, err := unityasset.ParseBundle(plain)
			if err != nil {
				t.Fatal(err)
			}
			textures, err := b.Textures()
			if err != nil || len(textures) != 1 {
				t.Fatalf("bad texture for %s: %v", path, err)
			}
			got, want := textures[0].RGBA, img.(*image.NRGBA).Pix
			switch part {
			case "step_up_500001)appeal)0003", "step_up_504001)appeal)0001", "step_up_504001)appeal)0002":
				if textures[0].Width != 700 || textures[0].Height != 370 || bytes.Equal(got, want) {
					t.Fatalf("missing translated reward art on %s", path)
				}
				for y := range 370 {
					start := y * 700 * 4
					if !bytes.Equal(got[start:start+390*4], want[start:start+390*4]) {
						t.Fatalf("changed translated text on %s", path)
					}
				}
			default:
				if !bytes.Equal(got, want) {
					t.Fatalf("%s differs from the notice", path)
				}
			}
		}
	}
}

// Calendar and Content show campaign_art's card where the game shows the
// embedded banner. Remaking one without the other leaves the old summon there.
func TestCampaignCardsMatchBanners(t *testing.T) {
	cards, _ := filepath.Glob("../../../app/campaign_art/*.png")
	if len(cards) == 0 {
		t.Skip("requires the repository's campaign art")
	}
	matched := 0
	for _, path := range cards {
		name := strings.TrimSuffix(filepath.Base(path), ".png")
		data, err := optionalArt.ReadFile("optional_art/" + name + "-banner.webp")
		if err != nil {
			continue // another folder supplies this banner
		}
		banner, err := webp.Decode(bytes.NewReader(data))
		if err != nil {
			t.Fatal(name, err)
		}
		file, err := os.ReadFile(path)
		if err != nil {
			t.Fatal(err)
		}
		card, err := png.Decode(bytes.NewReader(file))
		if err != nil || card.Bounds() != banner.Bounds() {
			t.Fatal(name, err, "size")
		}
		for y := range card.Bounds().Dy() {
			for x := range card.Bounds().Dx() {
				if color.NRGBAModel.Convert(card.At(x, y)) != color.NRGBAModel.Convert(banner.At(x, y)) {
					t.Fatalf("%s: the card differs from the banner at %d,%d", name, x, y)
				}
			}
		}
		matched++
	}
	if matched < 7 {
		t.Fatal("cards checked", matched)
	}
}
