package translation

import (
	"bytes"
	"encoding/binary"
	"os"
	"path/filepath"
	"reflect"
	"slices"
	"strings"
	"testing"
)

func TestGapsOfFillsOnlyWhatIsEmpty(t *testing.T) {
	plays := func(name, file string, sets uint32) controllerState {
		return controllerState{name: name, clip: clipPointer{file, 7}, sets: sets}
	}
	empty := func(name string, sets uint32) controllerState {
		return controllerState{name: name, empty: true, sets: sets}
	}
	own := &controller{states: map[uint32]controllerState{
		1: empty("base.climb", 2), 2: plays("base.walk", "CAB-own", 2), 3: empty("base.both", 2), 4: empty("base.blend", 2),
		5: empty("base.unscaled", 2), 6: empty("base.othersets", 1), 7: empty("base.onlymine", 2), 8: empty("base.before", 2),
	}}
	protagonist := &controller{states: map[uint32]controllerState{
		1: plays("base.climb", "CAB-climb", 2), 2: plays("base.walk", "CAB-climb", 2), 3: empty("base.both", 2), 4: {name: "base.blend", sets: 2},
		5: plays("base.unscaled", "CAB-other", 2), 6: plays("base.othersets", "CAB-climb", 2), 8: plays("base.before", "CAB-climb", 2),
	}}
	copied := map[string]copiedClip{"CAB-climb": {"CAB-copy", 900, "ch025", "climbup_01_lp"}}
	taken := map[uint32]bool{8: true}
	fills := gapsOf(own, protagonist, copied, taken)
	if len(fills) != 1 || fills[0].state != 1 || fills[0].clip != (clipPointer{"CAB-copy", 7}) || fills[0].copy.number != 900 {
		t.Fatalf("%+v: want the climb alone, played from the copy", fills)
	}
	if again := gapsOf(own, protagonist, copied, taken); len(again) != 0 {
		t.Fatalf("the second protagonist filled %+v again", again)
	}
}

func TestRestsOfAreTheOnesTheProtagonistLacks(t *testing.T) {
	own, protagonist := &controller{rests: map[uint32]int{1: 10, 2: 20}}, &controller{rests: map[uint32]int{2: 90}}
	if got := restsOf(own, protagonist); !reflect.DeepEqual(got, []uint32{1}) {
		t.Fatalf("%v", got)
	}
	if got := restsOf(own, own); len(got) != 0 {
		t.Fatalf("%v: in its own place a character keeps them", got)
	}
}

// withFiles is serializedFile's with the rest of what such a file has: the files it refers to, no scripts.
func withFiles(t *testing.T, sf []byte, cabs ...string) []byte {
	t.Helper()
	dataOffset, le, objects, err := objectTable(sf)
	if err != nil {
		t.Fatal(err)
	}
	var tail bytes.Buffer
	binary.Write(&tail, le, uint32(0))
	binary.Write(&tail, le, uint32(len(cabs)))
	for _, cab := range cabs {
		tail.Write(make([]byte, 1+16+4))
		tail.WriteString(filePath(cab) + "\x00")
	}
	tail.Write([]byte{0, 0, 0, 0, 0}) // no reference types, no user information
	out := append(bytes.Clone(sf[:objects[len(objects)-1].at+12]), tail.Bytes()...)
	binary.BigEndian.PutUint32(out, uint32(len(out)-20))
	out = append(out, make([]byte, (16-len(out)%16)%16)...)
	binary.BigEndian.PutUint32(out[12:], uint32(len(out)))
	out = append(out, sf[dataOffset:]...)
	binary.BigEndian.PutUint32(out[4:], uint32(len(out)))
	return out
}

func TestAddSerializedFiles(t *testing.T) {
	sf := withFiles(t, serializedFile(controllerClass, []byte("the controller"), assetBundleClass, []byte("its record")), "CAB-one")
	got, err := addSerializedFiles(sf, []string{"CAB-two", "CAB-a-longer-name"})
	if err != nil {
		t.Fatal(err)
	}
	if want := withFiles(t, serializedFile(controllerClass, []byte("the controller"), assetBundleClass, []byte("its record")), "CAB-one", "CAB-two", "CAB-a-longer-name"); !bytes.Equal(got, want) {
		t.Fatalf("got  %q\nwant %q", got, want)
	}
	for n := 0; n < 200; n += 7 {
		if _, err := addSerializedFiles(sf[:n], []string{"CAB-two"}); err == nil {
			t.Fatalf("a file cut to %d bytes was accepted", n)
		}
	}
}

