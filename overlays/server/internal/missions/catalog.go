// Package missions tracks the game's missions (daily, challenge, special,
// mission pass) and pays their rewards. Lunar Tear only tracks the missions
// inside quests; these were left at 0.
//
// What a mission counts comes from the master data (MissionClearConditionType);
// which quests, costumes or weapons it counts comes from rules.json, generated
// from the missions' names by scripts/gen_mission_rules.py, because the original
// server's filter tables are not in the master data.
package missions

import (
	_ "embed"
	"log"
	"sync"

	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/runtime"
	"lunar-tear/server/internal/utils"
)

// MissionCategoryType values from the game client.
const (
	CategoryDaily              = 1
	CategoryChallenge          = 2 // the Challenge tab; its "clear N missions" count only these (upstream 9ebc70b)
	CategoryMissionPassDaily   = 9
	CategoryMissionPassSpecial = 10
)

// MissionProgressStatusType values from the game client.
const (
	StatusInProgress     = 1
	StatusClear          = 2
	StatusRewardReceived = 9
)

//go:embed rules.json
var rulesJSON []byte

//go:embed rules_regional.json
var regionalRulesJSON []byte

// rules_extra.json: hand-written rules for missions the generator can't read
// from their names. Sun/Moon on Normal (2100xx): option groups 113-120 match
// the Hard missions' 10013-10020 and their chapters. The Wishing Space (261xx):
// event chapter 551, which their link opens. Mama's Exciting Festival (27101,
// 900925): the summon that ran over exactly the mission's term.
//
//go:embed rules_extra.json
var extraRulesJSON []byte

// QuestFilter selects the quests a quest-clear mission counts. The kinds (Main,
// Event, EventTypes, EventChapters, MainChapters, DailyLimited, Quests) are
// alternatives; with none set, every counted quest matches. MainChapters
// without Order means finishing a chapter. Diff, Order and Characters
// narrow further. Main quest numbers are positions within a difficulty.
// Event chapters number across difficulties (Hard 11-20, EX Hard 31-35)
// unless Diff is given ("Quest 3 on EX Hard").
type QuestFilter struct {
	Main          bool    `json:"main"`
	Event         bool    `json:"event"`
	EventTypes    []int32 `json:"event_types"`
	EventChapters []int32 `json:"event_chapters"`
	MainChapters  []int32 `json:"main_chapters"`
	DailyLimited  bool    `json:"daily_limited"`
	Diff          []int32 `json:"diff"`
	Order         int32   `json:"order"`
	Characters    []int32 `json:"characters"`
	Quests        []int32 `json:"quests"`
}

type Rule struct {
	MissionId  int32         `json:"id"`
	Condition  ruleCondition `json:"mc"` // type, counter group, option group, option-detail group
	Kind       string        `json:"k"`
	Quest      *QuestFilter  `json:"q"`
	Costumes   []int32       `json:"c"` // negative: any costume of that character
	Weapons    []int32       `json:"w"`
	Characters []int32       `json:"ch"`
	NoSkip     bool          `json:"ns"`
	Only       bool          `json:"co"` // every costume in the deck must match Costumes
	Gacha      string        `json:"g"`
	Gachas     []int32       `json:"gi,omitempty"` // summon ids: count draws on these only
	Explores   []int32       `json:"ex"`           // explore ids
	Bosses     []int32       `json:"bh"`           // subjugation boss ids
	BoardTypes []int32       `json:"bg"`           // Mythic Slab CharacterBoardGroupType
	LiveType   int32         `json:"lt"`           // concert: client enum LiveType
	// NoTutorials are tutorials (TutorialType) the player must never have
	// played for a quest clear to count.
	NoTutorials []int32 `json:"nt"`
	Word        string  `json:"wd"` // profile message: the words it must contain (lower case)
}

type Mission struct {
	masterdata.EntityMMission
	Rule          Rule
	Category      int32
	SubCategoryId int32
	Start, End    int64
	Unlock        masterdata.EntityMMissionUnlockCondition
}

// Daily missions start again every day.
func (m *Mission) Daily() bool {
	return m.Category == CategoryDaily || m.Category == CategoryMissionPassDaily
}

// questPlace is where a quest sits: main story chapter or event chapter, with
// its difficulty, its place in the chapter (SortOrder) and its place among the
// chapter's quests of that difficulty (1-based).
type questPlace struct {
	MainChapter  int32
	EventChapter int32
	EventType    int32
	Difficulty   int32
	Order        int32
	Rank         int32
	Uncounted    bool // Main story checkpoints, including the opening scene.
	ChapterEnd   bool // Last counted quest in this difficulty.
}

