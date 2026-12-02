package unityasset

import (
	"encoding/json"
	"errors"
	"os"
	"path"
	"path/filepath"
	"sort"
	"strings"
)

// WorldMapInfo is a chapter's map (ui/world_map/map/wm_map_NNN, the game's
// WorldMapMapInfo): how its picture was taken, by an orthographic camera looking down
// on the level, the bundle that holds the picture and the level's points. The game
// shows the picture turned by ImageDirection quarter turns (the image beside the map,
// wm_map_image_NNN, is stored turned), and turns every point the same way.
type WorldMapInfo struct {
	OrthographicSize float64    `json:"orthographicSize"`
	ImageSize        [2]float64 `json:"imageSize"`
	CameraPosition   [3]float64 `json:"cameraPosition"`
	ImageDirection   int        `json:"imageDirection"`
	// Picture is the bundle whose largest texture is the map, from the world_map folder
	// ("map/diced_sprite/tw002001/tw002001.assetbundle"); "" when it is not among the files.
	Picture string          `json:"picture"`
	Levels  []WorldMapLevel `json:"levels"`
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

// worldMapFile is what one world map bundle holds.
type worldMapFile struct {
	info   *WorldMapInfo
	levels []WorldMapLevel
	found  bool // has level points (levels may be empty)
	// The inner files the map's level points ("" for its own bundle) and a map image's
	// sprite ("" for none) are in.
	pictureIn, levelsIn string
	own                 map[string]bool
}

// inner is the file a PPtr points into: one of the bundle's own (""), or another
// bundle's inner file as its externals name it ("archive:/CAB-…/CAB-…").
func inner(sf *SerializedFile, pointer any) string {
	m, _ := pointer.(map[string]any)
	file := num(m["m_FileID"])
	if file < 1 || file > len(sf.Externals) {
		return ""
	}
	return strings.ToLower(path.Base(sf.Externals[file-1]))
}

func readLevels(fields map[string]any) []WorldMapLevel {
	list, _ := fields["_levels"].([]any)
	found := []WorldMapLevel{}
	for _, item := range list {
		f, _ := item.(map[string]any)
		found = append(found, WorldMapLevel{SceneID: num(f["_sceneId"]), StartPoint: point3(f["_startPoint"]),
			HasObelisk: flag(f["_hasObelisk"]), ObeliskPoint: point3(f["_obeliskPoint"])})
	}
	return found
}

func readWorldMap(bundle string) (*worldMapFile, error) {
	b, err := OpenBundle(bundle)
	if err != nil {
		return nil, err
	}
	out := &worldMapFile{own: map[string]bool{}}
	for name, data := range b.Files {
		out.own[strings.ToLower(name)] = true
		if strings.HasSuffix(name, ".resS") || strings.HasSuffix(name, ".resource") {
			continue
		}
		sf, err := ParseSerializedFile(data)
		if err != nil {
			continue
		}
		infos, err := sf.ObjectsWith(classIDs["MonoBehaviour"], "_orthographicSize")
		if err != nil {
			return nil, err
		}
		if len(infos) > 0 && out.info == nil {
			f := infos[0].Fields
			info := &WorldMapInfo{ImageDirection: num(f["_imageDirection"]), CameraPosition: point3(f["_cameraPosition"])}
			copy(info.ImageSize[:], vec(f["_imageSize"], "x", "y"))
			info.OrthographicSize = vec(map[string]any{"v": f["_orthographicSize"]}, "v")[0]
			out.info, out.levelsIn = info, inner(sf, f["_levelInfo"])
		}
		// The image the game shows with a map (wm_map_image_NNN): a UI image naming its sprite.
		images, err := sf.ObjectsWith(classIDs["MonoBehaviour"], "m_Sprite")
		if err != nil {
			return nil, err
		}
		if len(images) > 0 && out.pictureIn == "" {
			out.pictureIn = inner(sf, images[0].Fields["m_Sprite"])
		}
		levels, err := sf.ObjectsWith(classIDs["MonoBehaviour"], "_levels")
		if err != nil {
			return nil, err
		}
		if len(levels) > 0 && !out.found {
			out.levels, out.found = readLevels(levels[0].Fields), true
		}
	}
	return out, nil
}

// WorldMapToJSON writes what a world map bundle holds to target as one JSON object: a
// chapter map's WorldMapInfo, with the picture's bundle and the level's points found
// among the bundles beside it, or {"levels": [WorldMapLevel, …]} for a level bundle. A
// bundle with neither is an error and writes nothing.
func WorldMapToJSON(bundle, target string) error {
	file, err := readWorldMap(bundle)
	if err != nil {
		return err
	}
	var out any
	switch {
	case file.info != nil:
		info := file.info
		folder := filepath.Dir(filepath.Dir(bundle)) // …/ui/world_map
		// The picture is the one the chapter's image shows: the map's own sprite is
		// empty for some chapters (1, 8, 15, 16, 23, 24) and another's for chapter 9.
		image := filepath.Join(filepath.Dir(bundle), strings.Replace(filepath.Base(bundle), "wm_map_", "wm_map_image_", 1))
		if shown, err := readWorldMap(image); err == nil {
			file.pictureIn = shown.pictureIn
		}
		if file.levelsIn == "" {
			info.Levels = file.levels
		}
		if info.Picture == "" || info.Levels == nil {
			findWorldMapParts(folder, bundle, file, info)
		}
		if info.Levels == nil {
			info.Levels = []WorldMapLevel{}
		}
		out = info
	case file.found:
		out = map[string]any{"levels": file.levels}
	default:
		return errors.New("no world map in " + bundle)
	}
	data, err := json.Marshal(out)
	if err != nil {
		return err
	}
	return os.WriteFile(target, data, 0o644)
}

// findWorldMapParts looks through the folders beside a map for the bundles its picture
// and level points are in, and fills them in; what is not found stays empty.
func findWorldMapParts(folder, bundle string, file *worldMapFile, info *WorldMapInfo) {
	for _, kind := range []string{"level", "map/diced_sprite", "map/diced_sprite/*", "map"} {
		names, _ := filepath.Glob(filepath.Join(folder, filepath.FromSlash(kind), "*.assetbundle"))
		sort.Strings(names)
		for _, name := range names {
			if info.Picture != "" && info.Levels != nil {
				return
			}
			if name == bundle || (kind == "map" && strings.HasPrefix(filepath.Base(name), "wm_map_")) {
				continue // another chapter's map: neither a picture nor a level
			}
			other, err := readWorldMap(name)
			if err != nil {
				continue
			}
			if info.Levels == nil && file.levelsIn != "" && other.own[file.levelsIn] && other.found {
				info.Levels = other.levels
			}
			if info.Picture == "" && file.pictureIn != "" && other.own[file.pictureIn] {
				relative, _ := filepath.Rel(folder, name)
				info.Picture = wholePicture(folder, filepath.ToSlash(filepath.Dir(relative)), filepath.Base(name))
			}
		}
	}
}

// wholePicture is the bundle holding a map's picture in one piece. The map itself shows
// a diced sprite (map/diced_sprite/tw002001.assetbundle: an atlas of pieces and the mesh
// that puts them back); the same picture whole is in a folder of its name beside it, or,
// for the first chapters, in the map folder. "" when there is neither. Later chapters'
// maps show the whole picture itself, and are answered as they are.
func wholePicture(folder, kind, base string) string {
	if kind != "map/diced_sprite" {
		return kind + "/" + base
	}
	name := strings.TrimSuffix(base, ".assetbundle")
	for _, candidate := range []string{"map/diced_sprite/" + name + "/" + base, "map/" + base} {
		if _, err := os.Stat(filepath.Join(folder, filepath.FromSlash(candidate))); err == nil {
			return candidate
		}
	}
	return ""
}
