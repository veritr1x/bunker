package translation

import (
	"bytes"
	"encoding/json"
	"errors"
	"log"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"time"

	"lunar-tear/server/internal/masterdata/memorydb"
)

// Translator serves the active language pack: list requests get the original
// list.bin with the translated bundles' entries and a higher revision, and
// those bundles are served from their own folder. Everything else, and
// everything while no pack was ever used, passes through untouched.
type Translator struct {
	News                                       *memorydb.MamaNewsMedia // available announcement media, fixed for this run
	japanese                                   bool
	packPath, buildsDir, statePath, statusPath string
	assetsRevision, listPath                   string
	bannersDir, motionsDir                     string
	wantMotions                                []Motion                          // the Story characters mod's (motions.go)
	wantStill                                  []int32                           // its replaced walkers' actor objects (runswitches.go)
	packFile                                   func(name string) ([]byte, error) // a file of the notice pack
	summonImages                               map[string]string
	rebuild                                    Rebuilder
	build                                      buildFunc
	forget                                     func(bundles map[string]string, dir string) // the game's cache, before copies are deleted (UseCache)
	retryDelays                                []time.Duration                             // waits before each retry of a failed build

	mu            sync.Mutex
	ready         bool   // list.bin was read
	listMD5       string // of the original list.bin
	original      uint64 // its revision
	entries       []Entry
	active        bool      // a pack is active
	target        *Manifest // the active pack's finished build
	pending       *Status   // ready, but the game still has the previous list
	served        *Manifest // the build named by the last list served (nil: the originals)
	done          chan struct{}
	rewardsServed bool             // existing object IDs only after serving the patched list
	banners       *Banners         // Bunker's own banners (banners.go), added to every list served
	motions       *Motions         // story motions for the next list
	servedMotions map[string]Entry // controllers, scenes and clips in the last list sent to the game
	// The texture packs switched on (textures.go), for platform's game files.
	platform       string
	texturesDir    string
	textures       *Textures
	texturesServed bool      // the list the game holds names their files
	heldTextures   *Textures // the files of the list the game holds, when other packs are switched on now; until it takes the list
}

// New reads the active pack from <assetRoot>/translation/active.json, keeps
// builds under <assetRoot>/translation/build and the served revision in
// <dataRoot>/translation-state.json. platform ("android" or "ios") picks the
// platform's tree (revisions/0/<platform>/) when it has a list.bin, else the
// shared tree, as the server's own list serving does.
func New(assetRoot, dataRoot, platform string) *Translator {
	assets := filepath.Join(assetRoot, "assets", "revisions", "0")
	if _, err := os.Stat(filepath.Join(assets, platform, "list.bin")); platform != "" && err == nil {
		assets = filepath.Join(assets, platform)
	}
	list := filepath.Join(assets, "list.bin")
	return &Translator{
		packPath:       filepath.Join(assetRoot, "translation", "active.json"),
		buildsDir:      filepath.Join(assetRoot, "translation", "build"),
		bannersDir:     filepath.Join(assetRoot, "translation", "banners"),
		motionsDir:     filepath.Join(assetRoot, "translation", "motions"),
		statePath:      filepath.Join(dataRoot, "translation-state.json"),
		statusPath:     filepath.Join(assetRoot, "translation", "status.json"),
		assetsRevision: assets,
		listPath:       list,
		platform:       packPlatform(platform),
		texturesDir:    filepath.Join(assetRoot, TexturePacksDir), // one folder for every platform's packs
		rebuild:        DefaultRebuilder,
		build:          Build,
		retryDelays:    []time.Duration{30 * time.Second, 2 * time.Minute, 10 * time.Minute},
		done:           make(chan struct{}),
	}
}

// packPlatform is the platform whose texture packs a translator serves: the
// one it was made for, Android's when none was named.
func packPlatform(platform string) string {
	if platform == "" {
		return "android"
	}
	return platform
}

