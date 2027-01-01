package lunarbase

import (
	"errors"

	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/store"
)

// Bunker: Pod Programs › Mission Editor (android_missions.py). "set_missions"
// completes or resets the listed missions in the save:
//
//	status 2 (clear): progress at the target, the reward waiting to be claimed
//	status 9 (reward received): done, and nothing is paid
//	status 1 (in progress): progress 0, as if never started
//
// A reset can name a mission pass too ("pass"): its points and the levels
// claimed go with its missions, in the same write, so its rewards can be
// earned again. A premium pass bought stays bought.
//
// The page reads each mission's target from the master data and sends it, so
// this loads none. A mission already cleared is left as it is when completing
// (a claimed reward is never made claimable again by a stale page), and a
// mission the save has no row for is left alone when resetting. The server's
// tracking (internal/missions) follows on the next request: "Complete N
// missions" and "Clear all daily missions" count what was set here, and a
// mission measured from the save (a level, deck power) clears again by itself.

const (
	missionInProgress     = 1
	missionClear          = 2
	missionRewardReceived = 9
)

type missionSpec struct {
	ID     int32 `json:"id"`
	Target int32 `json:"target"`
}

type missionsSpec struct {
	Status   int32         `json:"status"`
	Missions []missionSpec `json:"missions"`
	Pass     int32         `json:"pass"`
}

func runSetMissions(req *request) (int, error) {
	spec := req.MissionEdit
	if spec == nil || (len(spec.Missions) == 0 && spec.Pass == 0) {
		return 0, errors.New("missions list is empty")
	}
	switch spec.Status {
	case missionInProgress, missionClear, missionRewardReceived:
	default:
		return 0, errors.New("unsupported mission status")
	}
	if spec.Pass < 0 || (spec.Pass != 0 && spec.Status != missionInProgress) {
		return 0, errors.New("a mission pass can only be reset")
	}
	for _, m := range spec.Missions {
		if m.ID <= 0 {
			return 0, errors.New("mission id required")
		}
		if spec.Status != missionInProgress && m.Target <= 0 {
			return 0, errors.New("mission target required")
		}
	}
	db, st, err := openDB(req.DBPath)
	if err != nil {
		return 0, err
	}
	defer db.Close()
	now := gametime.NowMillis()
	applied := 0
	if _, err := st.UpdateUser(req.UserID, func(u *store.UserState) {
		if u.Missions == nil {
			u.Missions = map[int32]store.UserMissionState{}
		}
		if _, ok := u.Ext.MissionPass[spec.Pass]; ok {
			delete(u.Ext.MissionPass, spec.Pass)
			applied++
		}
		for _, m := range spec.Missions {
			rec, ok := u.Missions[m.ID]
			if spec.Status == missionInProgress {
				if !ok || (rec.ProgressValue == 0 && rec.MissionProgressStatusType <= missionInProgress) {
					continue
				}
				// StartDatetime now: a daily mission started before today would be started over anyway.
				u.Missions[m.ID] = store.UserMissionState{MissionId: m.ID, StartDatetime: now,
					MissionProgressStatusType: missionInProgress, LatestVersion: now}
				applied++
				continue
			}
			if rec.MissionProgressStatusType >= missionClear {
				continue
			}
			u.Missions[m.ID] = store.UserMissionState{MissionId: m.ID, StartDatetime: now, ProgressValue: m.Target,
				MissionProgressStatusType: spec.Status, ClearDatetime: now, LatestVersion: now}
			applied++
		}
	}); err != nil {
		return 0, err
	}
	return applied, nil
}
