package memorydb

import (
	"bytes"
	"crypto/aes"
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"maps"
	"slices"

	"github.com/pierrec/lz4/v4"
	"github.com/vmihailenco/msgpack/v5"
	"github.com/vmihailenco/msgpack/v5/msgpcode"
)

// TableDigest matches recompiler/web/master_digest.py across LZ4 encoders.
// Read one table at a time and return no fingerprint for an invalid master.
func TableDigest(path string) string {
	r, err := OpenReader(path)
	if err != nil {
		return ""
	}
	defer r.Close()
	info, err := r.source.Stat()
	if err != nil || info.Size() > 16<<20 {
		return ""
	}
	names := slices.SortedFunc(maps.Keys(r.toc), func(a, b string) int {
		return r.toc[a][0] - r.toc[b][0]
	})
	sum := sha256.New()
	// The two supported masters are under 8 MiB on disk and 16 MiB
	// unpacked. Bound the work and allocations for unrelated imports.
	end, remaining := 0, 32<<20
	var unpacked []byte
	for _, name := range names {
		span := r.toc[name]
		if span[0] != end || span[1] == 0 {
			return ""
		}
		raw, err := r.read(r.base+end, span[1])
		if err != nil {
			return ""
		}
		end += span[1]
		if msgpcode.IsExt(raw[0]) {
			buf := bytes.NewReader(raw)
			code, size, err := msgpack.NewDecoder(buf).DecodeExtHeader()
			if err != nil || size != buf.Len() || code != lz4ExtCode {
				return ""
			}
			length, block, err := readLZ4ExtHeader(raw[len(raw)-size:])
			if err != nil || length <= 0 || length > remaining {
				return ""
			}
			if cap(unpacked) < length {
				unpacked = make([]byte, length)
			}
			raw = unpacked[:length]
			if n, err := lz4.UncompressBlock(block, raw); err != nil || n != length {
				return ""
			}
		}
		remaining -= len(raw)
		if remaining < 0 {
			return ""
		}
		var header [8]byte
		binary.LittleEndian.PutUint32(header[:4], uint32(len(name)))
		binary.LittleEndian.PutUint32(header[4:], uint32(len(raw)))
		sum.Write(header[:])
		sum.Write([]byte(name))
		sum.Write(raw)
	}
	padding := int(info.Size()) - r.base - end
	if padding < 1 || padding > aes.BlockSize {
		return ""
	}
	tail, err := r.read(r.base+end, padding)
	if err != nil || !bytes.Equal(tail, bytes.Repeat([]byte{byte(padding)}, padding)) {
		return ""
	}
	return hex.EncodeToString(sum.Sum(nil))
}
