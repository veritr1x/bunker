package translation

import (
	"bytes"
	"crypto/md5"
	"fmt"
	"image"
	"image/draw"
	"image/png"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"lunar-tear/server/mobile/unityasset"
)

func TestQuestBannerImages(t *testing.T) {
	specs, err := questBannerSpecs()
	if err != nil {
		t.Fatal(err)
	}
	if len(specs) != 66 {
		t.Fatalf("expected 22 slots for 3 UI languages, got %d", len(specs))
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
}

// Use real Unity sprite layouts and the actual list. Verify the content of
// the mounted bundles, not just the presence of three new list entries.
func TestRealQuestBanners(t *testing.T) {
	assets := dumpRevision(t)
	cache := t.TempDir()
	list, err := buildBanners(assets, filepath.Join(assets, "list.bin"), "quest-banners", cache, nil, nil)
	if err != nil || list == nil {
		t.Fatalf("missing generated entries: %v", err)
	}
	added := map[string]Entry{}
	for _, e := range list.Entries {
		added[e.Path] = e
	}
	specs, err := questBannerSpecs()
	if err != nil {
		t.Fatal(err)
	}
	for _, s := range specs {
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
			body, err := os.ReadFile(filepath.Join(cache, list.ID, e.ObjectID+".assetbundle"))
			if err != nil || uint64(len(body)) != e.Size || e.MD5 != fmt.Sprintf("%x", md5.Sum(body)) {
				t.Fatalf("bad listed bundle %v", err)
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
