package overview

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"io"
	"os"
	"path/filepath"

	"lunar-tear/server/internal/masterdata/memorydb"
)

func missingCatalogue(data, tools string) bool {
	_, err := os.Stat(filepath.Join(data, "summon-list.json"))
	if os.IsNotExist(err) {
		return true
	}
	_, err = os.Stat(filepath.Join(tools, "patcher", "config.json"))
	return os.IsNotExist(err)
}

// A phone can start the game and later update without ever opening Pod
// Programs. Record the same choices the editor saves, without applying a
// patch, creating a snapshot or changing any existing installation settings.
func RegisterBuilder(data, assets, tools, version string) error {
	active := filepath.Join(tools, "patcher", "active.json")
	choice := filepath.Join(data, "content.json")
	for _, file := range []string{active, filepath.Join(data, "calendar.json"), choice} {
		if _, err := os.Lstat(file); !os.IsNotExist(err) {
			return nil
		}
	}
	path := masterFile(assets)
	info, err := os.Stat(path)
	if err != nil {
		return err
	}
	raw, ok := builderSelections[memorydb.TableDigest(path)]
	if !ok {
		return nil
	}
	var preset struct{ Choices, Server json.RawMessage }
	if err := json.Unmarshal([]byte(raw), &preset); err != nil {
		return err
	}
	f, err := os.Open(path)
	if err != nil {
		return err
	}
	defer f.Close()
	hash := sha256.New()
	if _, err := io.Copy(hash, f); err != nil {
		return err
	}
	if latest, err := os.Stat(path); err != nil || !os.SameFile(info, latest) || !info.ModTime().Equal(latest.ModTime()) {
		return err
	}
	record, err := json.Marshal(map[string]any{
		"label": "custom", "choices": preset.Choices, "sha256": hex.EncodeToString(hash.Sum(nil)),
	})
	if err != nil {
		return err
	}
	if err := os.MkdirAll(filepath.Dir(active), 0700); err != nil {
		return err
	}
	if err := installOnce(active, record); err != nil {
		return err
	}
	if err := installOnce(choice, preset.Server); err != nil {
		return err
	}
	// The bundled preset is already current. Leave unrelated migrations alone.
	if _, err := os.Stat(filepath.Join(tools, "language.json")); os.IsNotExist(err) && version != "" {
		return installOnce(filepath.Join(data, "data.updated"), []byte(version))
	}
	return nil
}

// Publish complete files without replacing a concurrent choice.
func installOnce(path string, contents []byte) error {
	f, err := os.CreateTemp(filepath.Dir(path), ".builder-*")
	if err != nil {
		return err
	}
	defer os.Remove(f.Name())
	_, err = f.Write(contents)
	if closeErr := f.Close(); err == nil {
		err = closeErr
	}
	if err != nil {
		return err
	}
	err = os.Link(f.Name(), path)
	if err == nil || os.IsExist(err) {
		return err
	}
	// exFAT and FAT32 have no hard links. Claim the name with an exclusive
	// create instead; a failed write removes it so the next start retries.
	out, createErr := os.OpenFile(path, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
	if createErr != nil {
		if os.IsExist(createErr) {
			return createErr
		}
		return err
	}
	_, err = out.Write(contents)
	if closeErr := out.Close(); err == nil {
		err = closeErr
	}
	if err != nil {
		os.Remove(path)
	}
	return err
}
