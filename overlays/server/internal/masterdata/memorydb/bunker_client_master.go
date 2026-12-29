package memorydb

import (
	"bytes"
	"crypto/aes"
	"crypto/cipher"
	"encoding/binary"
	"encoding/hex"
	"fmt"
	"slices"
	"sort"

	"github.com/pierrec/lz4/v4"
	"github.com/vmihailenco/msgpack/v5"
)

// ConfigValue is shared by LoadGameConfig and the copy downloaded by the
// game. Keep custom limits. The Weapon Editor mirrors this in weapon_service.
func ConfigValue(key, value string) string {
	if key == "POSSESSION_COUNT_LIMIT_WEAPON" && value == "999" {
		return "2000"
	}
	return value
}

func clientTable[T any](toc map[string][2]int, blob []byte, name string) ([]T, error) {
	span, ok := toc[name]
	if !ok {
		return nil, nil
	}
	start, size := span[0], span[1]
	if start < 0 || size < 0 || start > len(blob)-size {
		return nil, fmt.Errorf("%s outside master data", name)
	}
	return decompressAndUnmarshal[T](blob[start : start+size])
}

// News 140 (the first anniversary countdown) ends at caption 1403 in
// English and Korean. Global kept Japan's fourth page, repeating image
// 385 with a Japanese-only caption. Remove it before repairing missing
// media so the two corrections are independent and can run together.
func clientNews(toc map[string][2]int, blob []byte, media *MamaNewsMedia, replacements map[string][]byte) error {
	type caption struct {
		_            struct{} `msgpack:",array"`
		ID, Language int
		Text         string
	}
	captions, err := clientTable[caption](toc, blob, "m_dokan_text")
	if err != nil {
		return err
	}
	var global, english, korean, localized bool
	for _, c := range captions {
		global = global || c.Language == 2 || c.Language == 3
		switch c.ID {
		case 1403:
			english = english || c.Language == 2
			korean = korean || c.Language == 3
		case 1404:
			localized = localized || c.Language == 2 || c.Language == 3
		}
	}
	anniversary := english && korean && !localized
	if !anniversary && media == nil {
		return nil
	}
	const name = "m_dokan_content_group"
	pages, err := clientTable[[5]int](toc, blob, name)
	if err != nil {
		return err
	}
	changed := false
	if anniversary {
		// Group, page, image, movie, caption. Only drop the duplicate at the end.
		i := slices.Index(pages, [5]int{240, 4, 385, 0, 1404})
		if i >= 1 && pages[i-1] == [5]int{240, 3, 385, 0, 1403} && (i+1 == len(pages) || pages[i+1][0] != 240) {
			pages = slices.Delete(pages, i, i+1)
			changed = true
		}
	}
	if media != nil {
		news, err := clientTable[[8]int64](toc, blob, "m_dokan")
		if err != nil {
			return err
		}
		repaired, skipped := media.repair(news, pages, global)
		changed = changed || repaired
		if skipped {
			if err := replaceNewsTable(toc, blob, replacements, "m_dokan", news); err != nil {
				return err
			}
		}
	}
	if !changed {
		return nil
	}
	return replaceNewsTable(toc, blob, replacements, name, pages)
}

func replaceNewsTable(toc map[string][2]int, blob []byte, replacements map[string][]byte, name string, rows any) error {
	var raw bytes.Buffer
	enc := msgpack.NewEncoder(&raw)
	enc.UseCompactInts(true)
	if err := enc.Encode(rows); err != nil {
		return err
	}
	table, err := encodeLike(blob[toc[name][0]:], raw.Bytes())
	if err != nil {
		return err
	}
	replacements[name] = table
	return nil
}

// ClientMaster changes only the downloaded copy, including for existing
// installations and the calendar's original-dates view. The source file,
// its fingerprint and the player's content settings must stay intact.
func ClientMaster(data []byte) ([]byte, error) {
	return ClientMasterWithNews(data, nil)
}

