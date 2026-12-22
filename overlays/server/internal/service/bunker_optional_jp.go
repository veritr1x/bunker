package service

import (
	"crypto/sha256"
	"embed"
	"fmt"
	"strings"
	"sync"

	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/store"
)

// Original title cards for optional offers without usable native bundles.
// The daily series uses the five existing English notice panels unchanged.
//
//go:embed optional_art/*.webp
var optionalArt embed.FS

var optionalImageIndex = sync.OnceValues(func() (map[string]string, map[string]string) {
	parts, paths := map[string]string{}, map[string]string{}
	files, _ := optionalArt.ReadDir("optional_art")
	for _, f := range files {
		name := "optional_art/" + f.Name()
		data, err := optionalArt.ReadFile(name)
		if err != nil {
			continue
		}
		asset, part, _ := strings.Cut(strings.TrimSuffix(f.Name(), ".webp"), "-")
		if part == "step_up" || strings.HasPrefix(part, "000") {
			part = "appeal)" + part
		}
		digest := fmt.Sprintf("%x", sha256.Sum256(data))
		parts[asset+")"+part] = digest
		paths["img/"+digest+".webp"] = name
	}
	return parts, paths
})

func (s *Notices) optionalJapaneseImages(e store.GachaCatalogEntry, images map[string]string) {
	if !e.JapaneseCampaign || !gachaActiveAt(e, gametime.NowMillis()) {
		return
	}
	title, _, _ := masterdata.JapaneseTerms(e)
	if title == "" {
		return
	}
	prefix := e.BannerAssetName + ")"
	parts, _ := optionalImageIndex()
	source := prefix
	// The two Tower runs share all nine panels, but each has its own
	// resource paths, cycle counter and availability.
	if e.GachaId == 520001 {
		source = "step_up_518001)"
	}
	for name, digest := range parts {
		if part, ok := strings.CutPrefix(name, source); ok {
			images[prefix+part] = digest
		}
	}
	if e.GachaId >= 101 && e.GachaId <= 105 {
		// Global notices 1509000061–65 contain the matching title and first panel.
		n := s.byID[1509000061+e.GachaId-101]
		if n == nil || !imageHash.MatchString(n.Thumb) {
			return
		}
		panels := panelImage.FindAllStringSubmatch(n.Body, 2)
		if len(panels) == 2 {
			images[prefix+"banner"] = n.Thumb
			images[prefix+"title_logo"] = panels[0][1]
			images[prefix+"appeal)0001"] = panels[1][1]
		}
	}
}
