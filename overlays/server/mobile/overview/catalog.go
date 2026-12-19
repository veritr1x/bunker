package overview

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"strings"

	"lunar-tear/server/internal/bunkertext"
	"lunar-tear/server/internal/gametime"
	md "lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/masterdata/memorydb"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/mobile/unityasset"
)

// Read the installed tables directly. Pod Programs may never have been
// opened, and its extracted files may still correspond to an older patch.
type catalog struct {
	levels     []md.EntityMUserLevel
	characters []md.EntityMCharacter
	costumes   []md.EntityMCostume
	reports    []md.EntityMReport
	weapons    []md.EntityMWeapon
	evolutions []md.EntityMWeaponEvolutionGroup
	groups     []md.EntityMMissionGroup
	terms      []md.EntityMMissionTerm
	missions   []md.EntityMMission
	banners    []md.EntityMMomBanner
	routes     []md.EntityMMainQuestRoute
	chapters   []md.EntityMMainQuestChapter
	story      *md.StoryPath
	titles     map[string]string
	textRoot   string
}

func masterFile(assets string) string {
	return filepath.Join(assets, "assets", "release", "20240404193219.bin.e")
}

// Prefer the Global catalogue when present. JP resources have their own text and banner folders.
func textRoot(bundles string) string {
	for _, language := range []string{"en", "ja", "ko"} {
		root := filepath.Join(bundles, "text", language)
		if info, err := os.Stat(root); err == nil && info.IsDir() {
			return root
		}
	}
	return ""
}

func installed(assets, bundles string) catalog {
	var c catalog
	r, err := memorydb.OpenReader(masterFile(assets))
	if err != nil {
		return c
	}
	defer r.Close()
	// A missing table should only hide the affected metric, never invent a
	// denominator or prevent the other cards from opening their editors.
	c.levels, _ = memorydb.ReadFrom[md.EntityMUserLevel](r, "m_user_level")
	c.characters, _ = memorydb.ReadFrom[md.EntityMCharacter](r, "m_character")
	c.costumes, _ = memorydb.ReadFrom[md.EntityMCostume](r, "m_costume")
	c.reports, _ = memorydb.ReadFrom[md.EntityMReport](r, "m_report")
	c.weapons, _ = memorydb.ReadFrom[md.EntityMWeapon](r, "m_weapon")
	c.evolutions, _ = memorydb.ReadFrom[md.EntityMWeaponEvolutionGroup](r, "m_weapon_evolution_group")
	c.groups, _ = memorydb.ReadFrom[md.EntityMMissionGroup](r, "m_mission_group")
	c.terms, _ = memorydb.ReadFrom[md.EntityMMissionTerm](r, "m_mission_term")
	c.missions, _ = memorydb.ReadFrom[md.EntityMMission](r, "m_mission")
	c.banners, _ = memorydb.ReadFrom[md.EntityMMomBanner](r, "m_mom_banner")
	c.routes, _ = memorydb.ReadFrom[md.EntityMMainQuestRoute](r, "m_main_quest_route")
	c.chapters, _ = memorydb.ReadFrom[md.EntityMMainQuestChapter](r, "m_main_quest_chapter")
	groups, _ := memorydb.ReadFrom[md.EntityMMainQuestSequenceGroup](r, "m_main_quest_sequence_group")
	sequences, _ := memorydb.ReadFrom[md.EntityMMainQuestSequence](r, "m_main_quest_sequence")
	scenes, _ := memorydb.ReadFrom[md.EntityMQuestScene](r, "m_quest_scene")
	c.story = md.BuildStoryPath(c.routes, c.chapters, groups, sequences, scenes)
	c.titles = map[string]string{}
	c.textRoot = textRoot(bundles)
	return c
}

