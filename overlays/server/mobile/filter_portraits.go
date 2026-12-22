package mobile

import (
	_ "embed"
	"encoding/json"
	"fmt"
	"os"
	"runtime"
	"path/filepath"

	"lunar-tear/server/mobile/unityasset"
)

//go:embed filter_portraits.json
var filterPortraitIDs []byte

// Keep decoding off the Unity thread. Only the small PNGs are used in the picker.
// Missing bundles are normal with partial imports. Keep names selectable.
func prepareFilterPortraits(dataRoot, assetRoot string) {
	var ids []int
	if json.Unmarshal(filterPortraitIDs, &ids) != nil {
		return
	}
	base := filepath.Join(assetRoot, "assets", "revisions", "0")
	for _, id := range ids {
		name := fmt.Sprintf("character%06d", id)
		icon := filepath.Join("character", name, name+"_standard.assetbundle")
		if id == 100001 { // 2P shares a character ID with 2B but has a separate actor icon.
			icon = filepath.Join("actor", "ch001003", "ch001003_01_actor_icon.assetbundle")
		}
		src := filepath.Join(base, runtime.GOOS, "assetbundle", "ui", icon)
		info, err := os.Stat(src)
		if err != nil {
			src = filepath.Join(base, "assetbundle", "ui", icon)
			info, err = os.Stat(src)
		}
		if err != nil || !info.Mode().IsRegular() {
			continue
		}
		dst := filepath.Join(dataRoot, "filter-faces", fmt.Sprintf("face-%d.png", id))
		if old, err := os.Stat(dst); err == nil && old.Size() > 0 && !old.ModTime().Before(info.ModTime()) {
			continue
		}
		tex, err := unityasset.LargestTexture(src)
		if err != nil {
			continue
		}
		tex = tex.Trim()
		// The actor tile has a longer bust below the square face area.
		if id == 100001 && tex.Height > tex.Width {
			tex.Height = tex.Width
			tex.RGBA = tex.RGBA[:tex.Width*tex.Height*4]
		}
		_ = tex.Shrink(64).WritePNG(dst)
	}
}
