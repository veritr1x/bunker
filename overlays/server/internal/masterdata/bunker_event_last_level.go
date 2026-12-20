package masterdata

// withFeaturedLastLevels is a copy of f in which an event's last level, the
// box that refills once emptied, shows its rarer prizes. The levels rebuilt
// from the event's weapons and Advanced Handbooks have no guide for it, so
// none of its prizes was marked Main and its page's Featured Items stayed
// empty. Like the guided last levels (Aurora Dynast's: a few rare materials,
// none a target), its prizes with ten or fewer in the box other than gold
// are featured, without making them targets.
func withFeaturedLastLevels(f eventSummonsFile) eventSummonsFile {
	out := f
	out.Events = make([]EventSummon, len(f.Events))
	for i, e := range f.Events {
		out.Events[i] = e
		if len(e.Levels) == 0 {
			continue
		}
		last := e.Levels[len(e.Levels)-1]
		featured := false
		for _, p := range last.Items {
			featured = featured || p.Main
		}
		if featured {
			continue
		}
		last.Items = append([]BoxPrize(nil), last.Items...)
		for j, p := range last.Items {
			if p.Stock > 0 && p.Stock <= lastLevelFeaturedStock && !(p.Type == 6 && p.Id == 1) {
				last.Items[j].Main = true
			}
		}
		out.Events[i].Levels = append([]EventLevel(nil), e.Levels...)
		out.Events[i].Levels[len(e.Levels)-1] = last
	}
	return out
}

// lastLevelFeaturedStock is the most of one prize a last level holds for it
// to be featured: the rarer prizes, not the common materials.
const lastLevelFeaturedStock = 10