type Catalog struct {
	Panels         *Panels // the Anecdotes' panel sheets (panels.go)
	Missions       []*Mission
	ByKind         map[string][]*Mission
	ById           map[int32]*Mission
	Rewards        map[int32][]masterdata.EntityMMissionReward
	Passes         map[int32]masterdata.EntityMMissionPass
	PassByGroup    map[int32]int32 // MissionGroupId -> MissionPassId
	PassLevels     map[int32][]masterdata.EntityMMissionPassLevelGroup
	PassRewards    map[int32][]masterdata.EntityMMissionPassRewardGroup
	QuestStamina   map[int32]int32
	QuestDailyMax  map[int32]int32
	places         map[int32][]questPlace
	chapterChars   map[int32][]int32 // event chapter -> characters
	costumeChar    map[int32]int32
	questBosses    map[int32]int64      // quest -> boss enemies in its battles
	reportItems    map[int32]bool       // important items that are a Hidden Story
	reportNeeds    map[int32][]int32    // GimmickId -> Hidden Story missions its report needs (upstream 5f504b9)
	shopGroups     map[int32]int32      // ShopId -> ShopGroupType
	shopItemGroups map[int32]int32      // ShopItemId -> ShopGroupType of a shop that sells it
	exploreGroups  map[int32]int32      // ExploreId -> ExploreGroupId
	boards         map[int32]boardPlace // CharacterBoardId -> owner and group type
	encyclopedia   encyclopedia
	ruleChanges    map[int32]string // revisions differing from the old, ID-only rules
}

// boardPlace is whose Mythic Slab a board is and which of its groups (Stone
// Tower or Cursed God Monument) it belongs to.
type boardPlace struct {
	CharacterId int32
	GroupType   int32
}

// encyclopedia is what the Encyclopedia (library catalog) lists.
type encyclopedia struct {
	costumes, weapons, companions, partsGroups, thoughts map[int32]bool
}

var (
	cacheMu sync.Mutex
	cache   = map[*runtime.Catalogs]*Catalog{}
	holder  *runtime.Holder
)

// SetHolder gives the package the server's master data.
func SetHolder(h *runtime.Holder) { holder = h }

// RunningHolder is the running server's master data, nil outside it (Pod
// Programs' edits use it so they read the tables the game is served).
func RunningHolder() *runtime.Holder { return holder }

// Current is the catalog for the master data in use, or nil before SetHolder.
func Current() *Catalog {
	if holder == nil {
		return nil
	}
	cats := holder.Get()
	cacheMu.Lock()
	defer cacheMu.Unlock()
	if c, ok := cache[cats]; ok {
		return c
	}
	c, err := loadCatalog(cats.Quest)
	if err != nil {
		log.Printf("[missions] load: %v", err)
		return nil
	}
	clear(cache) // master data was reloaded: drop the old catalog
	cache[cats] = c
	return c
}

func read[T any](key string) []T {
	rows, err := utils.ReadTable[T](key)
	if err != nil {
		log.Printf("[missions] read %s: %v", key, err)
	}
	return rows
}

