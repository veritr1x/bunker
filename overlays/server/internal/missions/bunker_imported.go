package missions

import (
	"log"

	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/store"
)

// carryImportedBigHunt brings the Subjugation scores of a save made from an
// official dump into the schedule and week open now (store.ExtState.ImportedBigHunt).
// The game shows, and pays daily rewards by, the best score of the open
// schedule, and shows the open week's scores; the dump's are filed under the
// schedule and week the account was last played in. The scores of its last
// schedule become the open schedule's, and those of its last week the open
// week's, with that week's reward received or not as it was. It runs once, at
// the save's first request.
func carryImportedBigHunt(u *store.UserState, now int64) {
	if !u.Ext.ImportedBigHunt {
		return
	}
	u.Ext.ImportedBigHunt = false
	if holder == nil {
		return
	}
	catalog := holder.Get().BigHunt
	if catalog == nil {
		return
	}

	schedule, last := catalog.ScheduleAt(now), int32(0)
	for k := range u.BigHuntScheduleMaxScores {
		if k.BigHuntScheduleId != schedule && k.BigHuntScheduleId > last {
			last = k.BigHuntScheduleId
		}
	}
	bosses := 0
	for k, score := range u.BigHuntScheduleMaxScores {
		to := store.BigHuntScheduleScoreKey{BigHuntScheduleId: schedule, BigHuntBossId: k.BigHuntBossId}
		if schedule == 0 || k.BigHuntScheduleId != last || score.MaxScore <= u.BigHuntScheduleMaxScores[to].MaxScore {
			continue
		}
		score.LatestVersion = now
		u.BigHuntScheduleMaxScores[to] = score
		bosses++
	}

	week, lastWeek := gametime.WeeklyVersion(now), int64(0)
	for k := range u.BigHuntWeeklyMaxScores {
		if k.BigHuntWeeklyVersion < week && k.BigHuntWeeklyVersion > lastWeek {
			lastWeek = k.BigHuntWeeklyVersion
		}
	}
	attributes := 0
	for k, score := range u.BigHuntWeeklyMaxScores {
		to := store.BigHuntWeeklyScoreKey{BigHuntWeeklyVersion: week, AttributeType: k.AttributeType}
		if k.BigHuntWeeklyVersion != lastWeek || score.MaxScore <= u.BigHuntWeeklyMaxScores[to].MaxScore {
			continue
		}
		score.LatestVersion = now
		u.BigHuntWeeklyMaxScores[to] = score
		attributes++
	}
	if attributes > 0 {
		status := u.BigHuntWeeklyStatuses[lastWeek]
		status.LatestVersion = now
		u.BigHuntWeeklyStatuses[week] = status
	}
	log.Printf("[BigHunt] user %d: imported scores of schedule %d for %d bosses now count for schedule %d, and %d of the last week's for this week",
		u.UserId, last, bosses, schedule, attributes)
}

// BigHuntScheduleAt is the Subjugation schedule open at now, or 0 before SetHolder.
func BigHuntScheduleAt(now int64) int32 {
	if holder == nil || holder.Get().BigHunt == nil {
		return 0
	}
	return holder.Get().BigHunt.ScheduleAt(now)
}
