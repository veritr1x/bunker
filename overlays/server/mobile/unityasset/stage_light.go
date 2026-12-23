package unityasset

import (
	"math"
	"regexp"
	"sort"
	"strings"
)

// This file reads what lights a set in the game besides its lightmaps: the probes that light movable
// pieces, the pictures shiny surfaces reflect, and the profiles that set the sun, the haze and the final
// colours of each place. All positions and directions stay in Unity's space; the viewer mirrors x.

// stagePlaces finds where objects stand in the set, and whether they are switched on.
func stagePlaces(scene *SerializedFile) (func(obj int64) ([3][4]float64, bool), error) {
	objects, err := scene.Objects(classIDs["GameObject"])
	if err != nil {
		return nil, err
	}
	on := make(map[int64]bool)
	for _, o := range objects {
		on[o.PathID] = truth(o.Fields["m_IsActive"])
	}
	transforms, err := scene.Objects(classIDs["Transform"])
	if err != nil {
		return nil, err
	}
	byID, byObject := make(map[int64]Object), make(map[int64]Object)
	for _, t := range transforms {
		_, obj := pptr(t.Fields["m_GameObject"])
		byID[t.PathID], byObject[obj] = t, t
	}
	return func(obj int64) ([3][4]float64, bool) {
		world := [3][4]float64{{1, 0, 0, 0}, {0, 1, 0, 0}, {0, 0, 1, 0}}
		for t, ok := byObject[obj]; ok; {
			_, holder := pptr(t.Fields["m_GameObject"])
			if !on[holder] {
				return world, false
			}
			world = compose(pieceMatrix(t.Fields), world)
			_, parent := pptr(t.Fields["m_Father"])
			t, ok = byID[parent]
		}
		return world, on[obj]
	}, nil
}

var defaultLook = regexp.MustCompile(`ppv_default_(\d+)`)

// usualLooks tells which volumes give the set its everyday look, by the names on the way down to them. A set
// used again in a character's story has a second look for it ("charaquest"), and a third-year chapter may
// have its own numbered "ppv_default" group; the game switches between them, so only the first is on here.
func usualLooks(scene *SerializedFile) (func(obj int64) bool, error) {
	objects, err := scene.Objects(classIDs["GameObject"])
	if err != nil {
		return nil, err
	}
	transforms, err := scene.Objects(classIDs["Transform"])
	if err != nil {
		return nil, err
	}
	names, byID, byObject := map[int64]string{}, map[int64]Object{}, map[int64]Object{}
	for _, o := range objects {
		names[o.PathID], _ = o.Fields["m_Name"].(string)
	}
	for _, t := range transforms {
		_, obj := pptr(t.Fields["m_GameObject"])
		byID[t.PathID], byObject[obj] = t, t
	}
	first := ""
	for _, name := range names {
		if m := defaultLook.FindStringSubmatch(name); m != nil && (first == "" || m[1] < first) {
			first = m[1]
		}
	}
	return func(obj int64) bool {
		for t, ok := byObject[obj]; ok; {
			_, holder := pptr(t.Fields["m_GameObject"])
			name := names[holder]
			if strings.Contains(name, "charaquest") || strings.Contains(name, "core_damage") {
				return false
			}
			if m := defaultLook.FindStringSubmatch(name); m != nil && m[1] != first {
				return false
			}
			_, parent := pptr(t.Fields["m_Father"])
			t, ok = byID[parent]
		}
		return true
	}, nil
}

// lightProbes holds the baked light at points in the set's air, as second-order spherical harmonics.
type lightProbes struct {
	at    [][3]float64
	light [][27]float64
	near  map[[3]int32][27]float64
}

func harmonics(v any) (out [27]float64) {
	fields, _ := v.(map[string]any)
	for i := range out {
		key := []byte("sh[ 0]")
		if i > 9 {
			key[3] = byte('0' + i/10)
		}
		key[4] = byte('0' + i%10)
		out[i], _ = fields[string(key)].(float64)
	}
	return out
}

