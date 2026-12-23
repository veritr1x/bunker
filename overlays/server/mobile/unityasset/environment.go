package unityasset

import (
	"errors"
	"fmt"
	"math"
	"path/filepath"
	"sort"
	"strings"
)

// A static Unity batch has already had its transforms and lightmap tiling
// applied. Each renderer selects a run of submeshes inside the combined mesh.
// Group those runs by surface and baked lighting atlas, so hundreds of pieces
// of architecture render in a handful of draw calls, including on phones.
type stageSurface struct {
	material int64
	atlas    int
}

type stageBatch struct {
	order  []stageSurface
	pieces map[stageSurface][]int
	still  map[int]bool // parts that cast no shadow
}

// A loose piece is drawn on its own by the game: something that can move, or many copies of one mesh.
type loosePiece struct {
	mesh     any // reference
	surfaces []stageSurface
	world    [3][4]float64
	lightST  []float64
	still    bool // casts no shadow
}

// stagePieces finds everything the game draws when the set opens, without effects.
func stagePieces(scene *SerializedFile, place func(int64) ([3][4]float64, bool)) (map[int64]*stageBatch, []loosePiece, error) {
	meshFor := make(map[int64]any)
	filters, err := scene.Objects(classIDs["MeshFilter"])
	if err != nil {
		return nil, nil, err
	}
	for _, f := range filters {
		_, obj := pptr(f.Fields["m_GameObject"])
		meshFor[obj] = f.Fields["m_Mesh"]
	}
	renderers, err := scene.Objects(classIDs["MeshRenderer"])
	if err != nil {
		return nil, nil, err
	}
	batches := make(map[int64]*stageBatch)
	var loose []loosePiece
	for _, r := range renderers {
		_, obj := pptr(r.Fields["m_GameObject"])
		file, mesh := pptr(meshFor[obj])
		const shadowsOnly = 3
		shadows := num(r.Fields["m_CastShadows"])
		if mesh == 0 || !truth(r.Fields["m_Enabled"]) || shadows == shadowsOnly {
			continue
		}
		world, active := place(obj)
		if !active {
			continue
		}
		info, _ := r.Fields["m_StaticBatchInfo"].(map[string]any)
		first, length := num(info["firstSubMesh"]), num(info["subMeshCount"])
		list, _ := r.Fields["m_Materials"].([]any)
		atlas := num(r.Fields["m_LightmapIndex"])
		surfaces := make([]stageSurface, len(list))
		for i, ref := range list {
			if from, mat := pptr(ref); from == 1 {
				surfaces[i] = stageSurface{mat, atlas}
			}
		}
		if length < 1 {
			loose = append(loose, loosePiece{meshFor[obj], surfaces, world, vec(r.Fields["m_LightmapTilingOffset"], "x", "y", "z", "w"), shadows == 0})
			continue
		}
		if file != 0 {
			continue
		}
		for i, surface := range surfaces {
			if surface.material == 0 || i >= length {
				continue
			}
			b := batches[mesh]
			if b == nil {
				b = &stageBatch{pieces: make(map[stageSurface][]int), still: make(map[int]bool)}
				batches[mesh] = b
			}
			if _, exists := b.pieces[surface]; !exists {
				b.order = append(b.order, surface)
			}
			b.pieces[surface] = append(b.pieces[surface], first+i)
			b.still[first+i] = shadows == 0
		}
	}
	return batches, loose, nil
}

func truth(v any) bool {
	b, ok := v.(bool)
	return b || !ok && num(v) != 0
}

func pieceMatrix(t map[string]any) [3][4]float64 {
	p, s, q := vec(t["m_LocalPosition"], "x", "y", "z"), vec(t["m_LocalScale"], "x", "y", "z"), vec(t["m_LocalRotation"], "x", "y", "z", "w")
	x, y, z, w := q[0], q[1], q[2], q[3]
	return [3][4]float64{
		{(1 - 2*(y*y+z*z)) * s[0], 2 * (x*y - z*w) * s[1], 2 * (x*z + y*w) * s[2], p[0]},
		{2 * (x*y + z*w) * s[0], (1 - 2*(x*x+z*z)) * s[1], 2 * (y*z - x*w) * s[2], p[1]},
		{2 * (x*z - y*w) * s[0], 2 * (y*z + x*w) * s[1], (1 - 2*(x*x+y*y)) * s[2], p[2]},
	}
}

func compose(a, b [3][4]float64) (out [3][4]float64) {
	for r := range out {
		for c := range out[r] {
			out[r][c] = a[r][0]*b[0][c] + a[r][1]*b[1][c] + a[r][2]*b[2][c]
		}
		out[r][3] += a[r][3]
	}
	return out
}

