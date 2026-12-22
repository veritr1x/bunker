package pvp

// Bunker: the bots' decks from Pod Programs › Deck Builder
// (bunker_arena_decks.json beside the save, written by deckbuilder/ladder.py):
// real lineups with full loadouts, each rated by quality (its win rate
// against the meta decks). When the season's ladder is generated with the
// file present, bots above the introductory grades field a lineup from it:
// the top metaRanks bots the strongest lineups, the rest a lineup whose
// quality matches their force band through the table's power-to-quality
// curve, so quality rises up the ladder with force. Levels are set as for
// any bot, to bring the deck's force into its band. Without the file the
// ladder is upstream's.

import (
	"encoding/json"
	"math"
	"math/rand"
	"os"
	"path/filepath"
	"sort"
	"sync"

	pb "lunar-tear/server/gen/proto"
)

const (
	deckFile   = "bunker_arena_decks.json"
	metaRanks  = 100  // ranks that always field the strongest decks
	metaShare  = 0.02 // the strongest decks: this share of the table
	jitter     = 0.03 // quality spread around a band's quality
	tableTries = 8    // level adjustments to bring a lineup into its band
)

type LoadoutPart struct {
	Id   int32      `json:"id"`
	Main int32      `json:"main"`
	Subs [][3]int32 `json:"subs"` // kind, calculation, value
}

type LoadoutCharacter struct {
	Costume    int32         `json:"costume"`
	MainWeapon int32         `json:"main_weapon"`
	Subs       []int32       `json:"subs"`
	Companion  int32         `json:"companion"`
	Parts      []LoadoutPart `json:"parts"`
	Thought    int32         `json:"thought"`
	Karma      []int32       `json:"karma"`
	Awaken     int32         `json:"awaken"`
	Board      bool          `json:"board"`
}

type DeckLoadout struct {
	Quality    float64            `json:"quality"`
	Power      int32              `json:"power"`
	Characters []LoadoutCharacter `json:"characters"`
}

type DeckTable struct {
	Decks          []DeckLoadout `json:"decks"` // strongest first
	PowerToQuality [][2]float64  `json:"power_to_quality"`
}

var (
	dataDir   string
	tableMu   sync.Mutex
	tableAt   int64
	tableData *DeckTable
)

// SetDataDir is where the save and Deck Builder's files are.
func SetDataDir(dir string) { dataDir = dir }

// LoadDeckTable reads a deck table, strongest deck first.
func LoadDeckTable(path string) (*DeckTable, error) {
	b, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	var t DeckTable
	if err := json.Unmarshal(b, &t); err != nil {
		return nil, err
	}
	sort.SliceStable(t.Decks, func(i, j int) bool { return t.Decks[i].Quality > t.Decks[j].Quality })
	return &t, nil
}

// currentTable is the table beside the save, read again when it changes; nil without one.
func currentTable() *DeckTable {
	if dataDir == "" {
		return nil
	}
	path := filepath.Join(dataDir, deckFile)
	st, err := os.Stat(path)
	tableMu.Lock()
	defer tableMu.Unlock()
	if err != nil {
		tableData, tableAt = nil, 0
		return nil
	}
	if st.ModTime().UnixNano() != tableAt {
		t, err := LoadDeckTable(path)
		if err != nil || len(t.Decks) == 0 {
			t = nil
		}
		tableData, tableAt = t, st.ModTime().UnixNano()
	}
	return tableData
}

// qualityAt reads a force through the table's power-to-quality curve.
func (t *DeckTable) qualityAt(power int32) float64 {
	c := t.PowerToQuality
	if len(c) == 0 {
		return t.Decks[len(t.Decks)-1].Quality
	}
	p := float64(power)
	if p <= c[0][0] {
		return c[0][1]
	}
	for i := 1; i < len(c); i++ {
		if p <= c[i][0] {
			f := (p - c[i-1][0]) / (c[i][0] - c[i-1][0])
			return c[i-1][1] + f*(c[i][1]-c[i-1][1])
		}
	}
	return c[len(c)-1][1]
}

// pickIndex is the lineup the bot at rank (1 = top) with force band
// [low, high) fields.
func (t *DeckTable) pickIndex(rank int, low, high int32, rng *rand.Rand) int {
	n := len(t.Decks)
	if rank <= metaRanks {
		return rng.Intn(max(1, int(math.Ceil(float64(n)*metaShare))))
	}
	target := t.qualityAt(low+(high-low)/2) + (rng.Float64()*2-1)*jitter
	// decks are strongest first: the first one at or below the target
	i := sort.Search(n, func(i int) bool { return t.Decks[i].Quality <= target })
	if i == n {
		i = n - 1
	}
	if i > 0 && math.Abs(t.Decks[i-1].Quality-target) < math.Abs(t.Decks[i].Quality-target) {
		i--
	}
	return i
}

