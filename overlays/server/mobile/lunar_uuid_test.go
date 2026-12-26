package mobile

import (
	"bytes"
	"io"
	"testing"
	"time"

	"golang.org/x/net/http2"
	"golang.org/x/net/http2/hpack"
	"google.golang.org/protobuf/proto"

	pb "lunar-tear/server/gen/proto"
)

// TestUUIDFromGRPC reads the uuid out of a gRPC request message frame.
func TestUUIDFromGRPC(t *testing.T) {
	body, _ := proto.Marshal(&pb.AuthUserRequest{Uuid: "device-42"})
	msg := grpcMessage(body)
	if got := uuidFromGRPC(msg); got != "device-42" {
		t.Fatalf("uuid %q, want device-42", got)
	}
	if got := uuidFromGRPC(msg[:3]); got != "" {
		t.Fatalf("a too-short frame gave %q", got)
	}
	if got := uuidFromGRPC(append([]byte{1}, msg[1:]...)); got != "" {
		t.Fatalf("a compressed frame gave %q", got)
	}
}

// TestSniffGameUUIDCatchesTheSignIn sends a real HTTP/2 gRPC Auth call, byte
// for byte as a client writes it, through the sniffer and checks the uuid is
// caught and every byte still passes through unchanged.
func TestSniffGameUUIDCatchesTheSignIn(t *testing.T) {
	for _, path := range []string{"/apb.api.user.UserService/Auth", "/apb.api.user.UserService/RegisterUser"} {
		wire := signInStream(t, path, "device-42")
		original := append([]byte(nil), wire...)

		f := &forwarder{}
		var passed bytes.Buffer
		if _, err := io.Copy(&passed, f.sniffGameUUID(bytes.NewReader(wire))); err != nil {
			t.Fatalf("%s: passthrough: %v", path, err)
		}
		if !bytes.Equal(passed.Bytes(), original) {
			t.Fatalf("%s: the bytes to the server were changed", path)
		}
		for i := 0; i < 200 && f.gameUUID() == ""; i++ {
			time.Sleep(5 * time.Millisecond)
		}
		if f.gameUUID() != "device-42" {
			t.Fatalf("%s: caught %q, want device-42", path, f.gameUUID())
		}
	}
}

// TestSniffGameUUIDIgnoresOtherCalls leaves the uuid unset for a call that is
// not a sign-in, even when its body happens to start with a string field.
func TestSniffGameUUIDIgnoresOtherCalls(t *testing.T) {
	wire := signInStream(t, "/apb.api.user.UserService/SetUserName", "not-an-id")
	f := &forwarder{}
	io.Copy(io.Discard, f.sniffGameUUID(bytes.NewReader(wire)))
	time.Sleep(50 * time.Millisecond)
	if f.gameUUID() != "" {
		t.Fatalf("caught %q from a non-sign-in call", f.gameUUID())
	}
}

// A connection that ends, or goes on long without a sign-in, lets its sniffer
// go: nothing keeps parsing or waiting once the bytes stop.
func TestSniffGameUUIDEndsWithTheConnection(t *testing.T) {
	f := &forwarder{}
	wire := signInStream(t, "/apb.api.user.UserService/SetUserName", "x")
	r := f.sniffGameUUID(bytes.NewReader(wire)).(*sniffReader)
	io.Copy(io.Discard, r)
	if !r.sn.done.Load() {
		t.Fatal("the sniffer outlived its connection")
	}
	long := f.sniffGameUUID(bytes.NewReader(make([]byte, sniffLimit+4096))).(*sniffReader)
	buf := make([]byte, 64<<10)
	for i := 0; i < 8; i++ {
		long.Read(buf)
	}
	if !long.sn.done.Load() {
		t.Fatal("a connection without a sign-in was still being parsed")
	}
	if n, _ := io.Copy(io.Discard, long); n == 0 {
		t.Fatal("the bytes stopped passing through")
	}
}

func grpcMessage(body []byte) []byte {
	n := len(body)
	return append([]byte{0, byte(n >> 24), byte(n >> 16), byte(n >> 8), byte(n)}, body...)
}

// signInStream is the exact byte stream an HTTP/2 client writes for one unary
// gRPC call on stream 1: preface, SETTINGS, HEADERS (with :path), then DATA
// carrying an AuthUserRequest whose uuid is set.
func signInStream(t *testing.T, path, uuid string) []byte {
	t.Helper()
	var buf bytes.Buffer
	buf.WriteString(http2.ClientPreface)
	fr := http2.NewFramer(&buf, nil)
	if err := fr.WriteSettings(); err != nil {
		t.Fatal(err)
	}
	var hb bytes.Buffer
	enc := hpack.NewEncoder(&hb)
	for _, h := range []hpack.HeaderField{
		{Name: ":method", Value: "POST"},
		{Name: ":scheme", Value: "http"},
		{Name: ":path", Value: path},
		{Name: ":authority", Value: "127.0.0.1"},
		{Name: "content-type", Value: "application/grpc"},
	} {
		enc.WriteField(h)
	}
	if err := fr.WriteHeaders(http2.HeadersFrameParam{StreamID: 1, BlockFragment: hb.Bytes(), EndHeaders: true}); err != nil {
		t.Fatal(err)
	}
	body, _ := proto.Marshal(&pb.AuthUserRequest{Uuid: uuid})
	if err := fr.WriteData(1, true, grpcMessage(body)); err != nil {
		t.Fatal(err)
	}
	return buf.Bytes()
}
