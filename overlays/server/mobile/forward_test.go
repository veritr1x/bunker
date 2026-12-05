package mobile

import (
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http"
	"strings"
	"testing"

	"golang.org/x/net/http2"
	"golang.org/x/net/http2/h2c"
	"google.golang.org/grpc"
	"google.golang.org/grpc/health"
	"google.golang.org/grpc/health/grpc_health_v1"
)

// A computer's server at 127.0.0.2: the game's gRPC (h2c), the assets and
// accounts ports, and a page where Pod Programs would be.
func computer(t *testing.T) {
	t.Helper()
	at := func(port int) net.Listener {
		l, e := net.Listen("tcp", fmt.Sprintf("127.0.0.2:%d", port+offset()))
		if e != nil {
			t.Skipf("no second loopback address here: %v", e)
		}
		t.Cleanup(func() { l.Close() })
		return l
	}
	g := grpc.NewServer()
	h := health.NewServer()
	h.SetServingStatus("", grpc_health_v1.HealthCheckResponse_SERVING)
	grpc_health_v1.RegisterHealthServer(g, h)
	go g.Serve(at(8003))
	t.Cleanup(g.Stop)
	mux := http.NewServeMux()
	mux.HandleFunc("/companion/health", healthHandler)
	mux.HandleFunc("/pods", func(w http.ResponseWriter, r *http.Request) { fmt.Fprint(w, "Pod Programs on "+r.Host) })
	for _, port := range []int{8080, 3000, 8090} {
		go http.Serve(at(port), h2c.NewHandler(mux, &http2.Server{}))
	}
}

// Through the forwarder this device's own checks reach the computer's
// server as the game does, and so do the pages; Stop frees the ports.
func TestForwardPlaysOnAnotherServer(t *testing.T) {
	Stop()
	computer(t)
	if e := Forward("127.0.0.2"); e != "" {
		t.Fatal(e)
	}
	t.Cleanup(Stop)
	var test struct{ OK bool }
	if json.Unmarshal([]byte(SelfTest()), &test); !test.OK {
		t.Fatalf("self-test through the forwarder: %s", SelfTest())
	}
	resp, e := http.Get("http://" + local(8090) + "/pods")
	if e != nil {
		t.Fatal(e)
	}
	body, _ := io.ReadAll(resp.Body)
	resp.Body.Close()
	// The page sees the address the device opened, as on the device's own server.
	if string(body) != "Pod Programs on "+local(8090) {
		t.Fatalf("page %q", body)
	}
	if !strings.Contains(Status(), `"state":"running"`) || Start(t.TempDir(), t.TempDir()) == nil {
		t.Fatal("forwarding is not running, or the server started beside it")
	}
	Stop()
	for _, port := range forwardedPorts {
		l, e := net.Listen("tcp", local(port))
		if e != nil {
			t.Fatalf("port %d still open: %v", port, e)
		}
		l.Close()
	}
}

// The game's port offset moves the forwarded ports too, within range.
// iOS can end a suspended app's listening sockets: Revive opens the
// forwarded ports again, and leaves ports that answer alone.
func TestReviveForwardsAgainWhenAPortWentDead(t *testing.T) {
	Stop()
	computer(t)
	if e := Forward("127.0.0.2"); e != "" {
		t.Fatal(e)
	}
	t.Cleanup(Stop)
	first := forwarding
	if e := Revive(); e != "" || forwarding != first {
		t.Fatalf("ports that answer were opened again: %q", e)
	}
	first.listeners[3].Close()
	if e := Revive(); e != "" || forwarding == first {
		t.Fatalf("a dead port was left: %q", e)
	}
	resp, e := http.Get("http://" + local(8090) + "/pods")
	if e != nil {
		t.Fatal(e)
	}
	resp.Body.Close()
}

func TestForwardRefusesPortsOutOfRange(t *testing.T) {
	Stop()
	t.Cleanup(func() { portOffsetSet.Store(false) })
	SetPortOffset(57450) // 8080 fits, 8091 does not
	if e := Forward("127.0.0.2"); !strings.Contains(e, "too large") {
		t.Fatalf("got %q", e)
	}
	if e := Forward(""); e == "" {
		t.Fatal("forwarded to nowhere")
	}
}