func TestPreloadClips(t *testing.T) {
	le := binary.LittleEndian
	record := func(assets uint32, pointers ...byte) []byte {
		var b bytes.Buffer
		putString(&b, le, "3d)motion)x")
		binary.Write(&b, le, uint32(len(pointers)))
		for _, p := range pointers {
			b.Write(bytes.Repeat([]byte{p}, 12))
		}
		binary.Write(&b, le, assets)
		putString(&b, le, "assets/x.controller")
		binary.Write(&b, le, []uint32{0, uint32(len(pointers))})
		b.WriteString("REST-OF-RECORD")
		return b.Bytes()
	}
	got, err := preloadClips(record(1, 0xA1, 0xA2), le, bytes.Repeat([]byte{0xB1}, 12))
	if err != nil || !bytes.Equal(got, record(1, 0xA1, 0xA2, 0xB1)) {
		t.Fatalf("%q, %v", got, err)
	}
	if _, err := preloadClips(record(2, 0xA1), le, nil); err == nil {
		t.Fatal("a record of two assets was accepted")
	}
}

// builtFile is the serialized file of a bundle buildMotions made, by its path.
func builtFile(t *testing.T, dir string, m *Motions, path string) []byte {
	t.Helper()
	for id, e := range m.Entries {
		if _, changed := m.Deps[id]; e.Path == path && (changed || strings.Contains(path, "_from_")) {
			raw, err := os.ReadFile(filepath.Join(dir, e.MD5+".assetbundle"))
			if err != nil {
				t.Fatal(err)
			}
			b := openBanner(t, raw, path)
			if crc32Of(b.nodes[0].data) != e.CRC {
				t.Fatalf("%s: crc", path)
			}
			return b.nodes[0].data
		}
	}
	t.Fatalf("%s was not built", path)
	return nil
}

func controllerIn(t *testing.T, sf []byte) *controller {
	t.Helper()
	c, err := readController(sf)
	if err != nil {
		t.Fatal(err)
	}
	return c
}

func movesIn(t *testing.T, sf []byte) map[string]string {
	t.Helper()
	m, err := readFieldMoves(sf)
	if err != nil {
		t.Fatal(err)
	}
	out := map[string]string{}
	for _, move := range m.moves {
		out[move.name] = string(move.data)
	}
	return out
}

func gameFile(t *testing.T, path string) []byte {
	t.Helper()
	return openBanner(t, readDumpBundle(t, strings.ReplaceAll(path, ")", "/")), path).nodes[0].data
}

var climbs = []string{"climbup_01_st", "climbup_01_lp", "climbup_01_en", "climbdown_01_st", "climbdown_01_lp", "climbdown_01_en"}

// With the game files: what the library's ladder needs is in the protagonists' controllers and settings, and not in
// those of the walks the guests borrow.
func TestRealControllerStates(t *testing.T) {
	yurie, hina := controllerIn(t, gameFile(t, motionPath("ch025"))), controllerIn(t, gameFile(t, motionPath("ch020")))
	state := func(c *controller, name string) controllerState {
		for _, s := range c.states {
			if strings.HasSuffix(s.name, "."+name) {
				return s
			}
		}
		t.Fatalf("no state %s", name)
		return controllerState{}
	}
	for _, name := range climbs {
		path := donorClipPrefix("ch025") + name
		file := openBanner(t, readDumpBundle(t, strings.ReplaceAll(path, ")", "/")), path).nodes[0].name
		if s := state(yurie, name); s.empty || s.clip.file != file {
			t.Fatalf("Yurie's %s plays %+v, want the clip in %s", name, s.clip, file)
		}
		if s := state(hina, name); !s.empty {
			t.Fatalf("Hina's %s is not empty", name)
		}
	}
	if len(yurie.rests) != 0 || len(hina.rests) != 1 {
		t.Fatalf("resting states that are reported: Yurie %v, Hina %v", yurie.rests, hina.rests)
	}
}

