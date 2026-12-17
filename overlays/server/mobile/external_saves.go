// Only named campaign checkpoints accompany a save. The destination keeps
// its installed mods, settings and code approvals. A backup cannot select a
// mod, nominate a directory or set the signed-in profile.
package mobile

import (
	"bytes"
	"encoding/base64"
	"encoding/binary"
	"encoding/json"
	"errors"
	"fmt"
	"hash/fnv"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"time"

	"lunar-tear/server/internal/database"
)

const storyArchive = "external-checkpoints.json"
const storyLimit = 32 << 20
const profilePattern = "([1-9][0-9]{0,18}-[0-9]{1,19})"

var checkpointName = regexp.MustCompile("^external-" + profilePattern + "-([a-z][a-z0-9_-]{0,47})-([1-9][0-9]{0,4})[.]progress$")
var journalName = regexp.MustCompile("^external-" + profilePattern + "[.]events$")
var invalidStory = errors.New("invalid external story backup")

type storyBundle struct {
	Version int
	Files   map[string][]byte
}

func checksum(data []byte) uint32 {
	h := fnv.New32a()
	h.Write(data[:len(data)-4])
	return h.Sum32()
}

// Match the checkpoint header in host/mod_progress.h. The player checks
// the rest against the active pack's variables, revision and scenes.
func checkpointCursor(parts []string, data []byte) (int64, bool) {
	if parts == nil || len(data) < 56 || len(data) > 6<<20 ||
		(string(data[:4]) != "RCQ1" && string(data[:4]) != "RCQ2") {
		return 0, false
	}
	name := parts[2]
	version, err := strconv.Atoi(parts[3])
	if err != nil || version > 65535 || len(data) < len(name)+56 ||
		binary.LittleEndian.Uint32(data[4:]) != uint32(len(name)) ||
		string(data[8:8+len(name)]) != name ||
		binary.LittleEndian.Uint32(data[8+len(name):]) != uint32(version) ||
		checksum(data) != binary.LittleEndian.Uint32(data[len(data)-4:]) {
		return 0, false
	}
	cursor := int64(binary.LittleEndian.Uint64(data[12+len(name):]))
	return cursor, cursor >= 0
}

// Save folders can outlive a deleted in-game player. Include only profiles
// present in the database, independent of the UUID chosen on this device.
func storyProfiles(folder string) (map[string]bool, error) {
	db, err := database.Open(filepath.Join(folder, "game.db"))
	if err != nil {
		return nil, err
	}
	defer db.Close()
	rows, err := db.Query("SELECT user_id, register_datetime FROM users")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	profiles := map[string]bool{}
	for rows.Next() {
		var id, registered int64
		if err = rows.Scan(&id, &registered); err != nil {
			return nil, err
		}
		profiles[fmt.Sprintf("%d-%d", id, registered)] = true
	}
	return profiles, rows.Err()
}

type storyEvent struct {
	serial      int64
	code, quest int32
}

func pendingEvents(data []byte, after int64) ([]storyEvent, error) {
	if len(data) > 32768 {
		return nil, invalidStory
	}
	var events []storyEvent
	var prior int64
	if len(data) == 0 {
		return nil, nil
	}
	rows := strings.Split(strings.TrimSpace(string(data)), "\n")
	if len(rows) > 512 {
		return nil, invalidStory
	}
	for _, row := range rows {
		values := strings.Fields(row)
		if len(values) != 3 {
			return nil, invalidStory
		}
		stamp, e1 := strconv.ParseInt(values[0], 10, 64)
		code, e2 := strconv.ParseInt(values[1], 10, 32)
		quest, e3 := strconv.ParseInt(values[2], 10, 32)
		if e1 != nil || e2 != nil || e3 != nil || stamp <= prior || code < 1 || code > 4 || quest < 1 {
			return nil, invalidStory
		}
		prior = stamp
		if stamp > after {
			events = append(events, storyEvent{stamp, int32(code), int32(quest)})
		}
	}
	// Never let a backup activate a quest-scoped battle rule. An unfinished
	// fight needs its own start on the receiving device.
	for len(events) > 0 && events[len(events)-1].code == 1 {
		events = events[:len(events)-1]
	}
	return events, nil
}