// NewApart is New for iOS on a computer's server beside Android's
// (mobile/platforms.go): the same pack, but its builds, banners, motions,
// list cache and status are kept in <assetRoot>/translation/<platform>/ and
// its served revision in <dataRoot>/translation-state-<platform>.json, so
// neither translator removes or serves the other's.
func NewApart(assetRoot, dataRoot, platform string) *Translator {
	t := New(assetRoot, dataRoot, platform)
	dir := filepath.Join(assetRoot, "translation", platform)
	t.buildsDir = filepath.Join(dir, "build") // and list-cache.json beside it
	t.bannersDir = filepath.Join(dir, "banners")
	t.motionsDir = filepath.Join(dir, "motions")
	t.statusPath = filepath.Join(dir, "status.json")
	t.statePath = filepath.Join(dataRoot, "translation-state-"+platform+".json")
	return t
}

type buildFunc func(assetsRevision string, list []Entry, listMD5 string, pack *Pack, dir string, rebuild Rebuilder) (*Manifest, error)

// UseJapaneseText selects JP's text entries in a shared resource dump before Start.
func (t *Translator) UseJapaneseText() { t.japanese = true }

// Start reads list.bin and the active pack. A pack whose build is not on disk
// yet is built in the background; until then the last served list stays.
func (t *Translator) Start() {
	cache, prefix := "list-cache.json", englishTextPrefix
	if _, err := os.Stat(filepath.Join(t.assetsRevision, "assetbundle", "text", "en")); errors.Is(err, os.ErrNotExist) {
		if ja, err := os.Stat(filepath.Join(t.assetsRevision, "assetbundle", "text", "ja")); err == nil && ja.IsDir() {
			t.japanese = true
		}
	}
	if t.japanese {
		cache, prefix = "list-cache-ja.json", japaneseTextPrefix
	}
	info, err := readListInfo(t.listPath, filepath.Join(filepath.Dir(t.buildsDir), cache), prefix)
	if err != nil {
		log.Printf("[Translation] off: %v", err)
		close(t.done)
		return
	}
	t.original, t.entries, t.listMD5 = info.Revision, info.Entries, info.MD5
	t.ready = true
	if b, err := buildBanners(t.assetsRevision, t.listPath, t.listMD5, t.bannersDir, t.packFile, t.summonImages); err != nil {
		log.Printf("[Banners] off: %v", err)
	} else {
		t.banners = b
		t.rewardsServed = b != nil && strings.Contains(t.storedState(), bannerMark+b.ID)
	}
	t.News = t.newsMedia(info.News)
	// The running game can still request the previous character's clips
	// while returning to title. A new build may replace motions.json.
	heldID := t.storedID(motionMark)
	t.servedMotions = heldMotions(t.motionsDir, heldID)
	if m, err := buildMotions(t.assetsRevision, t.listPath, t.listMD5, t.motionsDir, t.wantMotions, t.wantStill); err != nil {
		log.Printf("[Motions] off: %v", err)
	} else if m != nil {
		t.motions = m
		if m.ID == heldID {
			t.servedMotions = m.Entries
		}
	}
	if x, err := buildTextures(t.texturesDir, t.platform, t.listPath); err != nil {
		log.Printf("[Textures] off: %v", err)
	} else if x != nil {
		t.textures = x
		t.texturesServed = strings.Contains(t.storedState(), textureMark+x.ID)
	}
	if !t.texturesServed {
		t.heldTextures = heldTextures(t.texturesDir, t.platform, t.listPath, t.storedID(textureMark))
	}
	t.dropRemovedPacks()
	if id := t.storedFingerprint(); id != "" {
		if m, err := LoadManifest(filepath.Join(t.buildsDir, id)); err == nil && m.ListMD5 == t.listMD5 {
			t.served = m
		}
	}
	pack, err := t.loadPack()
	if err != nil {
		log.Printf("[Translation] pack not used: %v", err)
		s := packStatus("failed", nil)
		s.Error = err.Error()
		t.setStatus(s)
	} else if pack == nil {
		t.setStatus(packStatus("off", nil))
	}
	if pack == nil {
		t.cleanup()
		close(t.done)
		return
	}
	t.active = true
	pack.japanese = t.japanese
	id := pack.buildID(t.listMD5)
	if m, err := LoadManifest(filepath.Join(t.buildsDir, id)); err == nil {
		t.markReady(pack, m, 0)
		t.cleanup()
		close(t.done)
		return
	}
	log.Printf("[Translation] building %s (%d texts, %d left out)", pack.Language, len(pack.Game), pack.Dropped)
	t.setStatus(packStatus("building", pack))
	go func() {
		defer close(t.done)
		for attempt := 1; ; attempt++ {
			m, err := t.build(t.assetsRevision, t.entries, t.listMD5, pack, filepath.Join(t.buildsDir, id), t.rebuild)
			if err == nil {
				log.Printf("[Translation] %s ready: %d bundles, %d kept in the original language", pack.Language, len(m.Entries), len(m.Skipped))
				t.mu.Lock()
				t.markReady(pack, m, attempt)
				t.mu.Unlock()
				t.cleanup()
				return
			}
			log.Printf("[Translation] build failed (attempt %d): %v", attempt, err)
			s := packStatus("failed", pack)
			s.Attempts, s.Error = attempt, err.Error()
			t.setStatus(s)
			if attempt > len(t.retryDelays) {
				return // the last served list stays; the next start tries again
			}
			time.Sleep(t.retryDelays[attempt-1])
			s.State = "building"
			t.setStatus(s)
		}
	}()
}

