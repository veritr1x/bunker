package masterdata

import (
	"slices"
	"testing"

	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// The initial catalog term still contains character weapons. Both the
// picker and the activated offer must use the rebuilt general pool.
func TestRegionalPickupsMatchPreview(t *testing.T) {
	loadTestMaster(t)
	pool, err := LoadGachaPool()
	if err != nil {
		t.Fatal(err)
	}
	shop, err := LoadShopCatalog()
	if err != nil {
		t.Fatal(err)
	}
	pool.BuildShopFeatured(shop)
	defer SetElementsForTest(weaponElement, costumeElement)
	pool.loadElements()
	entries := []store.GachaCatalogEntry{
		{GachaId: 70, GachaLabelType: model.GachaLabelPremium, JapaneseCampaign: true},
		{GachaId: 85, GachaLabelType: model.GachaLabelPremium, JapaneseCampaign: true},
	}
	pool.BuildBannerPools(entries)
	for i := range entries {
		entries[i].JapaneseCampaign = false
		entries[i].JapanesePreview = true
	}
	preview := summonDetails(entries, pool)
	for _, e := range entries {
		id := e.GachaId
		var got []int32
		for _, item := range pool.BannerPools[id].Featured {
			got = append(got, item.PossessionId)
		}
		if want := preview[id].Weapons; len(want) == 0 || !slices.Equal(got, want) {
			t.Errorf("summon %d features %v, preview lists %v", id, got, want)
		}
	}
}

func TestJapaneseGlobalIdentity(t *testing.T) {
	home := func(id, dest int32, asset string) EntityMMomBanner {
		return EntityMMomBanner{MomBannerId: id, DestinationDomainId: dest, DestinationDomainType: model.MomBannerDomainGacha, BannerAssetName: asset, EndDatetime: patcherExpiry, StartDatetime: parkedBannerStart}
	}
	gl := home(32, 34, "limited_34")
	jp := home(32, 27, "limited_27")
	rows := []EntityMMomBanner{gl, home(999, 700, "limited_700")}
	var entries []store.GachaCatalogEntry
	for _, r := range japaneseRules {
		if r.Home != 0 {
			rows = append(rows, home(r.Home, r.Id, r.Asset))
		}
		if r.Native {
			entries = append(entries, store.GachaCatalogEntry{GachaId: r.Id, BannerAssetName: r.Asset, GachaLabelType: model.GachaLabelPremium})
		}
	}
	offers := globalOffers(rows, entries, nil)
	if len(offers) != 26 || len(rows) != 12 || len(entries) != 3 {
		t.Fatal("wrong approved set", offers)
	}
	rows[0] = jp
	if got := globalOffers(rows, entries, nil); len(got) != 0 {
		t.Fatal("applied to JP", got)
	}
	rows[0] = gl
	// Refuse a stale mapping, a second home and collisions with new official data.
	for i := range rows {
		if rows[i].MomBannerId == 151 {
			rows[i].DestinationDomainId = 999
		}
	}
	rows = append(rows, home(1000, 9100004, "limited_other"))
	entries = append(entries, store.GachaCatalogEntry{GachaId: 9100010, BannerAssetName: "other"})
	got := globalOffers(rows, entries, []newSummon{{Id: 9000000, Asset: "limited_05"}})
	if len(got) != 22 {
		t.Fatal("collision guard", got)
	}
	for _, o := range got {
		if slices.Contains([]int32{700, 85, 9100004, 9100010, 9100005}, o.Id) {
			t.Fatal("unrelated or conflicting", o)
		}
	}
	initial := []summonListItem{{Id: 9100010, Start: 1234}, {Id: 85}, {Id: 7000}}
	listed, homes := listJapanese(initial, []int32{85}, offers)
	listed, homes = listJapanese(listed, homes, offers)
	if len(listed) != 17 || len(homes) != 10 || !slices.Contains(homes, int32(85)) {
		t.Fatal("closed entries lost or repeated", listed, homes)
	}
	for _, x := range listed {
		if x.Id == 9100010 && (x.Start != 0 || x.Asset != "limited_10") {
			t.Fatal("invented history or wrong art", x)
		}
	}
}

func TestJapaneseExplicitSelection(t *testing.T) {
	offers := []japaneseOffer{{Home: 151, Id: 85, Asset: "limited_85"}, {Id: 9100010, Asset: "limited_10"}}
	ids := []int32{85, 9100010}
	test := func(mode string, open, consent []int32, homeOpen bool, want ...int32) {
		t.Helper()
		choice := contentChoice{}
		choice.Summons.Mode, choice.Summons.Open, choice.Summons.Japanese = mode, open, consent
		offers[0].homeOpen = homeOpen
		es := []store.GachaCatalogEntry{{GachaId: 85, BannerAssetName: "limited_85", EndDatetime: alwaysOpenEnd}, {GachaId: 9100010, BannerAssetName: "limited_10", EndDatetime: alwaysOpenEnd}, {GachaId: 700, BannerAssetName: "limited_700", EndDatetime: patcherExpiry}}
		selectJapanese(es, offers, choice, false)
		for i, e := range es {
			if (e.EndDatetime == alwaysOpenEnd) != slices.Contains(want, e.GachaId) || e.JapaneseCampaign != (i < 2) {
				t.Fatalf("selection %v, id %d", choice, e.GachaId)
			}
		}
	}
	test("", nil, nil, true)
	test("none", ids, ids, true)
	test("all", ids, ids, true)
	test("choose", ids, nil, true)
	test("choose", nil, ids, true)
	test("choose", ids, ids, false, 9100010)
	test("choose", ids, ids, true, 85, 9100010)
	test("choose", ids, []int32{85}, true, 85)
	test("choose", ids, []int32{700}, true)
}
