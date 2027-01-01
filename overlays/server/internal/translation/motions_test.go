package translation

import (
	"bytes"
	"encoding/binary"
	"hash/crc32"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"

	"lunar-tear/server/mobile/unityasset"
)

// bundleRecord is an AssetBundle object as the game's Unity writes it, listing one asset.
func bundleRecord(name, assetPath string) []byte {
	le := binary.LittleEndian
	var b bytes.Buffer
	putString(&b, le, name)
	binary.Write(&b, le, uint32(2))
	b.Write(bytes.Repeat([]byte{0xA1}, 24)) // m_PreloadTable
	binary.Write(&b, le, uint32(1))
	putString(&b, le, assetPath)
	b.Write(bytes.Repeat([]byte{0xB2}, 20)) // preload index and size, the asset
	b.Write(bytes.Repeat([]byte{0xC3}, 20)) // m_MainAsset
	binary.Write(&b, le, uint32(1))         // m_RuntimeCompatibility
	putString(&b, le, name)
	b.WriteString("REST-OF-RECORD\x00\x00")
	return b.Bytes()
}

// serializedFile is a format-21 serialized file holding objects (class, body) in order.
func serializedFile(objects ...any) []byte {
	le := binary.LittleEndian
	var meta bytes.Buffer
	meta.WriteString("2019.4.9f1\x00")
	binary.Write(&meta, le, uint32(13))
	meta.WriteByte(0) // no type trees
	binary.Write(&meta, le, uint32(len(objects)/2))
	for i := 0; i < len(objects); i += 2 {
		binary.Write(&meta, le, int32(objects[i].(int)))
		meta.Write(make([]byte, 1+2+16))
	}
	binary.Write(&meta, le, uint32(len(objects)/2))
	var data bytes.Buffer
	for i := 0; i < len(objects); i += 2 {
		meta.Write(make([]byte, (4-meta.Len()%4)%4))
		body := objects[i+1].([]byte)
		data.Write(make([]byte, (8-data.Len()%8)%8))
		binary.Write(&meta, le, uint64(i/2+1))
		binary.Write(&meta, le, uint32(data.Len()))
		binary.Write(&meta, le, uint32(len(body)))
		binary.Write(&meta, le, uint32(i/2))
		data.Write(body)
	}
	const header = 20
	dataOffset := (header + meta.Len() + 15) / 16 * 16
	out := make([]byte, dataOffset, dataOffset+data.Len())
	binary.BigEndian.PutUint32(out[0:], uint32(meta.Len()))
	binary.BigEndian.PutUint32(out[8:], 21)
	binary.BigEndian.PutUint32(out[12:], uint32(dataOffset))
	copy(out[header:], meta.Bytes())
	out = append(out, data.Bytes()...)
	binary.BigEndian.PutUint32(out[4:], uint32(len(out)))
	return out
}

const controllerClass = 91

// controllerBundle is a masked field-motion controller bundle of family, its states marked by mark.
func controllerBundle(t *testing.T, family, cab, mark string) []byte {
	t.Helper()
	path := motionPath(family)
	sf := serializedFile(controllerClass, []byte("controller "+mark+" tw01_"+family+"_ac"),
		assetBundleClass, bundleRecord(path, "assets/workspace/3d/motion/"+family+"/tw01_"+family+"_ac/tw01_"+family+"_ac.controller"))
	plain, err := writeNodes(&nodeBundle{version: 6, unityVersion: "5.x.x", unityRevision: "2019.4.9f1", flags: 0x43, hash: make([]byte, 16),
		nodes: []node{{flags: 4, name: cab, data: sf}}})
	if err != nil {
		t.Fatal(err)
	}
	return Mask(plain, path, 0x32)
}

