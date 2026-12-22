package store

import "lunar-tear/server/internal/model"

// DrawLimitReached uses the persisted banner count, which survives daily
// resets. The daily execution count is still checked separately.
func (e GachaCatalogEntry) DrawLimitReached(user *UserState, draws int32) bool {
	if e.MaxDraws <= 0 {
		return false
	}
	count := user.Gacha.BannerStates[e.GachaId].DrawCount
	if e.SharedDrawId != 0 {
		count += user.Gacha.BannerStates[e.SharedDrawId].DrawCount
	}
	return count > e.MaxDraws-draws
}

// DailyDrawUses reads both single-phase counters, even if Content closed
// one volume after it was used. Keep each draw recorded on its own banner.
func (e GachaCatalogEntry) DailyDrawUses(user *UserState, phase int32, day int64) int32 {
	var used int32
	if st := user.Ext.GachaExec[phase]; st.Day == day {
		used = st.Count
	}
	if e.SharedDrawId != 0 {
		if st := user.Ext.GachaExec[e.SharedDrawId*model.PhaseIdMultiplier+1]; st.Day == day {
			used += st.Count
		}
	}
	return used
}
