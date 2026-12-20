package gameutil

import "testing"

func TestApplyExpWithMaxLevel(t *testing.T) {
	thresholds := []int32{0, 0, 100, 300, 600}

	tests := []struct {
		name               string
		exp, maxLevel      int32
		wantLevel, wantExp int32
	}{
		{"below the cap", 150, 3, 2, 150},
		{"overshoot inside the max level", 450, 3, 3, 300},
		{"above the next level", 700, 3, 3, 300},
		{"no per-instance cap", 450, 0, 3, 450},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			level, exp := ApplyExpWithMaxLevel(tt.exp, thresholds, tt.maxLevel)
			if level != tt.wantLevel || exp != tt.wantExp {
				t.Errorf("ApplyExpWithMaxLevel(%d, %d) = (%d, %d), want (%d, %d)", tt.exp, tt.maxLevel, level, exp, tt.wantLevel, tt.wantExp)
			}
		})
	}
}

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
