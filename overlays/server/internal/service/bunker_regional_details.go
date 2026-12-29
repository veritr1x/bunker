package service

import (
	"encoding/json"
	"fmt"
	"html"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"strconv"
	"strings"

	"lunar-tear/server/internal/bunkertext"
	"lunar-tear/server/internal/gacha"
	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// The native Info button only knows an informationId. Reserve local IDs for
// the optional offers so a reused destination never opens an unrelated notice.
// Resolve against the current catalog again before serving a cached link.
const japaneseInfoBase int32 = 1_900_000_000

var (
	imageHash     = regexp.MustCompile("^[0-9a-f]{64}$")
	campaignImage = regexp.MustCompile(`<img class="(scene|headline)"[^>]* src="img/([0-9a-f]{64})\.webp"`)
	panelImage    = regexp.MustCompile(`<img [^>]*src="img/([0-9a-f]{64})\.webp"`)
	exampleGroup  = regexp.MustCompile(`(?s)<h4>[^<]+</h4><p>(?:<img class="star"[^>]*>)+</p>(?:<p data-(?:costume|weapon)="[0-9]+">.*?</p>)+`)
	exampleItem   = regexp.MustCompile(`(?s)<p data-(?:costume|weapon)="([0-9]+)">.*?</p>`)
)

// SummonImages maps Unity image names to the lossless WebPs in notice pack 9.
// Only the matching, open Global offers need copies. The other images in the
// article (icons, featured characters, etc.) are not carousel panels.
func (s *Notices) SummonImages(entries []store.GachaCatalogEntry) map[string]string {
	images := map[string]string{}
	for _, entry := range entries {
		if entry.GachaId == masterdata.AllInOneID {
			parts, _ := optionalImageIndex()
			for key, value := range parts {
				if strings.HasPrefix(key, masterdata.AllInOneAsset+")") {
					images[key] = value
				}
			}
			break
		}
	}
	if !s.load() {
		return images
	}
	for _, e := range entries {
		s.optionalJapaneseImages(e, images)
		n := s.japaneseNotice(e)
		// Native JP rows don't have the optional Global flag or, for Rion,
		// even the same ID. Artwork is independent of availability and draw
		// rules. Stage it before a Calendar change without adding a notice.
		if n == nil {
			switch e.BannerAssetName {
			case "limited_30", "limited_70", "limited_160", "limited_85", "limited_136":
				for _, article := range s.jpOnly {
					if article != nil && article.Asset == e.BannerAssetName {
						n = article
						break
					}
				}
			}
		}
		if n == nil || !imageHash.MatchString(n.Thumb) {
			continue
		}
		prefix := n.Asset + ")"
		images[prefix+"banner"] = n.Thumb
		for _, m := range campaignImage.FindAllStringSubmatch(n.Body, -1) {
			part := "mom_banner"
			if m[1] == "headline" {
				part = "title_logo"
			}
			images[prefix+part] = m[2]
		}
		_, panels, ok := strings.Cut(n.Body, `<details class="summon-panels">`)
		if !ok {
			continue
		}
		panels, _, _ = strings.Cut(panels, "</details>")
		// Multi-step articles put the overview before the numbered steps.
		for i, m := range panelImage.FindAllStringSubmatch(panels, 6) {
			step := i + 1
			if strings.HasPrefix(n.Asset, "step_up_") {
				step = i
			}
			part := fmt.Sprintf("%04d", step)
			if step == 0 {
				part = "step_up"
			}
			images[prefix+"appeal)"+part] = m[1]
		}
	}
	return images
}

// The pack's optional section is never part of the historical notice or
// gacha indexes. Match the live identity even if an old pack is installed.
func (s *Notices) japaneseNotice(e store.GachaCatalogEntry) *notice {
	n := s.jpOnly[e.GachaId]
	if n == nil || !e.JapaneseCampaign || n.Asset != e.BannerAssetName || !gachaActiveAt(e, gametime.NowMillis()) {
		return nil
	}
	title, _, _ := masterdata.JapaneseTerms(e)
	if title == "" || n.Title != title {
		return nil
	}
	return n
}

// Keep the archive identity in sync with the picker. Only the news headline
// uses the English notice convention, and only for an open campaign.
func campaignHeadline(n *notice) *notice {
	view := *n
	view.Title = strings.ReplaceAll(n.Title, "4★", "★★★★") + " On Now"
	return &view
}

// Volumes are separate Content choices. Link to another article only if
// that volume is currently available and has a matching pack entry.
func (s *Notices) relatedCampaigns(id int32) string {
	var links strings.Builder
	for _, series := range [][]int32{
		{9100014, 9100015}, {9100095, 9100096, 9100097, 9100098},
		{9100125, 9100126, 9100127}, {136, 9100137}, {146, 9100147},
	} {
		if !slices.Contains(series, id) {
			continue
		}
		catalog := bunkerHolder.Get()
		for _, other := range series {
			if other == id {
				continue
			}
			entry, _ := resolveGachaId(catalog.GachaEntries, other)
			if entry == nil || entry.GachaId != other {
				continue
			}
			if n := s.japaneseNotice(*entry); n != nil {
				fmt.Fprintf(&links, `<a class="other-link-btn related-summons" href="?informationId=%d">%s</a>`, n.Id,
					html.EscapeString(campaignHeadline(n).Title))
			}
		}
		break
	}
	if links.Len() == 0 {
		return ""
	}
	return "<section><h3>Related Notices</h3>" + links.String() + "</section>"
}

// Put open campaigns first on News and Events. Only suppress the generic
// single-summon placeholders while their dedicated article is available.
func (s *Notices) japaneseNews(tab int) ([]*notice, map[int32]bool) {
	if len(s.jpOnly) == 0 || bunkerHolder == nil || (noticeTabs[tab].types != nil && !noticeTabs[tab].types[3]) {
		return nil, nil
	}
	var news []*notice
	hide := map[int32]bool{}
	for _, e := range bunkerHolder.Get().GachaEntries {
		n := s.japaneseNotice(e)
		if n == nil {
			continue
		}
		news = append(news, campaignHeadline(n))
		id := s.gacha[e.GachaId]
		if old := s.byID[id]; old != nil && id == 1_500_000_000+e.GachaId && old.Title == n.Title && len(s.summon[id]) == 1 {
			hide[id] = true
		}
	}
	return news, hide
}

// Reconstructed JP-only articles used launch catalog examples, including
// crossover weapons unavailable on the chosen master. Only filter the
// tagged example lists in the rendered copy. Never edit archived notices,
// promotion art, or the event and exchange reward tables.
func campaignExamples(body string, e store.GachaCatalogEntry, pool *masterdata.GachaCatalog) string {
	if pool == nil || pool.BannerPools[e.GachaId] == nil || !exampleGroup.MatchString(body) {
		return body
	}
	available := map[int32]bool{}
	for _, p := range e.PricePhases {
		for _, fixed := range []bool{false, true} {
			if fixed && p.FixedCount == 0 || !fixed && p.FixedCount == p.DrawCount {
				continue
			}
			for _, r := range japaneseRates(p, pool.BannerPools[e.GachaId], pool, fixed) {
				if r.percent > 0 {
					available[r.item.PossessionId] = true
					if r.item.PossessionType == int32(model.PossessionTypeCostume) {
						available[pool.CostumeWeaponMap[r.item.PossessionId]] = true
					}
				}
			}
		}
	}
	return exampleGroup.ReplaceAllStringFunc(body, func(group string) string {
		kept := exampleItem.ReplaceAllStringFunc(group, func(row string) string {
			id, _ := strconv.ParseInt(exampleItem.FindStringSubmatch(row)[1], 10, 32)
			if available[int32(id)] {
				return row
			}
			return ""
		})
		if !exampleItem.MatchString(kept) {
			return ""
		}
		return kept
	})
}

func serveJapanesePage(w http.ResponseWriter, r *http.Request, pack *Notices) bool {
	if bunkerHolder == nil {
		return false
	}
	info := pack != nil
	q := r.URL.Query()
	key := "gachaId"
	if info {
		key = "informationId"
	}
	n, err := strconv.ParseInt(q.Get(key), 10, 32)
	if err != nil {
		return false
	}
	id := int32(n)
	if info {
		if id <= japaneseInfoBase {
			return false
		}
		id -= japaneseInfoBase
	}
	e, _ := resolveGachaId(bunkerHolder.Get().GachaEntries, id)
	if e != nil && e.GachaId == masterdata.AllInOneID {
		page := r.Clone(r.Context())
		q.Set("gachaId", strconv.Itoa(int(e.GachaId))) // beside the player's sessionKey (bunker_all_in_one_pick.go)
		page.URL.RawQuery = q.Encode()
		serveGachaDetailsPage(w, page)
		return true
	}
	if e == nil || !e.JapaneseCampaign || !gachaActiveAt(*e, gametime.NowMillis()) {
		return false
	}
	page := r.Clone(r.Context())
	if info {
		// A step's client gacha ID is not an additional information ID.
		if id != e.GachaId {
			return false
		}
		lang := noticeLanguage(r.URL.Path)
		if pack.load() {
			if article := pack.japaneseNotice(*e); article != nil {
				view := campaignHeadline(article)
				view.Body = campaignExamples(view.Body, *e, bunkerHolder.Get().GachaPool)
				view.Body = strings.Replace(view.Body, "<!--related-summons-->", pack.relatedCampaigns(id), 1)
				pack.renderNotice(w, bunkertext.For(lang), lang, tabIndex(q.Get("tab")), view, []int32{id})
				return true
			}
		}
		// Older installations can still open the live terms and rates.
		page.URL.Path = "/web/" + lang + "/gacha-details"
	}
	page.URL.RawQuery = "gachaId=" + strconv.Itoa(int(e.GachaId))
	w.Header().Set("Cache-Control", "no-store")
	serveGachaDetailsPage(w, page)
	return true
}

// Some versions of the Rates button omit the selected summon entirely.
// Keep their original base settings and link the exceptional slots by name.
func japaneseRateLinks(b *strings.Builder, r *http.Request) {
	if bunkerHolder == nil || r.URL.Query().Get("gachaId") != "" {
		return
	}
	now := gametime.NowMillis()
	started := false
	for _, e := range bunkerHolder.Get().GachaEntries {
		if !e.JapaneseCampaign || !gachaActiveAt(e, now) {
			continue
		}
		if !started {
			b.WriteString("<h2>JP only</h2><p>Choose a summon to see its guaranteed slots, featured items and step rates.</p>")
			started = true
		}
		title, _, _ := masterdata.JapaneseTerms(e)
		fmt.Fprintf(b, `<p><a href="/web/%s/gacha-details?gachaId=%d">%s</a></p>`, webLanguage(r.URL.Path), e.GachaId, html.EscapeString(title))
	}
	if started {
		b.WriteString("<script>" + noticeJS + "</script>")
	}
}

// A new profile has the Pod name tables before it has the optional
// Archive database. Read each required table at most once per details page.
type campaignNames map[int32]map[int32]string

func (names campaignNames) name(t *gameText, kind, id int32) string {
	if len(archivePaths) > 0 && names[kind] == nil {
		names[kind] = map[int32]string{}
		files := map[int32]string{
			int32(model.PossessionTypeWeapon):         "weapons",
			int32(model.PossessionTypeCostume):        "costumes",
			int32(model.PossessionTypeMaterial):       "materials",
			int32(model.PossessionTypeConsumableItem): "consumables",
		}
		if file := files[kind]; file != "" {
			data := filepath.Dir(filepath.Dir(archivePaths[0]))
			raw, err := os.ReadFile(filepath.Join(data, "pods", "names", file+".json"))
			var list struct {
				Records []struct {
					Id        int32
					Name      string
					Character string `json:"character_name"`
					Found     bool   `json:"name_found"`
				}
			}
			if err == nil && json.Unmarshal(raw, &list) == nil {
				for _, item := range list.Records {
					if item.Found && item.Name != "" {
						// Some exported costume names include a literal newline
						// escape intended only for the game's portrait cards.
						label := strings.Join(strings.Fields(strings.ReplaceAll(item.Name, `\n`, " ")), " ")
						if label == "" {
							continue
						}
						if item.Character != "" {
							label = item.Character + " · " + label
						}
						names[kind][item.Id] = label
					}
				}
			}
		}
	}
	if label := names[kind][id]; label != "" && (t.db == nil || t.words.Language() == "en") {
		return label
	}
	return possessionName(t, kind, id)
}

func guaranteedAffinity(phase store.GachaPricePhaseEntry) string {
	rule, _ := masterdata.PhaseRuleFor(phase.PhaseId)
	_, element, _ := strings.Cut(rule.Guar, ":")
	switch element {
	case "fire", "water", "wind", "light", "dark":
		return " · " + strings.ToUpper(element[:1]) + element[1:]
	}
	return ""
}

func japaneseBonuses(t *gameText, phase store.GachaPricePhaseEntry, names campaignNames) string {
	var out strings.Builder
	out.WriteString(guaranteedAffinity(phase))
	for _, bonus := range phase.Bonuses {
		name := names.name(t, bonus.PossessionType, bonus.PossessionId)
		fmt.Fprintf(&out, "<br><span class=k>+ %s × %d</span>", html.EscapeString(name), bonus.Count)
	}
	return out.String()
}

// Reuse the draw's actual weights. Rates are normalized even when integer
// rounding in the step multiplier makes the total slightly exceed 100000.
// The listed slot is conditional on the phase, never an average of steps.
func japaneseRates(p store.GachaPricePhaseEntry, bp *masterdata.BannerPool, pool *masterdata.GachaCatalog, fixed bool) []itemRate {
	rule, _ := masterdata.PhaseRuleFor(p.PhaseId)
	bp = bp.ForPhase(rule)
	tiers := gacha.BannerTiers(bp, rule.Rate)
	if rule.Feat4 && (rule.Guar == "r3w" || (!fixed && rule.Guar == "set10:feat")) {
		// Paid twins keep existing featured rolls and redistribute the
		// remaining four stars uniformly within their own result type,
		// just like featureEveryFourStar. Both types have a pickup here.
		minimum := int32(0)
		if fixed {
			minimum = slotMin(p)
		}
		rates := slotRatesFrom(bp, minimum, nil, tiers, false)
		for _, kind := range []int32{int32(model.PossessionTypeWeapon), int32(model.PossessionTypeCostume)} {
			var moved float64
			n := 0
			for _, r := range rates {
				if r.item.PossessionType == kind && r.item.RarityType == model.RaritySSRare {
					if r.featured {
						n++
					} else {
						moved += r.percent
					}
				}
			}
			if n == 0 {
				continue
			}
			rates = slices.DeleteFunc(rates, func(r itemRate) bool {
				return r.item.PossessionType == kind && r.item.RarityType == model.RaritySSRare && !r.featured
			})
			for i, r := range rates {
				if r.item.PossessionType == kind && r.item.RarityType == model.RaritySSRare {
					rates[i].percent += moved / float64(n)
				}
			}
		}
		sortRates(rates)
		return rates
	}
	if fixed {
		if rule.Guar == "r4c:jumpstart" || rule.Guar == "set_unowned_equal" || rule.Guar == "set10:abyssal" {
			lineup := gacha.GuaranteeCandidates(bp, pool, rule)
			rates := make([]itemRate, 0, len(lineup))
			for _, it := range lineup {
				rates = append(rates, itemRate{item: it, percent: 100 / float64(len(lineup))})
			}
			sortRates(rates)
			return rates
		}
		return slotRatesFrom(bp, slotMin(p), gacha.GuaranteeCandidates(bp, pool, rule), tiers, gacha.KeepsKind(rule))
	}
	return slotRatesFrom(bp, 0, nil, tiers, false)
}

func writeJapaneseRates(b *strings.Builder, t *gameText, e *store.GachaCatalogEntry, bp *masterdata.BannerPool, pool *masterdata.GachaCatalog, names campaignNames) {
	esc := html.EscapeString
	b.WriteString("<h2>Draw rates</h2><p class=k>Rates use your current Pod settings before any duplicate protection. Featured items include their regular chance. Each percentage applies to one slot and is rounded for display.</p>")
	for _, p := range e.PricePhases {
		label := t.words.Count("ingame.summons.draws", int64(p.DrawCount), nil)
		if p.StepNumber > 0 {
			label = t.words.T("ingame.summons.step", map[string]string{"step": t.words.Number(int64(p.StepNumber)), "draws": label})
		}
		for _, fixed := range []bool{false, true} {
			count, slot := p.DrawCount-p.FixedCount, "Regular"
			if fixed {
				count, slot = p.FixedCount, "Guaranteed"+guaranteedAffinity(p)
			}
			if count <= 0 {
				continue
			}
			rates := japaneseRates(p, bp, pool, fixed)
			four := 0.0
			for _, r := range rates {
				if r.item.RarityType == model.RaritySSRare {
					four += r.percent
				}
			}
			fmt.Fprintf(b, "<details><summary style='padding:10px 0;cursor:pointer'><b>%s</b> · %s × %d · 4★ %s</summary><table>", esc(label), slot, count, esc(t.rate(four)))
			for _, r := range rates {
				kind := t.words.T("ingame.summons.weapon", nil)
				if r.item.PossessionType == int32(model.PossessionTypeCostume) {
					kind = t.words.T("ingame.summons.costume", nil)
				}
				class := ""
				if r.featured {
					class = " class=f"
					kind += " · " + t.words.T("ingame.summons.featured", nil)
				}
				label := names.name(t, r.item.PossessionType, r.item.PossessionId)
				fmt.Fprintf(b, "<tr><td%s>%s %s <span class=k>%s</span></td><td class=n>%s</td></tr>", class, stars(r.item.RarityType), esc(label), esc(kind), esc(t.rate(r.percent)))
			}
			b.WriteString("</table></details>")
		}
	}
}
