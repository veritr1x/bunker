package service

import (
	"fmt"
	"html"
	"net/http"
	"strconv"
	"strings"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/bunkertext"
	"lunar-tear/server/internal/gacha"
	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/store"
)

// userLoader reads a player's save for the summon web pages (read only).
type userLoader interface {
	LoadUser(userId int64) (store.UserState, error)
}

var webUsers userLoader

// SetWebUsers lets the summon pages read the player's save; nil: they don't.
func SetWebUsers(u userLoader) { webUsers = u }

// summonBox reads only the level, prize counts and last refill month.
func summonBox(r *http.Request, bannerID int32) (store.GachaBannerState, int64, bool) {
	id, err := strconv.ParseInt(r.URL.Query().Get("userId"), 10, 64)
	if webUsers == nil || err != nil || id <= 0 {
		return store.GachaBannerState{}, 0, false
	}
	if boxes, ok := webUsers.(interface {
		LoadSummonBox(int64, int32) (store.GachaBannerState, int64, error)
	}); ok {
		box, month, err := boxes.LoadSummonBox(id, bannerID)
		return box, month, err == nil
	}
	user, err := webUsers.LoadUser(id)
	return user.Gacha.BannerStates[bannerID], user.Ext.BoxMonth[bannerID], err == nil
}

// Without a readable save show catalog stock only, never a guessed balance.
func boxStock(words *bunkertext.Texts, left, total int32, known bool) string {
	n := words.Number(int64(total))
	if !known {
		return words.T("ingame.summons.stock", map[string]string{"n": n})
	}
	return words.T("ingame.summons.left", map[string]string{"left": words.Number(int64(left)), "n": n})
}

func chapterBoxHTML(r *http.Request, t *gameText, entry store.GachaCatalogEntry) string {
	bs, month, known := summonBox(r, entry.GachaId)
	box := gacha.ChapterBox(entry, bs, month, gametime.NowMillis())
	total := box.Left + box.Drawn
	words := t.words
	var b strings.Builder
	fmt.Fprintf(&b, "<h2>%s</h2><p><strong>%s</strong></p><p class=k>%s</p><table>",
		say(words, "ingame.summons.box", nil), escText.Replace(boxStock(words, box.Left, total, known)),
		escText.Replace(words.Count("ingame.summons.box_info", int64(total), nil)))
	// Keep the original rarity order within each group. A player with a
	// nearly empty box can see the last few items without scrolling.
	var exhausted strings.Builder
	for _, c := range entry.BoxContents {
		name := t.text(fmt.Sprintf("material.name.%d", c.PossessionId))
		if name == "" {
			name = words.T("ingame.summons.material_id", map[string]string{"id": strconv.Itoa(int(c.PossessionId))})
		}
		class := ""
		left := box.LeftOf(c)
		have := boxStock(words, left, c.Count, known)
		if c.IsTarget {
			class, have = " class=f", words.T("ingame.summons.target", map[string]string{"have": have})
		}
		rows := &b
		if known && left == 0 {
			rows = &exhausted
		}
		fmt.Fprintf(rows, "<tr><td%s>%s %s</td><td class=n>%s</td></tr>", class, stars(c.RarityType), html.EscapeString(name), escText.Replace(have))
	}
	b.WriteString(exhausted.String())
	b.WriteString("</table>")
	return b.String()
}

// prizeName returns the localized name of a prize box item via possessionName,
// falling back to p.Name when the game text has no entry for that item.
func prizeName(t *gameText, p masterdata.Prize) string {
	if t != nil {
		name := possessionName(t, p.Type, p.Id)
		fallback := t.words.T("ingame.panels.item", map[string]string{"id": strconv.Itoa(int(p.Id))})
		if name != "" && name != fallback {
			return name
		}
	}
	return p.Name
}

// prizeSectionHTML lists a prize box summon's prizes for Summons Details:
// each with its amount and, for limited ones, how many the player's box has
// left (the game passes the player as userId), else the notice's stock.
func prizeSectionHTML(r *http.Request, t *gameText, gachaId int32, prizes []masterdata.Prize) string {
	var left []int32
	if bs, _, known := summonBox(r, gachaId); known {
		left = gacha.PrizesLeft(&bs, prizes)
	}
	esc := html.EscapeString
	words := t.words
	n := func(v int32) string { return words.Number(int64(v)) }
	var b strings.Builder
	b.WriteString("<h2>" + escText.Replace(words.T("ingame.summons.prizes", nil)) + "</h2>")
	if left != nil {
		var remaining, total int32
		for i, p := range prizes {
			if p.Stock > 0 {
				remaining += left[i]
				total += p.Stock
			}
		}
		fmt.Fprintf(&b, "<p><strong>%s</strong></p>", escText.Replace(boxStock(words, remaining, total, true)))
	}
	b.WriteString("<table>")
	for i, p := range prizes {
		have := words.T("ingame.summons.unlimited", nil)
		if p.Stock > 0 {
			var remaining int32
			if left != nil {
				remaining = left[i]
			}
			have = boxStock(words, remaining, p.Stock, left != nil)
		}
		fmt.Fprintf(&b, "<tr><td>%s ×%s</td><td class=n>%s</td></tr>", esc(prizeName(t, p)), esc(n(p.Qty)), escText.Replace(have))
	}
	b.WriteString("</table><p class=k>" + escText.Replace(words.T("ingame.summons.prizes_info", nil)) + "</p>")
	return b.String()
}

