package memorydb

import (
	"bytes"
	"slices"
	"testing"
)

func TestMissingMamaNewsMedia(t *testing.T) {
	// Missing first slide, missing movie, intact movie, missing whole
	// announcement, feature introduction, then a disabled announcement.
	pages := [][5]int{
		{118, 1, 118, 0, 73}, {118, 2, 119, 0, 74}, {118, 3, 0, 16, 75},
		{119, 1, 0, 15, 94}, {120, 1, 167, 0, 95}, {120, 2, 0, 17, 97},
		{192, 1, 316, 0, 1}, {210, 1, 303, 0, 2},
	}
	news := [][8]int64{
		{18, 19, 1, 10, 20, 118}, {19, 20, 1, 10, 20, 119},
		{20, 21, 1, 10, 20, 120}, {92, 1, 3, 10, 20, 192}, {110, 2, 1, 10, 10, 210},
	}
	for _, tc := range []struct {
		name       string
		lang, card int
	}{
		{"Japan", 1, 99}, {"Japan without card", 1, 0},
		{"English", 2, 99}, {"Korean", 3, 99}, {"Global without card", 2, 0},
	} {
		t.Run(tc.name, func(t *testing.T) {
			media := &MamaNewsMedia{map[int]bool{99: true, 119: true}, map[int]bool{15: true}, tc.card}
			input := encrypt(t, masterOf(t, map[string][]byte{
				"m_dokan": mustMarshal(t, news), "m_dokan_content_group": mustMarshal(t, pages),
				"m_dokan_text": mustMarshal(t, [][]any{{73, tc.lang, "caption"}}),
			}, []string{"m_dokan", "m_dokan_text", "m_dokan_content_group"}))
			client, err := ClientMasterWithNews(input, media)
			if err != nil {
				t.Fatal(err)
			}
			want, runs := slices.Clone(pages), slices.Clone(news)
			want[0][2], want[2][2], want[2][3] = 119, 119, 0
			if tc.card != 0 {
				want[4][2], want[5][2], want[5][3] = 99, 99, 0
				if tc.lang != 1 {
					want[6][2] = 99
				}
			} else {
				runs[2][4] = runs[2][3]
				if tc.lang != 1 {
					runs[3][4] = runs[3][3]
				}
			}
			r, err := OpenReader(write(t, client))
			if err != nil {
				t.Fatal(err)
			}
			defer r.Close()
			got, err := ReadFrom[[5]int](r, "m_dokan_content_group")
			if err != nil || !slices.Equal(got, want) {
				t.Fatalf("pages %v, %v, want %v", got, err, want)
			}
			gotRuns, err := ReadFrom[[8]int64](r, "m_dokan")
			if err != nil || !slices.Equal(gotRuns, runs) {
				t.Fatalf("runs %v, %v, want %v", gotRuns, err, runs)
			}
			again, err := ClientMasterWithNews(client, media)
			if err != nil || !bytes.Equal(client, again) {
				t.Fatalf("repair not stable: %v", err)
			}
		})
	}
}
