// Package mobile embeds the upstream services in a single Android process.
package mobile

import (
	"context"
	"crypto/rand"
	"crypto/tls"
	"database/sql"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"os"
	"path/filepath"
	goruntime "runtime"
	"runtime/debug"
	"strings"
	"sync"
	"time"

	"google.golang.org/grpc/credentials"

	"lunar-tear/server/internal/auth"
	"lunar-tear/server/internal/bunkertext"
	"lunar-tear/server/internal/bunkerversion"
	"lunar-tear/server/internal/database"
	"lunar-tear/server/internal/gacha"
	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/interceptor"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/mods"
	"lunar-tear/server/internal/pvp"
	"lunar-tear/server/internal/runtime"
	"lunar-tear/server/internal/service"
	gamestore "lunar-tear/server/internal/store"
	"lunar-tear/server/internal/store/sqlite"
	"lunar-tear/server/internal/translation"
	"lunar-tear/server/migrations"
	"lunar-tear/server/mobile/overview"

	"github.com/klauspost/compress/gzhttp"
	"golang.org/x/net/http2"
	"golang.org/x/net/http2/h2c"
	"google.golang.org/grpc"
	"google.golang.org/grpc/health"
	"google.golang.org/grpc/health/grpc_health_v1"
	"google.golang.org/grpc/keepalive"
)

const MasterName = "20240404193219.bin.e"

var lifecycle sync.Mutex
var active *instance
var statusMu sync.Mutex
var phase = "stopped"
var lastError string
var logs logBuffer

type logBuffer struct {
	sync.Mutex
	data []byte
}

func (b *logBuffer) Write(p []byte) (int, error) {
	b.Lock()
	defer b.Unlock()
	b.data = append(b.data, p...)
	if len(b.data) > 32768 {
		b.data = append([]byte(nil), b.data[len(b.data)-32768:]...)
	}
	return len(p), nil
}
func init() { log.SetOutput(io.MultiWriter(os.Stderr, &logs, fileLog{})) }

func setStatus(p, e string) { statusMu.Lock(); phase, lastError = p, e; statusMu.Unlock() }
func Status() string {
	statusMu.Lock()
	p, e := phase, lastError
	statusMu.Unlock()
	logs.Lock()
	l := string(logs.data)
	logs.Unlock()
	b, _ := json.Marshal(map[string]string{"state": p, "error": e, "logs": l})
	return string(b)
}

// Validate checks the minimum structure, not the completeness of the asset catalog.
func Validate(root string) error {
	for _, p := range []string{filepath.Join("assets", "release", MasterName)} {
		s, e := os.Stat(filepath.Join(root, p))
		if e != nil || !s.Mode().IsRegular() || s.Size() == 0 {
			return fmt.Errorf("import master data (%s) before starting", MasterName)
		}
	}
	for _, p := range []string{"assets/revisions/0/android/list.bin", "assets/revisions/0/list.bin", "assets/revisions/0/ios/list.bin"} {
		if s, e := os.Stat(filepath.Join(root, p)); e == nil && s.Mode().IsRegular() && s.Size() > 0 {
			return nil
		}
	}
	return errors.New("import the extracted assets folder; Android revisions/0/android/list.bin is missing")
}

type instance struct {
	probe     *pairedClient
	grpc      *grpc.Server
	http      []*http.Server
	listeners []net.Listener
	dbs       []*sql.DB
	// granter is the running server's possession granter (Pod Programs ›
	// Gift checks gifts with it: liveGranter).
	granter func() *gamestore.PossessionGranter
	// stopArena ends the Arena's bot-ladder upkeep (service.KeepArenaLadder).
	stopArena context.CancelFunc
}

func (s *instance) close() {
	if s.stopArena != nil {
		s.stopArena()
	}
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	if s.grpc != nil {
		done := make(chan struct{})
		go func() { s.grpc.GracefulStop(); close(done) }()
		select {
		case <-done:
		case <-ctx.Done():
			s.grpc.Stop()
			<-done
		}
	}
	for _, h := range s.http {
		if h.Shutdown(ctx) != nil {
			h.Close()
		}
	}
	for _, l := range s.listeners {
		l.Close()
	}
	for _, db := range s.dbs {
		database.Checkpoint(db)
		db.Close()
	}
}

// octoRootFor is the game's download cache for a server at assetRoot:
// files/octo beside files/server on Android, Library/octo beside Documents on
// iOS. A computer's server has none there.
func octoRootFor(assetRoot string) string {
	if goruntime.GOOS == "ios" {
		return filepath.Join(filepath.Dir(assetRoot), "Library", "octo")
	}
	return filepath.Join(filepath.Dir(assetRoot), "octo")
}

