package service

import (
	"bytes"
	"io"
	"log"
	"net/http"
	"os"
	"path/filepath"

	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/masterdata/memorydb"
)

// ViewMasterName is the game data the client downloads in the original-dates
// view: the loop's data with no date shift (android_calendar.py VIEW_NAME),
// beside the master data.
const ViewMasterName = "calendar-view.bin.e"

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
// client download the other file. Both versions also invalidate the
// cached master without the premium pass on existing installations.
func viewMasterSuffix(masterPath string) string {
	if viewMasterFile(masterPath) != masterPath {
		return "_w3_view"
	}
	return "_w3"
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
		data, err = memorydb.ClientMaster(data)
	}
	if err != nil {
		log.Printf("[Master] build client data: %v", err)
		http.Error(w, "cannot read master data", http.StatusInternalServerError)
		return
	}
	http.ServeContent(w, r, info.Name(), info.ModTime(), bytes.NewReader(data))
}
