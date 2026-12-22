package unityasset

import (
	"path"
	"path/filepath"
)

// An actor's prefab can reuse geometry, materials and colour maps independently.
// Search these additional families only when a real external pointer is missing.
// Never match materials by name. Many actors have an unrelated "mt_body".
var sharedActors = map[string][]string{
	"ch019": {"ch004001", "ch011014"},
	"ch050": {"ch027001"},
	"cm010": {"cm009001"},
	"cm011": {"cm009001"},
	"ef002": {"ef001001"},
	"ma003": {"ma001001"},
	"mt019": {"mt007001"},
	"mt023": {"mt019001"},
	"mt025": {"mt024001"},
	"mt026": {"mt024001"},
	"mt027": {"mt024001"},
	"mt028": {"mt024001"},
	"oa001": {"mt045001"},
	"oa051": {"oa019001", "oa019002", "oa019003"},
	"oa062": {"ch020001", "ch021001"},
	"pc004": {"ch004001"},
	"pc005": {"ch005001"},
	"pc012": {"ch012001"},
	"pc021": {"ma001001"},
	"sp012": {"sp002005"},
}

type actorSources struct {
	*assets
	folder  string
	pending map[string][]string
}

func (a *actorSources) candidates(pattern string) []string {
	id, root := filepath.Base(a.folder), filepath.Dir(a.folder)
	if len(id) < 6 {
		return nil
	}
	folders := []string{"common", id[:6] + "*"}
	folders = append(folders, sharedActors[id[:5]]...)
	folders = append(folders, id[:5]+"*")
	var files []string
	for _, folder := range folders {
		glob, _ := filepath.Glob(filepath.Join(root, folder, pattern))
		files = append(files, glob...)
	}
	return files
}

// Open siblings lazily. A weapon family can have hundreds of bundles. Stop
// as soon as Unity's exact CAB and object ID resolve, even on incomplete dumps.
func (a *actorSources) find(from *loadedFile, ref any, pattern string) (*loadedFile, Object, bool) {
	id, obj := pptr(ref)
	if obj == 0 || id <= 0 || id > len(from.sf.Externals) || a.byCAB[path.Base(from.sf.Externals[id-1])] != nil {
		return a.resolve(from, ref)
	}
	files, seen := a.pending[pattern]
	if !seen {
		files = a.candidates(pattern)
	}
	for len(files) > 0 {
		f := files[0]
		files = files[1:]
		if a.byCABOfBundle(f) == nil && a.add(f) == nil {
			if file, object, ok := a.resolve(from, ref); ok {
				a.pending[pattern] = files
				return file, object, true
			}
		}
	}
	a.pending[pattern] = nil
	return nil, Object{}, false
}

type objectKey struct {
	file *loadedFile
	id   int64
}

type prefabPart struct {
	material any
	group    int
}

// Link prefab-only settings back to the exact mesh in the export skeleton.
// GameObject IDs and renderer IDs change between the two files.
func (a *assets) prefabParts(prefab *loadedFile) map[objectKey]prefabPart {
	if prefab == nil {
		return nil
	}
	groups := map[int64]int{}
	controllers, _ := prefab.sf.ObjectsWith(classIDs["MonoBehaviour"], "_groups")
	for _, controller := range controllers {
		list, _ := controller.Fields["_groups"].([]any)
		for i, entry := range list {
			group, _ := entry.(map[string]any)
			refs, _ := group["Renderers"].([]any)
			for _, ref := range refs {
				if file, id := pptr(ref); file == 0 && id != 0 {
					groups[id] = i
				}
			}
		}
	}
	parts := map[objectKey]prefabPart{}
	renderers, _ := prefab.sf.Objects(classIDs["SkinnedMeshRenderer"])
	for _, r := range renderers {
		fid, pid := pptr(r.Fields["m_Mesh"])
		if fid <= 0 || fid > len(prefab.sf.Externals) || pid == 0 {
			continue
		}
		file := a.byCAB[path.Base(prefab.sf.Externals[fid-1])]
		mats, _ := r.Fields["m_Materials"].([]any)
		if file != nil && len(mats) > 0 {
			parts[objectKey{file, pid}] = prefabPart{mats[0], groups[r.PathID]}
		}
	}
	return parts
}

func (a *actorSources) colourMap(file *loadedFile, mat Object) {
	props, _ := mat.Fields["m_SavedProperties"].(map[string]any)
	envs, _ := props["m_TexEnvs"].([]any)
	for _, e := range envs {
		pair, _ := e.(map[string]any)
		switch pair["first"] {
		case "_MainTex", "_BaseMap", "_MainTex3":
			env, _ := pair["second"].(map[string]any)
			if _, _, found := a.find(file, env["m_Texture"], "texture/*.assetbundle"); found {
				return
			}
		}
	}
}