func loadCatalog(quests *masterdata.QuestCatalog) (*Catalog, error) {
	rules, err := loadRules()
	if err != nil {
		return nil, err
	}
	hiddenStories, err := masterdata.LoadHiddenStoryRequirements()
	if err != nil {
		return nil, err
	}
	groups := map[int32]masterdata.EntityMMissionGroup{}
	for _, g := range read[masterdata.EntityMMissionGroup]("m_mission_group") {
		groups[g.MissionGroupId] = g
	}
	terms := map[int32]masterdata.EntityMMissionTerm{}
	for _, t := range read[masterdata.EntityMMissionTerm]("m_mission_term") {
		terms[t.MissionTermId] = t
	}
	unlocks := map[int32]masterdata.EntityMMissionUnlockCondition{}
	for _, u := range read[masterdata.EntityMMissionUnlockCondition]("m_mission_unlock_condition") {
		unlocks[u.MissionUnlockConditionId] = u
	}
	c := &Catalog{
		reportNeeds:    hiddenStories.MissionIdsByGimmickId,
		ruleChanges:    map[int32]string{},
		ByKind:         map[string][]*Mission{},
		ById:           map[int32]*Mission{},
		Rewards:        map[int32][]masterdata.EntityMMissionReward{},
		Passes:         map[int32]masterdata.EntityMMissionPass{},
		PassByGroup:    map[int32]int32{},
		PassLevels:     map[int32][]masterdata.EntityMMissionPassLevelGroup{},
		PassRewards:    map[int32][]masterdata.EntityMMissionPassRewardGroup{},
		QuestStamina:   map[int32]int32{},
		QuestDailyMax:  map[int32]int32{},
		places:         map[int32][]questPlace{},
		chapterChars:   map[int32][]int32{},
		costumeChar:    map[int32]int32{},
		questBosses:    quests.BossCountByQuestId,
		reportItems:    map[int32]bool{},
		shopGroups:     map[int32]int32{},
		shopItemGroups: map[int32]int32{},
		exploreGroups:  map[int32]int32{},
		boards:         map[int32]boardPlace{},
		encyclopedia: encyclopedia{costumes: map[int32]bool{}, weapons: map[int32]bool{}, companions: map[int32]bool{},
			partsGroups: map[int32]bool{}, thoughts: map[int32]bool{}},
	}
	for _, row := range read[masterdata.EntityMMission]("m_mission") {
		g := groups[row.MissionGroupId]
		t := terms[row.MissionTermId]
		m := &Mission{EntityMMission: row, Category: g.MissionCategoryType, SubCategoryId: g.MissionSubCategoryId,
			Start: t.StartDatetime, End: t.EndDatetime, Unlock: unlocks[row.MissionUnlockConditionId]}
		if r, ok := rules.find(row); ok {
			m.Rule = r
			c.ByKind[r.Kind] = append(c.ByKind[r.Kind], m)
		}
		if revision := rules.change(row.MissionId, m.Rule); revision != "" {
			c.ruleChanges[row.MissionId] = revision
		}
		c.Missions = append(c.Missions, m)
		c.ById[row.MissionId] = m
	}
	c.Panels = loadPanels()
	for _, r := range read[masterdata.EntityMMissionReward]("m_mission_reward") {
		c.Rewards[r.MissionRewardId] = append(c.Rewards[r.MissionRewardId], r)
	}
	for _, p := range read[masterdata.EntityMMissionPass]("m_mission_pass") {
		c.Passes[p.MissionPassId] = p
	}
	for _, g := range read[masterdata.EntityMMissionPassMissionGroup]("m_mission_pass_mission_group") {
		c.PassByGroup[g.MissionGroupId] = g.MissionPassId
	}
	for _, l := range read[masterdata.EntityMMissionPassLevelGroup]("m_mission_pass_level_group") {
		c.PassLevels[l.MissionPassLevelGroupId] = append(c.PassLevels[l.MissionPassLevelGroupId], l)
	}
	for _, r := range read[masterdata.EntityMMissionPassRewardGroup]("m_mission_pass_reward_group") {
		c.PassRewards[r.MissionPassRewardGroupId] = append(c.PassRewards[r.MissionPassRewardGroupId], r)
	}
	for _, q := range quests.QuestById {
		c.QuestStamina[q.QuestId] = q.Stamina
		c.QuestDailyMax[q.QuestId] = q.DailyClearableCount
	}

	// Main story: chapter -> sequence group (one per difficulty) -> quests in order.
	mainSeq := map[int32][]masterdata.EntityMMainQuestSequence{}
	for _, s := range read[masterdata.EntityMMainQuestSequence]("m_main_quest_sequence") {
		mainSeq[s.MainQuestSequenceId] = append(mainSeq[s.MainQuestSequenceId], s)
	}
	mainGroups := map[int32][]masterdata.EntityMMainQuestSequenceGroup{}
	for _, g := range read[masterdata.EntityMMainQuestSequenceGroup]("m_main_quest_sequence_group") {
		mainGroups[g.MainQuestSequenceGroupId] = append(mainGroups[g.MainQuestSequenceGroupId], g)
	}
	for _, ch := range read[masterdata.EntityMMainQuestChapter]("m_main_quest_chapter") {
		for _, g := range mainGroups[ch.MainQuestSequenceGroupId] {
			c.addMainSequence(quests, ch.MainQuestChapterId, g.DifficultyType, mainSeq[g.MainQuestSequenceId])
		}
	}
	// Events: chapter -> sequence group (one per difficulty) -> quests in order.
	eventSeq := map[int32][]masterdata.EntityMEventQuestSequence{}
	for _, s := range read[masterdata.EntityMEventQuestSequence]("m_event_quest_sequence") {
		eventSeq[s.EventQuestSequenceId] = append(eventSeq[s.EventQuestSequenceId], s)
	}
	eventGroups := map[int32][]masterdata.EntityMEventQuestSequenceGroup{}
	for _, g := range read[masterdata.EntityMEventQuestSequenceGroup]("m_event_quest_sequence_group") {
		eventGroups[g.EventQuestSequenceGroupId] = append(eventGroups[g.EventQuestSequenceGroupId], g)
	}
	for _, ch := range read[masterdata.EntityMEventQuestChapter]("m_event_quest_chapter") {
		for _, g := range eventGroups[ch.EventQuestSequenceGroupId] {
			for _, s := range eventSeq[g.EventQuestSequenceId] {
				c.places[s.QuestId] = append(c.places[s.QuestId], questPlace{EventChapter: ch.EventQuestChapterId, EventType: ch.EventQuestType, Difficulty: g.DifficultyType,
					Order: s.SortOrder, Rank: rank(eventSeq[g.EventQuestSequenceId], s.SortOrder, func(s masterdata.EntityMEventQuestSequence) int32 { return s.SortOrder })})
			}
		}
	}
	for _, cc := range read[masterdata.EntityMEventQuestChapterCharacter]("m_event_quest_chapter_character") {
		c.chapterChars[cc.EventQuestChapterId] = append(c.chapterChars[cc.EventQuestChapterId], cc.CharacterId)
	}
	for _, co := range quests.CostumeById {
		c.costumeChar[co.CostumeId] = co.CharacterId
	}
	limitCostume := map[int32]int32{}
	for _, l := range read[masterdata.EntityMEventQuestLimitContent]("m_event_quest_limit_content") {
		limitCostume[l.EventQuestLimitContentId] = l.CostumeId
	}
	for _, r := range read[masterdata.EntityMEventQuestChapterLimitContentRelation]("m_event_quest_chapter_limit_content_relation") {
		if ch := c.costumeChar[limitCostume[r.EventQuestLimitContentId]]; ch != 0 {
			c.chapterChars[r.EventQuestChapterId] = append(c.chapterChars[r.EventQuestChapterId], ch)
		}
	}
	cellItems, groupCells := map[int32][]int32{}, map[int32][]int32{}
	for _, cell := range read[masterdata.EntityMShopItemCell]("m_shop_item_cell") {
		cellItems[cell.ShopItemCellId] = append(cellItems[cell.ShopItemCellId], cell.ShopItemId)
	}
	for _, g := range read[masterdata.EntityMShopItemCellGroup]("m_shop_item_cell_group") {
		groupCells[g.ShopItemCellGroupId] = append(groupCells[g.ShopItemCellGroupId], g.ShopItemCellId)
	}
	for _, s := range read[masterdata.EntityMShop]("m_shop") {
		c.shopGroups[s.ShopId] = s.ShopGroupType
		for _, cell := range groupCells[s.ShopItemCellGroupId] {
			for _, item := range cellItems[cell] {
				c.shopItemGroups[item] = s.ShopGroupType
			}
		}
	}
	for _, g := range read[masterdata.EntityMExploreGroup]("m_explore_group") {
		c.exploreGroups[g.ExploreId] = g.ExploreGroupId
	}
	for _, it := range read[masterdata.EntityMImportantItem]("m_important_item") {
		if it.ReportId != 0 {
			c.reportItems[it.ImportantItemId] = true
		}
	}
	// Mythic Slab: board -> group (type) -> category -> character.
	categoryChar := map[int32]int32{}
	for _, a := range read[masterdata.EntityMCharacterBoardAssignment]("m_character_board_assignment") {
		categoryChar[a.CharacterBoardCategoryId] = a.CharacterId
	}
	boardGroups := map[int32]masterdata.EntityMCharacterBoardGroup{}
	for _, g := range read[masterdata.EntityMCharacterBoardGroup]("m_character_board_group") {
		boardGroups[g.CharacterBoardGroupId] = g
	}
	for _, b := range read[masterdata.EntityMCharacterBoard]("m_character_board") {
		g := boardGroups[b.CharacterBoardGroupId]
		c.boards[b.CharacterBoardId] = boardPlace{CharacterId: categoryChar[g.CharacterBoardCategoryId], GroupType: g.CharacterBoardGroupType}
	}
	e := c.encyclopedia
	for _, r := range read[masterdata.EntityMCatalogCostume]("m_catalog_costume") {
		e.costumes[r.CostumeId] = true
	}
	for _, r := range read[masterdata.EntityMCatalogWeapon]("m_catalog_weapon") {
		e.weapons[r.WeaponId] = true
	}
	for _, r := range read[masterdata.EntityMCatalogCompanion]("m_catalog_companion") {
		e.companions[r.CompanionId] = true
	}
	for _, r := range read[masterdata.EntityMCatalogPartsGroup]("m_catalog_parts_group") {
		e.partsGroups[r.PartsGroupId] = true
	}
	for _, r := range read[masterdata.EntityMCatalogThought]("m_catalog_thought") {
		e.thoughts[r.ThoughtId] = true
	}
	log.Printf("[missions] %d missions, %d rule revisions", len(c.Missions), len(c.ruleChanges))
	return c, nil
}

