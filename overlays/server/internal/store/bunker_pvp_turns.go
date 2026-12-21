package store

// PvpTurnRepository is Bunker's addition to PvpRepository for season turns
// (pvp/bunker_season.go): a season id that comes round again starts afresh.
type PvpTurnRepository interface {
	// PvpSeasonClosed reports whether seasonId was opened and closed.
	PvpSeasonClosed(seasonId int32) (bool, error)
	// PvpUnclaimedSeasonUserIds are the players with a final rank in
	// seasonId whose season reward is not received yet.
	PvpUnclaimedSeasonUserIds(seasonId int32) ([]int64, error)
	// ResetPvpSeason removes a closed season's entries, bots, battles and
	// the matchings that name them, and the season itself, so it can open
	// again. It does nothing unless the season is closed.
	ResetPvpSeason(seasonId int32) error
}

// PvpLadderRebuilder lets Bunker replace a season's bot ladder when Pod
// Programs › Deck Builder writes new lineups (pvp/bunker_decktable.go).
type PvpLadderRebuilder interface {
	// RetirePvpBotLadder takes seasonId's bots off its ladder (they stay for
	// battle logs) and empties the matchings that offer them, so the next
	// CreatePvpBotLadder makes a new one.
	RetirePvpBotLadder(seasonId int32) error
}

// PvpLadderPositions finds a bot's place on its season's ladder (0 = top):
// bots are stored top first with consecutive ids.
type PvpLadderPositions interface {
	PvpBotPosition(botId int64) (int, bool, error)
}

// PvpBotAttack is a bot's attack on a player's defence deck
// (service/bunker_arena_defense.go).
type PvpBotAttack struct {
	SeasonId            int32
	DefenderUserId      int64
	BotId               int64
	FinishedAt          int64
	AttackerWon         bool
	AttackerPoint       int32
	AttackerRank        int32
	DefenderBeforePoint int32
	DefenderAfterPoint  int32
	AttackerDeckPower   int32
	AttackerCostumeIds  []int32
}

// PvpBotAttacks records and lists bots' attacks on defence decks.
type PvpBotAttacks interface {
	// RecordPvpBotAttacks plays attacks (oldest first; AttackerPoint and
	// AttackerWon set) against userId's season entry: settle gives the
	// defender's points after each, which the entry and the attack keep.
	RecordPvpBotAttacks(seasonId int32, userId int64, attacks []PvpBotAttack, settle PvpSettleFunc) error
	PvpBotAttackLog(userId int64, seasonId int32, limit int) ([]PvpBotAttack, error)
}

// PvpBotAtPlace is the bot at a place (0 = top) of seasonId's ladder.
type PvpBotAtPlace interface {
	PvpBotAtPlace(seasonId int32, place int) (int64, bool, error)
}

// PvpEntryImporter writes a season entry carried over from Bunker's own
// Arena of 2.7.0 and earlier (service/bunker_arena_upgrade.go).
type PvpEntryImporter interface {
	// ImportPvpEntry writes entry unless the player already has one in its
	// season; bestRank 0 leaves the best rank unset.
	ImportPvpEntry(entry PvpSeasonEntry, bestRank int32) error
	// ImportPvpWeek records that the player battled in seasonId during
	// weeklyVersion (at playedAt) before the move, so that week settles for
	// them as it does for everyone who battled in it.
	ImportPvpWeek(seasonId int32, userId, weeklyVersion, playedAt int64) error
}
