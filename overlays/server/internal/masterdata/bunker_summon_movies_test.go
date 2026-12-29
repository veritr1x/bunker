package masterdata

import (
	"os"
	"sort"
	"testing"

	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/utils"
)

// announcementTrailers are the clips of Mama's other announcements: a new
// location (1-9, 91, 109, 119, 134, 140, 142), subjugation battles (29) and
// Mythic Slabs (37). A summon that began with one of them never showed it.
var announcementTrailers = map[int32]bool{
	1: true, 2: true, 3: true, 4: true, 5: true, 6: true, 7: true, 8: true, 9: true,
	29: true, 37: true, 91: true, 109: true, 119: true, 134: true, 140: true, 142: true,
}

// summonMovieWindow is how far apart an announcement and its summons begin.
const summonMovieWindow = 60 * 60 * 1000

type summonMovie struct {
	start int64
	movie int32
}

// skillMovies lists the announcements with a skill clip, earliest first, each
// with the first such clip of its pages.
func skillMovies(dokans []EntityMDokan, pages []EntityMDokanContentGroup) []summonMovie {
	sort.SliceStable(pages, func(a, b int) bool { return pages[a].ContentIndex < pages[b].ContentIndex })
	clip := map[int32]int32{}
	for _, p := range pages {
		if p.MovieId == 0 || announcementTrailers[p.MovieId] {
			continue
		}
		if _, ok := clip[p.DokanContentGroupId]; !ok {
			clip[p.DokanContentGroupId] = p.MovieId
		}
	}
	var out []summonMovie
	for _, d := range dokans {
		if movie := clip[d.DokanContentGroupId]; movie != 0 && d.StartDatetime < parkedBannerStart {
			out = append(out, summonMovie{d.StartDatetime, movie})
		}
	}
	sort.SliceStable(out, func(a, b int) bool { return out[a].start < out[b].start })
	return out
}

// setSummonMovies gives each premium summon the clip of the nearest
// announcement that began within the hour of it.
func setSummonMovies(entries []store.GachaCatalogEntry, movies []summonMovie) int {
	n := 0
	for i := range entries {
		e := &entries[i]
		// The Happy Home ticket opened alongside Blessed Dress (clip 74).
		// Neither weapon-only Mama's Choice run offers character skills.
		if e.GachaLabelType != model.GachaLabelPremium || e.PromotionMovieAssetId != 0 || IsMamaChoice(e.GachaId) {
			continue
		}
		best := int64(summonMovieWindow + 1)
		for _, m := range movies {
			gap := m.start - e.StartDatetime
			if gap < 0 {
				gap = -gap
			}
			if gap < best {
				best, e.PromotionMovieAssetId = gap, m.movie
			}
		}
		if e.PromotionMovieAssetId != 0 {
			n++
		}
	}
	return n
}

func TestSummonsTakeTheClipOfTheirAnnouncement(t *testing.T) {
	const hour = 60 * 60 * 1000
	dokans := []EntityMDokan{
		{DokanId: 1, StartDatetime: 100 * hour, DokanContentGroupId: 1},
		{DokanId: 2, StartDatetime: 200 * hour, DokanContentGroupId: 2},               // a new location
		{DokanId: 3, StartDatetime: 300 * hour, DokanContentGroupId: 3},               // no clip
		{DokanId: 4, StartDatetime: parkedBannerStart + hour, DokanContentGroupId: 1}, // parked
		{DokanId: 5, StartDatetime: 100*hour + hour/2, DokanContentGroupId: 5},        // half an hour later
	}
	pages := []EntityMDokanContentGroup{
		{DokanContentGroupId: 1, ContentIndex: 3, MovieId: 54},
		{DokanContentGroupId: 1, ContentIndex: 2, MovieId: 52},
		{DokanContentGroupId: 1, ContentIndex: 1, ImageId: 7},
		{DokanContentGroupId: 2, ContentIndex: 1, MovieId: 91},
		{DokanContentGroupId: 3, ContentIndex: 1, ImageId: 8},
		{DokanContentGroupId: 5, ContentIndex: 1, MovieId: 60},
	}
	premium := model.GachaLabelPremium
	entries := []store.GachaCatalogEntry{
		{GachaId: 1, GachaLabelType: premium, StartDatetime: 100 * hour},
		{GachaId: 2, GachaLabelType: premium, StartDatetime: 100*hour - hour}, // its paid twin, an hour early
		{GachaId: 3, GachaLabelType: premium, StartDatetime: 100*hour + 2*hour},
		{GachaId: 4, GachaLabelType: premium, StartDatetime: 200 * hour},
		{GachaId: 5, GachaLabelType: premium, StartDatetime: 300 * hour},
		{GachaId: 6, GachaLabelType: model.GachaLabelChapter, StartDatetime: 100 * hour},
		{GachaId: 7, GachaLabelType: premium, StartDatetime: parkedBannerStart + hour},
		{GachaId: 8, GachaLabelType: premium, StartDatetime: 100*hour + hour/2 + 1},
		{GachaId: 9, GachaLabelType: premium, StartDatetime: 100 * hour, PromotionMovieAssetId: 3},
	}
	if n := setSummonMovies(entries, skillMovies(dokans, pages)); n != 3 {
		t.Errorf("%d summons took a clip, want 3", n)
	}
	for i, want := range []int32{52, 52, 0, 0, 0, 0, 0, 60, 3} {
		if got := entries[i].PromotionMovieAssetId; got != want {
			t.Errorf("summon %d: clip %d, want %d", entries[i].GachaId, got, want)
		}
	}
}

