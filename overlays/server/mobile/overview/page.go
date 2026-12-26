package overview

import (
	"crypto/sha256"
	_ "embed"
	"encoding/base64"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"time"

	"lunar-tear/server/internal/bunkertext"
	"lunar-tear/server/mobile/unityasset"
)

// One document, one set of destinations. The host owns all mutations and
// presents its existing native dialogs. This page has no network access.
//
//go:embed home.html
var markup string

//go:embed home.css
var homeStyle string

// scripts/prepare.py stages the same files used by Pod Programs and Archive.
// Separate weights keep older WebKit builds from picking the lightest variable font.
//
//go:embed fonts/SourceCodePro-Regular.ttf.woff2
var regular []byte

//go:embed fonts/SourceCodePro-Medium.ttf.woff2
var medium []byte

//go:embed fonts/SourceCodePro-Semibold.ttf.woff2
var semibold []byte

//go:embed fonts/SourceCodePro-OFL.txt
var fontLicense string

func fontFace(weight string, data []byte) string {
	return "@font-face{font-family:'Source Code Pro';font-weight:" + weight +
		";font-display:swap;src:url(data:font/woff2;base64," +
		base64.StdEncoding.EncodeToString(data) + ") format('woff2')}\n"
}

// FontFaces is the pages' type (Source Code Pro, with its licence) as style
// rules that carry the fonts themselves, for a page served without files.
func FontFaces() string {
	return "/*" + fontLicense + "*/\n" + fontFace("400", regular) + fontFace("500", medium) + fontFace("600", semibold)
}

var style = "/*" + fontLicense + "*/\n" +
	fontFace("400", regular) + fontFace("500", medium) + fontFace("600", semibold) + homeStyle

//go:embed home.js
var script string

func digest(s string) string {
	// The HTML parser converts CRLF to LF before a CSP hash is checked.
	sum := sha256.Sum256([]byte(strings.ReplaceAll(s, "\r\n", "\n")))
	return "'sha256-" + base64.StdEncoding.EncodeToString(sum[:]) + "'"
}

var shell = strings.NewReplacer("__STYLE_HASH__", digest(style), "__SCRIPT_HASH__", digest(script),
	"__STYLE__", style, "__SCRIPT__", script).Replace(markup)

type pageData struct {
	Language string
	Text     map[string]string
	Player   profile
}

func document(p profile, t *bunkertext.Texts) (string, error) {
	labels := map[string]string{
		"player": "common.player", "system": "launcher.main.system", "options": "launcher.main.options",
		"display": "pods.home.display", "deploy": "launcher.main.deploy", "return": "launcher.ios.main.back_to_game",
		"programs": "launcher.main.pod_programs", "archive": "launcher.main.archive", "files": "launcher.main.game_files",
		"server": "launcher.main.lunar_tear", "save": "launcher.main.save", "filesHelp": "launcher.main.game_files_info",
		"saveHelp": "launcher.main.save_info", "more": "common.more_information", "close": "common.close",
		"change": "launcher.main.change", "open": "launcher.main.open", "device": "launcher.server.this_device",
		"users": "pods.home.users", "items": "pods.home.items", "gems": "pods.items.tab_gems", "stamina": "pods.gift.group.stamina", "free": "pods.player.free_gems", "paid": "pods.player.paid_gems",
		"story": "pods.home.story_jump", "content": "pods.menu.content", "decks": "pods.home.decks",
		"missions": "pods.home.missions", "collection": "pods.gift.card.collection",
		"costumes": "pods.home.costumes", "weapons": "pods.home.weapons",
		"backups": "launcher.overview.backups", "daily": "launcher.overview.daily",
		"every": "launcher.overview.every", "custom": "launcher.overview.custom",
		"manage": "launcher.overview.manage", "storyOnly": "launcher.overview.story_only",
		"following": "launcher.overview.following", "setup": "launcher.overview.setup",
		"gold": "launcher.overview.gold", "progress": "launcher.overview.progress", "choices": "launcher.overview.choices",
		"chooseFiles": "launcher.main.choose_files_hint", "guest": "launcher.overview.guest",
		"start": "launcher.overview.start", "choose": "launcher.main.choose", "deckHint": "launcher.overview.deck_hint",
		"modify": "launcher.overview.modify", "motion": "launcher.overview.motion",
		"resume": "launcher.overview.resume", "theme": "launcher.overview.theme", "update": "launcher.main.update",
	}
	for key, id := range labels {
		labels[key] = t.T(id, nil)
	}
	number := func(n int) string { return t.Number(int64(n)) }
	pattern := func(key string, n int) string { return t.T(key, map[string]string{"n": number(n)}) }
	labels["level"] = pattern("launcher.overview.level", int(p.Level))
	labels["chapter"] = pattern("launcher.overview.chapter", p.Story.Number)
	labels["quests"] = t.T("launcher.overview.quests", map[string]string{"done": number(p.Story.Progress.Done), "total": number(p.Story.Progress.Total)})
	labels["loop"] = t.T("launcher.overview.loop", map[string]string{"loop": number(p.Content.Loop), "week": number(p.Content.Week)})
	labels["counts"] = t.T("launcher.overview.counts", map[string]string{"summons": number(p.Content.Summons), "events": number(p.Content.Items.Total - p.Content.Summons)})
	labels["openCount"] = t.T("pods.patcher.open_count", map[string]string{"n": number(p.Content.Items.Done), "total": number(p.Content.Items.Total)})
	labels["remaining"] = pattern("launcher.overview.remaining", p.Daily.Total-p.Daily.Done)
	labels["power"] = pattern("launcher.overview.power", p.Team.Power)
	team := "launcher.overview.quest_deck"
	if p.Team.Arena {
		team = "pods.decks.arena_deck"
	}
	labels["team"] = pattern(team, p.Team.Slot)
	// json.Marshal escapes <, > and &. Even user-supplied names and language
	// packs can never close the inert data element or supply executable HTML.
	raw, err := json.Marshal(pageData{t.Language(), labels, p})
	if err != nil {
		return "", err
	}
	return strings.Replace(shell, "__MODEL__", string(raw), 1), nil
}

