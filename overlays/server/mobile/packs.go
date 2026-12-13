package mobile

import (
	"encoding/json"
	"os"
	"path/filepath"
	"regexp"
	"runtime"
	"slices"
	"sort"
	"sync"

	"lunar-tear/server/internal/service"
	"lunar-tear/server/internal/translation"
)

// Texture packs, as Pod Programs works with them (Pod Programs › Texture
// packs). Everything the page does goes through Packs: one JSON request, one
// JSON answer, the same on a phone (the bridge) and beside bunker-server on a
// computer (its control endpoint). The packs themselves are read by the
// server as it starts (internal/translation/textures.go); the page stops the
// server around a change, as it does around any other.
//
// Requests: {"op":"list"}, {"op":"enable","id","on"}, {"op":"move","id","by"}
// (by -1: one place earlier among the packs switched on, 1: one later; the
// later of two packs that replace the same file is the one used),
// {"op":"remove","id"}, and the import's (packs_import.go). "list" also answers "staged": the pack
// an import that stopped left unfinished ({"id","size"}), or null. Every answer has "ok"; a refusal is
// {"ok":false,"error":{"code","detail"}}, and the page puts the code in words.

var packsMu sync.Mutex // one request at a time changes the packs' folder

var packIDName = regexp.MustCompile(`^[a-z0-9-]{1,40}$`)

type packFault struct {
	Code   string `json:"code"`
	Detail string `json:"detail"`
}

type packRequest struct {
	Op     string `json:"op"`
	ID     string `json:"id"`
	On     bool   `json:"on"`
	By     int    `json:"by"`
	URL    string `json:"url"`
	Path   string `json:"path"`
	Delete bool   `json:"delete"`
}

type packBuild struct {
	Platform string `json:"platform"`
	State    string `json:"state"` // "ok", "wrong_game_files", "wrong_platform" (no game files of it here), "broken"
}

type packInfo struct {
	ID      string      `json:"id"`
	Name    string      `json:"name"`
	Version string      `json:"version"`
	About   string      `json:"about"`
	Scale   int         `json:"scale"`
	Size    uint64      `json:"size"`
	On      bool        `json:"on"`
	Builds  []packBuild `json:"builds"`
}

func packAnswer(v map[string]any) string {
	v["ok"] = true
	data, _ := json.Marshal(v)
	return string(data)
}

func packRefusal(code, detail string) string {
	data, _ := json.Marshal(map[string]any{"ok": false, "error": packFault{code, detail}})
	return string(data)
}

// Packs answers one texture-pack request from Pod Programs. It works whether
// or not the server is running.
func Packs(assetRoot, request string) string {
	var r packRequest
	if json.Unmarshal([]byte(request), &r) != nil {
		return packRefusal("bad_request", "")
	}
	root := filepath.Join(assetRoot, translation.TexturePacksDir)
	switch r.Op {
	case "list":
		packsMu.Lock()
		defer packsMu.Unlock()
		return packAnswer(map[string]any{"packs": listPacks(assetRoot, root), "memory": physicalMemory(), "import": importState(), "staged": stagedPack(root)})
	case "enable":
		packsMu.Lock()
		defer packsMu.Unlock()
		return enablePack(assetRoot, root, r.ID, r.On)
	case "move":
		packsMu.Lock()
		defer packsMu.Unlock()
		return movePack(root, r.ID, r.By)
	case "remove":
		packsMu.Lock()
		defer packsMu.Unlock()
		return removePack(assetRoot, root, r.ID)
	}
	if answer, ok := importRequest(assetRoot, root, r); ok {
		return answer
	}
	return packRefusal("bad_request", r.Op)
}

// gameLists is this server's game files by platform: a phone's own
// platform's; on a computer Android's (revisions/0/android, else revisions/0)
// and iOS's (revisions/0/ios), as the server's translators find them
// (platforms.go). Each is the path of a list.bin.
func gameLists(assetRoot string) map[string]string {
	zero := filepath.Join(assetRoot, "assets", "revisions", "0")
	lists := map[string]string{}
	add := func(platform string, trees ...string) {
		for _, tree := range trees {
			if hasList(tree) {
				lists[platform] = filepath.Join(tree, "list.bin")
				return
			}
		}
	}
	switch devicePlatform {
	case 0:
		add("android", filepath.Join(zero, "android"), zero)
		add("ios", filepath.Join(zero, "ios"))
	default:
		platform := "android"
		if runtime.GOOS == "ios" {
			platform = "ios"
		}
		add(platform, filepath.Join(zero, platform), zero)
	}
	return lists
}

// packFits tells each installed build's state, reading each platform's list
// once and only when a pack of that platform is there.
type packFits struct {
	lists map[string]string
	read  map[string]*translation.GameList
}

func newPackFits(assetRoot string) *packFits {
	return &packFits{lists: gameLists(assetRoot), read: map[string]*translation.GameList{}}
}

func (f *packFits) state(p *translation.TexturePack) string {
	if p.Bundles == nil {
		return "broken"
	}
	path, ok := f.lists[p.Platform]
	if !ok {
		return "wrong_platform"
	}
	list, ok := f.read[p.Platform]
	if !ok {
		list, _ = translation.ReadGameList(path, p.Platform)
		f.read[p.Platform] = list
	}
	if list == nil || p.Fits(list) != nil {
		return "wrong_game_files"
	}
	return "ok"
}

