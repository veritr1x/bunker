package store

import (
	"maps"
	"reflect"
	"slices"
)

// ExtState is save data Bunker adds on top of the Lunar Tear schema. It is
// stored as one JSON document per user (table user_bunker_ext), so new fields
// need no migration.
type ExtState struct {
	MissionsVersion int32 `json:"missionsVersion,omitempty"`
	// Rules differing from the legacy Global ID-only mission rules. This
	// prevents stale regional completions from paying after an update/import.
	MissionRuleRevisions map[int32]string `json:"missionRuleRevisions,omitempty"`
	TimeKeysVersion      int32            `json:"timeKeysVersion,omitempty"` // 1: daily timestamps moved to the GMT-8 day
	CalendarLoop         int32            `json:"calendarLoop,omitempty"`    // Original calendar loop the rotating progress belongs to
	ChapterGachaIds      int32            `json:"chapterGachaIds,omitempty"` // 1: chapter summon progress moved to model.ChapterGachaIdBase
	// GachaExec counts draws of summon price options that have a limit
	// (free once a day, one-time guaranteed): GachaPricePhaseId -> count.
	GachaExec           map[int32]GachaExecState        `json:"gachaExec,omitempty"`
	MissionPass         map[int32]MissionPassPointState `json:"missionPass,omitempty"`
	DailyGroupReward    DailyGroupRewardState           `json:"dailyGroupReward"`
	SceneChoices        map[int32]SceneChoiceState      `json:"sceneChoices,omitempty"`        // by QuestSceneChoiceGroupingId
	SceneChoiceHistory  map[int32]int64                 `json:"sceneChoiceHistory,omitempty"`  // QuestSceneChoiceEffectId -> choice time
	LevelBonusConfirmed map[int32]int32                 `json:"levelBonusConfirmed,omitempty"` // CostumeId -> confirmed bonus level
	Pvp                 PvpState                        `json:"pvp"`
	Quest               QuestExtState                   `json:"quest"`
	Friends             FriendState                     `json:"friends"`
	LastDeck            LastDeckState                   `json:"lastDeck"`
	// CharacterViewerFields are the character viewer fields the client was
	// told were unlocked: CharacterViewerFieldId -> release time.
	CharacterViewerFields map[int32]int64 `json:"characterViewerFields,omitempty"`
	// History is the profile's play history counters that are counted
	// (profile.history.name.NNN -> count; see internal/missions/history.go).
	History map[int32]int64 `json:"history,omitempty"`
	// EventLoginBonuses are the stamp cards of dated login bonuses, beside the
	// everyday one in UserState.LoginBonus.
	EventLoginBonuses map[int32]UserLoginBonusState `json:"eventLoginBonuses,omitempty"`
	// A manual start can be stopped only while that same registration is
	// active. Historical gifts are once per player, across calendar loops.
	ManualWelcome int64           `json:"manualWelcome,omitempty"`
	WelcomeClaims map[int32]int32 `json:"welcomeClaims,omitempty"` // campaign -> chosen tier
	// LoginClock is where the clocks stood at the last login bonus with the
	// Original calendar on: the dated cards catch up the game days the
	// calendar skipped since (service/bunker_login_bonus.go).
	LoginClock LoginClockState `json:"loginClock,omitzero"`
	// Beginner and Comeback are the player's beginner and comeback campaigns
	// (internal/campaign/status.go).
	Beginner CampaignJoinState `json:"beginner"`
	// BoxMonth is, per box summon, the month its box was last refilled.
	BoxMonth map[int32]int64   `json:"boxMonth,omitempty"`
	Comeback CampaignJoinState `json:"comeback"`
	// PanelMissions are the Anecdotes' panel sheets, by web panel mission
	// (one per run: the Original calendar's copies have ids of their own).
	PanelMissions map[int32]PanelMissionState `json:"panelMissions,omitempty"`
	// PanelPagesImported are the Anecdote story pages a save made from an
	// official dump had completed (page id -> time; internal/userdump). The dump
	// names the pages, not the sheets behind them, so they are kept as they came
	// and never change afterwards.
	PanelPagesImported map[int32]int64 `json:"panelPagesImported,omitempty"`
	// ReplayFlowRewards are the replay-flow reward groups the player has been
	// paid (QuestReplayFlowRewardGroupId -> when): each pays once
	// (questflow/bunker_replay_rewards.go).
	ReplayFlowRewards map[int32]int64 `json:"replayFlowRewards,omitempty"`
	// OfficialMissions marks a save made from an official dump whose missions
	// the server has not tracked yet: the game counted them, so the first
	// request recounts nothing and starts the play history from them
	// (missions.Track).
	OfficialMissions bool `json:"officialMissions,omitempty"`
	// ImportedBigHunt and ImportedLabyrinths mark a save made from an official
	// dump whose Subjugation scores and Fate Board climbs (by event chapter)
	// still belong to the schedule, week and seasons the account was last
	// played in. The first request moves the scores to the ones open now
	// (missions.Track); opening a Fate Board joins its open season with the
	// climb as it was (service's joinLabyrinthSeason).
	ImportedBigHunt    bool           `json:"importedBigHunt,omitempty"`
	ImportedLabyrinths map[int32]bool `json:"importedLabyrinths,omitempty"`
	// LevelBonusKept are level bonuses of costumes the player no longer has,
	// from an official dump (CostumeId -> highest bonus level released): the
	// game went on counting them for the character.
	LevelBonusKept map[int32]int32 `json:"levelBonusKept,omitempty"`
	// AutoConverts are the latest conversion of each item the game converted
	// for the player (IUserPossessionAutoConvert): from an official dump, then
	// the pieces that make whole items (bunker_pieces.go).
	AutoConverts []AutoConvertState `json:"autoConverts,omitempty"`
	// LimitedOpens are the limited-time offers opened for the player with the
	// Original calendar, by shop item cell: when each opened and closes
	// (service/bunker_limited_offers.go).
	LimitedOpens map[int32]LimitedOpenState `json:"limitedOpens,omitempty"`
	// AllInOne is what the player chose to summon in Bunker's All in One.
	AllInOne AllInOneChoice `json:"allInOne,omitzero"`
	// GrantOverflow is what this request's grants sent to the gift box
	// (see PossessionGranter.GrantFullAs); never saved.
	GrantOverflow []GrantOverflow `json:"-"`
}

