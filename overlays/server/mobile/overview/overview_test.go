package overview

import (
	"database/sql"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"lunar-tear/server/internal/bunkertext"
	md "lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/mobile/unityasset"
)

func write(t *testing.T, path, content string) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(path), 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, []byte(content), 0600); err != nil {
		t.Fatal(err)
	}
}

func execSQL(t *testing.T, path, query string) {
	t.Helper()
	db, err := sql.Open("sqlite", path)
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	if _, err = db.Exec(query); err != nil {
		t.Fatal(err)
	}
}

func TestInstalledLanguages(t *testing.T) {
	root := t.TempDir()
	if textRoot(root) != "" {
		t.Fatal("a missing game cannot have a text catalogue")
	}
	for _, lang := range []string{"ko", "ja", "en"} {
		path := filepath.Join(root, "text", lang)
		if err := os.MkdirAll(path, 0755); err != nil {
			t.Fatal(err)
		}
		if textRoot(root) != path {
			t.Fatalf("expected %s", lang)
		}
	}
}

func TestGuestNoSave(t *testing.T) {
	root := t.TempDir()
	page, err := Guest().Render(root, root, root)
	if err != nil || !strings.Contains(page, `"Guest":true`) || !strings.Contains(page, "Choose game files") {
		t.Fatalf("guest setup should not require a player, master or media: %v", err)
	}
	if _, err := os.Stat(filepath.Join(root, "game.db")); !os.IsNotExist(err) {
		t.Fatal("guest render created a save")
	}
}

func TestSignedInPlayer(t *testing.T) {
	dir := filepath.Join(t.TempDir(), "save #1 & 50%")
	if err := os.MkdirAll(dir, 0700); err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(dir, "game.db")
	if _, err := Read(dir); !errors.Is(err, sql.ErrNoRows) {
		t.Fatalf("no save: %v", err)
	}
	if _, err := os.Stat(path); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("created a save: %v", err)
	}
	schema, err := os.ReadFile("../../migrations/20260416182710_initial_schema.sql")
	if err != nil {
		t.Fatal(err)
	}
	up, _, _ := strings.Cut(string(schema), "-- +goose Down")
	execSQL(t, path, up+`
    INSERT INTO users(user_id,uuid) VALUES (3,'first'),(8,'second');
    INSERT INTO sessions(session_key,user_id,uuid,expire_at) VALUES ('old',3,'first',''),('new',8,'second','');
    INSERT INTO user_profile(user_id,name,favorite_costume_id) VALUES (3,'other-player',0),(8,'<player>',27);
    INSERT INTO user_status(user_id,level,stamina_milli_value,stamina_update_datetime) VALUES (8,23,48500,5000);
    INSERT INTO user_gem(user_id,free_gem,paid_gem) VALUES (8,12045,64);
    INSERT INTO user_consumable_items(user_id,consumable_item_id,count) VALUES (3,1,123),(8,1,98765),(8,2,543);
    INSERT INTO user_costumes(user_id,user_costume_uuid,costume_id,level) VALUES (8,'a',27,40),(8,'b',42,80);
    INSERT INTO user_deck_characters(user_id,user_deck_character_uuid,user_costume_uuid) VALUES (8,'lead','b');
    INSERT INTO user_decks(user_id,deck_type,user_deck_number,power,user_deck_character_uuid01)
        VALUES (8,1,1,5000,'lead'),(8,2,1,0,''),(8,2,2,7800,'lead');
    INSERT INTO user_missions(user_id,mission_id,mission_progress_status_type) VALUES (8,11,1),(8,12,2),(8,13,9);
    INSERT INTO user_main_quest(user_id,head_quest_scene_id) VALUES (8,103);
    INSERT INTO user_quests(user_id,quest_id,clear_count) VALUES (8,10,2),(8,11,0);`)
	old, err := os.Stat(path)
	if err != nil {
		t.Fatal(err)
	}
	snapshot, err := Read(dir)
	if err != nil {
		t.Fatal(err)
	}
	p, saved := snapshot.player, snapshot.saved
	if saved.status == nil || saved.status.StaminaMilliValue != 48500 || saved.status.StaminaUpdateDatetime != 5000 {
		t.Fatal("missing stamina snapshot")
	}
	if p.Name != "<player>" || p.Level != 23 || p.Free != 12045 || p.Paid != 64 || p.Gold != 98765 || saved.favorite != 27 {
		t.Fatalf("bad profile: %+v, favorite %d", p, saved.favorite)
	}
	if p.Team != (deck{Arena: true, Slot: 2, Power: 7800, members: [3]int{42}}) {
		t.Fatalf("deck: %+v", p.Team)
	}
	if len(saved.daily) != 2 || !saved.daily[12] || !saved.daily[13] || saved.head != 103 || !saved.quests[10] || saved.quests[11] {
		t.Fatalf("unexpected progress: %+v", saved)
	}
	html, err := snapshot.Render(dir, dir, dir)
	if err != nil || strings.Contains(html, "other-player") || !strings.Contains(html, `"Costumes":{"Done":0,"Total":0}`) {
		t.Fatalf("missing catalogs should keep shortcuts: %v", err)
	}
	now, err := os.Stat(path)
	if err != nil || old.Size() != now.Size() || !old.ModTime().Equal(now.ModTime()) {
		t.Fatal("reading the launcher changed game.db")
	}
	// New player creates a yet-unassigned device. A previous player's profile
	// must never show up when that device becomes current.
	execSQL(t, path, `INSERT INTO sessions(session_key,user_id,uuid,expire_at) VALUES ('empty',8,'unassigned','')`)
	if _, err = Read(dir); !errors.Is(err, sql.ErrNoRows) {
		t.Fatalf("unassigned: %v", err)
	}
}

