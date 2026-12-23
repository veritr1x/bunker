// The JP archive includes Global-only summons without Japanese artwork.
// Use each campaign's own images when the Japanese entries are absent.
package translation

import (
	"bytes"
	"fmt"
	"image"
	"image/png"
	"strings"

	"golang.org/x/image/draw"
)

func japaneseSummonArt() []bannerSpec {
	var specs []bannerSpec
	for _, id := range []int{
		9001, 9003, 9004, 9005, 9006, 9007, 9008, 9009, 9010, 9011, 9012, 9013, 9014,
		9015, 9017, 9018, 9019, 9020, 9021, 9022, 9023, 9025, 9026, 9027, 9028,
	} {
		for _, part := range []string{"banner", "title_logo", "mom_banner"} {
			suffix := fmt.Sprintf(")limited_%d)%s", id, part)
			specs = append(specs, bannerSpec{
				Path: "ui)gacha)ja" + suffix, Template: "ui)gacha)en" + suffix,
				Old: ")en)", New: ")ja)", Also: [][2]string{{"/en/", "/ja/"}},
			})
		}
	}
	// These missing Japanese entries have exact same-campaign English
	// bundles. Include the step panels and box backgrounds as well as titles.
	for _, asset := range []string{"limited_9024", "step_up_900001", "step_up_900002", "step_up_900003", "event_332_06", "event_332_07"} {
		parts := []string{"banner", "title_logo", "mom_banner"}
		if strings.HasPrefix(asset, "step_up_") {
			parts = append(parts, "appeal)step_up", "appeal)0001", "appeal)0002", "appeal)0003", "appeal)0004", "appeal)0005")
		} else if strings.HasPrefix(asset, "event_") {
			parts = append(parts, "appeal_background")
		}
		for _, part := range parts {
			suffix := ")" + asset + ")" + part
			specs = append(specs, bannerSpec{
				Path: "ui)gacha)ja" + suffix, Template: "ui)gacha)en" + suffix,
				Old: ")en)", New: ")ja)", Also: [][2]string{{"/en/", "/ja/"}},
			})
		}
	}
	for _, asset := range []string{"limited_04", "limited_05", "limited_10", "limited_14"} {
		for _, lang := range []string{"en", "ko"} {
			for _, part := range []string{"banner", "title_logo", "mom_banner", "appeal)0001"} {
				if asset == "limited_05" && part == "appeal)0001" {
					continue // plain Fio banner has no carousel panel
				}
				suffix := ")" + asset + ")" + part
				specs = append(specs, bannerSpec{
					Path: "ui)gacha)" + lang + suffix, Template: "ui)gacha)ja" + suffix,
					Old: ")ja)", New: ")" + lang + ")", Also: [][2]string{{"/ja/", "/" + lang + "/"}},
				})
			}
		}
	}
	return specs
}

// The same two reviewed Archive cards cover the lost JP launch bundles.
// The title is the lettering strip at the foot of each card. The client
// uses a centered, transparent 512-square sprite for the home carousel.
func launchSummonArt() ([]bannerSpec, error) {
	var specs []bannerSpec
	for _, name := range []string{"limited_12", "limited_16"} {
		data, err := questArt.ReadFile("quest_art/" + name + ".png")
		if err != nil {
			return nil, err
		}
		parts := []string{"banner", "mom_banner", "title_logo"}
		if name == "limited_16" {
			parts = append(parts, "appeal)0001")
		}
		for _, lang := range bannerLanguages {
			for _, part := range parts {
				path := "ui)gacha)" + lang + ")" + name + ")" + part
				template := "ui)gacha)en)limited_43)" + part
				specs = append(specs, bannerSpec{
					Path: path, Template: template, Old: template, New: path, QuestPNG: data,
					Also: [][2]string{{strings.ReplaceAll(template, ")", "/"), strings.ReplaceAll(path, ")", "/")}},
				})
			}
		}
	}
	return specs, nil
}

func launchPanel(path string, data []byte) (*image.NRGBA, error) {
	card, err := png.Decode(bytes.NewReader(data))
	if err != nil {
		return nil, err
	}
	src := card.Bounds()
	if src != image.Rect(0, 0, 234, 118) {
		return nil, fmt.Errorf("unexpected Archive card dimensions %v", src)
	}
	bounds, dst := src, src
	switch {
	case strings.HasSuffix(path, ")title_logo"):
		src = image.Rect(0, 63, 234, 118)
		bounds = image.Rect(0, 0, 465, 110)
		dst = bounds
	case strings.HasSuffix(path, ")mom_banner"):
		bounds = image.Rect(0, 0, 512, 512)
		dst = image.Rect(30, 141, 483, 370)
	case strings.HasSuffix(path, ")appeal)0001"):
		bounds = image.Rect(0, 0, 700, 370)
		dst = image.Rect(0, 8, 700, 361)
	}
	out := image.NewNRGBA(bounds)
	draw.CatmullRom.Scale(out, dst, card, src, draw.Src, nil)
	return out, nil
}