// PvpState is the player's Arena: points, battle points, the computer
// opponents offered, logs and weekly results (see internal/pvp).
type PvpState struct {
	SeasonId           int32   `json:"seasonId,omitempty"`
	Point              int32   `json:"point,omitempty"`
	WeekVersion        int64   `json:"weekVersion,omitempty"` // start of the week Point counts for
	MaxSeasonRank      int32   `json:"maxSeasonRank,omitempty"`
	BattlePointMilli   int32   `json:"battlePointMilli,omitempty"`
	BattlePointUpdated int64   `json:"battlePointUpdated,omitempty"` // 0: never used, so full
	WinStreak          int32   `json:"winStreak,omitempty"`
	WinStreakUpdated   int64   `json:"winStreakUpdated,omitempty"`
	DefenseDeckNumber  int32   `json:"defenseDeckNumber,omitempty"`
	DefenseDeckPower   int32   `json:"defenseDeckPower,omitempty"`
	DefenseChecked     int64   `json:"defenseChecked,omitempty"` // defense battles are simulated up to here
	Matching           []int64 `json:"matching,omitempty"`       // computer players offered
	Opponent           int64   `json:"opponent,omitempty"`       // battle started, not finished
	// BattleStarted is when the battle against Opponent started (0 on older
	// saves): one finished in a later week is void.
	BattleStarted int64 `json:"battleStarted,omitempty"`
	// StartPoint is the points the season started with (0 on older saves and
	// imported accounts): a week or season counts as played once Point moved
	// from it or the player battled.
	StartPoint int32 `json:"startPoint,omitempty"`

	// BattleDeck records the opponent at the start of the current battle.
	BattleDeck PvpBattleDeck `json:"battleDeck,omitzero"`
	// OpponentDecks are the Deck Builder table decks (by position) of the opponents
	// listed or being fought, so the deck listed is the deck fought (pvp/decktable.go).
	OpponentDecks     map[int64]int32   `json:"opponentDecks,omitempty"`
	AttackLog         []PvpLog          `json:"attackLog,omitempty"` // newest first
	DefenseLog        []PvpLog          `json:"defenseLog,omitempty"`
	Season            PvpSeasonStats    `json:"season"`
	Weekly            []PvpWeeklyResult `json:"weekly,omitempty"`            // oldest first
	RewardWeekVersion int64             `json:"rewardWeekVersion,omitempty"` // weekly rewards paid up to this week
	RewardSeasonId    int32             `json:"rewardSeasonId,omitempty"`
	SeasonResult      *PvpWeeklyResult  `json:"seasonResult,omitempty"` // an ended season whose rank reward is not paid yet
	// Seasons that ended before SeasonResult's and are not paid yet either, oldest first.
	EarlierSeasonResults []PvpWeeklyResult `json:"earlierSeasonResults,omitempty"`
	LatestVersion        int64             `json:"latestVersion,omitempty"`
	// Upgraded is when this state moved to upstream's Arena tables
	// (service/bunker_arena_upgrade.go); only DefenseChecked is used after.
	Upgraded int64 `json:"upgraded,omitempty"`
}

type PvpBattleDeck struct {
	Power    int32    `json:"power"`
	Costumes [3]int32 `json:"costumes"`
}

