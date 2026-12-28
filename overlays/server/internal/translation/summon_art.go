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
		for _, part := range []string{"banner", "title_logo", "mom_banner", "appeal)0001"} {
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
					continue // launchSummonArt supplies the missing panel
				}
				suffix := ")" + asset + ")" + part
				specs = append(specs, bannerSpec{
					Path: "ui)gacha)" + lang + suffix, Template: "ui)gacha)ja" + suffix,
					Old: ")ja)", New: ")" + lang + ")", Also: [][2]string{{"/ja/", "/" + lang + "/"}},
				})
			}
		}
	}
	// Older box summons used a different filename for the localized strip.
	// Keep that language's pixels before trying the same campaign in Japanese.
	for _, lang := range []string{"en", "ko"} {
		for _, asset := range []string{"event_312_01", "event_317_01", "event_320_01"} {
			folder := "ui)gacha)" + lang + ")" + asset + ")"
			target := folder + "mom_banner"
			old := ""
			switch {
			case asset == "event_320_01":
				old = "mom_banner_event_mom_banner"
			case asset == "event_317_01" && lang == "ko":
				old = "mom_banner_"
			}
			if old != "" {
				names := [][2]string{{old, "mom_banner"}}
				if old == "mom_banner_" {
					// The Korean sprite stores a trailing space. The bundle path uses an underscore.
					names = append([][2]string{{"mom_banner ", old}}, names...)
				}
				specs = append(specs, bannerSpec{Path: target, Template: folder + old, Also: names, ResizeNames: true})
			}
			specs = append(specs, bannerSpec{
				Path: target, Template: "ui)gacha)ja)" + asset + ")mom_banner",
				Old: ")ja)", New: ")" + lang + ")", Also: [][2]string{{"/ja/", "/" + lang + "/"}},
			})
		}
	}
	// Original replay rows still point directly to 11, before the Fio alias.
	specs = append(specs, bannerSpec{
		Path: "ui)gacha)ja)limited_11)mom_banner", Template: "ui)gacha)ja)limited_05)mom_banner",
		Old: "limited_05", New: "limited_11",
	})
	return specs
}

// The same two reviewed Archive cards cover the lost JP launch bundles,
// and panel_NN.png is the first carousel panel, matched to recordings.
// Summon 11 shows limited_05, which the client has without a panel.
// title_NN.png is the title plate, from the lettering of the game's own
// plates, as the recordings show it. The client
// uses a centered, transparent 512-square sprite for the home carousel.
func launchSummonArt() ([]bannerSpec, error) {
	var specs []bannerSpec
	panels := map[string]string{"limited_05": "panel_11", "limited_12": "panel_12", "limited_16": "panel_16"}
	for _, name := range []string{"limited_05", "limited_12", "limited_16"} {
		card, err := questArt.ReadFile("quest_art/" + name + ".png")
		if name == "limited_05" {
			card, err = nil, nil
		}
		if err != nil {
			return nil, err
		}
		panel, err := questArt.ReadFile("quest_art/" + panels[name] + ".png")
		if err != nil {
			return nil, err
		}
		var title []byte
		if card != nil {
			title, err = questArt.ReadFile("quest_art/" + strings.Replace(panels[name], "panel", "title", 1) + ".png")
			if err != nil {
				return nil, err
			}
		}
		for _, lang := range bannerLanguages {
			for _, part := range []string{"banner", "mom_banner", "title_logo", "appeal)0001"} {
				data := card
				switch part {
				case "appeal)0001":
					data = panel
				case "title_logo":
					data = title
				}
				if data == nil {
					continue
				}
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
	// The panel and the title plate are full size.
	full := image.Rectangle{}
	switch {
	case strings.HasSuffix(path, ")appeal)0001"):
		full = image.Rect(0, 0, 700, 370)
	case strings.HasSuffix(path, ")title_logo"):
		full = image.Rect(0, 0, 465, 110)
	}
	if !full.Empty() {
		if src != full {
			return nil, fmt.Errorf("unexpected dimensions %v for %s", src, path)
		}
		out := image.NewNRGBA(src)
		draw.Draw(out, src, card, image.Point{}, draw.Src)
		return out, nil
	}
	if src != image.Rect(0, 0, 234, 118) {
		return nil, fmt.Errorf("unexpected Archive card dimensions %v", src)
	}
	bounds, dst := src, src
	if strings.HasSuffix(path, ")mom_banner") {
		bounds = image.Rect(0, 0, 512, 512)
		dst = image.Rect(30, 141, 483, 370)
	}
	out := image.NewNRGBA(bounds)
	draw.CatmullRom.Scale(out, dst, card, src, draw.Src, nil)
	return out, nil
}
