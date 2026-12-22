package lunarbase

// Pod Programs › Deck Builder.
//
// Fully raised pieces are built by the server's own actions (the grants,
// upgrade_all_*, exalt_characters, release_panels, fill_karma_slots and the
// memoir grants Upgrade Manager uses) on a staging save, never on the
// player's: NewStage makes that save. Deck Builder reads the result to show
// exact Force, and copies only what the player picks into their save.

import (
	"context"
	"errors"
	"fmt"
	pb "lunar-tear/server/gen/proto"
	"os"
	"path/filepath"
	"time"

	"lunar-tear/server/internal/database"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/pvp"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/store/sqlite"
	"lunar-tear/server/migrations"
)

// readData is what a read action found, sent back in the reply's "data"
// (patches/lunar-base-zzz-deckbuilder.patch).
var readData any

func takeReadData() any {
	d := readData
	readData = nil
	return d
}

// runArenaMatching: "arena_matching" answers with the player's current
// matching list (upstream's pvp_matchings), reading the save only: each
// opponent's preview and the actual battle loadout, left to right.
func runArenaMatching(req *request) (int, error) {
	cats, err := arenaCatalogs(req, "arena_matching")
	if err != nil {
		return 0, err
	}
	db, st, err := openDB(req.DBPath)
	if err != nil {
		return 0, err
	}
	defer db.Close()
	slots, err := st.PvpMatching(req.UserID)
	if err != nil {
		return 0, err
	}
	oc := pvp.OpponentCatalogs{
		Opponent: cats.PvpOpponent, Costume: cats.Costume, CostumeBonus: cats.CostumeBonus,
		CharacterBoard: cats.CharacterBoard, Weapon: cats.Weapon, Parts: cats.Parts,
		Companion: cats.Companion, DeckPower: cats.DeckPower,
	}
	ops := []arenaOpponent{}
	for _, slot := range slots {
		var op arenaOpponent
		var deck []*pb.PvpDeckCharacter
		switch {
		case slot.BotId != 0:
			bot, ok, err := st.PvpBot(slot.BotId)
			if err != nil || !ok {
				continue
			}
			encoded, _, err := st.PvpBotDeck(slot.BotId)
			if err != nil {
				return 0, err
			}
			if deck, err = pvp.DecodeDeck(encoded); err != nil {
				return 0, err
			}
			op = arenaOpponent{PlayerId: bot.BotId, Name: bot.Name, Point: bot.PvpPoint}
			if place, ok, _ := st.PvpBotPosition(slot.BotId); ok && pvp.StoryOn() {
				if name, story := pvp.StoryName(place); story {
					op.Name = name
					deck, _ = pvp.StoryDeck(place, deck, oc)
				}
			}
		case slot.OpponentUserId != 0:
			u, err := st.LoadUser(slot.OpponentUserId)
			if err != nil {
				continue
			}
			key, ok := pvp.DefenseDeck(u)
			if !ok {
				continue
			}
			deck = pvp.OpponentDeck(u, key, oc)
			op = arenaOpponent{PlayerId: u.PlayerId, Name: u.Profile.Name}
			if season, ok := pvp.SeasonAt(cats.Pvp.Seasons, giftNow()); ok {
				if entry, found, err := st.PvpEntry(season.PvpSeasonId, u.UserId); err == nil && found {
					op.Point = entry.PvpPoint
				}
			}
		default:
			continue
		}
		for i, c := range deck {
			if i >= 3 {
				break
			}
			op.Costumes[i] = c.GetCostume().GetCostumeId()
			op.Weapons[i] = c.GetMainWeapon().GetWeaponId()
		}
		op.Deck = deck
		ops = append(ops, op)
	}
	readData = ops
	return len(ops), nil
}

// arenaOpponent is one opponent of arena_matching's answer.
type arenaOpponent struct {
	PlayerId int64                  `json:"id"`
	Name     string                 `json:"name"`
	Point    int32                  `json:"points"`
	Costumes [3]int32               `json:"costumes"` // left, middle, right
	Weapons  [3]int32               `json:"weapons"`
	Deck     []*pb.PvpDeckCharacter `json:"deck,omitempty"`
}

// NewStage creates an empty save at path holding only player 1, replacing
// any save already there.
func NewStage(path string) error {
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		return err
	}
	for _, suffix := range []string{"", "-wal", "-shm"} {
		if err := os.Remove(path + suffix); err != nil && !os.IsNotExist(err) {
			return err
		}
	}
	db, err := database.Open(path)
	if err != nil {
		return err
	}
	defer db.Close()
	if err := migrations.Up(context.Background(), db); err != nil {
		return fmt.Errorf("stage schema: %w", err)
	}
	id, err := sqlite.New(db, nil).CreateUser("deckbuilder-stage", model.DefaultPlatform)
	if err != nil {
		return fmt.Errorf("stage player: %w", err)
	}
	if id != 1 {
		return fmt.Errorf("stage player is %d, not 1", id)
	}
	database.Checkpoint(db)
	return nil
}

// rankSpec is one "rank_characters" entry: a character and the rank to raise it to.
type rankSpec struct {
	CharacterID int32 `json:"character_id"`
	Level       int32 `json:"level"`
}

// runRankCharacters: "rank_characters" raises each named character to its rank
// (IUserCharacter.level; the game's top is 10, CharacterLevelBonusAbilityGroup),
// adding the character when the save lacks it. A rank is never lowered.
func runRankCharacters(req *request) (int, error) {
	if len(req.Ranks) == 0 {
		return 0, errors.New("ranks list is empty")
	}
	db, st, err := openDB(req.DBPath)
	if err != nil {
		return 0, err
	}
	defer db.Close()
	now := time.Now().UnixMilli()
	applied := 0
	_, err = st.UpdateUser(req.UserID, func(u *store.UserState) {
		for _, r := range req.Ranks {
			cur, ok := u.Characters[r.CharacterID]
			if r.Level <= 0 || (ok && cur.Level >= r.Level) {
				continue
			}
			cur.CharacterId, cur.Level, cur.LatestVersion = r.CharacterID, r.Level, now
			u.Characters[r.CharacterID] = cur
			applied++
		}
	})
	if err != nil {
		return 0, fmt.Errorf("rank characters: %w", err)
	}
	return applied, nil
}
