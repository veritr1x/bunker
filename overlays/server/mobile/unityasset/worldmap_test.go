package unityasset

import (
	"encoding/json"
	"os"
	"path/filepath"
	"reflect"
	"strings"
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
	for key, value := range want {
		if !reflect.DeepEqual(got[key], value) {
			t.Fatalf("%s: got %v", key, got[key])
		}
	}
	// The map itself names no picture for this chapter; the image shown with it (wm_map_image_016) does.
	if got["picture"] != "map/diced_sprite/tw004004/tw004004.assetbundle" {
		t.Fatalf("picture %v", got["picture"])
	}
	if levels, _ := got["levels"].([]any); len(levels) == 0 {
		t.Fatal("no levels beside the map")
	}
}

// A map names its picture and its level's points by the bundles' inner names: both are
// found among the bundles beside it. The map shows a sprite cut into pieces
// (map/diced_sprite/tw002001.assetbundle); the same picture whole is in a folder of its name.
func TestWorldMapFindsItsPictureAndLevels(t *testing.T) {
	root := dumpRoot(t)
	got := worldMap(t, filepath.Join(root, "ui/world_map/map/wm_map_002.assetbundle"))
	if got["picture"] != "map/diced_sprite/tw002001/tw002001.assetbundle" {
		t.Fatalf("picture %v", got["picture"])
	}
	levels, _ := got["levels"].([]any)
	if len(levels) == 0 {
		t.Fatalf("no levels: %v", got)
	}
	first, _ := levels[0].(map[string]any)
	if first["sceneId"] != 8.0 || !reflect.DeepEqual(first["obeliskPoint"], []any{0.0, 25.0, -143.0}) {
		t.Fatalf("first level %v", first)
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

// Every chapter's map finds its picture and its level's points.
func TestWorldMapEveryChapter(t *testing.T) {
	root := dumpRoot(t)
	maps, _ := filepath.Glob(filepath.Join(root, "ui/world_map/map/wm_map_*.assetbundle"))
	if len(maps) < 30 {
		t.Fatalf("%d maps", len(maps))
	}
	for _, m := range maps {
		if strings.HasPrefix(filepath.Base(m), "wm_map_image_") {
			continue
		}
		got := worldMap(t, m)
		picture, _ := got["picture"].(string)
		levels, _ := got["levels"].([]any)
		if picture == "" || len(levels) == 0 {
			t.Errorf("%s: picture %q, %d levels", filepath.Base(m), picture, len(levels))
			continue
		}
		if _, err := os.Stat(filepath.Join(root, "ui/world_map", picture)); err != nil {
			t.Errorf("%s: %v", filepath.Base(m), err)
		}
	}
}
