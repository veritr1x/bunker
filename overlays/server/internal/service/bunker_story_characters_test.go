package service

import (
	"reflect"
	"testing"

	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/translation"
)

func TestStoryMotions(t *testing.T) {
	costumes := []masterdata.EntityMCostume{
		{CostumeId: 10113, ActorId: 1020001}, {CostumeId: 10114, ActorId: 1021001},
		{CostumeId: 24003, ActorId: 1001001}, {CostumeId: 31000, ActorId: 1020005}, {CostumeId: 5, ActorId: 9},
	}
	actors := []masterdata.EntityMActor{
		{ActorId: 1020001, ActorAssetId: "ch020001"}, {ActorId: 1021001, ActorAssetId: "ch021001"},
		{ActorId: 1001001, ActorAssetId: "ch001001"}, {ActorId: 1020005, ActorAssetId: "ch020005"},
	}
	costumes = append(costumes, masterdata.EntityMCostume{CostumeId: 25005, ActorId: 1002001})
	actors = append(actors, masterdata.EntityMActor{ActorId: 1002001, ActorAssetId: "ch002001"})
	got := storyMotions([][2]int32{{10113, 24003}, {10114, 31000}, {10114, 5}, {77, 24003}, {10113, 31000}, {10114, 25005}}, costumes, actors)
	// Hina as 2B: 2B walks like Hina, and Hina's scenes are played at 2B's size. Yuzuki as another Hina costume:
	// she has her own walk; Yuzuki's scenes at her size. Yuzuki as 9S: he walks like Yuzuki. A costume or
	// protagonist the game data lacks asks for nothing, and a costume of the protagonist's own family, as everyone,
	// for a body that fits where the protagonist does.
	want := []translation.Motion{
		{Family: "ch001", Donor: "ch020", Model: "ch001001", DonorModel: "ch020001", NoScenes: true},
		{Family: "ch002", Donor: "ch021", Model: "ch002001", DonorModel: "ch021001", NoScenes: true},
		{Family: "ch001", Donor: "ch020", Model: "ch001001", DonorModel: "ch020001", NoController: true},
		{Family: "ch020", Donor: "ch021", Model: "ch020005", DonorModel: "ch021001", NoController: true},
		{Family: "ch002", Donor: "ch021", Model: "ch002001", DonorModel: "ch021001", NoController: true},
		{Family: "ch001", Donor: "ch020", Model: "ch001001", DonorModel: "ch020001", NoController: true, NoScenes: true},
		{Family: "ch020", Donor: "ch021", Model: "ch020005", DonorModel: "ch021001", NoController: true, NoScenes: true},
		{Family: "ch020", Donor: "ch020", Model: "ch020005", DonorModel: "ch020001", NoController: true, NoScenes: true},
		{Family: "ch002", Donor: "ch021", Model: "ch002001", DonorModel: "ch021001", NoController: true, NoScenes: true},
	}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("%v", got)
	}
}

// Mama's kind is named by minus its actor. Mama shown as 2B: 2B gets a walk, and none of Mama's clips are fitted.
// Hina shown as Mama: Mama moves her own way, nothing is built but a body that fits.
func TestStoryMotionsMama(t *testing.T) {
	costumes := []masterdata.EntityMCostume{{CostumeId: 10113, ActorId: 1020001}, {CostumeId: 24003, ActorId: 1001001}}
	actors := []masterdata.EntityMActor{
		{ActorId: 1020001, ActorAssetId: "ch020001"}, {ActorId: 1001001, ActorAssetId: "ch001001"},
		{ActorId: 4001001, ActorAssetId: "ch001001"}, {ActorId: 4004001, ActorAssetId: "ma004001"}, // Mama's row already replaced
	}
	got := storyMotions([][2]int32{{-4004001, -4001001}, {-4001001, 24003}, {10113, -4001001}, {-5, 24003}}, costumes, actors)
	want := []translation.Motion{
		{Family: "ch001", Donor: "ch020", Model: "ch001001", DonorModel: "ch020001", NoScenes: true},
		// and under Mama's own names, which the game moves her by whatever she looks like
		{Family: "ma001", Donor: "ch020", Model: "ch001001", DonorModel: "ch020001", NoScenes: true},
		{Family: "ma003", Donor: "ch020", Model: "ch001001", DonorModel: "ch020001", NoScenes: true},
		{Family: "ma001", Donor: "ma004", Model: "ma001001", DonorModel: "ma004001", NoController: true, NoScenes: true},
		{Family: "ch001", Donor: "ma001", Model: "ch001001", DonorModel: "ma001001", NoController: true, NoScenes: true},
		{Family: "ma001", Donor: "ch020", Model: "ma001001", DonorModel: "ch020001", NoController: true, NoScenes: true},
	}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("%v", got)
	}
}

// Hina and Yuzuki replaced, in any way: the tower's scripts lose the run switches of their actor objects.
// Anyone else replaced: none.
func TestReplacedWalkers(t *testing.T) {
	if got := replacedWalkers([][2]int32{{10114, 25005}, {10105, 25005}, {10113, 45003}, {10114, 45003}}); !reflect.DeepEqual(got, []int32{19007, 19008}) {
		t.Fatalf("%v", got)
	}
	if got := replacedWalkers([][2]int32{{10114, 45003}}); !reflect.DeepEqual(got, []int32{19007}) { // Yuzuki as his own other costume
		t.Fatalf("%v", got)
	}
	if got := replacedWalkers([][2]int32{{10105, 25005}, {-4001001, 24003}}); got != nil {
		t.Fatalf("%v", got)
	}
}
