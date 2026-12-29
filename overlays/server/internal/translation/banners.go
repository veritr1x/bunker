package translation

import (
	"bytes"
	"crypto/md5"
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"hash/crc32"
	"log"
	"os"
	"path/filepath"
	"sort"
	"strings"

	"github.com/pierrec/lz4/v4"

	"lunar-tear/server/mobile/unityasset"
)

// Banner 900 is Record: Garden of Benediction's first run (August 2021). The
// live game redrew that run's banner, 512, for the January 2022 rerun
// ("Resurrected"), so no game file has the 2021 one. The Original calendar
// shows banner 900 for that run (event_banners.json); its bundles are built
// here from the player's own files, as the game names them:
//
//   - ui)quest)<lang>)banner)event_banner_900, the event screen: banner 512's
//     bundle with the recreated image from the notice pack
//     (web/bunker/banners/<lang>/event_banner_900.astc, scripts/notice_tools/recreate_banners.py;
//     notice pack 6 had it at banners/, which launchers' pack check refused);
//     Japanese 512 was never redrawn and keeps its own image.
//   - ui)quest)<lang>)mom_banner)event_mom_banner_900, the strip: banner
//     512's with the home screen's 2021 strip, which was never redrawn
//     (ui)mom_banner)<lang>)mom_banner_event_mom_banner_512).
//
// A bundle is renamed in place (names of the same length: the bundle's file
// layout stays) and given the new pixels (the same size and format), so no
// field of the texture changes. The game finds the bundles through entries
// added to the list it is served.
//
// Mama's News images (m_dokan pages, ui)mom_promotion)<lang>)banner)prm<id>) the
// game files lack in a language, built from another language's bundle with its
// language renamed: the 2021 welcome-back pages, which survive only in Japanese
// (prm218 with recreate_promotions.py's image from the pack, its title text in
// the language's own lettering; prm219 has none), and global events' pages
// Japanese never had, from English.
const bannerVersion = "22"

// promotionImages: the Mama's News image, the language it is missing in, and
// the language its bundle is built from; withImage: only with the pack's image.
var promotionImages = []struct {
	image, lang, from string
	withImage         bool
}{
	{"prm218", "en", "ja", true}, {"prm218", "ko", "ja", true},
	{"prm219", "en", "ja", false}, {"prm219", "ko", "ja", false},
	{"prm9004", "ja", "en", false}, {"prm1072", "ja", "en", false}, {"prm1073", "ja", "en", false},
}

var bannerLanguages = []string{"en", "ja", "ko"}

type bannerSpec struct {
	Path, Template string      // list paths
	Old, New       string      // the name the template bundle uses for itself, and its replacement
	PackImages     []string    // the image from the notice pack, the first of these it has
	FromBundle     string      // else the image of this bundle (a list path), if any
	NeedsImage     bool        // built only with an image from the pack
	Also           [][2]string // further names to replace, of the same length
	Items          []int       // original step panel with local reward icons
	WebP           string      // SHA-256 of a lossless image in the notice pack
	QuestPNG       []byte      // local quest art, used only when this path is missing
	HomeSource     string      // exact home pixels or a documented same-campaign fallback
	ResizeNames    bool        // rebuild length-prefixed Unity names for nonstandard filenames
	MissingOnly    bool        // never replace an existing localized bundle
}

