package translation

import (
	"bytes"
	"crypto/md5"
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"hash/crc32"
	"log"
	"math"
	"os"
	"path/filepath"
	"slices"
	"sort"
	"strings"
)

// Field motions for the Story characters mod (Pod Programs > Mods > World).
//
// On the story's maps and in the Cage a 3D model moves with its own family's
// controller, 3d)motion)<family>)tw01_<family>_ac)tw01_<family>_ac: the idle,
// walk, run, turn, jump and climb states and the clips they play. Characters
// the story never walks (2B, 9S, A2 and other guests) have only the empty
// template there, so their model stands in a T-pose. The body bones of every
// character share their names, so another family's clips move them: a family
// without field motions is given the controller of the protagonist it stands
// in for, under its own name, and that controller's clips as dependencies.
//
// The built bundle is the donor's with the bundle's own record renamed (the
// game loads the controller by the path the record lists; with the donor's it
// waits forever) and its file named as the family's own (two loaded bundles
// may not share a file name, and the donor's is loaded too when the donor
// walks in the same scene). Nothing else changes.

// Motion asks for Family's field-motion controller to be Donor's ("ch001",
// "ch020"). Model and DonorModel are the two models ("ch001003", "ch004001"),
// by whose hip heights the motions are scaled (motionclips.go); without them
// the donor's clips are played as they are.
//
// A want is for both of a donor's uses unless it says otherwise: the family's
// controller (how it stands, walks and runs: NoScenes asks for this alone),
// and the story's scenes that play the donor's clips, which are served with
// copies at the model's size (NoController asks for this alone: the family
// walks like someone else, or with motions of its own). With both it is for
// neither: only for Model to fit where Donor's models do (motiongaps.go).
type Motion struct {
	Family, Donor, Model, DonorModel string
	NoController, NoScenes           bool
}

func (w Motion) bodyAlone() bool { return w.NoController && w.NoScenes }

// Motions are the built controllers: their list entries by object id (the
// family's own controller's, whose bytes they replace) and each one's
// dependencies, the donor's (entry numbers of list.bin).
type Motions struct {
	ID    string   `json:"id"`    // names the bundles built: the same ones, the same list
	Key   string   `json:"key"`   // names what they were built from and for
	Added [][]byte `json:"added"` // the scaled clips' entries, added to the list (whole entries)

	Entries map[string]Entry    `json:"entries"`
	Deps    map[string][]uint64 `json:"deps"`
}

const (
	motionVersion    = "9"
	motionMark       = "+motions:"
	assetBundleClass = 142
	entryDependency  = 8
	fieldClipMark    = ")anim_tw_" // a field-motion clip: 3d)motion)<family>)general)anim_tw_<family>_<move>
)

func motionPath(family string) string {
	return "3d)motion)" + family + ")tw01_" + family + "_ac)tw01_" + family + "_ac"
}

// rewriteObjects passes the objects of class through edit and lays every
// object out again (as rewriteTextAssets does). It reports how many changed.
func rewriteObjects(sf []byte, class int32, edit func(body []byte, order binary.ByteOrder) ([]byte, error)) ([]byte, int, error) {
	dataOffset, order, objects, err := objectTable(sf)
	if err != nil {
		return nil, 0, err
	}
	sort.Slice(objects, func(i, j int) bool { return objects[i].start < objects[j].start })
	out := bytes.Clone(sf[:dataOffset])
	changed := 0
	for _, o := range objects {
		body := sf[dataOffset+o.start : dataOffset+o.start+o.size]
		if o.classID == class {
			if body, err = edit(body, order); err != nil {
				return nil, 0, err
			}
			changed++
		}
		for (len(out)-dataOffset)%8 != 0 {
			out = append(out, 0)
		}
		order.PutUint32(out[o.at:], uint32(len(out)-dataOffset))
		order.PutUint32(out[o.at+4:], uint32(len(body)))
		out = append(out, body...)
	}
	binary.BigEndian.PutUint32(out[4:], uint32(len(out)))
	return out, changed, nil
}

func putString(b *bytes.Buffer, order binary.ByteOrder, s string) {
	binary.Write(b, order, uint32(len(s)))
	b.WriteString(s)
	b.Write(make([]byte, (4-b.Len()%4)%4))
}

