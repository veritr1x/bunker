package masterdata

import "testing"

func TestAwakenStepPrice(t *testing.T) {
	rows := []EntityMCostumeAwakenPriceGroup{
		{CostumeAwakenPriceGroupId: 7, AwakenStepLowerLimit: 4, Gold: 300},
		{CostumeAwakenPriceGroupId: 7, AwakenStepLowerLimit: 1, Gold: 100},
		{CostumeAwakenPriceGroupId: 8, AwakenStepLowerLimit: 2, Gold: 50},
		{CostumeAwakenPriceGroupId: 9, AwakenStepLowerLimit: 1, Gold: -1},
	}
	for _, tt := range []struct {
		group, step, gold int32
		ok                bool
	}{
		{7, 1, 100, true},
		{7, 3, 100, true},
		{7, 4, 300, true},
		{7, 5, 300, true},
		{8, 1, 0, false}, // no price that early
		{8, 2, 50, true},
		{10, 1, 0, false}, // no such group
	} {
		if gold, ok := awakenStepPrice(rows, tt.group, tt.step); gold != tt.gold || ok != tt.ok {
			t.Errorf("group %d step %d: %d, %v, want %d, %v", tt.group, tt.step, gold, ok, tt.gold, tt.ok)
		}
	}
	if _, ok := awakenStepPrice(rows, 9, 1); ok {
		t.Error("a negative price was accepted")
	}
}
