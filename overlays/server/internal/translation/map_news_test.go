package translation

import (
	"bytes"
	"testing"
)

func TestDesktopMapNews(t *testing.T) {
	const footprint = 120 * 61 * 16
	for _, which := range []string{"missing", "present", "no template", "wrong size"} {
		t.Run(which, func(t *testing.T) {
			r := bannerRoots(t)
			original := bytes.Repeat([]byte{0x55}, footprint)
			if which != "no template" {
				if which == "wrong size" {
					original = original[:32]
				}
				addTemplate(t, r, mapNewsTemplate.Template, "prm315", original)
			}
			if which == "present" {
				addTemplate(t, r, mapNewsPath, "prm316", original)
			}
			tr := startBanners(t, r, nil)
			h := tr.Wrap(next(r))
			_, entries := listOf(t, get(t, h, listURL))
			count := 0
			for _, e := range entries {
				if e.Path != mapNewsPath {
					continue
				}
				count++
				if which == "present" {
					if e.ObjectID != "Pprm316ja" {
						t.Fatal("replaced the original Map slide")
					}
					continue
				}
				raw := get(t, h, "/rrrrr/unso-1-assetbundle/"+e.ObjectID+"?generation=1&alt=media")
				b := openBanner(t, raw, mapNewsPath)
				pixels := b.nodes[1].data
				if len(pixels) != footprint || !bytes.Equal(pixels, mapNewsPixels()) || bytes.Equal(pixels, original) ||
					bytes.Contains(b.nodes[0].data, []byte("prm315")) || !bytes.Contains(b.nodes[0].data, []byte("prm316")) {
					t.Fatal("invalid Map slide")
				}
			}
			want := 1
			if which == "no template" || which == "wrong size" {
				want = 0
			}
			if count != want {
				t.Fatalf("got %d Map entries, want %d", count, want)
			}
		})
	}
}