// listPacks is the packs here: those switched on in their order, then the rest by id.
func listPacks(assetRoot, root string) []packInfo {
	fits := newPackFits(assetRoot)
	byID := map[string]*packInfo{}
	var ids []string
	for _, p := range translation.InstalledPacks(root) {
		info := byID[p.ID]
		if info == nil {
			info = &packInfo{ID: p.ID, Name: p.ID}
			byID[p.ID] = info
			ids = append(ids, p.ID)
		}
		if p.Bundles != nil && info.Scale == 0 { // the first build that reads names the pack
			info.Name, info.Version, info.About, info.Scale, info.Size = p.Name, p.Version, p.About, p.Scale, p.Size()
		}
		info.Builds = append(info.Builds, packBuild{p.Platform, fits.state(p)})
	}
	sort.Strings(ids)
	packs := []packInfo{}
	for _, id := range translation.ReadEnabled(root) {
		if info := byID[id]; info != nil && !info.On {
			info.On = true
			packs = append(packs, *info)
		}
	}
	for _, id := range ids {
		if !byID[id].On {
			packs = append(packs, *byID[id])
		}
	}
	return packs
}

// buildsOf is the installed builds of one pack.
func buildsOf(root, id string) []*translation.TexturePack {
	var builds []*translation.TexturePack
	if !packIDName.MatchString(id) {
		return nil
	}
	for _, p := range translation.InstalledPacks(root) {
		if p.ID == id {
			builds = append(builds, p)
		}
	}
	return builds
}

func enablePack(assetRoot, root, id string, on bool) string {
	builds := buildsOf(root, id)
	if len(builds) == 0 {
		return packRefusal("unknown_pack", id)
	}
	if importingID() == id {
		return packRefusal("busy", id)
	}
	enabled := translation.ReadEnabled(root)
	was := false
	var others []string
	for _, e := range enabled {
		if e == id {
			was = true
		} else {
			others = append(others, e)
		}
	}
	if on == was {
		return packAnswer(map[string]any{"changed": false})
	}
	if on {
		fits, fit := newPackFits(assetRoot), false
		for _, p := range builds {
			fit = fit || fits.state(p) == "ok"
		}
		if !fit {
			return packRefusal("does_not_fit", id)
		}
		others = append(enabled, id)
	}
	if err := translation.WriteEnabled(root, others); err != nil {
		return packRefusal("failed", err.Error())
	}
	return packAnswer(map[string]any{"changed": true})
}

// movePack moves a pack switched on one place earlier (by -1) or later (by 1)
// in the order the packs apply: where two replace the same file, the later
// one's is used. At either end nothing changes.
func movePack(root, id string, by int) string {
	if by != -1 && by != 1 {
		return packRefusal("bad_request", "move")
	}
	if len(buildsOf(root, id)) == 0 {
		return packRefusal("unknown_pack", id)
	}
	enabled := translation.ReadEnabled(root)
	at := slices.Index(enabled, id)
	if at < 0 {
		return packRefusal("not_on", id)
	}
	to := at + by
	if to < 0 || to >= len(enabled) {
		return packAnswer(map[string]any{"changed": false})
	}
	enabled[at], enabled[to] = enabled[to], enabled[at]
	if err := translation.WriteEnabled(root, enabled); err != nil {
		return packRefusal("failed", err.Error())
	}
	return packAnswer(map[string]any{"changed": true})
}

// deleteBuild removes an installed build: the game's cached copies of its
// files first (service.Forget), since the game would otherwise wait forever
// on a link to a file that is gone, then the folder. A cached copy whose
// bytes a pack that stays switched on also has is pointed at that pack's
// file: the list in force may name it, and the game is not always sent to
// its title screen (a pack that was off, a pack replaced).
func deleteBuild(assetRoot, root, dir string) error {
	staying := map[string][2]string{} // object id -> file, md5; a later pack over an earlier one, as the server serves them
	for _, id := range translation.ReadEnabled(root) {
		for _, p := range buildsOf(root, id) {
			if p.Dir == dir || p.Bundles == nil {
				continue
			}
			for object, b := range p.Bundles {
				staying[object] = [2]string{p.BundlePath(object), b.MD5}
			}
		}
	}
	keep := func(objectID string) (string, string, bool) {
		file, ok := staying[objectID]
		return file[0], file[1], ok
	}
	service.Forget(octoRootFor(assetRoot), translation.PackFiles(dir), dir, keep)
	return os.RemoveAll(dir)
}

func removePack(assetRoot, root, id string) string {
	builds := buildsOf(root, id)
	if len(builds) == 0 {
		return packRefusal("unknown_pack", id)
	}
	if importingID() == id {
		return packRefusal("busy", id)
	}
	wasOn := false
	var others []string
	for _, e := range translation.ReadEnabled(root) {
		if e == id {
			wasOn = true
		} else {
			others = append(others, e)
		}
	}
	if wasOn {
		if err := translation.WriteEnabled(root, others); err != nil {
			return packRefusal("failed", err.Error())
		}
	}
	// A game last given a list naming this pack's files asks for them as it
	// starts, before it asks for the list: that platform's build keeps its
	// files, no longer listed, until the game takes another list (the
	// translator deletes it then).
	kept := false
	for _, p := range builds {
		var err error
		if slices.Contains(translation.HeldPacks(root, p.Platform), id) {
			kept, err = true, translation.MarkPackRemoved(p.Dir)
		} else {
			err = deleteBuild(assetRoot, root, p.Dir)
		}
		if err != nil {
			return packRefusal("failed", err.Error())
		}
	}
	answer := map[string]any{"was_on": wasOn}
	if kept {
		answer["kept"] = true
	}
	return packAnswer(answer)
}
