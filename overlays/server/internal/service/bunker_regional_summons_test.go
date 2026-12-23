package service

import (
	"archive/zip"
	"context"
	"encoding/json"
	"fmt"
	"html"
	"math"
	"net/http/httptest"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"

	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/status"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/gacha"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/runtime"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/utils"
)

func TestRegionalCampaignCostumeName(t *testing.T) {
	dir := t.TempDir()
	files := filepath.Join(dir, "pods", "names")
	if err := os.MkdirAll(files, 0700); err != nil {
		t.Fatal(err)
	}
	data := `{"records":[{"id":33009,"name":"Fractured Soldier\\n ","character_name":"Lars","name_found":true}]}`
	if err := os.WriteFile(filepath.Join(files, "costumes.json"), []byte(data), 0600); err != nil {
		t.Fatal(err)
	}
	saved := archivePaths
	t.Cleanup(func() { archivePaths = saved })
	archivePaths = []string{filepath.Join(dir, "archive", "archive.db")}
	if got := (campaignNames{}).name(&gameText{}, int32(model.PossessionTypeCostume), 33009); got != "Lars · Fractured Soldier" {
		t.Fatalf("unexpected costume label %q", got)
	}
}

// A stale Global sidecar cannot add a historical entry to either region
// or override a native Japanese summon with the optional Global version.
func TestRegionalSummonIsolation(t *testing.T) {
	region := os.Getenv("REINCOMP_TEST_REGION")
	if region != "global" && region != "jp" {
		t.Skip("set REINCOMP_TEST_REGION with the original regional master")
	}
	for _, calendar := range []bool{false, true} {
		t.Run(fmt.Sprintf("%s/calendar=%t", region, calendar), func(t *testing.T) {
			dir := t.TempDir()
			stale := []byte(`{"summons":{"mode":"choose","open":[85,160,9100010],"japanese":[85,160,9100010]}}`)
			if err := os.WriteFile(filepath.Join(dir, "content.json"), stale, 0600); err != nil {
				t.Fatal(err)
			}
			masterdata.SetContentDir(dir)
			t.Cleanup(func() { masterdata.SetContentDir("") })
			if calendar {
				setClock(t, 1665000000000)
			}
			original := bunkerHolder
			bunkerHolder = loadMaster(t)
			t.Cleanup(func() { bunkerHolder = original })
			cat := bunkerHolder.Get()
			checkRegionalNotices(t, false)
			if japaneseMaster(t) != (region == "jp") {
				t.Fatal("wrong regional fixture")
			}
			preview := region == "global" && !calendar
			seen := false
			for _, e := range cat.GachaEntries {
				native := e.GachaId == 70 || e.GachaId == 85 || e.GachaId == 160
				if e.JapanesePreview != (preview && native) || (native && e.JapaneseCampaign) {
					t.Fatalf("native offer %d changed outside the picker", e.GachaId)
				}
				if e.GachaId == 9100010 {
					seen = true
					if !e.JapaneseCampaign || e.BannerAssetName != "limited_10" {
						t.Fatal("wrong Lars preview", e.GachaId)
					}
				}
				// These archived offers are opt-in on either edition. Neither
				// edition should inject them into the historical calendar.
				optional := slices.Contains([]int32{54, 69, 81, 101, 102, 103, 104, 105, 131, 508001, 518001, 520001, 521001}, e.GachaId)
				if e.JapaneseCampaign && (calendar || (!preview && !optional) || gachaActiveAt(e, 1800000000000)) {
					t.Fatalf("unexpected campaign %d", e.GachaId)
				}
			}
			if seen != preview {
				t.Fatal("wrong Global-only preview state")
			}
			if !calendar {
				var listed struct{ Japanese []json.RawMessage }
				data, err := os.ReadFile(filepath.Join(dir, "summon-list.json"))
				if err != nil || json.Unmarshal(data, &listed) != nil {
					t.Fatal("missing list", err)
				}
				want := 13
				if preview {
					want += 26
					checkRegionalPickerDetails(t, dir, cat.GachaPool)
				}
				if len(listed.Japanese) != want {
					t.Fatal("optional list size", len(listed.Japanese))
				}
				// Feed the real first-run catalog to the Python picker test.
				if export := os.Getenv("REINCOMP_TEST_PICKER"); export != "" {
					if err := os.Mkdir(export, 0700); err != nil {
						t.Fatal(err)
					}
					if err := os.WriteFile(filepath.Join(export, "summon-list.json"), data, 0600); err != nil {
						t.Fatal(err)
					}
				}
			}
		})
	}
}