// Before serving starts, or under mu. A finished build only takes effect
// when the game requests its list. Asset requests must follow the old list until then.
func (t *Translator) markReady(pack *Pack, m *Manifest, attempts int) {
	t.target = m
	s := readyStatus(pack, m, attempts)
	if t.served == nil || t.served.ID != m.ID {
		s.PendingList = true
		t.pending = &s
	}
	t.setStatus(s)
}

func readyStatus(pack *Pack, m *Manifest, attempts int) Status {
	s := packStatus("ready", pack)
	s.Bundles, s.Skipped, s.Attempts = len(m.Entries), m.Skipped, attempts
	return s
}

// bannerMark joins a build's fingerprint and the banners' in the state file.
const bannerMark = "+banners:"

// UseNoticePack gives the notice pack's files to the banners (before Start).
func (t *Translator) UseNoticePack(file func(name string) ([]byte, error)) { t.packFile = file }

// UseSummonImages supplies the open JP-only summons' notice artwork before Start.
func (t *Translator) UseSummonImages(images map[string]string) { t.summonImages = images }

// wait returns once Start's build, if any, has finished.
func (t *Translator) wait() { <-t.done }

func (t *Translator) loadPack() (*Pack, error) {
	if _, err := os.Stat(t.packPath); errors.Is(err, os.ErrNotExist) {
		return nil, nil
	}
	return LoadPack(t.packPath)
}

// UseMotions asks for the field motions the Story characters mod needs, and for the tower's scripts
// without the run-variation switches of still, the replaced walkers' actor objects (before Start).
func (t *Translator) UseMotions(wants []Motion, still []int32) {
	t.wantMotions, t.wantStill = wants, still
}

// storedState is the fingerprint of the list last served: the build, then a
// mark for each of the banners and the motions it had.
func (t *Translator) storedState() string {
	data, err := os.ReadFile(t.statePath)
	if err != nil {
		return ""
	}
	var s state
	if json.Unmarshal(data, &s) != nil {
		return ""
	}
	return s.Fingerprint
}

// storedID is the marked component of the last list served, or "" if absent.
func (t *Translator) storedID(mark string) string {
	_, rest, found := strings.Cut(t.storedState(), mark)
	if !found {
		return ""
	}
	id, _, _ := strings.Cut(rest, "+") // motionMark may follow
	return id
}

// servedTextures is the packs' files a game asking for a bundle is given:
// those of the list it holds. The caller holds t.mu.
func (t *Translator) servedTextures() *Textures {
	if t.texturesServed {
		return t.textures
	}
	return t.heldTextures
}

