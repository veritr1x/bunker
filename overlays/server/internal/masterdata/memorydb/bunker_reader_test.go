package memorydb

import (
	"github.com/vmihailenco/msgpack/v5"
	"testing"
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