// Chapters and banners added after launch live in numbered text bundles.
// As in the editor, the first occurrence of a key wins.
func (c *catalog) loadTitles(group string) {
	if c.textRoot == "" {
		return
	}
	path := filepath.Join(c.textRoot, group)
	files := []string{path + ".assetbundle"}
	entries, _ := os.ReadDir(path)
	for _, e := range entries {
		if !e.IsDir() && strings.HasSuffix(e.Name(), ".assetbundle") {
			files = append(files, filepath.Join(path, e.Name()))
		}
	}
	for _, src := range files {
		b, err := unityasset.OpenBundle(src)
		if err != nil {
			continue
		}
		for _, file := range b.Files {
			sf, err := unityasset.ParseSerializedFile(file)
			if err != nil {
				continue
			}
			objects, _ := sf.Objects(49) // TextAsset
			for _, o := range objects {
				text, _ := o.Fields["m_Script"].(string)
				for line := range strings.SplitSeq(text, "\n") {
					if key, name, ok := strings.Cut(strings.TrimSpace(line), ":"); ok {
						if _, exists := c.titles[key]; !exists {
							c.titles[key] = name
						}
					}
				}
			}
		}
	}
}

func (c *catalog) title(texts *bunkertext.Texts, keys ...string) string {
	for _, key := range keys {
		if title := texts.Game(key); title != "" {
			return title
		}
		if title := c.titles[key]; title != "" {
			return title
		}
	}
	return ""
}

type illustrations struct {
	actors          map[int]string
	costume, weapon string
	heroReport      string
}

func (cat *catalog) collection(p *profile, saved inventory) illustrations {
	art := illustrations{actors: map[int]string{}}
	playable := map[int32]bool{}
	for _, ch := range cat.characters {
		playable[ch.CharacterId] = max(ch.DefaultCostumeId, ch.EndCostumeId, ch.DefaultWeaponId, ch.EndWeaponId) > 0
	}
	for _, row := range cat.costumes {
		if !playable[row.CharacterId] {
			continue
		}
		prefix := "ch"
		if row.CostumeAssetCategoryType != 1 {
			prefix = "mt"
		}
		id := int(row.CostumeId)
		art.actors[id] = fmt.Sprintf("%s%03d%03d", prefix, row.ActorSkeletonId, row.AssetVariationId)
		if id == saved.favorite {
			for _, report := range cat.reports {
				if report.CharacterId == row.CharacterId && report.ReportNumber == 1 && report.ReportAssetId > 0 {
					art.heroReport = fmt.Sprintf("library/report/%06d/report%06d_full", report.ReportAssetId, report.ReportAssetId)
					break
				}
			}
		}
		if saved.costumes == nil || row.RarityType != 30 && row.RarityType != 40 {
			continue
		}
		p.Costumes.Total++
		if saved.costumes[id] {
			p.Costumes.Done++
			if art.costume == "" || id == saved.favorite {
				art.costume = art.actors[id]
			}
		}
	}
	if saved.weapons == nil {
		return art
	}
	// The editor offers one entry per 3/4-star evolution chain (including
	// Dark Memory). Count evolved copies once, even with duplicate weapons.
	type chain struct {
		base, order int32
		steps       int
		owned       bool
	}
	groups := map[int32]chain{}
	for _, e := range cat.evolutions {
		c := groups[e.WeaponEvolutionGroupId]
		if c.steps == 0 || e.EvolutionOrder < c.order {
			c.base, c.order = e.WeaponId, e.EvolutionOrder
		}
		c.owned = c.owned || saved.weapons[int(e.WeaponId)]
		c.steps++
		groups[e.WeaponEvolutionGroupId] = c
	}
	eligible := map[int32]chain{}
	for _, c := range groups {
		if c.steps == 2 || c.steps == 11 {
			eligible[c.base] = c
		}
	}
	for _, w := range cat.weapons {
		if c, ok := eligible[w.WeaponId]; ok && (w.RarityType == 30 || w.RarityType == 40) {
			p.Weapons.Total++
			if c.owned {
				p.Weapons.Done++
				if art.weapon == "" {
					prefix := "wp"
					if w.WeaponCategoryType != 1 {
						prefix = "mw"
					}
					art.weapon = fmt.Sprintf("%s%03d%03d", prefix, w.WeaponType, w.AssetVariationId)
				}
			}
		}
	}
	return art
}

