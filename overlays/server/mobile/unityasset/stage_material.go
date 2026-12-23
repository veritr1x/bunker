package unityasset

import (
	"fmt"
	"math"
	"strings"
)

// stagePaint turns the materials of the game's one scenery shader (Dark/Lit) into glTF ones. What glTF has
// no name for goes into extras, for scenery.js: the shader paints up to three textures over each other by
// the vertex colours, then adds a glow. Textures used by several materials are stored once.
type stagePaint struct {
	g                *gltfBuilder
	a                *assets
	file             *loadedFile
	opt              ModelOptions
	textures, images *[]any
	done             map[string]int
}

func (p *stagePaint) material(mat Object) map[string]any {
	name, _ := mat.Fields["m_Name"].(string)
	words, _ := mat.Fields["m_ShaderKeywords"].(string)
	keywords := map[string]bool{}
	for _, word := range strings.Fields(words) {
		keywords[word] = true
	}
	props, _ := mat.Fields["m_SavedProperties"].(map[string]any)
	floats, colours, slots := namedValues(props["m_Floats"]), namedValues(props["m_Colors"]), namedValues(props["m_TexEnvs"])
	colour := func(name string) []float64 {
		if colours[name] == nil {
			return []float64{1, 1, 1, 1}
		}
		return vec(colours[name], "r", "g", "b", "a")
	}
	// One of the shader's textures: which picture, its tint, and how it lies on the surface.
	layer := func(number, coord string) map[string]any {
		tint := colour("_Color" + number)
		for i, v := range tint[:3] {
			tint[i] = linear(v)
		}
		out := map[string]any{"tint": tint, "coord": 0}
		slot, _ := slots["_MainTex"+number].(map[string]any)
		if slot == nil {
			return out
		}
		scale, offset := vec(slot["m_Scale"], "x", "y"), vec(slot["m_Offset"], "x", "y")
		out["place"] = append(scale, offset...)
		if drift := colours["_MainTex"+number+"Option"]; drift != nil {
			out["drift"] = vec(drift, "r", "g")
		}
		if set, _ := floats[coord].(float64); set == 2 || set == 3 {
			out["coord"] = int(set)
		}
		shade, _ := slots["_MsoMap"+number].(map[string]any)
		if index, ok := p.texture(slot["m_Texture"], shade["m_Texture"]); ok {
			out["texture"] = index
		}
		bump, _ := slots["_BumpMap"+number].(map[string]any)
		if !keywords["_NORMALMAP"] {
			bump = nil
		}
		if index, ok := p.relief(bump["m_Texture"], shade["m_Texture"]); ok {
			out["relief"] = index
		}
		return out
	}
	base := layer("", "_BaseCoordIndex")
	surface := map[string]any{"metallicFactor": 0.0, "roughnessFactor": 1.0}
	if index, ok := base["texture"]; ok {
		surface["baseColorTexture"] = map[string]any{"index": index}
	}
	out := map[string]any{"name": name, "doubleSided": doubleSided(mat), "pbrMetallicRoughness": surface}
	extras := map[string]any{"base": base}
	if kind, _ := floats["_Surface"].(float64); kind == 1 {
		out["alphaMode"] = "BLEND"
	} else if keywords["_ALPHATEST_ON"] {
		cutoff, ok := floats["_Cutoff"].(float64)
		if !ok {
			cutoff = .5
		}
		out["alphaMode"], out["alphaCutoff"] = "MASK", cutoff
	}
	if keywords["_DITHER_TRANSPARENT"] {
		extras["dither"] = true
	}
	var layers []any
	for _, extra := range []struct{ number, keyword, coord, mix string }{
		{"2", "_SECOND_SURFACE", "_SecondCoordIndex", "g"}, {"3", "_THIRD_SURFACE", "_ThirdCoordIndex", "r"}} {
		if !keywords[extra.keyword] {
			continue
		}
		if l := layer(extra.number, extra.coord); l["texture"] != nil {
			l["mix"] = extra.mix
			layers = append(layers, l)
		}
	}
	if layers != nil {
		extras["layers"] = layers
	}
	if keywords["_EMISSION"] {
		glow := map[string]any{"tint": colour("_EmissionColor")[:3]} // a light, so already linear
		slot, _ := slots["_EmissionMap"].(map[string]any)
		if index, ok := p.texture(slot["m_Texture"], nil); ok {
			glow["texture"] = index
		}
		extras["glow"] = glow
	}
	if power, ok := floats["_fogPower"].(float64); ok && power != 1 {
		extras["fog"] = power
	}
	// Hanging cloth sways by the painted blue of its vertices.
	if keywords["_CLOTH"] {
		sway := map[string]any{"along": colour("_ClothDirection")[:3]}
		for name, key := range map[string]string{"spread": "_ClothDistScale", "power": "_ClothPower", "speed": "_ClothTimeScale"} {
			sway[name], _ = floats[key].(float64)
		}
		extras["cloth"] = sway
	}
	if power, ok := floats["_SpecularPower"].(float64); ok && power != 1 {
		extras["shine"] = power
	}
	if keywords["_BUMP_SCALE_ENABLED"] {
		extras["bump"], _ = floats["_BumpScale"].(float64)
	}
	if keywords["_GLOSSYREFLECTIONS_OFF"] {
		extras["matt"] = true
	}
	out["extras"] = extras
	return out
}

