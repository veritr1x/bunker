package translation

import (
	"errors"
	"fmt"
	"image"
	"math"

	"golang.org/x/image/draw"

	"lunar-tear/server/mobile/unityasset"
)

// Only indexed step textures with a vacant reward area and item copy.
// Key by artwork, not catalog id (e.g. the two Automata volumes are swapped).
// Monthly 530001's first step keeps its weapon. Its other steps already
// contain art, as do the free and rate-only steps with no item promised.
var stepPanels = map[int]map[int][]int{
	500001: {3: {2003, 501001}},
	504001: {1: {200004}, 2: {100004, 200004, 1}},
	501001: {1: {100004}},
	503001: {1: {100004}, 2: {200004}, 3: {2003}, 4: {501002}, 5: {401003}},
	512001: {1: {501001, 2003}, 2: {501001, 2003}},
	513001: {1: {501001, 2003}, 2: {501001, 2003}},
	515001: {1: {501001, 2003}, 2: {501001, 2003}},
	516001: {1: {2003}, 3: {311003}},
	517001: {3: {2003}},
	519001: {1: {321010, 321011, 200004}, 2: {312003, 200004}, 3: {2003, 200004}},
	523001: {1: {501001, 2003}, 2: {501001, 2003}, 3: {501001, 2003, 300024, 311003}},
	525001: {1: {2003, 200004}},
	532001: {3: {2003}},
	533001: {1: {2003}, 2: {501002}, 3: {501002}},
	535001: {3: {2003}},
	540001: {3: {2003}},
	553001: {3: {312003, 300023, 300024}},
	555001: {3: {312003, 300023, 300024}},
	900001: {2: {402001, 402002}, 4: {2003, 402001, 402002}},
}

func stepPanelSpecs() []bannerSpec {
	var out []bannerSpec
	for asset, steps := range stepPanels {
		japanOnly := asset == 500001 || asset == 504001 || asset == 516001
		for step, items := range steps {
			for _, lang := range bannerLanguages {
				icons := items
				if asset == 503001 && lang == "ja" {
					if step != 3 && step != 4 {
						continue
					}
					icons = []int{311003}
				}
				// The early JP campaigns have different offers. 516001 has
				// portraits on Global and vacant item slots only in Japanese.
				if ((asset == 501001 || asset == 900001) && lang == "ja") || (japanOnly && lang != "ja") {
					continue
				}
				path := fmt.Sprintf("ui)gacha)%s)step_up_%d)appeal)%04d", lang, asset, step)
				out = append(out, bannerSpec{Path: path, Template: path, Items: icons})
			}
		}
	}
	return out
}

func panelTexture(assets, path string, trim bool) (*image.NRGBA, error) {
	tex, err := unityasset.LargestTexture(bannerBundlePath(assets, path))
	if err != nil {
		return nil, err
	}
	if trim {
		tex = tex.Trim()
	}
	return &image.NRGBA{Pix: tex.RGBA, Stride: 4 * tex.Width, Rect: image.Rect(0, 0, tex.Width, tex.Height)}, nil
}

// Work on a copy decoded from the player's own bundles. Do not touch the
// source, draw over an occupied space, or serve a partial group of icons.
func renderStepPanel(assets string, s bannerSpec) (*image.NRGBA, error) {
	panel, err := panelTexture(assets, s.Path, false)
	if err != nil {
		return nil, err
	}
	return addStepIcons(assets, panel, s.Items)
}

// Both installed textures and translated notice panels use this layout.
func addStepIcons(assets string, panel *image.NRGBA, items []int) (*image.NRGBA, error) {
	if panel.Bounds() != image.Rect(0, 0, 700, 370) || len(items) < 1 || len(items) > 4 {
		return nil, errors.New("unexpected step layout")
	}
	bright := 0
	for y := 97; y < 288; y++ {
		for x := 440; x < 630; x++ {
			c := panel.NRGBAAt(x, y)
			if c.R > 205 && c.G > 174 {
				bright++
			}
		}
	}
	if bright >= 40 {
		return nil, errors.New("occupied step panel")
	}
	// Only return the edits if the whole set can be rendered.
	edited := image.NewNRGBA(panel.Bounds())
	copy(edited.Pix, panel.Pix)
	panel = edited
	// Keep the filigree visible behind a soft light, tinted by the backdrop.
	warm := [3]float64{251, 225, 148}
	if c := panel.NRGBAAt(530, 197); c.B > c.R {
		warm = [3]float64{135, 242, 247}
	}
	for y := 62; y < 345; y++ {
		for x := 390; x < 671; x++ {
			d2 := float64((x-530)*(x-530) + (y-203)*(y-203))
			if d2 >= 140*140 {
				continue
			}
			t := .69 * math.Pow(1-d2/(140*140), 3)
			offset := panel.PixOffset(x, y)
			for k, light := range warm {
				panel.Pix[offset+k] = byte(float64(panel.Pix[offset+k])*(1-t) + light*t)
			}
		}
	}
	positions := [][]image.Point{
		nil, {{530, 203}}, {{530, 158}, {530, 248}}, {{482, 158}, {578, 158}, {530, 248}}, {{482, 158}, {578, 158}, {482, 248}, {578, 248}},
	}
	for i, id := range items {
		path := fmt.Sprintf("ui)material)material%d)material%d_standard", id, id)
		switch id {
		case 1:
			path = "ui)consumable_item)consumable100001)consumable100001_standard"
		case 2003:
			path = "ui)consumable_item)consumable201003)consumable201003_standard"
		}
		icon, err := panelTexture(assets, path, true)
		if err != nil {
			return nil, err
		}
		center := positions[len(items)][i]
		width, height := icon.Bounds().Dx(), icon.Bounds().Dy()
		side := 80
		if len(items) == 1 {
			side = 93
		}
		scale := float64(side) / float64(max(width, height))
		size := image.Pt(int(float64(width)*scale), int(float64(height)*scale))
		dst := image.Rectangle{Max: size}.Add(center.Sub(size.Div(2)))
		draw.CatmullRom.Scale(panel, dst, icon, icon.Bounds(), draw.Over, nil)
	}
	return panel, nil
}