func bannerSpecs() []bannerSpec {
	var specs []bannerSpec
	for _, lang := range bannerLanguages {
		specs = append(specs, bannerSpec{
			Path: "ui)quest)" + lang + ")banner)event_banner_900", Template: "ui)quest)" + lang + ")banner)event_banner_512",
			Old: "event_banner_512", New: "event_banner_900",
			PackImages: []string{"web/bunker/banners/" + lang + "/event_banner_900.astc", "banners/" + lang + "/event_banner_900.astc"},
		}, bannerSpec{
			Path: "ui)quest)" + lang + ")mom_banner)event_mom_banner_900", Template: "ui)quest)" + lang + ")mom_banner)event_mom_banner_512",
			Old: "event_mom_banner_512", New: "event_mom_banner_900", FromBundle: "ui)mom_banner)" + lang + ")mom_banner_event_mom_banner_512",
		})
	}
	// Global's 2022 Cage poster only shipped in English and Korean.
	specs = append(specs, bannerSpec{
		Path: "ui)quest)ja)banner)event_banner_982", Template: "ui)quest)en)banner)event_banner_982",
		Old: ")en)", New: ")ja)", Also: [][2]string{{"/en/", "/ja/"}}, MissingOnly: true,
	})
	// These three JP Record posters survive under later rerun IDs.
	// The other missing posters use the approved PNGs in questBannerSpecs.
	for _, pair := range [][2]string{{"520", "577"}, {"523", "559"}, {"525", "579"}} {
		for _, lang := range bannerLanguages {
			old, name := "event_banner_"+pair[1], "event_banner_"+pair[0]
			specs = append(specs, bannerSpec{
				Path: "ui)quest)" + lang + ")banner)" + name, Template: "ui)quest)" + lang + ")banner)" + old,
				Old: old, New: name, MissingOnly: true,
			})
		}
	}
	return append(specs, promotionSpecs()...)
}

func promotionSpecs() []bannerSpec {
	var specs []bannerSpec
	for _, p := range promotionImages {
		s := bannerSpec{
			Path: "ui)mom_promotion)" + p.lang + ")banner)" + p.image, Template: "ui)mom_promotion)" + p.from + ")banner)" + p.image,
			Old: ")" + p.from + ")", New: ")" + p.lang + ")", Also: [][2]string{{"/" + p.from + "/", "/" + p.lang + "/"}},
		}
		if p.withImage {
			s.PackImages, s.NeedsImage = []string{"web/bunker/promotion/" + p.lang + "/" + p.image + ".astc"}, true
		}
		specs = append(specs, s)
	}
	return specs
}

type node struct {
	flags uint32
	name  string
	data  []byte
}

// nodeBundle is a UnityFS bundle with its files read out.
type nodeBundle struct {
	version                     uint32
	unityVersion, unityRevision string
	flags                       uint32
	hash                        []byte
	nodes                       []node
}

// readNodes reads every file of an unmasked UnityFS bundle.
func readNodes(plain []byte) (*nodeBundle, error) {
	be := binary.BigEndian
	r := &byteReader{b: plain}
	if r.cstring() != "UnityFS" {
		return nil, errors.New("not a UnityFS bundle")
	}
	b := &nodeBundle{version: r.u32(be), unityVersion: r.cstring(), unityRevision: r.cstring()}
	r.u64(be) // size
	compressedInfo, infoSize := int(r.u32(be)), int(r.u32(be))
	b.flags = r.u32(be)
	if r.err != nil {
		return nil, r.err
	}
	if b.version != 6 || b.flags&0x40 == 0 || b.flags&0x80 != 0 {
		return nil, fmt.Errorf("bundle version %d flags 0x%x is not supported", b.version, b.flags)
	}
	info, err := uncompress(b.flags, r.take(compressedInfo), infoSize)
	if err != nil || r.err != nil {
		return nil, errors.Join(err, r.err)
	}
	ir := &byteReader{b: info}
	b.hash = bytes.Clone(ir.take(16))
	type block struct {
		size, csize uint32
		flags       uint16
	}
	blocks := make([]block, ir.count(be, 10))
	total := 0
	for i := range blocks {
		blocks[i] = block{ir.u32(be), ir.u32(be), ir.u16(be)}
		total += int(blocks[i].size)
	}
	if total > maxTextBytes {
		return nil, fmt.Errorf("bundle of %d bytes is out of range", total)
	}
	count := ir.count(be, 21)
	type place struct{ offset, size uint64 }
	places := make([]place, count)
	b.nodes = make([]node, count)
	for i := range b.nodes {
		places[i] = place{ir.u64(be), ir.u64(be)}
		b.nodes[i].flags = ir.u32(be)
		b.nodes[i].name = ir.cstring()
	}
	if ir.err != nil {
		return nil, ir.err
	}
	var data []byte
	for _, bl := range blocks {
		part, err := uncompress(uint32(bl.flags), r.take(int(bl.csize)), int(bl.size))
		if err != nil || r.err != nil {
			return nil, errors.Join(err, r.err)
		}
		data = append(data, part...)
	}
	for i, p := range places {
		if p.offset > uint64(len(data)) || p.size > uint64(len(data))-p.offset {
			return nil, fmt.Errorf("file %s at %d+%d is past the bundle's %d bytes", b.nodes[i].name, p.offset, p.size, len(data))
		}
		b.nodes[i].data = data[p.offset : p.offset+p.size]
	}
	return b, nil
}

