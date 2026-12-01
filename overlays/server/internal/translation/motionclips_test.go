package translation

import (
	"bytes"
	"math"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"lunar-tear/server/mobile/unityasset"
)

func TestScaledClipPath(t *testing.T) {
	got := scaledClipPath("3d)motion)ch004)general)anim_tw_ch004_run_01_lp", "ch004", "ch001")
	if got != "3d)motion)ch001)general)anim_tw_ch001_from_ch004_run_01_lp" {
		t.Fatal(got)
	}
	for _, other := range []string{"3d)motion)ch004)general)anim_fc_ch004_joy_lp", "actors)motions)slot_upper_body_lp", "3d)motion)ch020)general)anim_tw_ch020_run_01_lp"} {
		if got := scaledClipPath(other, "ch004", "ch001"); got != other {
			t.Fatalf("%s became %s", other, got)
		}
	}
}

// With the game files: 2P's helper bones, which Hina's run would otherwise hold as Hina's rig needs.
func TestRealHelperBonesAreLetGo(t *testing.T) {
	const model = "ch001003"
	hips, helpers, err := skeleton(readDumpBundle(t, "3d/actor/"+model+"/mesh/sk_"+model), skeletonPath(model))
	if err != nil || math.Abs(hips-1.016) > 0.001 || len(helpers) < 100 {
		t.Fatalf("hips %.3f, %d bones to leave alone, %v", hips, len(helpers), err)
	}
	for path, loose := range map[string]bool{
		"root/center/hip/left_upleg/sub_51":                               true,
		"root/center/hip/spring_c_skirt001_00_00":                         true,
		"root/center/hip/spring_c_skirt001_00_00/spring_b_skirt001_01_00": true,
		"root/center/hip/left_upleg/left_leg/left_foot":                   false,
		"root/center": false,
		"root":        false,
	} {
		if helpers[crc32Of([]byte(path))] != loose {
			t.Fatalf("%s: left alone = %v", path, !loose)
		}
	}
	const run = "3d)motion)ch020)general)anim_tw_ch020_run_01_lp"
	objects, order, err := readObjects(bytes.Clone(clipFile(t, readDumpBundle(t, strings.ReplaceAll(run, ")", "/")), run)))
	if err != nil {
		t.Fatal(err)
	}
	for _, o := range objects {
		if o.classID == animationClipClass {
			_, plain, _ := fitClip(serializedObject{classID: o.classID, body: bytes.Clone(o.body), tree: o.tree}, order, 1, nil)
			_, withHelpers, err := fitClip(o, order, 1, helpers)
			if err != nil || withHelpers != plain+19 {
				t.Fatalf("%d bindings let go, %d without the helpers, %v", withHelpers, plain, err)
			}
		}
	}
}

// With the game files (ARCHIVE_DUMP): the hips of 2P and of the Cage's girl, as their skeletons keep them.
func TestRealHipHeights(t *testing.T) {
	for model, want := range map[string]float64{"ch001003": 1.016, "ch004001": 0.715, "ch020001": 0.955} {
		got, err := hipHeight(readDumpBundle(t, "3d/actor/"+model+"/mesh/sk_"+model), skeletonPath(model))
		if err != nil || math.Abs(got-want) > 0.001 {
			t.Fatalf("%s: %.4f, %v", model, got, err)
		}
	}
}

func clipFile(t *testing.T, raw []byte, path string) []byte {
	t.Helper()
	plain, err := unityasset.Unmask(raw, path)
	if err != nil {
		t.Fatal(err)
	}
	b, err := readNodes(plain)
	if err != nil {
		t.Fatal(err)
	}
	return b.nodes[0].data
}

