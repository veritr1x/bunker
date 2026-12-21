package store

import (
	"slices"

	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/model"
)

// Pieces ("Piece: Black Pearl", "Collect 10 pieces to use as one item"): the
// live game turned every ten pieces into the whole item as they arrived. An
// official account's dump holds 4 and 6 pieces beside its whole items, never
// ten or more. The pieces sell for a tenth of their item, a check on the pairs.
const piecesPerItem int32 = 10

// pieceWholes maps each piece (m_material 501001-501008) to its whole item.
var pieceWholes = map[int32]int32{
	501001: 322002, // Zenith's Brilliance
	501002: 312003, // Black Pearl
	501003: 325001, // Adamant
	501004: 325002, // Fire Adamant
	501005: 325003, // Water Adamant
	501006: 325004, // Wind Adamant
	501007: 325005, // Light Adamant
	501008: 325006, // Dark Adamant
}

// PieceWhole is the whole item a piece material makes, if id is a piece.
func PieceWhole(id int32) (int32, bool) {
	whole, ok := pieceWholes[id]
	return whole, ok
}

// combinePieces turns every ten of a piece the player holds into one whole
// item, and records it as the live game did, one row per piece
// (IUserPossessionAutoConvert): a changed row is how the game learns to show
// its "converted into the following" dialog.
func combinePieces(user *UserState, pieceId int32) {
	if made := combine(user, pieceId); made > 0 {
		recordAutoConvert(user, pieceId, made, gametime.NowMillis())
	}
}

func recordAutoConvert(user *UserState, pieceId, made int32, now int64) {
	row := AutoConvertState{
		PossessionType: int32(model.PossessionTypeMaterial), PossessionId: pieceId, FromCount: made * piecesPerItem,
		ToPossessionType: int32(model.PossessionTypeMaterial), ToPossessionId: pieceWholes[pieceId], ToCount: made,
		ConvertDatetime: now, LatestVersion: now,
	}
	// A new slice, so the save before the request keeps its rows.
	rows := slices.DeleteFunc(slices.Clone(user.Ext.AutoConverts), func(c AutoConvertState) bool {
		return c.PossessionType == row.PossessionType && c.PossessionId == pieceId
	})
	user.Ext.AutoConverts = append(rows, row)
}

// combine makes the whole items and returns how many.
func combine(user *UserState, pieceId int32) int32 {
	whole, ok := pieceWholes[pieceId]
	if !ok {
		return 0
	}
	have := user.Materials[pieceId]
	if have < piecesPerItem {
		return 0
	}
	user.Materials[whole] += have / piecesPerItem
	if rest := have % piecesPerItem; rest > 0 {
		user.Materials[pieceId] = rest
	} else {
		delete(user.Materials, pieceId)
	}
	return have / piecesPerItem
}

// CombineAllPieces combines every piece the player holds ten or more of (a
// save from before pieces combined), without a dialog.
func CombineAllPieces(user *UserState) {
	for piece := range pieceWholes {
		combine(user, piece)
	}
}