// The story saves some scenes as cleared just to advance the checkpoint.
// IsCountedAsQuest is independent of whether the scene runs in the background.
func (c *Catalog) addMainSequence(quests *masterdata.QuestCatalog, chapter, difficulty int32, seq []masterdata.EntityMMainQuestSequence) {
	counted := make([]masterdata.EntityMMainQuestSequence, 0, len(seq))
	for _, s := range seq {
		if quests.QuestById[s.QuestId].IsCountedAsQuest {
			counted = append(counted, s)
		}
	}
	for _, s := range seq {
		// Chapter 12, for example, sorts quests 1-4 as 1, 4, 7, 10.
		number := rank(counted, s.SortOrder, func(s masterdata.EntityMMainQuestSequence) int32 { return s.SortOrder })
		isCounted := quests.QuestById[s.QuestId].IsCountedAsQuest
		c.places[s.QuestId] = append(c.places[s.QuestId], questPlace{
			MainChapter: chapter, Difficulty: difficulty, Order: s.SortOrder, Rank: number,
			Uncounted: !isCounted, ChapterEnd: isCounted && number == int32(len(counted)),
		})
	}
}

// rank is a sort order's place (1-based) among a sequence's sort orders.
func rank[T any](seq []T, order int32, sortOrder func(T) int32) int32 {
	n := int32(1)
	for _, s := range seq {
		if sortOrder(s) < order {
			n++
		}
	}
	return n
}

