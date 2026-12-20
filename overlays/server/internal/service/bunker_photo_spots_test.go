package service

import (
	"os"
	"testing"

	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/masterdata/memorydb"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// A photo taken at a photo spot is kept, so the Photo App lists it; opening an
// ornament that has a reward is not, as that row would mark its reward as
// received without paying it.
func TestPhotoSpotAccessIsRecorded(t *testing.T) {
	const photoSpot, rewarded, unknown = 3016101, 1002101, 101
	cat := masterdata.CageOrnamentCatalogForTest(map[int32]int32{photoSpot: 0, rewarded: 1002101})
	u := store.SeedUserState(1, "u", 0, model.DefaultPlatform)

	recordPhoto(cat, u, rewarded, 10)
	recordPhoto(cat, u, unknown, 10)
	if len(u.CageOrnamentRewards) != 0 {
		t.Fatalf("recorded %+v", u.CageOrnamentRewards)
	}
	recordPhoto(cat, u, photoSpot, 20)
	if got := u.CageOrnamentRewards[photoSpot]; got.CageOrnamentId != photoSpot || got.AcquisitionDatetime != 20 || got.LatestVersion != 20 {
		t.Fatalf("photo row %+v", got)
	}
	// Taking it again keeps the first date.
	recordPhoto(cat, u, photoSpot, 30)
	if got := u.CageOrnamentRewards[photoSpot]; got.AcquisitionDatetime != 20 {
		t.Fatalf("photo row after a second visit %+v", got)
	}
}

// On the game data: the photo spots are the ornaments of the Sun and Moon
// stories, and none of the ornaments that pay a reward is one.
func TestPhotoSpotsOnTheGameData(t *testing.T) {
	master := os.Getenv("BUNKER_TEST_MASTER")
	if master == "" {
		t.Skip("BUNKER_TEST_MASTER not set")
	}
	if err := memorydb.Init(master); err != nil {
		t.Fatal(err)
	}
	cat, err := masterdata.LoadCageOrnamentCatalog()
	if err != nil {
		t.Fatal(err)
	}
	if !cat.IsPhotoSpot(3016101) {
		t.Fatal("The Sun I's first photo spot is not one")
	}
	if cat.IsPhotoSpot(1002101) {
		t.Fatal("an ornament with a reward is a photo spot")
	}
	if _, ok := cat.LookupReward(3016101); ok {
		t.Fatal("a photo spot pays a reward")
	}
}
