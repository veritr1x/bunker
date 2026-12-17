// bunker-server runs Bunker's Lunar Tear server on a computer, for a game that
// runs there too. It serves the same three loopback ports as the phone build:
// game (8003), assets (8080) and accounts (3000), each plus -port-offset.
//
//	bunker-server -data <save directory> -assets <game files directory>
//
// "bunker-server import" puts the game files in place first (import.go).
// "bunker-server saves" exports and imports save backups (saves.go).
// With -control it also serves a loopback endpoint for Pod Programs (control.go).
// With -listen it opens the three ports on another address, so phones and
// other computers play on this server; the game on each is
// still told 127.0.0.1, where the launcher's forwarder answers.
//
// With -forward <host> it serves nothing: it opens the same ports, Pod
// Programs' and the Archive's on this computer and passes each connection to
// the Bunker server at host, as the phone launchers do (mobile/forward.go), for
// reincomp's players. That server's Display and Controller for this platform
// are written in -settings, and the markers the player watches in -data
// (title.now, client-days.reset). It prints {"forward": host} once the server
// has answered, or ends with the reason.
//
// It runs until it is interrupted, or until its standard input closes when
// -stdin is given (a launcher that exits then takes the server with it).
package main

import (
	"flag"
	"fmt"
	"io"
	"os"
	"os/signal"
	"path/filepath"
	"syscall"

	"lunar-tear/server/mobile"
)

func main() {
	if len(os.Args) > 1 && os.Args[1] == "import" {
		importCommand(os.Args[2:])
		return
	}
	if len(os.Args) > 1 && os.Args[1] == "saves" {
		savesCommand(os.Args[2:])
		return
	}
	data := flag.String("data", "", "directory for saves and server state (created if missing)")
	assets := flag.String("assets", "", "directory holding the imported game files")
	offset := flag.Int("port-offset", 0, "added to each port: 8003 game, 8080 assets, 3000 accounts")
	backups := flag.String("backups", "", "directory for the save snapshot taken before a new version first opens a save (default: backups inside -data)")
	stdin := flag.Bool("stdin", false, "stop when standard input closes")
	check := flag.Bool("self-test", false, "after starting, check that each service answers, then report")
	listen := flag.String("listen", "", "open the ports on this address instead of loopback, for other devices (0.0.0.0: every network, loopback included)")
	control := flag.String("control", "", "also serve the control endpoint Pod Programs uses, on this loopback address (such as 127.0.0.1:0); the token is read from BUNKER_CONTROL_TOKEN")
	forward := flag.String("forward", "", "instead of serving, pass this computer's ports on to the Bunker server at this host (with -data, -settings and that server's -port-offset)")
	settings := flag.String("settings", "", "with -forward: the folder that server's Display and Controller are written in")
	multi := flag.Bool("multiplayer", false, "serve separate player accounts with one active device per player")
	create := flag.String("create-account", "", "create a multiplayer account and print its password once")
	flag.Parse()
	if *create != "" {
		pass, err := mobile.CreateAccount(*data, *create)
		if err != nil {
			fail(err.Error())
		}
		fmt.Println(pass)
		return
	}
	if *multi && (*control != "" || *forward != "") {
		fail("-multiplayer runs a host without -control or -forward")
	}
	mobile.SetMultiplayer(*multi)
	if *forward != "" && *data != "" && *settings != "" && flag.NArg() == 0 {
		if e := mobile.SetPortOffset(*offset); e != "" {
			fail(e)
		}
		if e := mobile.Forward(*forward); e != "" {
			fail(e)
		}
		if e := mobile.Sync(*settings, *data, ""); e != "" {
			mobile.Stop()
			fail(e)
		}
		fmt.Printf("{\"forward\":%q}\n", *forward)
		wait(*stdin)
		return
	}
	if *data == "" || *assets == "" || flag.NArg() != 0 {
		flag.Usage()
		os.Exit(2)
	}
	if e := os.MkdirAll(*data, 0o755); e != nil {
		fail(e.Error())
	}
	// A save made by another version is copied here before this one updates it;
	// without a folder the server refuses such a save.
	if *backups == "" {
		*backups = filepath.Join(*data, "backups")
	}
	mobile.SetBackupDir(*backups)
	if e := mobile.SetPortOffset(*offset); e != "" {
		fail(e)
	}
	mobile.SetListenHost(*listen)
	if e := mobile.Start(*data, *assets); e != nil {
		fail(e.Error())
	}
	fmt.Println(mobile.Ports())
	if *control != "" {
		token := os.Getenv("BUNKER_CONTROL_TOKEN")
		if len(token) < 16 {
			fail("-control needs BUNKER_CONTROL_TOKEN, at least 16 characters")
		}
		url, e := serveControl(*control, token, *data, *assets)
		if e != nil {
			fail(e.Error())
		}
		fmt.Printf("{\"control\":%q}\n", url)
	}
	if *check {
		fmt.Println(mobile.SelfTest())
	}
	wait(*stdin)
}

// wait stops the server or the forwarder when this is interrupted, or when
// standard input closes for -stdin.
func wait(stdin bool) {
	done := make(chan struct{}, 2)
	signals := make(chan os.Signal, 1)
	signal.Notify(signals, os.Interrupt, syscall.SIGTERM)
	go func() { <-signals; done <- struct{}{} }()
	if stdin {
		go func() { io.Copy(io.Discard, os.Stdin); done <- struct{}{} }()
	}
	<-done
	mobile.Stop()
}

func fail(message string) {
	fmt.Fprintln(os.Stderr, "bunker-server: "+message)
	os.Exit(1)
}