func TestRenameAssetBundle(t *testing.T) {
	old := bundleRecord("3d)motion)ch020)x", "assets/3d/motion/ch020/x.controller")
	got, err := renameAssetBundle(old, binary.LittleEndian, func(s string) string { return strings.ReplaceAll(s, "ch020", "ch1") })
	if err != nil {
		t.Fatal(err)
	}
	if want := bundleRecord("3d)motion)ch1)x", "assets/3d/motion/ch1/x.controller"); !bytes.Equal(got, want) {
		t.Fatalf("got  %q\nwant %q", got, want)
	}
	for n := 0; n < len(old)-16; n += 3 {
		if _, err := renameAssetBundle(old[:n], binary.LittleEndian, strings.ToUpper); err == nil {
			t.Fatalf("a record cut to %d bytes was accepted", n)
		}
	}
}

func TestBuildMotionIsTheDonorsUnderTheFamilysName(t *testing.T) {
	donor := controllerBundle(t, "ch020", "CAB-donor", "HINA")
	own := controllerBundle(t, "ch001", "CAB-own", "EMPTY")
	out, crc, err := buildMotion(donor, own, motionPath("ch020"), motionPath("ch001"), "ch020", "ch001", nil, nil, nil)
	if err != nil {
		t.Fatal(err)
	}
	b := openBanner(t, out, motionPath("ch001"))
	if len(b.nodes) != 1 || b.nodes[0].name != "CAB-own" {
		t.Fatalf("files %+v: want the family's own file name", b.nodes)
	}
	data := b.nodes[0].data
	if crc32Of(data) != crc {
		t.Fatal("crc is not the serialized file's")
	}
	dataOffset, order, objects, err := objectTable(data)
	if err != nil || len(objects) != 2 {
		t.Fatalf("%d objects, %v", len(objects), err)
	}
	body := func(o tableObject) []byte { return data[dataOffset+o.start : dataOffset+o.start+o.size] }
	if got := string(body(objects[0])); got != "controller HINA tw01_ch020_ac" {
		t.Fatalf("controller %q: must stay the donor's, byte for byte", got)
	}
	want := bundleRecord(motionPath("ch001"), "assets/workspace/3d/motion/ch001/tw01_ch001_ac/tw01_ch001_ac.controller")
	if !bytes.Equal(body(objects[1]), want) || order != binary.LittleEndian {
		t.Fatalf("bundle record %q", body(objects[1]))
	}
	if _, _, err := buildMotion(donor, own, motionPath("ch020"), motionPath("ch001"), "ch999", "ch001", nil, nil, nil); err == nil {
		t.Fatal("a donor not named in the bundle was accepted")
	}
}

func crc32Of(b []byte) uint32 { return crc32.ChecksumIEEE(b) }

func TestPatchListReplacesDependencies(t *testing.T) {
	entry := func(id string, changed bool, deps ...uint64) []byte {
		size, crc, sum := uint64(10), uint64(11), "old"
		if changed {
			size, crc, sum = 20, 21, "new"
		}
		var e []byte
		e = append(e, protoVarint(1, 7)...)
		e = append(e, protoBytes(3, []byte("p)"+id))...)
		e = append(e, protoVarint(4, size)...)
		e = append(e, protoVarint(5, crc)...)
		e = append(e, protoVarint(6, 0)...)
		for _, d := range deps {
			e = append(e, protoVarint(8, d)...)
		}
		e = append(e, protoVarint(9, 2)...)
		e = append(e, protoBytes(10, []byte(sum))...)
		e = append(e, protoBytes(11, []byte(id))...)
		return protoBytes(2, e)
	}
	list := bytes.Join([][]byte{protoVarint(1, 817), entry("none", false), entry("some", false, 4, 5), entry("same", false, 7), entry("kept", false, 6)}, nil)
	change := func(id string) Entry { return Entry{ObjectID: id, Size: 20, CRC: 21, MD5: "new"} }
	out, err := patchList(list, 900, map[string]Entry{"none": change("none"), "some": change("some"), "same": change("same")},
		map[string][]uint64{"none": {1, 2, 3}, "some": {9}}, nil, nil)
	if err != nil {
		t.Fatal(err)
	}
	want := bytes.Join([][]byte{protoVarint(1, 900), entry("none", true, 1, 2, 3), entry("some", true, 9), entry("same", true, 7), entry("kept", false, 6)}, nil)
	if !bytes.Equal(out, want) {
		t.Fatalf("got  %x\nwant %x", out, want)
	}
}

