package runtime

import (
	"math"
	"os"
	"path/filepath"
	"testing"

	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/mods"
)

func TestExternalGrantRules(t *testing.T) {
	dir := t.TempDir()
	mods.SetPath(filepath.Join(dir, "mods.json"))
	t.Cleanup(func() { mods.SetPath("") })
	side := filepath.Join(dir, "external-gameplay.json")
	save := func(data []byte) {
		if err := os.WriteFile(side, data, 0600); err != nil {
			t.Fatal(err)
		}
	}
	raw := []byte(`{"challenge":2,"settings":{"weaknessOnly":false,"freeSkips":true},"grants":[{"item":1002,"to":"gems","amount":450}]}`)
	if root := os.Getenv("REINCOMP_MOD_FIXTURES"); root != "" {
		data, err := os.ReadFile(filepath.Join(root, "courtesy.json"))
		if err != nil {
			t.Fatal(err)
		}
		raw = data
	}
	save(raw)
	rewrite := modRewrite([]masterdata.EntityMConsumableItem{{ConsumableItemId: 1002}}, 1)
	item := model.PossessionTypeConsumableItem
	check := func(id, count int32, expected model.PossessionType, expectedID, expectedCount int32) {
		t.Helper()
		k, n, amount := rewrite(item, id, count)
		if k != expected || n != expectedID || amount != expectedCount {
			t.Fatalf("got grant %d %d x%d", k, n, amount)
		}
	}
	check(1002, 2, model.PossessionTypeFreeGem, 0, 900)
	check(1002, math.MaxInt32, item, 1002, math.MaxInt32)
	check(1002, -1, item, 1002, -1)
	check(404, 1, item, 404, 1)
	save([]byte(`{"challenge":2,"settings":{},"grants":[{"item":1002,"to":"gold","amount":7}]}`))
	check(1002, 2, item, 1, 14)
	if !mods.Get().Comfort() || mods.Get().ChallengeBonus(false) != 1 {
		t.Fatal("conversions must pause the bonus")
	}
	if err := os.Remove(side); err != nil {
		t.Fatal(err)
	}
	check(1002, 2, item, 1002, 2)
}
