package service

import (
	"encoding/json"
	"net/url"
	"os"
	"path/filepath"
	"strings"
)

// Pod Programs extracts these English names from the installed game files
// independently of the optional Archive database.
var desktopNamesDir string

func archiveReadOnlyURI(path string) (string, error) {
	absolute, err := filepath.Abs(path)
	if err != nil {
		return "", err
	}
	absolute = filepath.ToSlash(absolute)
	if !strings.HasPrefix(absolute, "/") {
		absolute = "/" + absolute
	}
	u := url.URL{Scheme: "file", Path: absolute, RawQuery: "mode=ro"}
	return u.String(), nil
}

// Read each needed catalog at most once per page. Material and ticket keys
// are numeric, while weapon and companion records carry the full text key.
func (t *gameText) desktopName(key string) string {
	if desktopNamesDir == "" {
		return ""
	}
	var catalog string
	switch {
	case strings.HasPrefix(key, "consumable_item.name."):
		catalog, key = "consumables", strings.TrimPrefix(key, "consumable_item.name.")
	case strings.HasPrefix(key, "material.name."):
		catalog, key = "materials", strings.TrimPrefix(key, "material.name.")
	case strings.HasPrefix(key, "weapon.name."):
		catalog = "weapons"
	case strings.HasPrefix(key, "companion.name."):
		catalog = "companions"
	case strings.HasPrefix(key, "gacha.title.chapter_"), strings.HasPrefix(key, "gacha.title.event_"):
		catalog = "gacha_titles"
	default:
		return ""
	}
	if t.desktopNames == nil {
		t.desktopNames = make(map[string]map[string]string)
	}
	if _, loaded := t.desktopNames[catalog]; !loaded {
		t.desktopNames[catalog] = readDesktopNames(catalog)
	}
	return t.desktopNames[catalog][key]
}

func readDesktopNames(catalog string) map[string]string {
	file, err := os.Open(filepath.Join(desktopNamesDir, catalog+".json"))
	if err != nil {
		return nil
	}
	defer file.Close()
	names := make(map[string]string)
	if catalog == "gacha_titles" {
		if json.NewDecoder(file).Decode(&names) != nil {
			return nil
		}
		return names
	}
	var data struct {
		Records []struct {
			Key     string `json:"lookup_key"`
			TextKey string `json:"matched_text_key"`
			Name    string `json:"name"`
			Found   bool   `json:"name_found"`
		} `json:"records"`
	}
	if json.NewDecoder(file).Decode(&data) == nil {
		for _, item := range data.Records {
			if item.Found {
				if item.Key != "" {
					names[item.Key] = item.Name
				}
				if item.TextKey != "" {
					names[item.TextKey] = item.Name
				}
			}
		}
	}
	return names
}
