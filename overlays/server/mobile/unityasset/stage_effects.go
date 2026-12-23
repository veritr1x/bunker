package unityasset

import (
	"encoding/hex"
	"encoding/json"
	"fmt"
	"math"
	"os"
	"path"
	"path/filepath"
	"sort"
	"strings"

	"golang.org/x/crypto/md4"
)

// A set's smoke, fire, snow and dust are particle systems in bundles beside it. The game starts them with
// the set. This writes down how each looping one behaves, for effects.js to play: what the particles are
// painted with, how many are born and where, and how their size, colour and path change over their lives.

// addWithParts opens a bundle and everything it says it needs.
func (a *assets) addWithParts(root, bundle string, seen map[string]bool) {
	if seen[bundle] {
		return
	}
	seen[bundle] = true
	if a.add(bundle) != nil {
		return
	}
	for _, f := range a.byCAB {
		if f.path != bundle {
			continue
		}
		lists, _ := f.sf.Objects(classIDs["AssetBundle"])
		for _, list := range lists {
			names, _ := list.Fields["m_Dependencies"].([]any)
			for _, n := range names {
				if name, _ := n.(string); name != "" && !strings.Contains(name, "..") {
					a.addWithParts(root, filepath.Join(root, filepath.FromSlash(strings.ReplaceAll(name, ")", "/"))+".assetbundle"), seen)
				}
			}
		}
	}
}

// addShared opens the shared effect materials and shapes a scene refers to. A scene does not list what it
// needs; it only names files by a hash of their paths.
func (a *assets) addShared(root string, seen map[string]bool, files ...*loadedFile) {
	missing := map[string]bool{}
	for _, f := range files {
		for _, name := range f.sf.Externals {
			if name = path.Base(name); strings.HasPrefix(name, "CAB-") && a.byCAB[name] == nil {
				missing[name] = true
			}
		}
	}
	if len(missing) == 0 {
		return
	}
	for _, folder := range []string{"material", "mesh"} {
		entries, _ := os.ReadDir(filepath.Join(root, "effect", folder))
		for _, e := range entries {
			name, ok := strings.CutSuffix(e.Name(), ".assetbundle")
			hash := md4.New()
			hash.Write([]byte("effect)" + folder + ")" + name))
			if ok && missing["CAB-"+hex.EncodeToString(hash.Sum(nil))] {
				a.addWithParts(root, filepath.Join(root, "effect", folder, e.Name()), seen)
			}
		}
	}
}

const curveSteps = 33

func round4(v float64) float64 { return math.Round(v*1e4) / 1e4 }

// curveAt evaluates a Unity AnimationCurve.
func curveAt(v any, at float64) float64 {
	fields, _ := v.(map[string]any)
	keys, _ := fields["m_Curve"].([]any)
	if len(keys) == 0 {
		return 0
	}
	key := func(i int) []float64 { return vec(keys[i], "time", "value", "inSlope", "outSlope") }
	before := key(0)
	if at <= before[0] {
		return before[1]
	}
	for i := 1; i < len(keys); i++ {
		after := key(i)
		if at < after[0] {
			dt := after[0] - before[0]
			if math.IsInf(before[3], 0) || math.IsInf(after[2], 0) {
				return before[1]
			}
			t := (at - before[0]) / dt
			t2, t3 := t*t, t*t*t
			return (2*t3-3*t2+1)*before[1] + (t3-2*t2+t)*before[3]*dt + (3*t2-2*t3)*after[1] + (t3-t2)*after[2]*dt
		}
		before = after
	}
	return before[1]
}

// span is one of Unity's particle values over a life: the lowest and the highest it can be at each step.
// A value that never changes takes one step.
func span(v any) (low, high []float64) {
	fields, _ := v.(map[string]any)
	top, _ := fields["scalar"].(float64)
	bottom, _ := fields["minScalar"].(float64)
	switch num(fields["minMaxState"]) {
	case 0:
		return []float64{round4(top)}, []float64{round4(top)}
	case 3:
		return []float64{round4(bottom)}, []float64{round4(top)}
	case 1:
		for i := range curveSteps {
			high = append(high, round4(top*curveAt(fields["maxCurve"], float64(i)/(curveSteps-1))))
		}
		return high, high
	}
	for i := range curveSteps {
		at := float64(i) / (curveSteps - 1)
		low, high = append(low, round4(bottom*curveAt(fields["minCurve"], at))), append(high, round4(top*curveAt(fields["maxCurve"], at)))
	}
	return low, high
}

