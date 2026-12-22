-- +goose Up
-- Bot IDs are allocated in ladder order. Move only intact, open ladders
-- with the old four plateaus. Keep battle deltas, decks, matches and IDs.
-- The endpoints match lowerLadderPoints in internal/pvp/ladder.go.
WITH ranked AS MATERIALIZED (
    SELECT b.bot_id, b.season_id, b.pvp_point,
           row_number() OVER (PARTITION BY b.season_id ORDER BY b.bot_id) AS pos
      FROM pvp_bots b LEFT JOIN pvp_seasons s ON s.season_id = b.season_id
     WHERE b.season_id > 0 AND coalesce(s.closed_at, 0) = 0
), original AS MATERIALIZED (
    SELECT *, CASE WHEN pos <= 2000 THEN 36000
                   WHEN pos <= 2800 THEN 29000
                   WHEN pos <= 3500 THEN 22000 ELSE 18000 END AS base
      FROM ranked WHERE pos > 950
), legacy AS (
    SELECT season_id FROM original GROUP BY season_id
    HAVING count(*) = 3050 AND sum(pvp_point = base) > 1525
)
UPDATE pvp_bots AS b SET pvp_point = max(0, r.pvp_point - r.base +
    CASE WHEN r.pos <= 2000 THEN 36156 - (r.pos - 950) * 7156 / 1050
         WHEN r.pos <= 2800 THEN 29000 - (r.pos - 2000) * 7000 / 800
         WHEN r.pos <= 3500 THEN 22000 - (r.pos - 2800) * 4000 / 700
         ELSE 18000 - (r.pos - 3500) * 1500 / 500 END)
FROM original r JOIN legacy l ON l.season_id = r.season_id WHERE b.bot_id = r.bot_id;

-- +goose Down
-- Scores can change after the upgrade. Preserve live standings.
SELECT 1;