// add copies one submesh of a loose piece into the mesh shared by its surface, in the set's own space.
func (m *meshData) add(from *meshData, part int, piece loosePiece) {
	w := piece.world
	for r := range w { // the vertices already have x mirrored
		for c := range w[r] {
			if (r == 0) != (c == 0) {
				w[r][c] = -w[r][c]
			}
		}
	}
	cross := func(a, b int) (n [3]float64) {
		for i := range n {
			j, k := (i+1)%3, (i+2)%3
			n[i] = w[a][j]*w[b][k] - w[a][k]*w[b][j]
		}
		return n
	}
	normal := [3][3]float64{cross(1, 2), cross(2, 0), cross(0, 1)} // right for uneven scales too
	side := 1.0
	if w[0][0]*normal[0][0]+w[0][1]*normal[0][1]+w[0][2]*normal[0][2] < 0 {
		side = -1
	}
	moved := make(map[uint32]uint32)
	run := from.triangles[from.firstIndex[part]:from.firstIndex[part+1]]
	for i := range run {
		v := run[i]
		if side < 0 && i%3 > 0 { // a mirrored copy turns its triangles round
			v = run[i+3-2*(i%3)]
		}
		at, ok := moved[v]
		if !ok {
			at = uint32(len(m.positions))
			moved[v] = at
			var p, n [3]float32
			var length float64
			var turned [3]float64
			for r := range p {
				sum := w[r][3]
				for c := range p {
					sum += w[r][c] * float64(from.positions[v][c])
					turned[r] += normal[r][c] * float64(from.normals[v][c]) * side
				}
				p[r] = float32(sum)
				length += turned[r] * turned[r]
			}
			if length > 0 {
				for r := range n {
					n[r] = float32(turned[r] / math.Sqrt(length))
				}
			}
			light := from.lightUV[v]
			st := piece.lightST
			light = [2]float32{light[0]*float32(st[0]) + float32(st[2]), 1 - ((1-light[1])*float32(st[1]) + float32(st[3]))}
			m.positions, m.normals = append(m.positions, p), append(m.normals, n)
			m.uvs, m.lightUV = append(m.uvs, from.uvs[v]), append(m.lightUV, light)
			m.uv2, m.uv3 = append(m.uv2, from.uv2[v]), append(m.uv3, from.uv3[v])
			m.colours = append(m.colours, from.colours[v])
		}
		m.triangles = append(m.triangles, at)
	}
}

func openStage(folder string) (a *assets, scene, library *loadedFile, err error) {
	name := filepath.Base(folder)
	a = &assets{byCAB: map[string]*loadedFile{}}
	if err := a.add(filepath.Join(folder, name+".assetbundle")); err != nil {
		return nil, nil, nil, err
	}
	scene = a.byCAB["BuildPlayer-"+name]
	library = a.byCAB["BuildPlayer-"+name+".sharedAssets"]
	if scene == nil || library == nil || len(scene.sf.Externals) == 0 || !strings.HasSuffix(scene.sf.Externals[0], ".sharedAssets") {
		return nil, nil, nil, errors.New("this scene does not include its own assets")
	}
	return a, scene, library, nil
}

// SkyToGLB writes only a set's sky, with the profiles that say how strong it is, to show behind another set.
func SkyToGLB(folder, target string, opt ModelOptions) error {
	a, scene, _, err := openStage(folder)
	if err != nil {
		return err
	}
	place, err := stagePlaces(scene.sf)
	if err != nil {
		return err
	}
	g := &gltfBuilder{doc: map[string]any{"asset": map[string]any{"version": "2.0", "generator": "Bunker Archive"}}}
	sky := g.stageSky(a, scene, opt)
	if sky == nil || sky["faces"] == nil {
		return errors.New("this set has no sky")
	}
	g.doc["extras"] = map[string]any{"sky": sky, "grades": stageGrades(a, scene, place)}
	g.doc["scene"], g.doc["scenes"] = 0, []any{map[string]any{"nodes": []int{0}}}
	g.doc["nodes"] = []any{map[string]any{"name": filepath.Base(folder)}}
	return g.writeGLB(target)
}