// renameAssetBundle renames an AssetBundle object: its name, the paths its
// container lists and its bundle name each go through rename; the rest is kept.
//
//	string m_Name
//	PPtr m_PreloadTable[]           (12 bytes each)
//	pair m_Container[]              (string path, int preloadIndex, int preloadSize, PPtr asset)
//	AssetInfo m_MainAsset           (20 bytes)
//	uint m_RuntimeCompatibility
//	string m_AssetBundleName
//	…
func renameAssetBundle(body []byte, order binary.ByteOrder, rename func(string) string) ([]byte, error) {
	r := &byteReader{b: body}
	str := func() string {
		s := string(r.take(int(r.u32(order))))
		r.align(4)
		return s
	}
	var out bytes.Buffer
	putString(&out, order, rename(str()))
	preload := r.count(order, 12)
	binary.Write(&out, order, uint32(preload))
	out.Write(r.take(preload * 12))
	paths := r.count(order, 24)
	binary.Write(&out, order, uint32(paths))
	for i := 0; i < paths && r.err == nil; i++ {
		putString(&out, order, rename(str()))
		out.Write(r.take(20))
	}
	out.Write(r.take(20 + 4))
	putString(&out, order, rename(str()))
	if r.err != nil || r.p > len(body) {
		return nil, errors.New("unreadable AssetBundle object")
	}
	out.Write(body[r.p:])
	return out.Bytes(), nil
}

// buildMotion is the donor's controller bundle (rawDonor, masked as
// donorPath) as family's: masked as path, its file named as rawOwn's (the
// family's own controller bundle). crc is list.bin's.
// files names the clips' files the controller is to play instead of the
// donor's: (the donor's file, the family's copy). fills are the states it
// leaves empty that are to play something, rests the ones it is not to report
// (motiongaps.go). A family that keeps its own controller is its own donor.
func buildMotion(rawDonor, rawOwn []byte, donorPath, path, donor, family string, files [][2]string, fills []gapFill, rests []uint32) (out []byte, crc uint32, err error) {
	b, err := loneFile(rawDonor, donorPath)
	if err != nil {
		return nil, 0, fmt.Errorf("%s: %w", donorPath, err)
	}
	own, err := loneFile(rawOwn, path)
	if err != nil {
		return nil, 0, fmt.Errorf("%s: %w", path, err)
	}
	renamed := false
	data, n, err := rewriteObjects(b.nodes[0].data, assetBundleClass, func(body []byte, order binary.ByteOrder) ([]byte, error) {
		return renameAssetBundle(body, order, func(s string) string {
			to := strings.ReplaceAll(s, donor, family)
			renamed = renamed || to != s || donor == family && strings.Contains(s, donor)
			return to
		})
	})
	if err != nil {
		return nil, 0, fmt.Errorf("%s: %w", donorPath, err)
	}
	if n != 1 || !renamed {
		return nil, 0, fmt.Errorf("%s: %d bundle records, none named for %s", donorPath, n, donor)
	}
	for _, f := range files {
		if len(f[0]) != len(f[1]) || !bytes.Contains(data, []byte(f[0])) {
			return nil, 0, fmt.Errorf("%s does not play the clip file %s", donorPath, f[0])
		}
		data = bytes.ReplaceAll(data, []byte(f[0]), []byte(f[1]))
	}
	if len(fills)+len(rests) > 0 {
		if data, err = fitController(data, fills, rests); err != nil {
			return nil, 0, fmt.Errorf("%s: %w", donorPath, err)
		}
	}
	b.nodes[0].data, b.nodes[0].name = data, own.nodes[0].name
	bundle, err := writeNodes(b)
	if err != nil {
		return nil, 0, err
	}
	marker := rawOwn[0]
	if marker != 0x31 && marker != 0x32 {
		marker = 0x32
	}
	return Mask(bundle, path, marker), crc32.ChecksumIEEE(data), nil
}

type listedMotion struct {
	objectID string
	deps     []uint64
}