type PvpLog struct {
	PlayerId    int64 `json:"playerId"`
	Point       int32 `json:"point"` // the opponent's points
	Victory     bool  `json:"victory"`
	Datetime    int64 `json:"datetime"`
	Fluctuation int32 `json:"fluctuation"` // the player's point change

	Deck PvpBattleDeck `json:"deck,omitzero"`
}

type PvpSeasonStats struct {
	AttackWins    int32 `json:"attackWins,omitempty"`
	AttackLosses  int32 `json:"attackLosses,omitempty"`
	AttackPoint   int32 `json:"attackPoint,omitempty"`
	DefenseWins   int32 `json:"defenseWins,omitempty"`
	DefenseLosses int32 `json:"defenseLosses,omitempty"`
	DefensePoint  int32 `json:"defensePoint,omitempty"`
}

type PvpWeeklyResult struct {
	WeekVersion int64 `json:"weekVersion"`
	SeasonId    int32 `json:"seasonId"`
	GroupId     int32 `json:"groupId"`
	FinalPoint  int32 `json:"finalPoint"`
	FinalRank   int32 `json:"finalRank"`
}

// CampaignJoinState is a beginner or comeback campaign the player joined, and when.
type CampaignJoinState struct {
	CampaignId int32 `json:"campaignId,omitempty"`
	Datetime   int64 `json:"datetime,omitempty"`
}

type GachaExecState struct {
	Count int32 `json:"count"`
	Day   int64 `json:"day,omitempty"`   // game day the count is for, for daily options
	Total bool  `json:"total,omitempty"` // counted over the whole run (masterdata.TotalLimit)
}

func (p PvpState) Clone() PvpState {
	out := p
	out.Matching = slices.Clone(p.Matching)
	out.AttackLog = slices.Clone(p.AttackLog)
	out.DefenseLog = slices.Clone(p.DefenseLog)
	out.Weekly = slices.Clone(p.Weekly)
	return out
}

func (p PvpState) Equal(o PvpState) bool { return reflect.DeepEqual(p, o) }

type MissionPassPointState struct {
	MissionPassId                int32 `json:"missionPassId"`
	Point                        int32 `json:"point"`
	PremiumRewardReceivedLevel   int32 `json:"premiumRewardReceivedLevel"`
	NoPremiumRewardReceivedLevel int32 `json:"noPremiumRewardReceivedLevel"`
	LatestVersion                int64 `json:"latestVersion"`
}

type DailyGroupRewardState struct {
	LastRewardReceiveEventQuestDailyGroupId int32 `json:"lastRewardReceiveEventQuestDailyGroupId"`
	LastRewardReceiveDatetime               int64 `json:"lastRewardReceiveDatetime"`
	LatestVersion                           int64 `json:"latestVersion"`
}

type SceneChoiceState struct {
	QuestSceneChoiceGroupingId int32 `json:"questSceneChoiceGroupingId"`
	QuestSceneChoiceEffectId   int32 `json:"questSceneChoiceEffectId"`
	LatestVersion              int64 `json:"latestVersion"`
}

func (e *ExtState) EnsureMaps() {
	if e.MissionPass == nil {
		e.MissionPass = make(map[int32]MissionPassPointState)
	}
	if e.SceneChoices == nil {
		e.SceneChoices = make(map[int32]SceneChoiceState)
	}
	if e.SceneChoiceHistory == nil {
		e.SceneChoiceHistory = make(map[int32]int64)
	}
	if e.LevelBonusConfirmed == nil {
		e.LevelBonusConfirmed = make(map[int32]int32)
	}
	if e.History == nil {
		e.History = make(map[int32]int64)
	}
	if e.PanelMissions == nil {
		e.PanelMissions = make(map[int32]PanelMissionState)
	}
}

// PanelMissionState is one Anecdote run's sheets. Panels are keyed page*100 +
// their place on the page; PageDone is when a page's sheet was completed.
type PanelMissionState struct {
	Progress map[int32]int64 `json:"progress,omitempty"`
	Claimed  map[int32]bool  `json:"claimed,omitempty"`
	PageDone map[int32]int64 `json:"pageDone,omitempty"`
}

func (p PanelMissionState) clone() PanelMissionState {
	return PanelMissionState{Progress: maps.Clone(p.Progress), Claimed: maps.Clone(p.Claimed), PageDone: maps.Clone(p.PageDone)}
}

func (p PanelMissionState) equal(o PanelMissionState) bool {
	return maps.Equal(p.Progress, o.Progress) && maps.Equal(p.Claimed, o.Claimed) && maps.Equal(p.PageDone, o.PageDone)
}

// LoginClockState is the game and real time of a login bonus, and the loop
// start of the calendar it was on.
type LoginClockState struct {
	Game      int64 `json:"game"`
	Real      int64 `json:"real"`
	LoopStart int64 `json:"loopStart"`
}

