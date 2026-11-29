package sqlite

import (
	"context"
	"path/filepath"
	"slices"
	"testing"
	"time"

	"lunar-tear/server/internal/database"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/migrations"
)

func TestUpdateUserPreservesUnchangedCollections(t *testing.T) {
	db, err := database.Open(filepath.Join(t.TempDir(), "game.db"))
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	if err := migrations.Up(context.Background(), db); err != nil {
		t.Fatal(err)
	}
	s := New(db, time.Now)
	id, err := s.CreateUser("collections", model.ClientPlatform{})
	if err != nil {
		t.Fatal(err)
	}
	update := func(fn func(*store.UserState)) {
		t.Helper()
		if _, err := s.UpdateUser(id, fn); err != nil {
			t.Fatal(err)
		}
	}
	update(func(u *store.UserState) {
		u.DeckSubWeapons["one"] = []string{"left", "right"}
		u.DeckParts["one"] = []string{"part"}
		u.WeaponSkills["weapon"] = []store.WeaponSkillState{{UserWeaponUuid: "weapon", SlotNumber: 1, Level: 2}}
		u.WeaponAbilities["weapon"] = []store.WeaponAbilityState{{UserWeaponUuid: "weapon", SlotNumber: 1, Level: 3}}
		u.Gifts.NotReceived = append(u.Gifts.NotReceived, store.NotReceivedGiftState{UserGiftUuid: "gift", GiftCommon: store.GiftCommonState{Count: 2, EquipmentData: []byte{3, 4}}})
		u.Gacha.ConvertedGachaMedal.ConvertedMedalPossession = []store.ConsumableItemState{{ConsumableItemId: 8003, Count: 2}}
		u.Gacha.BannerStates[9999] = store.GachaBannerState{GachaId: 9999, BoxDrewCounts: map[int32]int32{7: 1}}
	})
	// Count actual SQLite deletes. Re-inserting the same values would also pass a state comparison.
	if _, err := db.Exec("CREATE TABLE collection_deletes (table_name TEXT)"); err != nil {
		t.Fatal(err)
	}
	for _, table := range []string{"user_deck_sub_weapons", "user_deck_parts", "user_weapon_skills", "user_weapon_abilities", "user_gifts", "user_gacha_converted_medals", "user_gacha_banner_box_drew_counts"} {
		if _, err := db.Exec("CREATE TRIGGER watch_" + table + " AFTER DELETE ON " + table +
			" BEGIN INSERT INTO collection_deletes VALUES ('" + table + "'); END"); err != nil {
			t.Fatal(err)
		}
	}
	update(func(u *store.UserState) { u.Gem.FreeGem++; u.DeckParts["two"] = []string{"other"} })
	var deletes int
	if err := db.QueryRow("SELECT count(*) FROM collection_deletes").Scan(&deletes); err != nil || deletes != 0 {
		t.Fatalf("unrelated rows deleted: %d, %v", deletes, err)
	}
	update(func(u *store.UserState) {
		slices.Reverse(u.DeckSubWeapons["one"])
		delete(u.DeckParts, "one")
		u.WeaponSkills["weapon"][0].Level = 4
		delete(u.WeaponAbilities, "weapon")
		for i, g := range u.Gifts.NotReceived {
			if g.UserGiftUuid == "gift" {
				u.Gifts.NotReceived[i].GiftCommon.EquipmentData[0] = 9
			}
		}
		u.Gacha.ConvertedGachaMedal.ConvertedMedalPossession = nil
		u.Gacha.BannerStates[9999].BoxDrewCounts[7] = 2
	})
	loaded, err := s.LoadUser(id)
	if err != nil {
		t.Fatal(err)
	}
	if !slices.Equal(loaded.DeckSubWeapons["one"], []string{"right", "left"}) || len(loaded.DeckParts["one"]) != 0 || !slices.Equal(loaded.DeckParts["two"], []string{"other"}) {
		t.Fatalf("deck equipment: %+v, %+v", loaded.DeckSubWeapons, loaded.DeckParts)
	}
	skills := loaded.WeaponSkills["weapon"]
	if len(skills) != 1 || skills[0].Level != 4 || len(loaded.WeaponAbilities["weapon"]) != 0 {
		t.Fatalf("weapon skills or abilities: %+v, %+v", skills, loaded.WeaponAbilities)
	}
	var giftData []byte
	for _, g := range loaded.Gifts.NotReceived {
		if g.UserGiftUuid == "gift" {
			giftData = g.GiftCommon.EquipmentData
		}
	}
	if !slices.Equal(giftData, []byte{9, 4}) || len(loaded.Gacha.ConvertedGachaMedal.ConvertedMedalPossession) != 0 || loaded.Gacha.BannerStates[9999].BoxDrewCounts[7] != 2 {
		t.Fatalf("gift data %v or summon state %+v", giftData, loaded.Gacha)
	}
	// A duplicate slot fails after deletions and after the gem update. Both must roll back.
	_, err = s.UpdateUser(id, func(u *store.UserState) {
		u.Gem.FreeGem++
		u.WeaponSkills["weapon"] = append(u.WeaponSkills["weapon"], u.WeaponSkills["weapon"][0])
	})
	if err == nil {
		t.Fatal("duplicate weapon skill slot saved")
	}
	reloaded, err := s.LoadUser(id)
	if err != nil {
		t.Fatal(err)
	}
	if reloaded.Gem != loaded.Gem || !slices.Equal(reloaded.WeaponSkills["weapon"], skills) {
		t.Fatal("partial update after duplicate skill slot")
	}
}
