package translation

import (
	"bytes"
	"crypto/md5"
	"errors"
	"fmt"
	"image"
	"maps"
	"os"
	"path/filepath"
	"slices"
	"strings"

	"golang.org/x/image/webp"
)

// Global's optional JP-only summons have no English or Korean bundles.
// The English notices supply the pixels for both. Keep the original Unity
// container and sprite geometry by using a same-length name for each part.
func summonSpecs(images map[string]string) []bannerSpec {
	var specs []bannerSpec
	for _, name := range slices.Sorted(maps.Keys(images)) {
		asset, part, _ := strings.Cut(name, ")")
		// Progenitor Sister has full illustration art but no summon portrait.
		// Reuse the other Zero costume's sprite geometry for the missing slot.
		if name == "bunker_all)ch031001_gacha" {
			specs = append(specs, bannerSpec{
				Path: "ui)costume)ch031001)ch031001_gacha", Template: "ui)costume)ch031002)ch031002_gacha",
				Old: "ch031002", New: "ch031001", WebP: images[name],
			})
			continue
		}
		donor := "limited_43"
		switch {
		case strings.HasPrefix(asset, "step_up_"):
			donor = "step_up_501001" // overview and all five numbered panels
		case len(asset) == len("limited_100"):
			donor = "limited_100"
		}
		template := "ui)gacha)en)" + donor + ")" + part
		languages := []string{"en", "ko"}
		switch asset {
		case "bunker_all", "limited_30", "limited_70", "limited_160", "limited_69", "limited_81", "limited_101", "limited_102",
			"limited_103", "limited_104", "limited_105", "step_up_518001",
			"limited_54", "limited_131", "step_up_508001", "step_up_520001", "step_up_521001":
			// These entries lack the original Japanese bundles.
			languages = append(languages, "ja")
		}
		for _, lang := range languages {
			path := "ui)gacha)" + lang + ")" + name
			specs = append(specs, bannerSpec{
				Path: path, Template: template, Old: template, New: path, WebP: images[name],
				Also: [][2]string{{strings.ReplaceAll(template, ")", "/"), strings.ReplaceAll(path, ")", "/")}},
			})
		}
	}
	return specs
}

// The notice images are lossless WebPs. Store bottom-first RGBA32 in
// the existing .resS stream and give each sprite its own render key.
func summonPixels(assets, path string, serialized, data []byte, guid [16]byte) ([]byte, error) {
	config, err := webp.DecodeConfig(bytes.NewReader(data))
	if err != nil || config.Width > 700 || config.Height > 512 {
		return nil, errors.New("invalid summon WebP")
	}
	img, err := webp.Decode(bytes.NewReader(data))
	if err != nil {
		return nil, err
	}
	rgba, ok := img.(*image.NRGBA)
	if !ok {
		return nil, errors.New("expected lossless summon artwork")
	}
	if items := noticeStepItems(path); len(items) > 0 {
		// Preserve the original if the art is occupied or icons are unavailable.
		if panel, err := addStepIcons(assets, rgba, items); err == nil {
			rgba = panel
		}
	}
	return summonTexture(serialized, rgba, guid)
}

// Global uses translated copies of these JP campaigns from the notice pack.
func noticeStepItems(path string) []int {
	_, part, ok := strings.Cut(path, ")step_up_")
	if !ok {
		return nil
	}
	var asset, step int
	if n, _ := fmt.Sscanf(part, "%d)appeal)%d", &asset, &step); n != 2 || (asset != 500001 && asset != 504001) {
		return nil
	}
	return stepPanels[asset][step]
}