func stageProbes(scene, library *SerializedFile) *lightProbes {
	p := &lightProbes{near: map[[3]int32][27]float64{}}
	for _, file := range []*SerializedFile{scene, library} {
		found, _ := file.Objects(classIDs["LightProbes"])
		for _, o := range found {
			data, _ := o.Fields["m_Data"].(map[string]any)
			positions, _ := data["m_Positions"].([]any)
			lights, _ := o.Fields["m_BakedCoefficients"].([]any)
			for i := range min(len(positions), len(lights)) {
				at := vec(positions[i], "x", "y", "z")
				p.at, p.light = append(p.at, [3]float64{at[0], at[1], at[2]}), append(p.light, harmonics(lights[i]))
			}
		}
	}
	if len(p.at) == 0 { // the light of the open sky
		if settings, _ := scene.Objects(classIDs["RenderSettings"]); len(settings) > 0 {
			p.at, p.light = [][3]float64{{}}, [][27]float64{harmonics(settings[0].Fields["m_AmbientProbe"])}
		}
	}
	return p
}

// around blends the four nearest probes. Points in the same half-metre cell share the answer.
func (p *lightProbes) around(x, y, z float64) [27]float64 {
	cell := [3]int32{int32(math.Floor(x * 2)), int32(math.Floor(y * 2)), int32(math.Floor(z * 2))}
	if light, ok := p.near[cell]; ok {
		return light
	}
	const count = 4
	best, which := [count]float64{}, [count]int{-1, -1, -1, -1}
	for i, at := range p.at {
		dx, dy, dz := at[0]-x, at[1]-y, at[2]-z
		d := dx*dx + dy*dy + dz*dz
		for k := range which {
			if which[k] < 0 || d < best[k] {
				copy(best[k+1:], best[k:count-1])
				copy(which[k+1:], which[k:count-1])
				best[k], which[k] = d, i
				break
			}
		}
	}
	var out [27]float64
	total := 0.0
	for k, i := range which {
		if i < 0 {
			continue
		}
		weight := 1 / (best[k] + .01)
		total += weight
		for j, v := range p.light[i] {
			out[j] += v * weight
		}
	}
	for j := range out {
		out[j] /= max(total, 1e-9)
	}
	p.near[cell] = out
	return out
}

// lit is the light on one vertex. The mesh has x mirrored. Bytes hold the square root of a quarter of it.
func (p *lightProbes) lit(at, normal [3]float32) (out [4]uint8) {
	x, y, z := -float64(normal[0]), float64(normal[1]), float64(normal[2])
	if length := math.Sqrt(x*x + y*y + z*z); length > 0 {
		x, y, z = x/length, y/length, z/length
	}
	light := p.around(-float64(at[0]), float64(at[1]), float64(at[2]))
	out[3] = 255
	for i := range 3 {
		c := light[i*9 : i*9+9]
		v := c[0] - c[6] + c[3]*x + c[1]*y + c[2]*z + c[4]*x*y + c[5]*y*z + 3*c[6]*z*z + c[7]*x*z + c[8]*(x*x-y*y)
		out[i] = uint8(math.Sqrt(min(max(v, 0)/4, 1))*255 + .5)
	}
	return out
}