// Exercise the same ZIP loader, profile gate, HTML and links as the client.
// A Global placeholder and a JP-only article share a summon destination.
func checkRegionalNotices(t *testing.T, enabled bool) {
	t.Helper()
	file := filepath.Join(t.TempDir(), "notices.zip")
	out, err := os.Create(file)
	if err != nil {
		t.Fatal(err)
	}
	z := zip.NewWriter(out)
	f, err := z.Create("notices.json")
	if err != nil {
		t.Fatal(err)
	}
	const title = "Paid Only: Fire-Elemental Summons"
	index := map[string]any{
		"notices": []notice{{Id: 1500000085, Title: title, Publish: 1, Type: 3, Body: "original article"}},
		"gacha":   map[string]int32{"85": 1500000085},
		"jpOnly": []notice{
			{Id: japaneseInfoBase + 85, Title: title, Asset: "limited_85", Type: 3, Body: "fire article", Thumb: "banner"},
			{Id: japaneseInfoBase + 9100010, Title: "Abstract Soldier Summons", Asset: "limited_10", Type: 3, Body: "Lars article"},
			{Id: japaneseInfoBase + 9100125, Title: "Paid-Only New Year's Lucky Bag Summons Vol. 1", Asset: "limited_125", Type: 3, Body: "<!--related-summons-->"},
			{Id: japaneseInfoBase + 9100126, Title: "Paid-Only New Year's Lucky Bag Summons Vol. 2", Asset: "limited_126", Type: 3, Body: "<!--related-summons-->"},
			{Id: japaneseInfoBase + 70, Title: "Paid Only: Light-Elemental Featured Summons", Asset: "limited_85", Type: 3, Body: "wrong asset"},
		},
	}
	if err = json.NewEncoder(f).Encode(index); err != nil {
		t.Fatal(err)
	}
	if err = z.Close(); err != nil {
		t.Fatal(err)
	}
	if err = out.Close(); err != nil {
		t.Fatal(err)
	}
	pack := NewNotices(file, func() int64 { return 1800000000000 })
	if !pack.load() {
		t.Fatal("could not load test pack")
	}
	defer pack.zip.Close()
	activeNoticesMu.RLock()
	old := activeNotices
	activeNoticesMu.RUnlock()
	SetNotices(pack)
	defer SetNotices(old)
	get := func(query string, code int) string {
		t.Helper()
		r := httptest.NewRecorder()
		pack.ServeHTTP(r, httptest.NewRequest("GET", "/en/information/?"+query, nil))
		if r.Code != code || r.Header().Get("Cache-Control") != "no-store" {
			t.Fatal(query, r.Code)
		}
		return r.Body.String()
	}
	for _, tab := range []string{"update", "event", "bug"} {
		body := get("tab="+tab, 200)
		show := enabled && tab != "bug"
		if strings.Contains(body, "informationId=1900000085") != show ||
			strings.Contains(body, "informationId=1909100010") != show ||
			strings.Contains(body, "informationId=1500000085") != (!enabled && tab != "bug") ||
			strings.Contains(body, "informationId=1900000070") ||
			strings.Contains(body, "img/banner.webp") != show {
			t.Fatalf("wrong optional notices on %s, enabled=%v", tab, enabled)
		}
	}
	if !strings.Contains(get("informationId=1500000085", 200), "original article") || pack.GachaNotice(85) != 1500000085 {
		t.Fatal("historical notice was replaced")
	}
	if !enabled {
		get("informationId=1900000085", 404)
		get("informationId=1909100010", 404)
		if pack.Title(japaneseInfoBase+85) != "" {
			t.Fatal("stale article available outside selection")
		}
		return
	}
	body := get("informationId=1900000085&tab=event&isIngame=1", 200)
	if !strings.Contains(body, "fire article") || !strings.Contains(body, title+" On Now") || !strings.Contains(body, "/web/en/gacha-details?gachaId=85") ||
		!strings.Contains(body, "JP only") || !strings.Contains(get("informationId=1909100010", 200), "Lars article") {
		t.Fatal("wrong article or details link")
	}
	volume := get("informationId=1909100125", 200)
	if !strings.Contains(volume, "informationId=1909100126") || strings.Contains(volume, "informationId=1909100127") ||
		strings.Contains(volume, "<!--related-summons-->") || pack.jpOnly[9100125].Body != "<!--related-summons-->" {
		t.Fatal("volume links should use the current selection and leave the cached article intact")
	}
	page := httptest.NewRecorder()
	serveGachaDetailsPage(page, httptest.NewRequest("GET", "/web/en/gacha-details?gachaId=85", nil))
	if !strings.Contains(page.Body.String(), "/en/information/?informationId=1900000085") {
		t.Fatal("missing return link to the active notice")
	}
	if bad := get("informationId=1900000070", 200); strings.Contains(bad, "wrong asset") || !strings.Contains(bad, "Draw rates") {
		t.Fatal("wrongly mapped article must fall back to live details")
	}
}