// EnvironmentToGLB reads only the selected scenery bundle. The Archive
// offers stages with local geometry, materials and baked lightmaps, and adds the set's
// looping effects. Ignore collision volumes, scene scripts and gameplay objects.
func EnvironmentToGLB(folder, target string, opt ModelOptions) error {
	name := filepath.Base(folder)
	a, scene, library, err := openStage(folder)
	if err != nil {
		return err
	}
	place, err := stagePlaces(scene.sf)
	if err != nil {
		return err
	}
	batches, loose, err := stagePieces(scene.sf, place)
	if err != nil {
		return err
	}
	g := &gltfBuilder{doc: map[string]any{"asset": map[string]any{"version": "2.0", "generator": "Bunker Archive"}}}
	var materials, textures, images []any
	lightmaps := map[int]int{}
	// Only decode lightmaps used by a batch. Directional atlases and the
	// textures for Unity's postprocessing passes are unnecessary here.
	wanted := map[int]bool{}
	for _, b := range batches {
		for _, surface := range b.order {
			wanted[surface.atlas] = true
		}
	}
	for _, piece := range loose {
		for _, surface := range piece.surfaces {
			wanted[surface.atlas] = true
		}
	}
	for _, record := range library.sf.objects {
		if record.tree == nil || record.tree.typ != "Texture2D" {
			continue
		}
		tex, ok := library.sf.Object(record.pathID)
		if !ok {
			continue
		}
		label, _ := tex.Fields["m_Name"].(string)
		var atlas int
		if !strings.HasSuffix(label, "_comp_light") {
			continue
		}
		if _, err := fmt.Sscanf(label, "Lightmap-%d_comp_light", &atlas); err != nil || !wanted[atlas] {
			continue
		}
		png, err := texturePNG(library.bundle, tex, opt.MaxTexture)
		if err != nil {
			continue
		}
		lightmaps[atlas] = len(textures)
		textures = append(textures, map[string]any{"source": len(images), "sampler": 0})
		images = append(images, map[string]any{"bufferView": g.view(png, 0), "mimeType": "image/png"})
	}

	// The same surface can span several lightmaps. Share its colour map.
	surfaces := make(map[int64]map[string]any)
	paint := &stagePaint{g: g, a: a, file: library, opt: opt, textures: &textures, images: &images, done: map[string]int{}}
	probes := stageProbes(scene.sf, library.sf)
	used := make(map[stageSurface]int)
	material := func(surface stageSurface) (int, bool) {
		if i, ok := used[surface]; ok {
			return i, true
		}
		base := surfaces[surface.material]
		if base == nil {
			mat, ok := library.sf.Object(surface.material)
			if !ok || mat.ClassID != classIDs["Material"] {
				return 0, false
			}
			base = paint.material(mat)
			surfaces[surface.material] = base
		}
		instance := make(map[string]any)
		for k, v := range base {
			instance[k] = v
		}
		if tex, ok := lightmaps[surface.atlas]; ok {
			instance["occlusionTexture"] = map[string]any{"index": tex, "texCoord": 1}
		}
		index := len(materials)
		materials = append(materials, instance)
		used[surface] = index
		return index, true
	}
	var primitives []any
	draw := func(mesh *meshData, order []stageSurface, pieces map[stageSurface][]int, still map[int]bool) error {
		lo, hi := mesh.positions[0], mesh.positions[0]
		for _, p := range mesh.positions {
			for j, v := range p {
				lo[j] = min(lo[j], v)
				hi[j] = max(hi[j], v)
			}
		}
		count := len(mesh.positions)
		attrs := map[string]any{
			"POSITION":   g.accessor(floats3(mesh.positions), 5126, count, "VEC3", 34962, map[string]any{"min": lo, "max": hi}),
			"NORMAL":     g.accessor(floats3(mesh.normals), 5126, count, "VEC3", 34962, nil),
			"TEXCOORD_0": g.accessor(floats2(mesh.uvs), 5126, count, "VEC2", 34962, nil),
			"TEXCOORD_1": g.accessor(floats2(mesh.lightUV), 5126, count, "VEC2", 34962, nil),
		}
		// What only some surfaces need: the painted mix of their textures, and spare texture coordinates.
		layered, coords, probed := false, map[int]bool{}, false
		for _, surface := range order {
			if mat, ok := material(surface); ok {
				extras := materials[mat].(map[string]any)["extras"].(map[string]any)
				layers, _ := extras["layers"].([]any)
				layered = layered || extras["cloth"] != nil
				_, mapped := lightmaps[surface.atlas]
				probed = probed || !mapped
				for _, layer := range layers {
					layered = true
					coords[layer.(map[string]any)["coord"].(int)] = true
				}
			}
		}
		if layered {
			attrs["_MIX"] = g.accessor(le(mesh.colours), 5121, count, "VEC4", 34962, map[string]any{"normalized": true})
		}
		if coords[2] {
			attrs["_UV2"] = g.accessor(floats2(mesh.uv2), 5126, count, "VEC2", 34962, nil)
		}
		if coords[3] {
			attrs["_UV3"] = g.accessor(floats2(mesh.uv3), 5126, count, "VEC2", 34962, nil)
		}
		if probed { // pieces without a lightmap take their light from the probes around them
			light := make([][4]uint8, count)
			for _, surface := range order {
				if _, mapped := lightmaps[surface.atlas]; mapped {
					continue
				}
				for _, part := range pieces[surface] {
					if part < 0 || part+1 >= len(mesh.firstIndex) {
						continue
					}
					for _, v := range mesh.triangles[mesh.firstIndex[part]:mesh.firstIndex[part+1]] {
						if light[v][3] == 0 {
							light[v] = probes.lit(mesh.positions[v], mesh.normals[v])
						}
					}
				}
			}
			attrs["_LIGHT"] = g.accessor(le(light), 5121, count, "VEC4", 34962, map[string]any{"normalized": true})
		}
		for _, surface := range order {
			mat, ok := material(surface)
			if !ok {
				continue
			}
			// What casts a shadow comes first, so the viewer can draw just that part.
			var indices []uint32
			casting := 0
			for _, quiet := range []bool{false, true} {
				for _, part := range pieces[surface] {
					if part < 0 || part+1 >= len(mesh.firstIndex) {
						return errors.New("invalid scene submesh")
					}
					if still[part] == quiet {
						indices = append(indices, mesh.triangles[mesh.firstIndex[part]:mesh.firstIndex[part+1]]...)
					}
				}
				if !quiet {
					casting = len(indices)
				}
			}
			if len(indices) == 0 {
				continue
			}
			idx := g.accessor(le(indices), 5125, len(indices), "SCALAR", 34963, nil)
			primitives = append(primitives, map[string]any{"attributes": attrs, "indices": idx, "material": mat,
				"extras": map[string]any{"casting": casting}})
		}
		return nil
	}
	for _, record := range scene.sf.objects {
		batch := batches[record.pathID]
		if batch == nil {
			continue
		}
		o, ok := scene.sf.Object(record.pathID)
		if !ok || o.ClassID != classIDs["Mesh"] {
			continue
		}
		mesh, err := readMesh(o.Fields, true)
		if err != nil {
			return err
		}
		if err := draw(mesh, batch.order, batch.pieces, batch.still); err != nil {
			return err
		}
	}
	// Draw the loose pieces that share a surface together, like the game's batches.
	meshes, joined := map[*loadedFile]map[int64]*meshData{}, map[stageSurface]*meshData{}
	sort.SliceStable(loose, func(i, j int) bool { return !loose[i].still && loose[j].still })
	var order []stageSurface
	for _, piece := range loose {
		file, o, ok := a.resolve(scene, piece.mesh)
		if !ok || o.ClassID != classIDs["Mesh"] {
			continue // one of Unity's built-in shapes: an invisible wall
		}
		mesh, known := meshes[file][o.PathID]
		if !known {
			if meshes[file] == nil {
				meshes[file] = map[int64]*meshData{}
			}
			mesh, _ = readMesh(o.Fields, true)
			meshes[file][o.PathID] = mesh
		}
		if mesh == nil {
			continue
		}
		for i, surface := range piece.surfaces {
			if surface.material == 0 || i+1 >= len(mesh.firstIndex) {
				continue
			}
			if joined[surface] == nil {
				joined[surface] = &meshData{}
				order = append(order, surface)
			}
			if joined[surface].add(mesh, i, piece); !piece.still {
				joined[surface].firstIndex = []int{len(joined[surface].triangles)}
			}
		}
	}
	for _, surface := range order {
		mesh := joined[surface]
		mesh.firstIndex = append(append([]int{0}, mesh.firstIndex...), len(mesh.triangles))
		if len(mesh.triangles) == 0 {
			continue
		}
		parts, still := []int{0}, map[int]bool{0: len(mesh.firstIndex) == 2}
		if !still[0] {
			parts, still[1] = []int{0, 1}, true
		}
		if err := draw(mesh, []stageSurface{surface}, map[stageSurface][]int{surface: parts}, still); err != nil {
			return err
		}
	}
	if len(primitives) == 0 || len(images) == len(lightmaps) {
		return errors.New("no textured environment geometry found")
	}
	extras := map[string]any{}
	if sky := g.stageSky(a, scene, opt); sky != nil {
		extras["sky"] = sky
	}
	if fog := stageFog(scene.sf); fog != nil {
		extras["fog"] = fog
	}
	if sun := stageSun(scene.sf, place); sun != nil {
		extras["sun"] = sun
	}
	if grades := stageGrades(a, scene, place); len(grades) > 0 {
		extras["grades"] = grades
	}
	if probes := g.stageReflections(a, scene, place); probes != nil {
		extras["reflections"] = probes
	}
	if effects := paint.effects(folder, scene, probes); effects != nil {
		extras["effects"] = effects
	}
	g.doc["extras"] = extras
	g.doc["scene"] = 0
	g.doc["scenes"] = []any{map[string]any{"nodes": []int{0}}}
	g.doc["nodes"] = []any{map[string]any{"name": name, "mesh": 0}}
	g.doc["meshes"] = []any{map[string]any{"primitives": primitives}}
	g.doc["materials"] = materials
	g.doc["textures"] = textures
	g.doc["images"] = images
	g.doc["samplers"] = []any{map[string]any{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}}
	return g.writeGLB(target)
}