func TestWantedMotions(t *testing.T) {
	got := wantedMotions([]Motion{{Family: "ch002", Donor: "ch021"}, {Family: "ch001", Donor: "ch020"}, {Family: "ch001", Donor: "ch021"},
		{Family: "ch020", Donor: "ch020"}, {Donor: "ch020"}})
	if want := []Motion{{Family: "ch001", Donor: "ch020"}, {Family: "ch002", Donor: "ch021"}}; !reflect.DeepEqual(got, want) {
		t.Fatalf("%v", got)
	}
}

// motionRoots is newRoots with three controllers: ch020's and ch008's play
// field-motion clips, ch001's only a facial one.
func motionRoots(t *testing.T) roots {
	r := newRoots(t)
	rev := filepath.Join(r.asset, "assets/revisions/0")
	item := func(number uint64, id, path string, deps ...uint64) []byte {
		var e []byte
		e = append(e, protoVarint(1, number)...)
		e = append(e, protoBytes(3, []byte(path))...)
		e = append(e, protoVarint(4, 5)...)
		e = append(e, protoVarint(5, 6)...)
		for _, d := range deps {
			e = append(e, protoVarint(8, d)...)
		}
		e = append(e, protoBytes(10, []byte("0123456789abcdef0123456789abcdef"))...)
		e = append(e, protoBytes(11, []byte(id))...)
		return protoBytes(2, e)
	}
	list, _ := sampleList()
	list = append(list, item(20, "walk20", "3d)motion)ch020)general)anim_tw_ch020_walk_01_lp")...)
	list = append(list, item(21, "face20", "3d)motion)ch020)general)anim_fc_ch020_joy_lp")...)
	list = append(list, item(22, "ctrl20", motionPath("ch020"), 20, 21)...)
	list = append(list, item(23, "face01", "3d)motion)ch001)general)anim_fc_ch001_joy_lp")...)
	list = append(list, item(24, "ctrl01", motionPath("ch001"), 23)...)
	list = append(list, item(25, "walk08", "3d)motion)ch008)general)anim_tw_ch008_walk_01_lp")...)
	list = append(list, item(26, "ctrl08", motionPath("ch008"), 25)...)
	files := map[string][]byte{"list.bin": list}
	for family, mark := range map[string]string{"ch020": "HINA", "ch001": "EMPTY", "ch008": "RION"} {
		files["assetbundle/3d/motion/"+family+"/tw01_"+family+"_ac/tw01_"+family+"_ac.assetbundle"] = controllerBundle(t, family, "CAB-"+family, mark)
	}
	for path, data := range files {
		file := filepath.Join(rev, path)
		os.MkdirAll(filepath.Dir(file), 0755)
		if err := os.WriteFile(file, data, 0644); err != nil {
			t.Fatal(err)
		}
	}
	return r
}

func startMotions(t *testing.T, r roots, wants ...Motion) *Translator {
	tr := New(r.asset, r.data, "android")
	tr.UseMotions(wants, nil)
	tr.Start()
	tr.wait()
	return tr
}

func entryDeps(t *testing.T, list []byte, id string) []uint64 {
	t.Helper()
	var deps []uint64
	walkFields(list, func(f protoField) bool {
		if f.number == listBundleField && f.wire == 2 && string(entryIDBytes(f.bytes)) == id {
			walkFields(f.bytes, func(g protoField) bool {
				if g.number == entryDependency {
					deps = append(deps, g.varint)
				}
				return true
			})
		}
		return true
	})
	return deps
}

const ctrl01URL = "/rrrrr/unso-1-assetbundle/ctrl01?generation=1&alt=media"