func (c *catalog) chapter(saved inventory, texts *bunkertext.Texts) chapter {
	var result chapter
	if saved.quests == nil || c.story == nil {
		return result
	}
	c.loadTitles("quest/main_quest")
	head := c.story.SceneQuest[int32(saved.head)]
	// The master rows store display numbers. The Story Jump path chooses
	// difficulty 1 and supplies the ordered quests within each chapter.
	for _, route := range c.routes {
		for _, ch := range c.story.Chapters[route.MainQuestRouteId] {
			here, n := false, 0
			for _, q := range ch.QuestIds {
				if head != 0 && q == head {
					here = true
				}
				if saved.quests[int(q)] {
					n++
				}
			}
			if !here && n == 0 {
				continue
			}
			var number int32
			for _, row := range c.chapters {
				if row.MainQuestChapterId == ch.ChapterId {
					number = row.SortOrder
					break
				}
			}
			season := c.title(texts, fmt.Sprintf("quest.main.season_title.%d", ch.SeasonId))
			title := c.title(texts, fmt.Sprintf("quest.main.chapter_title.%d.%d.%d", ch.SeasonId, route.SortOrder, number))
			// Prologues and interludes without a still have a shared cover.
			id, r := ch.ChapterId, route.SortOrder
			switch id {
			case 8:
				id = 1
			case 15, 19, 23, 27:
				id, r = 16, 1
			case 31:
				id = 32
			}
			still := fmt.Sprintf("still/season%d/still_main_%d%d%03d01", ch.SeasonId, ch.SeasonId, r, id)
			result = chapter{Season: season, Title: title, Number: int(number), Progress: count{n, len(ch.QuestIds)}, still: still}
			if here {
				return result
			}
		}
	}
	return result
}

func (c *catalog) daily(saved inventory, now int64) count {
	var result count
	if saved.daily == nil || c.terms == nil {
		return result
	}
	daily := map[int32]bool{}
	for _, g := range c.groups {
		daily[g.MissionGroupId] = g.MissionCategoryType == 1
	}
	dates := map[int32]md.EntityMMissionTerm{}
	for _, t := range c.terms {
		dates[t.MissionTermId] = t
	}
	for _, m := range c.missions {
		t := dates[m.MissionTermId]
		if daily[m.MissionGroupId] && t.StartDatetime <= now && (t.EndDatetime == 0 || now < t.EndDatetime) {
			result.Total++
			if saved.daily[int(m.MissionId)] {
				result.Done++
			}
		}
	}
	return result
}

type choice struct {
	Mode string
	IDs  []int
}
type patch struct {
	Label, SHA256 string
	Choices       *struct {
		Summons, Record, Variation, Bonus choice
		Shops                             struct{ Summons, Record *bool }
	}
}

func (p patch) matches(assets string) bool {
	if len(p.SHA256) != sha256.Size*2 {
		return false
	}
	f, err := os.Open(masterFile(assets))
	if err != nil {
		return false
	}
	defer f.Close()
	sum := sha256.New()
	_, err = io.Copy(sum, f)
	return err == nil && strings.EqualFold(p.SHA256, hex.EncodeToString(sum.Sum(nil)))
}

// Older versions stored presets and splits. Imported data and restored
// snapshots without choices do not describe an active content mode.
var customPreset = regexp.MustCompile(`^(Clear|Gacha|Rec|Var|Bonus|Gacha_[1-5]|Rec_[1-5]|(Var|Bonus)_[1-4]|Story|Gacha shops|Record events|Variation events|Bonus quests|(Record|Gacha) [1-5]|(Variation|Bonus) [1-4])$`)

func (p patch) mode() string {
	switch p.Label {
	case "Full", "All content":
		return "all"
	case "custom":
		c := p.Choices
		if c == nil {
			return "setup"
		}
		// The patcher opens omitted families and shops by default.
		for _, f := range []choice{c.Summons, c.Record, c.Variation, c.Bonus} {
			if f.Mode == "none" || f.Mode == "choose" {
				return "custom"
			}
		}
		if c.Shops.Summons != nil && !*c.Shops.Summons || c.Shops.Record != nil && !*c.Shops.Record {
			return "custom"
		}
		return "all"
	}
	if customPreset.MatchString(p.Label) {
		return "custom"
	}
	return "setup"
}

