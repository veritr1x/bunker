package missions

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"testing"
)

// Keep revisions compatible with saves made using the original JSON digest.
func TestRuleComparisonPreservesSavedRevisions(t *testing.T) {
	digest := func(r Rule) string {
		r.MissionId = 0
		r.Condition = ruleCondition{}
		b, err := json.Marshal(r)
		if err != nil {
			t.Fatal(err)
		}
		sum := sha256.Sum256(b)
		return hex.EncodeToString(sum[:])
	}
	check := func(a, b Rule) {
		t.Helper()
		wantA, wantB := digest(a), digest(b)
		if sameRule(a, b) != (wantA == wantB) || ruleRevision(a) != wantA || ruleRevision(b) != wantB {
			t.Fatalf("incompatible comparison for %+v and %+v", a, b)
		}
	}
	var base []Rule
	if err := json.Unmarshal(rulesJSON, &base); err != nil {
		t.Fatal(err)
	}
	legacy := make(map[int32]Rule, len(base))
	for _, r := range base {
		legacy[r.MissionId] = r
	}
	for _, data := range [][]byte{rulesJSON, regionalRulesJSON, extraRulesJSON} {
		var rules []Rule
		if err := json.Unmarshal(data, &rules); err != nil {
			t.Fatal(err)
		}
		for _, r := range rules {
			check(legacy[r.MissionId], r)
		}
	}
	check(Rule{MissionId: 1, Condition: ruleCondition{1}, Gachas: []int32{}}, Rule{MissionId: 2})
	check(Rule{Gachas: []int32{2, 1}}, Rule{Gachas: []int32{1, 2}})
	check(Rule{Costumes: []int32{}}, Rule{})
	check(Rule{Quest: &QuestFilter{}}, Rule{})
	check(Rule{Quest: &QuestFilter{Quests: []int32{}}}, Rule{Quest: &QuestFilter{}})
}
