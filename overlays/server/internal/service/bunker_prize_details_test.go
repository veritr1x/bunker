package service

import (
	"net/http/httptest"
	"strings"
	"testing"

	"lunar-tear/server/internal/bunkertext"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

func dreamPrizes() []masterdata.Prize {
	return []masterdata.Prize{
		{Name: "Gems", Type: 12, Qty: 300000, Stock: 1},
		{Name: "Gems", Type: 12, Qty: 100, Stock: 1000},
		{Name: "Karma Stone", Type: 5, Id: 315001, Qty: 10, Weight: 1000},
	}
}

func TestPrizeSectionShowsWhatIsLeft(t *testing.T) {
	users := newMemUsers()
	users.user.EnsureMaps()
	users.user.Gacha.BannerStates[200001] = store.GachaBannerState{GachaId: 200001, BoxDrewCounts: map[int32]int32{1: 250}}
	SetWebUsers(users)
	defer SetWebUsers(nil)
	r := httptest.NewRequest("GET", "/web/en/gacha-details?gachaId=200001&userId=1&sessionKey=x", nil)
	page := prizeSectionHTML(r, &gameText{lang: "en", words: bunkertext.For("en")}, 200001, dreamPrizes())
	for _, want := range []string{"<h2>Prizes</h2>", "Gems ×300,000", "1 of 1 left", "Gems ×100", "750 of 1,000 left", "Karma Stone ×10", "unlimited"} {
		if !strings.Contains(page, want) {
			t.Fatalf("missing %q in:\n%s", want, page)
		}
	}
}

func TestPrizeSectionWithoutThePlayer(t *testing.T) {
	SetWebUsers(nil)
	r := httptest.NewRequest("GET", "/web/en/gacha-details?gachaId=200001", nil)
	page := prizeSectionHTML(r, &gameText{lang: "en", words: bunkertext.For("en")}, 200001, dreamPrizes())
	// The stock as the notice gave it, without what's left.
	if !strings.Contains(page, "Gems ×300,000") || !strings.Contains(page, "stock 1") || strings.Contains(page, "of 1 left") {
		t.Fatalf("page without a player:\n%s", page)
	}
}

func TestPrizeSectionUsesLocalizedPossessionNames(t *testing.T) {
	SetWebUsers(nil)
	activePack(t, map[string]any{
		"format":   1,
		"language": "zh-Hans",
		"name":     "简体中文",
		"bunker":   map[string]any{"ingame.panels.gems": "宝石"},
		"game":     map[string]any{"material.name.315001": "业报石"},
	})
	prizes := append(dreamPrizes(), masterdata.Prize{Name: "Fallback Prize", Type: 5, Id: 999999, Qty: 1})
	r := httptest.NewRequest("GET", "/web/en/gacha-details?gachaId=200001", nil)
	page := prizeSectionHTML(r, &gameText{lang: "en", words: bunkertext.For("en")}, 200001, prizes)
	for _, want := range []string{"宝石 ×", "业报石 ×10", "Fallback Prize ×1"} {
		if !strings.Contains(page, want) {
			t.Fatalf("missing %q in:\n%s", want, page)
		}
	}
}

// ConsumableItem (type=6) prizes resolve their display name indirectly through
// m_consumable_item's art key (e.g. Skip Ticket id=2003 -> consumable_item.name.201003),
// not by raw item ID, and unknown consumable IDs fall back to p.Name.
func TestPrizeSectionLocalizesConsumableItemViaAssetKey(t *testing.T) {
	loadMaster(t)
	SetWebUsers(nil)
	if got := consumableTextKeys()[2003]; got != "consumable_item.name.201003" {
		t.Fatalf("Skip Ticket asset key = %q, want consumable_item.name.201003", got)
	}
	archiveText(t, map[string]string{
		"consumable_item.name.201003": "Skip Ticket",
	})
	activePack(t, map[string]any{
		"format":   1,
		"language": "zh-Hans",
		"name":     "简体中文",
		"bunker": map[string]any{
			"ingame.panels.item": "道具 {id}",
		},
		"game": map[string]any{
			"consumable_item.name.201003": "跳过券",
			"consumable_item.name.2003":   "Wrong Raw ID Key",
		},
	})
	prizes := []masterdata.Prize{
		{Name: "Skip Ticket", Type: int32(model.PossessionTypeConsumableItem), Id: 2003, Qty: 10, Weight: 1000},
		{Name: "Unknown Ticket", Type: int32(model.PossessionTypeConsumableItem), Id: 999999, Qty: 1, Weight: 100},
	}
	r := httptest.NewRequest("GET", "/web/en/gacha-details?gachaId=200001", nil)
	gt := openGameText()
	defer gt.close()
	page := prizeSectionHTML(r, gt, 200001, prizes)
	for _, want := range []string{"跳过券 ×10", "Unknown Ticket ×1"} {
		if !strings.Contains(page, want) {
			t.Fatalf("missing %q in:\n%s", want, page)
		}
	}
	for _, bad := range []string{"Skip Ticket", "Wrong Raw ID Key", "道具 999999", "Item 999999"} {
		if strings.Contains(page, bad) {
			t.Fatalf("unexpected %q in:\n%s", bad, page)
		}
	}
}

// Japanese and Korean clients never receive active-pack translations in prizeSectionHTML.
func TestPrizeSectionIsolatesJapaneseAndKoreanClients(t *testing.T) {
	SetWebUsers(nil)
	activePack(t, map[string]any{
		"format":   1,
		"language": "zh-Hans",
		"name":     "简体中文",
		"bunker": map[string]any{
			"ingame.summons.prizes":    "奖品",
			"ingame.summons.stock":     "库存 {n}",
			"ingame.summons.unlimited": "不限",
			"ingame.panels.gems":       "宝石",
		},
		"game": map[string]any{
			"gem.name":             "宝石",
			"material.name.315001": "天命石",
		},
	})
	leaks := []string{"奖品", "库存", "不限", "宝石", "天命石"}
	for _, lang := range []string{"ja", "ko"} {
		r := httptest.NewRequest("GET", "/web/"+lang+"/gacha-details?gachaId=200001", nil)
		gt := &gameText{lang: "en", words: bunkertext.For(lang)}
		page := prizeSectionHTML(r, gt, 200001, dreamPrizes())
		for _, want := range []string{"<h2>Prizes</h2>", "Gems ×300,000", "stock 1", "Karma Stone ×10", "unlimited"} {
			if !strings.Contains(page, want) {
				t.Errorf("%s missing %q in:\n%s", lang, want, page)
			}
		}
		for _, bad := range leaks {
			if strings.Contains(page, bad) {
				t.Errorf("%s leaked %q in:\n%s", lang, bad, page)
			}
		}
	}
}

// Self-contained representative subset of the real zh-Hans language pack format
// (runs with no external files or master data required).
func TestPrizeSectionWithRealZhHansPackSubset(t *testing.T) {
	SetWebUsers(nil)
	activePack(t, map[string]any{
		"format":   1,
		"language": "zh-Hans",
		"name":     "简体中文",
		"version":  "test-subset",
		"bunker": map[string]any{
			"ingame.panels.gems":         "宝石",
			"ingame.panels.item":         "道具 {id}",
			"ingame.summons.prizes":      "奖品",
			"ingame.summons.prizes_info": "每次召唤获得 1 件奖品；限量奖品按剩余数量加权抽取。",
			"ingame.summons.stock":       "库存 {n}",
			"ingame.summons.unlimited":   "不限",
		},
		"game": map[string]any{
			"gem.name":             "宝石",
			"material.name.311003": "某种技术书：上级",
			"material.name.312003": "黑珍珠",
			"material.name.315001": "天命石",
			"material.name.322002": "天顶光华",
			"material.name.325001": "精金",
		},
		"master": map[string]any{},
	})
	prizes := []masterdata.Prize{
		{Name: "Gems", Type: 12, Qty: 300000, Stock: 1},
		{Name: "Advanced Handbook", Type: 5, Id: 311003, Qty: 5, Stock: 5},
		{Name: "Black Pearl", Type: 5, Id: 312003, Qty: 1, Stock: 3},
		{Name: "Karma Stone", Type: 5, Id: 315001, Qty: 10, Weight: 1000},
		{Name: "Zenith's Brilliance", Type: 5, Id: 322002, Qty: 1, Stock: 2},
		{Name: "Adamant", Type: 5, Id: 325001, Qty: 1, Weight: 500},
	}
	r := httptest.NewRequest("GET", "/web/en/gacha-details?gachaId=200001", nil)
	page := prizeSectionHTML(r, &gameText{lang: "en", words: bunkertext.For("en")}, 200001, prizes)
	for _, want := range []string{
		"<h2>奖品</h2>",
		"宝石 ×300,000", "库存 1",
		"某种技术书：上级 ×5", "库存 5",
		"黑珍珠 ×1", "库存 3",
		"天命石 ×10", "不限",
		"天顶光华 ×1", "库存 2",
		"精金 ×1",
		"每次召唤获得 1 件奖品；限量奖品按剩余数量加权抽取。",
	} {
		if !strings.Contains(page, want) {
			t.Fatalf("missing %q in:\n%s", want, page)
		}
	}
}

// HTML special characters in localized prize names and headings must be escaped,
// and empty packs, blank strings, nil gameText, or unknown IDs must fall back cleanly.
func TestPrizeSectionEscapesHTMLAndFallsBackCleanly(t *testing.T) {
	SetWebUsers(nil)

	t.Run("html_escaping", func(t *testing.T) {
		activePack(t, map[string]any{
			"format":   1,
			"language": "zh-Hans",
			"name":     "简体中文",
			"bunker": map[string]any{
				"ingame.summons.prizes": `Prizes <&> "Box"`,
			},
			"game": map[string]any{
				"gem.name":             `<img src=x onerror="alert(1)">&Gems`,
				"material.name.315001": `<b>"Karma" & <Stone></b>`,
			},
		})
		r := httptest.NewRequest("GET", "/web/en/gacha-details?gachaId=200001", nil)
		page := prizeSectionHTML(r, &gameText{lang: "en", words: bunkertext.For("en")}, 200001, dreamPrizes())
		for _, bad := range []string{"<img ", "<b>", `"Karma"`} {
			if strings.Contains(page, bad) {
				t.Fatalf("unescaped HTML %q in:\n%s", bad, page)
			}
		}
		for _, want := range []string{
			"<h2>Prizes &lt;&amp;&gt; &#34;Box&#34;</h2>",
			"&lt;img src=x onerror=&#34;alert(1)&#34;&gt;&amp;Gems ×300,000",
			"&lt;b&gt;&#34;Karma&#34; &amp; &lt;Stone&gt;&lt;/b&gt; ×10",
		} {
			if !strings.Contains(page, want) {
				t.Fatalf("missing escaped %q in:\n%s", want, page)
			}
		}
	})

	t.Run("empty_pack_and_blank_values", func(t *testing.T) {
		cases := []map[string]any{
			{"format": 1, "language": "zh-Hans", "name": "简体中文", "bunker": map[string]any{}, "game": map[string]any{}, "master": map[string]any{}},
			{"format": 1, "language": "zh-Hans", "name": "简体中文", "bunker": map[string]any{"ingame.panels.gems": ""}, "game": map[string]any{"gem.name": "", "material.name.315001": ""}},
		}
		prizes := append(dreamPrizes(), masterdata.Prize{Name: "Unknown Prize", Type: 5, Id: 999999, Qty: 2})
		for i, pack := range cases {
			activePack(t, pack)
			r := httptest.NewRequest("GET", "/web/en/gacha-details?gachaId=200001", nil)
			page := prizeSectionHTML(r, &gameText{lang: "en", words: bunkertext.For("en")}, 200001, prizes)
			if strings.Contains(page, "<td> ×") || strings.Contains(page, "Item 999999") {
				t.Fatalf("case %d produced blank or placeholder name:\n%s", i, page)
			}
			for _, want := range []string{"Gems ×300,000", "Karma Stone ×10", "Unknown Prize ×2"} {
				if !strings.Contains(page, want) {
					t.Fatalf("case %d missing %q in:\n%s", i, want, page)
				}
			}
		}
		// Nil gameText and nil-words gameText must also fall back cleanly.
		p := masterdata.Prize{Name: "Karma Stone", Type: 5, Id: 315001, Qty: 10}
		if got := prizeName(nil, p); got != "Karma Stone" {
			t.Fatalf("prizeName(nil) = %q, want Karma Stone", got)
		}
		if got := prizeName(&gameText{lang: "en"}, p); got != "Karma Stone" {
			t.Fatalf("prizeName(nil words) = %q, want Karma Stone", got)
		}
	})

	t.Run("unknown_id_with_localized_placeholder", func(t *testing.T) {
		activePack(t, map[string]any{
			"format":   1,
			"language": "zh-Hans",
			"name":     "简体中文",
			"bunker": map[string]any{
				"ingame.panels.item": "道具 {id}",
			},
			"game": map[string]any{},
		})
		prizes := []masterdata.Prize{
			{Name: "Fallback Prize", Type: 5, Id: 999999, Qty: 1},
			{Name: "Mystery Reward", Type: 99, Id: 888888, Qty: 3},
		}
		r := httptest.NewRequest("GET", "/web/en/gacha-details?gachaId=200001", nil)
		page := prizeSectionHTML(r, &gameText{lang: "en", words: bunkertext.For("en")}, 200001, prizes)
		for _, want := range []string{"Fallback Prize ×1", "Mystery Reward ×3"} {
			if !strings.Contains(page, want) {
				t.Fatalf("missing %q in:\n%s", want, page)
			}
		}
		for _, bad := range []string{"道具 999999", "道具 888888", "<td> ×"} {
			if strings.Contains(page, bad) {
				t.Fatalf("leaked placeholder/blank %q in:\n%s", bad, page)
			}
		}
	})
}

// The summon screen shows the limited prizes' stock (notice 1618: "remaining
// stock of each prize appears on both the summons screen and details window"):
// the box panel's lines, first four, with what has been drawn.
func TestPrizeBoxLinesShowTheStockLeft(t *testing.T) {
	prizes := append(dreamPrizes(), masterdata.Prize{Name: "Gems", Type: 12, Qty: 28, Stock: 9}, masterdata.Prize{Name: "Gems", Type: 12, Qty: 2, Stock: 9})
	bs := store.GachaBannerState{BoxDrewCounts: map[int32]int32{1: 250}}
	lines := prizeBoxLines(prizes, bs)
	if len(lines) != 4 {
		t.Fatalf("%d lines, want the 4 limited prizes", len(lines))
	}
	first, second := lines[0], lines[1]
	if first.GachaItem.PossessionType != 12 || first.GachaItem.Count != 300000 || first.MaxDrawableCount != 1 || first.DrewCount != 0 || !first.IsTarget {
		t.Fatalf("top prize line: %+v", first)
	}
	if second.GachaItem.Count != 100 || second.MaxDrawableCount != 1000 || second.DrewCount != 250 {
		t.Fatalf("second prize line: %+v", second)
	}
	if lines[2].GachaItem.Count != 28 || lines[3].GachaItem.Count != 2 {
		t.Fatalf("unlimited prizes shown, or limited ones skipped: %+v %+v", lines[2], lines[3])
	}
}

// The prize details list each level's own unlimited prizes under it.
func TestEventBoxDetailsListTheLevelsUnlimitedPrizes(t *testing.T) {
	SetWebUsers(nil)
	r := httptest.NewRequest("GET", "/web/en/gacha-details?gachaId=1", nil)
	level := masterdata.EventLevel{Chance: 0.35, Items: []masterdata.BoxPrize{{Type: 6, Id: 1, Count: 1, Stock: 1}}}
	plain := eventBoxHTML(r, &gameText{lang: "en", words: bunkertext.For("en")}, masterdata.EventSummon{Base: 1, Levels: []masterdata.EventLevel{level}})
	level.Unlimited = []masterdata.BoxPrize{{Type: 5, Id: 300001, Count: 1}}
	page := eventBoxHTML(r, &gameText{lang: "en", words: bunkertext.For("en")}, masterdata.EventSummon{Base: 1, Levels: []masterdata.EventLevel{level}})
	if strings.Count(page, "<tr>")-strings.Count(plain, "<tr>") != 1 || strings.Count(page, "unlimited")-strings.Count(plain, "unlimited") != 1 {
		t.Fatalf("level unlimited prizes missing:\n%s", page)
	}
}
