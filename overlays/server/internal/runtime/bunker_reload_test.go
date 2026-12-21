package runtime

import (
	"bytes"
	"crypto/aes"
	"crypto/cipher"
	"encoding/hex"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"

	"github.com/vmihailenco/msgpack/v5"

	"lunar-tear/server/internal/masterdata/memorydb"
)

// reloadHolder starts a holder on a copy of the test master data, so a test
// can replace the file under it.
func reloadHolder(t *testing.T) (*Holder, string, []byte) {
	t.Helper()
	master := os.Getenv("BUNKER_TEST_MASTER")
	if master == "" {
		t.Skip("BUNKER_TEST_MASTER not set")
	}
	raw, err := os.ReadFile(master)
	if err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(t.TempDir(), "master.bin.e")
	if err := os.WriteFile(path, raw, 0o600); err != nil {
		t.Fatal(err)
	}
	h, err := NewHolder(path)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { memorydb.Activate(nil) })
	return h, path, raw
}

// Replace the file as the launcher does. Truncating the open file would also
// destroy the snapshot memorydb needs if the reload fails.
func replaceMaster(t *testing.T, path string, data []byte) {
	t.Helper()
	pending := path + ".new"
	if err := os.WriteFile(pending, data, 0o600); err != nil {
		t.Fatal(err)
	}
	if err := os.Rename(pending, path); err != nil {
		t.Fatal(err)
	}
}

// The game's master data key (memorydb).
const testKey, testIV = "36436230313332314545356536624265", "45666341656634434165356536446141"

func testCipher(t *testing.T) (cipher.Block, []byte) {
	t.Helper()
	key, _ := hex.DecodeString(testKey)
	iv, _ := hex.DecodeString(testIV)
	block, err := aes.NewCipher(key)
	if err != nil {
		t.Fatal(err)
	}
	return block, iv
}

// withoutTable is the encrypted master data raw without table name: a file
// memorydb loads, whose catalogs cannot be built.
func withoutTable(t *testing.T, raw []byte, name string) []byte {
	t.Helper()
	block, iv := testCipher(t)
	plain := make([]byte, len(raw))
	cipher.NewCBCDecrypter(block, iv).CryptBlocks(plain, raw)
	plain = plain[:len(plain)-int(plain[len(plain)-1])]

	r := bytes.NewReader(plain)
	var toc map[string][]int
	if err := msgpack.NewDecoder(r).Decode(&toc); err != nil {
		t.Fatal(err)
	}
	blob := plain[len(plain)-r.Len():]
	if _, ok := toc[name]; !ok {
		t.Fatalf("test master data has no %s", name)
	}
	delete(toc, name)
	header, err := msgpack.Marshal(toc)
	if err != nil {
		t.Fatal(err)
	}
	out := append(header, blob...)
	pad := aes.BlockSize - len(out)%aes.BlockSize
	out = append(out, bytes.Repeat([]byte{byte(pad)}, pad)...)
	cipher.NewCBCEncrypter(block, iv).CryptBlocks(out, out)
	return out
}

// checkUnchanged fails unless the holder and memorydb still serve what they
// did before a failed reload.
func checkUnchanged(t *testing.T, h *Holder, old *Catalogs, tables int) {
	t.Helper()
	if h.Get() != old {
		t.Fatal("a failed reload replaced the catalogs")
	}
	if memorydb.TableCount() != tables {
		t.Fatalf("a failed reload changed the master data: %d tables, had %d", memorydb.TableCount(), tables)
	}
	if _, ok := memorydb.TableBytes("m_omikuji"); !ok {
		t.Fatal("m_omikuji is gone after a failed reload")
	}
	if h.Get().Omikuji == nil || h.Get().Quest == nil {
		t.Fatal("old catalogs incomplete")
	}
}

func TestReloadOfABrokenFileKeepsTheOldMasterData(t *testing.T) {
	h, path, _ := reloadHolder(t)
	old, tables := h.Get(), memorydb.TableCount()

	replaceMaster(t, path, []byte("not master data"))
	if err := h.Reload(); err == nil {
		t.Fatal("reload of a broken file succeeded")
	}
	checkUnchanged(t, h, old, tables)

	if err := os.Remove(path); err != nil {
		t.Fatal(err)
	}
	if err := h.Reload(); err == nil {
		t.Fatal("reload of a missing file succeeded")
	}
	checkUnchanged(t, h, old, tables)
}

func TestReloadThatCannotBuildCatalogsKeepsTheOldMasterData(t *testing.T) {
	h, path, raw := reloadHolder(t)
	old, tables := h.Get(), memorydb.TableCount()

	// The file loads, but the omikuji catalog (once a log.Fatalf) cannot be built.
	replaceMaster(t, path, withoutTable(t, raw, "m_omikuji"))
	err := h.Reload()
	if err == nil || !strings.Contains(err.Error(), "omikuji") {
		t.Fatalf("reload without m_omikuji: %v, want an omikuji error", err)
	}
	checkUnchanged(t, h, old, tables)

	// A panic while building is an error too.
	replaceMaster(t, path, raw)
	buildCatalogsFunc = func() (*Catalogs, error) { panic("unexpected master data") }
	t.Cleanup(func() { buildCatalogsFunc = buildCatalogs })
	if err := h.Reload(); err == nil || !strings.Contains(err.Error(), "unexpected master data") {
		t.Fatalf("reload with a panicking build: %v", err)
	}
	checkUnchanged(t, h, old, tables)

	// The good file reloads again.
	buildCatalogsFunc = buildCatalogs
	if err := h.Reload(); err != nil {
		t.Fatal(err)
	}
	if h.Get() == old {
		t.Fatal("a good reload kept the old catalogs")
	}
}

func TestConcurrentReloads(t *testing.T) {
	h, _, _ := reloadHolder(t)
	var wg sync.WaitGroup
	errs := make(chan error, 8)
	for i := 0; i < 4; i++ {
		wg.Add(2)
		go func() {
			defer wg.Done()
			errs <- h.Reload()
		}()
		go func() {
			defer wg.Done()
			for j := 0; j < 50; j++ {
				if c := h.Get(); c == nil || c.Omikuji == nil {
					errs <- errors.New("no catalogs during a reload")
					return
				}
				memorydb.TableBytes("m_omikuji")
			}
			errs <- nil
		}()
	}
	wg.Wait()
	close(errs)
	for err := range errs {
		if err != nil {
			t.Fatal(err)
		}
	}
}
