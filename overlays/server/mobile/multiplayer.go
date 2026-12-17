package mobile

import (
	"context"
	"crypto/rand"
	"crypto/sha256"
	"crypto/tls"
	"database/sql"
	"encoding/hex"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"sync"
	"sync/atomic"
	"time"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/database"
	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/store/sqlite"

	"google.golang.org/grpc"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/credentials"
	"google.golang.org/grpc/metadata"
	"google.golang.org/grpc/peer"
	"google.golang.org/grpc/status"
)

var multiplayer atomic.Bool

// SetMultiplayer is opt-in and only available to a host serving other devices.
func SetMultiplayer(on bool) { multiplayer.Store(on) }

var validAccount = regexp.MustCompile("^[a-z0-9][a-z0-9_-]{0,31}$")

func accountDB(root string) (*sql.DB, error) {
	db, err := database.Open(filepath.Join(root, "players.db"))
	if err != nil {
		return nil, err
	}
	_, err = db.Exec(`CREATE TABLE IF NOT EXISTS accounts (
 name TEXT PRIMARY KEY, secret BLOB NOT NULL, uuid TEXT UNIQUE NOT NULL,
 options TEXT NOT NULL DEFAULT '{}', revision INTEGER NOT NULL DEFAULT 0);
 CREATE TABLE IF NOT EXISTS devices (
 id TEXT PRIMARY KEY, account TEXT NOT NULL REFERENCES accounts(name),
 label TEXT NOT NULL, options TEXT NOT NULL DEFAULT '{}', revision INTEGER NOT NULL DEFAULT 0);
 CREATE TABLE IF NOT EXISTS media_approval(device TEXT PRIMARY KEY REFERENCES devices(id) ON DELETE CASCADE, revision TEXT NOT NULL);`)
	if err != nil {
		db.Close()
		return nil, err
	}
	return db, nil
}

// CreateAccount issues a random high-entropy password once. Account credentials
// and device authorizations live outside exported game saves.
func CreateAccount(root, name string) (string, error) {
	if root == "" || !validAccount.MatchString(name) {
		return "", errors.New("use -data and a lowercase account name of 1 to 32 letters, digits, _ or -")
	}
	if err := preparePlayers(root); err != nil {
		return "", err
	}
	db, err := accountDB(root)
	if err != nil {
		return "", err
	}
	defer db.Close()
	password := rand.Text()
	digest := sha256.Sum256([]byte(password))
	_, err = db.Exec("INSERT INTO accounts(name,secret,uuid) VALUES(?,?,?)", name, digest[:], "bunker-"+rand.Text())
	if err != nil {
		return "", err
	}
	return password, nil
}

type playSlot struct {
	sync.Mutex
	active, key, approved, revision string
	until                           time.Time
}

type multiStore struct {
	*sqlite.SQLiteStore
	game, accounts *sql.DB
	root           string
	players        sync.Map
}

func (m *multiStore) slot(name string) *playSlot {
	s, _ := m.players.LoadOrStore(name, &playSlot{revision: rand.Text()})
	return s.(*playSlot)
}

func (m *multiStore) identity(device string) (name, uuid string, err error) {
	if device == "" {
		return "", "", sql.ErrNoRows
	}
	err = m.accounts.QueryRow("SELECT name,uuid FROM accounts JOIN devices ON devices.account=accounts.name WHERE devices.id=?", device).Scan(&name, &uuid)
	return
}

func (m *multiStore) DefaultUserId() (int64, error) { return 0, store.ErrNotFound }

// The original Auth handler loads the profile before we publish the session.
// If that fails, the previous device is still playing.
func (m *multiStore) CreateSession(uuid string, ttl time.Duration) (store.SessionState, error) {
	id, err := m.GetUserByUUID(uuid)
	return store.SessionState{UserId: id, Uuid: uuid, SessionKey: rand.Text(), ExpireAt: gametime.Now().Add(ttl)}, err
}

func (m *multiStore) activate(ctx context.Context, uuid string, a *pb.AuthUserResponse) error {
	tx, err := m.game.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback()
	if _, err = tx.ExecContext(ctx, "DELETE FROM sessions WHERE user_id=?", a.UserId); err != nil {
		return err
	}
	result, err := tx.ExecContext(ctx, `INSERT INTO sessions(session_key,user_id,uuid,expire_at)
 SELECT ?,user_id,uuid,? FROM users WHERE user_id=? AND uuid=?`, a.SessionKey, a.ExpireDatetime.AsTime().Format(time.RFC3339Nano), a.UserId, uuid)
	if err != nil {
		return err
	}
	if n, err := result.RowsAffected(); err != nil || n != 1 {
		return errors.New("profile changed")
	}
	return tx.Commit()
}

func certID(state *tls.ConnectionState) string {
	if state == nil || len(state.PeerCertificates) != 1 {
		return ""
	}
	h := sha256.Sum256(state.PeerCertificates[0].RawSubjectPublicKeyInfo)
	return hex.EncodeToString(h[:])
}

