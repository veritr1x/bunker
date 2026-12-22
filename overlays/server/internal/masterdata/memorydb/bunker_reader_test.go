package memorydb

import (
	"bytes"
	"os"
	"testing"

	"github.com/vmihailenco/msgpack/v5"
)

func TestReaderIsIndependent(t *testing.T) {
	original := tables.Load()
	r, err := OpenReader(write(t, masterWith(t, "m_character", "m_weapon")))
	if err != nil {
		t.Fatal(err)
	}
	defer r.Close()
	if rows, err := ReadFrom[int32](r, "m_weapon"); err != nil || len(rows) != 0 {
		t.Fatalf("read: %v %v", rows, err)
	}
	if _, err := ReadFrom[int32](r, "not_found"); err == nil {
		t.Fatal("missing table accepted")
	}
	if original != tables.Load() {
		t.Fatal("changed the server's live data")
	}
}

func TestReaderChecksBounds(t *testing.T) {
	header, err := msgpack.Marshal(map[string][]int{"oversized": {64, 32}})
	if err != nil {
		t.Fatal(err)
	}
	for _, bad := range [][]byte{nil, []byte("bad"), encrypt(t, header)} {
		if r, err := OpenReader(write(t, bad)); err == nil {
			r.Close()
			t.Fatal("invalid master accepted")
		}
	}
}

func TestLiveTablesSurviveInPlaceTruncation(t *testing.T) {
	path := write(t, masterWith(t, "m_weapon"))
	data, err := Load(path)
	if err != nil {
		t.Fatal(err)
	}
	previous := Activate(data)
	defer Activate(previous)
	before, ok := TableBytes("m_weapon")
	if !ok {
		t.Fatal("fixture missing m_weapon")
	}
	if err := os.WriteFile(path, []byte("bad replacement"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := Init(path); err == nil {
		t.Fatal("invalid replacement accepted")
	}
	if after, ok := TableBytes("m_weapon"); !ok || !bytes.Equal(before, after) {
		t.Fatal("lost the original table during failed reload")
	}
}
