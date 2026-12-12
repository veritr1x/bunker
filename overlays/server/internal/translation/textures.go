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
}

// buildTextures reads the packs switched on for this platform that fit the
// game files, a later pack's file over an earlier one's; nil when there are
// none. A pack that is missing, broken or made for other game files is left
// out whole.
func buildTextures(root, platform, listPath string) (*Textures, error) {
	enabled := ReadEnabled(root)
	if len(enabled) == 0 {
		return nil, nil
	}
	list, err := ReadGameList(listPath, platform)
	if err != nil {
		return nil, err
	}
	t := &Textures{Entries: map[string]Entry{}, Files: map[string]string{}}
	for _, id := range enabled {
		p, err := LoadTexturePack(filepath.Join(root, id+"."+platform))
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
	log.Printf("[Textures] %d files from the packs switched on", len(t.Entries))
	return t, nil
}
