package unityasset

import (
	"math"
	"os"
	"path/filepath"
	"testing"
)

func TestEnvironmentToGLB(t *testing.T) {
	root := filepath.Join(dumpRoot(t), "3d/background/unique")
	for _, name := range []string{"bg007001", "fd002003", "bg002001", "fd007004", "bg007004", "fd004002", "fd005003", "fd900002", "bg007002", "fd007007", "bg005001", "bg007003", "fd026001", "bg007005", "tw002001"} {
		t.Run(name, func(t *testing.T) {
			folder := filepath.Join(root, name)
			if _, err := os.Stat(filepath.Join(folder, name+".assetbundle")); os.IsNotExist(err) {
				t.Skip("not in this revision")
			}
			out := filepath.Join(t.TempDir(), "scenery.glb")
			if err := EnvironmentToGLB(folder, out, ModelOptions{MaxTexture: 128}); err != nil {
				t.Fatal(err)
			}
			doc := readGLB(t, out)
			materials := doc["materials"].([]any)
			prims := doc["meshes"].([]any)[0].(map[string]any)["primitives"].([]any)
			accessors := doc["accessors"].([]any)
			extras, _ := doc["extras"].(map[string]any)
			sky, _ := extras["sky"].(map[string]any)
			faces, _ := sky["faces"].([]any)
			if black := name == "fd004002" || name == "fd900002"; sky == nil || black != (len(faces) == 0) || !black && len(faces) != 6 {
				t.Errorf("sky %v", sky)
			}
			if len(prims) > 64 && name != "tw002001" { // that one is a whole tower
				t.Fatalf("%d unmerged batches", len(prims))
			}
			indices, mapped := 0, 0
			for _, p := range prims {
				prim := p.(map[string]any)
				attrs := prim["attributes"].(map[string]any)
				position := accessors[int(attrs["POSITION"].(float64))].(map[string]any)
				for _, field := range []string{"NORMAL", "TEXCOORD_0", "TEXCOORD_1"} {
					attr := accessors[int(attrs[field].(float64))].(map[string]any)
					if attr["count"] != position["count"] {
						t.Fatalf("%s missing for part of the set", field)
					}
				}
				index := accessors[int(prim["indices"].(float64))].(map[string]any)
				indices += int(index["count"].(float64))
				mat := materials[int(prim["material"].(float64))].(map[string]any)
				pbr := mat["pbrMetallicRoughness"].(map[string]any)
				if _, ok := pbr["baseColorTexture"]; ok {
					mapped++
				}
			}
			if indices < 30000 || indices%3 != 0 || mapped < 2 {
				t.Errorf("%d indices, %d textured batches", indices, mapped)
			}
		})
	}
}

// Two ways to store a sky: the panorama's faces must meet where a cube's faces do.
func TestPanoramaFaces(t *testing.T) {
	const w, h, side = 256, 128, 64
	wide := make([]byte, w*h*4)
	for y := 0; y < h; y++ {
		for x := 0; x < w; x++ {
			lat, lon := (float64(y)+.5)/h*math.Pi, (float64(x)+.5)/w*2*math.Pi
			p := (y*w + x) * 4
			// The picture's own direction, as colour.
			wide[p] = byte(127.5 - 127*math.Sin(lat)*math.Cos(lon))
			wide[p+1] = byte(127.5 - 127*math.Cos(lat))
			wide[p+2] = byte(127.5 + 127*math.Sin(lat)*math.Sin(lon))
		}
	}
	for face, want := range [][3]int{{254, 127, 127}, {0, 127, 127}, {127, 254, 127}, {127, 0, 127}, {127, 127, 254}, {127, 127, 0}} {
		got := panoramaFace(wide, w, h, face, side)
		at := (side/2*side + side/2) * 4
		for c, v := range want {
			if d := int(got.RGBA[at+c]) - v; d < -6 || d > 6 {
				t.Errorf("face %d centre %v, want %v", face, got.RGBA[at:at+3], want)
				break
			}
		}
	}
	// The top edge of +Z continues at the bottom edge of +Y.
	front, up := panoramaFace(wide, w, h, 4, side), panoramaFace(wide, w, h, 2, side)
	for x := 0; x < side; x++ {
		for c := 0; c < 3; c++ {
			if d := int(front.RGBA[x*4+c]) - int(up.RGBA[((side-1)*side+x)*4+c]); d < -6 || d > 6 {
				t.Fatalf("seam at %d", x)
			}
		}
	}
}