// These offers include every four-star weapon of their element in the
// Global general pool, which has grown since launch.
func regionalPickupWeapons(t *testing.T, pool *masterdata.GachaCatalog, id int32) []int32 {
	t.Helper()
	element, ok := masterdata.ElementByName(map[int32]string{70: "light", 85: "fire"}[id])
	if !ok {
		t.Fatalf("unknown pickup element for #%d", id)
	}
	var want []int32
	for _, weapon := range pool.StandardWeaponsByRarity[model.RaritySSRare] {
		if masterdata.ElementOf(weapon) == element {
			want = append(want, weapon.PossessionId)
		}
	}
	if len(want) == 0 {
		t.Fatalf("no eligible weapons for #%d", id)
	}
	slices.Sort(want)
	return want
}

// Content must display the same pickups and guaranteed slot before and
// after the user opts in. Promotion artwork alone does not imply a pickup.
func checkRegionalPickerDetails(t *testing.T, dir string, pool *masterdata.GachaCatalog) {
	t.Helper()
	var details map[int32]struct {
		Costumes, Weapons []int32
		Pairs             map[int32]int32
		Draws             []struct{ Guarantee string }
	}
	data, err := os.ReadFile(filepath.Join(dir, "summon-details.json"))
	if err != nil || json.Unmarshal(data, &details) != nil {
		t.Fatal("missing summon details", err)
	}
	for _, id := range []int32{70, 85} {
		p := details[id]
		want := regionalPickupWeapons(t, pool, id)
		if len(p.Costumes) != 0 || !slices.Equal(p.Weapons, want) {
			t.Fatalf("preview for #%d: costumes %v, weapons %v, want only weapons %v", id, p.Costumes, p.Weapons, want)
		}
	}
	if p := details[160]; len(p.Draws) != 1 || p.Draws[0].Guarantee != "r4:fire" {
		t.Fatal("missing Fire guarantee in the preview for #160")
	}
	if p := details[9100010]; !slices.Equal(p.Costumes, []int32{33002, 23001}) || !slices.Equal(p.Weapons, []int32{330051}) {
		t.Fatal("wrong Lars lineup in the picker", p)
	} else if p.Pairs[33002] != 330011 || p.Pairs[23001] != 230021 {
		t.Fatal("Lars should be paired with Blade of Judgment and Abnegation", p.Pairs)
	}
}

