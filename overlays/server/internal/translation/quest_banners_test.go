package translation

import (
	"archive/zip"
	"bytes"
	"crypto/md5"
	"fmt"
	"image"
	"image/draw"
	"image/png"
	"io/fs"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"testing"

	xdraw "golang.org/x/image/draw"

	"lunar-tear/server/mobile/unityasset"
)

func TestRecordPosterFromPack(t *testing.T) {
	const name = "event_banner_518.png"
	const member = "web/bunker/banners/ja/" + name
	embedded, err := questArt.ReadFile("quest_art/" + name)
	if err != nil {
		t.Fatal(err)
	}
	// A distinct valid poster proves the reader uses the supplied bytes.
	replacement, err := questArt.ReadFile("quest_art/event_banner_529.png")
	if err != nil {
		t.Fatal(err)
	}
	door, err := questArt.ReadFile("quest_art/event_mom_banner_930.png")
	if err != nil {
		t.Fatal(err)
	}
	for _, test := range []struct{ packed, want []byte }{
		{replacement, replacement}, {nil, embedded}, {door, embedded}, {replacement[:64], embedded},
	} {
		got, err := packedBanner(name, 402, 490, noticePack(map[string][]byte{member: test.packed}))
		if err != nil || !bytes.Equal(got, test.want) {
			t.Fatalf("wrong poster for %d-byte pack entry: %v", len(test.packed), err)
		}
	}
}

func TestHomeBannerFromPack(t *testing.T) {
	const member = "web/bunker/banners/ja/home_event_994.png"
	const path = "ui)mom_banner)ja)mom_banner_event_mom_banner_994"
	read := func(name string) []byte {
		data, err := questArt.ReadFile("quest_art/" + name)
		if err != nil {
			t.Fatal(err)
		}
		return data
	}
	embedded := read("home_event_994.png")
	replacement := read("home_item_921.png")
	poster := read("event_banner_518.png")
	for _, test := range []struct{ packed, want []byte }{
		{replacement, replacement}, {nil, embedded}, {poster, embedded}, {replacement[:64], embedded},
	} {
		homes, err := homeBannerSpecs(noticePack(map[string][]byte{member: test.packed}))
		if err != nil {
			t.Fatal(err)
		}
		var got []byte
		for _, s := range homes {
			if s.Path == path && s.MissingOnly {
				got = s.QuestPNG
			}
		}
		if !bytes.Equal(got, test.want) {
			t.Fatalf("wrong home banner for %d-byte pack entry", len(test.packed))
		}
	}
}

func TestQuestBannerImages(t *testing.T) {
	specs, err := questBannerSpecs(nil)
	if err != nil {
		t.Fatal(err)
	}
	if len(specs) != 75 {
		t.Fatalf("expected 25 slots for 3 UI languages, got %d", len(specs))
	}
	paths := map[string]bool{}
	for _, s := range specs {
		if paths[s.Path] || strings.Replace(s.Template, s.Old, s.New, 1) != s.Path || (strings.HasPrefix(s.Path, "ui)mom_banner)") && s.New != "mom_banner_event_mom_banner_930" && s.New != "mom_banner_event_mom_banner_91101") {
			t.Fatalf("unexpected template or path: %s", s.Path)
		}
		paths[s.Path] = true
		expected, err := questArt.ReadFile("quest_art/" + strings.TrimPrefix(s.New, "mom_banner_") + ".png")
		if err != nil || !bytes.Equal(expected, s.QuestPNG) {
			t.Fatalf("%s: wrong quest artwork: %v", s.Path, err)
		}
		cfg, err := png.DecodeConfig(bytes.NewReader(s.QuestPNG))
		w, h := 402, 490
		if strings.Contains(s.Path, "mom_banner") {
			w, h = 512, 512
		}
		if err != nil || cfg.Width != w || cfg.Height != h {
			t.Fatalf("%s: invalid artwork %v, %v", s.Path, cfg, err)
		}
	}
	for _, s := range bannerSpecs() {
		if paths[s.Path] {
			t.Errorf("duplicate fallback would shadow quest artwork: %s", s.Path)
		}
	}
	for _, lang := range bannerLanguages {
		for _, id := range []string{"518", "529", "533"} {
			if !paths["ui)quest)"+lang+")banner)event_banner_"+id] {
				t.Errorf("missing JP rerun poster %s in %s", id, lang)
			}
		}
	}
}