func contains(list []int32, v int32) bool {
	for _, x := range list {
		if x == v {
			return true
		}
	}
	return false
}

// QuestMatches reports whether clearing questId counts for the filter.
func (c *Catalog) QuestMatches(f *QuestFilter, questId int32) bool {
	return c.questMatches(f, questId, false)
}

// The old story criteria are used only to identify excess credit on existing saves.
func (c *Catalog) questMatches(f *QuestFilter, questId int32, oldStory bool) bool {
	if f == nil {
		f = &QuestFilter{}
	}
	places := c.places[questId]
	kinds := f.Main || f.Event || len(f.EventTypes) > 0 || len(f.EventChapters) > 0 || len(f.MainChapters) > 0 || f.DailyLimited ||
		len(f.Quests) > 0
	if len(places) == 0 {
		// Quests outside both trees (extra quests, subjugation): only an unfiltered count includes them.
		return (!kinds || contains(f.Quests, questId)) && len(f.Diff) == 0 && f.Order == 0 && len(f.Characters) == 0
	}
	for _, p := range places {
		if p.Uncounted && !oldStory {
			continue
		}
		if kinds {
			ok := (f.Main && p.MainChapter != 0) ||
				(f.Event && p.EventChapter != 0) ||
				(p.EventChapter != 0 && contains(f.EventTypes, p.EventType)) ||
				(p.EventChapter != 0 && matchesEventChapter(f.EventChapters, p.EventChapter)) ||
				(p.MainChapter != 0 && contains(f.MainChapters, p.MainChapter) && (f.Order != 0 || p.ChapterEnd || oldStory)) ||
				(f.DailyLimited && c.QuestDailyMax[questId] > 0) ||
				contains(f.Quests, questId)
			if !ok {
				continue
			}
		}
		if len(f.Diff) > 0 && !contains(f.Diff, p.Difficulty) {
			continue
		}
		number := p.Order
		if len(f.Diff) > 0 || (p.MainChapter != 0 && !oldStory) {
			number = p.Rank
		}
		if f.Order != 0 && number != f.Order {
			continue
		}
		if len(f.Characters) > 0 {
			found := false
			for _, ch := range c.chapterChars[p.EventChapter] {
				found = found || contains(f.Characters, ch)
			}
			if !found {
				continue
			}
		}
		return true
	}
	return false
}

// CostumeMatches reports whether a costume satisfies a rule's costume list.
func (c *Catalog) CostumeMatches(list []int32, costumeId int32) bool {
	if len(list) == 0 {
		return true
	}
	for _, id := range list {
		if id == costumeId || (id < 0 && c.costumeChar[costumeId] == -id) {
			return true
		}
	}
	return false
}
