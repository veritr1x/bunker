package mobile

import (
	"fmt"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"sync/atomic"
	"testing"
	"time"
)

// A change made on the computer sends the game on this device back to its
// title screen at once: each new request on the server writes the marker the
// game watches, but not one made before the device came, and not after Stop.
func TestAReturnOnTheComputerReachesTheDevice(t *testing.T) {
	Stop()
	useTestPorts(t)
	var requested atomic.Int64
	requested.Store(1700000000000) // a change before this device came
	oldPoll, oldPlatform := titlePoll, syncPlatform
	titlePoll, syncPlatform = 10*time.Millisecond, "android"
	t.Cleanup(func() { titlePoll, syncPlatform = oldPoll, oldPlatform })
	mux := http.NewServeMux() // the computer's route (devices.go), with its "title"
	mux.HandleFunc("GET /bunker/settings/android", func(w http.ResponseWriter, r *http.Request) {
		fmt.Fprintf(w, `{"platform":"android","display":null,"controller":null,"clientDays":0,"text":"","title":%d}`, requested.Load())
	})
	l, e := net.Listen("tcp", fmt.Sprintf("127.0.0.2:%d", 8080+offset()))
	if e != nil {
		t.Skipf("no second loopback address here: %v", e)
	}
	go http.Serve(l, mux)
	t.Cleanup(func() { l.Close() })
	if e := Forward("127.0.0.2"); e != "" {
		t.Fatal(e)
	}
	t.Cleanup(Stop)
	saves := t.TempDir()
	if e := Sync(t.TempDir(), saves, t.TempDir()); e != "" {
		t.Fatal(e)
	}
	marker := filepath.Join(saves, "title.now")
	written := func() bool {
		time.Sleep(100 * time.Millisecond) // several polls
		_, e := os.Stat(marker)
		os.Remove(marker)
		return e == nil
	}
	if written() {
		t.Fatal("a return asked before this device came was made")
	}
	requested.Store(1700000000001)
	if !written() {
		t.Fatal("a return asked on the computer did not reach the device")
	}
	if written() {
		t.Fatal("the same return was made twice")
	}
	requested.Store(0) // the computer's server restarted
	if written() {
		t.Fatal("a restarted server made a return")
	}
	requested.Store(1700000000002)
	if !written() {
		t.Fatal("a return after the server restarted did not reach the device")
	}
	Stop()
	requested.Store(1700000000003)
	if written() {
		t.Fatal("a return reached a device that stopped playing there")
	}
}
