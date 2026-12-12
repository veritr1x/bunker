package service

import (
	"encoding/hex"
	"log"
	"os"
	"path/filepath"
	"strings"
)

// Forget keeps the game's download cache whole when the server deletes copies
// of asset bundles. The game keeps each download under its object id and md5
// and remembers which md5s it holds: when a list names one of them it
// downloads nothing and opens its cached copy. That copy is a link to the
// server's file (OctoLinks), so once the server's file is gone the game waits
// on it forever ("Loading… 50%", reproduced on 2026-12-12 by serving the same
// bytes from a new folder and deleting the old one). An entry that is not
// there, the game downloads again.
//
// Call it before the copies are deleted. bundles is the copies going: object
// id to md5. For each cache entry of that object and md5:
//   - when keep names a file for the object with the same md5 that is there,
//     a symbolic link is pointed at it (by a relative path, replaced in one
//     step), and any other entry (the game's own copy, a hard link) is left;
//   - otherwise the entry is removed, whatever it is: a symbolic link would
//     lead nowhere, and a hard link would keep the deleted copy's bytes.
//
// keep may be nil. Without a cache (a server that only serves other devices)
// it does nothing. It reports how many entries it pointed elsewhere and how
// many it removed.
func Forget(octoRoot string, bundles map[string]string, keep func(objectID string) (path, md5 string, ok bool)) (repointed, removed int) {
	cache := filepath.Join(octoRoot, "v1")
	apps, _ := os.ReadDir(cache)
	if len(apps) == 0 || len(bundles) == 0 {
		return 0, 0
	}
	// Each bucket is looked up by the object's folder name: listing the
	// buckets in full is over 100,000 entries once the game data is downloaded.
	var buckets []string
	for _, app := range apps {
		found, _ := os.ReadDir(filepath.Join(cache, app.Name()))
		for _, bucket := range found {
			buckets = append(buckets, filepath.Join(cache, app.Name(), bucket.Name()))
		}
	}
	for objectID, sum := range bundles {
		name := strings.ToUpper(hex.EncodeToString([]byte("A" + objectID)))
		kept := ""
		if keep != nil {
			if path, keptSum, ok := keep(objectID); ok && strings.EqualFold(keptSum, sum) {
				if info, err := os.Stat(path); err == nil && info.Mode().IsRegular() {
					kept = path
				}
			}
		}
		for _, bucket := range buckets {
			dir := filepath.Join(bucket, name)
			files, err := os.ReadDir(dir)
			if err != nil {
				continue
			}
			for _, f := range files {
				if entrySum, ok := cacheSum(f.Name()); !ok || !strings.EqualFold(entrySum, sum) {
					continue
				}
				entry := filepath.Join(dir, f.Name())
				switch {
				case kept == "":
					if err := os.Remove(entry); err != nil {
						log.Printf("[OctoLinks] could not forget %s: %v", entry, err)
						continue
					}
					removed++
				case f.Type()&os.ModeSymlink != 0:
					temp := filepath.Join(dir, "."+f.Name()+".link") // never read as a cache file
					os.Remove(temp)
					if err := symlinkRelative(kept, temp); err == nil {
						err = os.Rename(temp, entry)
						if err == nil {
							repointed++
							continue
						}
					}
					// It cannot be pointed at the kept copy: without the entry the game downloads that copy again.
					os.Remove(temp)
					if os.Remove(entry) == nil {
						removed++
					}
				}
			}
		}
	}
	if repointed > 0 || removed > 0 {
		log.Printf("[OctoLinks] before deleting %d files: %d cached copies pointed at the copies kept, %d removed", len(bundles), repointed, removed)
	}
	return repointed, removed
}