// Snapshot ends its read transaction before returning. The caller may release
// its lifecycle lock before looking up artwork and preparing the document.
type Snapshot struct {
	player profile
	saved  inventory
}

// Guest does not open a database or infer an owner from any other session.
func Guest() *Snapshot { return &Snapshot{player: profile{Guest: true}} }

func Read(data string) (*Snapshot, error) {
	p, saved, err := readSave(filepath.Join(data, "game.db"), false)
	if err != nil {
		return nil, err
	}
	return &Snapshot{p, saved}, nil
}

// ReadCopy reads the player from a copy of one player's save that came from
// another server (a Lunar Tear server): it holds that player and no sign-in.
func ReadCopy(dir string) (*Snapshot, error) {
	p, saved, err := readSave(filepath.Join(dir, "game.db"), true)
	if err != nil {
		return nil, err
	}
	return &Snapshot{p, saved}, nil
}

// Render runs off the UI thread on entry, not on each server status tick.
func (s *Snapshot) Render(data, assets, tools string) (html string, err error) {
	defer func() {
		if recover() != nil {
			html, err = "", errors.New("could not render launcher")
		}
	}()
	p, saved := s.player, s.saved
	texts := bunkertext.ForLauncher(filepath.Join(assets, "translation", "active.json"))
	bundles := bundleRoot(assets)
	cat := installed(assets, bundles)
	var now int64
	p.Content, now = cat.schedule(data, assets, tools, time.Now().UnixMilli(), texts)
	p.Stamina = cat.stamina(saved.status, p.Level, now)
	p.Story = cat.chapter(saved, texts)
	p.Daily = cat.daily(saved, now)
	art := cat.collection(&p, saved)
	p.Art = images(bundles, &p, saved, art)
	return document(p, texts)
}

var bundleName = regexp.MustCompile("^[A-Za-z0-9_-]{1,100}$")

func bundleRoot(assets string) string {
	rev := filepath.Join(assets, "assets", "revisions", "0")
	for _, platform := range []string{"android", "ios"} {
		path := filepath.Join(rev, platform, "assetbundle", "ui")
		if stat, err := os.Stat(path); err == nil && stat.IsDir() {
			return filepath.Dir(path)
		}
	}
	return filepath.Join(rev, "assetbundle")
}

