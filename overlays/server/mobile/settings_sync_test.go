package mobile

import (
	"fmt"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"testing"
)

// A device playing on a computer's server takes its platform's Display and
// Controller, the day markers' clearings and the language pack from there,
// where its game and launcher read them.
func TestSyncTakesTheComputersSettings(t *testing.T) {
	Stop()
	useTestPorts(t)
	if e := Sync(t.TempDir(), t.TempDir(), t.TempDir()); e == "" {
		t.Fatal("synced without a computer")
	}
	data, assets := t.TempDir(), t.TempDir()
	mux := http.NewServeMux()
	deviceRoutes(mux, data, assets)
	for _, at := range []string{"127.0.0.2", "127.0.0.3"} { // the same computer by two names
		l, e := net.Listen("tcp", fmt.Sprintf("%s:%d", at, 8080+offset()))
		if e != nil {
			t.Skipf("no second loopback address here: %v", e)
		}
		go http.Serve(l, mux)
		t.Cleanup(func() { l.Close() })
	}
	old := syncPlatform
	syncPlatform = "ios"
	t.Cleanup(func() { syncPlatform = old })
	if e := Forward("127.0.0.2"); e != "" {
		t.Fatal(e)
	}
	t.Cleanup(Stop)

	write := func(path, text string) {
		os.MkdirAll(filepath.Dir(path), 0o755)
		if e := os.WriteFile(path, []byte(text), 0o644); e != nil {
			t.Fatal(e)
		}
	}
	read := func(path string) string {
		b, e := os.ReadFile(path)
		if e != nil {
			return "<none>"
		}
		return string(b)
	}
	tools, saves, server := t.TempDir(), t.TempDir(), t.TempDir()
	reset, pack := filepath.Join(saves, "client-days.reset"), filepath.Join(server, "translation/active.json")
	write(filepath.Join(data, "platforms/ios/display.conf"), "fps=60\n")
	write(filepath.Join(data, "platforms/android/controller.conf"), "cursor_speed=fast\n")
	write(filepath.Join(assets, "translation/active.json"), `{"language":"pt"}`)
	write(filepath.Join(tools, "controller.conf"), "cursor_speed=slow\n") // this device's own
	sync := func() {
		t.Helper()
		if e := Sync(tools, saves, server); e != "" {
			t.Fatal(e)
		}
	}
	sync()
	if read(filepath.Join(tools, "display.conf")) != "fps=60\n" || read(filepath.Join(tools, "controller.conf")) != "<none>" ||
		read(pack) != `{"language":"pt"}` || read(reset) != "" {
		t.Fatalf("first sync: display %q controller %q pack %q reset %q", read(filepath.Join(tools, "display.conf")),
			read(filepath.Join(tools, "controller.conf")), read(pack), read(reset))
	}
	// The day markers are cleared once for each clearing on the computer, not again when the app restarts.
	os.Remove(reset)
	Stop()
	Forward("127.0.0.2")
	sync()
	if read(reset) != "<none>" {
		t.Fatal("cleared again without a new clearing")
	}
	write(filepath.Join(data, "client-days.generation"), "1\n")
	sync()
	if read(reset) != "" {
		t.Fatal("a clearing on the computer did not reach the device")
	}
	// The same server by another name is the same save: nothing is cleared.
	os.Remove(reset)
	Forward("127.0.0.3")
	sync()
	if read(reset) != "<none>" {
		t.Fatal("the same server by another name cleared the day markers")
	}
	// Another server: its save is another, so they are cleared again.
	os.Remove(filepath.Join(data, "server.id"))
	sync()
	if read(reset) != "" {
		t.Fatal("a new server did not clear the day markers")
	}
	// reincomp's players (bunker-server -forward) keep no language pack.
	syncPlatform = "windows"
	write(filepath.Join(data, "platforms/windows/display.conf"), "fps=165\n")
	desktop := t.TempDir()
	if e := Sync(desktop, saves, ""); e != "" || read(filepath.Join(desktop, "display.conf")) != "fps=165\n" {
		t.Fatalf("windows: %q, display %q", e, read(filepath.Join(desktop, "display.conf")))
	}
	syncPlatform = "ios"
	// A pack that does not parse is not installed; none on the computer removes this device's.
	write(filepath.Join(assets, "translation/active.json"), `{"language":`)
	if e := Sync(tools, saves, server); e == "" || read(pack) != `{"language":"pt"}` {
		t.Fatalf("broken pack: %q, kept %q", e, read(pack))
	}
	os.Remove(filepath.Join(assets, "translation/active.json"))
	sync()
	if read(pack) != "<none>" {
		t.Fatal("the computer's pack was removed but this device kept it")
	}
}
