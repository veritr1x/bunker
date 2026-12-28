package questflow

import "lunar-tear/server/internal/store"

// Plain Lunar Tear has no Bunker replay result or extra battle statistics.
func resetStoryExtras(*store.UserState) {}
