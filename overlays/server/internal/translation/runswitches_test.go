package translation

import (
	"bytes"
	"encoding/binary"
	"strings"
	"testing"

	"lunar-tear/server/mobile/unityasset"
)

// switchFile is a serialized file with type trees: one script object for each (enabled, motion type, actor
// object), laid out as the game's run switches are, and one script of another kind.
func switchFile(switches ...[3]int32) []byte {
	le := binary.LittleEndian
	tree := func(fields ...any) []byte { // (level, name, size, align) each
		var nodes, names bytes.Buffer
		for i := 0; i < len(fields); i += 4 {
			node := make([]byte, 32)
			node[2] = byte(fields[i].(int))
			le.PutUint32(node[8:], uint32(names.Len()))
			le.PutUint32(node[12:], uint32(int32(fields[i+2].(int))))
			if fields[i+3].(bool) {
				le.PutUint32(node[20:], 0x4000)
			}
			nodes.Write(node)
			names.WriteString(fields[i+1].(string) + "\x00")
		}
		var b bytes.Buffer
		binary.Write(&b, le, int32(scriptClass))
		b.Write(make([]byte, 1+2+16+16))
		binary.Write(&b, le, uint32(len(fields)/4))
		binary.Write(&b, le, uint32(names.Len()))
		b.Write(nodes.Bytes())
		b.Write(names.Bytes())
		binary.Write(&b, le, uint32(0))
		return b.Bytes()
	}
	var meta bytes.Buffer
	meta.WriteString("2019.4.9f1\x00")
	binary.Write(&meta, le, uint32(13))
	meta.WriteByte(1) // type trees
	binary.Write(&meta, le, uint32(2))
	meta.Write(tree(0, "Base", -1, false, 1, "_isEnable", 1, true, 1, "_motionType", 4, false,
		1, "_actorId", -1, false, 2, "id", 4, false, 1, "_complete", 4, false))
	meta.Write(tree(0, "Base", -1, false, 1, "_motionType", 4, false, 1, "_speed", 4, false))
	binary.Write(&meta, le, uint32(len(switches)+1))
	var data bytes.Buffer
	object := func(class uint32, body []byte) {
		meta.Write(make([]byte, (4-meta.Len()%4)%4))
		data.Write(make([]byte, (8-data.Len()%8)%8))
		binary.Write(&meta, le, uint64(data.Len()+1))
		binary.Write(&meta, le, uint32(data.Len()))
		binary.Write(&meta, le, uint32(len(body)))
		binary.Write(&meta, le, class)
		data.Write(body)
	}
	for _, s := range switches {
		body := make([]byte, 16)
		body[0] = byte(s[0])
		le.PutUint32(body[4:], uint32(s[1]))
		le.PutUint32(body[8:], uint32(s[2]))
		le.PutUint32(body[12:], 7)
		object(0, body)
	}
	other := make([]byte, 8)
	le.PutUint32(other[0:], runVariationsMotion)
	le.PutUint32(other[4:], 19007)
	object(1, other)
	const header = 20
	dataOffset := (header + meta.Len() + 15) / 16 * 16
	out := make([]byte, dataOffset, dataOffset+data.Len())
	binary.BigEndian.PutUint32(out[0:], uint32(meta.Len()))
	binary.BigEndian.PutUint32(out[8:], 21)
	binary.BigEndian.PutUint32(out[12:], uint32(dataOffset))
	copy(out[header:], meta.Bytes())
	out = append(out, data.Bytes()...)
	binary.BigEndian.PutUint32(out[4:], uint32(len(out)))
	return out
}

// switchesOf reads back each run switch's (enabled, motion type, actor object) from a masked bundle.
func switchesOf(t *testing.T, raw []byte, path string) (out [][3]int32) {
	t.Helper()
	plain, err := unityasset.Unmask(raw, path)
	if err != nil {
		t.Fatal(err)
	}
	b, err := readNodes(plain)
	if err != nil {
		t.Fatal(err)
	}
	for _, n := range b.nodes {
		objects, order, err := readObjects(n.data)
		if err != nil {
			continue
		}
		for _, o := range objects {
			motion, enable, actor := named(o.tree, "_motionType"), named(o.tree, "_isEnable"), child(o.tree, named(o.tree, "_actorId"), 0)
			if o.classID != scriptClass || motion < 0 || enable < 0 || actor < 0 {
				continue
			}
			w, err := walkObject(o, order)
			if err != nil {
				t.Fatal(err)
			}
			out = append(out, [3]int32{int32(o.body[w.at[enable]]), int32(order.Uint32(o.body[w.at[motion]:])), int32(order.Uint32(o.body[w.at[actor]:]))})
		}
	}
	return out
}