// stageReflections stores the surroundings baked at each reflection probe: six faces, each followed by its
// blurrier copies, which Unity made for rougher surfaces. Sets with many probes keep the smaller copies only.
func (g *gltfBuilder) stageReflections(a *assets, scene *loadedFile, place func(int64) ([3][4]float64, bool)) []any {
	found, _ := scene.sf.Objects(classIDs["ReflectionProbe"])
	limit := 128
	if len(found) > 3 {
		limit = 64
	}
	var out []any
	stored := map[int64]map[string]any{}
	for _, probe := range found {
		_, obj := pptr(probe.Fields["m_GameObject"])
		world, on := place(obj)
		if !on || !truth(probe.Fields["m_Enabled"]) {
			continue
		}
		file, tex, ok := a.resolve(scene, probe.Fields["m_BakedTexture"])
		if !ok || tex.ClassID != classIDs["Cubemap"] {
			continue
		}
		picture := stored[tex.PathID]
		if picture == nil {
			if picture = g.reflection(file, tex, limit); picture == nil {
				continue
			}
			stored[tex.PathID] = picture
		}
		size, offset := vec(probe.Fields["m_BoxSize"], "x", "y", "z"), vec(probe.Fields["m_BoxOffset"], "x", "y", "z")
		power, _ := probe.Fields["m_IntensityMultiplier"].(float64)
		entry := map[string]any{"centre": []float64{world[0][3] + offset[0], world[1][3] + offset[1], world[2][3] + offset[2]},
			"size": size, "power": power, "importance": num(probe.Fields["m_Importance"])}
		for k, v := range picture {
			entry[k] = v
		}
		out = append(out, entry)
	}
	return out
}

func (g *gltfBuilder) reflection(file *loadedFile, tex Object, limit int) map[string]any {
	side, format, mips := num(tex.Fields["m_Width"]), num(tex.Fields["m_TextureFormat"]), num(tex.Fields["m_MipCount"])
	data, err := imageData(file.bundle, tex.Fields)
	if err != nil || side < 1 || side > 2048 || mips < 1 {
		return nil
	}
	step := len(data) / 6
	skip := 0
	for side>>skip > limit && skip < mips-1 {
		skip++
	}
	levels := make([][]byte, mips-skip) // all six faces of one size, then the next size
	for face := range 6 {
		at := face * step
		for mip := range mips {
			s := max(side>>mip, 1)
			size := faceBytes(format, s)
			if size == 0 || at+size > (face+1)*step {
				return nil
			}
			if mip >= skip {
				pixels, err := decodePixels(format, s, s, data[at:at+size])
				if err != nil {
					return nil
				}
				levels[mip-skip] = append(levels[mip-skip], pixels...)
			}
			at += size
		}
	}
	var all []byte
	for _, level := range levels {
		all = append(all, level...)
	}
	gain := 1.0
	const doubled = 7 // stored at half brightness
	if num(tex.Fields["m_LightmapFormat"]) == doubled {
		gain = 4.59479380
	}
	return map[string]any{"view": g.view(all, 0), "side": side >> skip, "mips": mips - skip, "skipped": skip, "gain": gain}
}

// faceBytes is the size of a square picture in one of the formats reflections are stored in.
func faceBytes(format, side int) int {
	switch {
	case format >= formatASTC && format <= 59:
		n := astcBlocks[(format-formatASTC)%6]
		return (side + n - 1) / n * ((side + n - 1) / n) * 16
	case format == formatETC1 || format == formatETC2RGB:
		return (side + 3) / 4 * ((side + 3) / 4) * 8
	case format == formatETC2RGBA8:
		return (side + 3) / 4 * ((side + 3) / 4) * 16
	case format == formatRGBA32 || format == formatARGB32:
		return side * side * 4
	case format == formatRGB24:
		return side * side * 3
	}
	return 0
}