// With the game files: Kainé (no field motions of their own) in both 063y's and Yurie's place, who climbs like the
// first, and ch024 (with their own) in Yurie's can climb the library's ladder (reincomp issue 64).
func TestRealStandInsClimb(t *testing.T) {
	assets, dir := dumpRevision(t), t.TempDir()
	m, err := buildMotions(assets, filepath.Join(assets, "list.bin"), "md5", dir, []Motion{
		{Family: "ch018", Donor: "ch020", Model: "ch018001", DonorModel: "ch020001", NoScenes: true},
		{Family: "ch018", Donor: "ch025", Model: "ch018001", DonorModel: "ch025001", NoController: true},
		{Family: "ch018", Donor: "ch011", Model: "ch018001", DonorModel: "ch011001", NoController: true},
		{Family: "ch024", Donor: "ch025", Model: "ch024001", DonorModel: "ch025001", NoController: true},
	}, nil)
	if err != nil || m == nil {
		t.Fatal(err)
	}
	for _, c := range []struct{ family, walk, protagonist string }{{"ch018", "ch020", "ch011"}, {"ch024", "ch024", "ch025"}} {
		before, after := controllerIn(t, gameFile(t, motionPath(c.walk))), controllerIn(t, builtFile(t, dir, m, motionPath(c.family)))
		protagonist := controllerIn(t, gameFile(t, motionPath(c.protagonist)))
		if len(after.states) != len(before.states) || len(after.rests) != 0 {
			t.Fatalf("%s: %d states, were %d; still reports %v at rest", c.family, len(after.states), len(before.states), after.rests)
		}
		var filled []string
		for id, was := range before.states {
			is := after.states[id]
			if !was.empty {
				if same := is.node == was.node && bytes.Equal(is.tree, was.tree) && bytes.Equal(is.play, was.play); !same || is.empty || c.walk == c.family && is.clip != was.clip {
					t.Fatalf("%s: %s played something and was changed", c.family, was.name)
				}
				continue
			}
			if is.empty {
				continue
			}
			name := is.name[strings.LastIndexByte(is.name, '.')+1:]
			filled = append(filled, name)
			if from := protagonist.states[id]; slices.Contains(climbs, name) && !bytes.Equal(is.play, from.play) {
				t.Fatalf("%s: %s is not played as %s's", c.family, name, c.protagonist)
			}
		}
		// Each climb plays the copy made for this model, which the controller's entry names.
		for _, name := range climbs {
			if !slices.Contains(filled, name) {
				t.Fatalf("%s: %s is still empty (filled: %v)", c.family, name, filled)
			}
			path := donorClipPrefix(c.family) + "from_" + c.protagonist + "_" + name
			var file string
			for _, e := range m.Entries {
				if e.Path == path {
					raw, err := os.ReadFile(filepath.Join(dir, e.MD5+".assetbundle"))
					if err != nil {
						t.Fatal(err)
					}
					file = openBanner(t, raw, path).nodes[0].name
				}
			}
			found := false
			for _, s := range after.states {
				found = found || strings.HasSuffix(s.name, "."+name) && s.clip.file == file && file != ""
			}
			if !found {
				t.Fatalf("%s: %s does not play %s", c.family, name, path)
			}
		}

		was, is := movesIn(t, gameFile(t, settingPath(c.family))), movesIn(t, builtFile(t, dir, m, settingPath(c.family)))
		theirs, walks := movesIn(t, gameFile(t, settingPath(c.protagonist))), movesIn(t, gameFile(t, settingPath(c.walk)))
		for _, name := range climbs {
			if is[name] == "" || is[name] != theirs[name] {
				t.Fatalf("%s: the game does not know %s's %s", c.family, c.protagonist, name)
			}
		}
		for name, want := range walks {
			if !slices.Contains(filled, name) && is[name] != want {
				t.Fatalf("%s: %s is not as %s does it", c.family, name, c.walk)
			}
		}
		if is["run_01_lp"] == "" {
			t.Fatalf("%s: no run, which the game asks for before a climb", c.family)
		}
		t.Logf("%s: %d states filled, %d moves known, were %d", c.family, len(filled), len(is), len(was))
	}
}