// listedMotions reads the controllers' entries from list.bin (by path) and
// whether each has field-motion clips among its dependencies.
func listedMotions(list []byte, paths map[string]bool) (found map[string]listedMotion, moves map[string]bool, err error) {
	found, moves = map[string]listedMotion{}, map[string]bool{}
	owner := map[uint64][]string{} // dependency's entry number -> the controllers that name it
	err = walkFields(list, func(f protoField) bool {
		if f.number != listBundleField || f.wire != 2 {
			return true
		}
		e, ok := parseEntry(f.bytes)
		if !ok || !paths[e.Path] {
			return true
		}
		m := listedMotion{objectID: e.ObjectID}
		walkFields(f.bytes, func(g protoField) bool {
			if g.number == entryDependency && g.wire == 0 {
				m.deps = append(m.deps, g.varint)
				owner[g.varint] = append(owner[g.varint], e.Path)
			}
			return true
		})
		found[e.Path] = m
		return true
	})
	if err != nil || len(owner) == 0 {
		return found, moves, err
	}
	err = walkFields(list, func(f protoField) bool {
		if f.number != listBundleField || f.wire != 2 {
			return true
		}
		var number uint64
		var path []byte
		walkFields(f.bytes, func(g protoField) bool {
			switch {
			case g.number == entryNumber && g.wire == 0:
				number = g.varint
			case g.number == entryPath && g.wire == 2:
				path = g.bytes
				return false
			}
			return true
		})
		if owners := owner[number]; owners != nil && bytes.Contains(path, []byte(fieldClipMark)) {
			for _, o := range owners {
				moves[o] = true
			}
		}
		return true
	})
	return found, moves, err
}

// hipRatio is how much higher w's model keeps its hips than the donor's (1 when
// either cannot be read), and the model's helper bones.
func hipRatio(assets string, w Motion) (float64, map[uint32]bool) {
	if w.Model == "" || w.DonorModel == "" {
		return 1, nil
	}
	read := func(model string) (float64, map[uint32]bool, error) {
		raw, err := os.ReadFile(bannerBundlePath(assets, skeletonPath(model)))
		if err != nil {
			return 0, nil, err
		}
		return skeleton(raw, skeletonPath(model))
	}
	own, helpers, err := read(w.Model)
	if err != nil {
		log.Printf("[Motions] %s: %v (motions keep %s's size)", w.Model, err, w.Donor)
		return 1, nil
	}
	height := func(model string) (float64, error) { h, _, err := read(model); return h, err }
	donor, err := height(w.DonorModel)
	if err != nil {
		log.Printf("[Motions] %s: %v (motions keep %s's size)", w.DonorModel, err, w.Donor)
		return 1, helpers
	}
	if r := own / donor; r > 0.25 && r < 4 {
		return r, helpers
	}
	return 1, helpers
}

// scaledClipPath names family's copy of a donor's clip; the same path when it is not the donor's field clip.
func scaledClipPath(path, donor, family string) string {
	from, to := ")motion)"+donor+")general)anim_tw_"+donor+"_", ")motion)"+family+")general)anim_tw_"+family+"_from_"+donor+"_"
	return strings.Replace(path, from, to, 1)
}

type listedClip struct {
	path  string
	entry []byte
}

// clipList is what adding clips to the list needs: every field clip's entry
// by number, the object ids in use and the highest number.
type clipList struct {
	byNumber map[uint64]listedClip
	ids      map[string]bool
	top      uint64
	players  []clipPlayer // the bundles that depend on a field clip, in the list's order
}

type clipPlayer struct {
	objectID, path string
	deps           []uint64
}

// clipNumber is the list number of an added clip: its own for good. The game
// knows an entry by its number, and kept asking for the object a number had
// in an earlier list when a later build gave the number to another clip
// ("Failed to download data", 2026-12-01). So a number comes from the clip's
// path and bytes, far above the game files' own numbers and the banners'.
func clipNumber(e Entry, used map[uint64]bool) uint64 {
	sum := sha256.Sum256([]byte(e.Path + ":" + e.MD5))
	n := uint64(1)<<30 | uint64(binary.BigEndian.Uint32(sum[:4]))&(1<<30-1)
	for used[n] {
		n++
	}
	used[n] = true
	return n
}

func readClipList(list []byte) (*clipList, error) {
	c := &clipList{byNumber: map[uint64]listedClip{}, ids: map[string]bool{}}
	var withDeps []clipPlayer
	err := walkFields(list, func(f protoField) bool {
		if f.number != listBundleField || f.wire != 2 {
			return true
		}
		var number uint64
		var path string
		var p clipPlayer
		walkFields(f.bytes, func(g protoField) bool {
			switch {
			case g.number == entryNumber && g.wire == 0:
				number = g.varint
				c.top = max(c.top, number)
			case g.number == entryPath && g.wire == 2:
				path = string(g.bytes)
			case g.number == entryDependency && g.wire == 0:
				p.deps = append(p.deps, g.varint)
			case g.number == entryObjectID && g.wire == 2:
				p.objectID = string(g.bytes)
				c.ids[p.objectID] = true
			}
			return true
		})
		if p.path = path; len(p.deps) > 0 {
			withDeps = append(withDeps, p)
		}
		if strings.Contains(path, fieldClipMark) {
			c.byNumber[number] = listedClip{path, f.bytes}
		}
		return true
	})
	for _, p := range withDeps {
		for _, d := range p.deps {
			if _, clip := c.byNumber[d]; clip {
				c.players = append(c.players, p)
				break
			}
		}
	}
	return c, err
}