func TestWithoutRunSwitches(t *testing.T) {
	const path = "eventmap)main)0201007001020c"
	sf := switchFile([3]int32{0, 1, 19007}, [3]int32{1, 1, 19008}, [3]int32{1, 1, 19007}, [3]int32{0, 2, 19007})
	plain, err := writeNodes(&nodeBundle{version: 6, unityVersion: "5.x.x", unityRevision: "2019.4.9f1", flags: 0x43, hash: make([]byte, 16),
		nodes: []node{{flags: 4, name: "CAB-script", data: sf}, {flags: 0, name: "CAB-script.resS", data: []byte("not a serialized file")}}})
	if err != nil {
		t.Fatal(err)
	}
	raw := Mask(plain, path, 0x32)

	out, crc, n, err := withoutRunSwitches(raw, path, map[int32]bool{19007: true})
	if err != nil || n != 2 {
		t.Fatalf("switched %d, %v; want Yuzuki's two run switches", n, err)
	}
	// Hina's switch, the switch of another motion and the script of another kind are as they were.
	want := [][3]int32{{0, 0, 19007}, {1, 1, 19008}, {1, 0, 19007}, {0, 2, 19007}}
	if got := switchesOf(t, out, path); len(got) != len(want) || got[0] != want[0] || got[1] != want[1] || got[2] != want[2] || got[3] != want[3] {
		t.Fatalf("switches %v, want %v", got, want)
	}
	served, _ := unityasset.Unmask(out, path)
	b, err := readNodes(served)
	if err != nil || len(b.nodes) != 2 || len(b.nodes[0].data) != len(sf) || string(b.nodes[1].data) != "not a serialized file" {
		t.Fatalf("the bundle's files changed: %v", err)
	}
	if crc != crc32Of(append(bytes.Clone(b.nodes[0].data), b.nodes[1].data...)) {
		t.Fatal("the crc is not the served files'")
	}
	objects, order, _ := readObjects(b.nodes[0].data)
	if last := objects[len(objects)-1]; order.Uint32(last.body) != runVariationsMotion {
		t.Fatal("a script of another kind was changed")
	}

	// Nobody replaced in this map: nothing to serve.
	if out, _, n, err := withoutRunSwitches(raw, path, map[int32]bool{19012: true}); err != nil || n != 0 || out != nil {
		t.Fatalf("switched %d (%d bytes), %v; want nothing", n, len(out), err)
	}
}

// With the game files: every listed map has run switches, all of the run variations and none leading on, and
// "The Moon V"'s platform map is served without Yuzuki's.
func TestRealRunSwitches(t *testing.T) {
	dumpRevision(t)
	walkers := map[int32]bool{19007: true, 19008: true}
	total := 0
	for _, path := range runSwitchMaps {
		raw := readDumpBundle(t, strings.ReplaceAll(path, ")", "/"))
		found := switchesOf(t, raw, path)
		if len(found) == 0 {
			t.Errorf("%s has no run switches", path)
		}
		for _, s := range found {
			if s[1] != runVariationsMotion || !walkers[s[2]] {
				t.Errorf("%s: a switch of motion %d for actor object %d", path, s[1], s[2])
			}
		}
		out, _, n, err := withoutRunSwitches(raw, path, walkers)
		if err != nil || n != len(found) {
			t.Errorf("%s: switched %d of %d, %v", path, n, len(found), err)
			continue
		}
		for _, s := range switchesOf(t, out, path) {
			if s[1] != 0 {
				t.Errorf("%s: a switch of motion %d is left", path, s[1])
			}
		}
		total += n
	}
	t.Logf("%d run switches in %d maps", total, len(runSwitchMaps))

	const platform = "eventmap)main)0201007001020c"
	raw := readDumpBundle(t, strings.ReplaceAll(platform, ")", "/"))
	if _, _, n, err := withoutRunSwitches(raw, platform, map[int32]bool{19007: true}); err != nil || n != 1 {
		t.Fatalf("the platform's map: switched %d, %v; want Yuzuki's one", n, err)
	}
	if out, _, n, _ := withoutRunSwitches(raw, platform, map[int32]bool{19008: true}); n != 0 || out != nil {
		t.Fatalf("the platform's map: switched %d for Hina, who is not in it", n)
	}
}
