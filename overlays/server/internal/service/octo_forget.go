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
// there, the game downloads again when it next compares its files with a list.
//
// Call it before the copies are deleted. bundles is the copies going (object
// id to md5) and going the folder they are in. For each cache entry of such
// an object and md5:
//   - when keep names a file for the object with the same md5 that is there,
//     a symbolic link is pointed at it (by a relative path, replaced in one
//     step), and any other entry (the game's own copy, a hard link) is left;
//   - otherwise the entry is removed only if it depends on the copies going:
//     a symbolic link into going (or one that already leads nowhere), or a
//     hard link to a copy there, which would keep the deleted bytes on disk.
//     Any other entry stays: a link to another copy of the same bytes (the
//     game's original, another pack's file) is one the list in force may
//     still name, and the game is not always sent to look again.
//
// keep may be nil. Without a cache (a server that only serves other devices)
// it does nothing. It reports how many entries it pointed elsewhere and how
// many it removed.
func Forget(octoRoot string, bundles map[string]string, going string, keep func(objectID string) (path, md5 string, ok bool)) (repointed, removed int) {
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
	goingReal := realPath(going)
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
				link := f.Type()&os.ModeSymlink != 0
				if kept != "" {
					if !link {
						continue // the game's own copy, or a hard link: whole by itself
					}
					temp := filepath.Join(dir, "."+f.Name()+".link") // never read as a cache file
					os.Remove(temp)
					if err := symlinkRelative(kept, temp); err == nil {
						if err = os.Rename(temp, entry); err == nil {
							repointed++
							continue
						}
					}
					// It cannot be pointed at the kept copy: without the entry the game downloads that copy again.
					os.Remove(temp)
				} else if !dependsOn(entry, link, going, goingReal, objectID) {
					continue
				}
				if err := os.Remove(entry); err != nil {
					log.Printf("[OctoLinks] could not forget %s: %v", entry, err)
					continue
				}
				removed++
			}
		}
	}
	if repointed > 0 || removed > 0 {
		log.Printf("[OctoLinks] before deleting %d files: %d cached copies pointed at the copies kept, %d removed", len(bundles), repointed, removed)
	}
	return repointed, removed
}

// realPath is path with its symbolic links followed, or path itself when it
// cannot be followed ("" stays "").
func realPath(path string) string {
	if path == "" {
		return ""
	}
	if absolute, err := filepath.Abs(path); err == nil {
		path = absolute
	}
	if real, err := filepath.EvalSymlinks(path); err == nil {
		return real
	}
	return filepath.Clean(path)
}

// dependsOn reports whether a cache entry would be left broken, or left
// holding deleted bytes, once the copies in going are gone: a symbolic link
// into going or one that already leads nowhere, or a hard link to the object's
// copy there (a build keeps it as <object id>.assetbundle, a texture pack in
// bundles/). With no going folder named, every entry counts.
func dependsOn(entry string, link bool, going, goingReal, objectID string) bool {
	if going == "" {
		return true
	}
	if link {
		target, err := os.Readlink(entry)
		if err != nil {
			return true
		}
		if !filepath.IsAbs(target) {
			target = filepath.Join(filepath.Dir(entry), target)
		}
		if _, err := os.Stat(target); err != nil {
			return true // it leads nowhere already
		}
		for _, root := range []string{filepath.Clean(going), goingReal} {
			for _, path := range []string{filepath.Clean(target), realPath(target)} {
				if strings.HasPrefix(path, root+string(filepath.Separator)) {
					return true
				}
			}
		}
		return false
	}
	cached, err := os.Stat(entry)
	if err != nil {
		return false
	}
	for _, copy := range []string{filepath.Join(going, objectID+".assetbundle"), filepath.Join(going, "bundles", objectID+".assetbundle")} {
		if server, err := os.Stat(copy); err == nil && os.SameFile(cached, server) {
			return true
		}
	}
	return false
}