// Start blocks until all three listeners and data stores are ready. All endpoints
// are loopback-only unless SetListenHost names another address; no router,
// internet connection, or account is required.
func Start(dataRoot, assetRoot string) (err error) {
	lifecycle.Lock()
	defer lifecycle.Unlock()
	if active != nil {
		return nil
	}
	if forwarding != nil {
		return errors.New("this device plays on a server elsewhere (Forward); stop that first")
	}
	setStatus("starting", "")
	log.Printf("Bunker %s", bunkerversion.Version)
	s := &instance{}
	defer func() {
		if r := recover(); r != nil {
			err = fmt.Errorf("server initialization failed: %v", r)
			// Where it failed, for the exported logs: the message alone names no place
			// (a rare start failure on an emulator left only "index out of range").
			log.Printf("Start panicked: %v\n%s", r, debug.Stack())
		}
		if err != nil {
			s.close()
			setStatus("error", err.Error())
			log.Printf("Start failed: %v", err)
		}
	}()
	if err = Validate(assetRoot); err != nil {
		return err
	}
	if err = multiplayerRoot(dataRoot); err != nil {
		return err
	}
	// Reserve all ports before changing databases or loading catalogs.
	for _, addr := range []string{bound(8003), bound(8080), bound(3000)} {
		l, e := listen(addr)
		if e != nil {
			return e
		}
		s.listeners = append(s.listeners, l)
	}
	if err = os.MkdirAll(dataRoot, 0700); err != nil {
		return err
	}
	db, e := database.Open(filepath.Join(dataRoot, "game.db"))
	if e != nil {
		return e
	}
	s.dbs = append(s.dbs, db)
	if e = upSaveDatabase(context.Background(), db, dataRoot, bunkerversion.Version); e != nil {
		return e
	}
	// Original calendar: set the game clock, and start the next loop's game
	// data if this loop has ended, before the game data is loaded.
	calendarPath := filepath.Join(dataRoot, "calendar.json")
	calendar, e := gametime.LoadCalendar(calendarPath)
	if e != nil {
		log.Printf("calendar off: %v", e)
	}
	if calendar, e = gametime.StartNextLoop(calendarPath, filepath.Join(assetRoot, "assets", "release", MasterName), calendar, time.Now().UnixMilli()); e != nil {
		log.Printf("calendar: start next loop: %v", e)
	}
	if calendar, e = gametime.OpenAtFirstSummons(calendarPath, calendar, time.Now().UnixMilli()); e != nil {
		log.Printf("calendar: move to the first summons: %v", e)
	}
	gametime.SetCalendar(calendar)
	// Pod Programs > Content's summons: content.json and summon-list.json beside the save.
	if backups := currentBackupDir(); backups != "" && calendar == nil {
		if err := overview.RegisterBuilder(dataRoot, assetRoot, filepath.Dir(backups), bunkerversion.Version); err != nil && !os.IsExist(err) {
			log.Printf("registering builder preset: %v", err)
		}
	}
	masterdata.SetContentDir(dataRoot)
	// A start in the same process after a change (Pod Programs beside the
	// running game) builds every table derived from the master data again:
	// NewHolder's Reload invalidates them once the new master data is loaded.
	holder, e := runtime.NewHolder(filepath.Join(assetRoot, "assets", "release", MasterName))
	if e != nil {
		return fmt.Errorf("load master data: %w", e)
	}
	authDB, e := database.Open(filepath.Join(dataRoot, "auth.db"))
	if e != nil {
		return e
	}
	s.dbs = append(s.dbs, authDB)
	authStore, e := auth.NewAuthStore(authDB)
	if e != nil {
		return e
	}
	secret, e := loadSecret(filepath.Join(dataRoot, "auth.key"))
	if e != nil {
		return e
	}
	h := NewHandlers(authStore, auth.NewTokenService(secret), false)
	mux := http.NewServeMux()
	mux.HandleFunc("/", h.HandleOAuth)
	mux.HandleFunc("/me", h.HandleMe)
	mux.HandleFunc("/check-username", h.HandleCheckUsername)
	mux.HandleFunc("/companion/health", healthHandler)
	authHTTP := &http.Server{Handler: mux, ReadHeaderTimeout: 10 * time.Second}
	cdnURL := "http://" + local(8080)
	prefix := cdnURL + "/"
	service.ResetOctoCaches()
	cdn := service.NewOctoHTTPServer(prefix+strings.Repeat("r", 43-len(prefix)), assetRoot, nil)
	cdnMux := http.NewServeMux()
	cdnMux.HandleFunc("/companion/health", healthHandler)
	if servesOthers() {
		deviceRoutes(cdnMux, dataRoot, assetRoot) // what each device fetches before Play (devices.go)
	}
	octoRoot, platform := octoRootFor(assetRoot), "android"
	if goruntime.GOOS == "ios" {
		platform = "ios"
	}
	// The active language pack's text bundles and list. It is served inside
	// OctoLinks, so a cache entry is still unlinked before its translated copy
	// is downloaded, and OctoLinks links translated downloads to their copies
	// (started before the sweep, which links what is already cached).
	// The text Bunker puts into the game (summon details, notices, panels) follows the same pack.
	bunkertext.SetActive(filepath.Join(assetRoot, "translation", "active.json"))
	// The game's Notices screen, from the notice pack the launcher copies in.
	notices := service.NewNotices(service.NoticePackPath(assetRoot), gametime.NowMillis)
	mods.SetPath(filepath.Join(dataRoot, "mods.json")) // Pod Programs > Mods
	// One translator, or one for each platform with -listen (platforms.go).
	translator := startTranslators(assetRoot, dataRoot, platform, func(t *translation.Translator) {
		t.UseNoticePack(notices.PackFile) // the recreated banners (translation/banners.go)
		t.UseSummonImages(notices.SummonImages(holder.Get().GachaEntries))
		t.UseMotions(service.StoryMotions()) // Mods > World > Story characters
		// Before a build is deleted, the game's cached copies of its bundles are pointed at the copies that stay, or removed.
		t.UseCache(func(bundles map[string]string, dir string) { service.Forget(octoRoot, bundles, dir, t.File) })
	})
	links := service.NewOctoLinks(octoRoot, assetRoot, platform)
	links.AlsoLink(translator.File)
	go links.Sweep()
	notices.UseCalendar(gametime.CalendarOffset, gametime.ViewOffset)
	service.SetNotices(notices)
	service.SetPanelWeb(notices) // the Anecdotes' official page, from the pack's web app
	compressNotice, e := gzhttp.NewWrapper(gzhttp.ContentTypes([]string{"text/html"}))
	if e != nil {
		return fmt.Errorf("configure notice compression: %w", e)
	}
	noticeHandler := compressNotice(notices)
	octo := links.Wrap(translator.Wrap(cdn.Handler()))
	cdnMux.Handle("/", http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if service.IsNoticePath(r.URL.Path) {
			noticeHandler.ServeHTTP(w, r)
			return
		}
		if service.IsPanelMissionPath(r.URL.Path) {
			service.ServePanelMission(w, r) // an Anecdote's panel sheet
			return
		}
		if notices.IsWebAppRoute(r) {
			notices.ServeWebAppRoute(w, r) // a sub-quest's guide, on the official web app
			return
		}
		if notices.HasWebFile(r.URL.Path) {
			notices.ServeWeb(w, r) // the official web app's scripts, styles and images
			return
		}
		octo.ServeHTTP(w, r)
	}))
	cdnHTTP := &http.Server{Handler: h2c.NewHandler(cdnMux, &http2.Server{}), ReadHeaderTimeout: 10 * time.Second}
	s.http = []*http.Server{cdnHTTP, authHTTP}
	base := sqlite.New(db, gametime.Now)
	var store interface {
		gamestore.UserRepository
		gamestore.SessionRepository
		gamestore.FriendRepository
		gamestore.PvpRepository
	} = base
	var multi *multiStore
	var pod *http.Server
	var grpcOptions []grpc.ServerOption
	if multiplayer.Load() {
		if 8090+offset() > 65535 {
			return errors.New("port offset too large for multiplayer")
		}
		accounts, err := accountDB(dataRoot)
		if err != nil {
			return err
		}
		s.dbs = append(s.dbs, accounts)
		multi = &multiStore{SQLiteStore: base, game: db, accounts: accounts, root: dataRoot}
		store = multi
		cfg, pin, err := hostTLS(dataRoot)
		if err != nil {
			return err
		}
		_, s.probe, err = pairedHost("localhost~" + pin)
		if err != nil {
			return err
		}
		log.Printf("[Multiplayer] enter host~%s in Server", pin)
		grpcOptions = append(grpcOptions, grpc.Creds(credentials.NewTLS(cfg.Clone())))
		l, err := listen(bound(8090))
		if err != nil {
			return err
		}
		s.listeners = append(s.listeners, l)
		for i := 1; i < len(s.listeners); i++ {
			s.listeners[i] = tls.NewListener(s.listeners[i], cfg)
		}
		pod = &http.Server{Handler: multi.portal(), ReadHeaderTimeout: 10 * time.Second}
		s.http = append(s.http, pod)
		authHTTP.Handler = http.HandlerFunc(onlyHealth)
		cdnHTTP.Handler = multi.protectFiles(cdnHTTP.Handler)
	}
	if multi == nil {
		service.SetWebUsers(base) // Summons Details shows the player's prize box
		service.SetPanelUsers(base)
		service.SetGameFont(dataRoot, assetRoot)
		service.SetAllInOnePick(base, assetRoot, filepath.Join(dataRoot, "all-in-one-art"), filepath.Join(dataRoot, "all-in-one.txt")) // summon_select.h
	} else {
		service.SetWebUsers(nil)
		service.SetPanelUsers(nil)
		service.SetAllInOnePick(store, assetRoot, filepath.Join(dataRoot, "all-in-one-art"), "")
	} // the Anecdotes' panel sheets read and pay the player's save
	chain := []grpc.UnaryServerInterceptor{interceptor.Recover, interceptor.Platform, interceptor.Logging}
	if multi != nil {
		chain = append(chain, multi.gate)
	} else if servesOthers() {
		chain = append(chain, interceptor.OnePlayer(base)) // every device plays the save's one player
	}
	chain = append(chain, interceptor.ReturnToTitle, interceptor.RequireSession(store), interceptor.TimeSync,
		interceptor.RetryChanges(), interceptor.NewDiffInterceptor(store, store),
		interceptor.NewMissionInterceptor(store, store), interceptor.ViewTimes)
	grpcOptions = append(grpcOptions,
		// Accept keepalive pings down to 1s apart, also between calls, instead of closing the connection (gRPC default: 5 min).
		grpc.KeepaliveEnforcementPolicy(keepalive.EnforcementPolicy{MinTime: time.Second, PermitWithoutStream: true}),
		grpc.ChainUnaryInterceptor(chain...), grpc.UnknownServiceHandler(interceptor.UnknownService))
	s.grpc = grpc.NewServer(grpcOptions...)
	service.InitBunker(holder)
	arenaCtx, stopArena := context.WithCancel(context.Background())
	s.stopArena = stopArena
	service.KeepArenaLadder(arenaCtx, store, holder, store) // the season's bot ladder
	pvp.SetDataDir(dataRoot)                                // Deck Builder's lineups beside the save (pvp/bunker_decktable.go)
	summonNotices := map[int32]int32{}
	for _, e := range holder.Get().GachaEntries {
		if e.InformationId != 0 {
			summonNotices[e.GachaId] = e.InformationId
		}
	}
	notices.LinkSummons(summonNotices)
	service.SetArchiveRoot(dataRoot)
	if multi == nil {
		// The launcher may supply its tools directory after server startup.
		service.KeepGameFilters(arenaCtx, dataRoot, base, holder, func() string {
			tools, _ := deviceTools.Load().(string)
			return tools
		})
	}
	gacha.SetRatesPath(filepath.Join(dataRoot, "gacha_rates.json"))
	gacha.SetRouletteRatesPath(filepath.Join(dataRoot, "roulette_rates.json"))
	gametime.SetDayStartPath(filepath.Join(dataRoot, "day-start.json")) // Pod Programs > Content > Start a new day
	interceptor.SetTitleMarker(filepath.Join(dataRoot, "title.now"))    // title_now.c
	registerServices(s.grpc, local(8003), cdnURL, "http://"+local(3000), filepath.Join(assetRoot, "assets", "release", MasterName), store, holder, false)
	healthServer := health.NewServer()
	healthServer.SetServingStatus("", grpc_health_v1.HealthCheckResponse_SERVING)
	grpc_health_v1.RegisterHealthServer(s.grpc, healthServer)
	s.granter = func() *gamestore.PossessionGranter { return holder.Get().QuestHandler.Granter }
	prepareFilterPortraits(dataRoot, assetRoot)
	active = s
	serveError := func(e error) {
		if e != nil && !errors.Is(e, http.ErrServerClosed) && !errors.Is(e, grpc.ErrServerStopped) && !errors.Is(e, net.ErrClosed) {
			log.Printf("Listener failed: %v", e)
			lifecycle.Lock()
			defer lifecycle.Unlock()
			if active == s {
				active = nil
				s.close()
				setStatus("error", e.Error())
			}
		}
	}
	if pod != nil {
		go func() { serveError(pod.Serve(s.listeners[3])) }()
	}
	go func() { serveError(s.grpc.Serve(s.listeners[0])) }()
	go func() { serveError(cdnHTTP.Serve(s.listeners[1])) }()
	go func() { serveError(authHTTP.Serve(s.listeners[2])) }()
	// Loading the catalogs and the asset index allocated about twice what they keep.
	releaseMemory()
	setStatus("running", "")
	startedData, startedAssets = dataRoot, assetRoot
	log.Printf("Local server ready: game %d, assets %d, accounts %d", 8003+offset(), 8080+offset(), 3000+offset())
	return nil
}

