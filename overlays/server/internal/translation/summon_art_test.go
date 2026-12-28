package translation

import (
	"bytes"
	"image/png"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"lunar-tear/server/mobile/unityasset"
)

func TestJapaneseSummonArt(t *testing.T) {
	for _, part := range []string{"banner", "title_logo", "mom_banner", "appeal)0001"} {
		t.Run(part, func(t *testing.T) {
			r := bannerRoots(t)
			suffix := ")limited_9019)" + part
			pixels := bytes.Repeat([]byte{0x44}, 32)
			addTemplate(t, r, "ui)gacha)en"+suffix, part, pixels)
			const present = "ui)gacha)ja)limited_9017)banner"
			addTemplate(t, r, "ui)gacha)en)limited_9017)banner", "other", pixels)
			addTemplate(t, r, present, "native", bytes.Repeat([]byte{0x33}, 32))
			h := startBanners(t, r, nil).Wrap(next(r))
			_, entries := listOf(t, get(t, h, listURL))
			var found, kept int
			for _, e := range entries {
				switch e.Path {
				case present:
					kept++
					if e.ObjectID != "Pnativeja" {
						t.Fatal("overwrote Japanese art")
					}
				case "ui)gacha)ja)limited_9018)" + part:
					t.Fatal("unexpected asset without a matching source")
				case "ui)gacha)ja" + suffix:
					found++
					raw := get(t, h, "/rrrrr/unso-1-assetbundle/"+e.ObjectID+"?generation=1&alt=media")
					b := openBanner(t, raw, e.Path)
					if !bytes.Equal(b.nodes[1].data, pixels) || !bytes.Contains(b.nodes[0].data, []byte(e.Path)) ||
						!bytes.Contains(b.nodes[0].data, []byte("ui/gacha/ja/limited_9019/"+strings.ReplaceAll(part, ")", "/"))) {
						t.Fatal("wrong artwork or asset path")
					}
				}
			}
			if found != 1 || kept != 1 {
				t.Fatalf("got %d fallback and %d original entries", found, kept)
			}
		})
	}
}

