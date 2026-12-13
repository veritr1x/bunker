package translation

import (
	"crypto/md5"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"unicode/utf8"
)

// A texture pack is a set of replacement asset bundles a player adds (Pod
// Programs › Texture packs): a zip of pack.json and bundles/<object id>.assetbundle,
// kept unpacked in <assetRoot>/texture-packs/<id>.<platform>/. Bunker ships
// none. A pack comes from strangers: only the fields below are read, every
// name in it is checked against a pattern, and nothing in it names a path.
// docs/TEXTURE-PACKS.md states the format for pack makers.

// TexturePacksDir is the packs' folder under the server's asset root.
const TexturePacksDir = "texture-packs"

// MaxPackIndexBytes is the largest pack.json read.
const MaxPackIndexBytes = 64 << 20

// The largest bundle a pack may hold, and the most all its bundles may add up
// to: far above any real pack, and low enough that sizes a stranger writes in
// an index can be added up and checked against the free space.
const (
	MaxPackBundleBytes uint64 = 4 << 30
	MaxPackTotalBytes  uint64 = 256 << 30
)

const (
	enabledName   = "enabled.json"
	packIndexName = "pack.json"
	removedName   = "removed" // in a pack's folder: removed by the player, kept for a game that holds its list
	maxPackName   = 80
	maxPackVer    = 40
	maxPackAbout  = 400
	maxPackScale  = 8
)

var (
	packIDPattern   = regexp.MustCompile(`^[a-z0-9-]{1,40}$`)
	objectIDPattern = regexp.MustCompile(`^[A-Za-z0-9_-]{1,64}$`)
	md5Pattern      = regexp.MustCompile(`^[0-9a-f]{32}$`)
)

// PackBundle is one replaced file: the path the game's list gives its object
// id, and the size, CRC and md5 of the pack's file as the server sends it.
type PackBundle struct {
	Path string `json:"path"`
	Size uint64 `json:"size"`
	CRC  uint32 `json:"crc"`
	MD5  string `json:"md5"`
}

// TexturePack is a pack's index.
type TexturePack struct {
	ID, Name, Version, Platform, ListMD5, About string
	Scale                                       int                   // how many times larger each side of its textures is
	Bundles                                     map[string]PackBundle // by object id
	Dir                                         string                // the installed folder (LoadTexturePack, InstalledPacks)
}

// PackError is a refusal Pod Programs turns into words by its code:
// "bad_index", "unsupported_format", "wrong_platform", "wrong_game_files",
// "missing_file".
type PackError struct{ Code, Detail string }

func (e *PackError) Error() string {
	if e.Detail == "" {
		return "texture pack: " + e.Code
	}
	return "texture pack: " + e.Code + ": " + e.Detail
}

func badIndex(format string, args ...any) error {
	return &PackError{Code: "bad_index", Detail: fmt.Sprintf(format, args...)}
}

// plainText reports whether s is shown as written: no more than limit
// characters, valid UTF-8 and no control characters.
func plainText(s string, limit int) bool {
	if !utf8.ValidString(s) || utf8.RuneCountInString(s) > limit {
		return false
	}
	for _, r := range s {
		if r < 0x20 || r == 0x7f {
			return false
		}
	}
	return true
}

// ParseTexturePack reads a pack.json (format 1) and checks every field.
func ParseTexturePack(data []byte) (*TexturePack, error) {
	var raw struct {
		Format   int                   `json:"format"`
		ID       string                `json:"id"`
		Name     string                `json:"name"`
		Version  string                `json:"version"`
		Platform string                `json:"platform"`
		ListMD5  string                `json:"list_md5"`
		Scale    int                   `json:"scale"`
		About    string                `json:"about"`
		Bundles  map[string]PackBundle `json:"bundles"`
	}
	if err := json.Unmarshal(data, &raw); err != nil {
		return nil, badIndex("not valid: %v", err)
	}
	if raw.Format != 1 {
		return nil, &PackError{Code: "unsupported_format", Detail: fmt.Sprint(raw.Format)}
	}
	switch {
	case !packIDPattern.MatchString(raw.ID):
		return nil, badIndex("id")
	case raw.Platform != "android" && raw.Platform != "ios":
		return nil, badIndex("platform")
	case !md5Pattern.MatchString(raw.ListMD5):
		return nil, badIndex("list_md5")
	case raw.Scale < 1 || raw.Scale > maxPackScale:
		return nil, badIndex("scale")
	case !plainText(raw.Name, maxPackName):
		return nil, badIndex("name")
	case !plainText(raw.Version, maxPackVer):
		return nil, badIndex("version")
	case !plainText(raw.About, maxPackAbout):
		return nil, badIndex("about")
	case len(raw.Bundles) == 0:
		return nil, badIndex("no bundles")
	}
	var total uint64
	for id, b := range raw.Bundles {
		if !objectIDPattern.MatchString(id) || b.Path == "" || b.Size == 0 || b.Size > MaxPackBundleBytes || !md5Pattern.MatchString(b.MD5) {
			return nil, badIndex("bundle %q", id)
		}
		if total += b.Size; total > MaxPackTotalBytes { // each is at most MaxPackBundleBytes: the sum cannot wrap before this
			return nil, badIndex("the pack is larger than %d GB", MaxPackTotalBytes>>30)
		}
	}
	return &TexturePack{ID: raw.ID, Name: raw.Name, Version: raw.Version, Platform: raw.Platform, ListMD5: raw.ListMD5,
		About: raw.About, Scale: raw.Scale, Bundles: raw.Bundles}, nil
}

