package translation

import (
	"crypto/sha256"
	"encoding/hex"
	"log"
	"path/filepath"
	"sort"
)

// textureMark precedes the texture packs' id in the stored fingerprint, as
// bannerMark and motionMark do theirs.
const textureMark = "+textures:"

// Textures is what the texture packs switched on (texturepack.go) change in
// the list: each replaced object's entry, and the pack's file that is served
// for it. Nothing is built or copied: the files are the installed packs' own.
type Textures struct {
	ID      string            // of the files served: a list with other files gets a new revision
	Entries map[string]Entry  // by object id
	Files   map[string]string // object id -> the pack's file
	Packs   []string          // the packs they are from, in the order they apply
}

// buildTextures reads the packs switched on for this platform that fit the
// game files, a later pack's file over an earlier one's; nil when there are
// none. A pack that is missing, broken or made for other game files is left
// out whole.
func buildTextures(root, platform, listPath string) (*Textures, error) {
	var enabled []string
	for _, id := range ReadEnabled(root) {
		if !packRemoved(filepath.Join(root, id+"."+platform)) {
			enabled = append(enabled, id)
		}
	}
	scenes := filepath.Join(filepath.Dir(root), "external-mod-scenes", platform)
	enabled = append(enabled, ReadEnabled(scenes)...)
	t, err := texturesOf(root, platform, listPath, enabled)
	if t != nil {
		log.Printf("[Textures] %d files from the packs switched on", len(t.Entries))
	}
	return t, err
}

// heldTextures is the files of the packs the game's list names (HeldPacks),
// for a game that was last given a list before the packs switched on changed:
// it asks for what its start needs (the title's picture) before it asks for
// the list, and takes only that list's bytes. nil when a pack of them is gone
// or changed, so that they are no longer the files wanted (their id).
func heldTextures(root, platform, listPath, wanted string) *Textures {
	held := HeldPacks(root, platform)
	if len(held) == 0 || wanted == "" {
		return nil
	}
	t, err := texturesOf(root, platform, listPath, held)
	if err != nil || t == nil || t.ID != wanted {
		log.Printf("[Textures] the packs of the list the game holds (%v) are not all here: the originals are served until it takes the list", held)
		return nil
	}
	log.Printf("[Textures] %d files of the list the game holds (%v), until it takes the list", len(t.Entries), held)
	return t
}

// texturesOf is the named packs' files for this platform, a later pack's over
// an earlier one's; nil when they replace nothing.
func texturesOf(root, platform, listPath string, ids []string) (*Textures, error) {
	if len(ids) == 0 {
		return nil, nil
	}
	list, err := ReadGameList(listPath, platform)
	if err != nil {
		return nil, err
	}
	t := &Textures{Entries: map[string]Entry{}, Files: map[string]string{}}
	for _, id := range ids {
		p, err := LoadTexturePack(filepath.Join(root, id+"."+platform))
		if err != nil && len(id) == 38 && id[:6] == "scene-" {
			p, err = LoadTexturePack(filepath.Join(filepath.Dir(root), "external-mod-scenes", platform, id+"."+platform))
		}
		if err == nil {
			err = p.Fits(list)
		}
		if err != nil {
			log.Printf("[Textures] %s is not used: %v", id, err)
			continue
		}
		for object, b := range p.Bundles {
			t.Entries[object] = Entry{ObjectID: object, Path: b.Path, Size: b.Size, CRC: b.CRC, MD5: b.MD5}
			t.Files[object] = p.BundlePath(object)
		}
		t.Packs = append(t.Packs, id)
	}
	if len(t.Entries) == 0 {
		return nil, nil
	}
	objects := make([]string, 0, len(t.Entries))
	for object := range t.Entries {
		objects = append(objects, object)
	}
	sort.Strings(objects)
	sum := sha256.New()
	for _, object := range objects {
		sum.Write([]byte(object + ":" + t.Entries[object].MD5 + ";"))
	}
	t.ID = hex.EncodeToString(sum.Sum(nil))[:16]
	return t, nil
}
