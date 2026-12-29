package translation

import (
	"crypto/md5"
	"encoding/hex"
	"encoding/json"
	"os"
	"strings"
)

// listInfo is what the translator needs from list.bin: its md5, its revision
// and the regional text entries. Reading and hashing the 26 MB file on every
// start is avoided by keeping these beside the builds, keyed by the file's
// size and modification time (a new import of the game files changes both).
type listInfo struct {
	Size     int64   `json:"size"`
	ModTime  int64   `json:"modTime"` // Unix nanoseconds
	MD5      string  `json:"md5"`
	Revision uint64  `json:"revision"`
	Entries  []Entry `json:"entries"`
	News     []Entry `json:"news"`
}

func readListInfo(listPath, cachePath, prefix string) (*listInfo, error) {
	st, err := os.Stat(listPath)
	if err != nil {
		return nil, err
	}
	if data, err := os.ReadFile(cachePath); err == nil {
		var c listInfo
		if json.Unmarshal(data, &c) == nil && c.Size == st.Size() && c.ModTime == st.ModTime().UnixNano() && c.MD5 != "" && c.News != nil {
			return &c, nil
		}
	}
	data, err := os.ReadFile(listPath)
	if err != nil {
		return nil, err
	}
	revision, entries, err := ParseList(data)
	if err != nil {
		return nil, err
	}
	sum := md5.Sum(data)
	info := &listInfo{Size: st.Size(), ModTime: st.ModTime().UnixNano(), MD5: hex.EncodeToString(sum[:]), Revision: revision}
	info.News = []Entry{}
	for _, e := range entries { // only these are ever translated: about 6,600 of 200,000
		if strings.HasPrefix(e.Path, prefix) {
			info.Entries = append(info.Entries, e)
		} else if strings.HasPrefix(e.Path, "ui)mom_promotion)") && (strings.HasPrefix(e.Path, jpNewsPrefix) == (prefix == japaneseTextPrefix)) {
			info.News = append(info.News, e)
		}
	}
	// ParseList collects bundles only. Movies live in the resources field.
	if err := walkFields(data, func(f protoField) bool {
		if f.number == listResourceField && f.wire == 2 {
			if e, ok := parseEntry(f.bytes); ok && strings.HasPrefix(e.Path, "mv_prm") {
				info.News = append(info.News, e)
			}
		}
		return true
	}); err != nil {
		return nil, err
	}
	if data, err := json.Marshal(info); err == nil {
		writeFileAtomic(cachePath, data, 0644) // a cache: if it cannot be saved, the next start reads the list again
	}
	return info, nil
}