type builderProfile struct {
	homes           map[int]bool
	summons, events int
	fallback        string
}

func (c *catalog) schedule(data, assets, tools string, now int64, texts *bunkertext.Texts) (content, int64) {
	out := content{Mode: "setup"}
	var active patch
	var selected map[int]bool
	var fresh bool
	cal, err := gametime.LoadCalendar(filepath.Join(data, "calendar.json"))
	if err != nil {
		return out, now
	}
	if cal != nil {
		now += cal.Shift(now)
		week := 1 + int((now-cal.LoopStart)/(7*86400000))
		weeks := int(cal.Weeks())
		out = content{Mode: "calendar", Loop: cal.Loop, Week: max(1, min(week, weeks)), Weeks: weeks}
	} else if f, err := os.Open(filepath.Join(tools, "patcher", "active.json")); err == nil {
		defer f.Close()
		if json.NewDecoder(io.LimitReader(f, 1<<20)).Decode(&active) == nil && active.matches(assets) {
			out.Mode = active.mode()
		}
	} else if os.IsNotExist(err) {
		fresh = true
	}
	if fresh || out.Mode == "all" && missingCatalogue(data, tools) {
		// Before the server and Content have run, use the verified preset's
		// home IDs. The same date and display-order rules below pick the art.
		if p, ok := builderProfiles[memorydb.TableDigest(masterFile(assets))]; ok {
			total := p.summons + p.events
			out = content{Mode: "all", Summons: p.summons, Items: count{total, total}, bannerAsset: p.fallback}
			selected = p.homes
		}
	}
	if out.Mode == "setup" {
		return out, now
	}
	if out.Mode != "calendar" && selected == nil {
		out.Items, selected, out.bannerAsset = c.contentCount(data, tools, active)
		out.Summons = len(selected)
	}
	var best *md.EntityMMomBanner
	for i := range c.banners {
		b := &c.banners[i]
		if b.DestinationDomainType != 1 || b.BannerAssetName == "" || b.StartDatetime > now || b.EndDatetime > 0 && b.EndDatetime <= now {
			continue
		}
		if selected != nil && !selected[int(b.MomBannerId)] {
			continue
		}
		if selected == nil && out.Mode == "custom" && active.Choices != nil {
			s := active.Choices.Summons
			if s.Mode == "none" || s.Mode == "choose" && !slices.Contains(s.IDs, int(b.MomBannerId)) {
				continue
			}
		}
		if best == nil || b.SortOrderDesc > best.SortOrderDesc {
			best = b
		}
	}
	if best != nil {
		c.loadTitles("gacha_title")
		out.bannerAsset = best.BannerAssetName
		out.Banner = c.title(texts, "gacha.title."+best.BannerAssetName, fmt.Sprintf("gacha.title.limited_%d", best.DestinationDomainId), fmt.Sprintf("gacha.title.limited_%02d", best.DestinationDomainId))
	} else if out.bannerAsset != "" {
		c.loadTitles("gacha_title")
		out.Banner = c.title(texts, "gacha.title."+out.bannerAsset)
	}
	if fixed := md.SummonTitle(out.bannerAsset); fixed != "" {
		out.Banner = fixed
	}
	return out, now
}

// Return a read-only snapshot using the server's settlement rule and clock.
// A reward above the normal cap must survive. Missing rows stay unknown.
type remainingStamina struct {
	Milli, Limit         int32
	MillisPerUnit, Delay int64
}

func (c *catalog) stamina(status *store.UserStatusState, level, now int64) *remainingStamina {
	if status == nil {
		return nil
	}
	trial := store.UserState{Status: *status}
	var limit int32
	for _, ul := range c.levels {
		if int64(ul.UserLevel) == level {
			limit = ul.MaxStamina
			break
		}
	}
	if limit > 0 {
		store.SettleStamina(&trial, limit*1000, now)
	}
	return &remainingStamina{Milli: trial.Status.StaminaMilliValue, Limit: limit, MillisPerUnit: store.StaminaRecoveryDivisor * 1000, Delay: max(int64(0), status.StaminaUpdateDatetime-now)}
}
