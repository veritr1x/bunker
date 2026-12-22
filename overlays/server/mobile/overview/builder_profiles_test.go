package overview

import (
	"encoding/json"
	"testing"
)

func TestEveryBuilderProfileHasASelection(t *testing.T) {
	for digest := range builderProfiles {
		var preset struct{ Choices, Server map[string]json.RawMessage }
		if err := json.Unmarshal([]byte(builderSelections[digest]), &preset); err != nil ||
			len(preset.Choices["summons"]) == 0 || len(preset.Server["summons"]) == 0 {
			t.Errorf("incomplete initial content selection for master %s", digest)
		}
	}
}