func TestDocumentIsInertAndLocalized(t *testing.T) {
	dir := t.TempDir()
	active := filepath.Join(dir, "translation", "active.json")
	write(t, active, `{"language":"fr","bunker":{"launcher.overview.custom":"Bannières personnalisées","launcher.main.options":"</script>"},"game":{"title":"Été"}}`)
	texts := bunkertext.ForLauncher(active)
	name := "</script><script>alert(1)</script>\n&\u2028"
	page, err := document(profile{Name: name}, texts)
	if err != nil {
		t.Fatal(err)
	}
	if strings.Contains(page, "<script>alert") || strings.Contains(page, "__MODEL__") || !strings.Contains(page, digest(script)) || !strings.Contains(page, digest(style)) {
		t.Fatal("unescaped input or missing CSP")
	}
	_, tail, ok := strings.Cut(page, `id="model">`)
	raw, _, _ := strings.Cut(tail, "</script>")
	var data pageData
	if !ok || json.Unmarshal([]byte(raw), &data) != nil || data.Player.Name != name || data.Language != "fr" || data.Text["custom"] != "Bannières personnalisées" || data.Text["options"] != "</script>" || data.Text["open"] == "" {
		t.Fatal("missing or broken text")
	}
	if digest("a\r\nb") != digest("a\nb") {
		t.Fatal("CSP changes on Windows checkout")
	}
}

func TestCatalogCountsCurrentPlayerOnly(t *testing.T) {
	cat := catalog{
		characters: []md.EntityMCharacter{{CharacterId: 1, DefaultCostumeId: 11}, {CharacterId: 2}},
		costumes: []md.EntityMCostume{
			{CostumeId: 11, CharacterId: 1, RarityType: 30, CostumeAssetCategoryType: 1, ActorSkeletonId: 1, AssetVariationId: 11},
			{CostumeId: 12, CharacterId: 1, RarityType: 40},
			{CostumeId: 13, CharacterId: 1, RarityType: 20},
			{CostumeId: 14, CharacterId: 2, RarityType: 40},
		},
		weapons: []md.EntityMWeapon{{WeaponId: 80, WeaponCategoryType: 1, WeaponType: 1, AssetVariationId: 80, RarityType: 30}, {WeaponId: 81, RarityType: 40}, {WeaponId: 82, RarityType: 20}},
		evolutions: []md.EntityMWeaponEvolutionGroup{
			{WeaponEvolutionGroupId: 10, WeaponId: 81, EvolutionOrder: 2},
			{WeaponEvolutionGroupId: 10, WeaponId: 80, EvolutionOrder: 1},
			{WeaponEvolutionGroupId: 12, WeaponId: 82, EvolutionOrder: 1},
			{WeaponEvolutionGroupId: 12, WeaponId: 83, EvolutionOrder: 2},
		},
		groups:   []md.EntityMMissionGroup{{MissionGroupId: 8, MissionCategoryType: 1}, {MissionGroupId: 9, MissionCategoryType: 2}},
		terms:    []md.EntityMMissionTerm{{MissionTermId: 1, StartDatetime: 1000, EndDatetime: 2000}, {MissionTermId: 2, StartDatetime: 3000}},
		missions: []md.EntityMMission{{MissionId: 51, MissionGroupId: 8, MissionTermId: 1}, {MissionId: 52, MissionGroupId: 8, MissionTermId: 2}, {MissionId: 53, MissionGroupId: 9}, {MissionId: 54, MissionGroupId: 8}},
		routes:   []md.EntityMMainQuestRoute{{MainQuestRouteId: 7, SortOrder: 1}},
		chapters: []md.EntityMMainQuestChapter{{MainQuestChapterId: 3, SortOrder: 3}},
		titles:   map[string]string{"quest.main.chapter_title.1.1.3": "Current"},
		story: &md.StoryPath{SceneQuest: map[int32]int32{100: 2}, Chapters: map[int32][]md.StoryChapter{
			7: {{ChapterId: 3, SeasonId: 1, QuestIds: []int32{1, 2}}, {ChapterId: 4, SeasonId: 1, QuestIds: []int32{4}}},
		}},
	}
	p := profile{}
	saved := inventory{favorite: 11, costumes: map[int]bool{11: true, 13: true, 14: true}, weapons: map[int]bool{81: true, 82: true}}
	art := cat.collection(&p, saved)
	if p.Costumes != (count{1, 2}) || p.Weapons != (count{1, 1}) || art.costume != "ch001011" || art.weapon != "wp001080" {
		t.Fatalf("collections: %+v %+v", p, art)
	}
	saved.daily = map[int]bool{51: true, 53: true}
	if got := cat.daily(saved, 1000); got != (count{1, 2}) {
		t.Fatalf("daily missions at start: %+v", got)
	}
	if got := cat.daily(saved, 2000); got != (count{0, 1}) {
		t.Fatalf("daily missions at end: %+v", got)
	}
	saved.head = 100
	saved.quests = map[int]bool{1: true, 3: true, 4: true}
	story := cat.chapter(saved, bunkertext.For(""))
	if story.Title != "Current" || story.Progress != (count{1, 2}) || story.still != "still/season1/still_main_1100301" {
		t.Fatalf("story: %+v", story)
	}
}

