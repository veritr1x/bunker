package overview

import (
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"maps"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"

	"lunar-tear/server/internal/bunkertext"
	"lunar-tear/server/internal/masterdata/memorydb"
)

// Exercise the first Overview render before Pod Programs has created any files.
func TestBuilderOverview(t *testing.T) {
	if os.Getenv("REINCOMP_TEST_OVERVIEW") == "" {
		t.Skip("requires the two local masters and the server catalogue")
	}
	root := t.TempDir()
	master := masterFile(root)
	active := filepath.Join(root, "patcher", "active.json")
	choice := filepath.Join(root, "content.json")
	stamp := filepath.Join(root, "data.updated")
	register := func() {
		t.Helper()
		if err := RegisterBuilder(root, root, root, "test"); err != nil {
			t.Fatal(err)
		}
	}
	absent := func(paths ...string) {
		t.Helper()
		for _, path := range paths {
			if _, err := os.Stat(path); !os.IsNotExist(err) {
				t.Fatalf("unexpected write to %s", path)
			}
		}
	}
	install := func(env string) []byte {
		t.Helper()
		data, err := os.ReadFile(os.Getenv(env))
		if err != nil {
			t.Fatal(err)
		}
		write(t, master, string(data))
		return data
	}
	check := func(want string) content {
		t.Helper()
		html, err := Guest().Render(root, root, root)
		if err != nil {
			t.Fatal(err)
		}
		_, tail, _ := strings.Cut(html, `id="model">`)
		raw, _, _ := strings.Cut(tail, "</script>")
		var page pageData
		if err := json.Unmarshal([]byte(raw), &page); err != nil {
			t.Fatal(err)
		}
		if got := page.Player.Content.Mode; got != want {
			t.Fatalf("Overview mode = %q, want %q", got, want)
		}
		if want == "all" && page.Text["every"] != "Everything open" {
			t.Fatalf("unexpected Overview label %q", page.Text["every"])
		}
		return page.Player.Content
	}

	install("REINCOMP_TEST_ORIGINAL")
	check("setup")
	register()
	absent(active, choice, stamp)
	built := install("BUNKER_TEST_MASTER")
	data := os.Getenv("REINCOMP_TEST_OVERVIEW")
	if data == "" {
		t.Fatal("missing Overview fixture")
	}
	cat := installed(root, "")
	items, selected, fallback := cat.contentCount(data, data, patch{Label: "Full"})
	if len(selected) == 0 || items.Done != items.Total || items.Total <= len(selected) {
		t.Fatalf("missing manual preset counts: %+v, %d summons", items, len(selected))
	}
	var listed struct{ Japanese []struct{ ID, Home int } }
	rawList, err := os.ReadFile(filepath.Join(data, "summon-list.json"))
	if err != nil || json.Unmarshal(rawList, &listed) != nil {
		t.Fatal("missing regional summon list")
	}
	if len(listed.Japanese) > 0 {
		var keys []int
		for _, offer := range listed.Japanese {
			key := offer.Home
			if key == 0 {
				key = 100000000 + offer.ID
			}
			if selected[key] {
				t.Fatalf("optional summon %d counted by default", key)
			}
			keys = append(keys, key)
		}
		var picked patch
		ids, _ := json.Marshal(keys)
		if err := json.Unmarshal([]byte(`{"label":"custom","choices":{"summons":{"mode":"choose","ids":`+string(ids)+`}}}`), &picked); err != nil {
			t.Fatal(err)
		}
		_, chosen, _ := cat.contentCount(data, data, picked)
		for _, key := range keys {
			if !chosen[key] {
				t.Fatalf("explicitly selected summon %d missing", key)
			}
		}
	}
	// Supplementary entries contribute to the count but have no home row.
	var homes []int
	for id := range selected {
		if id < 100000000 {
			homes = append(homes, id)
		}
	}
	slices.Sort(homes)
	raw, err := json.Marshal(map[string]any{
		"homes": homes, "summons": len(selected), "events": items.Total - len(selected), "fallback": fallback,
	})
	if err != nil {
		t.Fatal(err)
	}
	write(t, filepath.Join(data, "profile.json"), string(raw))
	if os.Getenv("REINCOMP_WRITE_DEFAULTS") == "1" {
		return
	}

	// Matching totals can still hide a different home banner or fallback
	// when the first launch precedes catalog extraction.
	profile := builderProfiles[memorydb.TableDigest(master)]
	if !slices.Equal(slices.Sorted(maps.Keys(profile.homes)), homes) || profile.fallback != fallback {
		t.Fatalf("first-launch homes or fallback differ from the server catalog for %s", master)
	}
	first := check("all")
	if first.Items != items || first.Summons != len(selected) {
		t.Fatalf("fresh Overview %+v, want %+v and %d summons", first, items, len(selected))
	}
	absent(active, choice, stamp, filepath.Join(root, "patcher", "config.json"), filepath.Join(root, "summon-list.json"))
	valid := fmt.Sprintf(`{"sha256":"%x",`, sha256.Sum256(built))
	write(t, filepath.Join(data, "patcher", "active.json"), valid+`"label":"custom","choices":{"summons":{"mode":"all"},"record":{"mode":"all"},"variation":{"mode":"all"},"bonus":{"mode":"all"}}}`)
	const now = 1900000000000
	texts := bunkertext.For("")
	fresh, _ := cat.schedule(root, root, root, now, texts)
	manual, _ := cat.schedule(data, root, data, now, texts)
	if fresh.bannerAsset == "" || fresh != manual {
		t.Fatalf("fresh and manual cards differ: %+v vs %+v", fresh, manual)
	}
	// The phone can start the game before the editor, or in the other order.
	// Both catalogues can arrive after the preset is recorded.
	write(t, choice, `{"summons":{"mode":"none"}}`)
	register()
	absent(active, stamp)
	if err := os.Remove(choice); err != nil {
		t.Fatal(err)
	}
	register()
	register()
	raw, err = os.ReadFile(active)
	var saved patch
	if err != nil || json.Unmarshal(raw, &saved) != nil || !saved.matches(root) || saved.Label != "custom" || saved.mode() != "all" {
		t.Fatalf("incorrect saved preset: %s (%v)", raw, err)
	}
	raw, err = os.ReadFile(choice)
	var server struct{ Summons struct{ Mode string } }
	if err != nil || json.Unmarshal(raw, &server) != nil || server.Summons.Mode != "all" {
		t.Fatalf("incorrect server selection: %s (%v)", raw, err)
	}
	if version, err := os.ReadFile(stamp); err != nil || string(version) != "test" {
		t.Fatalf("missing initial version: %s (%v)", version, err)
	}
	if early, _ := cat.schedule(root, root, root, now, texts); early != manual {
		t.Fatalf("registered card differs before opening Content: %+v vs %+v", early, manual)
	}
	if early, _ := cat.schedule(root, root, data, now, texts); early != manual {
		t.Fatalf("manual card differs before server start: %+v vs %+v", early, manual)
	}
	for _, path := range []string{choice, stamp} {
		if err := os.Remove(path); err != nil {
			t.Fatal(err)
		}
	}
	write(t, active, `{"label":"Full","sha256":"stale"}`)
	register()
	absent(choice, stamp)
	check("setup")
	write(t, active, valid+`"label":"Imported master data"}`)
	check("setup")
	write(t, active, valid+`"label":"custom","choices":{"summons":{"mode":"none"}}}`)
	check("custom")
	write(t, active, valid+`"label":"Full"}`)
	check("all")
	if err := os.Remove(active); err != nil {
		t.Fatal(err)
	}
	write(t, filepath.Join(root, "calendar.json"), `{"loopStart":1900000000000,"loop":2,"jumpMillis":1209600000,"speed":1}`)
	register()
	absent(active, choice, stamp)
	check("calendar")
}