// dropRemovedPacks deletes the packs the player removed whose files no list
// the game holds names any more, the game's cached copies first (UseCache).
func (t *Translator) dropRemovedPacks() {
	held := map[string]bool{}
	for _, id := range HeldPacks(t.texturesDir, t.platform) {
		held[id] = true
	}
	dirs, _ := os.ReadDir(t.texturesDir)
	for _, d := range dirs {
		id, ok := strings.CutSuffix(d.Name(), "."+t.platform)
		dir := filepath.Join(t.texturesDir, d.Name())
		if !ok || !d.IsDir() || held[id] || !packRemoved(dir) {
			continue
		}
		if t.forget != nil {
			t.forget(PackFiles(dir), dir)
		}
		if err := os.RemoveAll(dir); err != nil {
			log.Printf("[Textures] a removed pack could not be deleted: %v", err)
		}
	}
}

func (t *Translator) storedFingerprint() string {
	s := t.storedState()
	if strings.HasPrefix(s, "none:") {
		return ""
	}
	build, _, _ := strings.Cut(s, "+") // bannerMark, motionMark
	return build
}

// UseCache gives the game's download cache a say before the server deletes
// copies of bundles it may have served (before Start). forget is handed the
// copies going, object id to md5, and the folder they are in (service.Forget):
// the game's cache links to the server's copies, and a link to a deleted one
// left the game waiting forever on a bundle whose bytes, and so md5, two
// builds shared.
func (t *Translator) UseCache(forget func(bundles map[string]string, dir string)) { t.forget = forget }

// cleanup removes builds other than the target and the one last served. The
// cache is told of each finished build first (UseCache).
func (t *Translator) cleanup() {
	t.mu.Lock()
	keep := map[string]bool{}
	for _, m := range []*Manifest{t.target, t.served} {
		if m != nil {
			keep[m.ID] = true
		}
	}
	t.mu.Unlock()
	dirs, _ := os.ReadDir(t.buildsDir)
	for _, d := range dirs {
		if keep[d.Name()] {
			continue
		}
		dir := filepath.Join(t.buildsDir, d.Name())
		if m, err := LoadManifest(dir); err == nil && t.forget != nil && len(m.Entries) > 0 {
			going := make(map[string]string, len(m.Entries))
			for id, e := range m.Entries {
				going[id] = e.MD5
			}
			t.forget(going, dir)
		}
		os.RemoveAll(dir)
	}
}

func isListPath(path string) bool {
	return strings.HasPrefix(path, "/v1/list/") || (strings.HasPrefix(path, "/v2/") && strings.Contains(path, "/list/"))
}

// requestedRevision is the revision the game last stored, the list request's
// last path segment (/v1/list/<version>/<revision>); 0 when there is none.
func requestedRevision(path string) uint64 {
	n, err := strconv.ParseUint(path[strings.LastIndex(path, "/")+1:], 10, 64)
	if err != nil {
		return 0
	}
	return n
}

// octoObject reads the id from …/unso-<v>-{assetbundle|resources}/<id>.
func octoObject(path string) (id string, resource bool) {
	parts := strings.Split(strings.Trim(path, "/"), "/")
	for i, p := range parts {
		if strings.HasPrefix(p, "unso-") && i+1 < len(parts) {
			if strings.HasSuffix(p, "-assetbundle") {
				return parts[i+1], false
			}
			if strings.HasSuffix(p, "-resources") {
				return parts[i+1], true
			}
		}
	}
	return "", false
}

type captureWriter struct {
	header http.Header
	status int
	body   bytes.Buffer
}

func (c *captureWriter) Header() http.Header         { return c.header }
func (c *captureWriter) WriteHeader(status int)      { c.status = status }
func (c *captureWriter) Write(b []byte) (int, error) { return c.body.Write(b) }

