package unityasset

import (
	"encoding/json"
	"math"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestArchiveJointAxes(t *testing.T) {
	identity := jointRotation{0, 0, 0, 1}
	joint := humanJoint{
		driven: true, index: [3]int{0, 1, -1}, pre: identity, post: identity,
		sign: jointPoint{1, -1, 1}, high: jointPoint{math.Pi / 2, math.Pi / 2, 0}, low: jointPoint{-math.Pi / 4, -math.Pi / 4, 0},
	}
	for _, tc := range []struct {
		muscle []float64
		want   jointPoint
	}{
		{[]float64{0, 0}, jointPoint{0, 0, 1}},
		{[]float64{1, 0}, jointPoint{0, -1, 0}},
		{[]float64{0, 1}, jointPoint{-1, 0, 0}},
		{[]float64{-1, 0}, jointPoint{0, math.Sqrt(.5), math.Sqrt(.5)}},
	} {
		q := joint.rotate(tc.muscle)
		got := q.apply(jointPoint{0, 0, 1})
		for i, expected := range tc.want {
			if math.Abs(got[i]-expected) > 1e-7 {
				t.Errorf("muscles %v gave %v, want %v", tc.muscle, got, tc.want)
				break
			}
		}
	}
	joint.driven = false
	joint.rest = identity
	if joint.rotate(nil) != identity {
		t.Fatal("undriven joints must keep their rest rotation")
	}
}

func TestArchivePersonaAndMaterialRepairs(t *testing.T) {
	root := dumpRoot(t)
	for id, expected := range map[string]int{"ch044001": 3, "ch045001": 2, "ch046001": 9, "ch047001": 7,
		"sp005001": 0, "oa051001": 0, "mt024001": 1, "ch019001": 0, "pc004002": 0} {
		t.Run(id, func(t *testing.T) {
			target := filepath.Join(t.TempDir(), "model.glb")
			if err := CostumeToGLB(filepath.Join(root, "3d", "actor", id), target, ModelOptions{MaxTexture: 128}); err != nil {
				t.Fatal(err)
			}
			glb := readGLB(t, target)
			group := 0
			for _, entry := range glb["nodes"].([]any) {
				node := entry.(map[string]any)
				extras, _ := node["extras"].(map[string]any)
				if node["mesh"] != nil && extras["rendererGroup"] == float64(1) {
					group++
				}
			}
			if group != expected {
				t.Errorf("got %d grouped meshes, want %d", group, expected)
			}
			materials := glb["materials"].([]any)
			for _, mesh := range glb["meshes"].([]any) {
				for _, entry := range mesh.(map[string]any)["primitives"].([]any) {
					index, ok := entry.(map[string]any)["material"].(float64)
					if !ok {
						t.Fatal("visible primitive has no material")
					}
					material := materials[int(index)].(map[string]any)
					pbr, _ := material["pbrMetallicRoughness"].(map[string]any)
					if pbr["baseColorTexture"] == nil {
						t.Errorf("untextured material %v", material["name"])
					}
				}
			}
		})
	}
}

func TestArchiveStoryAndFace(t *testing.T) {
	root := dumpRoot(t)
	for _, tc := range []struct {
		actor, clip string
		parts       int
	}{
		{"pc004001", "anim_pb_pc004_an_0301001_01_01_per_st_lp_en", 3},
		{"pc004002", "anim_pb_pc004_an_dizzywalk_01_lp", 1},
		{"ch044001", "anim_fc_ch044_anger_lp", 1},
	} {
		t.Run(tc.actor, func(t *testing.T) {
			target := filepath.Join(t.TempDir(), "motion.json")
			bundle := filepath.Join(root, "3d", "motion", tc.actor[:5], "general", tc.clip+".assetbundle")
			if err := ClipToJSON(bundle, filepath.Join(root, "3d", "actor", tc.actor), target, 30); err != nil {
				t.Fatal(err)
			}
			data, err := os.ReadFile(target)
			if err != nil {
				t.Fatal(err)
			}
			var result struct {
				Clip
				First string
				Parts []Clip
			}
			if err = json.Unmarshal(data, &result); err != nil {
				t.Fatal(err)
			}
			if result.Name != tc.clip || len(result.Parts)+1 != tc.parts {
				t.Fatalf("unexpected clip %s with %d extra parts", result.Name, len(result.Parts))
			}
			if tc.parts == 3 && (!strings.HasSuffix(result.First, "_st") || !strings.HasSuffix(result.Parts[0].Name, "_lp") || !strings.HasSuffix(result.Parts[1].Name, "_en")) {
				t.Fatal("phases out of order")
			}
			for _, part := range append([]Clip{result.Clip}, result.Parts...) {
				if len(part.Tracks) == 0 || part.Duration <= 0 {
					t.Fatal("empty performance")
				}
				for _, track := range part.Tracks {
					dimension := 3
					if track.Type == "quaternion" {
						dimension = 4
					}
					if len(track.Times) == 0 || len(track.Values) != dimension*len(track.Times) {
						t.Fatalf("bad track %s", track.Name)
					}
					for i := 1; i < len(track.Times); i++ {
						if track.Times[i] <= track.Times[i-1] {
							t.Fatalf("sample times out of order on %s", track.Name)
						}
					}
				}
			}
		})
	}
}
