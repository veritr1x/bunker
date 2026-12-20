package store

import "testing"

// A Fate Board joined by an imported account must show as a change to the
// save, or the mark would come back at the next start.
func TestImportedLabyrinthsCloneAndCompare(t *testing.T) {
	before := ExtState{ImportedLabyrinths: map[int32]bool{801: true, 802: true}}
	after := before.Clone()
	delete(after.ImportedLabyrinths, 802)
	if !before.ImportedLabyrinths[802] {
		t.Fatal("the clone shares the original's map")
	}
	if before.Equal(after) {
		t.Fatal("a joined labyrinth does not count as a change")
	}
}
