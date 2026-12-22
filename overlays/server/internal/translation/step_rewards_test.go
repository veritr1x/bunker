package translation

import (
	"bytes"
	"crypto/md5"
	"fmt"
	"os"
	"path/filepath"
	"testing"

	"lunar-tear/server/mobile/unityasset"
)

func TestStepRewardPanels(t *testing.T) {
	dump := os.Getenv("ARCHIVE_DUMP")
	if dump == "" {
		t.Skip("set ARCHIVE_DUMP to check the installed step art")
	}
	listPath := filepath.Join(dump, "list.bin")
	list, err := os.ReadFile(listPath)
	if err != nil {
		t.Fatal(err)
	}
	dir := t.TempDir()
	b, err := buildBanners(dump, listPath, fmt.Sprintf("%x", md5.Sum(list)), dir, nil, nil)
	if err != nil || b == nil {
		t.Fatalf("no step art: %v", err)
	}
	byPath := map[string]Entry{}
	for _, e := range b.Rewards {
		byPath[e.Path] = e
	}
	for _, s := range stepPanelSpecs() {
		e, ok := byPath[s.Path]
		if !ok {
			t.Errorf("missing step %s", s.Path)
			continue
		}
		path := filepath.Join(dir, b.ID, e.ObjectID+".assetbundle")
		data, err := os.ReadFile(path)
		if err != nil || uint64(len(data)) != e.Size || fmt.Sprintf("%x", md5.Sum(data)) != e.MD5 {
			t.Fatalf("index mismatch for %s", s.Path)
		}
		plain, err := unityasset.Unmask(data, s.Path)
		if err != nil {
			t.Fatal(err)
		}
		bundle, err := unityasset.ParseBundle(plain)
		if err != nil {
			t.Fatal(err)
		}
		textures, err := bundle.Textures()
		if err != nil || len(textures) != 1 {
			t.Fatalf("texture for %s: %v", s.Path, err)
		}
		got := textures[0]
		orig, err := unityasset.LargestTexture(bannerBundlePath(dump, s.Path))
		if err != nil {
			t.Fatal(err)
		}
		if got.Width != 700 || got.Height != 370 || bytes.Equal(got.RGBA, orig.RGBA) {
			t.Fatal(s.Path)
		}
		for y := range got.Height {
			start := y * got.Width * 4
			if !bytes.Equal(got.RGBA[start:start+390*4], orig.RGBA[start:start+390*4]) {
				t.Fatalf("changed text on %s", s.Path)
			}
		}
	}
	if _, err := patchList(list, 9999, b.Rewards, nil, nil, nil); err != nil {
		t.Fatal(err)
	}
}
