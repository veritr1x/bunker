package translation

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strconv"
	"strings"

	"lunar-tear/server/internal/masterdata/memorydb"
)

const jpNewsPrefix = "ui)mom_promotion)ja)banner)prm"
const noticeCard = 99 // unused by both editions

func newsCardTemplate(lang string) bannerSpec {
	prefix := "ui)mom_promotion)" + lang + ")banner)prm"
	return bannerSpec{
		Path: prefix + "099", Template: prefix + "315",
		Old: "prm315", New: "prm099", MissingOnly: true,
	}
}

// A sealed letter on the same grid as the Map slide. No text is baked
// into the picture. The game's own caption remains below the picture.
func newsCardPixels() []byte {
	const paper, fold, gold, ink = 0xeee5c8, 0xc8b995, 0xc4a667, 0x242523
	abs := func(v int) int { return max(v, -v) }
	return newsPixels(func(x, y int) int {
		dx, dy := abs(x-60), y-30
		r := dx*dx + dy*dy
		switch {
		case r <= 9:
			return 0xa44b37
		case r <= 16:
			return gold
		case dx <= 21 && abs(dy) <= 13:
			if abs(dy*3+dx*2) < 4 || (dy > 0 && abs(dy*3-dx*2) < 3) {
				return 0x96835d
			}
			if abs(dy)*3 < dx*2 {
				return fold
			}
			return paper
		case dx <= 22 && abs(dy) <= 14:
			return gold
		case abs(dx-38)+abs(dy) <= 2 || (dy == 0 && dx >= 29 && dx <= 51):
			return gold
		case (dx == 56 && abs(dy) <= 26) || (abs(dy) == 26 && dx <= 56):
			return gold
		case abs(dx-51)+abs(abs(dy)-21) == 2:
			return gold
		}
		return ink
	})
}

// English and Korean share one downloaded master. A localized item must
// resolve for both, even if the player changes language after the download.
const (
	newsEnglish = 1 << iota
	newsKorean
	newsJapanese
)

func fileAvailable(path string, e Entry) bool {
	st, err := os.Stat(path)
	return err == nil && st.Mode().IsRegular() && st.Size() > 0 && uint64(st.Size()) == e.Size
}

// The dump stores identical movie files once. Honor the same revision-zero
// redirects as the asset server, without counting an unrelated translation
// or the Japanese original as a missing localized movie.
func movieRedirects(root string) map[string]string {
	raw, err := os.ReadFile(filepath.Join(root, "info.json"))
	if err != nil {
		return nil
	}
	var redirects []struct {
		From     string `json:"from-name"`
		To       string `json:"to-name"`
		Revision int    `json:"to-revision"`
	}
	if json.Unmarshal(raw, &redirects) != nil {
		return nil
	}
	files := map[string]string{}
	for _, r := range redirects {
		if r.Revision == 0 && strings.HasPrefix(r.To, "mv_prm") && filepath.Base(r.To) == r.To {
			files[r.From] = r.To
		}
	}
	return files
}

// Take one snapshot per server start, including the generated slides.
func (t *Translator) newsMedia(entries []Entry) *memorydb.MamaNewsMedia {
	m := &memorydb.MamaNewsMedia{Images: map[int]bool{}, Movies: map[int]bool{}}
	required := newsEnglish | newsKorean
	if t.japanese {
		required = newsJapanese
	}
	images := map[int]int{}
	card := 0
	image := func(e Entry, generated bool) {
		lang := 0
		var suffix string
		switch {
		case strings.HasPrefix(e.Path, jpNewsPrefix):
			lang, suffix = newsJapanese, strings.TrimPrefix(e.Path, jpNewsPrefix)
		case strings.HasPrefix(e.Path, "ui)mom_promotion)en)banner)prm"):
			lang, suffix = newsEnglish, strings.TrimPrefix(e.Path, "ui)mom_promotion)en)banner)prm")
		case strings.HasPrefix(e.Path, "ui)mom_promotion)ko)banner)prm"):
			lang, suffix = newsKorean, strings.TrimPrefix(e.Path, "ui)mom_promotion)ko)banner)prm")
		}
		if lang&required == 0 {
			return
		}
		id, err := strconv.Atoi(suffix)
		if err != nil || id <= 0 || fmt.Sprintf("%03d", id) != suffix {
			return
		}
		path := bannerBundlePath(t.assetsRevision, e.Path)
		if generated {
			path = filepath.Join(t.bannersDir, t.banners.ID, e.ObjectID+".assetbundle")
		}
		if fileAvailable(path, e) {
			images[id] |= lang
			if generated && id == noticeCard {
				card |= lang
			}
		}
	}
	redirects := movieRedirects(t.assetsRevision)
	localized, movies := map[int]bool{}, map[int]int{}
	for _, e := range entries {
		if !strings.HasPrefix(e.Path, "mv_prm") {
			image(e, false)
			continue
		}
		name, ok := strings.CutSuffix(e.Path, ".mp4")
		number, lang, _ := strings.Cut(strings.TrimPrefix(name, "mv_prm"), "_")
		id, err := strconv.Atoi(number)
		if !ok || err != nil || id <= 0 || filepath.Base(e.Path) != e.Path {
			continue
		}
		if lang == "en" || lang == "ko" {
			localized[id] = true
		}
		file := func(name string) bool {
			return name != "" && fileAvailable(filepath.Join(t.assetsRevision, "resources", name), e)
		}
		if !file(e.Path) && !file(redirects[e.Path]) {
			continue
		}
		switch lang {
		case "":
			movies[id] |= newsJapanese
		case "en":
			movies[id] |= newsEnglish
		case "ko":
			movies[id] |= newsKorean
		}
	}
	for id, available := range movies {
		// Some movies only have a single shared file. JP also uses clips
		// with localized names when no unsuffixed copy was shipped.
		if t.japanese || !localized[id] || available&required == required {
			m.Movies[id] = true
		}
	}
	if t.banners != nil {
		for _, e := range t.banners.Entries {
			image(e, true)
		}
	}
	for id, available := range images {
		if available == required {
			m.Images[id] = true
		}
	}
	if card == required {
		m.Card = noticeCard
	}
	return m
}
