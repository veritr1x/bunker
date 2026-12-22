package mobile

import (
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
)

func TestFilterPortraitRoster(t *testing.T) {
	var ids []int
	if err := json.Unmarshal(filterPortraitIDs, &ids); err != nil {
		t.Fatal(err)
	}
	seen := map[int]bool{}
	for _, id := range ids {
		if id <= 0 || seen[id] {
			t.Fatalf("bad portrait id %d", id)
		}
		seen[id] = true
	}
	if !seen[1001] || !seen[100001] {
		t.Fatal("2B and 2P need distinct portraits")
	}
	root := t.TempDir()
	prepareFilterPortraits(root, root)
	if _, err := os.Stat(filepath.Join(root, "filter-faces")); !os.IsNotExist(err) {
		t.Fatal("partial imports must not create empty thumbnails")
	}
}

// BUNKER_FILTER_ASSETS points at a server root containing the installed game assets.
func TestInstalledFilterPortraits(t *testing.T) {
	root := os.Getenv("BUNKER_FILTER_ASSETS")
	if root == "" {
		t.Skip("requires installed game assets")
	}
	save := t.TempDir()
	prepareFilterPortraits(save, root)
	var ids []int
	if err := json.Unmarshal(filterPortraitIDs, &ids); err != nil {
		t.Fatal(err)
	}
	files, err := os.ReadDir(filepath.Join(save, "filter-faces"))
	if err != nil || len(files) != len(ids) {
		t.Fatalf("got %d of %d portraits: %v", len(files), len(ids), err)
	}
}