func eventBytes(events []storyEvent) []byte {
	var data bytes.Buffer
	for _, e := range events {
		fmt.Fprintf(&data, "%d %d %d\n", e.serial, e.code, e.quest)
	}
	return data.Bytes()
}

type storyCursors map[string]int64

func (m storyCursors) track(profile string, cursor int64) {
	if n, ok := m[profile]; !ok || cursor < n {
		m[profile] = cursor
	}
}

// Android, iOS and the desktop exporter all call PrepareBackup. Assemble a
// single optional member there, with the same limits for all three writers.
func prepareStories(folder string) error {
	files, err := os.ReadDir(folder)
	if os.IsNotExist(err) {
		return nil
	}
	if err != nil {
		return err
	}
	local, err := os.OpenRoot(folder)
	if err != nil {
		return err
	}
	defer local.Close()
	bundle := storyBundle{Version: 1, Files: map[string][]byte{}}
	var profiles map[string]bool
	total := 0
	cursors := storyCursors{}
	add := func(name string, data []byte) error {
		total += len(data)
		if len(bundle.Files) >= 4096 || total > storyLimit {
			return fmt.Errorf("external story checkpoints exceed the backup limit")
		}
		bundle.Files[name] = data
		return nil
	}
	for _, f := range files {
		name := strings.TrimSuffix(f.Name(), ".bak")
		parts := checkpointName.FindStringSubmatch(name)
		if parts == nil || !f.Type().IsRegular() || bundle.Files[name] != nil {
			continue
		}
		if profiles == nil {
			if profiles, err = storyProfiles(folder); err != nil {
				return err
			}
		}
		if !profiles[parts[1]] {
			continue
		}
		for _, suffix := range []string{"", ".bak"} {
			info, e := local.Lstat(name + suffix)
			if os.IsNotExist(e) {
				continue
			}
			if e != nil {
				return e
			}
			if !info.Mode().IsRegular() || info.Size() > 6<<20 {
				continue
			}
			data, e := local.ReadFile(name + suffix)
			if e != nil {
				return e
			}
			cursor, ok := checkpointCursor(parts, data)
			if !ok {
				continue
			}
			if err = add(name, data); err != nil {
				return err
			}
			cursors.track(parts[1], cursor)
			break
		}
	}
	for profile, after := range cursors {
		name := "external-" + profile + ".events"
		info, e := local.Lstat(name)
		if os.IsNotExist(e) {
			continue
		}
		if e != nil {
			return e
		}
		if !info.Mode().IsRegular() || info.Size() > 32768 {
			continue
		}
		data, e := local.ReadFile(name)
		if e != nil {
			return e
		}
		// A damaged journal must not prevent exporting good checkpoints.
		if events, e := pendingEvents(data, after); e == nil && len(events) > 0 {
			if err = add(name, eventBytes(events)); err != nil {
				return err
			}
		}
	}
	path := filepath.Join(folder, storyArchive)
	if len(bundle.Files) == 0 {
		if err = os.Remove(path); os.IsNotExist(err) {
			return nil
		}
		return err
	}
	tmp, err := os.CreateTemp(folder, ".external-copy-*")
	if err != nil {
		return err
	}
	defer os.Remove(tmp.Name())
	err = json.NewEncoder(tmp).Encode(bundle)
	if e := tmp.Close(); err == nil {
		err = e
	}
	if err != nil {
		return err
	}
	return os.Rename(tmp.Name(), path)
}

