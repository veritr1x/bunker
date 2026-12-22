package translation

import (
	"bytes"
	"testing"
)

func TestJapaneseSummonArt(t *testing.T) {
	for _, part := range []string{"banner", "title_logo", "mom_banner"} {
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
						!bytes.Contains(b.nodes[0].data, []byte("ui/gacha/ja/limited_9019/"+part)) {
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
