package service

import (
	"archive/zip"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestDesktopNoticePackPaths(t *testing.T) {
	for _, tc := range []struct{ name, prefix string }{
		{"standalone", ""},
		{"inside archive", "assets!/notices/"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			root := filepath.Join(t.TempDir(), "Games!", "NieR!")
			dir := filepath.Join(root, "notices")
			if err := os.MkdirAll(dir, 0755); err != nil {
				t.Fatal(err)
			}
			archive := filepath.Join(dir, "notices.zip")
			if tc.prefix != "" {
				archive = filepath.Join(root, "base!game.apk")
				source := archive + "\r\n" + tc.prefix + "\r\n"
				if err := os.WriteFile(filepath.Join(dir, "source.txt"), []byte(source), 0644); err != nil {
					t.Fatal(err)
				}
			}
			f, err := os.Create(archive)
			if err != nil {
				t.Fatal(err)
			}
			defer f.Close()
			z := zip.NewWriter(f)
			index, err := z.Create(tc.prefix + "notices.json")
			if err != nil {
				t.Fatal(err)
			}
			if _, err := index.Write([]byte(`{"notices":[{"id":1,"title":"Archive path test","publish":1,"type":3}]}`)); err != nil {
				t.Fatal(err)
			}
			if err := z.Close(); err != nil {
				t.Fatal(err)
			}
			if err := f.Close(); err != nil {
				t.Fatal(err)
			}
			n := NewNotices(NoticePackPath(root), func() int64 { return 5000 })
			defer func() {
				if n.zip != nil {
					n.zip.Close()
				}
			}()
			code, page, _ := getNotice(t, n, "/en/information/")
			if code != 200 || !strings.Contains(page, "Archive path test") {
				t.Fatalf("notice missing from list, status %d", code)
			}
			if err := os.Rename(archive, archive+".previous"); err != nil {
				t.Fatalf("could not move an open pack during replacement: %v", err)
			}
			body, err := n.PackFile("notices.json")
			if err != nil || !strings.Contains(string(body), "Archive path test") {
				t.Fatalf("open menu lost its archive: %v", err)
			}
		})
	}
}
