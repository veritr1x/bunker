package masterdata

import (
	"slices"
	"testing"

	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

func TestContentRerunWindows(t *testing.T) {
	for _, r := range []struct {
		id                  int32
		start, end, convert int64
	}{
		{159, 4090788000000, 4093228799000, 1655258399000},
		{414, 4078713600000, 4086576000000, 1665280799000},
	} {
		lead := parkedReruns[r.id]
		if lead == 0 {
			t.Fatal("missing rerun", r.id)
		}
		for _, tc := range []struct {
			start, end, convert int64
			calendar, content   bool
		}{
			{r.start, r.end, r.convert, false, false},
			{946684800000, alwaysOpenEnd, alwaysOpenEnd, false, true},
			{1652148000000, alwaysOpenEnd, alwaysOpenEnd, false, true},
			{r.start, patcherExpiry, alwaysOpenEnd, false, true},
			{946684800000, alwaysOpenEnd, r.convert, true, false},
			{r.start, patcherExpiry, r.convert, true, false},
		} {
			a, b := rerunWindow(tc.start, tc.end, tc.convert, lead, tc.calendar)
			wa, wb := tc.convert-lead, tc.convert-rerunEndBeforeConvert
			if tc.content {
				wa, wb = tc.start, tc.end
			}
			if a != wa || b != wb {
				t.Errorf("rerun %d %+v: got %d..%d, want %d..%d", r.id, tc, a, b, wa, wb)
			}
		}
	}
}

func TestClosedRerunsStillOffered(t *testing.T) {
	var entries []store.GachaCatalogEntry
	data := map[int32]bool{}
	for _, id := range []int32{159, 414, 800} {
		data[id] = true
		entries = append(entries, store.GachaCatalogEntry{
			GachaId: id, GachaLabelType: model.GachaLabelPremium,
			StartDatetime: 4090788000000, EndDatetime: patcherExpiry,
		})
	}
	if got := offeredHomes(entries, data, data, 1800000000000); !slices.Equal(got, []int32{159, 414}) {
		t.Errorf("offered homes %v", got)
	}
}
