package translation

// The Map introduction (Dokan 92) uses the same missing slide for both
// captions. Keep its original text and timing. Only borrow the layout of the
// adjacent slide, never its picture, and prefer a real 316 when present.
const mapNewsPath = "ui)mom_promotion)ja)banner)prm316"

var mapNewsTemplate = bannerSpec{
	Path: mapNewsPath, Template: "ui)mom_promotion)ja)banner)prm315",
	Old: "prm315", New: "prm316",
}

// mapNewsPixels draws a folded map, trail and location pin once per cache
// revision. The template is 720 x 365, ASTC 6x6, bottom row first. Constant
// colour blocks keep the slide independent of image codecs and game assets.
func mapNewsPixels() []byte {
	const cols, rows = 120, 61
	const paper, shadow, ink, gold = 0xe6ddbb, 0xb9a986, 0x292b29, 0xcbae74
	abs := func(i int) int { return max(i, -i) }
	colour := func(x, y int) int {
		dx, dy := x-72, y-18
		r2 := dx*dx + dy*dy
		switch {
		case r2 <= 12:
			return paper
		case r2 <= 81 || (dy > 0 && dy+abs(dx)*2 <= 17):
			return 0x9d492e
		case r2 <= 110 || (dy > 0 && dy+abs(dx)*2 <= 20):
			return ink
		}
		if x >= 30 && x < 90 {
			fold := (x - 30) / 20
			slope := (x - 30) % 20
			if fold == 1 {
				slope = 19 - slope
			}
			if top := 21 - slope/3; y >= top && y < top+27 {
				// Plot the route across the three folds.
				if abs(x-39)+abs(y-36) <= 3 {
					return ink
				}
				if x > 40 && x <= 70 && x%5 < 3 && abs(y-(32+abs(x-51)/3)) <= 1 {
					return 0x795637
				}
				if fold == 1 {
					return shadow
				}
				return paper
			}
		}
		edge := min(x, cols-1-x)
		if abs(edge-16)+abs(y-30) <= 2 || (y == 30 && edge >= 5 && edge < 26) {
			return gold
		}
		if (edge == 3 && (y < 11 || y > 49) || (y == 3 || y == 57) && edge < 12) && min(edge, y, rows-1-y) >= 3 {
			return gold
		}
		if x%10 == 0 || y%10 == 0 {
			return 0x363934
		}
		return ink
	}
	return newsPixels(colour)
}

func newsPixels(colour func(x, y int) int) []byte {
	const cols, rows = 120, 61
	out := make([]byte, 0, cols*rows*16)
	for y := rows - 1; y >= 0; y-- {
		for x := 0; x < cols; x++ {
			c := colour(x, y)
			r, g, b := byte(c>>16), byte(c>>8), byte(c)
			// ASTC LDR void-extent block with 16-bit RGBA channels.
			out = append(out, 0xfc, 0xfd, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, r, r, g, g, b, b, 0xff, 0xff)
		}
	}
	return out
}
