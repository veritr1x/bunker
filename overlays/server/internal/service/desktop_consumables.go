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
var desktopConsumablesPath string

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

func (t *gameText) desktopConsumableName(key string) string {
	const prefix = "consumable_item.name."
	if !strings.HasPrefix(key, prefix) || desktopConsumablesPath == "" {
		return ""
	}
	if t.desktopConsumables == nil {
		t.desktopConsumables = make(map[string]string)
		file, err := os.Open(desktopConsumablesPath)
		if err != nil {
			return ""
		}
		defer file.Close()
		var catalog struct {
			Records []struct {
				Key   string `json:"lookup_key"`
				Name  string `json:"name"`
				Found bool   `json:"name_found"`
			} `json:"records"`
		}
		if json.NewDecoder(file).Decode(&catalog) == nil {
			for _, item := range catalog.Records {
				if item.Found && item.Key != "" {
					t.desktopConsumables[item.Key] = item.Name
				}
			}
		}
	}
	return t.desktopConsumables[strings.TrimPrefix(key, prefix)]
}
