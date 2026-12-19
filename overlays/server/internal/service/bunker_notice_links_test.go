package service

import (
	"archive/zip"
	"encoding/json"
	"os"
	"path/filepath"
	"slices"
	"testing"
)

// The pack links 416 to 734 and 428 to 839; they load as their own notices,
// and those notices no longer list them.
func TestPackSummonLinksCorrected(t *testing.T) {
	path := filepath.Join(t.TempDir(), "notices.zip")
	f, err := os.Create(path)
	if err != nil {
		t.Fatal(err)
	}
	z := zip.NewWriter(f)
	notices := []map[string]any{}
	for _, id := range []int{733, 734, 801, 839} {
		notices = append(notices, map[string]any{"id": id, "type": 3, "title": "Summons", "publish": 1_000, "body": "<p></p>"})
	}
	w, _ := z.Create("notices.json")
	json.NewEncoder(w).Encode(map[string]any{"version": 1, "notices": notices,
		"gacha": map[string]int{"416": 734, "417": 734, "428": 839, "438": 839}})
	z.Close()
	f.Close()
	n := NewNotices(path, func() int64 { return 5_000 })
	for g, want := range map[int32]int32{416: 733, 417: 734, 428: 801, 438: 839} {
		if got := n.GachaNotice(g); got != want {
			t.Errorf("summon %d: notice %d, want %d", g, got, want)
		}
	}
	for notice, want := range map[int32][]int32{733: {416}, 734: {417}, 801: {428}, 839: {438}} {
		if got := n.summon[notice]; !slices.Equal(got, want) {
			t.Errorf("notice %d: summons %v, want %v", notice, got, want)
		}
	}
}
