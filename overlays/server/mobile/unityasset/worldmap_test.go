package unityasset

import (
	"encoding/json"
	"os"
	"path/filepath"
	"reflect"
	"testing"
)

func worldMap(t *testing.T, bundle string) map[string]any {
	t.Helper()
	out := filepath.Join(t.TempDir(), "map.json")
	if err := WorldMapToJSON(bundle, out); err != nil {
		t.Fatal(err)
	}
	data, err := os.ReadFile(out)
	if err != nil {
		t.Fatal(err)
	}
	var got map[string]any
	if err := json.Unmarshal(data, &got); err != nil {
		t.Fatal(err)
	}
	return got
}

// A chapter's map: how its picture was taken (the camera that looked down on the level).
func TestWorldMapInfo(t *testing.T) {
	root := dumpRoot(t)
	got := worldMap(t, filepath.Join(root, "ui/world_map/map/wm_map_016.assetbundle"))
	want := map[string]any{
		"orthographicSize": 280.0,
		"imageSize":        []any{1024.0, 1024.0},
		"cameraPosition":   []any{-250.0, 150.0, 200.0},
		"imageDirection":   2.0,
	}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("got %v", got)
	}
}

// A level's points: where each scene starts and where its obelisk stands.
func TestWorldMapLevels(t *testing.T) {
	root := dumpRoot(t)
	got := worldMap(t, filepath.Join(root, "ui/world_map/level/tw002001.assetbundle"))
	levels, _ := got["levels"].([]any)
	if len(levels) == 0 {
		t.Fatalf("no levels: %v", got)
	}
	first, _ := levels[0].(map[string]any)
	if first["sceneId"] != 8.0 || first["hasObelisk"] != true ||
		!reflect.DeepEqual(first["obeliskPoint"], []any{0.0, 25.0, -143.0}) {
		t.Fatalf("first level %v", first)
	}
	if point, _ := first["startPoint"].([]any); len(point) != 3 {
		t.Fatalf("start point %v", first["startPoint"])
	}
}

// Any other bundle is an error, not an empty file.
func TestWorldMapOtherBundle(t *testing.T) {
	root := dumpRoot(t)
	out := filepath.Join(t.TempDir(), "map.json")
	if err := WorldMapToJSON(filepath.Join(root, "ui/world_map/map/tw002001.assetbundle"), out); err == nil {
		t.Fatal("a picture bundle read as a map")
	}
	if _, err := os.Stat(out); err == nil {
		t.Fatal("a file was written for a bundle with no map")
	}
}
