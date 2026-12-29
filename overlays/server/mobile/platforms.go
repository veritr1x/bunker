package mobile

import (
	"fmt"
	"io/fs"
	"log"
	"net/http"
	"os"
	"path/filepath"
	"strings"

	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/masterdata/memorydb"
	"lunar-tear/server/internal/service"
	"lunar-tear/server/internal/translation"
	"lunar-tear/server/mobile/bundleplatform"
)

// Android and iOS game files side by side, on a computer's server that both
// kinds of phone play on. The game's iOS and Android clients each load only
// their own bundles. bunker-server import keeps each platform's in
// assets/revisions/0/<platform>/, which the asset server already prefers for
// each request's platform (its User-Agent); revisions/0 itself, the layout of
// an earlier import, still serves Android. The server in a phone app has its
// own platform's files only and serves as before.

var platforms = []string{"android", "ios"}

func hasList(tree string) bool {
	s, e := os.Stat(filepath.Join(tree, "list.bin"))
	return e == nil && s.Mode().IsRegular() && s.Size() > 0
}

// TreePlatform reads the platform ("android" or "ios") of the game files in
// tree from the first of its small bundles that reads, trying at most 20;
// false when none does.
func TreePlatform(tree string) (platform string, ok bool) {
	tries := 0
	filepath.WalkDir(filepath.Join(tree, "assetbundle"), func(path string, d fs.DirEntry, err error) error {
		if err != nil || d.IsDir() || !strings.HasSuffix(path, ".assetbundle") {
			return nil
		}
		if info, e := d.Info(); e != nil || info.Size() > maxPlatformBundle {
			return nil
		}
		if tries++; tries > 20 {
			return fs.SkipAll
		}
		raw, e := os.ReadFile(path)
		if e != nil {
			return nil
		}
		if got, e := bundleplatform.Of(raw, path); e == nil && (got == bundleplatform.IOS || got == bundleplatform.Android) {
			platform, ok = map[int]string{bundleplatform.IOS: "ios", bundleplatform.Android: "android"}[got], true
			return fs.SkipAll
		}
		return nil
	})
	return platform, ok
}

// sharedPlatform is the platform of the game files in revisions/0 itself:
// Android unless its bundles say otherwise, as the server always took them.
func sharedPlatform(zero string) string {
	if p, ok := TreePlatform(zero); ok {
		return p
	}
	return "android"
}

// moveShared moves the game files in revisions/0 itself (zero) into
// zero/<platform>.
func moveShared(zero, target string) error {
	entries, e := os.ReadDir(zero)
	if e != nil {
		return e
	}
	if e = os.MkdirAll(target, 0o755); e != nil {
		return e
	}
	for _, entry := range entries {
		if name := entry.Name(); name != "android" && name != "ios" {
			if e = Rename(filepath.Join(zero, name), filepath.Join(target, name)); e != nil {
				return e
			}
		}
	}
	return nil
}

// SplitDump moves a freshly extracted dump's game files in revisions/0
// (zero) into revisions/0/<platform>, as their bundles say, and returns the
// platforms the dump holds.
func SplitDump(zero string) ([]string, error) {
	var held []string
	for _, p := range platforms {
		if hasList(filepath.Join(zero, p)) {
			held = append(held, p)
		}
	}
	if hasList(zero) {
		p := sharedPlatform(zero)
		for _, h := range held {
			if h == p {
				return nil, fmt.Errorf("That archive holds the %s game files twice, in revisions/0 and revisions/0/%s. Choose the resource dump as it comes.", p, p)
			}
		}
		if e := moveShared(zero, filepath.Join(zero, p)); e != nil {
			return nil, e
		}
		held = append(held, p)
	}
	return held, nil
}

// KeepOtherPlatforms moves the game files of the platforms an import does not
// hold from the revisions/0 it replaced (previous) into the new one (current),
// so importing iOS's dump keeps Android's and the other way round.
func KeepOtherPlatforms(previous, current string, imported []string) error {
	kept := map[string]bool{}
	for _, p := range imported {
		kept[p] = true
	}
	for _, p := range platforms {
		if kept[p] {
			continue
		}
		var e error
		switch {
		case hasList(filepath.Join(previous, p)):
			e = Rename(filepath.Join(previous, p), filepath.Join(current, p))
		case hasList(previous) && sharedPlatform(previous) == p:
			e = moveShared(previous, filepath.Join(current, p))
		default:
			continue
		}
		if e != nil {
			return fmt.Errorf("the %s game files could not be kept: %w", p, e)
		}
		log.Printf("[Import] kept the %s game files", p)
	}
	return nil
}