func TestContentFollowsSelectionAndGameTime(t *testing.T) {
	dir := t.TempDir()
	cat := catalog{banners: []md.EntityMMomBanner{
		{MomBannerId: 1, DestinationDomainType: 1, BannerAssetName: "one", SortOrderDesc: 2},
		{MomBannerId: 2, DestinationDomainType: 1, BannerAssetName: "two", SortOrderDesc: 1},
		{MomBannerId: 3, DestinationDomainType: 1, BannerAssetName: "expired", SortOrderDesc: 3, EndDatetime: 1850000000000},
		{MomBannerId: 4, DestinationDomainType: 2, BannerAssetName: "other", SortOrderDesc: 4},
	}, titles: map[string]string{"gacha.title.one": "One", "gacha.title.two": "Two"}}
	const now int64 = 1900000000000
	write(t, filepath.Join(dir, "assets", "release", "20240404193219.bin.e"), "abc")
	file := filepath.Join(dir, "patcher", "active.json")
	play := func(mode string) content {
		t.Helper()
		c, _ := cat.schedule(dir, dir, dir, now, bunkertext.For(""))
		if c.Mode != mode {
			t.Fatalf("expected mode %s, got %+v", mode, c)
		}
		return c
	}
	if c := play("setup"); c.bannerAsset != "" {
		t.Fatal("setup must not promote unverified content")
	}
	write(t, file, `{"label":"Full","sha256":"not applied"}`)
	play("setup")
	const valid = `{"sha256":"ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",`
	write(t, file, valid+`"label":"Imported master data"}`)
	play("setup")
	write(t, file, valid+`"label":"Gacha_2"}`)
	play("custom")
	write(t, file, valid+`"label":"Full"}`)
	if c := play("all"); c.Banner != "One" {
		t.Fatalf("selected banner: %+v", c)
	}
	write(t, file, valid+`"label":"custom","choices":{"summons":{"mode":"choose","ids":[2]}}}`)
	if c := play("custom"); c.Banner != "Two" {
		t.Fatalf("custom banner: %+v", c)
	}
	write(t, file, valid+`"label":"custom","choices":{"summons":{"mode":"none"}}}`)
	if c := play("custom"); c.Banner != "" {
		t.Fatalf("no active summons: %+v", c)
	}
	write(t, file, valid+`"label":"custom","choices":{"summons":{"mode":"all"},"record":{"mode":"all"},"variation":{"mode":"all"},"bonus":{"mode":"all"},"shops":{"summons":true,"record":true}}}`)
	play("all")
	write(t, filepath.Join(dir, "calendar.json"), `{"loopStart":1900000000000,"loop":2,"jumpMillis":1209600000,"speed":1}`)
	if c := play("calendar"); c.Loop != 2 || c.Week != 3 || c.Weeks != 144 {
		t.Fatalf("calendar: %+v", c)
	}
}