// writeNodes writes a bundle with its files in one LZ4HC block, in order.
func writeNodes(b *nodeBundle) ([]byte, error) {
	return packNodes(b, false)
}

func packNodes(b *nodeBundle, fast bool) ([]byte, error) {
	be := binary.BigEndian
	var data []byte
	for _, n := range b.nodes {
		data = append(data, n.data...)
	}
	payload := data
	blockFlags := uint16(0)
	if fast {
		// A full selection has over 150 MB of raw RGBA. Avoid LZ4HC's
		// deep search while the game waits for the server to start.
		dst := make([]byte, lz4.CompressBlockBound(len(data)))
		if n, err := lz4.CompressBlock(data, dst, nil); err == nil && n > 0 && n < len(data) {
			payload, blockFlags = dst[:n], 2
		}
	} else if packed, ok := compressHC(data); ok {
		payload, blockFlags = packed, 3
	}
	var info bytes.Buffer
	info.Write(b.hash)
	binary.Write(&info, be, uint32(1))
	binary.Write(&info, be, uint32(len(data)))
	binary.Write(&info, be, uint32(len(payload)))
	binary.Write(&info, be, blockFlags)
	binary.Write(&info, be, uint32(len(b.nodes)))
	offset := uint64(0)
	for _, n := range b.nodes {
		binary.Write(&info, be, offset)
		binary.Write(&info, be, uint64(len(n.data)))
		binary.Write(&info, be, n.flags)
		info.WriteString(n.name)
		info.WriteByte(0)
		offset += uint64(len(n.data))
	}
	storedInfo, infoPacked := compressHC(info.Bytes())
	flags := b.flags &^ 0x3f
	if infoPacked {
		flags |= 3
	}
	var head bytes.Buffer
	head.WriteString("UnityFS\x00")
	binary.Write(&head, be, b.version)
	head.WriteString(b.unityVersion + "\x00" + b.unityRevision + "\x00")
	total := head.Len() + 8 + 12 + len(storedInfo) + len(payload)
	binary.Write(&head, be, int64(total))
	binary.Write(&head, be, uint32(len(storedInfo)))
	binary.Write(&head, be, uint32(info.Len()))
	binary.Write(&head, be, flags)
	head.Write(storedInfo)
	head.Write(payload)
	return head.Bytes(), nil
}

// resSOf is the texture data file of a banner bundle (its .resS) and the serialized file.
func bannerFiles(b *nodeBundle) (serialized, resS *node, err error) {
	for i := range b.nodes {
		if strings.HasSuffix(b.nodes[i].name, ".resS") {
			resS = &b.nodes[i]
		} else {
			serialized = &b.nodes[i]
		}
	}
	if len(b.nodes) != 2 || serialized == nil || resS == nil {
		return nil, nil, fmt.Errorf("bundle has %d files, want a serialized file and its .resS", len(b.nodes))
	}
	return serialized, resS, nil
}

// buildBanner renames a masked banner bundle for spec.Path and gives it
// pixels (nil keeps the template's). crc is list.bin's: the CRC-32 of the
// bundle's files together.
func buildBanner(raw []byte, spec bannerSpec, pixels []byte) (out []byte, crc uint32, err error) {
	return buildBannerIn("", raw, spec, pixels)
}