// The folders the running server was started with, for Revive.
var startedData, startedAssets string

// Revive restarts a server that reports running while its ports no longer
// answer. iOS can end a suspended app's listening sockets without any accept
// call failing, and the game then keeps retrying a server that cannot hear it.
// It returns an empty string when the server answers, before or after a
// restart, and the reason when it could not be restarted.
func Revive() string {
	lifecycle.Lock()
	running, data, assets := active != nil, startedData, startedAssets
	host := forwardedHost()
	lifecycle.Unlock()
	if host != "" {
		return Forward(host)
	}
	if !running {
		return ""
	}
	var test struct{ OK bool }
	if json.Unmarshal([]byte(SelfTest()), &test) == nil && test.OK {
		return ""
	}
	log.Print("The server's ports stopped answering while the app was suspended; restarting it")
	Stop()
	if e := Start(data, assets); e != nil {
		return e.Error()
	}
	return ""
}

// Stop stops the server, or ends Forward.
func Stop() {
	lifecycle.Lock()
	defer lifecycle.Unlock()
	if forwarding != nil {
		forwarding.close()
		forwarding = nil
		log.Print("Stopped playing on the server elsewhere")
	}
	if active != nil {
		setStatus("stopping", "")
		s := active
		active = nil
		s.close()
		releaseMemory()
	}
	setStatus("stopped", "")
	log.Print("Server stopped; saves flushed")
}

