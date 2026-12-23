package unityasset

import (
	"encoding/binary"
	"encoding/json"
	"math"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// readGLB checks a .glb's framing and returns its JSON.
func readGLB(t *testing.T, path string) map[string]any {
	data, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	if len(data) < 20 || binary.LittleEndian.Uint32(data) != 0x46546C67 || int(binary.LittleEndian.Uint32(data[8:])) != len(data) {
		t.Fatal("bad GLB header")
	}
	n := int(binary.LittleEndian.Uint32(data[12:]))
	var doc map[string]any
	if err := json.Unmarshal(data[20:20+n], &doc); err != nil {
		t.Fatal(err)
	}
	bin := data[20+n:]
	if int(binary.LittleEndian.Uint32(bin)) != len(bin)-8 {
		t.Fatal("bad binary chunk")
	}
	return doc
}

func dumpRoot(t *testing.T) string {
	dump := os.Getenv("ARCHIVE_DUMP")
	if dump == "" {
		t.Skip("set ARCHIVE_DUMP to an extracted revisions/0")
	}
	return filepath.Join(dump, "assetbundle")
}

// Every skin's joints and inverse bind matrices agree, every accessor fits its view,
// and positions carry bounds; on one costume, or all of them with ARCHIVE_ALL_MODELS.
func TestCostumeToGLB(t *testing.T) {
	root := dumpRoot(t)
	folders := []string{filepath.Join(root, "3d/actor/ch008001")}
	if os.Getenv("ARCHIVE_ALL_MODELS") != "" {
		folders, _ = filepath.Glob(filepath.Join(root, "3d/actor/ch[0-9][0-9][0-9][0-9][0-9][0-9]"))
	}
	failed, bare := 0, 0
	for _, folder := range folders {
		if _, err := os.Stat(filepath.Join(folder, "mesh", "sk_"+filepath.Base(folder)+".assetbundle")); err != nil {
			continue
		}
		out := filepath.Join(t.TempDir(), "m.glb")
		if err := CostumeToGLB(folder, out, ModelOptions{MaxTexture: 256}); err != nil {
			t.Errorf("%s: %v", filepath.Base(folder), err)
			failed++
			continue
		}
		doc := readGLB(t, out)
		accessors, _ := doc["accessors"].([]any)
		views, _ := doc["bufferViews"].([]any)
		for _, s := range doc["skins"].([]any) {
			skin := s.(map[string]any)
			ibm := accessors[int(skin["inverseBindMatrices"].(float64))].(map[string]any)
			if int(ibm["count"].(float64)) != len(skin["joints"].([]any)) {
				t.Fatalf("%s: skin joints and bind matrices differ", folder)
			}
		}
		sizes := map[string]int{"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}
		widths := map[float64]int{5123: 2, 5125: 4, 5126: 4}
		for _, a := range accessors {
			acc := a.(map[string]any)
			view := views[int(acc["bufferView"].(float64))].(map[string]any)
			need := int(acc["count"].(float64)) * sizes[acc["type"].(string)] * widths[acc["componentType"].(float64)]
			if need > int(view["byteLength"].(float64)) {
				t.Fatalf("%s: accessor larger than its view", folder)
			}
		}
		if meshes, _ := doc["meshes"].([]any); len(meshes) == 0 {
			t.Fatalf("%s: no meshes", folder)
		}
		if materials, _ := doc["materials"].([]any); len(materials) == 0 {
			t.Logf("%s: no materials", filepath.Base(folder))
			bare++
		}
	}
	t.Logf("%d costumes: %d failed, %d without materials", len(folders), failed, bare)
}

// A run cycle: bones named as in the model, finite values, unit rotations, and the
// root kept in place.
func TestClipToJSON(t *testing.T) {
	root := dumpRoot(t)
	actor := filepath.Join(root, "3d/actor/ch008001")
	out := filepath.Join(t.TempDir(), "run.json")
	if err := ClipToJSON(filepath.Join(root, "3d/motion/ch008/general/anim_tw_ch008_run_01_lp.assetbundle"), actor, out, 30); err != nil {
		t.Fatal(err)
	}
	data, _ := os.ReadFile(out)
	var clip Clip
	if err := json.Unmarshal(data, &clip); err != nil {
		t.Fatal(err)
	}
	if clip.Duration <= 0 || len(clip.Tracks) < 50 {
		t.Fatalf("duration %v, %d tracks", clip.Duration, len(clip.Tracks))
	}
	legMoves := false
	for _, tr := range clip.Tracks {
		width := 3
		if tr.Type == "quaternion" {
			width = 4
		}
		if len(tr.Values) != len(tr.Times)*width {
			t.Fatalf("%s: %d values for %d times", tr.Name, len(tr.Values), len(tr.Times))
		}
		for i, v := range tr.Values {
			if math.IsNaN(float64(v)) || math.IsInf(float64(v), 0) {
				t.Fatalf("%s: value %d is not finite", tr.Name, i)
			}
		}
		if width == 4 {
			for i := 0; i < len(tr.Values); i += 4 {
				l := math.Sqrt(float64(tr.Values[i]*tr.Values[i] + tr.Values[i+1]*tr.Values[i+1] + tr.Values[i+2]*tr.Values[i+2] + tr.Values[i+3]*tr.Values[i+3]))
				if math.Abs(l-1) > 1e-3 {
					t.Fatalf("%s: rotation length %v", tr.Name, l)
				}
			}
		}
		if tr.Name == "root.position" {
			for i := 0; i < len(tr.Values); i += 3 {
				if tr.Values[i] != tr.Values[0] || tr.Values[i+2] != tr.Values[2] {
					t.Fatal("root motion is not kept in place")
				}
			}
		}
		if strings.HasPrefix(tr.Name, "left_upleg.") {
			first, last := tr.Values[:4], tr.Values[len(tr.Values)/2:len(tr.Values)/2+4]
			legMoves = math.Abs(float64(first[0]-last[0]))+math.Abs(float64(first[1]-last[1])) > 0.05
		}
	}
	if !legMoves {
		t.Fatal("the run cycle does not move the legs")
	}
}

// Without an Avatar, the skeleton's own paths stand in: they must name every path an Avatar would.
func TestHierarchyPaths(t *testing.T) {
	root := dumpRoot(t)
	skeleton := filepath.Join(root, "3d/actor/ch008001/mesh/sk_ch008001.assetbundle")
	a := &assets{byCAB: map[string]*loadedFile{}}
	if err := a.add(skeleton); err != nil {
		t.Fatal(err)
	}
	file := a.byCABOfBundle(skeleton)
	fromAvatar, err := avatarPaths(a, file)
	if err != nil {
		t.Fatal(err)
	}
	fromSkeleton, err := hierarchyPaths(a, file)
	if err != nil {
		t.Fatal(err)
	}
	for crc, path := range fromAvatar {
		if fromSkeleton[crc] != path {
			t.Fatalf("avatar path %q (%d) is %q from the skeleton", path, crc, fromSkeleton[crc])
		}
	}
	// ch010003 has no Avatar; its motions convert all the same.
	out := filepath.Join(t.TempDir(), "idle.json")
	if err := ClipToJSON(filepath.Join(root, "3d/motion/ch010/general/anim_bt_ch010_avoid_01.assetbundle"), filepath.Join(root, "3d/actor/ch010003"), out, 30); err != nil {
		t.Fatal(err)
	}
}

// Weapons convert like costumes; some variants carry only a prefab whose mesh is a sibling's,
// within their series (wp005528 draws wp005505's) or from another series of the type (wp006011).
// An enemy look whose textures sit with its family's first look still comes out textured.
func TestFamilyTextures(t *testing.T) {
	root := dumpRoot(t)
	out := filepath.Join(t.TempDir(), "mt008101.glb")
	if err := CostumeToGLB(filepath.Join(root, "3d/actor", "mt008101"), out, ModelOptions{MaxTexture: 256}); err != nil {
		t.Fatal(err)
	}
	if images, _ := readGLB(t, out)["images"].([]any); len(images) == 0 {
		t.Fatal("mt008101: no textures")
	}
}

// The story characters' shader keeps its colour map in _BaseMap, and pc009001's hair leaves the
// slot empty with its texture beside it: every material comes out textured.
func TestStoryCharacterTextures(t *testing.T) {
	root := dumpRoot(t)
	for _, asset := range []string{"pc004001", "pc009001"} {
		out := filepath.Join(t.TempDir(), asset+".glb")
		if err := CostumeToGLB(filepath.Join(root, "3d/actor", asset), out, ModelOptions{MaxTexture: 256}); err != nil {
			t.Fatal(err)
		}
		for _, m := range readGLB(t, out)["materials"].([]any) {
			pbr := m.(map[string]any)["pbrMetallicRoughness"].(map[string]any)
			if pbr["baseColorTexture"] == nil {
				t.Errorf("%s: %v has no texture", asset, m.(map[string]any)["name"])
			}
		}
	}
}

// Rion's skirt has a coincident reverse layer: its material must cull back faces, as in the game.
// A material the game draws from both sides stays double-sided.
func TestMaterialSides(t *testing.T) {
	root := dumpRoot(t)
	for asset, want := range map[string]bool{"ch008018": false, "wp001006": true} {
		out := filepath.Join(t.TempDir(), asset+".glb")
		if err := CostumeToGLB(filepath.Join(root, "3d/actor", asset), out, ModelOptions{MaxTexture: 256}); err != nil {
			t.Fatal(err)
		}
		found := false
		for _, m := range readGLB(t, out)["materials"].([]any) {
			mat := m.(map[string]any)
			if mat["name"] == "mt_body" {
				found = true
				if mat["doubleSided"] != want {
					t.Errorf("%s: doubleSided is %v", asset, mat["doubleSided"])
				}
			}
		}
		if !found {
			t.Errorf("%s: no mt_body", asset)
		}
	}
}

// The prefab's hair and cloth settings reach the model, with every bone and collider placed on a node.
func TestSprings(t *testing.T) {
	root := dumpRoot(t)
	out := filepath.Join(t.TempDir(), "m.glb")
	if err := CostumeToGLB(filepath.Join(root, "3d/actor/ch008018"), out, ModelOptions{MaxTexture: 256}); err != nil {
		t.Fatal(err)
	}
	doc := readGLB(t, out)
	nodes := doc["nodes"].([]any)
	extras, _ := doc["extras"].(map[string]any)
	list, _ := extras["springs"].([]any)
	if len(list) != 1 {
		t.Fatalf("%d spring managers", len(list))
	}
	spring := list[0].(map[string]any)
	for key, want := range map[string]int{"bones": 53, "colliders": 14, "links": 16} {
		if got := len(spring[key].([]any)); got != want {
			t.Errorf("%d %s, not %d", got, key, want)
		}
	}
	for _, b := range spring["bones"].([]any) {
		bone := b.(map[string]any)
		name := nodes[int(bone["node"].(float64))].(map[string]any)["name"].(string)
		if !strings.HasPrefix(name, "spring_") {
			t.Errorf("%s is not a spring bone", name)
		}
	}
	if spring["ratio"] != 0.5 || spring["rate"] != 30.0 {
		t.Errorf("ratio %v at %v Hz", spring["ratio"], spring["rate"])
	}
}

func TestDoubleSided(t *testing.T) {
	cull := func(v any) Object {
		return Object{Fields: map[string]any{"m_SavedProperties": map[string]any{
			"m_Floats": []any{map[string]any{"first": "_Cull", "second": v}}}}}
	}
	if doubleSided(cull(2.0)) || !doubleSided(cull(0.0)) || !doubleSided(Object{}) {
		t.Error("sides do not follow the material's cull mode")
	}
}

func TestWeaponToGLB(t *testing.T) {
	root := dumpRoot(t)
	for _, w := range []string{"wp001002", "wp005528", "wp006011"} {
		out := filepath.Join(t.TempDir(), w+".glb")
		if err := CostumeToGLB(filepath.Join(root, "3d/actor", w), out, ModelOptions{MaxTexture: 256}); err != nil {
			t.Fatalf("%s: %v", w, err)
		}
		if meshes, _ := readGLB(t, out)["meshes"].([]any); len(meshes) == 0 {
			t.Fatalf("%s: no meshes", w)
		}
	}
}