func spans(v any) []any {
	low, high := span(v)
	return []any{low, high}
}

// limits is a value chosen when a particle is born.
func limits(v any) []float64 {
	low, high := span(v)
	out := []float64{math.Inf(1), math.Inf(-1)}
	for i := range low {
		out[0], out[1] = min(out[0], low[i], high[i]), max(out[1], low[i], high[i])
	}
	if len(low) == 1 {
		out = []float64{low[0], high[0]}
	}
	return out
}

// shades is a colour over a life, in linear light: one or two lists of steps.
func shades(v any) []any {
	fields, _ := v.(map[string]any)
	flat := func(name string) []any { return []any{linearColour(fields[name])} }
	switch num(fields["minMaxState"]) {
	case 0:
		return []any{flat("maxColor")}
	case 2:
		return []any{flat("minColor"), flat("maxColor")}
	case 3:
		return []any{gradient(fields["minGradient"]), gradient(fields["maxGradient"])}
	}
	return []any{gradient(fields["maxGradient"])}
}

func linearColour(v any) []float64 {
	c := vec(v, "r", "g", "b", "a")
	return []float64{round4(linear(c[0])), round4(linear(c[1])), round4(linear(c[2])), round4(c[3])}
}

func gradient(v any) []any {
	fields, _ := v.(map[string]any)
	read := func(times string, count, part int, at float64) float64 {
		var before, start float64
		for i := range count {
			digit := string(rune('0' + i))
			value := vec(fields["key"+digit], "r", "g", "b", "a")[part]
			time := float64(num(fields[times+digit])) / 65535
			if at <= time || i == count-1 {
				if i == 0 || at > time {
					return value
				}
				if num(fields["m_Mode"]) == 1 || time <= start {
					return value
				}
				return before + (value-before)*(at-start)/(time-start)
			}
			before, start = value, time
		}
		return 1
	}
	var out []any
	for i := range curveSteps {
		at := float64(i) / (curveSteps - 1)
		c := map[string]any{}
		for part, name := range []string{"r", "g", "b"} {
			c[name] = read("ctime", num(fields["m_NumColorKeys"]), part, at)
		}
		c["a"] = read("atime", num(fields["m_NumAlphaKeys"]), 3, at)
		out = append(out, linearColour(c))
	}
	return out
}

func module(system Object, name string) map[string]any {
	m, _ := system.Fields[name].(map[string]any)
	if !truth(m["enabled"]) {
		return nil
	}
	return m
}