// What the set's own shader and separate pieces add: least triangles, painted-over and glowing surfaces.
func TestEnvironmentDetails(t *testing.T) {
	root := filepath.Join(dumpRoot(t), "3d/background/unique")
	for name, want := range map[string][3]int{"fd026001": {130000, 0, 1}, "fd007004": {0, 1, 0}, "bg007002": {0, 1, 1}} {
		t.Run(name, func(t *testing.T) {
			folder := filepath.Join(root, name)
			if _, err := os.Stat(filepath.Join(folder, name+".assetbundle")); os.IsNotExist(err) {
				t.Skip("not in this revision")
			}
			out := filepath.Join(t.TempDir(), "scenery.glb")
			if err := EnvironmentToGLB(folder, out, ModelOptions{MaxTexture: 64}); err != nil {
				t.Fatal(err)
			}
			doc := readGLB(t, out)
			var got [3]int
			for _, p := range doc["meshes"].([]any)[0].(map[string]any)["primitives"].([]any) {
				prim := p.(map[string]any)
				got[0] += int(doc["accessors"].([]any)[int(prim["indices"].(float64))].(map[string]any)["count"].(float64)) / 3
				extras := doc["materials"].([]any)[int(prim["material"].(float64))].(map[string]any)["extras"].(map[string]any)
				_, painted := prim["attributes"].(map[string]any)["_MIX"]
				if extras["layers"] != nil {
					got[1]++
					if !painted {
						t.Error("no vertex colours to mix by")
					}
				}
				if extras["glow"] != nil {
					got[2]++
				}
			}
			for i, n := range want {
				if got[i] < n {
					t.Errorf("triangles, painted, glowing: %v, want at least %v", got, want)
					break
				}
			}
			if fog, _ := doc["extras"].(map[string]any)["fog"].(map[string]any); fog["density"].(float64) <= 0 {
				t.Errorf("fog %v", fog)
			}
		})
	}
}

// What the game adds to a set's textures and lightmaps: relief, reflections, cloth, particles and the everyday
// colour profile, without those that belong to a character's story.
func TestEnvironmentEffects(t *testing.T) {
	root := filepath.Join(dumpRoot(t), "3d/background/unique")
	for name, want := range map[string]struct{ relief, cloth, reflections, grades, kinds, places int }{
		"bg007003": {5, 1, 1, 1, 1, 1}, "fd002003": {30, 0, 4, 3, 1, 32}, "fd003001": {50, 5, 1, 1, 0, 0},
	} {
		t.Run(name, func(t *testing.T) {
			folder := filepath.Join(root, name)
			if _, err := os.Stat(filepath.Join(folder, name+".assetbundle")); os.IsNotExist(err) {
				t.Skip("not in this revision")
			}
			out := filepath.Join(t.TempDir(), "scenery.glb")
			if err := EnvironmentToGLB(folder, out, ModelOptions{MaxTexture: 64}); err != nil {
				t.Fatal(err)
			}
			doc := readGLB(t, out)
			extras := doc["extras"].(map[string]any)
			textures := len(doc["textures"].([]any))
			relief, cloth := 0, 0
			for _, m := range doc["materials"].([]any) {
				own, _ := m.(map[string]any)["extras"].(map[string]any)
				base, _ := own["base"].(map[string]any)
				if index, ok := base["relief"].(float64); ok && int(index) < textures {
					relief++
				}
				if own["cloth"] != nil {
					cloth++
				}
			}
			if relief < want.relief || cloth < want.cloth {
				t.Errorf("%d surfaces with relief, %d of cloth, want %v", relief, cloth, want)
			}
			views := doc["bufferViews"].([]any)
			reflections, _ := extras["reflections"].([]any)
			for _, r := range reflections {
				probe := r.(map[string]any)
				side, size := int(probe["side"].(float64)), 0
				for mip := 0; mip < int(probe["mips"].(float64)); mip++ {
					at := max(1, side>>mip)
					size += at * at * 4 * 6
				}
				if got := views[int(probe["view"].(float64))].(map[string]any)["byteLength"].(float64); int(got) != size {
					t.Errorf("reflection of %v bytes, want %d", got, size)
				}
			}
			grades, _ := extras["grades"].([]any)
			if len(reflections) != want.reflections || len(grades) != want.grades {
				t.Errorf("%d reflections, %d profiles, want %v", len(reflections), len(grades), want)
			}
			if colour, _ := grades[0].(map[string]any)["colour"].(map[string]any); colour["tonemapper"] == nil {
				t.Errorf("no final colours in %v", grades[0])
			}
			effects, _ := extras["effects"].(map[string]any)
			kinds, _ := effects["kinds"].([]any)
			places, _ := effects["places"].([]any)
			if len(kinds) != want.kinds || len(places) != want.places {
				t.Errorf("%d kinds of particles in %d places, want %v", len(kinds), len(places), want)
			}
			for _, p := range places {
				if len(p.([]any)) != 16 {
					t.Fatalf("place %v", p)
				}
			}
		})
	}
}