func buildBannerIn(assets string, raw []byte, spec bannerSpec, pixels []byte) (out []byte, crc uint32, err error) {
	renames := spec.Also
	if spec.Old != "" {
		renames = append([][2]string{{spec.Old, spec.New}}, spec.Also...)
	}
	for _, r := range renames {
		if spec.QuestPNG == nil && !spec.ResizeNames && (len(r[0]) != len(r[1]) || len(spec.Path) != len(spec.Template)) {
			return nil, 0, fmt.Errorf("%s: names must keep their length", spec.Path)
		}
	}
	plain, err := unityasset.Unmask(raw, spec.Template)
	if err != nil {
		return nil, 0, err
	}
	b, err := readNodes(plain)
	if err != nil {
		return nil, 0, err
	}
	serialized, resS, err := bannerFiles(b)
	if err != nil {
		return nil, 0, err
	}
	oldCAB := serialized.name
	sum := md5.Sum([]byte(spec.Path))
	newCAB := "CAB-" + hex.EncodeToString(sum[:])
	if len(oldCAB) != len(newCAB) || !strings.HasPrefix(oldCAB, "CAB-") {
		return nil, 0, fmt.Errorf("%s: file name %q is not a CAB name", spec.Template, oldCAB)
	}
	data := bytes.Clone(serialized.data)
	if !bytes.Contains(data, []byte(oldCAB)) {
		return nil, 0, fmt.Errorf("%s does not name its file %s", spec.Template, oldCAB)
	}
	data = bytes.ReplaceAll(data, []byte(oldCAB), []byte(newCAB))
	for _, r := range renames {
		if !bytes.Contains(data, []byte(r[0])) {
			return nil, 0, fmt.Errorf("%s does not name %s", spec.Template, r[0])
		}
		if len(r[0]) == len(r[1]) {
			data = bytes.ReplaceAll(data, []byte(r[0]), []byte(r[1]))
		} else {
			data, err = renameQuest(data, r[0], r[1])
			if err != nil {
				return nil, 0, err
			}
		}
	}
	serialized.data, serialized.name = data, newCAB
	resS.name = newCAB + ".resS"
	if len(spec.Items) > 0 {
		panel, err := renderStepPanel(assets, spec)
		if err != nil {
			return nil, 0, err
		}
		resS.data, err = summonTexture(serialized.data, panel, sum)
		if err != nil {
			return nil, 0, err
		}
	} else if spec.HomeSource != "" {
		resS.data, err = homeTexture(assets, spec.HomeSource, serialized.data, sum)
		if err != nil {
			return nil, 0, err
		}
	} else if spec.QuestPNG != nil && strings.HasPrefix(spec.Path, "ui)gacha)") {
		panel, err := launchPanel(spec.Path, spec.QuestPNG)
		if err != nil {
			return nil, 0, err
		}
		resS.data, err = summonTexture(serialized.data, panel, sum)
		if err != nil {
			return nil, 0, err
		}
	} else if spec.QuestPNG != nil {
		resS.data, err = questPixels(serialized.data, spec.QuestPNG, sum)
		if err != nil {
			return nil, 0, err
		}
	} else if spec.WebP != "" {
		resS.data, err = summonPixels(assets, spec.Path, serialized.data, pixels, sum)
		if err != nil {
			return nil, 0, err
		}
	} else if pixels != nil {
		if len(pixels) != len(resS.data) {
			return nil, 0, fmt.Errorf("%s: image of %d bytes, the banner has %d", spec.Path, len(pixels), len(resS.data))
		}
		resS.data = pixels
	}
	bundle, err := packNodes(b, spec.WebP != "" || len(spec.Items) > 0)
	if err != nil {
		return nil, 0, err
	}
	marker := raw[0]
	if marker != 0x31 && marker != 0x32 {
		marker = 0x32
	}
	crc = crc32.Update(crc32.ChecksumIEEE(serialized.data), crc32.IEEETable, resS.data)
	return Mask(bundle, spec.Path, marker), crc, nil
}

