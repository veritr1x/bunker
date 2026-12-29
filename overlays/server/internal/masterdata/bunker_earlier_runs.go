package masterdata

import (
	_ "embed"
	"encoding/json"
	"slices"
)

// Generated alongside the standalone patcher. IDs are independent of the
// player's language, currently installed windows and summon-list availability.
//
//go:embed earlier_runs.json
var earlierRunData []byte

type EarlierRuns struct {
	Record, Bonus, Summons []int32
}

var earlierByRegion map[string]EarlierRuns

func init() {
	if err := json.Unmarshal(earlierRunData, &earlierByRegion); err != nil {
		panic(err)
	}
}

// EarlierContent lists the base IDs that have a later regional run.
// Historical copies within a chapter are already opt-in in Content.
func EarlierContent(jp bool) EarlierRuns {
	if jp {
		return earlierByRegion["jp"]
	}
	return earlierByRegion["global"]
}

func (r EarlierRuns) EarlierSummon(id int32) bool {
	_, found := slices.BinarySearch(r.Summons, id)
	return found
}
