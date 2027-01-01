package service

// Pod Programs > Mods > World > Story characters, for the asset server.

import (
	"log"
	"slices"
	"strings"

	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/mods"
	"lunar-tear/server/internal/translation"
	"lunar-tear/server/internal/utils"
)

// StoryMotions are the field motions the Story characters mod may need
// (translation/motions.go builds them): a walk for each chosen costume's model
// family that has none, and the replaced protagonist's scene motions at the
// model's size.
//
// still are the actor objects of the replaced tower walkers, whose run-variation
// switches the tower's scripts are served without (translation/runswitches.go).
func StoryMotions() (motions []translation.Motion, still []int32) {
	pairs := mods.Get().StoryCharacters.Pairs()
	if len(pairs) == 0 {
		return nil, nil
	}
	still = replacedWalkers(pairs)
	costumes, err := utils.ReadTable[masterdata.EntityMCostume]("m_costume")
	if err != nil {
		log.Printf("[Motions] off: %v", err)
		return nil, still
	}
	actors, err := utils.ReadTable[masterdata.EntityMActor]("m_actor")
	if err != nil {
		log.Printf("[Motions] off: %v", err)
		return nil, still
	}
	return storyMotions(pairs, costumes, actors), still
}

// towerWalkers are Hina and Yuzuki, by their own costumes, and the actor
// object each walks the second season's tower as: the only models the game
// gives run variations, which the tower's scripts switch by that object.
var towerWalkers = map[int32]int32{10113: 19008, 10114: 19007}

// replacedWalkers are the actor objects of the tower walkers pairs replace, sorted.
func replacedWalkers(pairs [][2]int32) []int32 {
	var out []int32
	for _, p := range pairs {
		if object, ok := towerWalkers[p[0]]; ok && !slices.Contains(out, object) {
			out = append(out, object)
		}
	}
	slices.Sort(out)
	return out
}

func storyMotions(pairs [][2]int32, costumes []masterdata.EntityMCostume, actors []masterdata.EntityMActor) []translation.Motion {
	asset := map[int32]string{}
	for _, a := range actors {
		asset[a.ActorId] = a.ActorAssetId
	}
	model := map[int32]string{} // costume -> its model ("ch001001", of the family "ch001")
	for _, c := range costumes {
		if a := asset[c.ActorId]; len(a) > 5 {
			model[c.CostumeId] = a
		}
	}
	// Mama, Papa and Carrier are named by minus their actor (android_story_characters.py: SIDE).
	modelOf := func(id int32) string {
		if id < 0 {
			// By name, not from the actor table: once one of them is replaced its row there has the new model.
			return sideModels[id]
		}
		return model[id]
	}
	var controllers, scenes, bodies []translation.Motion
	for _, p := range pairs {
		donor, chosen := modelOf(p[0]), modelOf(p[1])
		if donor == "" || chosen == "" {
			continue
		}
		family := chosen[:5]
		// Also in another costume of their own, which can be wider than the one the story shows.
		bodies = append(bodies, translation.Motion{Family: family, Donor: donor[:5], Model: chosen, DonorModel: donor, NoController: true, NoScenes: true})
		if donor[:5] == family {
			continue
		}
		if strings.HasPrefix(family, plainFamilies) {
			continue // moves its own way: nothing to build
		}
		// Standing, walking and running: Hina's or Yuzuki's, at the model's size (for a family with none of its own).
		walk := hinaFamily
		if maleFamilies[family] {
			walk = yuzukiFamily
		}
		if family != walk {
			controllers = append(controllers, translation.Motion{Family: family, Donor: walk, Model: chosen, DonorModel: walk + "001", NoScenes: true})
		}
		if strings.HasPrefix(donor, plainFamilies) {
			// The game moves the one that follows you by its own controller, whatever model it shows: the
			// same walk under that name, at the model's size. None of its clips fit a person.
			for _, own := range sideFamilies(donor[:5]) {
				controllers = append(controllers, translation.Motion{Family: own, Donor: walk, Model: chosen, DonorModel: walk + "001", NoScenes: true})
			}
			continue
		}
		// The story's scenes play the protagonist's own clips: those, at the model's size.
		scenes = append(scenes, translation.Motion{Family: family, Donor: donor[:5], Model: chosen, DonorModel: donor, NoController: true})
	}
	return slices.Concat(controllers, scenes, bodies)
}

// A character the story never walks has no field motions (2B, 9S, A2 and the
// other guests). It borrows a grown protagonist's of its own build: Hina's, or
// Yuzuki's for these, the male ones. The replaced protagonist's own would make
// 2B walk like the Cage's little girl.
const hinaFamily, yuzukiFamily = "ch020", "ch021"

// Mama's kind: a body nothing of a person's motions fits, nor theirs a person.
const plainFamilies = "ma"

var sideModels = map[int32]string{-4001001: "ma001001", -4004001: "ma004001", -4002001: "ma002001"} // Mama, Papa, Carrier

// sideFamilies are the model families the story shows one of Mama's kind as (android_story_characters.py: SIDE).
func sideFamilies(family string) []string {
	if family == "ma001" {
		return []string{"ma001", "ma003"} // Mama
	}
	return []string{family}
}

var maleFamilies = map[string]bool{
	"ch002": true, // 9S
	"ch016": true, // The World-Ender
	"ch017": true, // Emil
	"ch044": true, // Joker
	"ch046": true, // Fox
	"ch047": true, // Crow
}