// The official game showed Skills on Blessed Dress (August 2022), on Holiday
// Dress and its paid multi-step (New Year 2023) and on the Congratulatory
// Dress multi-steps (February 2023), and none on the 15 Million Downloads
// free summons (September 2021).
func TestSummonMoviesOfTheOfficialGame(t *testing.T) {
	movies, err := loadSummonMovies()
	if err != nil {
		t.Fatal(err)
	}
	for id, want := range map[int32]int32{199: 74, 448: 87, 540001: 87, 553001: 92, 554001: 92, 64: 0, 66: 0, ChoiceHappyHome: 0, ChoiceSunMoon: 0} {
		if got := movies[id]; got != want {
			t.Errorf("summon %d: clip %d, want %d", id, got, want)
		}
	}
	for id, movie := range movies {
		if movie <= 0 || announcementTrailers[movie] {
			t.Errorf("summon %d: clip %d", id, movie)
		}
	}
	entries := withSummonMovies([]store.GachaCatalogEntry{
		{GachaId: 448, GachaLabelType: model.GachaLabelPremium},
		{GachaId: 448, GachaLabelType: model.GachaLabelChapter},
		{GachaId: 448, GachaLabelType: model.GachaLabelPremium, PromotionMovieAssetId: 3},
		{GachaId: 64, GachaLabelType: model.GachaLabelPremium},
	})
	for i, want := range []int32{87, 0, 3, 0} {
		if got := entries[i].PromotionMovieAssetId; got != want {
			t.Errorf("entry %d: clip %d, want %d", i, got, want)
		}
	}
}

// Every pair the game data gives is in summon_movies.json. The summons come
// with their original dates: the catalog before the rules, and the recovered
// summons with the start of their region. BUNKER_TEST_LIST=1 lists the pairs.
func TestSummonMoviesFileHoldsTheGameData(t *testing.T) {
	loadTestMaster(t)
	entries, _, err := LoadGachaCatalog()
	if err != nil {
		t.Fatal(err)
	}
	file, err := loadSummonRulesFile()
	if err != nil {
		t.Fatal(err)
	}
	japan := isJapaneseMaster()
	have := map[int32]bool{}
	for _, e := range entries {
		have[e.GachaId] = true
	}
	for _, n := range file.New {
		start := n.Start
		if japan {
			start = n.JPStart
		}
		if start > 0 && !have[n.Id] {
			entries = append(entries, store.GachaCatalogEntry{GachaId: n.Id, GachaLabelType: model.GachaLabelPremium, StartDatetime: start})
		}
	}
	dokans, err := utils.ReadTable[EntityMDokan]("m_dokan")
	if err != nil {
		t.Fatal(err)
	}
	pages, err := utils.ReadTable[EntityMDokanContentGroup]("m_dokan_content_group")
	if err != nil {
		t.Fatal(err)
	}
	if n := setSummonMovies(entries, skillMovies(dokans, pages)); n < 100 {
		t.Errorf("%d summons with a clip", n)
	}
	movies, err := loadSummonMovies()
	if err != nil {
		t.Fatal(err)
	}
	for _, e := range entries {
		if e.PromotionMovieAssetId == 0 {
			continue
		}
		if os.Getenv("BUNKER_TEST_LIST") != "" {
			t.Logf("pair %d %d", e.GachaId, e.PromotionMovieAssetId)
		}
		if got := movies[e.GachaId]; got != e.PromotionMovieAssetId {
			t.Errorf("summon %d (%s): clip %d in the file, %d by the game data", e.GachaId, e.BannerAssetName, got, e.PromotionMovieAssetId)
		}
	}
}
