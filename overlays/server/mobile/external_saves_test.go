package mobile

import (
	"bytes"
	"encoding/binary"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"lunar-tear/server/internal/database"
)

const checkpointFile = "external-1-25-old-quest-1.progress"
const journalFile = "external-1-25.events"

func testProgress(id string, version uint32, cursor int64) []byte {
	// RCQ2 with empty root, screen, world, variable list and actor list.
	data := make([]byte, 56+len(id))
	copy(data, "RCQ2")
	binary.LittleEndian.PutUint32(data[4:], uint32(len(id)))
	copy(data[8:], id)
	binary.LittleEndian.PutUint32(data[8+len(id):], version)
	binary.LittleEndian.PutUint64(data[12+len(id):], uint64(cursor))
	binary.LittleEndian.PutUint32(data[len(data)-4:], checksum(data))
	return data
}

func storyPut(t *testing.T, folder, name string, data []byte) {
	t.Helper()
	if e := os.WriteFile(filepath.Join(folder, name), data, 0600); e != nil {
		t.Fatal(e)
	}
}
func storyGet(t *testing.T, folder, name string) []byte {
	t.Helper()
	data, e := os.ReadFile(filepath.Join(folder, name))
	if e != nil {
		t.Fatal(e)
	}
	return data
}

func storyFolders(t *testing.T) (string, string, string) {
	t.Helper()
	Stop()
	root := t.TempDir()
	local, other := filepath.Join(root, "local"), filepath.Join(root, "other")
	newSaves(t, local, "this-device", 1)
	newSaves(t, other, "other-device", 2)
	db, e := database.Open(filepath.Join(other, "game.db"))
	if e != nil {
		t.Fatal(e)
	}
	defer db.Close()
	if _, e = db.Exec("UPDATE users SET register_datetime=25"); e != nil {
		t.Fatal(e)
	}
	database.Checkpoint(db)
	return local, other, filepath.Join(root, "backup.zip")
}

func TestExternalStoryBackup(t *testing.T) {
	local, other, archive := storyFolders(t)
	conf := []string{"external-gameplay.json", "external-player.conf", "external-tactics.conf", "external-techniques.conf", "external-quests.conf"}
	for _, name := range conf {
		storyPut(t, local, name, []byte("local"))
		storyPut(t, other, name, []byte("foreign"))
	}
	for _, name := range []string{"external-current", "untrusted.so", "external-1-20-old-quest-1.progress"} {
		storyPut(t, other, name, testProgress("old-quest", 1, 5))
	}
	good := testProgress("old-quest", 1, 6)
	storyPut(t, other, checkpointFile+".bak", good)
	storyPut(t, other, journalFile, []byte("5 1 9\n6 2 9\n7 1 928201\n8 2 928201\n9 1 10\n"))
	for _, state := range []string{"missing", "corrupt", "current"} {
		if state == "corrupt" {
			storyPut(t, other, checkpointFile, []byte("incomplete"))
		}
		if state == "current" {
			good = testProgress("old-quest", 1, 7)
			storyPut(t, other, checkpointFile, good)
		}
		if e := PrepareBackup(other); e != "" {
			t.Fatal(e)
		}
		files, e := readStoryBundle(bytes.NewReader(storyGet(t, other, storyArchive)))
		if e != nil || len(files) != 2 || !bytes.Equal(files[checkpointFile], good) {
			t.Fatalf("%s checkpoint %v", state, e)
		}
	}
	zipSaves(t, other, archive, append([]string{"game.db", "auth.db", "auth.key", storyArchive, "external-current", "untrusted.so"}, conf...)...)
	if e := ImportSaves(local, archive); e != "" {
		t.Fatal(e)
	}
	if got := player(t, local); got != "this-device/2" {
		t.Fatal(got)
	}
	if !bytes.Equal(storyGet(t, local, checkpointFile), good) || string(storyGet(t, local, journalFile)) != "8 2 928201\n" {
		t.Fatal("lost progress or replayed events")
	}
	for _, name := range conf {
		if string(storyGet(t, local, name)) != "local" {
			t.Fatal(name)
		}
	}
	for _, name := range []string{storyArchive, "external-current", "untrusted.so", "external-1-20-old-quest-1.progress"} {
		if _, e := os.Stat(filepath.Join(local, name)); !os.IsNotExist(e) {
			t.Fatal(name)
		}
	}
	for _, suffix := range []string{"", ".bak"} {
		if e := os.Remove(filepath.Join(other, checkpointFile+suffix)); e != nil {
			t.Fatal(e)
		}
	}
	if e := PrepareBackup(other); e != "" {
		t.Fatal(e)
	}
	if _, e := os.Stat(filepath.Join(other, storyArchive)); !os.IsNotExist(e) {
		t.Fatal("carried stale archive")
	}
}

