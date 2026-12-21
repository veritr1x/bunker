package masterdata

// Bunker: up to 2.7.0 the content patcher extended every daily quest set to
// 2099, so with game data patched then they all stay within their period and
// GroupAt (exactly one) finds none; the patcher now adds one set a day, as the
// live game had. For the older game data, LatestOpenGroup is 2.7.0's rule:
// the open set that started last.
func (c *DailyQuestCatalog) LatestOpenGroup(millis int64) (EntityMEventQuestDailyGroup, bool) {
	var found EntityMEventQuestDailyGroup
	ok := false
	for _, group := range c.groups {
		if group.StartDatetime <= millis && millis <= group.EndDatetime && (!ok || group.StartDatetime > found.StartDatetime) {
			found, ok = group, true
		}
	}

	return found, ok
}
