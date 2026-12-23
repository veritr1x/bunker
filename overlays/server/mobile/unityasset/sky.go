package unityasset

import (
	"bytes"
	"image"
	"image/jpeg"
	"math"
)

const skySide = 512

// stageSky reads the sky a set names in its RenderSettings: Unity's Skybox/Cubemap (six faces) or
// Skybox/Panoramic (one wide picture, resampled to six faces so the viewer needs only one kind).
// The faces keep Unity's order (+X -X +Y -Y +Z -Z) and rows, which WebGL shares. A few indoor sets
// have a black sky, returned without faces.
func (g *gltfBuilder) stageSky(a *assets, scene *loadedFile, opt ModelOptions) map[string]any {
	settings, _ := scene.sf.Objects(classIDs["RenderSettings"])
	if len(settings) == 0 {
		return nil
	}
	file, mat, ok := a.resolve(scene, settings[0].Fields["m_SkyboxMaterial"])
	if !ok || mat.ClassID != classIDs["Material"] {
		return nil
	}
	props, _ := mat.Fields["m_SavedProperties"].(map[string]any)
	floats, slots := namedValues(props["m_Floats"]), namedValues(props["m_TexEnvs"])
	exposure, ok := floats["_Exposure"].(float64)
	if !ok {
		return nil
	}
	rotation, _ := floats["_Rotation"].(float64)
	// Both shaders draw texture * tint * 4.59 * exposure in linear light; the tint and exposure are stored as sRGB.
	tint := vec(namedValues(props["m_Colors"])["_Tint"], "r", "g", "b")
	for i, v := range tint {
		tint[i] = linear(v) * 4.59479380 * linear(exposure)
	}
	if max(tint[0], tint[1], tint[2]) == 0 {
		return map[string]any{"tint": tint}
	}
	side := 1024
	if opt.MaxTexture > 0 {
		side = min(opt.MaxTexture, skySide)
	}
	for _, slot := range []string{"_Tex", "_MainTex"} {
		env, _ := slots[slot].(map[string]any)
		texFile, tex, ok := a.resolve(file, env["m_Texture"])
		if !ok {
			continue
		}
		w, h, format := num(tex.Fields["m_Width"]), num(tex.Fields["m_Height"]), num(tex.Fields["m_TextureFormat"])
		data, err := imageData(texFile.bundle, tex.Fields)
		if err != nil || w < 1 || h < 1 || w > 8192 || h > 8192 {
			return nil
		}
		var wide []byte
		if tex.ClassID != classIDs["Cubemap"] {
			if wide, err = decodePixels(format, w, h, data); err != nil {
				return nil
			}
		}
		faces := make([]int, 6)
		for i := range faces {
			var face Texture
			if wide != nil {
				face = panoramaFace(wide, w, h, i, min(side, skySide))
			} else {
				step := len(data) / 6 // each face is stored with its own smaller copies
				pixels, err := decodePixels(format, w, h, data[i*step:(i+1)*step])
				if err != nil {
					return nil
				}
				face = Texture{Width: w, Height: h, RGBA: pixels}.Shrink(side)
			}
			var out bytes.Buffer
			picture := &image.NRGBA{Pix: face.RGBA, Stride: face.Width * 4, Rect: image.Rect(0, 0, face.Width, face.Height)}
			for p := 3; p < len(face.RGBA); p += 4 {
				face.RGBA[p] = 255 // the shaders ignore alpha; JPEG would darken by it
			}
			if err := jpeg.Encode(&out, picture, &jpeg.Options{Quality: 90}); err != nil {
				return nil
			}
			faces[i] = g.view(out.Bytes(), 0)
		}
		return map[string]any{"faces": faces, "tint": tint, "rotation": rotation}
	}
	return nil
}

func linear(v float64) float64 {
	switch {
	case v <= 0.04045:
		return v / 12.92
	case v < 1:
		return math.Pow((v+0.055)/1.055, 2.4)
	default:
		return math.Pow(v, 2.2) // Unity's GammaToLinearSpace above white
	}
}

// panoramaFace draws one cube face of a 360-degree picture stored bottom row first.
func panoramaFace(wide []byte, w, h, face, side int) Texture {
	out := Texture{Width: side, Height: side, RGBA: make([]byte, side*side*4)}
	for y := 0; y < side; y++ {
		for x := 0; x < side; x++ {
			s, t := 2*(float64(x)+.5)/float64(side)-1, 2*(float64(y)+.5)/float64(side)-1
			d := [6][3]float64{{1, -t, -s}, {-1, -t, s}, {s, 1, t}, {s, -1, -t}, {s, -t, 1}, {-s, -t, -1}}[face]
			u := .5 - math.Atan2(d[2], d[0])/(2*math.Pi)
			v := 1 - math.Acos(d[1]/math.Sqrt(d[0]*d[0]+d[1]*d[1]+d[2]*d[2]))/math.Pi
			fx, fy := u*float64(w)-.5, min(max(v*float64(h)-.5, 0), float64(h-1))
			x0, y0 := int(math.Floor(fx)), int(fy)
			dx, dy := fx-float64(x0), fy-float64(y0)
			left, right := ((x0+w)%w)*4, ((x0+1)%w)*4
			low, high := y0*w*4, min(y0+1, h-1)*w*4
			at := (y*side + x) * 4
			for c := 0; c < 4; c++ {
				a := float64(wide[low+left+c])*(1-dx) + float64(wide[low+right+c])*dx
				b := float64(wide[high+left+c])*(1-dx) + float64(wide[high+right+c])*dx
				out.RGBA[at+c] = byte(a*(1-dy) + b*dy + .5)
			}
		}
	}
	return out
}