// Fixture: a Global master patched with the Japanese set plus 159 and
// 414, and its content.json. The harness copies the master and keeps all
// player state in memory. Never point the service at a player's save.
func TestRegionalSummonService(t *testing.T) {
	src := os.Getenv("REINCOMP_TEST_SUMMONS")
	if src == "" {
		t.Skip("set REINCOMP_TEST_SUMMONS to the fixture content.json")
	}
	data, err := os.ReadFile(src)
	if err != nil {
		t.Fatal(err)
	}
	dir := t.TempDir()
	if err = os.WriteFile(filepath.Join(dir, "content.json"), data, 0600); err != nil {
		t.Fatal(err)
	}
	masterdata.SetContentDir(dir)
	gacha.SetRatesPath(filepath.Join(dir, "gacha_rates.json"))
	t.Cleanup(func() { gacha.SetRatesPath("") })
	t.Cleanup(func() { masterdata.SetContentDir("") })
	h, _ := harness(t)
	saved := bunkerHolder
	bunkerHolder = h
	t.Cleanup(func() { bunkerHolder = saved })
	checkRegionalNotices(t, true)
	cat := h.Get()
	pool := cat.GachaPool
	checkRegionalPickerDetails(t, dir, pool)
	ctx := context.Background()
	var choice struct{ Summons struct{ Japanese []int32 } }
	if err = json.Unmarshal(data, &choice); err != nil || len(choice.Summons.Japanese) != 26 {
		t.Fatal("fixture must select 26", err)
	}
	rows, err := utils.ReadTable[masterdata.EntityMWeapon]("m_weapon")
	if err != nil {
		t.Fatal(err)
	}
	kinds := map[int32]int32{}
	for _, r := range rows {
		kinds[r.WeaponId] = r.WeaponType
	}
	seen := map[int32]bool{}
	users := newMemUsers()
	srv := NewGachaServiceServer(users, users, h)
	result, err := srv.GetGachaList(ctx, &pb.GetGachaListRequest{GachaLabelType: []int32{model.GachaLabelPremium}})
	if err != nil {
		t.Fatal(err)
	}
	for _, g := range result.Gacha {
		seen[g.GachaId] = true
		if slices.Contains(choice.Summons.Japanese, g.GachaId) && g.InformationId != japaneseInfoBase+g.GachaId {
			t.Fatalf("wrong in-game information ID on summon %d", g.GachaId)
		}
	}
	basePage := httptest.NewRecorder()
	serveGachaRatePage(basePage, httptest.NewRequest("GET", "/web/en/gacha-rate", nil))
	for _, id := range choice.Summons.Japanese {
		e := findCatalogEntry(cat.GachaEntries, id)
		if !seen[id] || e == nil || !e.JapaneseCampaign || len(e.PricePhases) == 0 || e.MedalConsumableItemId != 0 {
			t.Fatalf("unavailable or wrongly paired %d", id)
		}
		t.Run(e.BannerAssetName, func(t *testing.T) {
			u := newMemUsers()
			api := NewGachaServiceServer(u, u, h)
			title, note, cycles := masterdata.JapaneseTerms(*e)
			page := httptest.NewRecorder()
			serveGachaDetailsPage(page, httptest.NewRequest("GET", fmt.Sprintf("/web/en/gacha-details?gachaId=%d", id), nil))
			body := html.UnescapeString(page.Body.String())
			if page.Code != 200 || title == "" || !strings.Contains(body, title) || !strings.Contains(body, note) ||
				!strings.Contains(body, "<p>JP only</p>") || !strings.Contains(body, "Draw rates") {
				t.Fatal("wrong details page", title)
			}
			if strings.Contains(body, "1999/12/") || strings.Contains(body, "2000/01/") || strings.Contains(body, "2099/12/") {
				t.Fatal("internal window presented as historical dates", id)
			}
			if id == 502001 {
				for _, element := range []string{"Fire", "Water", "Wind", "Light", "Dark"} {
					if !strings.Contains(body, "Guaranteed · "+element) {
						t.Fatal("missing Holiday affinity", element)
					}
				}
			}
			if !strings.Contains(basePage.Body.String(), fmt.Sprintf("gacha-details?gachaId=%d\"", id)) {
				t.Fatal("missing campaign link from generic rates", id)
			}
			notice := toProtoGacha(*e, nil).InformationId
			if notice != japaneseInfoBase+id {
				t.Fatal("unexpected notice", notice)
			}
			info := httptest.NewRecorder()
			(&Notices{}).ServeHTTP(info, httptest.NewRequest("GET", fmt.Sprintf("/en/information/?informationId=%d&isIngame=1", notice), nil))
			rate := httptest.NewRecorder()
			clientId := stepUpGachaId(*e, e.MaxStepNumber)
			serveGachaRatePage(rate, httptest.NewRequest("GET", fmt.Sprintf("/web/en/gacha-rate?gachaId=%d", clientId), nil))
			if info.Code != 200 || rate.Code != 200 || info.Body.String() != page.Body.String() || rate.Body.String() != page.Body.String() {
				t.Fatal("Info or Rates diverged from the displayed draw details", id)
			}
			bp := pool.BannerPools[id]
			if bp == nil {
				t.Fatal("no pool")
			}
			var offered []itemRate
			if id == 9100010 {
				for _, fid := range []int32{33002, 23001, 330051} {
					if !slices.ContainsFunc(bp.Featured, func(i masterdata.GachaPoolItem) bool { return i.PossessionId == fid }) {
						t.Fatal("Lars lineup", fid)
					}
				}
			}
			if id == 70 || id == 85 {
				want := regionalPickupWeapons(t, pool, id)
				var got []int32
				for _, i := range bp.Featured {
					if i.PossessionType != int32(model.PossessionTypeWeapon) || i.RarityType != model.RaritySSRare {
						t.Fatal("unexpected pickup", i)
					}
					got = append(got, i.PossessionId)
				}
				slices.Sort(got)
				if !slices.Equal(got, want) {
					t.Fatalf("featured weapons for #%d: got %v, want %v", id, got, want)
				}
			}
			if id == 160 && len(bp.Featured) > 0 {
				t.Fatal("date-based pickup")
			}
			u.user.Gem = store.UserGemState{PaidGem: 500000, FreeGem: 500000}
			draw := func(p store.GachaPricePhaseEntry, n int32) (*pb.DrawResponse, error) {
				return api.Draw(ctx, &pb.DrawRequest{GachaId: stepUpGachaId(*e, p.StepNumber), GachaPricePhaseId: p.PhaseId, ExecCount: n})
			}
			reject := func(p store.GachaPricePhaseEntry, n int32) {
				t.Helper()
				before := u.user.Gem
				if _, err := draw(p, n); err == nil || before != u.user.Gem {
					t.Fatalf("unexpected charge or accepted invalid draw %d × %d", p.PhaseId, n)
				}
			}
			first := e.PricePhases[0]
			reject(first, 2)
			invalid := first
			invalid.PhaseId = -1
			reject(invalid, 1)
			if cycles > 0 {
				reject(e.PricePhases[1], 1)
			}
			if first.Price > 0 {
				funded := u.user.Gem
				u.user.Gem = store.UserGemState{}
				if first.PriceType == model.PriceTypePaidGem {
					u.user.Gem.FreeGem = 50000
				}
				reject(first, 1)
				u.user.Gem = funded
			}
			for round := int32(0); round < max(cycles, 1); round++ {
				for _, p := range e.PricePhases {
					gid := stepUpGachaId(*e, p.StepNumber)
					res, err := api.GetGacha(ctx, &pb.GetGachaRequest{GachaId: []int32{gid}})
					if err != nil || res.Gacha[gid] == nil || !slices.ContainsFunc(res.Gacha[gid].GachaPricePhase, func(x *pb.GachaPricePhase) bool {
						return x.IsEnabled && x.GachaPricePhaseId == p.PhaseId && x.Price == p.Price && x.DrawCount == p.DrawCount && x.PriceType == p.PriceType
					}) {
						t.Fatalf("disabled phase %d round %d", p.PhaseId, round)
					}
					slots := map[bool][]itemRate{}
					for _, fixed := range []bool{false, true} {
						if fixed && p.FixedCount == 0 || !fixed && p.FixedCount == p.DrawCount {
							continue
						}
						slots[fixed] = japaneseRates(p, bp, pool, fixed)
						checkRegionalRates(t, id, p, slots[fixed], fixed, kinds, pool.CostumeWeaponMap)
						if round == 0 && e.GachaModeType == model.GachaModeBasic {
							offered = append(offered, slots[fixed]...)
						}
					}
					times := int32(1)
					if cycles == 0 {
						times = max(times, p.LimitExecCount)
					}
					if p.PriceType == model.PriceTypeConsumableItem {
						if p.Price <= 0 || p.PriceId <= 0 {
							t.Fatal("missing ticket price", p)
						}
						u.user.ConsumableItems[p.PriceId] = 0
						reject(p, 1)
						u.user.ConsumableItems[p.PriceId] = p.Price * (times + 1)
					}
					for count := int32(0); count < times; count++ {
						want := u.user.Gem
						switch p.PriceType {
						case model.PriceTypePaidGem:
							want.PaidGem -= p.Price
						case model.PriceTypeGem:
							want.FreeGem -= p.Price
						case model.PriceTypeConsumableItem:
							// Ticket draws must leave both gem balances intact.
						default:
							if p.Price != 0 {
								t.Fatal("unknown price type", p)
							}
						}
						got, err := draw(p, 1)
						if err != nil || len(got.GachaResult) != int(p.DrawCount) || u.user.Gem != want {
							t.Fatal("wrong draw or charge", p.PhaseId, err, u.user.Gem, want)
						}
						if p.PriceType == model.PriceTypeConsumableItem && u.user.ConsumableItems[p.PriceId] != p.Price*(times-count) {
							t.Fatal("wrong ticket deduction", p.PhaseId, u.user.ConsumableItems[p.PriceId])
						}
						for i, r := range got.GachaResult {
							fixed := i >= int(p.DrawCount-p.FixedCount)
							if !slices.ContainsFunc(slots[fixed], func(x itemRate) bool {
								return x.percent > 0 && x.item.PossessionId == r.GachaItem.PossessionId && x.item.PossessionType == r.GachaItem.PossessionType
							}) {
								t.Fatalf("draw %d outside published pool %v", i, r.GachaItem)
							}
							if r.GachaItem.PossessionType == int32(model.PossessionTypeCostume) && (r.GachaItemBonus == nil || r.GachaItemBonus.PossessionId == 0 || r.GachaItemBonus.PossessionId != pool.CostumeWeaponMap[r.GachaItem.PossessionId]) {
								t.Fatal("missing paired weapon", r)
							}
						}
						for _, bonus := range p.Bonuses {
							if !slices.ContainsFunc(got.GachaBonus, func(x *pb.GachaBonus) bool {
								return x.PossessionType == bonus.PossessionType && x.PossessionId == bonus.PossessionId && x.Count == bonus.Count
							}) {
								t.Fatal("missing bonus", bonus)
							}
						}
					}
					if cycles == 0 && p.LimitExecCount > 0 {
						reject(p, 1)
					}
				}
			}
			if e.GachaModeType == model.GachaModeBasic {
				// A single page disappears when advancing Unity's carousel.
				minCards := 1
				if e.GachaDecorationType == model.GachaDecorationNormal {
					minCards = 2
				}
				if len(e.PromotionItems) < minCards {
					t.Fatal("too few carousel pages", id)
				}
				for _, card := range e.PromotionItems {
					matches := func(item masterdata.GachaPoolItem) bool {
						return item.PossessionType == card.PossessionType && item.PossessionId == card.PossessionId
					}
					if !slices.ContainsFunc(offered, func(r itemRate) bool {
						return r.percent > 0 && (matches(r.item) || card.PossessionType == int32(model.PossessionTypeWeapon) &&
							r.item.PossessionType == int32(model.PossessionTypeCostume) && pool.CostumeWeaponMap[r.item.PossessionId] == card.PossessionId)
					}) {
						t.Fatal("unobtainable carousel item", id, card)
					}
					if card.IsTarget && !slices.ContainsFunc(bp.Featured, matches) {
						t.Fatal("unfeatured item marked as pickup", id, card)
					}
				}
			}
			if cycles > 0 {
				reject(first, 1)
				bs := u.user.Gacha.BannerStates[id]
				if bs.LoopCount != cycles {
					t.Fatal("cycles", bs.LoopCount)
				}
				for _, p := range buildProtoPricePhases(*e, &bs, &u.user) {
					if p.IsEnabled {
						t.Fatal("enabled exhausted step")
					}
				}
			}
		})
	}
	// These fixtures flip the Record and summon shop switches independently.
	checkRecordExchanges(t, h, os.Getenv("REINCOMP_TEST_EXCHANGES_OFF") != "")
	for _, id := range []int32{159, 414} {
		e := findCatalogEntry(cat.GachaEntries, id)
		if !seen[id] || e == nil {
			t.Fatal("missing rerun", id)
		}
		u := newMemUsers()
		u.user.Gem.FreeGem = 100000
		api := NewGachaServiceServer(u, u, h)
		medal := map[int32]int32{159: 8039, 414: 8092}[id]
		var phase store.GachaPricePhaseEntry
		for _, p := range e.PricePhases {
			if p.DrawCount == model.PremiumMultiPullCount && p.PriceType == model.PriceTypeGem && p.Price == 3000 {
				phase = p
				break
			}
		}
		if phase.DrawCount != model.PremiumMultiPullCount {
			t.Fatal("missing gem ten-pull", id)
		}
		if os.Getenv("REINCOMP_TEST_EXCHANGES_OFF") != "" {
			_, err := api.Draw(ctx, &pb.DrawRequest{GachaId: id, GachaPricePhaseId: phase.PhaseId, ExecCount: 1})
			if err != nil || e.MedalConsumableItemId != 0 || u.user.ConsumableItems[medal] != 0 {
				t.Fatal("draw with closed exchange", id, err)
			}
			continue
		}
		if e.MedalConsumableItemId != medal {
			t.Fatal("wrong rerun shop", id, e.MedalConsumableItemId)
		}
		for i := 0; i < 20; i++ {
			if _, err := api.Draw(ctx, &pb.DrawRequest{GachaId: id, GachaPricePhaseId: phase.PhaseId, ExecCount: 1}); err != nil {
				t.Fatal(err)
			}
		}
		if n := u.user.ConsumableItems[medal]; n != 200 {
			t.Fatal("medal payout", medal, n)
		}
		shop := NewShopServiceServer(u, u, h)
		item := medal*100 + 1
		_, err := shop.Buy(ctx, &pb.BuyRequest{ShopId: medal, ShopItems: map[int32]int32{item: 1}})
		if err != nil || u.user.ConsumableItems[medal] != 0 || u.user.ShopItems[item].BoughtCount != 1 {
			t.Fatal("exchange failed", item, err)
		}
	}
	// A free draw rejects a stale button too, so a balance check cannot
	// accidentally make this test pass.
	for _, id := range []int32{9100014, 159, 414} {
		e := findCatalogEntry(cat.GachaEntries, id)
		savedEnd := e.EndDatetime
		e.EndDatetime = 1577836800000
		_, err := srv.Draw(ctx, &pb.DrawRequest{GachaId: id, GachaPricePhaseId: e.PricePhases[0].PhaseId, ExecCount: 1})
		e.EndDatetime = savedEnd
		if status.Code(err) != codes.FailedPrecondition || status.Convert(err).Message() != "summon is closed" {
			t.Fatal("stale button", id, err)
		}
	}
}

