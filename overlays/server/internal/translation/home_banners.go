package translation

import (
	"encoding/json"
	"fmt"
	"image"
	"maps"
	"slices"
	"strings"

	"golang.org/x/image/draw"
)

// The replay master names these strips independently of the quest poster.
// Use a standard Japanese home sprite for geometry only. No missing or
// unreadable source may leak that template's artwork into another campaign.
func homeBannerSpecs(packFile func(string) ([]byte, error)) ([]bannerSpec, error) {
	data, err := questArt.ReadFile("quest_art/home_banners.json")
	if err != nil {
		return nil, err
	}
	var sources map[string]string
	if err := json.Unmarshal(data, &sources); err != nil {
		return nil, err
	}
	const folder = "ui)mom_banner)ja)"
	const old = "mom_banner_event_mom_banner_508"
	var specs []bannerSpec
	for _, key := range slices.Sorted(maps.Keys(sources)) {
		name := "mom_banner_" + key
		s := bannerSpec{Path: folder + name, Template: folder + old, Old: old, New: name, MissingOnly: true, ResizeNames: true}
		source := sources[key]
		if strings.HasSuffix(source, ".png") {
			s.QuestPNG, err = packedBanner(source, 512, 512, packFile)
			if err != nil {
				return nil, err
			}
		} else {
			s.HomeSource = strings.ReplaceAll(source, "/", ")")
		}
		specs = append(specs, s)
	}
	return specs, nil
}

func homeTexture(assets, source string, serialized []byte, guid [16]byte) ([]byte, error) {
	img, err := panelTexture(assets, source, false)
	if err != nil {
		return nil, err
	}
	if img.Bounds() == image.Rect(0, 0, 256, 256) {
		strip := image.NewNRGBA(image.Rect(0, 0, 512, 512))
		draw.CatmullRom.Scale(strip, strip.Bounds(), img, img.Bounds(), draw.Src, nil)
		img = strip
	}
	if img.Bounds() != image.Rect(0, 0, 512, 512) {
		return nil, fmt.Errorf("unexpected home image size for %s: %v", source, img.Bounds())
	}
	return summonTexture(serialized, img, guid)
}
