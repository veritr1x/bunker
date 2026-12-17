// The local server is the authority for native quest results. Only integer
// identifiers and outcomes cross into story packs, after a successful save.
package mods

import (
	"bytes"
	"fmt"
	"io"
	"log"
	"os"
	"path/filepath"
	"sync"
	"time"
)

const (
	StoryStart = iota + 1
	StoryVictory
	StoryDefeat
	StoryRetreat
)

func StoryResult(retired, defeated bool) int {
	if retired {
		return StoryRetreat
	}
	if defeated {
		return StoryDefeat
	}
	return StoryVictory
}

var storyLock sync.Mutex

// ExternalStory is best effort. A device out of space must never interfere
// with signing in, committing results, or receiving native rewards.
func ExternalStory(user, registered int64, event int, quest int32) {
	if user <= 0 || registered < 0 || event < 0 || event > StoryRetreat || (event != 0 && quest <= 0) {
		return
	}
	current.Lock()
	path := current.path
	current.Unlock()
	if filepath.Base(path) != "mods.json" {
		return
	}
	dir := filepath.Dir(path)
	if info, err := os.Stat(filepath.Join(dir, "external-quests.conf")); err != nil || !info.Mode().IsRegular() {
		return
	}
	storyLock.Lock()
	defer storyLock.Unlock()
	if err := writeStory(dir, user, registered, event, quest, time.Now().UnixNano()); err != nil {
		log.Printf("[mods] cannot record quest progress: %v", err)
	}
}

// Preserve ordering across restarts, including when the device clock
// moves backwards. Each profile has its own bounded notification journal.
func writeStory(dir string, user, registered int64, event int, quest int32, now int64) error {
	key := fmt.Sprintf("%d-%d", user, registered)
	if event != 0 {
		path := filepath.Join(dir, "external-"+key+".events")
		var history [][]byte
		if f, err := os.Open(path); err == nil {
			data, err := io.ReadAll(io.LimitReader(f, 32769))
			f.Close()
			if err != nil {
				return err
			}
			if len(data) > 32768 {
				return fmt.Errorf("invalid quest journal size")
			}
			history = bytes.Split(bytes.TrimSpace(data), []byte("\n"))
			if len(history) >= 512 {
				history = history[len(history)-511:]
			}
			var last int64
			if _, err := fmt.Sscan(string(history[len(history)-1]), &last); err != nil || last < 0 || last == 1<<63-1 {
				return fmt.Errorf("invalid quest journal sequence")
			}
			now = max(now, last+1)
		} else if !os.IsNotExist(err) {
			return err
		}
		history = append(history, []byte(fmt.Sprintf("%d %d %d\n", now, event, quest)))
		if err := storyReplace(path, bytes.Join(history, []byte("\n"))); err != nil {
			return err
		}
	}
	return storyReplace(filepath.Join(dir, "external-current"), []byte(key))
}

func storyReplace(path string, data []byte) error {
	tmp, err := os.CreateTemp(filepath.Dir(path), ".external-*")
	if err != nil {
		return err
	}
	defer os.Remove(tmp.Name())
	_, err = tmp.Write(data)
	if closeErr := tmp.Close(); err == nil {
		err = closeErr
	}
	if err != nil {
		return err
	}
	return os.Rename(tmp.Name(), path)
}