func checkRecordExchanges(t *testing.T, h *runtime.Holder, open bool) {
	t.Helper()
	ctx := context.Background()
	for _, r := range []struct{ summon, chapter, quest, medal, shop, item, costume, weapon int32 }{
		{9100010, 503, 200091, 206, 6086, 608601, 22003, 220061}, // Valley of Light
		{9100030, 505, 200121, 212, 6088, 608801, 25003, 250151}, // City of Discontent
	} {
		cat := h.Get().Shop
		var wantClosedFor int32
		if !open {
			wantClosedFor = r.summon
		}
		cells := cat.ExchangeShopCells[r.shop]
		if len(cells) == 0 {
			t.Fatal("missing Record shop", r.shop)
		}
		for _, cell := range cells {
			if id := cat.ClosedRecordItems[cell.ShopItemId]; id != wantClosedFor {
				t.Fatal("wrong Record shop state", r.shop, cell.ShopItemId, id)
			}
		}
		u := newMemUsers()
		quests := NewQuestServiceServer(u, u, h)
		if u.user.ConsumableItems[r.medal] != 0 {
			t.Fatal("test profile already has Record medals", r.medal)
		}
		// Complete the first quest through the service so drop overrides and
		// medal conversion run before we check what the player can spend.
		for u.user.ConsumableItems[r.medal] < 200 {
			before := u.user.ConsumableItems[r.medal]
			_, err := quests.StartEventQuest(ctx, &pb.StartEventQuestRequest{
				EventQuestChapterId: r.chapter, QuestId: r.quest, UserDeckNumber: 1,
			})
			if err != nil {
				t.Fatal(err)
			}
			done, err := quests.FinishEventQuest(ctx, &pb.FinishEventQuestRequest{
				EventQuestChapterId: r.chapter, QuestId: r.quest,
			})
			if err != nil {
				t.Fatal(err)
			}
			var dropped int32
			for _, drop := range done.DropReward {
				if drop.PossessionType == int32(model.PossessionTypeConsumableItem) && drop.PossessionId == r.medal {
					dropped += drop.Count
				}
			}
			if dropped <= 0 || u.user.ConsumableItems[r.medal] < before+dropped {
				t.Fatal("missing Record medal drop", r.quest, r.medal)
			}
		}
		earned := u.user.ConsumableItems[r.medal]
		costumes, weapons := len(u.user.Costumes), len(u.user.Weapons)
		shop := NewShopServiceServer(u, u, h)
		_, err := shop.Buy(ctx, &pb.BuyRequest{ShopId: r.shop, ShopItems: map[int32]int32{r.item: 1}})
		if !open {
			// A cached exchange button must fail even with sufficient medals.
			if status.Code(err) != codes.FailedPrecondition || status.Convert(err).Message() != "record exchange is closed" {
				t.Fatal("accepted a stale Record exchange", r.shop, err)
			}
			if u.user.ConsumableItems[r.medal] != earned ||
				u.user.ShopItems[r.item].BoughtCount != 0 || len(u.user.Costumes) != costumes || len(u.user.Weapons) != weapons {
				t.Fatal("closed Record exchange changed the test profile", r.shop, err)
			}
			continue
		}
		if err != nil || u.user.ConsumableItems[r.medal] != earned-200 || u.user.ShopItems[r.item].BoughtCount != 1 {
			t.Fatal("Record exchange failed", r.shop, err)
		}
		var costume, weapon bool
		for _, c := range u.user.Costumes {
			costume = costume || c.CostumeId == r.costume
		}
		for _, w := range u.user.Weapons {
			weapon = weapon || w.WeaponId == r.weapon
		}
		if !costume || !weapon {
			t.Fatal("missing Record exchange reward", r.shop, costume, weapon)
		}
	}
}

