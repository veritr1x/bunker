package mods

import (
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
)

func TestSubjugationUsesExistingChallengeBonus(t *testing.T) {
	for _, factor := range []float64{1, 1.5, 2, 3, 5} {
		settings := Settings{HardEnemies: factor}
		want := settings.ChallengeBonus(false)
		if err := json.Unmarshal([]byte(`{"hardEnemiesSubjugation":true}`), &settings); err != nil {
			t.Fatal(err)
		}
		if !settings.HardEnemiesSubjugation || settings.Comfort() || settings.ChallengeBonus(false) != want {
			t.Fatalf("Subjugation changed the challenge bonus at ×%g", factor)
		}
	}
}

// The optional directory contains the output of build/mod_server.py run with
// free skips, a 450-gem ticket exchange and a triple EXP multiplier.
func TestExternalServerPacks(t *testing.T) {
	dir := os.Getenv("REINCOMP_HOST_PROFILE")
	if dir == "" {
		dir = t.TempDir()
		data := []byte(`{"challenge":1,"grants":[{"amount":450,"item":1002,"to":"gems"}],"settings":{"expMultiplier":3,"freeSkips":true}}`)
		if err := os.WriteFile(filepath.Join(dir, "external-gameplay.json"), data, 0600); err != nil {
			t.Fatal(err)
		}
	}
	base := Settings{StaminaFree: true, ExpMultiplier: 2}
	current := withExternal(filepath.Join(dir, "mods.json"), base)
	if !current.StaminaFree || !current.FreeSkips || current.ExpFactor() != 3 {
		t.Fatal("server settings did not inherit the host's preferences or apply the pack options")
	}
	if currency, count, ok := current.ExternalGrant(1002, 2); !ok || currency != "gems" || count != 900 {
		t.Fatalf("ticket exchange returned %q %d %v", currency, count, ok)
	}
	if base.FreeSkips || base.ExpFactor() != 2 || base.hasExternalGrants() {
		t.Fatal("modified the original preferences")
	}
}

// A pack may set every mod of the Mods page, the later ones too (app/mod_settings.py).
func TestExternalPacksSetTheLaterMods(t *testing.T) {
	data := []byte(`{"challenge":1,"grants":[],"settings":{"allInOne":true,"freeHiddenStories":true,"hardEnemies":2,"hardEnemiesSubjugation":true,"shopPacksUnlimited":true}}`)
	base := Settings{StaminaFree: true}
	current, err := mergeExternal(data, base)
	if err != nil {
		t.Fatal(err)
	}
	if !current.AllInOne || !current.FreeHiddenStories || !current.ShopPacksUnlimited || !current.HardEnemiesSubjugation || current.HardEnemies != 2 {
		t.Fatalf("the pack's mods were not all taken: %+v", current)
	}
	if !current.StaminaFree || !current.Comfort() {
		t.Fatal("the player's own mod was lost, or the pack's comfort mods do not count")
	}
	if base.AllInOne || base.FreeHiddenStories || base.ShopPacksUnlimited || base.HardEnemiesSubjugation {
		t.Fatal("modified the original preferences")
	}
}