// bannerPixels is the image of a banner bundle in the game files (its .resS).
func bannerPixels(assets, path string) ([]byte, error) {
	raw, err := os.ReadFile(bannerBundlePath(assets, path))
	if err != nil {
		return nil, err
	}
	plain, err := unityasset.Unmask(raw, path)
	if err != nil {
		return nil, err
	}
	b, err := readNodes(plain)
	if err != nil {
		return nil, err
	}
	_, resS, err := bannerFiles(b)
	if err != nil {
		return nil, err
	}
	return resS.data, nil
}

func bannerBundlePath(assets, path string) string {
	return filepath.Join(assets, "assetbundle", strings.ReplaceAll(path, ")", "/")+".assetbundle")
}

// Banners are the built bundles: their list entries by object id and the
// entries to add to the list (whole entries, in order).
type Banners struct {
	Rewards map[string]Entry `json:"rewards,omitempty"` // replacements keep their existing list index and object id
	ID      string           `json:"id"`
	Entries map[string]Entry `json:"entries"`
	Added   [][]byte         `json:"added"`
	Tags    *Entry           `json:"tags,omitempty"` // replacement resources/tag.txt for the new appeal panels
}

const entryNumber = 1 // an entry's index field

// newEntry is template (an entry of list.bin, without its list field) for e,
// numbered number (zero keeps the original number); its other fields are kept.
func newEntry(template []byte, e Entry, number uint64) []byte {
	var out []byte
	walkFields(template, func(f protoField) bool {
		switch {
		case f.number == entryNumber && f.wire == 0 && number != 0:
			out = appendVarintField(out, entryNumber, number)
		case f.number == entryPath && f.wire == 2:
			out = appendBytesField(out, entryPath, []byte(e.Path))
		case f.number == entrySize && f.wire == 0:
			out = appendVarintField(out, entrySize, e.Size)
		case f.number == entryCRC && f.wire == 0:
			out = appendVarintField(out, entryCRC, uint64(e.CRC))
		case f.number == entryMD5 && f.wire == 2:
			out = appendBytesField(out, entryMD5, []byte(e.MD5))
		case f.number == entryObjectID && f.wire == 2:
			out = appendBytesField(out, entryObjectID, []byte(e.ObjectID))
		default:
			out = append(out, f.raw...)
		}
		return true
	})
	return out
}

// listTemplates reads what the banners need from list.bin: the template
// entries by path, every object id in use and the highest entry number.
func listTemplates(data []byte, paths map[string]bool) (templates map[string][]byte, ids map[string]bool, top uint64, err error) {
	templates, ids = map[string][]byte{}, map[string]bool{}
	err = walkFields(data, func(f protoField) bool {
		if (f.number != listBundleField && f.number != listResourceField) || f.wire != 2 {
			return true
		}
		walkFields(f.bytes, func(g protoField) bool {
			switch {
			case f.number == listBundleField && g.number == entryNumber && g.wire == 0:
				top = max(top, g.varint)
			case g.number == entryPath && g.wire == 2 && (paths[string(g.bytes)] || bytes.HasPrefix(g.bytes, []byte("ui)gacha)")) || bytes.HasPrefix(g.bytes, []byte("ui)help)"))):
				templates[string(g.bytes)] = f.bytes
			case g.number == entryObjectID && g.wire == 2:
				ids[string(g.bytes)] = true
			}
			return true
		})
		return true
	})
	return templates, ids, top, err
}

const objectLetters = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"

// objectID names a built bundle by its bytes (a changed bundle is a new
// object, never a changed one), unused in the list.
func objectID(content []byte, used map[string]bool) string {
	sum := sha256.Sum256(content)
	for n := 6; ; n++ {
		id := make([]byte, n)
		for i := range id {
			id[i] = objectLetters[int(sum[i%len(sum)])%len(objectLetters)]
		}
		if !used[string(id)] {
			used[string(id)] = true
			return string(id)
		}
	}
}

