package masterdata

import (
	_ "embed"
	"encoding/json"
	"log"

	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// Mama's announcement of new summons ends with a clip of the new characters'
// skills (resources/mv_prmNNN). The summons that began with the announcement
// carried the clip's number as their promotion movie: the summon screen then
// shows its Skills button between Collection and Rates, which plays the clip.
// The number came from the game's servers. summon_movies.json pairs them
// again, by the hour both began in the original Global and Japanese data: a
// summon's dates here can be the calendar's, or always open.
// TestSummonMoviesFileHoldsTheGameData rebuilds the pairs.

//go:embed summon_movies.json
var summonMoviesJSON []byte

func loadSummonMovies() (map[int32]int32, error) {
	var file struct {
		Movies map[int32]int32 `json:"movies"`
	}
	err := json.Unmarshal(summonMoviesJSON, &file)
	return file.Movies, err
}

// withSummonMovies gives the premium summons their clip.
func withSummonMovies(entries []store.GachaCatalogEntry) []store.GachaCatalogEntry {
	movies, err := loadSummonMovies()
	if err != nil {
		log.Printf("summon movies off: %v", err)
		return entries
	}
	n := 0
	for i := range entries {
		e := &entries[i]
		if movie := movies[e.GachaId]; movie != 0 && e.GachaLabelType == model.GachaLabelPremium && e.PromotionMovieAssetId == 0 {
			e.PromotionMovieAssetId = movie
			n++
		}
	}
	log.Printf("summon movies: %d summons", n)
	return entries
}