func TestStoryResetKeepsTheListedMotionsUntilTheNextList(t *testing.T) {
	r := motionRoots(t)
	list, err := os.ReadFile(filepath.Join(r.asset, "assets/revisions/0/list.bin"))
	if err != nil {
		t.Fatal(err)
	}
	// Both packs stay on throughout. One also replaces the controller that
	// the story mod takes precedence over until Original takes effect.
	installPackFor(t, r, "android", "art", giftID, "text)en)gift", []byte("ART"), list)
	installPackFor(t, r, "android", "looks", "ctrl01", motionPath("ch001"), []byte("PACK"), list)
	enable(t, r, "art", "looks")
	on := startMotions(t, r, Motion{Family: "ch001", Donor: "ch020"})
	h := on.Wrap(next(r))
	rev, entries := listOf(t, get(t, h, listURL))
	want := get(t, h, ctrl01URL)
	if string(want) == "PACK" || md5Hex(want) != entries["ctrl01"].MD5 {
		t.Fatal("initial list does not name the story controller")
	}
	checkHeld := func(tr *Translator) {
		t.Helper()
		if !bytes.Equal(get(t, tr.Wrap(next(r)), ctrl01URL), want) {
			t.Fatal("the running game still needs its listed controller")
		}
		if _, sum, ok := tr.File("ctrl01"); !ok || sum != entries["ctrl01"].MD5 {
			t.Fatalf("cache lookup lost the listed controller: %q", sum)
		}
	}
	off := startMotions(t, r)
	checkHeld(off)
	// A second edit can rebuild motions.json before the game signs in.
	checkHeld(startMotions(t, r, Motion{Family: "ch001", Donor: "ch008"}))
	off = startMotions(t, r)
	checkHeld(off)
	h = off.Wrap(next(r))
	nextRev, restored := listOf(t, get(t, h, "/v1/list/300116832/"+itoa(rev)))
	if nextRev <= rev || restored["ctrl01"].MD5 != md5Hex([]byte("PACK")) ||
		string(get(t, h, ctrl01URL)) != "PACK" || string(get(t, h, giftURL)) != "ART" {
		t.Fatal("the new list should restore both packs")
	}
	for _, tr := range []*Translator{off, startMotions(t, r)} {
		if _, sum, ok := tr.File("ctrl01"); !ok || sum != restored["ctrl01"].MD5 {
			t.Fatal("cache still names the story controller after reset")
		}
	}
}

