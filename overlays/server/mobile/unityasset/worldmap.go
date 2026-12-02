package unityasset

import (
	"encoding/json"
	"errors"
	"os"
	"strings"
)

// WorldMapInfo is how a chapter's map picture was taken: an orthographic camera looking
// down on the level (ui/world_map/map/wm_map_NNN, the game's WorldMapMapInfo).
type WorldMapInfo struct {
	OrthographicSize float64    `json:"orthographicSize"`
	ImageSize        [2]float64 `json:"imageSize"`
	CameraPosition   [3]float64 `json:"cameraPosition"`
	ImageDirection   int        `json:"imageDirection"`
}

// WorldMapLevel is one scene of a level: where the player starts in it and where its
// obelisk stands, in the level's own coordinates (ui/world_map/level/<background>, the
// game's WorldMapLevelInfo).
type WorldMapLevel struct {
	SceneID      int        `json:"sceneId"`
	StartPoint   [3]float64 `json:"startPoint"`
	HasObelisk   bool       `json:"hasObelisk"`
	ObeliskPoint [3]float64 `json:"obeliskPoint"`
}

func flag(v any) bool {
	if b, ok := v.(bool); ok {
		return b
	}
	return num(v) != 0
}

func point3(v any) (out [3]float64) {
	copy(out[:], vec(v, "x", "y", "z"))
	return out
}

// WorldMapToJSON writes what a world map bundle holds to target as one JSON object: a
// map's WorldMapInfo, or {"levels": [WorldMapLevel, …]} for a level's points. A bundle
// with neither is an error and writes nothing.
func WorldMapToJSON(bundle, target string) error {
	b, err := OpenBundle(bundle)
	if err != nil {
		return err
	}
	var out any
	for name, data := range b.Files {
		if strings.HasSuffix(name, ".resS") || strings.HasSuffix(name, ".resource") {
			continue
		}
		sf, err := ParseSerializedFile(data)
		if err != nil {
			continue
		}
		infos, err := sf.ObjectsWith(classIDs["MonoBehaviour"], "_orthographicSize")
		if err != nil {
			return err
		}
		if len(infos) > 0 {
			f := infos[0].Fields
			info := WorldMapInfo{ImageDirection: num(f["_imageDirection"]), CameraPosition: point3(f["_cameraPosition"])}
			copy(info.ImageSize[:], vec(f["_imageSize"], "x", "y"))
			info.OrthographicSize = vec(map[string]any{"v": f["_orthographicSize"]}, "v")[0]
			out = info
			break
		}
		levels, err := sf.ObjectsWith(classIDs["MonoBehaviour"], "_levels")
		if err != nil {
			return err
		}
		if len(levels) > 0 {
			list, _ := levels[0].Fields["_levels"].([]any)
			found := []WorldMapLevel{}
			for _, item := range list {
				f, _ := item.(map[string]any)
				found = append(found, WorldMapLevel{SceneID: num(f["_sceneId"]), StartPoint: point3(f["_startPoint"]),
					HasObelisk: flag(f["_hasObelisk"]), ObeliskPoint: point3(f["_obeliskPoint"])})
			}
			out = map[string]any{"levels": found}
			break
		}
	}
	if out == nil {
		return errors.New("no world map in " + bundle)
	}
	data, err := json.Marshal(out)
	if err != nil {
		return err
	}
	return os.WriteFile(target, data, 0o644)
}