// Wrap serves list and asset requests for the translation and passes the rest to next.
func (t *Translator) Wrap(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if isListPath(r.URL.Path) {
			if t.serveList(w, r, next) {
				t.cleanup() // the build the game held before is not needed any more
			}
			t.dropRemovedPacks() // nor a removed pack the list just given does not name
			return
		}
		if id, resource := octoObject(r.URL.Path); id != "" {
			if resource {
				if b := t.banners; b != nil && b.Tags != nil && b.Tags.ObjectID == id {
					http.ServeFile(w, r, filepath.Join(t.bannersDir, b.ID, "tag.txt"))
					return
				}
			} else if t.serveAsset(w, r, id) {
				return
			}
		}
		next.ServeHTTP(w, r)
	})
}

// choose is the build the next list names: the active pack's when finished,
// the last served while it is being built, else none (the originals).
func (t *Translator) choose() *Manifest {
	switch {
	case !t.active:
		return nil
	case t.target != nil:
		return t.target
	default:
		return t.served
	}
}

// serveList answers a list request; it reports whether the build the game
// holds changed (so builds no list names any more can go).
func (t *Translator) serveList(w http.ResponseWriter, r *http.Request, next http.Handler) (changed bool) {
	t.mu.Lock()
	defer t.mu.Unlock()
	if !t.ready {
		next.ServeHTTP(w, r)
		return false
	}
	m := t.choose()
	requested := requestedRevision(r.URL.Path)
	if _, err := os.Stat(t.statePath); m == nil && t.banners == nil && t.motions == nil && t.textures == nil && errors.Is(err, os.ErrNotExist) && requested <= t.original {
		next.ServeHTTP(w, r) // never translated: the list as it always was
		return false
	}
	c := &captureWriter{header: http.Header{}, status: http.StatusOK}
	next.ServeHTTP(c, r)
	body := c.body.Bytes()
	if c.status == http.StatusOK {
		fingerprint, changes, added := "none:"+t.listMD5, map[string]Entry(nil), [][]byte(nil)
		if m != nil {
			fingerprint, changes = m.ID, m.Entries
		}
		var tags *Entry
		if t.banners != nil {
			// Never "none:": a list with banners must go above the game's.
			fingerprint = strings.TrimPrefix(fingerprint, "none:") + bannerMark + t.banners.ID
			added = t.banners.Added
			tags = t.banners.Tags
		}
		if t.textures != nil {
			fingerprint = strings.TrimPrefix(fingerprint, "none:") + textureMark + t.textures.ID
			// The packs' files, with the language pack's laid over them: a
			// bundle the language pack rebuilt stays the language pack's.
			all := make(map[string]Entry, len(changes)+len(t.textures.Entries))
			for id, e := range t.textures.Entries {
				all[id] = e
			}
			for id, e := range changes {
				all[id] = e
			}
			changes = all
		}
		if b := t.banners; b != nil && len(b.Rewards) > 0 {
			// Custom packs have priority over built-in item art.
			all := make(map[string]Entry, len(changes)+len(b.Rewards))
			for id, e := range b.Rewards {
				all[id] = e
			}
			for id, e := range changes {
				all[id] = e
			}
			changes = all
		}
		var deps map[string][]uint64
		if t.motions != nil {
			fingerprint = strings.TrimPrefix(fingerprint, "none:") + motionMark + t.motions.ID
			all := make(map[string]Entry, len(changes)+len(t.motions.Entries))
			for id, e := range changes {
				all[id] = e
			}
			for id := range t.motions.Deps { // the controllers; the clips' entries are added
				all[id] = t.motions.Entries[id]
			}
			changes, deps = all, t.motions.Deps
			added = append(append([][]byte(nil), added...), t.motions.Added...)
		}
		revision, err := ServedRevision(t.statePath, t.original, requested, fingerprint)
		if err == nil {
			var out []byte
			if out, err = patchList(body, revision, changes, deps, added, tags); err == nil {
				body = out
				changed = t.served != m
				t.served = m
				if t.pending != nil && m == t.target {
					t.pending.PendingList = false
					t.setStatus(*t.pending)
					t.pending = nil
				}
				t.rewardsServed = t.banners != nil
				t.servedMotions = nil
				if t.motions != nil {
					t.servedMotions = t.motions.Entries
				}
				t.texturesServed = t.textures != nil
				t.heldTextures = nil // the game holds this list now
				var packs []string
				if t.textures != nil {
					packs = t.textures.Packs
				}
				if err := writeHeld(t.texturesDir, t.platform, packs); err != nil {
					log.Printf("[Textures] the packs of the list given could not be saved: %v", err)
				}
				log.Printf("[Translation] list revision %d, %d translated bundles", revision, len(changes))
			}
		}
		if err != nil {
			log.Printf("[Translation] list served unchanged: %v", err)
		}
	}
	for k, v := range c.header {
		w.Header()[k] = v
	}
	w.Header().Set("Content-Length", strconv.Itoa(len(body)))
	w.WriteHeader(c.status)
	w.Write(body)
	return changed
}