// loadoutDeck is a lineup at tier: its costumes, weapons, companions,
// memoirs (with their own statuses) and debris, levelled like a dealt deck.
func loadoutDeck(l DeckLoadout, tier botTier, pool botPool, cat OpponentCatalogs) []*pb.PvpDeckCharacter {
	var deck []*pb.PvpDeckCharacter
	for _, ch := range l.Characters {
		costume, ok := pool.costume(ch.Costume, cat)
		if !ok {
			continue
		}
		build := slotBuild{costume: newBotCostume(costume, pool, tier, cat)}
		if w, ok := cat.Weapon.Weapons[ch.MainWeapon]; ok {
			main := newBotWeapon(w, pool, tier, cat)
			build.main = &main
		}
		for _, id := range ch.Subs {
			if w, ok := cat.Weapon.Weapons[id]; ok {
				sub := newBotWeapon(w, pool, tier, cat)
				build.subs = append(build.subs, &sub)
			}
		}
		if ch.Companion != 0 {
			build.companion = &botCompanion{
				candidate: companionCandidate{companionId: ch.Companion},
				info:      &pb.CompanionInfo{CompanionId: ch.Companion, Level: tier.level(botMaxCompanionLevel)},
			}
		}
		for _, part := range ch.Parts {
			master, ok := cat.Parts.PartsById[part.Id]
			if !ok {
				continue
			}
			info := newBotPartsInfo(master, tier)
			info.PartsMainStatusId = part.Main
			info.SubPartsStatus = nil
			for _, s := range part.Subs {
				info.SubPartsStatus = append(info.SubPartsStatus, &pb.PartsSubStatusInfo{
					Level: botPartsSubStatusLevel, StatusKindType: s[0], StatusCalculationType: s[1], StatusChangeValue: s[2],
				})
			}
			build.parts = append(build.parts, &botParts{candidate: partsCandidate{partsId: part.Id, groupId: master.PartsGroupId}, info: info})
		}
		if ch.Thought != 0 {
			build.thought = &botThought{candidate: thoughtCandidate{thoughtId: ch.Thought}, info: &pb.ThoughtInfo{ThoughtId: ch.Thought}}
		}
		deck = append(deck, build.character())
	}
	return deck
}

// costume is the pool's entry for costumeId, or one made from the master
// data when the pool left it out.
func (p botPool) costume(costumeId int32, cat OpponentCatalogs) (poolCostume, bool) {
	for _, costumes := range p.costumesByRarity {
		for _, c := range costumes {
			if c.master.CostumeId == costumeId {
				return c, true
			}
		}
	}
	master, ok := cat.Costume.Costumes[costumeId]
	if !ok {
		return poolCostume{}, false
	}
	return poolCostume{master: master}, true
}

// buildTableDeck is the bot at rank's lineup, levelled into [low, high) as
// buildTargetedDeck does for a dealt deck.
func buildTableDeck(t *DeckTable, rank int, pool botPool, cat OpponentCatalogs, calibration strengthCalibration, low, high int32, rng *rand.Rand) ([]*pb.PvpDeckCharacter, OpponentCard, int64, bool) {
	// Table lineups keep endgame passives and fully rolled memoirs even
	// at level one. Deal ordinary gear in the introductory Force band.
	if low == ladderWeakestForce {
		return nil, OpponentCard{}, 0, false
	}
	lineup := t.Decks[t.pickIndex(rank, low, high, rng)]
	margin := (high - low) / botTargetMarginDivisor
	target := low + margin + rng.Int31n(max(1, high-low-2*margin))
	percent := calibration.percentFor(target)

	var bestDeck []*pb.PvpDeckCharacter
	var bestCard OpponentCard
	var bestPercent int64
	bestDistance := int32(math.MaxInt32)
	for range tableTries {
		deck := loadoutDeck(lineup, botTier{percent: percent}, pool, cat)
		if len(deck) == 0 {
			return nil, OpponentCard{}, 0, false
		}
		card := botCard(deck, cat)
		distance := max(low-card.DeckPower, card.DeckPower-(high-1), 0)
		if distance < bestDistance {
			bestDeck, bestCard, bestPercent, bestDistance = deck, card, percent, distance
		}
		if distance == 0 {
			break
		}
		percent = min(max(percent*int64(target)/int64(max(card.DeckPower, 1)), botMinPercent), botMaxPercent)
	}
	return bestDeck, bestCard, bestPercent, true
}

// appliedFile records which table a season's ladder was built from.
const appliedFile = "bunker_arena_decks.applied"

type appliedTable struct {
	SeasonId int32 `json:"season_id"`
	TableAt  int64 `json:"table_at"` // the table's modification time, 0 without one
}

func tableStamp() int64 {
	if dataDir == "" {
		return 0
	}
	st, err := os.Stat(filepath.Join(dataDir, deckFile))
	if err != nil {
		return 0
	}
	return st.ModTime().UnixNano()
}

// LadderStale reports whether seasonId's ladder was built from another deck
// table than the one beside the save now (or none was recorded and a table
// exists).
func LadderStale(seasonId int32) bool {
	if dataDir == "" {
		return false
	}
	var a appliedTable
	if b, err := os.ReadFile(filepath.Join(dataDir, appliedFile)); err == nil {
		_ = json.Unmarshal(b, &a)
	}
	now := tableStamp()
	if a.SeasonId != seasonId {
		return now != 0
	}
	return a.TableAt != now
}

// MarkLadderBuilt records that seasonId's ladder uses the table beside the
// save now.
func MarkLadderBuilt(seasonId int32) {
	if dataDir == "" {
		return
	}
	b, _ := json.Marshal(appliedTable{SeasonId: seasonId, TableAt: tableStamp()})
	_ = os.WriteFile(filepath.Join(dataDir, appliedFile), b, 0o644)
}