// AutoConvertState is one conversion the game made of an item the player held.
type AutoConvertState struct {
	PossessionType   int32 `json:"possessionType"`
	PossessionId     int32 `json:"possessionId"`
	FromCount        int32 `json:"fromCount"`
	ToPossessionType int32 `json:"toPossessionType"`
	ToPossessionId   int32 `json:"toPossessionId"`
	ToCount          int32 `json:"toCount"`
	ConvertDatetime  int64 `json:"convertDatetime"`
	LatestVersion    int64 `json:"latestVersion"`
}

// LimitedOpenState is one limited-time offer's window for a player.
type LimitedOpenState struct {
	Open  int64 `json:"open"`
	Close int64 `json:"close"`
}

func (e ExtState) Clone() ExtState {
	out := e
	out.LimitedOpens = maps.Clone(e.LimitedOpens)
	out.ReplayFlowRewards = maps.Clone(e.ReplayFlowRewards)
	out.ImportedLabyrinths = maps.Clone(e.ImportedLabyrinths)
	out.MissionRuleRevisions = maps.Clone(e.MissionRuleRevisions)
	out.MissionPass = maps.Clone(e.MissionPass)
	out.GachaExec = maps.Clone(e.GachaExec)
	out.SceneChoices = maps.Clone(e.SceneChoices)
	out.SceneChoiceHistory = maps.Clone(e.SceneChoiceHistory)
	out.LevelBonusConfirmed = maps.Clone(e.LevelBonusConfirmed)
	out.CharacterViewerFields = maps.Clone(e.CharacterViewerFields)
	if e.PanelMissions != nil {
		out.PanelMissions = make(map[int32]PanelMissionState, len(e.PanelMissions))
		for k, v := range e.PanelMissions {
			out.PanelMissions[k] = v.clone()
		}
	}
	out.History = maps.Clone(e.History)
	out.EventLoginBonuses = maps.Clone(e.EventLoginBonuses)
	out.WelcomeClaims = maps.Clone(e.WelcomeClaims)
	out.BoxMonth = maps.Clone(e.BoxMonth)
	out.GrantOverflow = slices.Clone(e.GrantOverflow)
	out.AllInOne = e.AllInOne.clone()
	out.Pvp = e.Pvp.Clone()
	out.Quest = e.Quest.Clone()
	out.Friends = e.Friends.Clone()
	return out
}

// Equal compares every field that is saved: the save is written only when it
// sees a change, so a field left out here is lost (bunker_ext_test.go).
func (e ExtState) Equal(o ExtState) bool {
	return e.MissionsVersion == o.MissionsVersion && e.OfficialMissions == o.OfficialMissions && e.ImportedBigHunt == o.ImportedBigHunt && maps.Equal(e.ImportedLabyrinths, o.ImportedLabyrinths) && maps.Equal(e.ReplayFlowRewards, o.ReplayFlowRewards) && e.TimeKeysVersion == o.TimeKeysVersion && e.CalendarLoop == o.CalendarLoop && e.ChapterGachaIds == o.ChapterGachaIds && e.DailyGroupReward == o.DailyGroupReward &&
		maps.Equal(e.MissionPass, o.MissionPass) && maps.Equal(e.GachaExec, o.GachaExec) && maps.Equal(e.LimitedOpens, o.LimitedOpens) &&
		maps.Equal(e.MissionRuleRevisions, o.MissionRuleRevisions) &&
		maps.Equal(e.SceneChoices, o.SceneChoices) &&
		maps.Equal(e.SceneChoiceHistory, o.SceneChoiceHistory) &&
		maps.Equal(e.LevelBonusConfirmed, o.LevelBonusConfirmed) &&
		maps.Equal(e.CharacterViewerFields, o.CharacterViewerFields) &&
		maps.Equal(e.History, o.History) &&
		maps.Equal(e.BoxMonth, o.BoxMonth) && slices.Equal(e.AutoConverts, o.AutoConverts) &&
		maps.Equal(e.LevelBonusKept, o.LevelBonusKept) && maps.Equal(e.PanelPagesImported, o.PanelPagesImported) &&
		e.Beginner == o.Beginner && e.Comeback == o.Comeback &&
		e.ManualWelcome == o.ManualWelcome && maps.Equal(e.WelcomeClaims, o.WelcomeClaims) &&
		maps.Equal(e.EventLoginBonuses, o.EventLoginBonuses) && e.LoginClock == o.LoginClock && e.AllInOne.equal(o.AllInOne) &&
		e.Pvp.Equal(o.Pvp) && e.Quest.Equal(o.Quest) &&
		e.Friends.Equal(o.Friends) && e.LastDeck == o.LastDeck &&
		maps.EqualFunc(e.PanelMissions, o.PanelMissions, PanelMissionState.equal)
}
