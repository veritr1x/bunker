package service

import (
	"os"
	"path/filepath"
	"runtime"
)

// OpenInRoot shares deletion on Windows. An import can replace the asset
// while requests using the existing handle finish reading its original bytes.
func openAssetFile(name string) (*os.File, error) {
	if runtime.GOOS != "windows" {
		return os.Open(name)
	}
	// Windows can open a file in an installed revision even when enumerating
	// an ancestor to normalize its name fails.
	f, err := os.OpenInRoot(filepath.Dir(name), filepath.Base(name))
	// Shared asset dumps have no platform catalog. A missing path cannot
	// benefit from walking every ancestor again, especially under Proton.
	// Don't cache the miss: an import can supply it on the next request.
	if err == nil || os.IsNotExist(err) {
		return f, err
	}
	// A catalog or notice archive may itself link outside its parent.
	resolved, resolveErr := filepath.EvalSymlinks(name)
	if resolveErr != nil || resolved == name {
		return nil, err
	}
	return os.OpenInRoot(filepath.Dir(resolved), filepath.Base(resolved))
}