func TestHomeBannerCrop(t *testing.T) {
	tex := unityasset.Texture{Width: 512, Height: 512, RGBA: make([]byte, 512*512*4)}
	for y := 141; y < 371; y++ {
		for x := 30; x < 482; x++ {
			i := 4 * (y*512 + x)
			tex.RGBA[i], tex.RGBA[i+3] = 147, 255
		}
	}
	cropped := homeBanner(tex)
	if cropped.Width != 452 || cropped.Height != 230 || len(cropped.RGBA) != 452*230*4 || cropped.RGBA[0] != 147 {
		t.Fatal("padded frame not isolated")
	}
	tex.RGBA[0], tex.RGBA[3] = 255, 255
	if got := homeBanner(tex); got.Width != 512 || got.Height != 512 {
		t.Fatal("unexpected crop on artwork outside the standard frame")
	}
}

func TestProfileFraming(t *testing.T) {
	// Put the subject on the right edge, below a detached ornament.
	image := func(w, h int) unityasset.Texture {
		return unityasset.Texture{Width: w, Height: h, RGBA: make([]byte, 4*w*h)}
	}
	full, icon := image(142, 142), image(28, 28)
	for y := 0; y < 28; y++ {
		for x := 0; x < 28; x++ {
			value := byte(25 + (x/4+y/4)%2*100)
			pixel := []byte{value, value, value, 255}
			copy(icon.RGBA[4*(y*28+x):], pixel)
			copy(full.RGBA[4*((62+y)*142+103+x):], pixel)
		}
	}
	full.RGBA[3] = 255
	x, y, size, score := matchIcon(full, icon)
	if x != 117 || y != 76 || size < 26 || size > 30 || score != 0 {
		t.Fatalf("unexpected match: %d %d %d (%d)", x, y, size, score)
	}
	art := focusPortrait(full, icon)
	if art.Height < 48 || art.Width < 80 || art.RGBA[4*(art.Width*17+art.Width/2)+3] == 0 {
		t.Fatal("missing portrait centre")
	}
	if focusPortrait(full, unityasset.Texture{}).Width != full.Trim().Width {
		t.Fatal("missing-icon fallback")
	}
}

func TestContentSupplementIncludesUnlistedHomesAndTwins(t *testing.T) {
	dir := t.TempDir()
	write(t, filepath.Join(dir, "summon-list.json"), `{"homes":[21,77,80],"summons":[{"id":78,"asset":"twin","follows":77}]}`)
	c := catalog{banners: []md.EntityMMomBanner{
		{MomBannerId: 1, DestinationDomainType: 1, DestinationDomainId: 21, BannerAssetName: "one"},
		{MomBannerId: 2, DestinationDomainType: 1, DestinationDomainId: 77, BannerAssetName: "two", StartDatetime: 4090788000000},
		{MomBannerId: 3, DestinationDomainType: 1, DestinationDomainId: 80, BannerAssetName: "two", StartDatetime: 1668132000000},
		{MomBannerId: 4, DestinationDomainType: 1, DestinationDomainId: 77, BannerAssetName: "two", StartDatetime: 1662688800000},
	}}
	home := map[int]int{1: 1}
	extra := c.supplement(dir, home)
	if len(home) != 3 || home[1] != 1 || home[4] != -1 || extra[100000078] != "twin" {
		t.Fatalf("homes %v extra %v", home, extra)
	}
}