func TestExternalStoryTransferClock(t *testing.T) {
	local, other, archive := storyFolders(t)
	future := time.Now().Add(time.Hour).UnixNano()
	otherFile := "external-1-25-new-quest-3.progress"
	storyPut(t, other, checkpointFile, testProgress("old-quest", 1, future))
	storyPut(t, other, otherFile, testProgress("new-quest", 3, future+2))
	storyPut(t, other, journalFile, []byte(fmt.Sprintf("%d 1 3\n%d 2 3\n%d 1 4\n%d 4 4\n", future+1, future+2, future+3, future+4)))
	if e := PrepareBackup(other); e != "" {
		t.Fatal(e)
	}
	zipSaves(t, other, archive, "game.db", storyArchive)
	if e := ImportSaves(local, archive); e != "" {
		t.Fatal(e)
	}
	for file, n := range map[string]int{checkpointFile: 4, otherFile: 2} {
		cursor, ok := checkpointCursor(checkpointName.FindStringSubmatch(file), storyGet(t, local, file))
		events, e := pendingEvents(storyGet(t, local, journalFile), cursor)
		if !ok || e != nil || len(events) != n || events[n-1].serial >= time.Now().UnixNano() {
			t.Fatalf("transfer %s cursor %d %v", file, cursor, events)
		}
	}
}

func TestExternalStoryMalformed(t *testing.T) {
	local, other, archive := storyFolders(t)
	original := testProgress("old-quest", 1, 1)
	broken := bytes.Clone(original)
	broken[len(broken)-1] ^= 1
	storyPut(t, local, checkpointFile, original)
	for title, invalid := range map[string]map[string][]byte{
		"traversal":          {"../" + checkpointFile: original},
		"identity":           {"external-current": []byte("1-25")},
		"config":             {"external-player.conf": original},
		"credential":         {"auth.key": original},
		"another player":     {"external-1-99-old-quest-1.progress": original},
		"different pack":     {checkpointFile: testProgress("new-story", 1, 0)},
		"different revision": {checkpointFile: testProgress("old-quest", 2, 0)},
		"checksum":           {checkpointFile: broken},
		"negative cursor":    {checkpointFile: testProgress("old-quest", 1, -1)},
		"orphan events":      {journalFile: []byte("8 2 4\n")},
		"unfinished":         {checkpointFile: original, journalFile: []byte("2 1 4\n")},
		"invalid event":      {checkpointFile: original, journalFile: []byte("2 5 4\n")},
		"replayed":           {checkpointFile: original, journalFile: []byte("1 2 4\n")},
		"reordered":          {checkpointFile: original, journalFile: []byte("4 1 4\n2 2 4\n")},
	} {
		t.Run(title, func(t *testing.T) {
			data, e := json.Marshal(storyBundle{1, invalid})
			if e != nil {
				t.Fatal(e)
			}
			storyPut(t, other, storyArchive, data)
			zipSaves(t, other, archive, "game.db", storyArchive)
			if e := ImportSaves(local, archive); !strings.Contains(e, "external story") {
				t.Fatalf("error %q", e)
			}
			if player(t, local) != "this-device/1" || !bytes.Equal(storyGet(t, local, checkpointFile), original) {
				t.Fatal("replaced original save")
			}
		})
	}
}

func TestExternalStoryBundleLimits(t *testing.T) {
	good := "\"" + checkpointFile + "\":\"YQ==\""
	for _, invalid := range []string{
		"null", "{}", "{\"Version\":1,\"Files\":{}}",
		"{\"Version\":2,\"Files\":{" + good + "}}",
		"{\"Version\":1,\"Files\":{" + good + "}}{}",
		"{\"Version\":1,\"Version\":1,\"Files\":{" + good + "}}",
		"{\"Version\":1,\"Code\":null,\"Files\":{" + good + "}}",
		"{\"Version\":1,\"Files\":{" + good + "," + good + "}}",
	} {
		if _, err := readStoryBundle(strings.NewReader(invalid)); err == nil {
			t.Fatal("accepted malformed checkpoint document")
		}
	}
	var rows []string
	for i := 1; i <= 4097; i++ {
		rows = append(rows, fmt.Sprintf("\"external-1-25-test-%d.progress\":\"YQ==\"", i))
	}
	if _, err := readStoryBundle(strings.NewReader("{\"Version\":1,\"Files\":{" + strings.Join(rows, ",") + "}}")); err == nil {
		t.Fatal("too many files")
	}
}