func deviceID(ctx context.Context) string {
	if p, ok := peer.FromContext(ctx); ok {
		if t, ok := p.AuthInfo.(credentials.TLSInfo); ok {
			return certID(&t.State)
		}
	}
	return ""
}

func backToTitle(ctx context.Context) (any, error) {
	grpc.SetTrailer(ctx, metadata.Pairs("x-apb-screen-transition-type", "3", "x-apb-message-code", "104000", "x-apb-message-text-id", "900000"))
	return nil, status.Error(codes.FailedPrecondition, "Open Pod Programs to sign in or switch devices")
}

func (m *multiStore) gate(ctx context.Context, req any, info *grpc.UnaryServerInfo, next grpc.UnaryHandler) (any, error) {
	switch info.FullMethod {
	case "/grpc.health.v1.Health/Check", pb.ConfigService_GetReviewServerConfig_FullMethodName,
		pb.UserService_GetAndroidArgs_FullMethodName, pb.DataService_GetLatestMasterDataVersion_FullMethodName:
		return next(ctx, req)
	case pb.UserService_SetFacebookAccount_FullMethodName, pb.UserService_UnsetFacebookAccount_FullMethodName, pb.UserService_TransferUserByFacebook_FullMethodName:
		return nil, status.Error(codes.PermissionDenied, "Manage devices in Pod Programs")
	}
	device := deviceID(ctx)
	name, uuid, err := m.identity(device)
	if err != nil {
		return backToTitle(ctx)
	}
	slot := m.slot(name)
	// One server process. Serialize the full request including diff and mission
	// interceptors against a handoff, never unrelated players.
	slot.Lock()
	defer slot.Unlock()
	if err := ctx.Err(); err != nil {
		return nil, err
	}
	if current, _, err := m.identity(device); err != nil || current != name {
		return backToTitle(ctx)
	}
	switch r := req.(type) {
	case *pb.RegisterUserRequest:
		id, e := m.GetUserByUUID(uuid)
		if e == nil {
			return &pb.RegisterUserResponse{UserId: id, Signature: fmt.Sprintf("sig_%d_%d", id, gametime.Now().Unix())}, nil
		}
		if !errors.Is(e, store.ErrNotFound) {
			return nil, e
		}
		r.Uuid = uuid
		return next(ctx, req)
	case *pb.TransferUserRequest:
		r.Uuid = uuid
		return next(ctx, req)
	case *pb.AuthUserRequest:
		if slot.active != "" && slot.active != device && (slot.approved != device || time.Now().After(slot.until)) {
			return backToTitle(ctx)
		}
		r.Uuid = uuid
		result, err := next(ctx, req)
		if err != nil {
			return nil, err
		}
		a := result.(*pb.AuthUserResponse)
		if err = m.activate(ctx, uuid, a); err != nil {
			return nil, status.Error(codes.Internal, "Could not start game session")
		}
		slot.active, slot.key, slot.approved, slot.revision = device, a.SessionKey, "", rand.Text()
		return result, nil
	}
	keys := metadata.ValueFromIncomingContext(ctx, "x-apb-session-key")
	if slot.active != device || len(keys) != 1 || slot.key == "" || keys[0] != slot.key {
		return backToTitle(ctx)
	}
	id, err := m.ResolveUserId(slot.key)
	if err != nil {
		return backToTitle(ctx)
	}
	owner, err := m.GetUserByUUID(uuid)
	if err != nil || owner != id {
		return backToTitle(ctx)
	}
	return next(ctx, req)
}

func (m *multiStore) logout(name, id string) error {
	slot := m.slot(name)
	slot.Lock()
	defer slot.Unlock()
	if _, err := m.accounts.Exec("DELETE FROM devices WHERE account=? AND id=?", name, id); err != nil {
		return err
	}
	if slot.active == id {
		key := slot.key
		slot.active, slot.key, slot.revision = "", "", rand.Text()
		if _, err := m.game.Exec("DELETE FROM sessions WHERE session_key=?", key); err != nil {
			return err
		}
	}
	if slot.approved == id {
		slot.approved = ""
	}
	return nil
}

func preparePlayers(root string) error {
	if root == "" {
		return errors.New("specify a private data directory for multiplayer")
	}
	marker := filepath.Join(root, "multiplayer.enabled")
	if _, err := os.Stat(marker); err == nil {
		return nil
	} else if !os.IsNotExist(err) {
		return err
	}
	if _, err := os.Stat(filepath.Join(root, "game.db")); !os.IsNotExist(err) {
		return errors.New("use a separate data directory for multiplayer to preserve the existing save")
	}
	if err := os.MkdirAll(root, 0700); err != nil {
		return err
	}
	return os.WriteFile(marker, []byte("Private player data. Start with -multiplayer.\n"), 0600)
}

func multiplayerRoot(root string) error {
	marker := filepath.Join(root, "multiplayer.enabled")
	if multiplayer.Load() {
		if !servesOthers() {
			return errors.New("-multiplayer requires -listen")
		}
		return preparePlayers(root)
	}
	if _, err := os.Stat(marker); !os.IsNotExist(err) {
		return errors.New("this data directory requires -multiplayer")
	}
	return nil
}