func images(bundles string, p *profile, saved inventory, art illustrations) artwork {
	root := filepath.Join(bundles, "ui")
	encoded := func(tex unityasset.Texture, size int) string {
		png, err := tex.Shrink(size).PNG()
		if err != nil {
			return ""
		}
		return "data:image/png;base64," + base64.StdEncoding.EncodeToString(png)
	}
	read := func(path string, size int) string {
		if path == "" {
			return ""
		}
		tex, err := unityasset.LargestTexture(filepath.Join(root, path+".assetbundle"))
		if err != nil {
			return ""
		}
		if strings.HasSuffix(path, "/mom_banner") {
			tex = homeBanner(tex)
		}
		return encoded(tex.Trim(), size)
	}
	actor := func(kind, key, suffix string, size int) string {
		if !bundleName.MatchString(key) {
			return ""
		}
		return read(kind+"/"+key+"/"+key+"_"+suffix, size)
	}
	portrait := func(key, report string) (string, string) {
		if !bundleName.MatchString(key) {
			return "", ""
		}
		base := filepath.Join(root, "costume", key, key+"_")
		full, err := unityasset.LargestTexture(base + "full.assetbundle")
		if err != nil {
			return actor("costume", key, "gacha", 600), read(report, 360)
		}
		icon, _ := unityasset.LargestTexture(base + "standard.assetbundle")
		scene := read(report, 360)
		if scene == "" {
			// Guest characters have no Reports. Use the same costume for both layers.
			scene = encoded(full.Trim(), 300)
		}
		return encoded(focusPortrait(full, icon), 900), scene
	}
	result := artwork{
		Gem:     read("gem/gem/gem_icon", 36),
		Gold:    read("consumable_item/consumable100001/consumable100001_icon", 36),
		Story:   read(p.Story.still, 560),
		Costume: actor("costume", art.costume, "standard", 72),
		Weapon:  actor("weapon", art.weapon, "standard", 80),
	}
	if result.Weapon == "" {
		result.Weapon = actor("weapon", art.weapon, "full", 80)
	}
	// These are navigation illustrations, drawn only from installed UI bundles.
	// Owned art always wins. Never put sample faces into the player's deck.
	result.Hero, result.Backdrop = portrait(art.actors[saved.favorite], art.heroReport)
	if result.Hero == "" {
		result.Hero, result.Backdrop = portrait("ch001001", "")
	}
	if result.Story == "" {
		result.Story = read("still/season1/still_main_1100101", 560)
	}
	if result.Costume == "" {
		result.Costume = actor("costume", "ch003001", "standard", 72)
	}
	if result.Weapon == "" {
		result.Weapon = actor("weapon", "wp001001", "standard", 80)
	}
	if p.Team.Slot == 0 {
		result.Deck = actor("costume", "ch006001", "gacha", 180)
	}
	banner := func(key string) string {
		if !bundleName.MatchString(key) {
			return ""
		}
		for _, language := range []string{"en", "ja", "ko"} {
			for _, name := range []string{"mom_banner", "banner"} {
				if image := read("gacha/"+language+"/"+key+"/"+name, 480); image != "" {
					return image
				}
			}
		}
		return ""
	}
	result.Banner = banner(p.Content.bannerAsset)
	for i, id := range p.Team.members {
		if id != 0 {
			result.Team[i] = actor("costume", art.actors[id], "standard", 64)
		}
	}
	return result
}

// The game's 512px home banners are packed on a dark square canvas.
// Locate the bright frame instead of removing part of its title. Other
// formats keep the original crop, including a full-bleed square picture.
func homeBanner(tex unityasset.Texture) unityasset.Texture {
	if tex.Width != 512 || tex.Height != 512 {
		return tex
	}
	x0, y0, x1, y1 := 512, 512, 0, 0
	for y := range 512 {
		for x := range 512 {
			pixel := tex.RGBA[4*(y*512+x):]
			if pixel[3] > 0 && max(pixel[0], pixel[1], pixel[2]) > 32 {
				x0, y0 = min(x0, x), min(y0, y)
				x1, y1 = max(x1, x+1), max(y1, y+1)
			}
		}
	}
	if x0 < 24 || x1 > 488 || y0 < 132 || y1 > 380 || x1-x0 < 445 || y1-y0 < 222 {
		return tex
	}
	w, h := x1-x0, y1-y0
	pixels := make([]byte, w*h*4)
	for y := range h {
		i := 4 * ((y+y0)*tex.Width + x0)
		copy(pixels[4*y*w:4*(y+1)*w], tex.RGBA[i:i+4*w])
	}
	tex.Width, tex.Height, tex.RGBA = w, h, pixels
	return tex
}