// Use real Unity sprite layouts and the actual list. Verify the content of
// the mounted bundles, not just the presence of three new list entries.
func TestRealQuestBanners(t *testing.T) {
	assets := dumpRevision(t)
	cache := t.TempDir()
	var packFile func(string) ([]byte, error)
	if path := os.Getenv("BUNKER_TEST_NOTICES"); path != "" {
		pack, err := zip.OpenReader(path)
		if err != nil {
			t.Fatal(err)
		}
		defer pack.Close()
		packFile = func(name string) ([]byte, error) { return fs.ReadFile(pack, name) }
		for _, n := range []string{"518", "529", "533"} {
			name := "event_banner_" + n + ".png"
			got, err := packFile("web/bunker/banners/ja/" + name)
			want, embeddedErr := questArt.ReadFile("quest_art/" + name)
			if err != nil || embeddedErr != nil || !bytes.Equal(got, want) {
				t.Fatalf("%s must match in the synced pack and the server", name)
			}
		}
	}
	list, err := buildBanners(assets, filepath.Join(assets, "list.bin"), "quest-banners", cache, packFile, nil)
	if err != nil || list == nil {
		t.Fatalf("missing generated entries: %v", err)
	}
	added := map[string]Entry{}
	handler := (&Translator{bannersDir: cache, banners: list}).Wrap(http.NotFoundHandler())
	for _, e := range list.Entries {
		added[e.Path] = e
	}
	specs, err := questBannerSpecs(nil)
	if err != nil {
		t.Fatal(err)
	}
	homes, err := homeBannerSpecs(nil)
	if err != nil || len(homes) != 29 {
		t.Fatalf("Japanese home sources: %d, %v", len(homes), err)
	}
	for _, s := range append(specs, homes...) {
		t.Run(s.Path, func(t *testing.T) {
			e, ok := added[s.Path]
			if _, err := os.Stat(bannerBundlePath(assets, s.Path)); err == nil {
				if ok {
					t.Fatal("shadowed installed art")
				}
				return
			}
			if !ok {
				t.Fatal("missing quest banner")
			}
			body := get(t, handler, "/rrrrr/unso-1-assetbundle/"+e.ObjectID+"?generation=1&alt=media")
			if uint64(len(body)) != e.Size || e.MD5 != fmt.Sprintf("%x", md5.Sum(body)) {
				t.Fatal("served quest bundle differs from its listing")
			}
			plain, err := unityasset.Unmask(body, s.Path)
			if err != nil {
				t.Fatal(err)
			}
			bundle, err := unityasset.ParseBundle(plain)
			if err != nil {
				t.Fatal(err)
			}
			tex, err := bundle.Textures()
			if err != nil || len(tex) != 1 || tex[0].Name != s.New {
				t.Fatalf("bad texture %v", err)
			}
			if s.HomeSource != "" {
				src, err := panelTexture(assets, s.HomeSource, false)
				if err != nil {
					t.Fatal(err)
				}
				if src.Bounds().Dx() == 256 {
					full := image.NewNRGBA(image.Rect(0, 0, 512, 512))
					xdraw.CatmullRom.Scale(full, full.Bounds(), src, src.Bounds(), draw.Src, nil)
					src = full
				}
				if tex[0].Width != 512 || tex[0].Height != 512 || !bytes.Equal(tex[0].RGBA, src.Pix) {
					t.Fatalf("wrong pixels for %s", s.HomeSource)
				}
				return
			}
			src, err := png.Decode(bytes.NewReader(s.QuestPNG))
			if err != nil {
				t.Fatal(err)
			}
			expected := image.NewNRGBA(src.Bounds())
			draw.Draw(expected, expected.Bounds(), src, image.Point{}, draw.Src)
			if tex[0].Width != expected.Rect.Dx() || tex[0].Height != expected.Rect.Dy() || !bytes.Equal(tex[0].RGBA, expected.Pix) {
				t.Fatal("decoded artwork differs from approved PNG")
			}
		})
	}
}