// effectKind describes a particle system apart from where it stands, so that copies can share it.
func effectKind(system Object) map[string]any {
	start, _ := system.Fields["InitialModule"].(map[string]any)
	emission := module(system, "EmissionModule")
	if emission == nil {
		return nil
	}
	speed, _ := system.Fields["simulationSpeed"].(float64)
	out := map[string]any{
		"duration": system.Fields["lengthInSec"], "pace": speed, "rate": limits(emission["rateOverTime"]),
		"life": limits(start["startLifetime"]), "speed": limits(start["startSpeed"]), "colour": shades(start["startColor"]),
		"weight": limits(start["gravityModifier"]), "most": start["maxNumParticles"], "turned": start["randomizeRotationDirection"],
	}
	size, turn := []any{limits(start["startSize"])}, []any{limits(start["startRotation"])}
	if truth(start["size3D"]) {
		size = append(size, limits(start["startSizeY"]), limits(start["startSizeZ"]))
	}
	if truth(start["rotation3D"]) {
		turn = []any{limits(start["startRotationX"]), limits(start["startRotationY"]), turn[0]}
	}
	out["size"], out["turn"] = size, turn
	var bursts []any
	list, _ := emission["m_Bursts"].([]any)
	for _, b := range list {
		burst, _ := b.(map[string]any)
		many := limits(burst["countCurve"])
		bursts = append(bursts, []any{burst["time"], (many[0] + many[1]) / 2, burst["cycleCount"], burst["repeatInterval"]})
	}
	if bursts != nil {
		out["bursts"] = bursts
	}
	if s := module(system, "ShapeModule"); s != nil {
		radius, _ := s["radius"].(map[string]any)
		arc, _ := s["arc"].(map[string]any)
		out["shape"] = map[string]any{"type": s["type"], "angle": s["angle"], "length": s["length"], "radius": radius["value"], "arc": arc["value"],
			"thick": s["radiusThickness"], "ring": s["donutRadius"], "at": vec(s["m_Position"], "x", "y", "z"), "turn": vec(s["m_Rotation"], "x", "y", "z"),
			"scale": vec(s["m_Scale"], "x", "y", "z"), "stray": s["randomDirectionAmount"], "outward": s["sphericalDirectionAmount"], "shift": s["randomPositionAmount"]}
	}
	// Three values over a life, or one for all three axes.
	axes := func(m map[string]any, x string, apart bool) []any {
		if !apart {
			return []any{spans(m[x])}
		}
		return []any{spans(m[x]), spans(m["y"]), spans(m["z"])}
	}
	if m := module(system, "SizeModule"); m != nil {
		out["grow"] = axes(m, "curve", truth(m["separateAxes"]))
	}
	if m := module(system, "RotationModule"); m != nil {
		out["spin"] = []any{spans(m["curve"])}
		if truth(m["separateAxes"]) {
			out["spin"] = []any{spans(m["x"]), spans(m["y"]), spans(m["curve"])}
		}
	}
	if m := module(system, "ColorModule"); m != nil {
		out["fade"] = shades(m["gradient"])
	}
	if m := module(system, "VelocityModule"); m != nil {
		drift := map[string]any{"move": axes(m, "x", true), "world": truth(m["inWorldSpace"]), "speed": limits(m["speedModifier"])}
		for _, extra := range [][]string{{"away", "radial"}, {"orbitX", "orbitalX"}, {"orbitY", "orbitalY"}, {"orbitZ", "orbitalZ"}} {
			if l := limits(m[extra[1]]); l[0] != 0 || l[1] != 0 {
				drift[extra[0]] = spans(m[extra[1]])
			}
		}
		out["drift"] = drift
	}
	if m := module(system, "ForceModule"); m != nil {
		out["push"] = map[string]any{"move": []any{limits(m["x"]), limits(m["y"]), limits(m["z"])}, "world": truth(m["inWorldSpace"])}
	}
	if m := module(system, "ClampVelocityModule"); m != nil {
		out["slow"] = map[string]any{"limit": limits(m["magnitude"]), "dampen": m["dampen"], "drag": limits(m["drag"])}
	}
	if m := module(system, "UVModule"); m != nil && num(m["mode"]) == 0 {
		out["frames"] = map[string]any{"tiles": []any{m["tilesX"], m["tilesY"]}, "at": spans(m["frameOverTime"]), "from": limits(m["startFrame"]),
			"row": num(m["animationType"]) == 1, "cycles": m["cycles"]}
	}
	if m := module(system, "CustomDataModule"); m != nil {
		var custom []any
		for _, set := range []string{"0", "1"} {
			const vector = 1
			var values []any
			for _, part := range []string{"_0", "_1", "_2", "_3"} {
				if num(m["mode"+set]) == vector {
					values = append(values, spans(m["vector"+set+part]))
				} else {
					values = append(values, []any{[]float64{0}, []float64{0}})
				}
			}
			custom = append(custom, values)
		}
		out["custom"] = custom
	}
	return out
}

// The shaders effects are drawn with, by their path IDs.
const (
	particleShader   = 2816568083373463933  // Applibot/Particles/Standard
	distortionShader = 3561766272584511568  // Applibot/Particles/Distortion (GrabPass)
	hologramShader   = -4659247140126295892 // Applibot/Particles/Hologram
	sceneryShader    = 1558041368717500194  // Dark/Lit
)

