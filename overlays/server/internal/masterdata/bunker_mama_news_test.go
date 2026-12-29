package masterdata

import (
	"os"
	"path/filepath"
	"strings"
	"testing"

	"lunar-tear/server/internal/masterdata/memorydb"
)

// Check the copy the player actually downloads. Announcements can share
// pages, and the calendar restores runs that the original master parked.
func TestScheduledMamaNewsCaptions(t *testing.T) {
	ran := false
	for _, env := range []string{"BUNKER_TEST_MASTER", "BUNKER_TEST_MASTER_JP"} {
		path := os.Getenv(env)
		if path == "" {
			continue
		}
		ran = true
		t.Run(env, func(t *testing.T) {
			source, err := os.ReadFile(path)
			if err != nil {
				t.Fatal(err)
			}
			client, err := memorydb.ClientMaster(source)
			if err != nil {
				t.Fatal(err)
			}
			file := filepath.Join(t.TempDir(), "client.bin.e")
			if err := os.WriteFile(file, client, 0600); err != nil {
				t.Fatal(err)
			}
			reader, err := memorydb.OpenReader(file)
			if err != nil {
				t.Fatal(err)
			}
			defer reader.Close()
			news, err := memorydb.ReadFrom[EntityMDokan](reader, "m_dokan")
			if err != nil {
				t.Fatal(err)
			}
			pages, err := memorydb.ReadFrom[EntityMDokanContentGroup](reader, "m_dokan_content_group")
			if err != nil {
				t.Fatal(err)
			}
			texts, err := memorydb.ReadFrom[EntityMDokanText](reader, "m_dokan_text")
			if err != nil {
				t.Fatal(err)
			}
			groups := map[int32][]EntityMDokanContentGroup{}
			for _, p := range pages {
				groups[p.DokanContentGroupId] = append(groups[p.DokanContentGroupId], p)
			}
			global := false
			captions := map[[2]int32]bool{}
			for _, c := range texts {
				global = global || c.LanguageType != 1
				captions[[2]int32{c.DokanTextId, c.LanguageType}] = strings.TrimSpace(c.Text) != ""
			}
			languages := []int32{1} // Japanese
			if global {
				languages = []int32{2, 3} // English and Korean
			}
			announcements, checked := 0, 0
			for _, n := range news {
				if n.StartDatetime >= parkedBannerStart || n.StartDatetime >= n.EndDatetime {
					continue
				}
				announcements++
				group := groups[n.DokanContentGroupId]
				if len(group) == 0 {
					t.Errorf("announcement %d has no pages in group %d", n.DokanId, n.DokanContentGroupId)
				}
				for _, p := range group {
					for _, lang := range languages {
						if !captions[[2]int32{p.DokanTextId, lang}] {
							t.Errorf("announcement %d page %d lacks caption %d in language %d", n.DokanId, p.ContentIndex, p.DokanTextId, lang)
						}
					}
					checked++
				}
			}
			if checked == 0 {
				t.Fatal("no scheduled announcement pages checked")
			}
			t.Logf("%d announcements, %d pages, languages %v", announcements, checked, languages)
		})
	}
	if !ran {
		t.Skip("set BUNKER_TEST_MASTER or BUNKER_TEST_MASTER_JP to test game data")
	}
}