// A copy turned, scaled and mirrored by the game keeps its front outside.
func TestLoosePiecePlacement(t *testing.T) {
	// In Unity: a triangle at x 1 facing +z, stored with x mirrored and its winding turned round.
	from := &meshData{positions: [][3]float32{{-1, 0, 0}, {-2, 0, 0}, {-1, 1, 0}}, normals: [][3]float32{{0, 0, 1}, {0, 0, 1}, {0, 0, 1}},
		uvs: make([][2]float32, 3), lightUV: [][2]float32{{0, 1}, {1, 1}, {0, 0}}, uv2: make([][2]float32, 3), uv3: make([][2]float32, 3),
		colours: make([][4]uint8, 3), triangles: []uint32{0, 2, 1}, firstIndex: []int{0, 3}}
	xyz := func(x, y, z float64) map[string]any { return map[string]any{"x": x, "y": y, "z": z} }
	turn := xyz(0, math.Sqrt2/2, 0) // a quarter turn about y
	turn["w"] = math.Sqrt2 / 2
	for _, x := range []float64{2, -2} {
		out := &meshData{}
		out.add(from, 0, loosePiece{lightST: []float64{.5, .5, .25, 0},
			world: pieceMatrix(map[string]any{"m_LocalPosition": xyz(10, 0, 0), "m_LocalScale": xyz(x, 1, 1), "m_LocalRotation": turn})})
		// Unity: (1,0,0) scaled to x, turned to z -x, moved by 10; x mirrored for glTF.
		near := func(a, b float32) bool { return a-b < 1e-4 && b-a < 1e-4 }
		if p := out.positions[0]; !near(p[0], -10) || !near(p[1], 0) || !near(p[2], float32(-x)) {
			t.Errorf("scale %v placed at %v", x, p)
		}
		if n := out.normals[0]; !near(n[0], -1) || !near(n[2], 0) {
			t.Errorf("scale %v faces %v", x, n)
		}
		var v [3][3]float32
		for i := range v {
			v[i] = out.positions[out.triangles[i]]
		}
		// The winding's own normal agrees with the lit side in the same way as before the move.
		front := func(v [3][3]float32, n [3]float32) bool {
			var a, b [3]float32
			for i := range a {
				a[i], b[i] = v[1][i]-v[0][i], v[2][i]-v[0][i]
			}
			return (a[1]*b[2]-a[2]*b[1])*n[0]+(a[2]*b[0]-a[0]*b[2])*n[1]+(a[0]*b[1]-a[1]*b[0])*n[2] > 0
		}
		if was := front([3][3]float32{from.positions[0], from.positions[2], from.positions[1]}, from.normals[0]); front(v, out.normals[0]) != was {
			t.Errorf("scale %v turned inside out", x)
		}
		if l := out.lightUV[0]; !near(l[0], .25) || !near(l[1], 1) {
			t.Errorf("light at %v", l)
		}
	}
}

func TestMissingEnvironment(t *testing.T) {
	root := t.TempDir()
	target := filepath.Join(root, "missing.glb")
	if EnvironmentToGLB(filepath.Join(root, "bg007001"), target, ModelOptions{}) == nil {
		t.Fatal("accepted a missing stage")
	}
	if _, err := os.Stat(target); !os.IsNotExist(err) {
		t.Fatal("partial cache entry left after failure")
	}
}

// Haze, holograms and smoke may sit in the scene itself, with their materials in the shared libraries.
func TestSceneEffects(t *testing.T) {
	root := filepath.Join(dumpRoot(t), "3d/background/unique")
	for name, want := range map[string]string{"bg002001": "main", "tw003002": "glass", "fd011009": "holo", "tw001004": ""} {
		t.Run(name, func(t *testing.T) {
			folder := filepath.Join(root, name)
			if _, err := os.Stat(filepath.Join(folder, name+".assetbundle")); os.IsNotExist(err) {
				t.Skip("not in this revision")
			}
			out := filepath.Join(t.TempDir(), "scenery.glb")
			if err := EnvironmentToGLB(folder, out, ModelOptions{MaxTexture: 64}); err != nil {
				t.Fatal(err)
			}
			effects, _ := readGLB(t, out)["extras"].(map[string]any)["effects"].(map[string]any)
			paints, _ := effects["paints"].([]any)
			found := false
			for _, p := range paints {
				found = found || p.(map[string]any)[want] != nil
			}
			if want == "" { // its particles wait for a figure that only the game puts there
				if len(paints) > 0 && effects["places"] != nil {
					t.Error("particles without the surface they start on")
				}
			} else if !found {
				t.Errorf("no %s among %d paints", want, len(paints))
			}
		})
	}
}

func TestSkyToGLB(t *testing.T) {
	folder := filepath.Join(dumpRoot(t), "3d/background/unique/fd005001")
	if _, err := os.Stat(folder); os.IsNotExist(err) {
		t.Skip("not in this revision")
	}
	out := filepath.Join(t.TempDir(), "sky.glb")
	if err := SkyToGLB(folder, out, ModelOptions{MaxTexture: 64}); err != nil {
		t.Fatal(err)
	}
	doc := readGLB(t, out)
	extras := doc["extras"].(map[string]any)
	if extras["sky"] == nil || extras["grades"] == nil || doc["meshes"] != nil {
		t.Errorf("a sky alone, got %v", extras)
	}
}