// wantedMotions is wants without repeats (a family's first donor stays), sorted.
func wantedMotions(wants []Motion) []Motion {
	seen, out := map[string]bool{}, []Motion(nil)
	for _, w := range wants {
		if w.Family == "" || w.Donor == "" || w.Family == w.Donor || w.NoController || seen[w.Family] {
			continue
		}
		seen[w.Family] = true
		out = append(out, w)
	}
	sort.Slice(out, func(i, j int) bool { return out[i].Family < out[j].Family })
	return out
}

// motionControllers is wantedMotions and the families asked for only in the
// story's scenes: those keep their own controller, which may lack a move.
func motionControllers(wants []Motion) []Motion {
	out := wantedMotions(wants)
	for _, w := range wants {
		if w.NoController && !w.NoScenes && w.Family != "" && w.Donor != "" && !slices.ContainsFunc(out, func(o Motion) bool { return o.Family == w.Family }) {
			out = append(out, Motion{Family: w.Family, Donor: w.Family})
		}
	}
	sort.Slice(out, func(i, j int) bool { return out[i].Family < out[j].Family })
	return out
}

// motionPairs is every (family, donor) of wants once, sorted: each replaced
// protagonist's motions are scaled for the model that stands in for it, also
// when another protagonist's controller is the one the family moves with.
func motionPairs(wants []Motion) []Motion {
	at, out := map[[2]string]int{}, []Motion(nil)
	for _, w := range wants {
		k := [2]string{w.Family, w.Donor}
		if w.Family == "" || w.Donor == "" || w.Family == w.Donor || w.bodyAlone() {
			continue
		}
		if i, seen := at[k]; seen { // asked for twice: for everything either asks for
			out[i].NoController = out[i].NoController && w.NoController
			out[i].NoScenes = out[i].NoScenes && w.NoScenes
			continue
		}
		at[k] = len(out)
		out = append(out, w)
	}
	sort.Slice(out, func(i, j int) bool {
		return out[i].Family < out[j].Family || out[i].Family == out[j].Family && out[i].Donor < out[j].Donor
	})
	return out
}

func donorClipPrefix(donor string) string {
	return "3d)motion)" + donor + ")general)anim_tw_" + donor + "_"
}

// heldMotions looks up the files named by the game's last list. The bundles
// stay on disk by MD5, but building another character overwrites motions.json.
// Keep just the last served index across edits made before the next sign-in.
func heldMotions(dir, id string) map[string]Entry {
	if id == "" {
		return nil
	}
	held := filepath.Join(dir, "held.json")
	for _, path := range []string{held, filepath.Join(dir, "motions.json")} {
		var index struct {
			ID      string           `json:"id"`
			Entries map[string]Entry `json:"entries"`
		}
		data, err := os.ReadFile(path)
		if err != nil || json.Unmarshal(data, &index) != nil || index.ID != id || len(index.Entries) == 0 {
			continue
		}
		for key, entry := range index.Entries {
			if entry.ObjectID != key || !md5Pattern.MatchString(entry.MD5) {
				delete(index.Entries, key)
			}
		}
		if path != held {
			data, err = json.Marshal(index)
			if err == nil {
				err = writeFileAtomic(held, data, 0644)
			}
			if err != nil {
				log.Printf("[Motions] could not keep the last served index: %v", err)
			}
		}
		return index.Entries
	}
	return nil
}

