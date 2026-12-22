-- +goose Up
-- Earlier Bunker seasons started at zero. Cover those grades without
-- guessing which players started at zero or changing anyone's earned AP.
-- The preceding migration spread the last 500 bots over 18,000..16,500.
-- Sort this band by Force and carry each bot's battle deltas with it.
WITH ranked AS MATERIALIZED (
    SELECT b.bot_id, b.season_id, b.pvp_point, b.deck_power,
           row_number() OVER (PARTITION BY b.season_id ORDER BY b.bot_id) AS pos
      FROM pvp_bots b LEFT JOIN pvp_seasons s ON s.season_id = b.season_id
     WHERE b.season_id > 0 AND coalesce(s.closed_at, 0) = 0
), tail AS MATERIALIZED (
    SELECT *, 18000 - (pos - 3500) * 3 AS base,
           row_number() OVER (PARTITION BY season_id ORDER BY deck_power DESC, bot_id) AS place
      FROM ranked WHERE pos > 3500
), legacy AS (
    SELECT season_id FROM tail GROUP BY season_id
    HAVING count(*) = 500 AND sum(pvp_point = base) > 250
)
UPDATE pvp_bots AS b SET pvp_point = max(0, t.pvp_point - t.base + (500 - t.place) * 36)
FROM tail t JOIN legacy l ON l.season_id = t.season_id WHERE b.bot_id = t.bot_id;

-- GetMatchingList fills vacant slots for free. Retain human opponents,
-- nearby bots and any active battle.
DELETE FROM pvp_matchings AS m WHERE EXISTS (
    SELECT 1 FROM pvp_bots b JOIN pvp_seasons s ON s.season_id = b.season_id
    JOIN pvp_season_entries e ON e.season_id = s.season_id AND e.user_id = m.user_id
    WHERE b.bot_id = m.bot_id AND s.closed_at = 0 AND e.pvp_point < 16500
      AND abs(b.pvp_point - e.pvp_point) >= 1600
      AND NOT EXISTS (SELECT 1 FROM pvp_battles f WHERE f.attacker_user_id = m.user_id
                      AND f.defender_bot_id = b.bot_id AND f.state = 0)
);

CREATE INDEX IF NOT EXISTS idx_bunker_pvp_attacker_bot ON bunker_pvp_bot_attacks(bot_id);

-- +goose Down
DROP INDEX IF EXISTS idx_bunker_pvp_attacker_bot;
