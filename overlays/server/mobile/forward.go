package mobile

import (
	"fmt"
	"io"
	"log"
	"net"
	"strings"
	"sync"
	"sync/atomic"
	"time"
)

// Playing on a computer's server (bunker-server -listen) from this device.
// The game, the launcher and the pages always talk to 127.0.0.1: the game's
// three ports, Pod Programs and the Archive served beside the computer's
// server (desktop_runtime.py --listen). Forward opens those ports here in place
// of the server and pipes each connection, as it is, to the same port on the
// computer, so every build plays there unchanged, and the server's asset
// links (127.0.0.1) lead back here.
var forwardedPorts = []int{8003, 8080, 3000, 8090, 8091}

type forwarder struct {
	playerSaves atomic.Pointer[string]
	profileMu   sync.Mutex
	paired      *pairedClient
	host        string       // the computer, as the launcher named it
	address     string       // the same without a paired server's key: where its ports are
	kind        atomic.Int32 // Bunker's server or a Lunar Tear server (lunar_tear.go)
	uuid        atomic.Value // the game's own device id, caught from its sign-in (lunar_uuid.go)
	probing     sync.Mutex
	probed      time.Time
	listeners   []net.Listener
	mu          sync.Mutex
	conns       map[net.Conn]bool
	done        chan struct{} // closed with the forwarder: ends watchTitle
	down        atomic.Bool   // the computer did not answer: logged once, not at every try
}

var forwarding *forwarder

// Forward pipes this device's game, assets, accounts, Pod Programs and
// Archive ports (each plus the port offset) to host, a computer's server, in
// place of Start. Returns "" or the reason; Stop ends it. A server on this
// device itself (bunker-server -forward 127.0.0.1) already answers on them:
// nothing is piped, and Sync reads from it.
func Forward(host string) string {
	lifecycle.Lock()
	defer lifecycle.Unlock()
	host = strings.TrimSuffix(strings.TrimPrefix(strings.TrimSpace(host), "["), "]")
	switch {
	case active != nil:
		return "Stop the server on this device first"
	case host == "":
		return "Name the computer that runs the server"
	case 8091+offset() > 65535:
		return fmt.Sprintf("Port offset %d is too large to reach a server", offset())
	}
	address, paired, err := pairedHost(host)
	if err != nil {
		return err.Error()
	}
	f := &forwarder{paired: paired, host: host, address: address, conns: map[net.Conn]bool{}, done: make(chan struct{})}
	if forwarding != nil {
		// A resumed app must use the paired key even before the next Sync.
		if forwarding.host == host && paired != nil {
			f.paired = forwarding.paired
			f.playerSaves.Store(forwarding.playerSaves.Load())
		}
		forwarding.close()
		forwarding = nil
	}
	here := host == "localhost" || host == "127.0.0.1"
	for _, port := range forwardedPorts {
		if here {
			break
		}
		l, e := listen(local(port))
		if e != nil {
			f.close()
			setStatus("error", e.Error())
			return e.Error()
		}
		f.listeners = append(f.listeners, l)
		go f.serve(l, net.JoinHostPort(address, fmt.Sprint(port+offset())), port)
	}
	forwarding = f
	if !here { // a server here writes the game's marker itself
		go f.watchTitle(titlePoll, syncPlatform)
	}
	setStatus("running", "")
	log.Printf("Playing on the server at %s: game %d, assets %d, accounts %d, Pod Programs %d, Archive %d", host,
		8003+offset(), 8080+offset(), 3000+offset(), 8090+offset(), 8091+offset())
	return ""
}

// forwardedHost is the computer to forward to again, when a port opened
// for it no longer takes connections (iOS ends a suspended app's listening
// sockets, as Revive says); "" while they all do or nothing is forwarded.
func forwardedHost() string {
	if forwarding == nil {
		return ""
	}
	for _, l := range forwarding.listeners {
		c, e := net.DialTimeout("tcp", l.Addr().String(), time.Second)
		if e != nil {
			return forwarding.host
		}
		c.Close()
	}
	return ""
}

func (f *forwarder) serve(l net.Listener, to string, port int) {
	for {
		c, e := l.Accept()
		if e != nil {
			return // closed
		}
		go f.pipe(c, to, port)
	}
}

// pipe copies one connection both ways until both sides have finished.
// A Lunar Tear server's missing parts are answered here instead (standIn).
func (f *forwarder) pipe(c net.Conn, to string, port int) {
	defer c.Close()
	done, from := f.standIn(c, port)
	if done {
		return
	}
	if port == 8003 {
		from = f.sniffGameUUID(from)
	}
	var s net.Conn
	var e error
	if f.paired != nil {
		s, e = f.paired.dial(to)
	} else {
		s, e = net.DialTimeout("tcp", to, 5*time.Second)
	}
	if e != nil {
		if !f.down.Swap(true) {
			log.Printf("[Forward] %s: %v", to, e)
		}
		return
	}
	f.down.Store(false)
	defer s.Close()
	if !f.track(c, s) {
		return
	}
	defer f.untrack(c, s)
	sent := make(chan struct{})
	go func() {
		io.Copy(s, from)
		closeWrite(s)
		close(sent)
	}()
	io.Copy(c, s)
	closeWrite(c)
	<-sent
}

// closeWrite tells c's other end that nothing more comes, and still reads from it.
func closeWrite(c net.Conn) {
	if half, ok := c.(interface{ CloseWrite() error }); ok {
		half.CloseWrite()
	} else {
		c.Close()
	}
}

// track keeps a piped connection so close ends it; false once closed.
func (f *forwarder) track(conns ...net.Conn) bool {
	f.mu.Lock()
	defer f.mu.Unlock()
	if f.conns == nil {
		return false
	}
	for _, c := range conns {
		f.conns[c] = true
	}
	return true
}

func (f *forwarder) untrack(conns ...net.Conn) {
	f.mu.Lock()
	defer f.mu.Unlock()
	for _, c := range conns {
		delete(f.conns, c)
	}
}

// close stops listening and ends the connections being piped.
func (f *forwarder) close() {
	for _, l := range f.listeners {
		l.Close()
	}
	f.mu.Lock()
	defer f.mu.Unlock()
	if f.conns != nil {
		close(f.done)
	}
	for c := range f.conns {
		c.Close()
	}
	f.conns = nil
}