func TestMotionsReplaceOnlyAFamilyWithoutItsOwn(t *testing.T) {
	r := motionRoots(t)
	tr := startMotions(t, r, Motion{Family: "ch001", Donor: "ch020"}, Motion{Family: "ch008", Donor: "ch020"})
	h := tr.Wrap(next(r))
	if body := get(t, h, ctrl01URL); string(body) != "ORIGINAL" {
		t.Fatal("served before any list named it: the game still expects its own file")
	}
	if _, _, ok := tr.File("ctrl01"); ok {
		t.Fatal("linked before any list named it")
	}
	body := get(t, h, listURL)
	revision, entries := listOf(t, body)
	if revision <= 817 {
		t.Fatalf("revision %d: the game would keep its stored list", revision)
	}
	if e := entries["ctrl08"]; e.Size != 5 || e.CRC != 6 {
		t.Fatalf("ch008 walks with its own motions, yet its entry changed: %+v", e)
	}
	if got := entryDeps(t, body, "ctrl08"); !reflect.DeepEqual(got, []uint64{25}) {
		t.Fatalf("ch008's dependencies %v", got)
	}
	e := entries["ctrl01"]
	if got := entryDeps(t, body, "ctrl01"); !reflect.DeepEqual(got, []uint64{20, 21}) {
		t.Fatalf("ch001's dependencies %v, want the donor's", got)
	}
	served := get(t, h, ctrl01URL)
	if uint64(len(served)) != e.Size {
		t.Fatalf("%d bytes served, the list says %d", len(served), e.Size)
	}
	b := openBanner(t, served, motionPath("ch001"))
	if b.nodes[0].name != "CAB-ch001" || !bytes.Contains(b.nodes[0].data, []byte("controller HINA")) || crc32Of(b.nodes[0].data) != e.CRC {
		t.Fatal("not the donor's controller under ch001's name")
	}
	file, sum, ok := tr.File("ctrl01")
	if data, err := os.ReadFile(file); !ok || err != nil || !bytes.Equal(data, served) || sum != e.MD5 {
		t.Fatalf("not linked for the game's cache: %q %v %v", file, ok, err)
	}
	if body := get(t, h, uiURL); string(body) != "ORIGINAL" {
		t.Fatal("other assets are no longer the originals")
	}

	// The same choice after a restart: the same list, the same file.
	again := startMotions(t, r, Motion{Family: "ch001", Donor: "ch020"})
	h = again.Wrap(next(r))
	if !bytes.Equal(get(t, h, ctrl01URL), served) {
		t.Fatal("after a restart the game's list still names the motions, yet the asset is not served")
	}
	if rev, _ := listOf(t, get(t, h, "/v1/list/300116832/"+itoa(revision))); rev != revision {
		t.Fatalf("revision %d then %d for the same motions", revision, rev)
	}
	if again, _, _ := again.File("ctrl01"); again != file {
		t.Fatalf("the built file moved from %s to %s: the game's cache links to it", file, again)
	}

	// Another protagonist's motions: a new list. The first file stays: the game's cache links to it, and the
	// game loads that copy without asking when a later list names it again.
	other := startMotions(t, r, Motion{Family: "ch001", Donor: "ch008"})
	h = other.Wrap(next(r))
	rev2, entries2 := listOf(t, get(t, h, "/v1/list/300116832/"+itoa(revision)))
	if rev2 <= revision || entries2["ctrl01"].MD5 == e.MD5 {
		t.Fatalf("revision %d after %d, entry %+v", rev2, revision, entries2["ctrl01"])
	}
	if !bytes.Contains(openBanner(t, get(t, h, ctrl01URL), motionPath("ch001")).nodes[0].data, []byte("controller RION")) {
		t.Fatal("not ch008's controller")
	}
	if data, err := os.ReadFile(file); err != nil || !bytes.Equal(data, served) {
		t.Fatalf("the first build's file is gone or changed: %v", err)
	}

	// The mod off: the game's own entry again, under a higher revision.
	off := startMotions(t, r)
	h = off.Wrap(next(r))
	rev3, entries3 := listOf(t, get(t, h, "/v1/list/300116832/"+itoa(rev2)))
	if rev3 <= rev2 || entries3["ctrl01"].Size != 5 || len(entryDeps(t, get(t, h, "/v1/list/300116832/"+itoa(rev3)), "ctrl01")) != 1 {
		t.Fatalf("revision %d after %d, entry %+v", rev3, rev2, entries3["ctrl01"])
	}
	if body := get(t, h, ctrl01URL); string(body) != "ORIGINAL" {
		t.Fatal("the built controller is still served")
	}
	if _, _, ok := off.File("ctrl01"); ok {
		t.Fatal("still linked for the game's cache")
	}
	if data, err := os.ReadFile(file); err != nil || !bytes.Equal(data, served) {
		t.Fatalf("with the mod off the built file is gone or changed: %v", err)
	}

	// On again, as at first: the list names the same bytes, at the same place.
	back := startMotions(t, r, Motion{Family: "ch001", Donor: "ch020"})
	h = back.Wrap(next(r))
	rev4, entries4 := listOf(t, get(t, h, "/v1/list/300116832/"+itoa(rev3)))
	if rev4 <= rev3 || entries4["ctrl01"].MD5 != e.MD5 {
		t.Fatalf("revision %d after %d, entry %+v", rev4, rev3, entries4["ctrl01"])
	}
	if again, _, ok := back.File("ctrl01"); !ok || again != file {
		t.Fatalf("the file the game's cache links to moved: %s, was %s", again, file)
	}
}

func TestMotionsWithoutGameFiles(t *testing.T) {
	r := newRoots(t) // no controllers at all
	tr := startMotions(t, r, Motion{Family: "ch001", Donor: "ch020"})
	original, _ := sampleList()
	if body := get(t, tr.Wrap(next(r)), listURL); !bytes.Equal(body, original) {
		t.Fatal("the list changed although nothing could be built")
	}
}

