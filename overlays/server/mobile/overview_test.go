package mobile

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

// Start holds lifecycle until the server answers. The launcher must be able to
// show meanwhile, or it falls back to the classic page while the game starts.
func TestLauncherHomeDoesNotWaitForAStartingServer(t *testing.T) {
	root := t.TempDir()
	lifecycle.Lock()
	page := make(chan string, 1)
	go func() { page <- LauncherHome(root, root, root) }()
	select {
	case html := <-page:
		lifecycle.Unlock()
		if !strings.Contains(html, `"Guest":true`) {
			t.Fatal("no guest page before the first sign-in")
		}
	case <-time.After(5 * time.Second):
		lifecycle.Unlock()
		t.Fatal("the launcher waited for the server")
	}
}

// A save that cannot be read during startup is not a missing player.
func TestLauncherHomeWaitsForAnUnreadableSave(t *testing.T) {
	root := t.TempDir()
	if err := os.WriteFile(filepath.Join(root, "game.db"), []byte("not ready yet"), 0600); err != nil {
		t.Fatal(err)
	}
	lifecycle.Lock()
	page := make(chan string, 1)
	go func() { page <- LauncherHome(root, root, root) }()
	select {
	case <-page:
		lifecycle.Unlock()
		t.Fatal("a guest was shown while the save was being checked")
	case <-time.After(500 * time.Millisecond):
	}
	lifecycle.Unlock()
	if html := <-page; html == "" {
		t.Fatal("no page once the server had started")
	}
}

func TestLauncherHomeWhilePlayingElsewhere(t *testing.T) {
	root := t.TempDir()
	lifecycle.Lock()
	forwarding = &forwarder{}
	lifecycle.Unlock()
	t.Cleanup(func() { lifecycle.Lock(); forwarding = nil; lifecycle.Unlock() })
	if LauncherHome(root, root, root) != "" {
		t.Fatal("this device's player was shown while playing on another server")
	}
	if html := LauncherHome("", root, ""); !strings.Contains(html, `"Guest":true`) {
		t.Fatal("no navigation page for a server elsewhere")
	}
}
