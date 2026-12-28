package service

import "lunar-tear/server/internal/model"

// The April 2023 birds share view 103 and some even share a position with
// ordinary birds. Only the gimmick ID identifies which prize to give.
// Both editions use the same schedule and sequence ID for each bird.
var aprilBlueBirds = map[int32]struct {
	sequence int32
	kind     model.PossessionType
	id, qty  int32
}{
	11011963: {196301, model.PossessionTypeConsumableItem, 1002, 1},  // 1-1 road: Premium Summon Ticket
	11011964: {196401, model.PossessionTypeConsumableItem, 2001, 10}, // 1-1 high ledge: Explorer's Ticket
	11014965: {196501, model.PossessionTypeMaterial, 311003, 10},     // 1-4 Advanced Handbook
	11022966: {196601, model.PossessionTypeConsumableItem, 2001, 10}, // 2-4 Explorer's Ticket
	11023967: {196701, model.PossessionTypeMaterial, 312003, 1},      // 2-7 Black Pearl
	11031968: {196801, model.PossessionTypeMaterial, 322002, 1},      // 3-1 Zenith's Brilliance
	11033969: {196901, model.PossessionTypeConsumableItem, 2003, 10}, // 3-7 Skip Ticket
	11041970: {197001, model.PossessionTypeMaterial, 325001, 10},     // 4-1 Adamant
	11041971: {197101, model.PossessionTypeConsumableItem, 2003, 10}, // 4-1 Skip Ticket
	11041972: {197201, model.PossessionTypeMaterial, 314001, 1},      // 4-1 Verse of Truth
}
