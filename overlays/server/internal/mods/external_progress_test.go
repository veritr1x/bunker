package mods

import (
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestExternalProgress(t *testing.T) {
	dir := t.TempDir()
	currentPath := filepath.Join(dir, "external-current")
	read := func(path string) string {
		t.Helper()
		b, err := os.ReadFile(path)
		if err != nil {
			t.Fatal(err)
		}
		return string(b)
	}
	SetPath(filepath.Join(dir, "mods.json"))
	t.Cleanup(func() { SetPath("") })
	ExternalStory(7, 53, StoryStart, 101)
	if _, err := os.Stat(currentPath); !os.IsNotExist(err) {
		t.Fatal("recorded events for a player without campaigns")
	}
	if err := os.WriteFile(filepath.Join(dir, "external-quests.conf"), []byte("on"), 0600); err != nil {
		t.Fatal(err)
	}
	ExternalStory(7, 53, 0, 0)
	if read(currentPath) != "7-53" {
		t.Fatal("missing sign-in")
	}
	for _, e := range []int{StoryStart, StoryResult(false, false), StoryResult(false, true), StoryResult(true, false)} {
		ExternalStory(7, 53, e, 101)
	}
	path := filepath.Join(dir, "external-7-53.events")
	before := read(path)
	lines := strings.Split(strings.TrimSpace(before), "\n")
	if len(lines) != 4 {
		t.Fatal(lines)
	}
	for i, line := range lines {
		if !strings.HasSuffix(line, fmt.Sprintf(" %d 101", i+1)) {
			t.Fatal(line)
		}
	}
	ExternalStory(7, 54, StoryStart, 102)
	if read(currentPath) != "7-54" || read(path) != before {
		t.Fatal("a new player with a reused ID changed an old save")
	}
	ExternalStory(7, 53, StoryVictory, 0)
	if read(currentPath) != "7-54" {
		t.Fatal("invalid event")
	}
	// A single bounded write exercises overflow without 512 disk flushes.
	if err := os.WriteFile(path, []byte(strings.Repeat("1 1 101\n", 511)+"52 2 101\n"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := writeStory(dir, 7, 53, StoryVictory, 103, 10); err != nil {
		t.Fatal(err)
	}
	if data := read(path); strings.Count(data, "\n") != 512 || !strings.HasSuffix(data, "53 2 103\n") {
		t.Fatal("journal is unbounded or repeats a sequence")
	}
}
