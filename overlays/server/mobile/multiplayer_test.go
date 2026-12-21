package mobile

import (
	"context"
	"crypto/tls"
	"crypto/x509"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"testing"
	"time"

	"google.golang.org/grpc"
	"google.golang.org/grpc/credentials"
	"google.golang.org/grpc/credentials/insecure"
	"google.golang.org/grpc/metadata"
	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/database"
	"lunar-tear/server/internal/service"
	"lunar-tear/server/internal/store/sqlite"
	"lunar-tear/server/migrations"
)

func TestMultiplayer(t *testing.T) {
	Stop()
	useTestPorts(t)
	dir := t.TempDir()
	must := func(err error) {
		t.Helper()
		if err != nil {
			t.Fatal(err)
		}
	}
	pass, err := CreateAccount(dir, "alice")
	must(err)
	other, err := CreateAccount(dir, "bob")
	must(err)
	if _, err = CreateAccount(dir, "alice"); err == nil {
		t.Fatal("duplicate account")
	}
	cfg, pin, err := hostTLS(dir)
	must(err)
	if master := os.Getenv("LUNAR_TEST_MASTER"); master != "" {
		assets := t.TempDir()
		must(os.MkdirAll(filepath.Join(assets, "assets/release"), 0700))
		must(os.MkdirAll(filepath.Join(assets, "assets/revisions/0/android"), 0700))
		data, e := os.ReadFile(master)
		must(e)
		must(os.WriteFile(filepath.Join(assets, "assets/release", MasterName), data, 0600))
		must(os.WriteFile(filepath.Join(assets, "assets/revisions/0/android/list.bin"), []byte{8, 1}, 0600))
		SetListenHost("127.0.0.1")
		SetMultiplayer(true)
		defer func() { Stop(); SetListenHost(""); SetMultiplayer(false) }()
		must(Start(dir, assets))
		var status struct{ OK bool }
		if report := SelfTest(); json.Unmarshal([]byte(report), &status) != nil || !status.OK {
			t.Fatal(report)
		}
	} else {
		db, e := database.Open(filepath.Join(dir, "game.db"))
		must(e)
		defer db.Close()
		must(migrations.Up(context.Background(), db))
		accounts, e := accountDB(dir)
		must(e)
		defer accounts.Close()
		m := &multiStore{SQLiteStore: sqlite.New(db, time.Now), root: dir, accounts: accounts, game: db}
		g := grpc.NewServer(grpc.Creds(credentials.NewTLS(cfg.Clone())), grpc.UnaryInterceptor(m.gate))
		pb.RegisterUserServiceServer(g, service.NewUserServiceServer(m, m, nil, m, m, "", false))
		l, e := listen(local(8003))
		must(e)
		go g.Serve(l)
		defer g.Stop()
		for port, handler := range map[int]http.Handler{8090: m.portal(), 8080: m.protectFiles(http.NotFoundHandler())} {
			s := &http.Server{Handler: handler}
			l, e := listen(local(port))
			must(e)
			go s.Serve(tls.NewListener(l, cfg))
			defer s.Close()
		}
	}
	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Second)
	defer cancel()
	type client struct {
		device          *pairedClient
		game            pb.UserServiceClient
		name, token, id string
	}
	connect := func(account string) client {
		_, dev, e := pairedHost("localhost~" + pin)
		must(e)
		must(dev.identify(t.TempDir()))
		c, e := grpc.NewClient("passthrough:///game", grpc.WithTransportCredentials(insecure.NewCredentials()),
			grpc.WithContextDialer(func(context.Context, string) (net.Conn, error) { return dev.dial(local(8003)) }))
		must(e)
		t.Cleanup(func() { c.Close() })
		cert, e := x509.ParseCertificate(dev.config.Load().Certificates[0].Certificate[0])
		must(e)
		id := certID(&tls.ConnectionState{PeerCertificates: []*x509.Certificate{cert}})
		return client{dev, pb.NewUserServiceClient(c), account, formToken(id), id}
	}
	page := func(c client, path string, values url.Values, code int) string {
		t.Helper()
		port, method := 8090, "GET"
		if path == "/bunker/player" {
			port = 8080
		}
		if values != nil {
			method = "POST"
			values.Set("token", c.token)
			values.Set("account", c.name)
		}
		origin := "http://" + local(port)
		r, e := http.NewRequestWithContext(ctx, method, origin+path, strings.NewReader(values.Encode()))
		must(e)
		r.Header.Set("Content-Type", "application/x-www-form-urlencoded")
		r.Header.Set("Origin", origin)
		h := http.Client{Transport: &http.Transport{DisableKeepAlives: true, DialContext: func(context.Context, string, string) (net.Conn, error) { return c.device.dial(local(port)) }}, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
		resp, e := h.Do(r)
		must(e)
		defer resp.Body.Close()
		data, e := io.ReadAll(resp.Body)
		must(e)
		if resp.StatusCode != code {
			t.Fatalf("%s got %d: %s", path, resp.StatusCode, data)
		}
		return string(data)
	}
	auth := func(c client, ok bool) *pb.AuthUserResponse {
		t.Helper()
		r, e := c.game.Auth(ctx, &pb.AuthUserRequest{Uuid: "same-client-uuid"})
		if (e == nil) != ok {
			t.Fatalf("auth %s: %v", c.name, e)
		}
		return r
	}
	save := func(c client, key string, ok bool) {
		t.Helper()
		call := metadata.NewOutgoingContext(ctx, metadata.Pairs("x-apb-session-key", key))
		_, e := c.game.SetUserName(call, &pb.SetUserNameRequest{Name: c.name})
		if (e == nil) != ok {
			t.Fatalf("save %s: %v", c.name, e)
		}
	}
	pc, phone, bob := connect("alice"), connect("alice"), connect("bob")
	auth(pc, false)
	for i, c := range []client{pc, phone, bob} {
		text := page(c, "/", nil, 200)
		if !strings.Contains(text, c.token) {
			t.Fatal("missing login form")
		}
		form := url.Values{"name": {c.name}, "label": {fmt.Sprintf("Device %d", i)}, "password": {"wrong"}}
		page(c, "/login", form, 403)
		password := pass
		if i == 2 {
			password = other
		}
		form.Set("password", password)
		page(c, "/login", form, 303)
	}
	a, b := auth(pc, true), auth(bob, true)
	if a.UserId == b.UserId {
		t.Fatal("two accounts merged")
	}
	auth(phone, false)
	save(pc, a.SessionKey, true)
	save(bob, b.SessionKey, true)
	save(bob, a.SessionKey, false)
	save(phone, a.SessionKey, false)
	save(pc, "", false)
	body := page(phone, "/", nil, 200)
	match := regexp.MustCompile(`name="revision" value="([^"]+)"`).FindStringSubmatch(body)
	if len(match) != 2 {
		t.Fatalf("missing switch action %s", body)
	}
	page(phone, "/switch", url.Values{"revision": {match[1]}}, 303)
	page(phone, "/switch", url.Values{"revision": {match[1]}}, 409)
	a2 := auth(phone, true)
	if a2.UserId != a.UserId {
		t.Fatal("lost player")
	}
	save(pc, a.SessionKey, false)
	save(phone, a2.SessionKey, true)
	save(bob, b.SessionKey, true)
	auth(pc, false)
	must(os.WriteFile(filepath.Join(dir, "player-defaults.json"), []byte(`{"realTimeBattles":false}`), 0600))
	form := url.Values{"scope": {"player"}, "rev": {"0"}}
	for _, o := range clientKeys {
		form.Set(o.Key, "inherit")
	}
	form.Set("realTimeBattles", "on")
	page(pc, "/preferences", form, 303)
	page(phone, "/preferences", form, 409)
	form.Set("scope", "device")
	form.Set("realTimeBattles", "off")
	page(phone, "/preferences", form, 303)
	for i, c := range []client{pc, phone, bob} {
		if strings.Contains(page(c, "/bunker/player", nil, 200), "realTimeBattles=1") != (i == 0) {
			t.Fatalf("bad settings %d", i)
		}
	}
	page(pc, "/revoke", url.Values{"id": {phone.id}}, 303)
	save(phone, a2.SessionKey, false)
	auth(phone, false)
	save(bob, b.SessionKey, true)
	// After logout either device may start a fresh game. Exactly one Auth
	// can claim the empty slot, even when the clients arrive together.
	page(phone, "/login", url.Values{"name": {"alice"}, "label": {"Phone"}, "password": {pass}}, 303)
	results := make(chan bool, 2)
	begin := make(chan struct{})
	for _, client := range []client{pc, phone} {
		go func() {
			<-begin
			a, e := client.game.Auth(ctx, &pb.AuthUserRequest{Uuid: "untrusted"})
			results <- e == nil && a.UserId == a2.UserId
		}()
	}
	close(begin)
	if first, second := <-results, <-results; first == second {
		t.Fatalf("concurrent Auth successes: %t, %t", first, second)
	}
	save(bob, b.SessionKey, true)
	_, bad, e := pairedHost("localhost~" + strings.Repeat("0", 64))
	must(e)
	if c, e := bad.dial(local(8090)); e == nil {
		c.Close()
		t.Fatal("unverified server")
	}
}

