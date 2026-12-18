package service

import (
	"log"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/bunkercache"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/utils"
)

// A Lost Items pile (gimmick types 2 and 8) fills over time: m_gimmick_interval
// gives each pile its first count, the most it holds and the minutes each
// further item takes. One tap takes the whole pile, so it pays a draw for each
// item in it, not one.

var gimmickIntervals = bunkercache.Value(func() map[int32]masterdata.EntityMGimmickInterval {
	out := map[int32]masterdata.EntityMGimmickInterval{}
	rows, err := utils.ReadTable[masterdata.EntityMGimmickInterval]("m_gimmick_interval")
	if err != nil {
		log.Printf("[GimmickService] m_gimmick_interval: %v", err)
		return out
	}
	for _, r := range rows {
		out[r.GimmickId] = r
	}
	return out
})

// lostItemPile is how many items the pile of gimmick holds at nowMillis: its
// first count before the first tap, then one for each interval since the last
// tap, at most its maximum. At least one: the game shows no empty pile to tap.
func lostItemPile(interval masterdata.EntityMGimmickInterval, ok bool, before store.GimmickOrnamentProgressState, tapped bool, nowMillis int64) int32 {
	if !ok {
		return 1
	}
	count := interval.InitialValue
	if tapped && before.BaseDatetime > 0 {
		count = 0
		if step := int64(interval.IntervalValue) * 60_000; step > 0 && nowMillis > before.BaseDatetime {
			count = int32(min((nowMillis-before.BaseDatetime)/step, int64(interval.MaxValue)))
		}
	}
	if interval.MaxValue > 0 {
		count = min(count, interval.MaxValue)
	}
	return max(count, 1)
}

// lostItemDraws makes and grants a pile's draws (lostItemDrop each), the same
// item added up into one reward.
func lostItemDraws(user *store.UserState, granter *store.PossessionGranter, gimmickType model.GimmickType, draws int32, nowMillis int64) []*pb.GimmickReward {
	type key struct {
		t  model.PossessionType
		id int32
	}
	totals := map[key]int32{}
	var order []key
	for range max(draws, 1) {
		t, id, n := lostItemDrop(gimmickType)
		k := key{t, id}
		if _, seen := totals[k]; !seen {
			order = append(order, k)
		}
		totals[k] += n
	}
	out := make([]*pb.GimmickReward, 0, len(order))
	for _, k := range order {
		granter.GrantFull(user, k.t, k.id, totals[k], nowMillis)
		out = append(out, &pb.GimmickReward{PossessionType: int32(k.t), PossessionId: k.id, Count: totals[k]})
	}
	return out
}
