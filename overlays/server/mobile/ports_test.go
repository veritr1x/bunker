package mobile

import (
	"math/rand/v2"
	"net"
	"strconv"
	"strings"
	"testing"
)

// The launcher may be running on this machine. Probe the whole port group
// and give each test a fresh offset so recently closed sockets don't collide.
func useTestPorts(t *testing.T) {
	t.Helper()
	old, wasSet := portOffset.Load(), portOffsetSet.Load()
	t.Cleanup(func() {
		portOffset.Store(old)
		portOffsetSet.Store(wasSet)
	})
	for range 32 {
		delta := 10000 + rand.IntN(30000)
		free := true
		for _, port := range []int{3000, 8003, 8080, 8090, 8091} {
			l, err := net.Listen("tcp", "127.0.0.1:"+strconv.Itoa(port+delta))
			if err != nil {
				free = false
				break
			}
			l.Close()
		}
		if free {
			if msg := SetPortOffset(delta); msg != "" {
				t.Fatal(msg)
			}
			return
		}
	}
	t.Fatal("no free port group for the test server")
}

// -listen opens the ports on another address; the game is still told
// 127.0.0.1, where another device's forwarder answers.
func TestListenHostOpensPortsElsewhere(t *testing.T) {
	useTestPorts(t)
	t.Cleanup(func() { SetListenHost("") })
	if bound(8003) != local(8003) || reach(8003) != local(8003) {
		t.Fatalf("without -listen: bound %s reach %s", bound(8003), reach(8003))
	}
	SetListenHost("0.0.0.0")
	l, e := listen(bound(8080))
	if e != nil {
		t.Fatal(e)
	}
	defer l.Close()
	if !l.Addr().(*net.TCPAddr).IP.IsUnspecified() {
		t.Fatalf("listening on %s", l.Addr())
	}
	// Every network includes loopback: the computer's own player and SelfTest use it.
	if reach(8080) != local(8080) {
		t.Fatalf("reach %s", reach(8080))
	}
	c, e := net.Dial("tcp", local(8080))
	if e != nil {
		t.Fatal(e)
	}
	c.Close()
	if !strings.Contains(Ports(), `"assets":`) || !strings.HasPrefix(local(8080), "127.0.0.1:") {
		t.Fatal("the game's addresses changed")
	}
	// One other address only: SelfTest connects there.
	SetListenHost("127.0.0.2")
	if !strings.HasPrefix(reach(3000), "127.0.0.2:") {
		t.Fatalf("reach %s", reach(3000))
	}
}
