package unityasset

import (
	"errors"
	"fmt"
	"path/filepath"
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
}

func stageBatches(scene *SerializedFile) (map[int64]*stageBatch, error) {
	filters, err := scene.Objects(classIDs["MeshFilter"])
	if err != nil {
		return nil, err
	}
	meshFor := make(map[int64]int64)
	for _, f := range filters {
		_, obj := pptr(f.Fields["m_GameObject"])
		file, mesh := pptr(f.Fields["m_Mesh"])
		if file == 0 && mesh != 0 {
			meshFor[obj] = mesh
		}
	}
	renderers, err := scene.Objects(classIDs["MeshRenderer"])
	if err != nil {
		return nil, err
	}
	batches := make(map[int64]*stageBatch)
	for _, r := range renderers {
		_, obj := pptr(r.Fields["m_GameObject"])
		mesh := meshFor[obj]
		enabled, _ := r.Fields["m_Enabled"].(bool)
		info, _ := r.Fields["m_StaticBatchInfo"].(map[string]any)
		first, length := num(info["firstSubMesh"]), num(info["subMeshCount"])
		if !enabled || mesh == 0 || length < 1 {
			continue
		}
		list, _ := r.Fields["m_Materials"].([]any)
		atlas := num(r.Fields["m_LightmapIndex"])
		for i, ref := range list {
			file, mat := pptr(ref)
			if file != 1 || mat == 0 || i >= length {
				continue
			}
			b := batches[mesh]
			if b == nil {
				b = &stageBatch{pieces: make(map[stageSurface][]int)}
				batches[mesh] = b
			}
			surface := stageSurface{mat, atlas}
			if _, exists := b.pieces[surface]; !exists {
				b.order = append(b.order, surface)
			}
			b.pieces[surface] = append(b.pieces[surface], first+i)
		}
	}
	return batches, nil
}

// EnvironmentToGLB reads only the selected scenery bundle. The Archive
// offers stages with local geometry, materials and baked lightmaps. Ignore
// separate effects, collision volumes, scene scripts and gameplay objects.
func EnvironmentToGLB(folder, target string, opt ModelOptions) error {
	name := filepath.Base(folder)
	a := &assets{byCAB: map[string]*loadedFile{}}
	if err := a.add(filepath.Join(folder, name+".assetbundle")); err != nil {
		return err
	}
	scene := a.byCAB["BuildPlayer-"+name]
	library := a.byCAB["BuildPlayer-"+name+".sharedAssets"]
	if scene == nil || library == nil || len(scene.sf.Externals) == 0 || !strings.HasSuffix(scene.sf.Externals[0], ".sharedAssets") {
		return errors.New("this scene does not include its own assets")
	}
	batches, err := stageBatches(scene.sf)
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
			base = g.material(a, library, mat, &textures, &images, opt)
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
		for _, surface := range batch.order {
			mat, ok := material(surface)
			if !ok {
				continue
			}
			var indices []uint32
			for _, part := range batch.pieces[surface] {
				if part < 0 || part+1 >= len(mesh.firstIndex) {
					return errors.New("invalid scene submesh")
				}
				indices = append(indices, mesh.triangles[mesh.firstIndex[part]:mesh.firstIndex[part+1]]...)
			}
			if len(indices) == 0 {
				continue
			}
			idx := g.accessor(le(indices), 5125, len(indices), "SCALAR", 34963, nil)
			primitives = append(primitives, map[string]any{"attributes": attrs, "indices": idx, "material": mat})
		}
	}
	if len(primitives) == 0 || len(images) == len(lightmaps) {
		return errors.New("no textured environment geometry found")
	}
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