// effectPaint reads a material of the game's particle shaders. Each value the shader takes is a fixed part
// plus one of the eight custom numbers a particle carries, named by its place in them; -1 is none.
func (p *stagePaint) effectPaint(file *loadedFile, mat Object) map[string]any {
	props, _ := mat.Fields["m_SavedProperties"].(map[string]any)
	floats, colours, slots := namedValues(props["m_Floats"]), namedValues(props["m_Colors"]), namedValues(props["m_TexEnvs"])
	words, _ := mat.Fields["m_ShaderKeywords"].(string)
	keywords := map[string]bool{}
	for _, word := range strings.Fields(words) {
		keywords[word] = true
	}
	_, shader := pptr(mat.Fields["m_Shader"])
	take := func(name string) int {
		set, part := num(floats[name+"Coord"]), num(floats[name+"Swizzle"])
		if set > 1 || part > 3 {
			return -1
		}
		return set*4 + part
	}
	inner := &stagePaint{g: p.g, a: p.a, file: file, opt: p.opt, textures: p.textures, images: p.images, done: p.done}
	if inner.opt.MaxTexture == 0 || inner.opt.MaxTexture > 512 {
		inner.opt.MaxTexture = 512
	}
	picture := func(slot, name string) map[string]any {
		env, _ := slots[slot].(map[string]any)
		index, ok := inner.texture(env["m_Texture"], nil)
		if !ok {
			return nil
		}
		_, tex, _ := p.a.resolve(file, env["m_Texture"])
		settings, _ := tex.Fields["m_TextureSettings"].(map[string]any)
		return map[string]any{"texture": index, "place": append(vec(env["m_Scale"], "x", "y"), vec(env["m_Offset"], "x", "y")...),
			"u": take(name + "U"), "v": take(name + "V"), "picture": num(tex.Fields["m_ColorSpace"]) == 1,
			"clamp": []bool{num(settings["m_WrapU"]) == 1, num(settings["m_WrapV"]) == 1}}
	}
	number := func(name string) float64 { v, _ := floats[name].(float64); return round4(v) }
	out := map[string]any{"bright": number("_ColorMagnification"), "brightBy": take("_ColorMagnification"), "glowBy": take("_Color"), "cull": num(floats["_CullMode"])}
	out["colour"] = linearColour(colours["_Color"])
	const blended = 10 // OneMinusSrcAlpha
	switch shader {
	case distortionShader: // glass, water and heat: bends the picture behind it
		glass := picture("_NormalTex", "_Dist")
		if glass == nil {
			return nil
		}
		glass["power"], glass["by"] = number("_DistPow"), take("_DistPow")
		out["glass"] = glass
		if keywords["USE_MASK"] {
			if mask := picture("_MaskTex", "_Mask"); mask != nil {
				out["mask"] = mask
			}
		}
		return out
	case hologramShader: // draws the scenery behind it again as a flickering projection
		noise := picture("_FractalNoiseTex", "_FractalNoise")
		if noise == nil {
			return nil
		}
		// These two colours are lights, so already linear.
		noise["ink"], noise["glow"] = vec(colours["_MaterialColor"], "r", "g", "b", "a"), vec(colours["_FractalNoiseColor"], "r", "g", "b", "a")
		noise["lines"] = []int{num(floats["_Frequency"]), num(floats["_AddFrequency"]), num(floats["_SplitNum"])}
		noise["depth"] = []float64{number("_DepthFrequencyNear"), number("_DepthFrequencyFar"), number("_Threshold"), number("_DepthPower")}
		noise["tilt"], noise["swell"] = number("_ZRotation"), number("_Expansion")
		noise["jump"], noise["often"], noise["jumpBy"] = number("_DistVerticalPow"), number("_DistVerticalFrequency"), take("_DistVerticalPow")
		out["holo"] = noise
		return out
	case sceneryShader: // a solid thing carried by a particle
		main := picture("_MainTex", "_Main")
		cut := number("_DissolveCutOff")
		if main == nil || keywords["_DISSOLVE"] && cut <= 0 {
			return nil // eaten away completely until a story moment
		}
		main["u"], main["v"] = -1, -1
		out["main"], out["solid"], out["lit"], out["bright"], out["brightBy"], out["glowBy"] = main, true, true, 1, -1, -1
		if keywords["_DISSOLVE"] {
			if gone := picture("_DissolveMap", "_Dissolve"); gone != nil {
				gone["u"], gone["v"], gone["below"] = -1, -1, cut-min(1-cut, .01)
				out["gone"] = gone
			}
		}
		return out
	case particleShader:
	default:
		return nil
	}
	main := picture("_MainTex", "_Main")
	if main == nil {
		return nil
	}
	out["main"] = main
	if num(floats["_BlendDst"]) != blended {
		out["solid"] = true
		if keywords["_DITHER_TRANSPARENT"] {
			out["dither"] = true
		}
	}
	if keywords["USE_DISTORTION"] {
		if bend := picture("_DistTex", "_Dist"); bend != nil {
			bend["power"], bend["by"] = number("_DistPow"), take("_DistPow")
			out["bend"] = bend
		}
	}
	if keywords["USE_MASK"] {
		if mask := picture("_MaskTex", "_Mask"); mask != nil {
			mask["power"], mask["by"] = number("_MaskPow"), take("_MaskPow")
			out["mask"] = mask
		}
	}
	if slots["_DissolveTex"] != nil {
		if eaten := picture("_DissolveTex", "_Dissolve"); eaten != nil {
			eaten["power"], eaten["by"], eaten["edge"] = number("_DissolveProgress"), take("_DissolveProgress"), number("_DissolveEdge")
			eaten["bright"], eaten["inverse"] = number("_DissolveEdgeAlphaPower"), num(floats["_InverseDissolveTex"]) == 1
			out["eaten"] = eaten
		}
	}
	if keywords["BLEND_RATE_FROM_RGB"] {
		out["fromColour"] = true
	}
	if keywords["BLEND_RATE_FROM_RIM"] {
		out["rim"] = map[string]any{"power": number("_BlendRateRimSharpness"), "by": take("_BlendRateRimSharpness"), "inverse": number("_BlendRateRimInverse") != 0}
	}
	if keywords["BLEND_RATE_FROM_Z"] {
		out["soft"] = 2 - number("_BlendRateFromZDistance")
	}
	return out
}

