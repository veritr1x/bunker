package translation

import (
	"bytes"
	"embed"
	"encoding/binary"
	"fmt"
	"image"
	"image/draw"
	"image/png"
	"strconv"
	"strings"
)

// prepare.py copies the same approved files that Archive and Calendar use.
// Original game bundles always take precedence over these missing JP assets.
//
//go:embed quest_art/*.png quest_art/home_banners.json
var questArt embed.FS

// Older packs can lack JP posters or home cards. Keep the embedded image for missing,
// damaged or incorrectly sized replacements, even when a notice pack is installed.
func packedBanner(name string, width, height int, packFile func(string) ([]byte, error)) ([]byte, error) {
	if packFile != nil {
		if data, err := packFile("web/bunker/banners/ja/" + name); err == nil {
			cfg, err := png.DecodeConfig(bytes.NewReader(data))
			if err == nil && cfg.Width == width && cfg.Height == height {
				if _, err = png.Decode(bytes.NewReader(data)); err == nil {
					return data, nil
				}
			}
		}
	}
	return questArt.ReadFile("quest_art/" + name)
}

func questBannerSpecs(packFile func(string) ([]byte, error)) ([]bannerSpec, error) {
	var specs []bannerSpec
	add := func(id, posterTemplate, doorTemplate string, home bool) error {
		poster, err := packedBanner("event_banner_"+id+".png", 402, 490, packFile)
		if err != nil {
			return err
		}
		var door []byte
		if doorTemplate != "" {
			if door, err = questArt.ReadFile("quest_art/event_mom_banner_" + id + ".png"); err != nil {
				return err
			}
		}
		for _, lang := range bannerLanguages {
			slot := func(folder, prefix, template string, image []byte) {
				old, current := prefix+template, prefix+id
				specs = append(specs, bannerSpec{Path: folder + current, Template: folder + old, Old: old, New: current, QuestPNG: image})
			}
			slot("ui)quest)"+lang+")banner)", "event_banner_", posterTemplate, poster)
			if door == nil {
				continue
			}
			slot("ui)quest)"+lang+")mom_banner)", "event_mom_banner_", doorTemplate, door)
			if home {
				slot("ui)mom_banner)"+lang+")", "mom_banner_event_mom_banner_", doorTemplate, door)
			}
		}
		return nil
	}
	// JP Record reruns. The first runs supply only the Unity sprite layout.
	// Both Valley reruns (December 2021 and September 2023) request 518.
	for _, pair := range [][2]string{{"518", "503"}, {"529", "508"}, {"533", "513"}} {
		if err := add(pair[0], pair[1], "", false); err != nil {
			return nil, err
		}
	}
	// Countdown 2022 has the same geometry as the August 2021 quest.
	if err := add("930", "938", "938", true); err != nil {
		return nil, err
	}
	// Golden Week uses normal weekday posters and 512-square door sprites.
	// The JP home schedule links only the first banner to notice 103.
	for n := 91101; n <= 91107; n++ {
		if err := add(strconv.Itoa(n), "001", "80201", n == 91101); err != nil {
			return nil, err
		}
	}
	// Golden Week 2022 used the 2023 rerun art without its volume numbers.
	// No door strips were found for it.
	for _, id := range []string{"993", "996", "997", "998"} {
		if err := add(id, "001", "", false); err != nil {
			return nil, err
		}
	}
	return specs, nil
}

func questPixels(serialized, data []byte, guid [16]byte) ([]byte, error) {
	img, err := png.Decode(bytes.NewReader(data))
	if err != nil {
		return nil, err
	}
	rgba, ok := img.(*image.NRGBA)
	if !ok {
		rgba = image.NewNRGBA(img.Bounds())
		draw.Draw(rgba, rgba.Bounds(), img, img.Bounds().Min, draw.Src)
	}
	return summonTexture(serialized, rgba, guid)
}

// Rewrite the length-prefixed names and realign each record. The 911xx
// poster IDs require two more bytes than their weekday template.
func renameQuest(data []byte, old, next string) ([]byte, error) {
	rename := func(s string) string { return strings.ReplaceAll(s, old, next) }
	for _, class := range []int32{assetBundleClass, 28, 213} {
		nextData, n, err := rewriteObjects(data, class, func(body []byte, order binary.ByteOrder) ([]byte, error) {
			if class == assetBundleClass {
				return renameAssetBundle(body, order, rename)
			}
			r := &byteReader{b: body}
			name := string(r.take(int(r.u32(order))))
			r.align(4)
			if r.err != nil || r.p > len(body) || !strings.Contains(name, old) {
				return nil, fmt.Errorf("unexpected quest object %q", name)
			}
			var out bytes.Buffer
			putString(&out, order, rename(name))
			out.Write(body[r.p:])
			return out.Bytes(), nil
		})
		if err != nil {
			return nil, fmt.Errorf("%s class %d: %w", old, class, err)
		}
		if n != 1 {
			return nil, fmt.Errorf("%s: expected one object of class %d, found %d", old, class, n)
		}
		data = nextData
	}
	if bytes.Contains(data, []byte(old)) {
		return nil, fmt.Errorf("old quest name left in bundle %s", old)
	}
	return data, nil
}