func TestContentTotals(t *testing.T) {
	dir := t.TempDir()
	config := map[string]string{}
	for _, family := range []string{"GACHA_PREM", "EVENTS_REC", "EVENTS_VAR", "EVENTS_BONUS"} {
		for i := range "12345" {
			config[family+"_"+"12345"[i:i+1]] = ""
		}
	}
	config["GACHA_PREM_1"] = "1,2"
	config["EVENTS_REC_2"] = "7-9"
	config["EVENTS_BONUS_1"] = "14"
	raw, _ := json.Marshal(config)
	write(t, filepath.Join(dir, "patcher", "config.json"), string(raw))
	cat := catalog{banners: []md.EntityMMomBanner{
		{MomBannerId: 1, DestinationDomainId: 21, BannerAssetName: "one"},
		{MomBannerId: 2, DestinationDomainId: 22, BannerAssetName: "two"},
	}}
	// The installed list identifies the second home banner as unavailable.
	// The third listing reuses the art, the fourth follows a different summon.
	write(t, filepath.Join(dir, "summon-list.json"), `{"homes":[21],"summons":[{"id":30,"asset":"other"},{"id":30,"asset":"other"},{"id":31,"asset":"one"},{"id":32,"asset":"new","follows":50}]}`)
	verify := func(p patch, done, n int, asset string) {
		t.Helper()
		counts, open, extra := cat.contentCount(dir, dir, p)
		if counts.Total != 6 || counts.Done != done || len(open) != n || extra != asset {
			t.Fatalf("unexpected %s total %+v with %v and %s", p.Label, counts, open, extra)
		}
	}
	verify(patch{Label: "Full"}, 6, 2, "other")
	verify(patch{Label: "Rec_2"}, 5, 2, "other")
	verify(patch{Label: "Gacha_1"}, 1, 1, "")
	var p patch
	if err := json.Unmarshal([]byte(`{"label":"custom","choices":{"summons":{"mode":"choose","ids":[100000030,2]},"record":{"mode":"none"},"bonus":{"mode":"choose","ids":[14,14,800]}}}`), &p); err != nil {
		t.Fatal(err)
	}
	verify(p, 2, 1, "other")
	cat.banners = append(cat.banners, md.EntityMMomBanner{MomBannerId: 32, DestinationDomainType: 1, DestinationDomainId: 34, BannerAssetName: "limited_34"})
	config["EVENTS_REC_1"] = "500"
	raw, _ = json.Marshal(config)
	write(t, filepath.Join(dir, "patcher", "config.json"), string(raw))
	verify(patch{Label: "Full"}, 6, 2, "other")
	p.Choices.Record = choice{Mode: "choose", IDs: []int{500}}
	if items, _, _ := cat.contentCount(dir, dir, p); items.Done != 3 || items.Total != 7 {
		t.Fatalf("explicit JP Cage missing from Global counts: %+v", items)
	}
	config["EVENTS_REC_1"] = "500,510"
	config["EVENTS_VAR_1"] = "317"
	raw, _ = json.Marshal(config)
	write(t, filepath.Join(dir, "patcher", "config.json"), string(raw))
	p.Choices.Record = choice{Mode: "choose", IDs: []int{510, 1000510, 2000510}}
	p.Choices.Variation = choice{Mode: "choose", IDs: []int{1000317}}
	if items, _, _ := cat.contentCount(dir, dir, p); items.Done != 6 || items.Total != 12 {
		t.Fatalf("custom run counts: %+v", items)
	}
	if items, _, _ := cat.contentCount(dir, dir, patch{Label: "Full"}); items.Done != 8 || items.Total != 8 {
		t.Fatalf("Everything included an earlier run: %+v", items)
	}
}

func TestOverviewIncludesDistinctReruns(t *testing.T) {
	dir := t.TempDir()
	cat := catalog{banners: []md.EntityMMomBanner{
		{MomBannerId: 470, DestinationDomainType: 1, DestinationDomainId: 410, BannerAssetName: "limited_410"},
		{MomBannerId: 539, DestinationDomainType: 1, DestinationDomainId: 433, BannerAssetName: "limited_410"},
	}}
	write(t, filepath.Join(dir, "summon-list.json"), `{"homes":[410,433],"summons":[{"id":506,"asset":"limited_506"},{"id":9505061,"asset":"limited_506"},{"id":9505062,"asset":"limited_506"}]}`)
	home := map[int]int{}
	cat.supplement(dir, home)
	for _, id := range []int{470, 539, 100000506, 109505061, 109505062} {
		if home[id] == 0 {
			t.Errorf("launcher omitted %d", id)
		}
	}
}

func TestStaminaSnapshot(t *testing.T) {
	cat := catalog{levels: []md.EntityMUserLevel{{UserLevel: 74, MaxStamina: 123}}}
	if cat.stamina(nil, 74, 0) != nil {
		t.Fatal("unknown balance shown")
	}
	for _, tc := range []struct {
		stored int32
		delta  int64
		want   int32
	}{
		{91500, 90000, 92000}, {120000, 1800000, 123000}, {127250, 180000, 127250}, {88000, -5000, 88000}, {0, 0, 0},
	} {
		status := &store.UserStatusState{StaminaMilliValue: tc.stored, StaminaUpdateDatetime: 5000}
		got := cat.stamina(status, 74, 5000+tc.delta)
		if got.Milli != tc.want || got.Limit != 123 || got.MillisPerUnit != 180000 || got.Delay != max(int64(0), -tc.delta) || status.StaminaMilliValue != tc.stored {
			t.Fatalf("unexpected balance for %v: %+v", tc, got)
		}
	}
}
