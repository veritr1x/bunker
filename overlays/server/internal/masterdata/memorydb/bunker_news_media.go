package memorydb

// MamaNewsMedia describes the promotions an edition and platform can load.
// Card is the generated notice slide, or zero if it could not be built.
type MamaNewsMedia struct {
	Images, Movies map[int]bool
	Card           int
}

// A movie that never starts can leave the player waiting for its completion
// even after Skip. Give missing media an ordinary still page with the same
// caption. Prefer a surviving picture from this announcement, never a picture
// from an unrelated campaign. Global's feature introductions also include
// video-only pages and use the same player.
func (m *MamaNewsMedia) repair(news [][8]int64, pages [][5]int, global bool) (changed, skipped bool) {
	scheduled := func(n [8]int64) bool {
		return (n[2] == 1 || global && n[2] == 3) && n[3] < n[4] && n[3] < 4000000000000
	}
	groups := make(map[int]int)
	for _, n := range news {
		if scheduled(n) {
			groups[int(n[5])] = m.Card
		}
	}
	for _, p := range pages {
		if image, ok := groups[p[0]]; ok && image == m.Card && m.Images[p[2]] {
			groups[p[0]] = p[2]
		}
	}
	unavailable := make(map[int]bool)
	for i, p := range pages {
		image, ok := groups[p[0]]
		if !ok || m.Images[p[2]] || m.Movies[p[3]] {
			continue
		}
		if image == 0 || !m.Images[image] {
			unavailable[p[0]] = true
			continue
		}
		pages[i][2], pages[i][3] = image, 0
		changed = true
	}
	// Last resort on an incomplete installation. The same empty interval
	// as the Skip News mod keeps just this announcement out of the queue
	// without recording it as seen. Restoring the files restores the run.
	for i, n := range news {
		if scheduled(n) && unavailable[int(n[5])] {
			news[i][4] = n[3]
			skipped = true
		}
	}
	return changed, skipped
}