func ClientMasterWithNews(data []byte, media *MamaNewsMedia) ([]byte, error) {
	plain, err := decrypt(data)
	if err != nil {
		return nil, err
	}
	toc, blob, err := parseHeader(plain)
	if err != nil {
		return nil, err
	}
	rows, err := clientTable[[]string](toc, blob, "m_config")
	if err != nil {
		return nil, err
	}
	changed := false
	for _, row := range rows {
		if len(row) >= 2 {
			if value := ConfigValue(row[0], row[1]); value != row[1] {
				row[1] = value
				changed = true
			}
		}
	}
	replacements, err := monthlyPassTables(toc, blob)
	if err != nil {
		return nil, err
	}
	if replacements == nil {
		replacements = map[string][]byte{}
	}
	if err := clientNews(toc, blob, media, replacements); err != nil {
		return nil, err
	}
	if changed {
		table, err := msgpack.Marshal(rows)
		if err != nil {
			return nil, err
		}
		replacements["m_config"], err = encodeLike(blob[toc["m_config"][0]:], table)
		if err != nil {
			return nil, err
		}
	}
	if len(replacements) == 0 {
		return data, nil
	}

	// As in android_calendar.write_master, keep the directory in physical
	// table order, including its first entry. The order must be identical
	// across requests for clients downloading ranges.
	names := make([]string, 0, len(toc))
	for name := range toc {
		names = append(names, name)
	}
	sort.Slice(names, func(i, j int) bool {
		a, b := toc[names[i]][0], toc[names[j]][0]
		if a == b {
			return names[i] < names[j]
		}
		return a < b
	})
	var header bytes.Buffer
	encoder := msgpack.NewEncoder(&header)
	if err := encoder.EncodeMapLen(len(toc)); err != nil {
		return nil, err
	}
	offset := 0
	for _, name := range names {
		entry := toc[name]
		entry[0] = offset
		if table, ok := replacements[name]; ok {
			entry[1] = len(table)
		}
		offset += entry[1]
		if err := encoder.EncodeString(name); err != nil {
			return nil, err
		}
		if err := encoder.Encode(entry); err != nil {
			return nil, err
		}
	}
	n := header.Len() + offset
	pad := aes.BlockSize - n%aes.BlockSize
	out := make([]byte, 0, n+pad)
	out = append(out, header.Bytes()...)
	for _, name := range names {
		table, ok := replacements[name]
		if !ok {
			p := toc[name]
			if p[0] < 0 || p[1] < 0 || p[0] > len(blob)-p[1] {
				return nil, fmt.Errorf("%s outside master data", name)
			}
			table = blob[p[0] : p[0]+p[1]]
		}
		out = append(out, table...)
	}
	out = append(out, bytes.Repeat([]byte{byte(pad)}, pad)...)
	key, _ := hex.DecodeString(aesKeyHex)
	iv, _ := hex.DecodeString(aesIVHex)
	block, err := aes.NewCipher(key)
	if err != nil {
		return nil, err
	}
	cipher.NewCBCEncrypter(block, iv).CryptBlocks(out, out)
	return out, nil
}

// Use the same MessagePack extension as the game's compressed tables.
// The first five bytes of the extension contain a signed int32 length.
func compressConfig(table []byte) ([]byte, error) {
	block := make([]byte, 5+lz4.CompressBlockBound(len(table)))
	block[0] = 0xd2
	binary.BigEndian.PutUint32(block[1:5], uint32(len(table)))
	var compressor lz4.Compressor
	n, err := compressor.CompressBlock(table, block[5:])
	if err != nil {
		return nil, err
	}
	var buf bytes.Buffer
	if err := msgpack.NewEncoder(&buf).EncodeExtHeader(lz4ExtCode, n+5); err != nil {
		return nil, err
	}
	buf.Write(block[:n+5])
	return buf.Bytes(), nil
}