// buildBanners builds every banner into dir (one folder per build, named by
// what it was built from) and returns them; nil when the game files lack the
// templates. A build already on disk is used as it is.
func buildBanners(assets, listPath, listMD5, dir string, packFile func(string) ([]byte, error), summons map[string]string) (*Banners, error) {
	specs := append(bannerSpecs(), summonSpecs(summons)...)
	specs = append(specs, mapNewsTemplate)
	for _, lang := range bannerLanguages {
		specs = append(specs, newsCardTemplate(lang))
	}
	quests, err := questBannerSpecs(packFile)
	if err != nil {
		return nil, err
	}
	specs = append(specs, quests...)
	homes, err := homeBannerSpecs(packFile)
	if err != nil {
		return nil, err
	}
	specs = append(specs, homes...)
	specs = append(specs, japaneseSummonArt()...)
	launch, err := launchSummonArt()
	if err != nil {
		return nil, err
	}
	specs = append(specs, launch...)
	specs = append(specs, stepPanelSpecs()...)
	images := map[string][]byte{}
	key := sha256.New()
	key.Write([]byte(bannerVersion + ":" + listMD5))
	for _, s := range specs {
		if s.HomeSource != "" {
			key.Write([]byte(":" + s.Path + ":" + s.HomeSource))
			continue
		}
		if s.QuestPNG != nil {
			sum := sha256.Sum256(s.QuestPNG)
			key.Write([]byte(":" + s.Path + ":" + hex.EncodeToString(sum[:])))
			continue
		}
		if s.WebP != "" {
			// The pack names the images by content. Read one at a time on a cache miss.
			key.Write([]byte(":" + s.Path + ":" + s.WebP))
			continue
		}
		if packFile == nil {
			continue
		}
		for _, name := range s.PackImages {
			b, err := packFile(name)
			if err == nil {
				images[s.Path] = b
				sum := sha256.Sum256(b)
				key.Write([]byte(":" + s.Path + ":" + hex.EncodeToString(sum[:])))
				break
			}
			if !errors.Is(err, os.ErrNotExist) {
				log.Printf("[Banners] %s: %v (the banner keeps its own image)", name, err)
				break
			}
		}
	}
	id := hex.EncodeToString(key.Sum(nil))[:16]
	folder := filepath.Join(dir, id)
	if data, err := os.ReadFile(filepath.Join(folder, "banners.json")); err == nil {
		var b Banners
		if json.Unmarshal(data, &b) == nil && b.ID == id {
			return &b, nil
		}
	}
	want := map[string]bool{mapNewsPath: true}
	for _, s := range specs {
		want[s.Template] = true
		if s.HomeSource != "" {
			want[s.HomeSource] = true
		}
		if s.MissingOnly || s.QuestPNG != nil || strings.HasPrefix(s.Path, "ui)gacha)") {
			want[s.Path] = true
		}
		if s.WebP != "" {
			want[s.Path], want["tag.txt"] = true, true
		}
		if strings.Contains(s.Path, ")appeal)") {
			want["tag.txt"] = true // the game finds panels by tag
		}
	}
	list, err := os.ReadFile(listPath)
	if err != nil {
		return nil, err
	}
	templates, used, top, err := listTemplates(list, want)
	if err != nil {
		return nil, err
	}
	if len(templates) == 0 {
		return nil, nil
	}
	os.RemoveAll(dir)
	b := &Banners{ID: id, Entries: map[string]Entry{}, Rewards: map[string]Entry{}}
	added := make(map[string]bool)
	for _, s := range specs {
		// Prefer a successful notice translation to a later cross-language
		// fallback. A missing pack member still leaves the fallback available.
		if added[s.Path] || s.HomeSource != "" && templates[s.HomeSource] == nil {
			continue
		}
		// Reward panels need their original bundle. Missing-art fallbacks
		// must never replace existing localized files in either direction.
		summonFallback := len(s.Items) == 0 && strings.HasPrefix(s.Path, "ui)gacha)")
		fallback := s.MissingOnly || s.QuestPNG != nil || s.Path == mapNewsPath || summonFallback
		if (fallback && templates[s.Path] != nil) || s.WebP != "" && (templates[s.Path] != nil || packFile == nil) {
			continue // never shadow installed artwork
		}
		template, ok := templates[s.Template]
		if !ok && (fallback || len(s.Items) > 0) {
			continue
		}
		if !ok {
			log.Printf("[Banners] %s: no %s in the game files", s.Path, s.Template)
			continue
		}
		raw, err := os.ReadFile(bannerBundlePath(assets, s.Template))
		if err != nil {
			log.Printf("[Banners] %s: %v", s.Path, err)
			continue
		}
		pixels := images[s.Path]
		if s.Path == mapNewsPath {
			pixels = mapNewsPixels()
		}
		if s.New == "prm099" {
			pixels = newsCardPixels()
		}
		if s.WebP != "" {
			pixels, err = packFile("img/" + s.WebP + ".webp")
			if err != nil || fmt.Sprintf("%x", sha256.Sum256(pixels)) != s.WebP {
				log.Printf("[Banners] %s: missing or mismatched notice image", s.Path)
				continue
			}
		}
		if s.NeedsImage && pixels == nil {
			continue
		}
		if s.FromBundle != "" {
			if pixels, err = bannerPixels(assets, s.FromBundle); err != nil {
				log.Printf("[Banners] %s: %v (it keeps %s's image)", s.Path, err, s.Template)
				pixels = nil
			}
		}
		var original Entry
		if len(s.Items) > 0 {
			original, ok = parseEntry(template)
			if !ok || original.Size != uint64(len(raw)) || original.MD5 != fmt.Sprintf("%x", md5.Sum(raw)) {
				continue
			}
		}
		out, crc, err := buildBannerIn(assets, raw, s, pixels)
		if err != nil {
			log.Printf("[Banners] %s: %v", s.Path, err)
			continue
		}
		sum := md5.Sum(out)
		object := original.ObjectID
		if object == "" {
			object = objectID(out, used)
		}
		e := Entry{ObjectID: object, Path: s.Path, Size: uint64(len(out)), CRC: crc, MD5: hex.EncodeToString(sum[:])}
		if err := writeFileAtomic(filepath.Join(folder, e.ObjectID+".assetbundle"), out, 0644); err != nil {
			return nil, err
		}
		if len(s.Items) > 0 {
			b.Rewards[e.ObjectID] = e
			continue
		}
		top++
		b.Entries[e.ObjectID] = e
		b.Added = append(b.Added, newEntry(template, e, top))
		added[s.Path] = true
	}
	if template := templates["tag.txt"]; template != nil {
		if b.Tags, err = buildSummonTags(assets, folder, template, templates, b.Entries, used); err != nil {
			log.Printf("[Banners] summon panel tags: %v", err)
		}
	}
	if len(b.Entries) == 0 && len(b.Rewards) == 0 && b.Tags == nil {
		return nil, nil
	}
	data, err := json.Marshal(b)
	if err != nil {
		return nil, err
	}
	if err := writeFileAtomic(filepath.Join(folder, "banners.json"), data, 0644); err != nil {
		return nil, err
	}
	names := make([]string, 0, len(b.Entries))
	for _, e := range b.Entries {
		if !strings.HasPrefix(e.Path, "ui)gacha)") {
			names = append(names, e.Path)
		}
	}
	sort.Strings(names)
	if n := len(b.Entries) - len(names); n > 0 {
		names = append(names, fmt.Sprintf("%d summon images", n))
	}
	log.Printf("[Banners] built %d: %s, %d step reward panels", len(b.Entries), strings.Join(names, ", "), len(b.Rewards))
	return b, nil
}