const fromMesh = 6 // the shape of a system whose particles start on a mesh

// surfacePoints spreads places and directions over a mesh, or picks from its corners, in the game's own axes.
func surfacePoints(mesh *meshData, corners bool) (out [][6]float64) {
	const most, golden = 600, 0.6180339887498949
	add := func(at, way [3]float64) {
		size := math.Max(math.Hypot(math.Hypot(way[0], way[1]), way[2]), 1e-9)
		out = append(out, [6]float64{round4(-at[0]), round4(at[1]), round4(at[2]), round4(-way[0] / size), round4(way[1] / size), round4(way[2] / size)})
	}
	if corners {
		for i := 0; i < len(mesh.positions); i += 1 + (len(mesh.positions)-1)/most {
			p, n := mesh.positions[i], mesh.normals[i]
			add([3]float64{float64(p[0]), float64(p[1]), float64(p[2])}, [3]float64{float64(n[0]), float64(n[1]), float64(n[2])})
		}
		return out
	}
	// Larger triangles get more.
	total, sums := 0.0, make([]float64, 0, len(mesh.triangles)/3)
	side := func(t, k, c int) float64 {
		return float64(mesh.positions[mesh.triangles[t*3+k]][c] - mesh.positions[mesh.triangles[t*3]][c])
	}
	for t := range len(mesh.triangles) / 3 {
		x := side(t, 1, 1)*side(t, 2, 2) - side(t, 1, 2)*side(t, 2, 1)
		y := side(t, 1, 2)*side(t, 2, 0) - side(t, 1, 0)*side(t, 2, 2)
		z := side(t, 1, 0)*side(t, 2, 1) - side(t, 1, 1)*side(t, 2, 0)
		total += math.Hypot(math.Hypot(x, y), z)
		sums = append(sums, total)
	}
	if total <= 0 {
		return nil
	}
	for i := range most {
		t := sort.SearchFloat64s(sums, (float64(i)+.5)/most*total)
		_, a := math.Modf(float64(i+1) * golden)
		_, b := math.Modf(float64(i+1) * golden * golden)
		if a+b > 1 {
			a, b = 1-a, 1-b
		}
		var at, way [3]float64
		for c := range 3 {
			at[c] = float64(mesh.positions[mesh.triangles[t*3]][c]) + a*side(t, 1, c) + b*side(t, 2, c)
			for k := range 3 {
				way[c] += float64(mesh.normals[mesh.triangles[t*3+k]][c])
			}
		}
		add(at, way)
	}
	return out
}