func summonTexture(serialized []byte, rgba *image.NRGBA, guid [16]byte) ([]byte, error) {
	config := image.Config{Width: rgba.Bounds().Dx(), Height: rgba.Bounds().Dy()}
	objects, order, err := readObjects(serialized)
	if err != nil {
		return nil, err
	}
	size := uint32(4 * config.Width * config.Height)
	var texture, sprite bool
	for _, obj := range objects {
		if obj.classID != 28 && obj.classID != 213 {
			continue
		}
		walk, err := walkObject(obj, order)
		if err != nil {
			return nil, err
		}
		field := func(i, n int) []byte {
			at, ok := walk.at[i]
			if !ok || at+n > len(obj.body) || obj.tree[i].size < n {
				return nil
			}
			return obj.body[at : at+n]
		}
		if obj.classID == 213 { // Sprite
			key := field(named(obj.tree, "m_RenderDataKey"), 16)
			if key == nil || sprite {
				return nil, errors.New("expected one summon sprite with a render key")
			}
			copy(key, guid[:])
			sprite = true
			continue
		}
		// Texture2D. The name of the stream size is in Unity's shared
		// string table, so address it as the second field of StreamingInfo.
		value := func(name string) []byte { return field(named(obj.tree, name), 4) }
		width, height, mip := value("m_Width"), value("m_Height"), value("m_MipCount")
		stream := named(obj.tree, "m_StreamData")
		offset, length := field(child(obj.tree, stream, 0), 4), field(child(obj.tree, stream, 1), 4)
		format, total := value("m_TextureFormat"), value("m_CompleteImageSize")
		if texture || width == nil || height == nil || mip == nil || offset == nil ||
			length == nil || format == nil || total == nil || order.Uint32(offset) != 0 ||
			order.Uint32(mip) != 1 || int(order.Uint32(width)) != config.Width || int(order.Uint32(height)) != config.Height {
			return nil, errors.New("summon image does not match its texture")
		}
		order.PutUint32(format, 4) // TextureFormat.RGBA32
		order.PutUint32(total, size)
		order.PutUint32(length, size)
		texture = true
	}
	if !sprite || !texture {
		return nil, errors.New("missing summon sprite or texture")
	}
	pixels := make([]byte, size)
	row := config.Width * 4
	for y := range config.Height {
		copy(pixels[(config.Height-1-y)*row:], rgba.Pix[y*rgba.Stride:y*rgba.Stride+row])
	}
	return pixels, nil
}

// The game discovers appeal panels by tag, even when their bundles are
// already listed. Serve an augmented copy, keeping every original row.
func buildSummonTags(assets, folder string, template []byte, entries map[string]Entry, used map[string]bool) (*Entry, error) {
	panels := map[string][]string{}
	for _, e := range entries {
		if prefix, _, ok := strings.Cut(e.Path, ")appeal)"); ok && strings.HasPrefix(prefix, "ui)gacha)") {
			tag := strings.ReplaceAll(prefix, ")", "/") + "/appeal"
			panels[tag] = append(panels[tag], e.Path)
		}
	}
	if len(panels) == 0 {
		return nil, nil
	}
	data, err := os.ReadFile(filepath.Join(assets, "resources", "tag.txt"))
	if err != nil {
		return nil, err
	}
	e, ok := parseEntry(template)
	if !ok || uint64(len(data)) != e.Size || fmt.Sprintf("%x", md5.Sum(data)) != e.MD5 {
		return nil, errors.New("tag.txt differs from list.bin")
	}
	for line := range bytes.Lines(data) {
		tag, _, _ := bytes.Cut(line, []byte(","))
		delete(panels, string(tag))
	}
	if len(panels) == 0 {
		return nil, nil
	}
	if !bytes.HasSuffix(data, []byte("\n")) {
		data = append(data, '\n')
	}
	for _, tag := range slices.Sorted(maps.Keys(panels)) {
		slices.Sort(panels[tag])
		data = append(data, tag+","+strings.Join(panels[tag], ",")+"\n"...)
	}
	if err := writeFileAtomic(filepath.Join(folder, "tag.txt"), data, 0644); err != nil {
		return nil, err
	}
	e.ObjectID, e.Size, e.MD5 = objectID(data, used), uint64(len(data)), fmt.Sprintf("%x", md5.Sum(data))
	return &e, nil
}
