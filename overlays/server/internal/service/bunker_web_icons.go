package service

import (
	"embed"
	"strings"
)

// Bunker: reward thumbnails the preserved web app lacks, in its own style.
// Consumable 2001 (Anecdote: Stars, page 1, panel 9, as the master data pays
// it) is the game's icon (ui/consumable_item/consumable201001, standard)
// framed exactly as the page framed its other consumables (scaled to 82 px at
// 14,14 on the thumbnail background, recovered from 06/1002, 2003 and 3001).
// The pack's own file wins when it has one.
//
//go:embed bunker_web_icons
var webIcons embed.FS

const webIconPrefix = "web/images/en/operations/thumbnail/"

// webIcon is Bunker's copy of the pack file name, if it has one.
func webIcon(name string) ([]byte, bool) {
	rest, ok := strings.CutPrefix(name, webIconPrefix)
	if !ok || strings.Contains(rest, "..") {
		return nil, false
	}
	b, err := webIcons.ReadFile("bunker_web_icons/" + rest)
	return b, err == nil
}
