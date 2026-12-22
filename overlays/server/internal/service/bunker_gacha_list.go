package service

// bannerSeen keeps the first open offer for each playable run.
type bannerSeen map[string]bool

// first accepts each run key once and always accepts unnamed offers.
func (seen bannerSeen) first(name string) bool {
	if name == "" {
		return true
	}
	if seen[name] {
		return false
	}
	seen[name] = true
	return true
}
