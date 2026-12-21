-- Bunker: the Arena's bots attack each player's defence deck between visits
-- (service/bunker_arena_defense.go). pvp_battles needs a player attacker, so
-- these are kept apart.
-- +goose Up
CREATE TABLE bunker_pvp_bot_attacks (
    attack_id             INTEGER PRIMARY KEY AUTOINCREMENT,
    season_id             INTEGER NOT NULL,
    defender_user_id      INTEGER NOT NULL REFERENCES users(user_id),
    bot_id                INTEGER NOT NULL,
    finished_at           INTEGER NOT NULL,
    is_attacker_victory   INTEGER NOT NULL,
    attacker_point        INTEGER NOT NULL,
    attacker_rank         INTEGER NOT NULL,
    defender_before_point INTEGER NOT NULL,
    defender_after_point  INTEGER NOT NULL,
    attacker_deck_power   INTEGER NOT NULL,
    attacker_costume_ids  TEXT    NOT NULL
);
CREATE INDEX idx_bunker_pvp_bot_attacks ON bunker_pvp_bot_attacks (defender_user_id, season_id, finished_at DESC);

-- +goose Down
DROP TABLE IF EXISTS bunker_pvp_bot_attacks;
