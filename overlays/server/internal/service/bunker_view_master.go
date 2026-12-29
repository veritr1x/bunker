package service

import (
	"bytes"
	"encoding/json"
	"fmt"
	"hash/crc32"
	"io"
	"log"
	"net/http"
	"os"
	"path/filepath"
	"sync/atomic"

	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/masterdata/memorydb"
)

// ViewMasterName is the game data the client downloads in the original-dates
// view: the loop's data with no date shift (android_calendar.py VIEW_NAME),
// beside the master data.
const ViewMasterName = "calendar-view.bin.e"

type newsCatalog struct {
	platforms map[string]*memorydb.MamaNewsMedia
	version   string
}

var newsAssets atomic.Pointer[newsCatalog]

// Both platforms share the version RPC. Include both snapshots in its
// suffix, then serve the requesting platform's copy over HTTP.
func SetMamaNewsMedia(platforms map[string]*memorydb.MamaNewsMedia) {
	for _, media := range platforms {
		if media != nil {
			data, _ := json.Marshal(platforms)
			newsAssets.Store(&newsCatalog{platforms, fmt.Sprintf("_n%08x", crc32.ChecksumIEEE(data))})
			return
		}
	}
	newsAssets.Store(nil)
}

// viewMasterFile is the game data file the client gets: the view copy in the
// original-dates view if it was built, else the master data itself.
func viewMasterFile(masterPath string) string {
	if gametime.ViewOffset() == 0 {
		return masterPath
	}
	view := filepath.Join(filepath.Dir(masterPath), ViewMasterName)
	if _, err := os.Stat(view); err != nil {
		return masterPath
	}
	return view
}

// viewMasterSuffix marks the version of the view copy, so a switch makes the
// client download the other file. Invalidate both cached copies when
// ClientMaster changes, including the anniversary news correction.
func viewMasterSuffix(masterPath string) string {
	suffix := "_w4"
	if assets := newsAssets.Load(); assets != nil {
		suffix += assets.version
	}
	if viewMasterFile(masterPath) != masterPath {
		return suffix + "_view"
	}
	return suffix
}

// Serve the config the server uses, even if this installation still has
// its original master file. No copy is retained between downloads.
func serveClientMaster(w http.ResponseWriter, r *http.Request, path string) {
	file, err := os.Open(path)
	if err != nil {
		http.NotFound(w, r)
		return
	}
	defer file.Close()
	info, err := file.Stat()
	if err != nil {
		http.Error(w, "cannot stat master data", http.StatusInternalServerError)
		return
	}
	data := make([]byte, info.Size())
	_, err = io.ReadFull(file, data)
	if err == nil {
		var media *memorydb.MamaNewsMedia
		if assets := newsAssets.Load(); assets != nil {
			media = assets.platforms[""]
			if media == nil {
				media = assets.platforms[RequestPlatform(r)]
			}
		}
		data, err = memorydb.ClientMasterWithNews(data, media)
	}
	if err != nil {
		log.Printf("[Master] build client data: %v", err)
		http.Error(w, "cannot read master data", http.StatusInternalServerError)
		return
	}
	http.ServeContent(w, r, info.Name(), info.ModTime(), bytes.NewReader(data))
}