// With the game files (ARCHIVE_DUMP): 2B's controller from Hina's, as the game loaded it on 2026-12-01.
func TestRealMotion(t *testing.T) {
	donor, own := readDumpBundle(t, "3d/motion/ch020/tw01_ch020_ac/tw01_ch020_ac"), readDumpBundle(t, "3d/motion/ch001/tw01_ch001_ac/tw01_ch001_ac")
	out, crc, err := buildMotion(donor, own, motionPath("ch020"), motionPath("ch001"), "ch020", "ch001", nil, nil, nil)
	if err != nil {
		t.Fatal(err)
	}
	b := openBanner(t, out, motionPath("ch001"))
	if ownName := openBanner(t, own, motionPath("ch001")).nodes[0].name; b.nodes[0].name != ownName {
		t.Fatalf("file %s, want %s", b.nodes[0].name, ownName)
	}
	before := openBanner(t, donor, motionPath("ch020")).nodes[0].data
	after := b.nodes[0].data
	if crc32Of(after) != crc {
		t.Fatal("crc")
	}
	offB, _, objsB, err := objectTable(before)
	if err != nil {
		t.Fatal(err)
	}
	offA, _, objsA, err := objectTable(after)
	if err != nil || len(objsA) != len(objsB) {
		t.Fatalf("%d objects, were %d (%v)", len(objsA), len(objsB), err)
	}
	renamed := 0
	for i := range objsA {
		a, bb := after[offA+objsA[i].start:offA+objsA[i].start+objsA[i].size], before[offB+objsB[i].start:offB+objsB[i].start+objsB[i].size]
		if objsA[i].classID != assetBundleClass {
			if !bytes.Equal(a, bb) {
				t.Fatalf("object %d (class %d) changed", i, objsA[i].classID)
			}
			continue
		}
		renamed++
		// Its dependencies stay the donor's clips; only its own names change.
		if bytes.Count(a, []byte(motionPath("ch001"))) != 2 || bytes.Contains(a, []byte(motionPath("ch020"))) || len(a) != len(bb) ||
			!bytes.Contains(a, []byte("assets/workspace/3d/motion/ch001/tw01_ch001_ac/tw01_ch001_ac.controller")) ||
			!bytes.Contains(a, []byte("3d)motion)ch020)general)anim_tw_ch020_idle_01_01_lp")) {
			t.Fatalf("bundle record %q", a)
		}
	}
	if renamed != 1 {
		t.Fatalf("%d bundle records", renamed)
	}
	plain, _ := unityasset.Unmask(out, motionPath("ch001"))
	if _, err := unityasset.ParseBundle(plain); err != nil {
		t.Fatal(err)
	}
}

// With the game files: every costume family's controller is found, and the ones without field motions are the guests.
func TestRealMotionsNeeded(t *testing.T) {
	list, err := os.ReadFile(filepath.Join(dumpRevision(t), "list.bin"))
	if err != nil {
		t.Fatal(err)
	}
	paths := map[string]bool{}
	families := []string{"ch001", "ch002", "ch003", "ch004", "ch008", "ch016", "ch017", "ch018", "ch019", "ch020", "ch021", "ch031", "ch044", "ch045", "ch046", "ch047", "ch048", "ch049"}
	for _, f := range families {
		paths[motionPath(f)] = true
	}
	listed, moves, err := listedMotions(list, paths)
	if err != nil || len(listed) != len(families) {
		t.Fatalf("%d of %d controllers listed, %v", len(listed), len(families), err)
	}
	var still []string
	for _, f := range families {
		if !moves[motionPath(f)] {
			still = append(still, f)
		}
	}
	if want := "ch001 ch002 ch003 ch016 ch017 ch018 ch031 ch044 ch045 ch046 ch047 ch049"; strings.Join(still, " ") != want {
		t.Fatalf("without field motions: %v", still)
	}
}