// With the game files: a controller that is given nothing stays as it is, byte for byte.
func TestRealControllerIsLeftAlone(t *testing.T) {
	sf := gameFile(t, motionPath("ch020"))
	out, err := fitController(bytes.Clone(sf), nil, nil)
	if err != nil {
		t.Fatal(err)
	}
	a, _, err := readObjects(sf)
	if err != nil {
		t.Fatal(err)
	}
	b, _, err := readObjects(out)
	if err != nil || len(a) != len(b) {
		t.Fatalf("%d objects, were %d (%v)", len(b), len(a), err)
	}
	for i := range a {
		if !bytes.Equal(a[i].body, b[i].body) {
			t.Fatalf("object %d changed", i)
		}
	}
	id := uint32(0)
	for id = range controllerIn(t, sf).rests {
	}
	if out, err = fitController(out, nil, []uint32{id}); err != nil || len(controllerIn(t, out).rests) != 0 {
		t.Fatalf("still reported at rest: %v", err)
	}
	if b, _, err = readObjects(out); err != nil {
		t.Fatal(err)
	}
	changed := 0
	for i := range a {
		for k := range a[i].body {
			if a[i].body[k] != b[i].body[k] {
				changed++
			}
		}
	}
	if changed != 1 {
		t.Fatalf("%d bytes changed, want the one count", changed)
	}
}

func TestStandInBodies(t *testing.T) {
	wants := []Motion{
		{Family: "ch016", Donor: "ch021", Model: "ch016001", NoScenes: true}, {Family: "ch016", Donor: "ch027", Model: "ch016001", NoController: true},
		{Family: "ch016", Donor: "ch027", Model: "ch016001", NoController: true, NoScenes: true}, {Family: "ch016", Donor: "ch008", Model: "ch016001", NoController: true, NoScenes: true},
		{Family: "ch027", Donor: "ch027", Model: "ch027004", NoController: true, NoScenes: true},
	}
	models, donors := standInBodies(wants)
	if !reflect.DeepEqual(models, []string{"ch016001", "ch027004"}) || !reflect.DeepEqual(donors, map[string][]string{"ch016001": {"ch008", "ch027"}, "ch027004": {"ch027"}}) {
		t.Fatalf("%v %v", models, donors)
	}
	if pairs := motionPairs(wants); len(pairs) != 2 {
		t.Fatalf("%v: a body alone is no reason to copy clips", pairs)
	}
	if c := motionControllers(wants[4:]); len(c) != 0 {
		t.Fatalf("%v: nor to change a controller", c)
	}
}

// With the game files: the World-Ender and a wider costume of Yudil's own fit where the story's Yudil does, Yurie's
// first costume is narrow enough for Yuzuki's place and stays as it is, and nothing but the width changes.
func TestRealBodiesFit(t *testing.T) {
	assets, dir := dumpRevision(t), t.TempDir()
	body := func(family, model, donor string) Motion {
		return Motion{Family: family, Donor: donor, Model: model, NoController: true, NoScenes: true}
	}
	m, err := buildMotions(assets, filepath.Join(assets, "list.bin"), "md5", dir, []Motion{
		body("ch016", "ch016001", "ch027"), body("ch016", "ch016001", "ch021"), body("ch027", "ch027002", "ch027"),
		body("ch023", "ch023001", "ch004"), body("ch025", "ch025001", "ch021"),
	}, nil)
	if err != nil || m == nil {
		t.Fatal(err)
	}
	if len(m.Entries) != 3 || len(m.Added) != 0 {
		t.Fatalf("%d bundles changed, %d added: %v", len(m.Entries), len(m.Added), m.Entries)
	}
	for model, want := range map[string]float32{"ch016001": 0.5, "ch027002": 0.5, "ch023001": 0.3} {
		before, after := gameFile(t, bodyPath(model)), builtFile(t, dir, m, bodyPath(model))
		was, at, err := bodyWidth(before)
		if err != nil {
			t.Fatal(err)
		}
		is, _, err := bodyWidth(after)
		if err != nil || is != want || was <= want {
			t.Fatalf("%s: %v wide, was %v, want %v (%v)", model, is, was, want, err)
		}
		a, _, err := readObjects(before)
		if err != nil {
			t.Fatal(err)
		}
		b, _, err := readObjects(after)
		if err != nil || len(a) != len(b) {
			t.Fatalf("%s: %d objects, were %d (%v)", model, len(b), len(a), err)
		}
		for i := range a {
			x, y := bytes.Clone(a[i].body), bytes.Clone(b[i].body)
			if a[i].classID == scriptClass {
				clear(x[at : at+4])
				clear(y[at : at+4])
			}
			if !bytes.Equal(x, y) {
				t.Fatalf("%s: more than the width changed", model)
			}
		}
	}
}