// Folder is the name of the pack's installed folder.
func (p *TexturePack) Folder() string { return p.ID + "." + p.Platform }

// BundlePath is the installed file that replaces an object.
func (p *TexturePack) BundlePath(objectID string) string {
	return filepath.Join(p.Dir, "bundles", objectID+".assetbundle")
}

// Size is the bytes of the pack's bundles.
func (p *TexturePack) Size() uint64 {
	var n uint64
	for _, b := range p.Bundles {
		n += b.Size
	}
	return n
}

// LoadTexturePack reads an installed pack. Its folder must be named for it
// and hold every bundle at the stated size (the md5 was checked as the pack
// was added, and is not read again).
func LoadTexturePack(dir string) (*TexturePack, error) {
	info, err := os.Stat(filepath.Join(dir, packIndexName))
	if err != nil {
		return nil, badIndex("%v", err)
	}
	if info.Size() > MaxPackIndexBytes {
		return nil, badIndex("index is larger than %d MB", MaxPackIndexBytes>>20)
	}
	data, err := os.ReadFile(filepath.Join(dir, packIndexName))
	if err != nil {
		return nil, badIndex("%v", err)
	}
	p, err := ParseTexturePack(data)
	if err != nil {
		return nil, err
	}
	if p.Folder() != filepath.Base(dir) {
		return nil, badIndex("the folder is not %s", p.Folder())
	}
	p.Dir = dir
	for id, b := range p.Bundles {
		if st, err := os.Stat(p.BundlePath(id)); err != nil || !st.Mode().IsRegular() || uint64(st.Size()) != b.Size {
			return nil, &PackError{Code: "missing_file", Detail: id}
		}
	}
	return p, nil
}

// GameList is every entry of one platform's list.bin, and the list's md5:
// what a pack is checked against.
type GameList struct {
	Platform, MD5 string
	Entries       map[string]Entry // by object id
}

// ReadGameList reads the whole list (about 200,000 entries); the server
// itself keeps only the text entries (readListInfo).
func ReadGameList(listPath, platform string) (*GameList, error) {
	data, err := os.ReadFile(listPath)
	if err != nil {
		return nil, err
	}
	_, entries, err := ParseList(data)
	if err != nil {
		return nil, err
	}
	sum := md5.Sum(data)
	l := &GameList{Platform: platform, MD5: hex.EncodeToString(sum[:]), Entries: make(map[string]Entry, len(entries))}
	for _, e := range entries {
		l.Entries[e.ObjectID] = e
	}
	return l, nil
}

// Fits reports whether the pack was made for these game files: the same
// platform, the same list, and every object it replaces in that list under
// the path the pack states.
func (p *TexturePack) Fits(l *GameList) error {
	if p.Platform != l.Platform {
		return &PackError{Code: "wrong_platform", Detail: p.Platform}
	}
	if p.ListMD5 != l.MD5 {
		return &PackError{Code: "wrong_game_files"}
	}
	for id, b := range p.Bundles {
		if e, ok := l.Entries[id]; !ok || e.Path != b.Path {
			return &PackError{Code: "wrong_game_files", Detail: id}
		}
	}
	return nil
}

type enabledFile struct {
	Format  int      `json:"format"`
	Enabled []string `json:"enabled"`
}

// ReadEnabled is the ids of the packs switched on, in the order they apply
// (a later pack's file replaces an earlier one's). root is the packs' folder.
func ReadEnabled(root string) []string {
	data, err := os.ReadFile(filepath.Join(root, enabledName))
	if err != nil {
		return nil
	}
	var f enabledFile
	if json.Unmarshal(data, &f) != nil || f.Format != 1 {
		return nil
	}
	var ids []string
	seen := map[string]bool{}
	for _, id := range f.Enabled {
		if packIDPattern.MatchString(id) && !seen[id] {
			seen[id] = true
			ids = append(ids, id)
		}
	}
	return ids
}