// stageGrades reads the set's post-processing volumes: boxes in which a profile sets the sun, the haze, the
// sky's strength, the glow of bright things and the final colours. Only what a profile overrides is written.
func stageGrades(a *assets, scene *loadedFile, place func(int64) ([3][4]float64, bool)) []any {
	volumes, _ := scene.sf.ObjectsWith(classIDs["MonoBehaviour"], "sharedProfile")
	boxes := map[int64]Object{}
	colliders, _ := scene.sf.Objects(classIDs["BoxCollider"])
	for _, c := range colliders {
		_, obj := pptr(c.Fields["m_GameObject"])
		if _, ok := boxes[obj]; !ok {
			boxes[obj] = c
		}
	}
	type graded struct {
		priority float64
		entry    map[string]any
	}
	var list []graded
	usual, err := usualLooks(scene.sf)
	if err != nil {
		return nil
	}
	for _, v := range volumes {
		_, obj := pptr(v.Fields["m_GameObject"])
		world, on := place(obj)
		file, profile, ok := a.resolve(scene, v.Fields["sharedProfile"])
		if !on || !ok || !truth(v.Fields["m_Enabled"]) || !truth(v.Fields["weight"]) || !usual(obj) {
			continue
		}
		entry := map[string]any{}
		settings, _ := profile.Fields["settings"].([]any)
		for _, ref := range settings {
			_, setting, ok := a.resolve(file, ref)
			if !ok || !truth(setting.Fields["active"]) {
				continue
			}
			enabled, _ := setting.Fields["enabled"].(map[string]any)
			if enabled == nil || !truth(enabled["value"]) {
				continue
			}
			kind := ""
			for name, field := range map[string]string{"bloom": "diffusion", "vignette": "roundness", "colour": "toneCurveToeStrength", "light": "mainLightRotation"} {
				if setting.Fields[field] != nil {
					kind = name
				}
			}
			if kind == "" {
				continue
			}
			values := map[string]any{}
			for name, field := range setting.Fields {
				parameter, _ := field.(map[string]any)
				if parameter == nil || !truth(parameter["overrideState"]) || name == "enabled" {
					continue
				}
				if value := plain(parameter["value"]); value != nil {
					values[name] = value
				}
			}
			entry[kind] = values
		}
		if len(entry) == 0 {
			continue
		}
		if !truth(v.Fields["isGlobal"]) {
			box, ok := boxes[obj]
			if !ok {
				continue
			}
			centre, size := vec(box.Fields["m_Center"], "x", "y", "z"), vec(box.Fields["m_Size"], "x", "y", "z")
			box3 := compose(world, [3][4]float64{{size[0], 0, 0, centre[0]}, {0, size[1], 0, centre[1]}, {0, 0, size[2], centre[2]}})
			entry["box"] = [][4]float64{box3[0], box3[1], box3[2]}
		}
		priority, _ := v.Fields["priority"].(float64)
		list = append(list, graded{priority, entry})
	}
	sort.SliceStable(list, func(i, j int) bool { return list[i].priority < list[j].priority })
	out := make([]any, len(list))
	for i, g := range list {
		out[i] = g.entry
	}
	return out
}

// plain turns a profile's value into a number or a list of numbers; anything else is left out.
func plain(v any) any {
	switch v := v.(type) {
	case float64, int64:
		return v
	case bool:
		return map[bool]int{true: 1}[v]
	case map[string]any:
		for _, keys := range [][]string{{"r", "g", "b", "a"}, {"x", "y", "z", "w"}, {"x", "y", "z"}, {"x", "y"}} {
			if _, ok := v[keys[len(keys)-1]].(float64); ok && len(v) == len(keys) {
				return vec(v, keys...)
			}
		}
	}
	return nil
}

// stageSun is the set's main light where no profile changes it.
func stageSun(scene *SerializedFile, place func(int64) ([3][4]float64, bool)) map[string]any {
	lights, _ := scene.Objects(classIDs["Light"])
	for _, l := range lights {
		_, obj := pptr(l.Fields["m_GameObject"])
		world, on := place(obj)
		const directional = 1
		if !on || !truth(l.Fields["m_Enabled"]) || num(l.Fields["m_Type"]) != directional {
			continue
		}
		power, _ := l.Fields["m_Intensity"].(float64)
		// Unity lights shine along their own z.
		return map[string]any{"from": []float64{-world[0][2], -world[1][2], -world[2][2]},
			"colour": vec(l.Fields["m_Color"], "r", "g", "b"), "power": power}
	}
	return nil
}
