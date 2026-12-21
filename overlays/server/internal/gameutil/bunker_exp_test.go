package gameutil

import "testing"

func TestMaxLevelExp(t *testing.T) {
	thresholds := []int32{0, 0, 100, 300, 600}
	if got := MaxLevelExp(thresholds, 3); got != 300 {
		t.Errorf("max level 3: %d, want 300", got)
	}
	if got := MaxLevelExp(thresholds, 0); got != 600 {
		t.Errorf("no cap: %d, want 600", got)
	}
	if got := MaxLevelExp(nil, 3); got != 0 {
		t.Errorf("no table: %d, want 0", got)
	}
}
