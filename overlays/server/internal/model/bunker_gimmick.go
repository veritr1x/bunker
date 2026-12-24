package model

// IsLostItems says whether a gimmick is a pile of lost items, which fills up
// again after each pickup. It needs no game data: a gimmick's id is the number
// of its type followed by seven digits.
func IsLostItems(gimmickId int32) bool {
	switch GimmickType(gimmickId / 10_000_000) {
	case GimmickTypeCageIntervalDropItem, GimmickTypeMapOnlyCageIntervalDrop:
		return true
	}
	return false
}
