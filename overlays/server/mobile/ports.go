package mobile

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net"
	"net/http"
	"os"
	"sync/atomic"
	"syscall"
	"time"

	"google.golang.org/grpc"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/credentials/insecure"
	"google.golang.org/grpc/health/grpc_health_v1"
	"google.golang.org/grpc/status"
)

// The game reaches the server on fixed loopback ports, written into the game
// when it is built: 8003 (game), 8080 (assets) and 3000 (accounts). A build
// may move all three by the same offset (scripts/build.py --port-offset), for
// phones where another app already uses one of them. The launcher passes that
// offset here before starting the server.
const serviceName = "lunar-tear"

var (
	portOffset    atomic.Int64
	portOffsetSet atomic.Bool
)

// SetPortOffset sets the build's port offset. Returns "" or an error.
func SetPortOffset(offset int) string {
	if offset < 0 || 8080+offset > 65535 {
		return fmt.Sprintf("Port offset %d is out of range", offset)
	}
	portOffset.Store(int64(offset))
	portOffsetSet.Store(true)
	return ""
}

func offset() int {
	if portOffsetSet.Load() {
		return int(portOffset.Load())
	}
	// Automated tests on a computer where the ports are in use.
	var o int
	fmt.Sscan(os.Getenv("LUNAR_PORT_OFFSET"), &o)
	return o
}

// local returns the loopback address for one of the game's ports.
func local(port int) string { return fmt.Sprintf("127.0.0.1:%d", port+offset()) }

// listenHost is where the server opens its ports: loopback unless
// bunker-server's -listen names another address, so other devices reach it.
// The game is still told 127.0.0.1 (local): on another device that is the
// device's own forwarder (forward.go).
var listenHost atomic.Pointer[string]

// SetListenHost opens the ports on host ("0.0.0.0" for every network,
// loopback included) from the next Start; "" is loopback.
func SetListenHost(host string) { listenHost.Store(&host) }

// bound returns the address the server opens one of its ports on.
func bound(port int) string {
	if servesOthers() {
		return net.JoinHostPort(*listenHost.Load(), fmt.Sprint(port+offset()))
	}
	return local(port)
}

// servesOthers reports whether other devices play on this server (-listen).
func servesOthers() bool { h := listenHost.Load(); return h != nil && *h != "" }

// reach returns the address SelfTest connects to: loopback, unless the ports
// are open on one other address only.
func reach(port int) string {
	if servesOthers() && !net.ParseIP(*listenHost.Load()).IsUnspecified() {
		return bound(port)
	}
	return local(port)
}

// Ports reports the ports in use, as {"game":8003,"assets":8080,"accounts":3000}.
func Ports() string {
	b, _ := json.Marshal(map[string]int{"game": 8003 + offset(), "assets": 8080 + offset(), "accounts": 3000 + offset()})
	return string(b)
}

// listen opens one of the server's ports, explaining the usual failure.
func listen(addr string) (net.Listener, error) {
	l, e := net.Listen("tcp", addr)
	if errors.Is(e, syscall.EADDRINUSE) {
		_, port, _ := net.SplitHostPort(addr)
		return nil, fmt.Errorf("Port %s is already used by another app on this device, so the game cannot reach its server. "+
			"Close or uninstall that app, or build with a different --port-offset", port)
	}
	if e != nil {
		return nil, fmt.Errorf("cannot open %s: %w", addr, e)
	}
	return l, nil
}

type check struct {
	Name   string `json:"name"`
	Port   int    `json:"port"`
	OK     bool   `json:"ok"`
	Detail string `json:"detail,omitempty"`
}

// SelfTest connects to each port the way the game does and confirms that
// this server, not another app, answers. Returns
// {"ok":true,"checks":[{"name":"game","port":8003,"ok":true},...]}.
func SelfTest() string {
	var probe *pairedClient
	lifecycle.Lock()
	if active != nil {
		probe = active.probe
	}
	f := forwarding
	lifecycle.Unlock()
	// Which server it is comes first: a Lunar Tear server has no accounts
	// port, and waiting for one there can make the question itself time out.
	var checks []check
	if f != nil && f.server(true) == serverLunarTear {
		checks = lunarTearChecks(f)
	} else {
		checks = []check{checkGame(probe, false), checkHTTP("assets", 8080, probe), checkHTTP("accounts", 3000, probe)}
	}
	ok := true
	for _, c := range checks {
		ok = ok && c.OK
	}
	b, _ := json.Marshal(map[string]any{"ok": ok, "checks": checks})
	return string(b)
}

// checkGame asks the game port's health service. A Lunar Tear server
// (lunarTear) has none, and says so as a gRPC server does.
func checkGame(probe *pairedClient, lunarTear bool) check {
	c := check{Name: "game", Port: 8003 + offset()}
	opts := []grpc.DialOption{grpc.WithTransportCredentials(insecure.NewCredentials())}
	if probe != nil {
		opts = append(opts, grpc.WithContextDialer(func(context.Context, string) (net.Conn, error) {
			return probe.dial(reach(8003))
		}))
	}
	conn, e := grpc.NewClient(reach(8003), opts...)
	if e != nil {
		c.Detail = e.Error()
		return c
	}
	defer conn.Close()
	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
	defer cancel()
	r, e := grpc_health_v1.NewHealthClient(conn).Check(ctx, &grpc_health_v1.HealthCheckRequest{})
	switch {
	case lunarTear && status.Code(e) == codes.Unimplemented:
		c.OK = true
	case e != nil:
		c.Detail = "no answer from the game service: " + e.Error()
	case r.Status != grpc_health_v1.HealthCheckResponse_SERVING:
		c.Detail = "game service is " + r.Status.String()
	default:
		c.OK = true
	}
	return c
}

func checkHTTP(name string, port int, probe *pairedClient) check {
	c := check{Name: name, Port: port + offset()}
	client := &http.Client{Timeout: 3 * time.Second}
	if probe != nil {
		client.Transport = &http.Transport{DisableKeepAlives: true, DialContext: func(context.Context, string, string) (net.Conn, error) {
			return probe.dial(reach(port))
		}}
	}
	resp, e := client.Get("http://" + reach(port) + "/companion/health")
	if e != nil {
		c.Detail = "no answer: " + e.Error()
		return c
	}
	defer resp.Body.Close()
	var body struct{ Status, Service string }
	json.NewDecoder(resp.Body).Decode(&body)
	if body.Service != serviceName || body.Status != "ok" {
		c.Detail = fmt.Sprintf("another program answers on port %d (HTTP %d)", c.Port, resp.StatusCode)
		return c
	}
	c.OK = true
	return c
}

// healthHandler identifies this server, so a check cannot be fooled by another app.
func healthHandler(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Content-Type", "application/json")
	fmt.Fprintf(w, `{"status":"ok","service":%q}`, serviceName)
}