func TestMultiplayerDirectories(t *testing.T) {
	root := t.TempDir()
	if err := os.WriteFile(filepath.Join(root, "game.db"), nil, 0600); err != nil {
		t.Fatal(err)
	}
	if _, err := CreateAccount(root, "alice"); err == nil {
		t.Fatal("converted a single save")
	}
	if err := multiplayerRoot(root); err != nil {
		t.Fatal(err)
	}
	fresh := t.TempDir()
	if _, err := CreateAccount(fresh, "alice"); err != nil {
		t.Fatal(err)
	}
	if multiplayerRoot(fresh) == nil {
		t.Fatal("single-save mode opened a multiplayer save")
	}
}

func TestMultiplayerForwardAndMedia(t *testing.T) {
	Stop()
	useTestPorts(t)
	root, tools, saves := t.TempDir(), t.TempDir(), t.TempDir()
	must := func(e error) {
		t.Helper()
		if e != nil {
			t.Fatal(e)
		}
	}
	_, err := CreateAccount(root, "alice")
	must(err)
	cfg, pin, err := hostTLS(root)
	must(err)
	db, err := accountDB(root)
	must(err)
	defer db.Close()
	m := &multiStore{accounts: db, root: root}
	l, err := net.Listen("tcp", fmt.Sprintf("127.0.0.2:%d", 8080+offset()))
	if err != nil {
		t.Skipf("no second loopback: %v", err)
	}
	var device string
	mux := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if strings.HasPrefix(r.URL.Path, "/bunker/settings/") {
			fmt.Fprint(w, "{}")
			return
		}
		http.NotFound(w, r)
	})
	s := http.Server{Handler: m.protectFiles(mux)}
	go s.Serve(tls.NewListener(l, cfg))
	defer s.Close()
	if e := Forward("127.0.0.2~" + pin); e != "" {
		t.Fatal(e)
	}
	defer Stop()
	sync := func() {
		t.Helper()
		if e := Sync(tools, saves, ""); e != "" {
			t.Fatal(e)
		}
	}
	sync()
	cert, err := x509.ParseCertificate(forwarding.paired.config.Load().Certificates[0].Certificate[0])
	must(err)
	device = certID(&tls.ConnectionState{PeerCertificates: []*x509.Certificate{cert}})
	_, err = db.Exec("INSERT INTO devices(id,account,label,options) VALUES(?, 'alice', 'Test', ?)", device, `{"freeCamera":true}`)
	must(err)
	save := func(path string, b []byte) { must(os.WriteFile(filepath.Join(root, path), b, 0600)) }
	index := []byte("RCS2test")
	asset := []byte("picture")
	program := []byte("\x00asm\x01\x00\x00\x00")
	game := []byte("RGH1test")
	file := digest(asset) + ".png"
	catalog := map[string]map[string]string{}
	for _, target := range []string{"windows", "linux", "android", "ios", syncPlatform} {
		catalog[target] = map[string]string{sceneIndex: digest(index), file: digest(asset), cameraCode: digest(program), gameCode: digest(game)}
	}
	raw, err := json.Marshal(catalog)
	must(err)
	save("shared-media.json", raw)
	must(os.MkdirAll(filepath.Join(root, "shared-blobs"), 0700))
	save("shared-blobs/"+digest(index), index)
	save("shared-blobs/"+digest(program), program)
	save("shared-blobs/"+digest(game), game)
	save("shared-blobs/"+file, []byte("corrupted"))
	path := filepath.Join(saves, "shared-mods", sceneIndex)
	absent := func() {
		t.Helper()
		if _, e := os.Stat(path); !os.IsNotExist(e) {
			t.Fatal("published unapproved or broken content")
		}
	}
	sync()
	absent()
	_, err = db.Exec("INSERT INTO media_approval VALUES(?,?)", device, digest(raw))
	must(err)
	if e := Sync(tools, saves, ""); !strings.Contains(e, "digest mismatch") {
		t.Fatalf("bad digest accepted: %s", e)
	}
	absent()
	save("shared-blobs/"+file, asset)
	must(forwarding.listeners[0].Close())
	if e := Revive(); e != "" {
		t.Fatal(e)
	}
	if forwarding.playerSaves.Load() == nil {
		t.Fatal("lost sync on resume")
	}
	must(forwarding.refreshPlayer(saves))
	check := func(name string, content string) {
		t.Helper()
		b, e := os.ReadFile(name)
		if e != nil || string(b) != content {
			t.Fatalf("%s: %q %v", name, b, e)
		}
	}
	check(path, string(index))
	check(filepath.Join(saves, "shared-mods", cameraCode), string(program))
	check(filepath.Join(saves, "shared-mods", gameCode), string(game))
	check(filepath.Join(saves, "remote-player.ready"), "ready")
	check(filepath.Join(saves, "shared-mods", "external-files", file), string(asset))
	check(filepath.Join(saves, "remote-player.conf"), "freeCamera=1\n")
	must(m.logout("alice", device))
	sync()
	absent()
	if _, e := os.Stat(filepath.Join(saves, "shared-mods", cameraCode)); !os.IsNotExist(e) {
		t.Fatal("revoked device kept camera program")
	}
	if _, e := os.Stat(filepath.Join(saves, "shared-mods", gameCode)); !os.IsNotExist(e) {
		t.Fatal("revoked device kept game program")
	}
	if _, e := os.Stat(filepath.Join(saves, "remote-player.ready")); !os.IsNotExist(e) {
		t.Fatal("revoked player still shown as ready")
	}
	if _, e := os.Stat(filepath.Join(saves, "remote-player.conf")); !os.IsNotExist(e) {
		t.Fatal("revoked player settings still applied")
	}
}
