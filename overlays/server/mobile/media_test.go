package mobile

import (
	"bytes"
	"encoding/binary"
	"encoding/json"
	"image/png"
	"os"
	"path/filepath"
	"testing"
)

// A set's textures are halved for the usual view and kept whole in a folder named "full".
func TestModelKeepsFullSizeStages(t *testing.T) {
	dump := os.Getenv("ARCHIVE_DUMP")
	if dump == "" {
		t.Skip("set ARCHIVE_DUMP to an extracted revisions/0")
	}
	folder := filepath.Join(dump, "assetbundle/3d/background/unique/bg007001")
	for name, want := range map[string]int{"usual": 512, "full": 1024} {
		target := filepath.Join(t.TempDir(), name, "bg007001.glb")
		if err := os.MkdirAll(filepath.Dir(target), 0o755); err != nil {
			t.Fatal(err)
		}
		if message := Model(folder, target); message != "" {
			t.Fatal(message)
		}
		data, err := os.ReadFile(target)
		if err != nil {
			t.Fatal(err)
		}
		n := binary.LittleEndian.Uint32(data[12:])
		var doc struct {
			Images      []struct{ BufferView int }
			BufferViews []struct{ ByteOffset, ByteLength int }
		}
		if err := json.Unmarshal(data[20:20+n], &doc); err != nil {
			t.Fatal(err)
		}
		largest := 0
		for _, image := range doc.Images {
			v := doc.BufferViews[image.BufferView]
			c, err := png.DecodeConfig(bytes.NewReader(data[28+int(n)+v.ByteOffset:]))
			if err != nil {
				t.Fatal(err)
			}
			largest = max(largest, c.Width, c.Height)
		}
		if largest != want {
			t.Errorf("%s: largest texture is %d, want %d", name, largest, want)
		}
	}
}
