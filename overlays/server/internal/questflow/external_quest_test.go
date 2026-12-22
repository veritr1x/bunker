package questflow

import (
	"os"
	"path/filepath"
	"testing"

	"lunar-tear/server/internal/campaign"
	"lunar-tear/server/internal/mods"
)

// Exercise every server setting through the same reader used by normal
// gameplay. The optional fixture is the manager output from a real Apply.
func TestExternalSettings(t *testing.T) {
	dir := t.TempDir()
	mods.SetPath(filepath.Join(dir, "mods.json"))
	t.Cleanup(func() { mods.SetPath("") })
	raw := []byte(`{"challenge":1,"grants":[],"settings":{
        "expMultiplier":2,"freeSkips":true,"hardEnemies":1.5,"lostItemGems":true,
        "noDuplicateFourStar":true,"pityRewards":true,"rewardMultiplier":4,"shopUnlimited":true,
        "slowSkills":true,"staminaFree":true,"staminaItemsToGold":true,"storyCharacter":10101,
        "storyCharacters":{"-4001001":10112,"10104":10101,"10105":10101,"10111":10101,"10112":10101,"10114":10101},
        "storyFriends":true,"ticketsToGems":true,"unlimitedDailyPlays":true,"weaknessOnly":true}}`)
	if root := os.Getenv("REINCOMP_MOD_FIXTURES"); root != "" {
		data, err := os.ReadFile(filepath.Join(root, "enabled.json"))
		if err != nil {
			t.Fatal(err)
		}
		raw = data
	}
	if err := os.WriteFile(filepath.Join(dir, "external-gameplay.json"), raw, 0600); err != nil {
		t.Fatal(err)
	}
	s := mods.Get()
	if s.ExpMultiplier != 2 || !s.FreeSkips || s.HardEnemies != 1.5 || !s.LostItemGems ||
		!s.NoDuplicateFourStar || !s.PityRewards || s.RewardMultiplier != 4 || !s.ShopUnlimited ||
		!s.SlowSkills || !s.StaminaFree || !s.StaminaItemsToGold || s.StoryCharacter != 10101 ||
		len(s.StoryCharacters.Pairs()) != 6 || !s.StoryFriends || !s.TicketsToGems ||
		!s.UnlimitedDailyPlays || !s.WeaknessOnly {
		t.Fatalf("missing external setting: %+v", s)
	}
	if !s.Comfort() || s.ChallengeBonus(false) != 1 {
		t.Fatal("mixed presets must pause the challenge bonus")
	}
}

// The same documents produced by the example packs. An integration run can
// use the actual local manager output without staging any files in a game.
func TestExternalChallengeRewards(t *testing.T) {
	dir := t.TempDir()
	base := filepath.Join(dir, "mods.json")
	live := filepath.Join(dir, "external-gameplay.json")
	mods.SetPath(base)
	t.Cleanup(func() { mods.SetPath("") })
	write := func(path, text string) {
		t.Helper()
		if err := os.WriteFile(path, []byte(text), 0600); err != nil {
			t.Fatal(err)
		}
	}
	load := func(name, example string) {
		if path := os.Getenv("REINCOMP_MOD_FIXTURES"); path != "" {
			data, err := os.ReadFile(filepath.Join(path, name+".json"))
			if err != nil {
				t.Fatal(err)
			}
			example = string(data)
		}
		write(live, example)
	}
	was := newDayPaused
	t.Cleanup(func() { newDayPaused = was })
	paused := false
	newDayPaused = func(int64) bool { return paused }
	check := func(factor int32) {
		t.Helper()
		main := campaign.QuestTarget{QuestType: campaign.QuestTypeMainQuest}
		got := modScaleDrops(drops(), main)
		t.Logf("gold=%d, regular drops=%d", modScaleGold(100), got[0].Count)
		if modScaleGold(100) != factor*100 || got[0].Count != factor*2 || got[2].Count != 1 {
			t.Fatal("unexpected reward factor or protected item changed")
		}
	}
	check(1)
	load("weakness", `{"settings":{"weaknessOnly":false},"challenge":2,"grants":[]}`)
	check(2)
	if mods.Get().WeaknessOnly {
		t.Fatal("generic challenge relied on the built-in flag")
	}
	paused = true
	check(1)
	paused = false
	write(base, `{"weaknessOnly":true,"hardEnemies":5,"storyFriends":true}`)
	check(10)
	if mods.Get().WeaknessOnly || !mods.Get().StoryFriends {
		t.Fatal("override or inheritance failed")
	}
	load("courtesy", `{"challenge":2,"settings":{"weaknessOnly":false,"freeSkips":true},"grants":[{"item":1002,"to":"gems","amount":450}]}`)
	check(1)
	if modSkipTickets(5) != 0 {
		t.Fatal("external setting missing")
	}
	write(live, `{"settings":{"freeSkips":true,"unknown":true},"challenge":10}`)
	if modSkipTickets(5) != 5 {
		t.Fatal("invalid document partially applied")
	}
	if err := os.Remove(live); err != nil {
		t.Fatal(err)
	}
	check(10)
	if !mods.Get().WeaknessOnly || !mods.Get().StoryFriends {
		t.Fatal("base not restored")
	}
}
