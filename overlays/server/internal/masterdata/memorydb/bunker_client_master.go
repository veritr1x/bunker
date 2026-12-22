package memorydb

import (
	"bytes"
	"crypto/aes"
	"crypto/cipher"
	"encoding/binary"
	"encoding/hex"
	"fmt"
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

// ClientMaster changes only the downloaded copy, including for existing
// installations and the calendar's original-dates view. The source file,
// its fingerprint and the player's content settings must stay intact.
func ClientMaster(data []byte) ([]byte, error) {
	plain, err := decrypt(data)
	if err != nil {
		return nil, err
	}
	toc, blob, err := parseHeader(plain)
	if err != nil {
		return nil, err
	}
	config, ok := toc["m_config"]
	if !ok {
		return data, nil
	}
	start, size := config[0], config[1]
	if start < 0 || size < 0 || start > len(blob)-size {
		return nil, fmt.Errorf("m_config outside master data")
	}
	rows, err := decompressAndUnmarshal[[]string](blob[start : start+size])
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
	if changed {
		table, err := msgpack.Marshal(rows)
		if err != nil {
			return nil, err
		}
		if replacements == nil {
			replacements = map[string][]byte{}
		}
		replacements["m_config"], err = encodeLike(blob[start:start+size], table)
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