func namedValues(list any) map[string]any {
	out := map[string]any{}
	entries, _ := list.([]any)
	for _, e := range entries {
		pair, _ := e.(map[string]any)
		if name, _ := pair["first"].(string); name != "" {
			out[name] = pair["second"]
		}
	}
	return out
}

// texture stores a colour picture once. The blue channel of the picture's surface map holds how much
// surrounding light reaches each crevice; the two always lie alike, so it is painted into the colours.
func (p *stagePaint) texture(ref, shade any) (int, bool) {
	file, tex, ok := p.a.resolve(p.file, ref)
	if !ok {
		return 0, false
	}
	shadeFile, shadeTex, shaded := p.a.resolve(p.file, shade)
	key := fmt.Sprint(file.path, tex.PathID, shaded, shadeTex.PathID)
	if index, ok := p.done[key]; ok {
		return index, index >= 0
	}
	p.done[key] = -1
	picture, err := decodedTexture(file.bundle, tex, p.opt.MaxTexture)
	if err != nil {
		return 0, false
	}
	if shaded {
		if mask, err := decodedTexture(shadeFile.bundle, shadeTex, p.opt.MaxTexture); err == nil {
			picture.shade(mask)
		}
	}
	index, ok := p.store(picture)
	if ok {
		p.done[key] = index
	}
	return index, ok
}

// relief stores the fine shape of a surface with how it shines: the normal's x and y, the smoothness, and how
// much of it is metal. It is seen as light, not as a picture, so it stays at a quarter of the usual pixels.
func (p *stagePaint) relief(bump, surface any) (int, bool) {
	bumpFile, bumpTex, bumped := p.a.resolve(p.file, bump)
	shineFile, shineTex, shines := p.a.resolve(p.file, surface)
	if !bumped && !shines {
		return 0, false
	}
	key := fmt.Sprint("relief", bumped, bumpTex.PathID, shines, shineTex.PathID)
	if index, ok := p.done[key]; ok {
		return index, index >= 0
	}
	p.done[key] = -1
	side := 512
	if p.opt.MaxTexture > 0 {
		side = p.opt.MaxTexture / 2
	}
	normal, shine := Texture{}, Texture{}
	var err error
	if bumped {
		if normal, err = decodedTexture(bumpFile.bundle, bumpTex, side); err != nil {
			return 0, false
		}
	}
	if shines {
		if shine, err = decodedTexture(shineFile.bundle, shineTex, side); err != nil {
			return 0, false
		}
	}
	out := Texture{Width: max(normal.Width, shine.Width), Height: max(normal.Height, shine.Height)}
	out.RGBA = make([]byte, out.Width*out.Height*4)
	// Steps of a 64th are finer than the game's own compression and take half the room.
	round := func(v byte) byte { return byte(min((int(v)+2)&^3, 255)) }
	for y := range out.Height {
		for x := range out.Width {
			to := out.RGBA[(y*out.Width+x)*4:]
			to[0], to[1], to[2], to[3] = 128, 128, 0, 0
			if bumped {
				from := normal.RGBA[(y*normal.Height/out.Height*normal.Width+x*normal.Width/out.Width)*4:]
				to[0], to[1] = round(from[0]), round(from[1])
			}
			if shines {
				from := shine.RGBA[(y*shine.Height/out.Height*shine.Width+x*shine.Width/out.Width)*4:]
				to[2], to[3] = round(from[1]), round(from[0])
			}
		}
	}
	index, ok := p.store(out)
	if ok {
		p.done[key] = index
	}
	return index, ok
}

func (p *stagePaint) store(picture Texture) (int, bool) {
	png, err := picture.PNG()
	if err != nil {
		return 0, false
	}
	*p.images = append(*p.images, map[string]any{"bufferView": p.g.view(png, 0), "mimeType": "image/png"})
	*p.textures = append(*p.textures, map[string]any{"source": len(*p.images) - 1, "sampler": 0})
	return len(*p.textures) - 1, true
}

// shade multiplies the colours by the mask's blue channel in linear light.
func (t Texture) shade(mask Texture) {
	var factor [256]float64
	for i := range factor {
		factor[i] = math.Pow(float64(i)/255, 1/2.2)
	}
	for y := 0; y < t.Height; y++ {
		row := (y * mask.Height / t.Height) * mask.Width
		for x := 0; x < t.Width; x++ {
			f := factor[mask.RGBA[(row+x*mask.Width/t.Width)*4+2]]
			at := (y*t.Width + x) * 4
			for c := at; c < at+3; c++ {
				t.RGBA[c] = byte(float64(t.RGBA[c])*f + .5)
			}
		}
	}
}

// stageFog is the distance haze Unity mixes in: 1 - exp(-(distance * density)^2) of its colour.
func stageFog(scene *SerializedFile) map[string]any {
	settings, _ := scene.Objects(classIDs["RenderSettings"])
	if len(settings) == 0 {
		return nil
	}
	s := settings[0].Fields
	density, _ := s["m_FogDensity"].(float64)
	const squared = 3
	if !truth(s["m_Fog"]) || num(s["m_FogMode"]) != squared {
		density = 0
	}
	colour := vec(s["m_FogColor"], "r", "g", "b")
	for i, v := range colour {
		colour[i] = linear(v)
	}
	return map[string]any{"colour": colour, "density": density}
}
