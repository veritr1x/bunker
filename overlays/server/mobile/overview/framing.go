package overview

import "lunar-tear/server/mobile/unityasset"

// Match the installed profile icon against the untrimmed illustration. Some
// characters are seated or off-centre and many have props above their heads.
// Work on thumbnails of just the current player's costume.
func matchIcon(full, icon unityasset.Texture) (x, y, width, score int) {
	const samples = 14
	if min(icon.Width, icon.Height) < samples || min(full.Width, full.Height) < samples {
		return 0, 0, 0, 255
	}
	// Compare brightness on a paper background, ignoring colour in transparent pixels.
	tones := func(t unityasset.Texture) []byte {
		result := make([]byte, t.Width*t.Height)
		for i := range result {
			p := t.RGBA[4*i : 4*i+4]
			result[i] = byte(((int(p[0])+int(p[1])*2+int(p[2]))*int(p[3])/4 + 190*(255-int(p[3]))) / 255)
		}
		return result
	}
	small, stamp := full.Shrink(142), icon.Shrink(samples)
	paper, reference := tones(small), tones(stamp)
	bx, by, bw, bh, best := 0, 0, 0, 0, 255*len(reference)
	// Match the original aspect ratio, including the non-square crossover icon.
	for side := 12; side <= min(78, small.Width); side += 2 {
		height := side * stamp.Height / stamp.Width
		if height > small.Height {
			break
		}
		var offsets [samples * samples]int
		for i := range reference {
			dx := (i%stamp.Width*2 + 1) * side / (2 * stamp.Width)
			dy := (i/stamp.Width*2 + 1) * height / (2 * stamp.Height)
			offsets[i] = dy*small.Width + dx
		}
		step := max(1, side/17)
		for top := 0; top+height <= small.Height; top += step {
		candidate:
			for left := 0; left+side <= small.Width; left += step {
				start, distance := top*small.Width+left, 0
				for i, val := range reference {
					d := int(paper[start+offsets[i]]) - int(val)
					distance += max(d, -d)
					if distance >= best {
						continue candidate
					}
				}
				bx, by, bw, bh, best = left, top, side, height, distance
			}
		}
	}
	return (bx + bw/2) * full.Width / small.Width, (by + bh/2) * full.Height / small.Height, bw * full.Width / small.Width, best / len(reference)
}

// Leave space below the face for the player's name and on either side for
// wide landscape layouts. A missing or unrelated icon uses the normal art.
func focusPortrait(full, icon unityasset.Texture) unityasset.Texture {
	x, y, size, score := matchIcon(full, icon)
	if score > 28 || size == 0 {
		return full.Trim()
	}
	h := max(18*size/10, max(full.Width, full.Height)*34/100)
	w := h * 18 / 10
	x -= w * 53 / 100
	y -= h * 34 / 100
	out := unityasset.Texture{Name: full.Name, Width: w, Height: h, RGBA: make([]byte, w*h*4)}
	x0, x1 := max(0, -x), min(w, full.Width-x)
	for j := max(0, -y); j < min(h, full.Height-y); j++ {
		src := ((y+j)*full.Width + x + x0) * 4
		copy(out.RGBA[(j*w+x0)*4:], full.RGBA[src:src+(x1-x0)*4])
	}
	return out
}