// With the game files: a scaled clip differs from the donor's only in the hips' curves.
func TestRealScaledClip(t *testing.T) {
	const donor, to = "3d)motion)ch004)general)anim_tw_ch004_run_01_lp", "3d)motion)ch001)general)anim_tw_ch001_from_ch004_run_01_lp"
	raw := readDumpBundle(t, strings.ReplaceAll(donor, ")", "/"))
	before := clipFile(t, raw, donor)
	objects, order, err := readObjects(bytes.Clone(before))
	if err != nil {
		t.Fatal(err)
	}
	for _, o := range objects {
		if o.classID != animationClipClass {
			continue
		}
		same := bytes.Clone(o.body)
		n, freed, err := fitClip(o, order, 1.5, nil)
		if err != nil || n != 3 || freed < 100 {
			t.Fatalf("%d hip curves, %d bindings let go, %v", n, freed, err) // the girl's clips place every bone
		}
		scaled, other := 0, 0
		for i := 0; i+4 <= len(same); i += 4 {
			if a, b := order.Uint32(same[i:]), order.Uint32(o.body[i:]); a != b {
				if b == noBone {
					other++
				} else if r := float64(math.Float32frombits(b)) / float64(math.Float32frombits(a)); math.Abs(r-1.5) > 1e-4 {
					t.Fatalf("a value changed by ×%v", r)
				} else {
					scaled++
				}
			}
		}
		if scaled < 3 || other != freed || len(o.body) != len(same) {
			t.Fatalf("%d values scaled, %d bindings changed of %d let go", scaled, other, freed)
		}
		again := bytes.Clone(o.body)
		if n, freed, err := fitClip(o, order, 1, nil); err != nil || n != 3 || freed != 0 || !bytes.Equal(o.body, again) {
			t.Fatalf("a fitted clip at ×1: %d, %d, %v", n, freed, err)
		}
		t.Logf("%d values scaled, %d bindings let go", scaled, freed)
	}
	out, crc, oldFile, newFile, err := buildScaledClip(raw, donor, to, 1.42, nil, false)
	if err != nil {
		t.Fatal(err)
	}
	b := openBanner(t, out, to)
	if b.nodes[0].name != newFile || oldFile == newFile || crc32Of(b.nodes[0].data) != crc {
		t.Fatalf("file %s (was %s)", b.nodes[0].name, oldFile)
	}
	if bytes.Contains(b.nodes[0].data, []byte(donor)) || !bytes.Contains(b.nodes[0].data, []byte(to)) {
		t.Fatal("the bundle record still names the donor's clip")
	}
	plain, _ := unityasset.Unmask(out, to)
	if _, err := unityasset.ParseBundle(plain); err != nil {
		t.Fatal(err)
	}
	// A clip that fits as it is (Hina's, on a model with hips at her height, once fitted) is not copied again.
	if _, _, _, _, err := buildScaledClip(out, to, to+"x", 1, nil, false); err != errNoHips {
		t.Fatalf("a fitted clip: %v", err)
	}
	// … unless the game data will ask for it by the copy's name.
	if again, _, _, _, err := buildScaledClip(out, to, to+"x", 1, nil, true); err != nil || len(again) == 0 {
		t.Fatalf("a fitted clip, copied all the same: %v", err)
	}
}

// With the game files: 2P moving as the Cage's girl, at 2P's own size.
func TestRealMotionsAtTheModelsSize(t *testing.T) {
	assets := dumpRevision(t)
	list, err := os.ReadFile(filepath.Join(assets, "list.bin"))
	if err != nil {
		t.Fatal(err)
	}
	dir := t.TempDir()
	want := []Motion{{Family: "ch001", Donor: "ch004", Model: "ch001003", DonorModel: "ch004001"}}
	m, err := buildMotions(assets, filepath.Join(assets, "list.bin"), "md5", dir, want)
	if err != nil || m == nil {
		t.Fatal(err)
	}
	if len(m.Added) != 90 || len(m.Deps) < 80 || len(m.Entries) != len(m.Added)+len(m.Deps) {
		t.Fatalf("%d clips added, %d bundles changed, %d entries", len(m.Added), len(m.Deps), len(m.Entries))
	}
	out, err := patchList(list, 2000, m.Entries, m.Deps, m.Added)
	if err == nil {
		t.Fatal("entries that are only added must not be asked for as changes")
	}
	changes := map[string]Entry{}
	for id := range m.Deps {
		changes[id] = m.Entries[id]
	}
	if out, err = patchList(list, 2000, changes, m.Deps, m.Added); err != nil {
		t.Fatal(err)
	}
	_, entries, err := ParseList(out)
	if err != nil {
		t.Fatal(err)
	}
	byPath := map[string]Entry{}
	for _, e := range entries {
		byPath[e.Path] = e
	}
	controller := byPath[motionPath("ch001")]
	data, err := os.ReadFile(filepath.Join(dir, controller.MD5+".assetbundle"))
	if err != nil || uint64(len(data)) != controller.Size {
		t.Fatalf("controller file: %v", err)
	}
	sf := openBanner(t, data, motionPath("ch001")).nodes[0].data
	clips, played := 0, 0
	for path, e := range byPath {
		if !strings.Contains(path, ")anim_tw_ch001_from_ch004_") {
			continue
		}
		clips++
		raw, err := os.ReadFile(filepath.Join(dir, e.MD5+".assetbundle"))
		if err != nil {
			t.Fatal(err)
		}
		if file := openBanner(t, raw, path).nodes[0].name; bytes.Contains(sf, []byte(file)) {
			played++
		}
	}
	if clips != len(m.Added) || played < 10 {
		t.Fatalf("%d clips listed, %d added, the controller plays %d", clips, len(m.Added), played)
	}
	// The opening's scenes play the copies too.
	scenes := 0
	for id, deps := range m.Deps {
		e := m.Entries[id]
		if !strings.HasPrefix(e.Path, "timeline)") {
			continue
		}
		scenes++
		raw, err := os.ReadFile(filepath.Join(dir, e.MD5+".assetbundle"))
		if err != nil || uint64(len(raw)) != e.Size {
			t.Fatalf("%s: %v", e.Path, err)
		}
		plain, _ := unityasset.Unmask(raw, e.Path)
		if _, err := unityasset.ParseBundle(plain); err != nil {
			t.Fatalf("%s: %v", e.Path, err)
		}
		if len(deps) == 0 {
			t.Fatalf("%s lost its dependencies", e.Path)
		}
	}
	if scenes < 80 {
		t.Fatalf("%d scenes", scenes)
	}
	// The same again is the same build, from the files on disk.
	again, err := buildMotions(assets, filepath.Join(assets, "list.bin"), "md5", dir, want)
	if err != nil || again.ID != m.ID {
		t.Fatalf("%v, id %s then %s", err, m.ID, again.ID)
	}
	t.Logf("%d clips at 2P's size, %d scenes", clips, scenes)
}

