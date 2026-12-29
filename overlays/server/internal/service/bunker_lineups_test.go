package service

import (
	"encoding/json"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"

	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
)

// Check the same snapshot that Programs > Content consumes. Check each
// guaranteed slot independently, even when several steps share a shop.
func TestSummonInspectorLineups(t *testing.T) {
	dir := t.TempDir()
	masterdata.SetContentDir(dir)
	t.Cleanup(func() { masterdata.SetContentDir("") })
	cat := loadMaster(t).Get()
	pool := cat.GachaPool
	var rows map[int32]struct {
		Costumes, Weapons, Pool []int32
		Only                    bool
		Draws                   []struct {
			Selection, Weapons []int32
		}
	}
	data, err := os.ReadFile(filepath.Join(dir, "summon-details.json"))
	if err != nil {
		t.Fatal(err)
	}
	if err := json.Unmarshal(data, &rows); err != nil {
		t.Fatal(err)
	}
	for _, e := range cat.GachaEntries {
		id := e.GachaId
		if e.GachaLabelType != model.GachaLabelPremium {
			fs := pool.FeaturedByGacha[id]
			if len(fs.Costumes)+len(fs.Weapons) != 0 {
				t.Errorf("non-premium draw #%d inherited a pickup", id)
			}
		}
		d, ok := rows[id]
		if !ok || e.JapanesePreview { // previews project a different, optional master
			continue
		}
		bp := pool.BannerPools[id]
		if bp == nil || len(d.Draws) != len(e.PricePhases) {
			t.Fatalf("#%d: missing pool or mismatched phases", id)
		}
		available := map[int32]bool{}
		shown := slices.Concat(d.Costumes, d.Pool, d.Weapons)
		count := len(shown)
		for i, phase := range e.PricePhases {
			fixed := map[int32]bool{}
			for _, guaranteed := range []bool{false, true} {
				if guaranteed && phase.FixedCount == 0 || !guaranteed && phase.DrawCount <= phase.FixedCount {
					continue
				}
				for _, r := range japaneseRates(phase, bp, pool, guaranteed) {
					if r.percent > 0 {
						available[r.item.PossessionId] = true
						if guaranteed {
							fixed[r.item.PossessionId] = true
						}
					}
				}
			}
			for _, item := range slices.Concat(d.Draws[i].Selection, d.Draws[i].Weapons) {
				count++
				if !fixed[item] {
					t.Errorf("#%d phase %d: %d can't roll in the guaranteed slot", id, phase.PhaseId, item)
				}
			}
		}
		if count == 0 {
			t.Errorf("#%d: empty inspector lineup", id)
		}
		for _, item := range shown {
			if !available[item] {
				t.Errorf("#%d: inspector shows unavailable item %d", id, item)
			}
		}
		if id == 533001 && (len(d.Costumes) != 5 || len(d.Weapons) != 12 || !d.Only || len(bp.Featured) != 0) {
			t.Error("notice 659 restricts Dusk to five character weapons and twelve standalone weapons")
		}
		if id == 160 && japaneseMaster(t) {
			if len(d.Costumes) != 0 || len(d.Draws[0].Selection) == 0 || len(d.Draws[0].Weapons) == 0 {
				t.Error("JP #160 guarantees Fire only in the final slot")
			}
			body := `<h4>Characters</h4><p><img class="star"></p><p data-costume="31000">unavailable</p>` +
				`<h4>Examples</h4><p><img class="star"></p><p data-weapon="310001">available</p><p data-weapon="310081">unavailable</p>` +
				`<p>Exchange</p>`
			got := campaignExamples(body, e, pool)
			if strings.Contains(got, "unavailable") || strings.Contains(got, "Characters") || !strings.Contains(got, "available") || !strings.Contains(got, "Exchange") {
				t.Errorf("unexpected example list %q", got)
			}
		}
		if (id == 70 || id == 85) && japaneseMaster(t) && !slices.Equal(d.Weapons, regionalPickupWeapons(t, pool, id)) {
			t.Errorf("JP #%d should have only elemental weapon pickups", id)
		}
		// Notices 689 and 809 reuse one image, but have distinct cutoff dates.
		if want := map[int32]int{410: 40, 433: 42}[id]; want > 0 {
			cut := map[int32]int64{410: 1658476799999, 433: 1662019199999}[id]
			if e.PoolThrough != cut || len(d.Pool) != want || len(d.Costumes)+len(bp.Featured) != 0 {
				t.Errorf("#%d: expected %d regular costumes through %d with no pickups", id, want, cut)
			}
			for _, item := range []int32{31020, 35019, 31021, 31022, 32021} {
				if available[item] {
					t.Errorf("#%d inherited a crossover costume %d", id, item)
				}
			}
		}
	}
	// Notice 1592: seven weekly series, then their union, without a rate-up.
	union := map[int32]bool{}
	for id, size := range map[int32]int{600: 11, 601: 16, 602: 19, 603: 4, 604: 5, 605: 11, 609: 9, 610: 75} {
		d := rows[id]
		if !d.Only || len(d.Costumes) != size || len(pool.BannerPools[id].Featured) != 0 {
			t.Errorf("#%d: expected an unboosted selection of %d characters", id, size)
		}
		if id != 610 {
			for _, item := range d.Costumes {
				union[item] = true
			}
		}
	}
	for _, item := range rows[610].Costumes {
		if !union[item] {
			t.Errorf("unexpected finale costume %d", item)
		}
		delete(union, item)
	}
	if len(union) != 0 {
		t.Errorf("missing finale costumes %v", union)
	}
	if len(rows[183].Costumes) != 5 || len(rows[184].Costumes) != 2 {
		t.Error("only the regular Summer summon includes the three returning characters")
	}
	if !slices.Equal(rows[424].Weapons, []int32{320401}) || !slices.Equal(rows[425].Weapons, []int32{320411}) {
		t.Error("Abyssal volumes must each exclude the other volume's weapon")
	}
	if d := rows[514]; len(d.Draws) != 1 || len(d.Draws[0].Selection) != 12 || slices.Contains(d.Draws[0].Selection, 32027) {
		t.Error("the guaranteed Abyssal selection excludes Abyssal Belle")
	}
}
