package service

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestEventSummonTicketPricesFromDesktopCatalog(t *testing.T) {
	holder, _ := harness(t)
	oldHolder, oldArchives := bunkerHolder, archivePaths
	oldCatalog := desktopNamesDir
	bunkerHolder = holder
	t.Cleanup(func() {
		bunkerHolder, archivePaths, desktopNamesDir = oldHolder, oldArchives, oldCatalog
	})

	root := t.TempDir()
	names := filepath.Join(root, "pods", "names")
	if err := os.MkdirAll(names, 0755); err != nil {
		t.Fatal(err)
	}
	catalog := `{"records":[
		{"lookup_key":"200091","name":"Bronze ticket","name_found":true},
		{"lookup_key":"200092","name":"Silver ticket","name_found":true},
		{"lookup_key":"200093","name":"Gold ticket","name_found":true},
		{"lookup_key":"200094","name":"Unavailable","name_found":false}]}`
	if err := os.WriteFile(filepath.Join(names, "consumables.json"), []byte(catalog), 0644); err != nil {
		t.Fatal(err)
	}
	for file, data := range map[string]string{
		"materials":    `{"records":[{"lookup_key":"321101","name":"Rion & Light","name_found":true}]}`,
		"weapons":      `{"records":[{"matched_text_key":"weapon.name.wp01","name":"Sword","name_found":true}]}`,
		"companions":   `{"records":[{"matched_text_key":"companion.name.cm01","name":"Book","name_found":true}]}`,
		"gacha_titles": `{"gacha.title.chapter_1":"Chapter One"}`,
	} {
		if err := os.WriteFile(filepath.Join(names, file+".json"), []byte(data), 0644); err != nil {
			t.Fatal(err)
		}
	}
	SetArchiveRoot(filepath.Join(root, "server"))
	if page := boxPage(t, "/web/en/gacha/box?gachaId=2100000"); !strings.Contains(page, "Rion &amp; Light") {
		t.Error("missing escaped material name in Dark Memory")
	}
	page := boxPage(t, "/web/en/gacha/box?gachaId=329001&nowPlayingId=329001&tab=Rate")
	for _, name := range []string{"Bronze ticket", "Silver ticket", "Gold ticket"} {
		for _, count := range []string{"1", "10"} {
			price := ">" + count + " × " + name + "</td>"
			if !strings.Contains(page, price) {
				t.Errorf("missing ticket price %q", price)
			}
		}
	}
	text := openGameText()
	defer text.close()
	for key, want := range map[string]string{
		"weapon.name.wp01": "Sword", "companion.name.cm01": "Book", "gacha.title.chapter_1": "Chapter One",
	} {
		if got := text.text(key); got != want {
			t.Errorf("desktop name for %s = %q, want %q", key, got, want)
		}
	}
	if got := text.text("consumable_item.name.200094"); got != "" {
		t.Errorf("unresolved name %q", got)
	}
	archiveText(t, map[string]string{"consumable_item.name.200091": "Archive bronze"})
	archiveDir := filepath.Join(root, "player # 1 (100%)", "archive")
	if err := os.MkdirAll(archiveDir, 0755); err != nil {
		t.Fatal(err)
	}
	db, err := os.ReadFile(archivePaths[0])
	if err != nil {
		t.Fatal(err)
	}
	archivePaths = []string{filepath.Join(archiveDir, "archive.db")}
	if err := os.WriteFile(archivePaths[0], db, 0644); err != nil {
		t.Fatal(err)
	}
	withArchive := openGameText()
	defer withArchive.close()
	if withArchive.db == nil {
		t.Fatal("could not open the installed archive")
	}
	if got := withArchive.text("consumable_item.name.200091"); got != "Archive bronze" {
		t.Errorf("archive name %q", got)
	}
	if got := withArchive.text("consumable_item.name.200092"); got != "Silver ticket" {
		t.Errorf("missing archive entry resolved to %q", got)
	}
	if _, err := withArchive.db.Exec("UPDATE text SET value = 'changed'"); err == nil {
		t.Error("archive opened writable")
	}
}