func checkRegionalRates(t *testing.T, id int32, p store.GachaPricePhaseEntry, rates []itemRate, fixed bool, kinds, pairs map[int32]int32) {
	t.Helper()
	var total, four, characters float64
	// Light constrains every 4★ result. Water and Lucky Bag only limit
	// the category of the guaranteed slot.
	allowed := map[int32][]int32{146: {1, 2, 4}, 9100147: {3, 5, 6}}[id]
	if fixed && allowed == nil {
		allowed = map[int32][]int32{9100125: {1, 2, 6}, 9100126: {3, 4, 5}, 136: {1, 2, 3}, 9100137: {4, 5, 6}}[id]
	}
	available := map[int32]bool{}
	for _, r := range rates {
		item := r.item
		if item.PossessionId == 0 || r.percent < 0 {
			t.Fatal("invalid rate", r)
		}
		total += r.percent
		if fixed && item.RarityType < p.FixedRarityMin {
			t.Fatal("below guaranteed rarity", r)
		}
		if item.RarityType != model.RaritySSRare {
			continue
		}
		four += r.percent
		weapon := item.PossessionType == int32(model.PossessionTypeWeapon)
		if id == 136 || id == 9100137 {
			if !weapon {
				t.Fatal("unexpected Water costume")
			}
			for _, paired := range pairs {
				if paired == item.PossessionId {
					t.Fatal("unexpected Water character pair", item.PossessionId)
				}
			}
		}
		if (id == 146 || id == 9100147) && masterdata.ElementOf(item) != 3 {
			t.Fatal("wrong Light item", r)
		}
		if allowed != nil {
			wid := item.PossessionId
			if !weapon {
				if id == 136 || id == 9100137 {
					t.Fatal("expected a guaranteed weapon", r)
				}
				wid = pairs[wid]
			}
			if !slices.Contains(allowed, kinds[wid]) {
				t.Fatal("wrong weapon type", r)
			}
			if r.percent > 0 {
				available[kinds[wid]] = true
			}
		}
		if !fixed {
			continue
		}
		if (id == 136 || id == 9100137) && masterdata.ElementOf(item) != 5 || id == 160 && masterdata.ElementOf(item) != 2 {
			t.Fatal("wrong Abyss element", r)
		}
		if id == 502001 && masterdata.ElementOf(item) != []int32{0, 2, 5, 6, 3, 1}[p.StepNumber] {
			t.Fatal("wrong Holiday step element", p.StepNumber, r)
		}
		if (id == 93 || id == 500001 && p.StepNumber == 4 || (id == 9604001 || id == 506001) && p.StepNumber == 3) && weapon {
			t.Fatal("missing character guarantee")
		}
		if !weapon {
			characters += r.percent
		}
	}
	for _, kind := range allowed {
		if !available[kind] {
			t.Fatal("missing advertised weapon type", id, kind)
		}
	}
	if math.Abs(total-100) > 1e-6 {
		t.Fatal("rate total", total)
	}
	// A guaranteed 4★ weapon may bring its character, in the usual 40/60 split.
	mixed := id == 502001 || id == 506001 && p.StepNumber < 3 || id == 9100015 || id == 9100125 || id == 9100126
	if fixed && mixed && math.Abs(characters-40) > 1e-3 {
		t.Fatal("4★ character share of the guaranteed slot", id, p.StepNumber, characters)
	}
	if !fixed {
		expected := 5.0
		if id >= 9100095 && id <= 9100098 || id == 500001 && p.StepNumber == 3 {
			expected = 10
		}
		if math.Abs(four-expected) > 0.001 {
			t.Fatal("4★ rate", four, expected)
		}
	}
}