func thousands(n int32) string {
	s := strconv.Itoa(int(n))
	for i := len(s) - 3; i > 0; i -= 3 {
		s = s[:i] + "," + s[i:]
	}
	return s
}

// prizeBoxLines are the box panel's lines on the summon screen: the first
// four limited prizes, with their stock and how many were drawn.
func prizeBoxLines(prizes []masterdata.Prize, bs store.GachaBannerState) []*pb.GachaOddsItem {
	const shown = 4
	var out []*pb.GachaOddsItem
	for i, p := range prizes {
		if p.Stock <= 0 {
			continue
		}
		if len(out) == shown {
			break
		}
		out = append(out, &pb.GachaOddsItem{
			GachaItem:        &pb.GachaItem{PossessionType: p.Type, PossessionId: p.Id, Count: max(p.Qty, 1), PromotionOrder: int32(len(out) + 1)},
			GachaItemBonus:   &pb.GachaItem{},
			MaxDrawableCount: p.Stock,
			DrewCount:        min(bs.BoxDrewCounts[int32(i)], p.Stock),
			IsTarget:         len(out) == 0, // the top prize
		})
	}
	return out
}

// prizeBoxMode fills a prize box's box panel: its stock lines, single draws,
// and no reset (the stock is shared, not the player's own box).
func prizeBoxMode(g *pb.Gacha, entry store.GachaCatalogEntry, bs *store.GachaBannerState) {
	prizes, ok := masterdata.PrizeBoxFor(entry.GachaId)
	mode, isBox := g.GachaMode.(*pb.Gacha_GachaModeBoxComposition)
	if !ok || !isBox {
		return
	}
	var state store.GachaBannerState
	if bs != nil {
		state = *bs
	}
	mode.GachaModeBoxComposition.PromotionGachaOddsItem = prizeBoxLines(prizes, state)
	mode.GachaModeBoxComposition.IsHideMultipleDrawButton = true
	mode.GachaModeBoxComposition.IsResettableByDrawingAllTargets = false
	mode.GachaModeBoxComposition.IsCurrentBoxResettable = false
}

// eventBoxHTML lists an event summon's boxes for its "i" page: each level's
// prizes (targets in bold), the player's level and what is left in it (the
// game passes the player as userId), and the prizes every level shares.
func eventBoxHTML(t *gameText, box masterdata.EventSummon, bs store.GachaBannerState, known bool) string {
	level := min(gacha.EventLevel(bs), int32(len(box.Levels)))
	esc := html.EscapeString
	words := t.words
	say := func(key string, params map[string]string) string { return escText.Replace(words.T(key, params)) }
	num := func(v int32) string { return words.Number(int64(v)) }
	var b strings.Builder
	b.WriteString("<p class=k>" + say("ingame.summons.levels_info", nil) + "</p>")
	// Show the playable level before the other levels' original inventories.
	for pos := range box.Levels {
		i := pos
		if known && pos == 0 {
			i = int(level) - 1
		} else if known && pos < int(level) {
			i--
		}
		l := box.Levels[i]
		n := int32(i + 1)
		head := say("ingame.summons.level", map[string]string{"n": num(n)})
		current := known && n == level
		if current {
			head = say("ingame.summons.level_yours", map[string]string{"n": num(n)})
			var remaining, total int32
			for j, p := range l.Items {
				remaining += gacha.EventPrizeLeft(bs, j, p)
				total += p.Stock
			}
			head += " · " + escText.Replace(boxStock(words, remaining, total, true))
		}
		fmt.Fprintf(&b, "<h2>%s</h2><p class=k>%s</p><table>", head, say("ingame.summons.level_info", map[string]string{"percent": percent(words, l.Chance)}))
		for j, p := range l.Items {
			var remaining int32
			if current {
				remaining = gacha.EventPrizeLeft(bs, j, p)
			}
			have := boxStock(words, remaining, p.Stock, current)
			name, class := esc(possessionName(t, p.Type, p.Id)), ""
			if p.Target {
				class, have = " class=f", words.T("ingame.summons.target", map[string]string{"have": have})
			}
			fmt.Fprintf(&b, "<tr><td%s>%s ×%s</td><td class=n>%s</td></tr>", class, name, esc(num(max(p.Count, 1))), escText.Replace(have))
		}
		for _, p := range l.Unlimited { // the level's own unlimited prizes, drawn with the shared pool
			fmt.Fprintf(&b, "<tr><td>%s ×%s</td><td class=n>%s</td></tr>", esc(possessionName(t, p.Type, p.Id)), esc(num(max(p.Count, 1))), say("ingame.summons.unlimited", nil))
		}
		b.WriteString("</table>")
	}
	if shared := masterdata.EventSummonUnlimited(); !box.OwnPool && len(shared) > 0 {
		b.WriteString("<h2>" + say("ingame.summons.shared", nil) + "</h2><p class=k>" + say("ingame.summons.shared_info", nil) + "</p><table>")
		for _, p := range shared {
			fmt.Fprintf(&b, "<tr><td>%s ×%s</td><td class=n>%s</td></tr>", esc(possessionName(t, p.Type, p.Id)), esc(num(max(p.Count, 1))), say("ingame.summons.unlimited", nil))
		}
		b.WriteString("</table>")
	}
	return b.String()
}

// percent is a chance as a percentage number, up to three decimals as the language writes them (0.35: "35").
func percent(words *bunkertext.Texts, f float64) string {
	return strings.TrimRight(strings.TrimRight(words.Decimal(f*100, 3), "0"), ".,")
}