// platformAssets serves each request from its platform's translator, on a
// computer's server; nil on a phone, which has one (newTranslators).
type platformAssets map[string]http.Handler

func (a platformAssets) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	w.Header().Add("Vary", "User-Agent") // the same URL answers each platform differently
	p := service.RequestPlatform(r)
	if h := a[p]; h != nil {
		h.ServeHTTP(w, r)
		return
	}
	log.Printf("[Platforms] %s %s: no %s game files here; import its resource dump with bunker-server import", r.Method, r.URL.Path, p)
	http.Error(w, "This server has no game files for "+p+".", http.StatusNotFound)
}

// translators is the language pack's translator as Start uses one
// (newTranslators): on a computer's server that serves other devices
// (-listen) one for each platform, each request served from its platform's;
// on a phone, and on a computer without -listen, one for platform, as before.
type translators struct {
	each  map[string]*translation.Translator // nil for one translator
	first *translation.Translator
}

func startTranslators(assetRoot, dataRoot, platform string, setup func(*translation.Translator)) translators {
	if devicePlatform == 0 && servesOthers() {
		each, first := newTranslators(assetRoot, dataRoot, "", setup)
		media := make(map[string]*memorydb.MamaNewsMedia)
		for p, t := range each {
			media[p] = t.News
		}
		service.SetMamaNewsMedia(media)
		return translators{each, first}
	}
	_, first := newTranslators(assetRoot, dataRoot, platform, setup)
	service.SetMamaNewsMedia(map[string]*memorydb.MamaNewsMedia{"": first.News})
	return translators{nil, first}
}

func (t translators) Wrap(next http.Handler) http.Handler {
	if t.each == nil {
		return t.first.Wrap(next)
	}
	served := platformAssets{}
	for p, one := range t.each {
		served[p] = one.Wrap(next)
	}
	return served
}

// File is the first translator's: the phone's, or Android's.
func (t translators) File(objectID string) (path, md5 string, ok bool) {
	if t.first == nil {
		return "", "", false
	}
	return t.first.File(objectID)
}

// newTranslators starts the language pack's translator for each platform
// whose game files are here: on a phone its own platform's, as before; on a
// computer Android's (revisions/0/android, else revisions/0) and iOS's (kept
// apart beside Android's: translation.NewApart). The first is the phone's, or Android's.
func newTranslators(assetRoot, dataRoot, phone string, setup func(*translation.Translator)) (map[string]*translation.Translator, *translation.Translator) {
	// Both clients can use the same multilingual dump and the installed
	// master always has the same file name. Only JP has Japanese-only notices.
	rows, _ := memorydb.ReadTable[masterdata.EntityMDokanText]("m_dokan_text")
	japanese := len(rows) != 0
	for _, row := range rows {
		if row.LanguageType != 1 {
			japanese = false
			break
		}
	}
	start := func(t *translation.Translator) *translation.Translator {
		setup(t)
		if japanese {
			t.UseJapaneseText()
		}
		t.Start()
		return t
	}
	if phone != "" {
		t := start(translation.New(assetRoot, dataRoot, phone))
		return map[string]*translation.Translator{phone: t}, t
	}
	zero := filepath.Join(assetRoot, "assets", "revisions", "0")
	found := map[string]*translation.Translator{}
	if hasList(filepath.Join(zero, "android")) || hasList(zero) {
		found["android"] = start(translation.New(assetRoot, dataRoot, "android"))
	}
	if hasList(filepath.Join(zero, "ios")) {
		apart := translation.NewApart
		if found["android"] == nil { // iOS's alone: its status is where Pod Programs reads it
			apart = translation.New
		}
		found["ios"] = start(apart(assetRoot, dataRoot, "ios"))
	}
	first := found["android"]
	if first == nil {
		first = found["ios"]
	}
	return found, first
}
