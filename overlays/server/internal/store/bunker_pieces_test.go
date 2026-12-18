package store

import (
	"testing"

	"lunar-tear/server/internal/model"
)

func TestTenPiecesMakeTheirItem(t *testing.T) {
	u := SeedUserState(1, "pieces", 0, model.DefaultPlatform)
	GrantPossession(u, model.PossessionTypeMaterial, 501002, 9) // Piece: Black Pearl
	if u.Materials[501002] != 9 || u.Materials[312003] != 0 {
		t.Fatalf("9 pieces: %d pieces, %d Black Pearls", u.Materials[501002], u.Materials[312003])
	}
	GrantPossession(u, model.PossessionTypeMaterial, 501002, 4)
	if u.Materials[501002] != 3 || u.Materials[312003] != 1 {
		t.Fatalf("13 pieces: %d pieces, %d Black Pearls; want 3 and 1", u.Materials[501002], u.Materials[312003])
	}
	GrantPossession(u, model.PossessionTypeMaterial, 501001, 20) // Piece: Zenith's Brilliance
	if _, left := u.Materials[501001]; left || u.Materials[322002] != 2 {
		t.Fatalf("20 Zenith pieces: %v left, %d Zenith's Brilliance; want none and 2", u.Materials[501001], u.Materials[322002])
	}
	GrantPossession(u, model.PossessionTypeMaterial, 100001, 15) // not a piece
	if u.Materials[100001] != 15 {
		t.Fatalf("another material changed: %d", u.Materials[100001])
	}
	u.Materials[501005] = 27 // an older save's pieces
	CombineAllPieces(u)
	if u.Materials[501005] != 7 || u.Materials[325003] != 2 {
		t.Fatalf("saved 27 Water Adamant pieces: %d left, %d whole", u.Materials[501005], u.Materials[325003])
	}
}