// effects gathers the looping effects in a set and beside it. Those a story scene or an ending adds are left out.
func (p *stagePaint) effects(folder string, scene *loadedFile, probes *lightProbes) map[string]any {
	bundles, _ := filepath.Glob(filepath.Join(folder, "effect", "*.assetbundle"))
	sort.Strings(bundles)
	root := folder
	for range 4 { // 3d/background/unique/<set>
		root = filepath.Dir(root)
	}
	var kinds, paints, shapes, places []any
	paintOf, shapeOf, kindOf, seen := map[string]int{}, map[string]int{}, map[string]int{}, map[string]bool{}
	surfaceOf := map[string][][6]float64{}
	files := []*loadedFile{scene}
	if list, _ := scene.sf.Objects(classIDs["ParticleSystem"]); len(list) > 0 {
		p.a.addShared(root, seen, scene, p.file)
	}
	for _, bundle := range bundles {
		name := strings.TrimSuffix(filepath.Base(bundle), ".assetbundle")
		if strings.HasSuffix(name, "_end") || strings.Contains(name, "_op") || strings.HasSuffix(name, "_st") {
			continue
		}
		p.a.addWithParts(root, bundle, seen)
		if file := p.a.byCABOfBundle(bundle); file != nil {
			files = append(files, file)
		}
	}
	for _, file := range files {
		place, err := stagePlaces(file.sf)
		if err != nil {
			continue
		}
		drawn := map[int64]Object{}
		renderers, _ := file.sf.Objects(classIDs["ParticleSystemRenderer"])
		for _, r := range renderers {
			_, obj := pptr(r.Fields["m_GameObject"])
			drawn[obj] = r
		}
		systems, _ := file.sf.Objects(classIDs["ParticleSystem"])
		for _, system := range systems {
			_, obj := pptr(system.Fields["m_GameObject"])
			r, ok := drawn[obj]
			if !ok || !truth(r.Fields["m_Enabled"]) || !truth(system.Fields["looping"]) || !truth(system.Fields["playOnAwake"]) {
				continue
			}
			world, on := place(obj)
			if !on {
				continue
			}
			list, _ := r.Fields["m_Materials"].([]any)
			mode := num(r.Fields["m_RenderMode"])
			if len(list) == 0 || mode > 4 {
				continue
			}
			from, mat, ok := p.a.resolve(file, list[0])
			if !ok || mat.ClassID != classIDs["Material"] {
				continue
			}
			id := func(f *loadedFile, o Object) string { return fmt.Sprint(f.path, "#", o.PathID) }
			paint, known := paintOf[id(from, mat)]
			if !known {
				paint = -1
				if look := p.effectPaint(from, mat); look != nil {
					paint = len(paints)
					paints = append(paints, look)
				}
				paintOf[id(from, mat)] = paint
			}
			if paint < 0 {
				continue
			}
			kind := effectKind(system)
			if kind == nil {
				continue
			}
			kind["paint"], kind["mode"], kind["facing"] = paint, mode, num(r.Fields["m_RenderAlignment"])
			kind["pivot"], kind["flip"] = vec(r.Fields["m_Pivot"], "x", "y", "z"), vec(r.Fields["m_Flip"], "x", "y", "z")
			kind["order"] = r.Fields["m_SortingFudge"]
			if mode == 1 {
				kind["stretch"] = vec(r.Fields, "m_LengthScale", "m_VelocityScale")
			}
			if paints[paint].(map[string]any)["lit"] != nil { // the light around it, from the side and from above
				at, light := [3]float32{float32(-world[0][3]), float32(world[1][3]), float32(world[2][3])}, []float64{0, 0, 0}
				for _, way := range [][3]float32{{1, 0, 0}, {-1, 0, 0}, {0, 0, 1}, {0, 0, -1}, {0, 1, 0}, {0, -1, 0}} {
					for c, v := range probes.lit(at, way) {
						if c < 3 {
							light[c] += math.Pow(float64(v)/255, 2) * 4 / 6
						}
					}
				}
				kind["light"] = light
			}
			if mode == 4 {
				from, o, ok := p.a.resolve(file, r.Fields["m_Mesh"])
				if !ok || o.ClassID != classIDs["Mesh"] {
					continue
				}
				shape, known := shapeOf[id(from, o)]
				if !known {
					shape = -1
					if mesh, err := readMesh(o.Fields, true); err == nil && len(mesh.triangles) > 0 {
						count, reach := len(mesh.positions), 0.0
						for _, p := range mesh.positions {
							reach = max(reach, math.Hypot(math.Hypot(float64(p[0]), float64(p[1])), float64(p[2])))
						}
						shape = len(shapes)
						shapes = append(shapes, map[string]any{"reach": round4(reach),
							"position": p.g.accessor(floats3(mesh.positions), 5126, count, "VEC3", 34962, nil),
							"normal":   p.g.accessor(floats3(mesh.normals), 5126, count, "VEC3", 34962, nil),
							"uv":       p.g.accessor(floats2(mesh.uvs), 5126, count, "VEC2", 34962, nil),
							"tinge":    p.g.accessor(le(mesh.colours), 5121, count, "VEC4", 34962, map[string]any{"normalized": true}),
							"index":    p.g.accessor(le(mesh.triangles), 5125, len(mesh.triangles), "SCALAR", 34963, nil)})
					}
					shapeOf[id(from, o)] = shape
				}
				if shape < 0 {
					continue
				}
				kind["mesh"] = shape
			}
			if s := module(system, "ShapeModule"); s != nil && num(s["type"]) == fromMesh {
				from, o, ok := p.a.resolve(file, s["m_Mesh"])
				if !ok || o.ClassID != classIDs["Mesh"] {
					continue // the game fills this in for a story moment
				}
				key := fmt.Sprint(id(from, o), s["placementMode"])
				if _, known := surfaceOf[key]; !known {
					if mesh, err := readMesh(o.Fields, true); err == nil {
						surfaceOf[key] = surfacePoints(mesh, num(s["placementMode"]) == 0)
					}
				}
				if surfaceOf[key] == nil {
					continue
				}
				shape, radius := kind["shape"].(map[string]any), 0.0
				for _, p := range surfaceOf[key] {
					radius = max(radius, math.Hypot(math.Hypot(p[0], p[1]), p[2]))
				}
				shape["points"], shape["radius"] = surfaceOf[key], round4(radius)
			}
			text, err := json.Marshal(kind)
			if err != nil {
				continue // an endless value, never seen
			}
			index, known := kindOf[string(text)]
			if !known {
				index = len(kinds)
				kindOf[string(text)] = index
				kinds = append(kinds, kind)
			}
			// Size follows the whole hierarchy, the object's own scale, or (when only the shape is scaled) nothing.
			size := []float64{1, 1, 1}
			for c := range size {
				size[c] = math.Sqrt(world[0][c]*world[0][c] + world[1][c]*world[1][c] + world[2][c]*world[2][c])
			}
			if num(system.Fields["scalingMode"]) == 2 {
				size = []float64{1, 1, 1}
			}
			entry := []any{index}
			for _, row := range world {
				for _, v := range row {
					entry = append(entry, round4(v))
				}
			}
			places = append(places, append(entry, round4(size[0]), round4(size[1]), round4(size[2])))
		}
	}
	if places == nil {
		return nil
	}
	return map[string]any{"kinds": kinds, "paints": paints, "shapes": shapes, "places": places}
}