// WriteEnabled saves the ids of the packs switched on.
func WriteEnabled(root string, ids []string) error {
	f := enabledFile{Format: 1, Enabled: []string{}}
	seen := map[string]bool{}
	for _, id := range ids {
		if !seen[id] {
			seen[id] = true
			f.Enabled = append(f.Enabled, id)
		}
	}
	data, err := json.Marshal(f)
	if err != nil {
		return err
	}
	return writeFileAtomic(filepath.Join(root, enabledName), data, 0644)
}

// The game asks for what its start needs (the title's picture) before it asks
// for the list, and takes only the bytes of the list it was last given. So the
// packs that list was made from are remembered, in <root>/held.<platform>.json,
// and their files served until the game takes another list (textures.go). A
// pack of them that the player removes meanwhile keeps its files, marked
// removed and no longer listed, until then.

type heldFile struct {
	Format int      `json:"format"`
	Packs  []string `json:"packs"`
}

func heldPath(root, platform string) string { return filepath.Join(root, "held."+platform+".json") }

// HeldPacks is the ids of the packs the list last given to this platform's
// game was made from, in the order they apply; none when it named no pack.
func HeldPacks(root, platform string) []string {
	data, err := os.ReadFile(heldPath(root, platform))
	if err != nil {
		return nil
	}
	var f heldFile
	if json.Unmarshal(data, &f) != nil || f.Format != 1 {
		return nil
	}
	var ids []string
	for _, id := range f.Packs {
		if packIDPattern.MatchString(id) {
			ids = append(ids, id)
		}
	}
	return ids
}

// writeHeld saves the packs the list just given was made from.
func writeHeld(root, platform string, ids []string) error {
	if len(ids) == 0 {
		if err := os.Remove(heldPath(root, platform)); err != nil && !os.IsNotExist(err) {
			return err
		}
		return nil
	}
	data, err := json.Marshal(heldFile{Format: 1, Packs: ids})
	if err != nil {
		return err
	}
	return writeFileAtomic(heldPath(root, platform), data, 0644)
}

// MarkPackRemoved keeps a removed pack's folder for a game that still holds a
// list naming its files: it is no longer listed or switched on, and goes when
// the game takes another list (Translator.dropRemovedPacks).
func MarkPackRemoved(dir string) error {
	return writeFileAtomic(filepath.Join(dir, removedName), nil, 0644)
}

func packRemoved(dir string) bool {
	_, err := os.Stat(filepath.Join(dir, removedName))
	return err == nil
}

// PackFiles is the files of an installed pack, object id to md5, for the
// game's cache to forget: from its index, or, when that cannot be read, from
// the files themselves.
func PackFiles(dir string) map[string]string {
	bundles := map[string]string{}
	if data, err := os.ReadFile(filepath.Join(dir, packIndexName)); err == nil {
		if p, err := ParseTexturePack(data); err == nil {
			for id, b := range p.Bundles {
				bundles[id] = b.MD5
			}
			return bundles
		}
	}
	files, _ := os.ReadDir(filepath.Join(dir, "bundles"))
	for _, f := range files {
		id, ok := strings.CutSuffix(f.Name(), ".assetbundle")
		if !ok {
			continue
		}
		if file, err := os.Open(filepath.Join(dir, "bundles", f.Name())); err == nil {
			h := md5.New()
			if _, err := io.Copy(h, file); err == nil {
				bundles[id] = hex.EncodeToString(h.Sum(nil))
			}
			file.Close()
		}
	}
	return bundles
}

// InstalledPacks is every <id>.<platform> folder in root, by folder name. A
// folder whose pack cannot be read is returned with its ID, Platform and Dir
// only (Bundles nil), so it can still be listed and removed. A pack the player
// removed (MarkPackRemoved) is not one of them.
func InstalledPacks(root string) []*TexturePack {
	dirs, _ := os.ReadDir(root)
	var packs []*TexturePack
	for _, d := range dirs {
		name := d.Name()
		dot := strings.LastIndex(name, ".")
		if !d.IsDir() || dot <= 0 {
			continue
		}
		id, platform := name[:dot], name[dot+1:]
		if !packIDPattern.MatchString(id) || (platform != "android" && platform != "ios") {
			continue
		}
		dir := filepath.Join(root, name)
		if packRemoved(dir) {
			continue
		}
		p, err := LoadTexturePack(dir)
		if err != nil {
			p = &TexturePack{ID: id, Platform: platform, Dir: dir}
		}
		packs = append(packs, p)
	}
	sort.Slice(packs, func(i, j int) bool { return packs[i].Folder() < packs[j].Folder() })
	return packs
}
