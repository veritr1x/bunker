package memorydb

import (
	"bytes"
	"fmt"

	"github.com/vmihailenco/msgpack/v5"
)

// Everything open keeps April's missions and points. Its free rewards are
// identical to January's, the last pass that also had premium rewards. Use
// January's complete reward group, entitlement and shop for that one pass.
// Apply the same two tables at load and download, including for 1.7.0 saves.
// Historical and shifted calendar windows never have this extended end.
func monthlyPassTables(toc map[string][2]int, blob []byte) (map[string][]byte, error) {
	if _, ok := toc["m_mission_pass"]; !ok {
		return nil, nil
	}
	const extendedEnd = 4102444799000
	type row = []msgpack.RawMessage
	read := func(name string) ([]row, error) {
		span := toc[name]
		if span[0] < 0 || span[1] < 0 || span[0] > len(blob)-span[1] {
			return nil, fmt.Errorf("%s outside master data", name)
		}
		return decompressAndUnmarshal[row](blob[span[0] : span[0]+span[1]])
	}
	number := func(v msgpack.RawMessage) int64 {
		n, err := msgpack.NewDecoder(bytes.NewReader(v)).DecodeInt64()
		if err != nil {
			return -1
		}
		return n
	}
	passes, err := read("m_mission_pass")
	if err != nil {
		return nil, err
	}
	var current, premium row
	for _, p := range passes {
		if len(p) < 6 {
			continue
		}
		switch number(p[0]) {
		case 10012:
			if number(p[2]) == extendedEnd && number(p[3]) == 0 && number(p[5]) == 10010 {
				current = p
			}
		case 10009:
			if number(p[2]) < extendedEnd && number(p[3]) == 10009 && number(p[5]) == 10005 {
				premium = p
			}
		}
	}
	if current == nil || premium == nil {
		return nil, nil
	}
	shops, err := read("m_shop")
	if err != nil {
		return nil, err
	}
	for _, s := range shops {
		if len(s) < 11 || number(s[0]) != 13009 || number(s[3]) != 11 || number(s[7]) != 1300009 {
			continue
		}
		s[9], s[10] = current[1], current[2]
		current[3], current[5] = premium[3], premium[5]
		out := map[string][]byte{}
		for name, rows := range map[string][]row{"m_mission_pass": passes, "m_shop": shops} {
			raw, err := msgpack.Marshal(rows)
			if err != nil {
				return nil, err
			}
			out[name], err = encodeLike(blob[toc[name][0]:], raw)
			if err != nil {
				return nil, err
			}
		}
		return out, nil
	}
	return nil, nil
}

func encodeLike(original, table []byte) ([]byte, error) {
	if code, _, err := msgpack.NewDecoder(bytes.NewReader(original)).DecodeExtHeader(); err == nil && code == lz4ExtCode {
		return compressConfig(table)
	}
	return table, nil
}