// With the game files: 2P in the Cage girl's place walks like Hina, and only the girl's scenes change.
func TestRealWalkLikeHinaInTheGirlsScenes(t *testing.T) {
	assets := dumpRevision(t)
	m, err := buildMotions(assets, filepath.Join(assets, "list.bin"), "md5", t.TempDir(), []Motion{
		{Family: "ch001", Donor: "ch020", Model: "ch001003", DonorModel: "ch020001", NoScenes: true},
		{Family: "ch001", Donor: "ch004", Model: "ch001003", DonorModel: "ch004001", NoController: true},
	})
	if err != nil || m == nil {
		t.Fatal(err)
	}
	walk, girl, hina, scenes := 0, 0, 0, 0
	for id, e := range m.Entries {
		_, changed := m.Deps[id]
		switch {
		case strings.Contains(e.Path, ")anim_tw_ch001_from_ch020_"):
			walk++
		case strings.Contains(e.Path, ")anim_tw_ch001_from_ch004_"):
			girl++
		case e.Path == motionPath("ch001"):
		case changed: // the story's scenes, and the girl's side-view controller
			scenes++
		default:
			t.Fatalf("unexpected bundle %s", e.Path)
		}
	}
	for _, e := range m.Entries {
		if strings.Contains(e.Path, "ch020") && !strings.Contains(e.Path, "_from_ch020_") {
			hina++
		}
	}
	// Hina's walk at 2P's size is the controller's clips alone: Hina's own scenes stay hers.
	if walk < 10 || walk > 30 || girl < 60 || scenes < 80 || hina != 0 {
		t.Fatalf("%d walk clips, %d of the girl's, %d scenes, %d of Hina's bundles", walk, girl, scenes, hina)
	}
	if _, ok := m.Entries["iqMcWL"]; !ok {
		t.Fatal("2B's controller is not built")
	}
}

// With the game files: A2 in Hina's own place walks like Hina, and Hina's scenes are fitted to her too.
func TestRealGuestInHinasPlace(t *testing.T) {
	assets := dumpRevision(t)
	m, err := buildMotions(assets, filepath.Join(assets, "list.bin"), "md5", t.TempDir(), []Motion{
		{Family: "ch003", Donor: "ch020", Model: "ch003001", DonorModel: "ch020001", NoScenes: true},
		{Family: "ch003", Donor: "ch020", Model: "ch003001", DonorModel: "ch020001", NoController: true},
	})
	if err != nil || m == nil {
		t.Fatal(err)
	}
	scenes := 0
	for id := range m.Deps {
		if strings.HasPrefix(m.Entries[id].Path, "timeline)") {
			scenes++
		}
	}
	if len(m.Added) != 185 || scenes < 100 { // every clip of Hina's, and the scenes that play them
		t.Fatalf("%d clips, %d scenes", len(m.Added), scenes)
	}
}
