package memorydb

import (
	"bytes"
	"os"
	"testing"

	"github.com/vmihailenco/msgpack/v5"
)

func TestWeaponLimitInClientMaster(t *testing.T) {
	for _, value := range []string{"999", "2000", "2750", "500"} {
		rows := [][]string{{"POSSESSION_COUNT_LIMIT_PARTS", "999"}, {"POSSESSION_COUNT_LIMIT_WEAPON", value}}
		source := encrypt(t, masterOf(t, map[string][]byte{
			"first": {1, 2, 3}, "m_config": mustMarshal(t, rows), "last": {4, 5, 6},
		}, []string{"first", "m_config", "last"}))
		result, err := ClientMaster(source)
		if err != nil {
			t.Fatal(err)
		}
		if value != "999" && !bytes.Equal(result, source) {
			t.Fatalf("rewrote custom limit %s", value)
		}
		again, err := ClientMaster(source)
		if err != nil || !bytes.Equal(result, again) {
			t.Fatal("client data changed between requests")
		}
		plain, err := decrypt(result)
		if err != nil {
			t.Fatal(err)
		}
		toc, blob, err := parseHeader(plain)
		if err != nil {
			t.Fatal(err)
		}
		get := func(name string) []byte { p := toc[name]; return blob[p[0] : p[0]+p[1]] }
		if !bytes.Equal(get("first"), []byte{1, 2, 3}) || !bytes.Equal(get("last"), []byte{4, 5, 6}) {
			t.Fatal("neighbouring tables changed")
		}
		if value == "999" {
			rows[1][1] = "2000"
		}
		if !bytes.Equal(get("m_config"), mustMarshal(t, rows)) {
			t.Fatal("wrong inventory cap")
		}
	}
}

func TestClientMasterKeepsTableOrderAndCompression(t *testing.T) {
	rows := [][]string{{"POSSESSION_COUNT_LIMIT_WEAPON", "999"}}
	config, err := compressConfig(mustMarshal(t, rows))
	if err != nil {
		t.Fatal(err)
	}
	source := encrypt(t, masterOf(t, map[string][]byte{
		"z_first": {1}, "m_config": config, "a_last": {2},
	}, []string{"z_first", "m_config", "a_last"}))
	client, err := ClientMaster(source)
	if err != nil {
		t.Fatal(err)
	}
	plain, err := decrypt(client)
	if err != nil {
		t.Fatal(err)
	}
	reader := msgpack.NewDecoder(bytes.NewReader(plain))
	if n, err := reader.DecodeMapLen(); err != nil || n != 3 {
		t.Fatal("bad table directory")
	}
	for _, name := range []string{"z_first", "m_config", "a_last"} {
		if key, err := reader.DecodeString(); err != nil || name != key {
			t.Fatalf("expected table %q, got %q", name, key)
		}
		if err := reader.Skip(); err != nil {
			t.Fatal(err)
		}
	}
	toc, blob, err := parseHeader(plain)
	if err != nil {
		t.Fatal(err)
	}
	p := toc["m_config"]
	table := blob[p[0] : p[0]+p[1]]
	if code, _, err := msgpack.NewDecoder(bytes.NewReader(table)).DecodeExtHeader(); err != nil || code != lz4ExtCode {
		t.Fatal("config lost the game's LZ4 encoding")
	}
	got, err := decompressAndUnmarshal[[]string](table)
	if err != nil || len(got) != 1 || len(got[0]) != 2 || got[0][1] != "2000" {
		t.Fatalf("bad config: %v, %v", got, err)
	}
}

func TestClientMasterAgainstGameData(t *testing.T) {
	path := os.Getenv("BUNKER_TEST_MASTER")
	if path == "" {
		t.Skip("set BUNKER_TEST_MASTER to the original game data")
	}
	src, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	client, err := ClientMaster(src)
	if err != nil {
		t.Fatal(err)
	}
	before, err := decrypt(src)
	if err != nil {
		t.Fatal(err)
	}
	orig, tables, err := parseHeader(before)
	if err != nil {
		t.Fatal(err)
	}
	if err := Check(write(t, client)); err != nil {
		t.Fatal(err)
	}
	plain, err := decrypt(client)
	if err != nil {
		t.Fatal(err)
	}
	toc, blob, err := parseHeader(plain)
	if err != nil {
		t.Fatal(err)
	}
	if len(orig) != len(toc) {
		t.Fatal("table count changed")
	}
	overrides, err := monthlyPassTables(orig, tables)
	if err != nil {
		t.Fatal(err)
	}
	for name, p := range orig {
		if replacement, ok := overrides[name]; ok {
			q := toc[name]
			if !bytes.Equal(replacement, blob[q[0]:q[0]+q[1]]) {
				t.Fatalf("client and server disagree for %s", name)
			}
			continue
		}
		if name == "m_config" {
			continue
		}
		q, ok := toc[name]
		if !ok || !bytes.Equal(tables[p[0]:p[0]+p[1]], blob[q[0]:q[0]+q[1]]) {
			t.Fatalf("client master changed %s", name)
		}
	}
	cfg := toc["m_config"]
	rows, err := decompressAndUnmarshal[[]string](blob[cfg[0] : cfg[0]+cfg[1]])
	if err != nil {
		t.Fatal(err)
	}
	for _, r := range rows {
		if r[0] == "POSSESSION_COUNT_LIMIT_WEAPON" && r[1] == "2000" {
			return
		}
	}
	t.Fatal("missing 2000 weapon limit")
}