// buildMotions builds what wants asks for into dir and returns it; nil when
// nothing is needed. A build already on disk is used as it is.
//
//   - The tower's scripts are served without the run-variation switches of
//     still, the replaced walkers' actor objects (runswitches.go).
//   - A family without field motions gets its first donor's controller.
//   - Where the model's hips rest at another height than the donor's, the
//     donor's clips are copied at the model's size (motionclips.go), and every
//     bundle that plays them (the controller, the story's scenes) is served
//     with the copies in their place. A family with field motions of its own
//     keeps its controller: only the story's scenes change for it.
//
// Bundles are kept by their md5 and never removed, not even with the mod off.
// The game's download cache links to these files and the game remembers which
// md5 it holds for an object: when a later list names that md5 again (the mod
// turned back on, a choice changed back) the game downloads nothing and loads
// its cached copy. With the file gone it waited for it forever, at "Loading…
// 25%" (2026-12-01).
func buildMotions(assets, listPath, listMD5, dir string, wants []Motion, still []int32) (*Motions, error) {
	pairs := motionPairs(wants)
	bodies, bodiesFor := standInBodies(wants)
	if len(pairs) == 0 && len(still) == 0 && len(bodies) == 0 {
		return nil, nil
	}
	key := motionVersion + ":" + listMD5
	walkers := map[int32]bool{}
	for _, actor := range still {
		walkers[actor] = true
	}
	if len(walkers) > 0 {
		ids := make([]int, 0, len(walkers))
		for actor := range walkers {
			ids = append(ids, int(actor))
		}
		sort.Ints(ids)
		key += fmt.Sprintf(":still=%v", ids)
	}
	paths := map[string]bool{}
	ratios := map[[2]string]float64{}
	helpers := map[string]map[uint32]bool{}
	byDonor := map[string]Motion{}
	for _, w := range pairs {
		r, loose := hipRatio(assets, w)
		if math.Abs(r-1) < minHipScale {
			r = 1
		}
		if helpers[w.Family] == nil {
			helpers[w.Family] = loose // a family's models share their skeleton's bones
		}
		ratios[[2]string{w.Family, w.Donor}] = r
		if _, taken := byDonor[w.Donor]; !taken && !w.NoScenes {
			byDonor[w.Donor] = w // whose model the scenes with this donor's clips now show
		}
		key += fmt.Sprintf(":%s=%s*%.4f/%v/%v", w.Family, w.Donor, r, w.NoController, w.NoScenes)
		paths[motionPath(w.Family)], paths[motionPath(w.Donor)] = true, true
	}
	for _, model := range bodies {
		key += fmt.Sprintf(":%s@%v", model, bodiesFor[model])
	}
	file := func(e Entry) string { return filepath.Join(dir, e.MD5+".assetbundle") }
	if data, err := os.ReadFile(filepath.Join(dir, "motions.json")); err == nil {
		var m Motions
		if json.Unmarshal(data, &m) == nil && m.Key == key && m.ID != "" {
			complete := true
			for _, e := range m.Entries {
				if _, err := os.Stat(file(e)); err != nil {
					complete = false
				}
			}
			if complete {
				return &m, nil
			}
		}
	}
	list, err := os.ReadFile(listPath)
	if err != nil {
		return nil, err
	}
	listed, moves, err := listedMotions(list, paths)
	if err != nil {
		return nil, err
	}
	clips, err := readClipList(list)
	if err != nil {
		return nil, err
	}
	m := &Motions{Key: key, Entries: map[string]Entry{}, Deps: map[string][]uint64{}}
	built := sha256.New()
	save := func(e Entry, out []byte) error {
		if _, err := os.Stat(file(e)); err == nil {
			return nil // the same bytes as an earlier build's: the file stays where it is
		}
		return writeFileAtomic(file(e), out, 0644)
	}
	entryOf := func(id, path string, out []byte, crc uint32) Entry {
		digest := md5.Sum(out)
		return Entry{ObjectID: id, Path: path, Size: uint64(len(out)), CRC: crc, MD5: hex.EncodeToString(digest[:])}
	}

	// The copies of the donors' clips, made as they are asked for.
	type clipCopy struct {
		number uint64
		files  [2]string // the donor's file, the copy's
		ok     bool
	}
	type copyKey struct {
		number uint64
		family string
	}
	copies := map[copyKey]clipCopy{}
	numbers := map[uint64]bool{}
	// copyOf is the copy of a donor's clip for family; for "", for the family the story's scenes now show.
	copyOf := func(number uint64, family string) (clipCopy, error) {
		t, ok := clips.byNumber[number]
		if !ok {
			return clipCopy{}, nil
		}
		var w Motion
		for _, pair := range pairs {
			if strings.HasPrefix(t.path, donorClipPrefix(pair.Donor)) && (pair.Family == family || family == "" && byDonor[pair.Donor].Family == pair.Family && !pair.NoScenes) {
				w = pair
			}
		}
		key := copyKey{number, w.Family}
		if c, done := copies[key]; done {
			return c, nil
		}
		copies[key] = clipCopy{}
		ratio := ratios[[2]string{w.Family, w.Donor}]
		to := scaledClipPath(t.path, w.Donor, w.Family)
		if w.Family == "" || ratio == 0 || to == t.path {
			return clipCopy{}, nil
		}
		raw, err := os.ReadFile(bannerBundlePath(assets, t.path))
		if err != nil {
			log.Printf("[Motions] %s: %v (played at %s's size)", t.path, err, w.Donor)
			return clipCopy{}, nil
		}
		// A scene pair's clips are all copied: the game data names the stand-in's gestures by the copies' names.
		scaled, crc, oldFile, newFile, err := buildScaledClip(raw, t.path, to, float32(ratio), helpers[w.Family], !w.NoScenes)
		if err != nil {
			if !errors.Is(err, errNoHips) {
				log.Printf("[Motions] %s: %v (played at %s's size)", t.path, err, w.Donor)
			}
			return clipCopy{}, nil
		}
		e := entryOf(objectID(scaled, clips.ids), to, scaled, crc)
		if err := save(e, scaled); err != nil {
			return clipCopy{}, err
		}
		c := clipCopy{number: clipNumber(e, numbers), files: [2]string{oldFile, newFile}, ok: true}
		copies[key] = c
		m.Entries[e.ObjectID] = e
		m.Added = append(m.Added, newEntry(t.entry, e, c.number))
		fmt.Fprintf(built, "%s:%s;", e.Path, e.MD5)
		return c, nil
	}
	// withCopies is deps with the clips that have copies replaced by them, and those clips' files.
	withCopies := func(deps []uint64, family string) ([]uint64, [][2]string, error) {
		out, files := append([]uint64(nil), deps...), [][2]string(nil)
		for i, number := range deps {
			c, err := copyOf(number, family)
			if err != nil {
				return nil, nil, err
			}
			if c.ok {
				out[i] = c.number
				files = append(files, c.files)
			}
		}
		return out, files, nil
	}

	// gapsIn are the moves family's stand-ins need and the controller of walk leaves empty: the replaced
	// protagonists', at the model's size; and the resting states it reports that those do not have (motiongaps.go).
	controllers := map[string]*controller{}
	controllerAt := func(family string) (*controller, error) {
		if c, ok := controllers[family]; ok {
			return c, nil
		}
		raw, err := os.ReadFile(bannerBundlePath(assets, motionPath(family)))
		if err != nil {
			return nil, err
		}
		c, err := controllerOf(raw, motionPath(family))
		if err == nil {
			controllers[family] = c
		}
		return c, err
	}
	gapsIn := func(family, walk string) (fills []gapFill, rests []uint32, err error) {
		taken := map[uint32]bool{}
		for _, pair := range pairs {
			if pair.Family != family || pair.NoScenes || !moves[motionPath(pair.Donor)] {
				continue
			}
			own, err := controllerAt(walk)
			if err != nil {
				return nil, nil, err
			}
			protagonist, err := controllerAt(pair.Donor)
			if err != nil {
				return nil, nil, err
			}
			copied := map[string]copiedClip{}
			for _, d := range listed[motionPath(pair.Donor)].deps {
				move, clip := strings.CutPrefix(clips.byNumber[d].path, donorClipPrefix(pair.Donor))
				if !clip {
					continue
				}
				c, err := copyOf(d, family)
				if err != nil {
					return nil, nil, err
				}
				if c.ok {
					copied[c.files[0]] = copiedClip{c.files[1], c.number, pair.Donor, move}
				}
			}
			fills = append(fills, gapsOf(own, protagonist, copied, taken)...)
			rests = append(rests, restsOf(own, protagonist)...)
		}
		slices.Sort(rests) // who stands in for two protagonists finds the same ones twice
		return fills, slices.Compact(rests), nil
	}
	type given struct {
		family, walk string
		fills        []gapFill
	}
	var gave []given // the families given a walk or moves, in the wants' order, for their settings

	for _, w := range motionControllers(wants) { // a family's controller: its own, or its first donor's
		path, donorPath := motionPath(w.Family), motionPath(w.Donor)
		own, ok := listed[path]
		if ok && moves[path] {
			w.Donor, donorPath = w.Family, path // it walks with its own
		}
		donor, donorOK := listed[donorPath]
		switch {
		case !ok || !donorOK:
			log.Printf("[Motions] %s from %s: not in the game files", w.Family, w.Donor)
			continue
		case !moves[donorPath]:
			log.Printf("[Motions] %s from %s: %s has no field motions either", w.Family, w.Donor, w.Donor)
			continue
		}
		fills, rests, err := gapsIn(w.Family, w.Donor)
		if err != nil {
			log.Printf("[Motions] %s: %v (without the moves %s lacks)", w.Family, err, w.Donor)
			fills, rests = nil, nil
		}
		if w.Donor == w.Family && len(fills)+len(rests) == 0 {
			continue
		}
		rawDonor, err := os.ReadFile(bannerBundlePath(assets, donorPath))
		if err != nil {
			log.Printf("[Motions] %s: %v", w.Family, err)
			continue
		}
		rawOwn, err := os.ReadFile(bannerBundlePath(assets, path))
		if err != nil {
			log.Printf("[Motions] %s: %v", w.Family, err)
			continue
		}
		deps, files := donor.deps, [][2]string(nil)
		if w.Donor != w.Family {
			if deps, files, err = withCopies(donor.deps, w.Family); err != nil {
				return nil, err
			}
		}
		out, crc, err := buildMotion(rawDonor, rawOwn, donorPath, path, w.Donor, w.Family, files, fills, rests)
		if err != nil {
			log.Printf("[Motions] %s from %s: %v", w.Family, w.Donor, err)
			continue
		}
		e := entryOf(own.objectID, path, out, crc)
		if err := save(e, out); err != nil {
			return nil, err
		}
		deps = slices.Clone(deps)
		for _, f := range fills {
			if !slices.Contains(deps, f.copy.number) {
				deps = append(deps, f.copy.number)
			}
		}
		if w.Donor != w.Family || len(fills) > 0 {
			gave = append(gave, given{w.Family, w.Donor, fills})
		}
		m.Entries[e.ObjectID], m.Deps[e.ObjectID] = e, deps
		fmt.Fprintf(built, "%s:%s:%v;", e.ObjectID, e.MD5, deps) // in the wants' order, which is sorted
		if w.Donor == w.Family {
			log.Printf("[Motions] %s keeps its field motions (%d moves from who it stands in for)", w.Family, len(fills))
		} else {
			log.Printf("[Motions] %s moves with %s's field motions (%d clips at ×%.3f, %d moves from who it stands in for)", w.Family, w.Donor, len(files), ratios[[2]string{w.Family, w.Donor}], len(fills))
		}
	}

	if len(gave) > 0 { // what the game knows of the moves those controllers have (motiongaps.go)
		settings := map[string]bool{}
		for _, g := range gave {
			settings[settingPath(g.family)] = true
		}
		own, _, err := listedMotions(list, settings)
		if err != nil {
			return nil, err
		}
		for _, g := range gave {
			path := settingPath(g.family)
			setting, ok := own[path]
			if !ok {
				log.Printf("[Motions] %s: not in the game files (%s cannot climb, fall or turn)", path, g.family)
				continue
			}
			out, crc, err := withMovesOf(assets, g.family, g.walk, g.fills)
			if err != nil {
				log.Printf("[Motions] %s: %v (%s cannot climb, fall or turn)", path, err, g.family)
				continue
			}
			e := entryOf(setting.objectID, path, out, crc)
			if err := save(e, out); err != nil {
				return nil, err
			}
			m.Entries[e.ObjectID], m.Deps[e.ObjectID] = e, setting.deps
			fmt.Fprintf(built, "%s:%s;", e.ObjectID, e.MD5)
		}
	}

	if len(bodies) > 0 { // the stand-ins' bodies, no wider than who they stand in for (motiongaps.go)
		paths := map[string]bool{}
		for _, model := range bodies {
			paths[bodyPath(model)] = true
			for _, donor := range bodiesFor[model] {
				for _, look := range storyLooks {
					paths[bodyPath(donor+look)] = true
				}
			}
		}
		own, _, err := listedMotions(list, paths)
		if err != nil {
			return nil, err
		}
		for _, model := range bodies {
			path := bodyPath(model)
			body, ok := own[path]
			if !ok {
				log.Printf("[Motions] %s: not in the game files", path)
				continue
			}
			out, crc, err := narrowed(assets, model, bodiesFor[model], func(path string) bool { _, ok := own[path]; return ok })
			if err != nil {
				log.Printf("[Motions] %s: %v (%s may not fit through)", path, err, model)
				continue
			}
			if out == nil {
				continue
			}
			e := entryOf(body.objectID, path, out, crc)
			if err := save(e, out); err != nil {
				return nil, err
			}
			m.Entries[e.ObjectID], m.Deps[e.ObjectID] = e, body.deps
			fmt.Fprintf(built, "%s:%s;", e.ObjectID, e.MD5)
			log.Printf("[Motions] %s is as wide as %v", model, bodiesFor[model])
		}
	}

	{ // the scenes that play a donor's clips: the same scenes, with the copies
		// Every clip of a replaced protagonist has its copy, played by a scene or not: Pod Programs gives the
		// stand-in the protagonist's gestures under the copies' names (android_story_characters.py), and the
		// game waits forever for a clip the list lacks.
		all := make([]uint64, 0, len(clips.byNumber))
		for number := range clips.byNumber {
			all = append(all, number)
		}
		sort.Slice(all, func(i, j int) bool { return all[i] < all[j] })
		for _, number := range all {
			if _, err := copyOf(number, ""); err != nil {
				return nil, err
			}
		}
		scenes := 0
		for _, ref := range clips.players {
			if paths[ref.path] {
				continue // a controller: a family's own, or built above
			}
			deps, files, err := withCopies(ref.deps, "")
			if err != nil {
				return nil, err
			}
			if len(files) == 0 {
				continue
			}
			raw, err := os.ReadFile(bannerBundlePath(assets, ref.path))
			if err != nil {
				log.Printf("[Motions] %s: %v (played at the story's own size)", ref.path, err)
				continue
			}
			out, crc, err := withClipFiles(raw, ref.path, files)
			if errors.Is(err, errNoClipFiles) {
				continue
			}
			if err != nil {
				log.Printf("[Motions] %s: %v (played at the story's own size)", ref.path, err)
				continue
			}
			e := entryOf(ref.objectID, ref.path, out, crc)
			if err := save(e, out); err != nil {
				return nil, err
			}
			m.Entries[e.ObjectID], m.Deps[e.ObjectID] = e, deps
			fmt.Fprintf(built, "%s:%s:%v;", e.ObjectID, e.MD5, deps)
			scenes++
		}
		log.Printf("[Motions] %d clips at the models' own size, in %d scenes", len(m.Added), scenes)
	}
	if len(walkers) > 0 { // the tower's scripts, without the replaced walkers' run-variation switches (runswitches.go)
		maps := map[string]bool{}
		for _, path := range runSwitchMaps {
			maps[path] = true
		}
		scripts, _, err := listedMotions(list, maps)
		if err != nil {
			return nil, err
		}
		served := 0
		for _, path := range runSwitchMaps {
			script, ok := scripts[path]
			if !ok {
				continue
			}
			source, deps := bannerBundlePath(assets, path), script.deps
			if e, built := m.Entries[script.objectID]; built { // already served with clips at the model's size
				source, deps = file(e), m.Deps[script.objectID]
			}
			raw, err := os.ReadFile(source)
			if err != nil {
				log.Printf("[Motions] %s: %v (its run switches stay)", path, err)
				continue
			}
			out, crc, n, err := withoutRunSwitches(raw, path, walkers)
			if err != nil {
				log.Printf("[Motions] %s: %v (its run switches stay)", path, err)
				continue
			}
			if n == 0 {
				continue
			}
			e := entryOf(script.objectID, path, out, crc)
			if err := save(e, out); err != nil {
				return nil, err
			}
			m.Entries[e.ObjectID], m.Deps[e.ObjectID] = e, deps
			fmt.Fprintf(built, "%s:%s:%v;", e.ObjectID, e.MD5, deps)
			served++
		}
		log.Printf("[Motions] %d tower scripts without the run switches of %d replaced walkers", served, len(walkers))
	}
	if len(m.Entries) == 0 {
		return nil, nil
	}
	m.ID = hex.EncodeToString(built.Sum(nil))[:16]
	data, err := json.Marshal(m)
	if err != nil {
		return nil, err
	}
	if err := writeFileAtomic(filepath.Join(dir, "motions.json"), data, 0644); err != nil {
		return nil, err
	}
	return m, nil
}