func loadSecret(path string) ([]byte, error) {
	b, e := os.ReadFile(path)
	if e == nil {
		decoded, e := hex.DecodeString(strings.TrimSpace(string(b)))
		if e != nil || len(decoded) != 32 {
			return nil, errors.New("invalid saved auth key")
		}
		return decoded, nil
	}
	if !os.IsNotExist(e) {
		return nil, e
	}
	secret := make([]byte, 32)
	if _, e = rand.Read(secret); e != nil {
		return nil, e
	}
	if e = os.WriteFile(path, []byte(hex.EncodeToString(secret)), 0600); e != nil {
		return nil, e
	}
	return secret, nil
}

// CheckDatabase is a real SQLite/migration smoke check, also callable on-device.
func CheckDatabase(root string) string {
	lifecycle.Lock()
	defer lifecycle.Unlock()
	p := filepath.Join(root, "diagnostic.db")
	db, e := database.Open(p)
	if e != nil {
		return e.Error()
	}
	defer func() {
		database.Checkpoint(db)
		db.Close()
		os.Remove(p)
		os.Remove(p + "-wal")
		os.Remove(p + "-shm")
	}()
	if e = migrations.Up(context.Background(), db); e != nil {
		return e.Error()
	}
	var result string
	if e = db.QueryRow("PRAGMA integrity_check").Scan(&result); e != nil {
		return e.Error()
	}
	if result != "ok" {
		return result
	}
	return ""
}

// PrepareBackup recovers and checkpoints WAL files left by an Android process
// kill before Java copies the databases. The server must be stopped.
func PrepareBackup(root string) string {
	lifecycle.Lock()
	defer lifecycle.Unlock()
	if active != nil {
		return "Stop the server before exporting saves"
	}
	for _, name := range []string{"game.db", "auth.db"} {
		path := filepath.Join(root, name)
		if _, e := os.Stat(path); os.IsNotExist(e) {
			continue
		}
		db, e := database.Open(path)
		if e != nil {
			return e.Error()
		}
		var busy, pages, copied int
		e = db.QueryRow("PRAGMA wal_checkpoint(TRUNCATE)").Scan(&busy, &pages, &copied)
		db.Close()
		if e != nil {
			return e.Error()
		}
		if busy != 0 {
			return "The save is in use. Stop the game, then export again"
		}
	}
	if err := prepareStories(root); err != nil {
		return err.Error()
	}
	return ""
}

// RequestTitle sends the running game back to its title screen on its next
// call, so it signs in again and loads a change made beside it (its save, the
// master data, the calendar). See interceptor.ReturnToTitle.
func RequestTitle() { interceptor.RequestTitle() }
