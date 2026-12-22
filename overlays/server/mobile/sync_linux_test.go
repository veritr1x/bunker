//go:build linux && !android

package mobile

import (
	"errors"
	"os"
	"path/filepath"
	"testing"
)

func TestLinkProgressWaitsForStageSync(t *testing.T) {
	stage := filepath.Join(t.TempDir(), "stage")
	r := &linkRecord{path: filepath.Join(stage, linkRecordName)}
	if err := r.finish(3, 42); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("expected missing stage, got %v", err)
	}
	if r.done(3) || r.Kept != 0 {
		t.Fatal("recorded progress before the stage was synced")
	}
	if err := os.Mkdir(stage, 0700); err != nil {
		t.Fatal(err)
	}
	if err := r.finish(3, 42); err != nil {
		t.Fatal(err)
	}
	saved := loadLinkRecord(stage)
	if saved == nil || !saved.done(3) || saved.Kept != 42 || len(saved.Done) != 1 {
		t.Fatalf("unexpected saved progress: %+v", saved)
	}
}
