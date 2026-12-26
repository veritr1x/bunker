package mobile

import (
	"io"
	"log"
	"strings"
	"sync/atomic"

	"golang.org/x/net/http2"
	"golang.org/x/net/http2/hpack"
	"google.golang.org/protobuf/proto"

	pb "lunar-tear/server/gen/proto"
)

// The ops in lunartear_ops.go must act as the player the game plays, named by
// the device id the game itself generates (its uuid) and sends when it signs
// in. Bunker never chooses that id, and where the game keeps it differs by
// platform. But the game signs in through the forwarder on every launch, in
// plain h2c on the game port, so the one place that sees the id on every
// platform is the forwarder: it reads the id out of the game's own sign-in as
// it passes, and the launcher reads it back with ServerUUID.
//
// This watches, never changes: the bytes are copied to the server untouched
// (sniffReader passes every read straight through and only mirrors a copy),
// and a failure to parse leaves the game unaffected. It stops after the first
// sign-in, so a connection is parsed only until the id is known.

// GameUUID is the device id caught from the game's sign-in, or "" before the
// game has signed in through the forwarder since it started.
func (f *forwarder) gameUUID() string {
	if v := f.uuid.Load(); v != nil {
		return v.(string)
	}
	return ""
}

func (f *forwarder) setUUID(uuid string) {
	if uuid != "" && f.uuid.CompareAndSwap(nil, uuid) {
		log.Printf("[LunarTear] caught the game's device id from its sign-in")
	}
}

// sniffGameUUID returns a reader that passes the game's bytes through unchanged
// while a copy is parsed for the sign-in id. Once the id is known it returns
// the reader as it is, so later connections are not parsed.
func (f *forwarder) sniffGameUUID(from io.Reader) io.Reader {
	if f.gameUUID() != "" {
		return from
	}
	pr, pw := io.Pipe()
	s := &uuidSniffer{f: f, pw: pw}
	go s.parse(pr)
	return &sniffReader{src: from, sn: s}
}

// sniffReader reads from the game and hands every byte straight back, feeding a
// copy to the sniffer. The sniffer can never fail the read: a feed error only
// ends the sniffing.
type sniffReader struct {
	src io.Reader
	sn  *uuidSniffer
}

func (r *sniffReader) Read(p []byte) (int, error) {
	n, err := r.src.Read(p)
	if n > 0 {
		r.sn.feed(p[:n])
	}
	if err != nil {
		r.sn.stop() // the connection ended: the parser ends with it
	}
	return n, err
}

type uuidSniffer struct {
	f    *forwarder
	pw   *io.PipeWriter
	done atomic.Bool
	fed  int // bytes mirrored so far; only the connection's reader touches it
}

// sniffLimit is how far into a connection the sign-in is looked for. The game
// signs in first; a connection that carries none (a check before Play) is
// let go rather than parsed for as long as it lasts.
const sniffLimit = 1 << 20

// feed mirrors the game's bytes to the parser until it has what it needs.
func (s *uuidSniffer) feed(p []byte) {
	if s.done.Load() {
		return
	}
	s.fed += len(p)
	if _, err := s.pw.Write(p); err != nil || s.fed > sniffLimit {
		s.stop()
	}
}

func (s *uuidSniffer) stop() {
	if !s.done.Swap(true) {
		s.pw.Close()
	}
}

// parse reads the game's HTTP/2 stream and takes the uuid out of the first
// sign-in (UserService Auth or RegisterUser), whose request carries it as
// field 1. The framer assembles headers and decodes HPACK for us.
func (s *uuidSniffer) parse(r *io.PipeReader) {
	// Closing the reading end releases a feed that is waiting to write, and
	// stop ends the mirroring: after this returns nothing is copied any more.
	defer r.Close()
	defer s.stop()

	preface := make([]byte, len(http2.ClientPreface))
	if _, err := io.ReadFull(r, preface); err != nil || string(preface) != http2.ClientPreface {
		return
	}
	fr := http2.NewFramer(io.Discard, r)
	fr.ReadMetaHeaders = hpack.NewDecoder(4096, nil)
	fr.MaxHeaderListSize = 1 << 20

	signIn := map[uint32]bool{} // the streams whose call carries a uuid
	for {
		frame, err := fr.ReadFrame()
		if err != nil {
			return
		}
		switch ff := frame.(type) {
		case *http2.MetaHeadersFrame:
			for _, h := range ff.Fields {
				if h.Name == ":path" && (strings.HasSuffix(h.Value, "/Auth") || strings.HasSuffix(h.Value, "/RegisterUser")) {
					signIn[ff.StreamID] = true
				}
			}
		case *http2.DataFrame:
			if signIn[ff.StreamID] {
				if uuid := uuidFromGRPC(ff.Data()); uuid != "" {
					s.f.setUUID(uuid)
					return
				}
			}
		}
	}
}

// uuidFromGRPC reads the uuid (field 1) out of a gRPC request message: a
// one-byte compression flag, a four-byte length, then the protobuf. An Auth or
// Register request both carry the uuid as field 1, so either unmarshals here.
func uuidFromGRPC(data []byte) string {
	if len(data) < 5 || data[0] != 0 { // 0: not compressed
		return ""
	}
	length := int(data[1])<<24 | int(data[2])<<16 | int(data[3])<<8 | int(data[4])
	if length < 0 || 5+length > len(data) {
		return ""
	}
	var req pb.AuthUserRequest
	if proto.Unmarshal(data[5:5+length], &req) != nil {
		return ""
	}
	return req.Uuid
}

// ServerUUID is the device id of the player the game is signed in as, caught
// from its sign-in through the forwarder, or "" if the game has not signed in
// yet (or nothing is being forwarded). The Lunar Tear ops act as this player.
func ServerUUID() string {
	lifecycle.Lock()
	f := forwarding
	lifecycle.Unlock()
	if f == nil {
		return ""
	}
	return f.gameUUID()
}
