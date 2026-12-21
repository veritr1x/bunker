package lunarbase

import (
	"errors"
	"fmt"

	"lunar-tear/server/internal/missions"
	"lunar-tear/server/internal/pvp"
	"lunar-tear/server/internal/runtime"
)

// Bunker: Pod Programs › Players › Arena points (android_arena.py).
// "set_arena_points" gives a player arena_points Arena points in the season
// open now: their season entry (upstream's pvp_season_entries) is made if
// it is missing, then set. It answers with the points, the season and the
// rank.

// MaxPlayerPoint is the most Arena points a player can be given: far above
// the top bot's, as points past it are reached in normal play.
const MaxPlayerPoint int32 = 999999

type arenaPointsData struct {
	Point    int32 `json:"point"`
	SeasonID int32 `json:"season_id"`
	Rank     int32 `json:"rank"`
}

// arenaCatalogs is the running server's master data, else the one at
// master_data_path.
func arenaCatalogs(req *request, command string) (*runtime.Catalogs, error) {
	if h := missions.RunningHolder(); h != nil {
		return h.Get(), nil
	}
	if req.MasterDataPath == "" {
		return nil, fmt.Errorf("master_data_path required for %s", command)
	}
	h, err := runtime.NewHolder(req.MasterDataPath)
	if err != nil {
		return nil, err
	}
	return h.Get(), nil
}

func runSetArenaPoints(req *request) (int, error) {
	if req.ArenaPoints == nil {
		return 0, errors.New("arena_points required")
	}
	point := *req.ArenaPoints
	if point < 0 || point > MaxPlayerPoint {
		return 0, fmt.Errorf("arena points must be 0–%d", MaxPlayerPoint)
	}
	cats, err := arenaCatalogs(req, "set_arena_points")
	if err != nil {
		return 0, err
	}
	now := giftNow()
	season, ok := pvp.SeasonAt(cats.Pvp.Seasons, now)
	if !ok {
		return 0, errors.New("no Arena season is open")
	}
	db, st, err := openDB(req.DBPath)
	if err != nil {
		return 0, err
	}
	defer db.Close()
	if err := st.OpenPvpSeason(season.PvpSeasonId, false, now); err != nil {
		return 0, err
	}
	if _, err := st.EnsurePvpEntry(season.PvpSeasonId, req.UserID, point, now); err != nil {
		return 0, err
	}
	if err := st.SetPvpEntryPoint(season.PvpSeasonId, req.UserID, point, now); err != nil {
		return 0, err
	}
	rank, err := st.PvpRankForPoint(season.PvpSeasonId, point)
	if err != nil {
		return 0, err
	}
	readData = arenaPointsData{Point: point, SeasonID: season.PvpSeasonId, Rank: rank}
	return 1, nil
}