// Summons 11, 12 and 9100016 open with their own first panel. Each is the
// approved PNG pixel for pixel, under the tag the game finds panels by.
func TestLaunchSummonPanels(t *testing.T) {
	specs, err := launchSummonArt()
	if err != nil {
		t.Fatal(err)
	}
	panels, titles := map[string]bannerSpec{}, map[string]bannerSpec{}
	for _, s := range specs {
		if strings.HasSuffix(s.Path, ")appeal)0001") {
			panels[s.Path] = s
		}
		if strings.HasSuffix(s.Path, ")title_logo") {
			titles[s.Path] = s
		}
	}
	if len(panels) != 9 || len(titles) != 6 || len(specs) != 27 {
		t.Fatalf("%d panels in %d images", len(panels), len(specs))
	}
	plates := map[string]bool{}
	for path, s := range titles {
		img, err := launchPanel(path, s.QuestPNG)
		if err != nil || img.Rect.Dx() != 465 || img.Rect.Dy() != 110 {
			t.Fatal(path, err)
		}
		plates[string(s.QuestPNG)] = true
	}
	if len(plates) != 2 {
		t.Fatalf("%d different title plates", len(plates))
	}
	seen := map[string]bool{}
	for path, s := range panels {
		img, err := launchPanel(path, s.QuestPNG)
		if err != nil || img.Rect.Dx() != 700 || img.Rect.Dy() != 370 {
			t.Fatal(path, err)
		}
		seen[string(s.QuestPNG)] = true
	}
	if len(seen) != 3 {
		t.Fatalf("%d different panels", len(seen))
	}

	assets := dumpRevision(t)
	cache := t.TempDir()
	built, err := buildBanners(assets, filepath.Join(assets, "list.bin"), "launch-panels", cache, nil, nil)
	if err != nil || built == nil || built.Tags == nil {
		t.Fatal("no build or panel tags", err)
	}
	added := map[string]Entry{}
	for _, e := range built.Entries {
		added[e.Path] = e
	}
	tags, err := os.ReadFile(filepath.Join(cache, built.ID, "tag.txt"))
	if err != nil {
		t.Fatal(err)
	}
	// Compare the served fallback pixels to the actual localized bundle, so a
	// broken Unity filename repair cannot silently fall through to another language.
	for target, source := range map[string]string{
		"ko)event_317_01)mom_banner":  "ko)event_317_01)mom_banner_",
		"ko)event_320_01)mom_banner":  "ko)event_320_01)mom_banner_event_mom_banner",
		"en)event_320_01)mom_banner":  "en)event_320_01)mom_banner_event_mom_banner",
		"en)event_312_01)mom_banner":  "ja)event_312_01)mom_banner",
		"ko)event_312_01)mom_banner":  "ja)event_312_01)mom_banner",
		"ja)limited_11)mom_banner":    "ja)limited_05)mom_banner",
		"ja)limited_9019)appeal)0001": "en)limited_9019)appeal)0001",
	} {
		path := "ui)gacha)" + target
		if _, err := os.Stat(bannerBundlePath(assets, path)); err == nil {
			if _, ok := added[path]; ok {
				t.Fatal("shadowed native art", path)
			}
			continue
		}
		raw, err := os.ReadFile(filepath.Join(cache, built.ID, added[path].ObjectID+".assetbundle"))
		if err != nil {
			t.Fatal(path, err)
		}
		got := openBanner(t, raw, path)
		want, err := bannerPixels(assets, "ui)gacha)"+source)
		if err != nil || !bytes.Equal(got.nodes[1].data, want) || !bytes.Contains(got.nodes[0].data, []byte(path)) {
			t.Fatalf("wrong asset path or original pixels for %s: %v", path, err)
		}
	}
	for path, s := range panels {
		body, err := os.ReadFile(filepath.Join(cache, built.ID, added[path].ObjectID+".assetbundle"))
		if err != nil {
			t.Fatal(path, err)
		}
		plain, err := unityasset.Unmask(body, path)
		if err != nil {
			t.Fatal(err)
		}
		bundle, err := unityasset.ParseBundle(plain)
		if err != nil {
			t.Fatal(err)
		}
		tex, err := bundle.Textures()
		if err != nil || len(tex) != 1 {
			t.Fatal(path, len(tex), err)
		}
		src, err := png.Decode(bytes.NewReader(s.QuestPNG))
		if err != nil {
			t.Fatal(err)
		}
		for _, at := range [][2]int{{0, 0}, {350, 130}, {490, 110}, {120, 300}, {699, 369}} {
			r, g, b, _ := src.At(at[0], at[1]).RGBA()
			i := (at[1]*700 + at[0]) * 4
			if tex[0].Width != 700 || tex[0].Height != 370 || !bytes.Equal(tex[0].RGBA[i:i+4], []byte{byte(r >> 8), byte(g >> 8), byte(b >> 8), 255}) {
				t.Fatal("wrong pixels", path, at)
			}
		}
		if title, ok := titles[strings.Replace(path, "appeal)0001", "title_logo", 1)]; ok {
			body, err := os.ReadFile(filepath.Join(cache, built.ID, added[title.Path].ObjectID+".assetbundle"))
			if err != nil {
				t.Fatal(title.Path, err)
			}
			plain, err := unityasset.Unmask(body, title.Path)
			if err != nil {
				t.Fatal(err)
			}
			bundle, err := unityasset.ParseBundle(plain)
			if err != nil {
				t.Fatal(err)
			}
			tex, err := bundle.Textures()
			want, _ := launchPanel(title.Path, title.QuestPNG)
			if err != nil || len(tex) != 1 || !bytes.Equal(tex[0].RGBA, want.Pix) {
				t.Fatal("built title plate differs", title.Path, err)
			}
		}
		tag := strings.ReplaceAll(strings.TrimSuffix(path, ")0001"), ")", "/")
		if !bytes.Contains(tags, []byte(tag+",")) {
			t.Fatal("untagged panel", tag)
		}
	}
}