// File is the translated copy of an asset bundle that the list the game holds
// names, with its md5, so OctoLinks can link the game's download to it.
func (t *Translator) File(objectID string) (path, md5 string, ok bool) {
	t.mu.Lock()
	defer t.mu.Unlock()
	if m := t.served; m != nil {
		if e, found := m.Entries[objectID]; found {
			return filepath.Join(t.buildsDir, m.ID, objectID+".assetbundle"), e.MD5, true
		}
	}
	if b := t.banners; b != nil {
		if e, found := b.Entries[objectID]; found {
			return filepath.Join(t.bannersDir, b.ID, objectID+".assetbundle"), e.MD5, true
		}
	}
	if e, found := t.servedMotions[objectID]; found {
		return filepath.Join(t.motionsDir, e.MD5+".assetbundle"), e.MD5, true
	}
	// Last, as in the list: the language pack's and the motions' entries are laid over the packs'.
	if x := t.servedTextures(); x != nil {
		if e, found := x.Entries[objectID]; found {
			return x.Files[objectID], e.MD5, true
		}
	}
	if b := t.banners; b != nil && t.rewardsServed {
		if e, ok := b.Rewards[objectID]; ok {
			return filepath.Join(t.bannersDir, b.ID, objectID+".assetbundle"), e.MD5, true
		}
	}
	return "", "", false
}

// serveAsset sends a translated bundle named by the list the game holds (the
// last one served); false when that list names the original. A finished build
// the game has not been given a list for yet is never served: its bytes would
// not match the size, CRC and md5 the game expects.
func (t *Translator) serveAsset(w http.ResponseWriter, r *http.Request, id string) bool {
	t.mu.Lock()
	var dir, file string
	name := id
	if m := t.served; m != nil {
		if _, ok := m.Entries[id]; ok {
			dir = filepath.Join(t.buildsDir, m.ID)
		}
	}
	if e, ok := t.servedMotions[id]; dir == "" && ok {
		dir, name = t.motionsDir, e.MD5
	}
	// A banner's object id names its bytes, so a game asking for it was given a list naming them.
	if b := t.banners; dir == "" && b != nil {
		if _, ok := b.Entries[id]; ok {
			dir = filepath.Join(t.bannersDir, b.ID)
		}
	}
	// A texture pack's file, where the list names none of the above for the object.
	if x := t.servedTextures(); dir == "" && x != nil {
		file = x.Files[id]
	}
	if b := t.banners; dir == "" && file == "" && b != nil && t.rewardsServed {
		if _, ok := b.Rewards[id]; ok {
			dir = filepath.Join(t.bannersDir, b.ID)
		}
	}
	t.mu.Unlock()
	if file == "" {
		if dir == "" {
			return false
		}
		file = filepath.Join(dir, name+".assetbundle")
	}
	f, err := os.Open(file)
	if err != nil {
		return false
	}
	defer f.Close()
	info, err := f.Stat()
	if err != nil {
		return false
	}
	w.Header().Set("Content-Type", "application/octet-stream")
	http.ServeContent(w, r, id+".assetbundle", info.ModTime(), f)
	return true
}
