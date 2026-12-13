package unityasset

import (
	"os"
	"path/filepath"
	"testing"
)

func TestEnvironmentToGLB(t *testing.T) {
	root := filepath.Join(dumpRoot(t), "3d/background/unique")
	for _, name := range []string{"bg007001", "fd002003", "bg002001", "fd007004", "bg007004", "fd004002", "fd005003", "fd900002", "bg007002", "fd007007", "bg005001", "bg007003", "fd026001", "bg007005"} {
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
			if len(prims) > 64 {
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
