package service

import (
	"archive/zip"
	"bytes"
	"encoding/binary"
	"io"
	"io/fs"
	"os"
	"path/filepath"
	"strings"
	"sync"
)

// The game's menu lettering, for a page that stands beside its buttons. The
// font is read from the player's own copy of the game, never shipped: from the
// APK on a phone, or from the game's files beside the save on a computer.
// Without them (iOS, a server of its own) pages keep the system's font.

const menuFont = "FOT-RodinPro-DB" // the Font's m_Name (android/tools/game_fonts.py)

var gameFont struct {
	sync.Mutex
	folder string // the game's bin/Data
	apk    string // or the APK with it
	tried  bool
	data   []byte
}

// SetGameFont says where the game's own files are: beside the save folder, or
// in the APK that notices/source.txt names (FilesStore.noticeSource).
func SetGameFont(dataRoot, assetRoot string) {
	gameFont.Lock()
	defer gameFont.Unlock()
	gameFont.folder = filepath.Join(filepath.Dir(dataRoot), "apk-assets", "bin", "Data")
	source, _ := os.ReadFile(filepath.Join(assetRoot, "notices", "source.txt"))
	apk, _, _ := strings.Cut(string(source), "\n")
	gameFont.apk = strings.TrimSpace(apk)
	gameFont.tried, gameFont.data = false, nil
}

func gameMenuFont() []byte {
	gameFont.Lock()
	defer gameFont.Unlock()
	if gameFont.tried {
		return gameFont.data
	}
	gameFont.tried = true
	if entries, err := os.ReadDir(gameFont.folder); err == nil {
		files := os.DirFS(gameFont.folder)
		for _, e := range entries {
			if info, err := e.Info(); err == nil && info.Mode().IsRegular() && fontSized(info.Size()) {
				if gameFont.data = fontIn(files, e.Name(), info.Size()); gameFont.data != nil {
					return gameFont.data
				}
			}
		}
	}
	if !strings.HasSuffix(gameFont.apk, ".apk") {
		return nil
	}
	r, err := zip.OpenReader(gameFont.apk)
	if err != nil {
		return nil
	}
	defer r.Close()
	for _, f := range r.File {
		if strings.HasPrefix(f.Name, "assets/bin/Data/") && fontSized(int64(f.UncompressedSize64)) {
			if gameFont.data = fontIn(r, f.Name, int64(f.UncompressedSize64)); gameFont.data != nil {
				break
			}
		}
	}
	return gameFont.data
}

// A Japanese font is some megabytes; most of the game's thousands of files are small.
func fontSized(n int64) bool { return n > 1<<20 && n < 32<<20 }

// fontIn is the menu font's file inside a Unity serialized file: the Font's
// name near its start, then m_FontData, a length and an OpenType or TrueType file.
func fontIn(files fs.FS, name string, size int64) []byte {
	f, err := files.Open(name)
	if err != nil {
		return nil
	}
	defer f.Close()
	head := make([]byte, 16<<10)
	if _, err := io.ReadFull(f, head); err != nil {
		return nil
	}
	want := append([]byte{byte(len(menuFont)), 0, 0, 0}, menuFont...)
	at := bytes.Index(head, want)
	if at < 0 {
		return nil
	}
	for at = (at + len(want) + 3) &^ 3; at+8 <= len(head); at += 4 {
		n := int64(binary.LittleEndian.Uint32(head[at:]))
		tag := string(head[at+4 : at+8])
		if (tag == "OTTO" || tag == "\x00\x01\x00\x00") && n > 1<<20 && int64(at)+4+n <= size {
			data := make([]byte, n)
			got := copy(data, head[at+4:])
			if _, err := io.ReadFull(f, data[got:]); err != nil {
				return nil
			}
			return data
		}
	}
	return nil
}