// Decode one entry at a time. Reject duplicate paths and excessive file
// counts before allocating a map the size of an untrusted input document.
func readStoryBundle(f io.Reader) (map[string][]byte, error) {
	dec := json.NewDecoder(f)
	take := func(want json.Token) bool { got, e := dec.Token(); return e == nil && got == want }
	if !take(json.Delim('{')) {
		return nil, invalidStory
	}
	var version, total int
	var files map[string][]byte
	for dec.More() {
		field, e := dec.Token()
		if e != nil {
			return nil, invalidStory
		}
		switch field {
		case "Version":
			if version != 0 || dec.Decode(&version) != nil || version != 1 {
				return nil, invalidStory
			}
		case "Files":
			if files != nil || !take(json.Delim('{')) {
				return nil, invalidStory
			}
			files = map[string][]byte{}
			for dec.More() {
				key, e := dec.Token()
				name, ok := key.(string)
				if e != nil || !ok || len(name) > 120 || len(files) >= 4096 || files[name] != nil ||
					(!checkpointName.MatchString(name) && !journalName.MatchString(name)) {
					return nil, invalidStory
				}
				var text string
				if dec.Decode(&text) != nil || len(text) > 8<<20 {
					return nil, invalidStory
				}
				data, e := base64.StdEncoding.DecodeString(text)
				total += len(data)
				if e != nil || len(data) == 0 || total > storyLimit {
					return nil, invalidStory
				}
				files[name] = data
			}
			if !take(json.Delim('}')) {
				return nil, invalidStory
			}
		default:
			return nil, invalidStory
		}
	}
	if !take(json.Delim('}')) || version != 1 || len(files) == 0 {
		return nil, invalidStory
	}
	if _, e := dec.Token(); e != io.EOF {
		return nil, invalidStory
	}
	return files, nil
}

func restoreStories(stage string) error {
	path := filepath.Join(stage, storyArchive)
	f, err := os.Open(path)
	if err != nil {
		return err
	}
	files, err := readStoryBundle(f)
	f.Close()
	if err != nil {
		return err
	}
	profiles, err := storyProfiles(stage)
	if err != nil {
		return err
	}
	cursors := storyCursors{}
	for name, data := range files {
		if parts := checkpointName.FindStringSubmatch(name); parts != nil {
			cursor, ok := checkpointCursor(parts, data)
			if !ok || !profiles[parts[1]] {
				return invalidStory
			}
			cursors.track(parts[1], cursor)
		}
	}
	journals := map[string][]storyEvent{}
	for name, data := range files {
		if parts := journalName.FindStringSubmatch(name); parts != nil {
			after, ok := cursors[parts[1]]
			events, e := pendingEvents(data, after)
			if !ok || e != nil || len(events) == 0 || !bytes.Equal(eventBytes(events), data) {
				return invalidStory
			}
			journals[parts[1]] = events
		}
	}
	// Keep the original times for ordinary transfers. When the source
	// clock is ahead, move the whole sequence behind this device's clock
	// without reordering it or replaying a result in another campaign.
	now := time.Now().UnixNano()
	for name, data := range files {
		if parts := checkpointName.FindStringSubmatch(name); parts != nil {
			events := journals[parts[1]]
			cursor, _ := checkpointCursor(parts, data)
			if cursor >= now || len(events) > 0 && events[len(events)-1].serial >= now {
				adjusted := now - 1 - int64(len(events))
				for _, e := range events {
					if e.serial <= cursor {
						adjusted++
					}
				}
				binary.LittleEndian.PutUint64(data[12+len(parts[2]):], uint64(adjusted))
				binary.LittleEndian.PutUint32(data[len(data)-4:], checksum(data))
			}
		} else {
			events := journals[journalName.FindStringSubmatch(name)[1]]
			if events[len(events)-1].serial >= now {
				adjusted := append([]storyEvent(nil), events...)
				for i := range adjusted {
					adjusted[i].serial = now - int64(len(adjusted)-i)
				}
				data = eventBytes(adjusted)
			}
		}
		if err = os.WriteFile(filepath.Join(stage, name), data, 0600); err != nil {
			return err
		}
	}
	return os.Remove(path)
}
