package translation

import (
	"encoding/binary"
	"errors"
	"fmt"
)

// The game's bundles carry the layout of each object class (a type tree), so
// an object's fields are found by walking it rather than by fixed offsets.

type treeNode struct {
	level   int
	array   bool
	size    int // bytes of a leaf, -1 for a node with children
	align   bool
	name    string // "" for a name from Unity's own table, which is not needed here
	nextSib int    // index of the node after this one's subtree
}

type serializedObject struct {
	pathID  int64
	classID int32
	body    []byte // within the serialized file: changing it changes the file
	tree    []treeNode
}

// readObjects reads a format-21 serialized file's objects with their type trees.
func readObjects(sf []byte) ([]serializedObject, binary.ByteOrder, error) {
	be := binary.BigEndian
	r := &byteReader{b: sf}
	r.u32(be)
	r.u32(be)
	format := r.u32(be)
	dataOffset := int(r.u32(be))
	if r.err == nil && format != 21 {
		return nil, nil, fmt.Errorf("serialized file format %d is not supported", format)
	}
	var order binary.ByteOrder = be
	if b := r.take(4); b != nil && b[0] == 0 {
		order = binary.LittleEndian
	}
	if r.err != nil || dataOffset < r.p || dataOffset > len(sf) {
		return nil, nil, errors.New("serialized file header is damaged")
	}
	r.cstring()
	r.u32(order)
	if r.u8() == 0 {
		return nil, nil, errors.New("serialized file has no type trees")
	}
	type class struct {
		id   int32
		tree []treeNode
	}
	classes := make([]class, r.count(order, 23))
	for i := range classes {
		if r.err != nil {
			break
		}
		classes[i].id = int32(r.u32(order))
		r.take(1)
		r.u16(order)
		if classes[i].id == 114 {
			r.take(16)
		}
		r.take(16)
		nodes, strings := r.count(order, 32), int(r.u32(order))
		raw := r.take(nodes * 32)
		names := r.take(strings)
		r.take(int(r.u32(order)) * 4)
		if r.err != nil {
			break
		}
		tree := make([]treeNode, nodes)
		for n := range tree {
			e := raw[n*32:]
			tree[n] = treeNode{level: int(e[2]), array: e[3]&1 != 0, size: int(int32(order.Uint32(e[12:]))), align: order.Uint32(e[20:])&0x4000 != 0}
			if off := order.Uint32(e[8:]); off&0x80000000 == 0 && int(off) < len(names) {
				end := int(off)
				for end < len(names) && names[end] != 0 {
					end++
				}
				tree[n].name = string(names[off:end])
			}
		}
		for n := range tree {
			next := n + 1
			for next < nodes && tree[next].level > tree[n].level {
				next++
			}
			tree[n].nextSib = next
		}
		classes[i].tree = tree
	}
	objects := make([]serializedObject, r.count(order, 20))
	for i := range objects {
		if r.err != nil {
			break
		}
		r.align(4)
		pathID := int64(r.u64(order))
		start, size := int(r.u32(order)), int(r.u32(order))
		typeIndex := int(int32(r.u32(order)))
		if r.err != nil {
			break
		}
		if typeIndex < 0 || typeIndex >= len(classes) || start < 0 || size < 0 || start > len(sf)-dataOffset || size > len(sf)-dataOffset-start {
			return nil, nil, errors.New("object outside the serialized file")
		}
		objects[i] = serializedObject{pathID: pathID, classID: classes[typeIndex].id, body: sf[dataOffset+start : dataOffset+start+size], tree: classes[typeIndex].tree}
	}
	if r.err != nil {
		return nil, nil, r.err
	}
	return objects, order, nil
}

// treeWalk is where an object's fields are: at[n] is the offset of node n (as
// last read), arrays[n] the data offset and length of array node n whose
// elements are plain values, and elems[n] the offset of each element of array
// node n whose elements are structures.
type treeWalk struct {
	at     map[int]int
	arrays map[int][2]int
	elems  map[int][]int
}

func walkObject(o serializedObject, order binary.ByteOrder) (*treeWalk, error) {
	w := &treeWalk{at: map[int]int{}, arrays: map[int][2]int{}, elems: map[int][]int{}}
	if len(o.tree) == 0 {
		return nil, errors.New("object has no type tree")
	}
	pos, steps := 0, 0
	var read func(n int) error
	read = func(n int) error {
		if steps++; steps > 4<<20 {
			return errors.New("object is too large to walk")
		}
		node := o.tree[n]
		w.at[n] = pos
		switch {
		case node.array:
			size, elem := n+1, n+2
			if elem >= node.nextSib || o.tree[size].nextSib != elem || pos+4 > len(o.body) {
				return errors.New("damaged array in the type tree")
			}
			count := int(order.Uint32(o.body[pos:]))
			pos += 4
			if count < 0 || count > len(o.body) {
				return errors.New("array past the object")
			}
			if e := o.tree[elem]; e.nextSib == elem+1 && e.size > 0 && !e.align {
				w.arrays[n] = [2]int{pos, count}
				pos += count * e.size
			} else {
				starts := make([]int, 0, count)
				for i := 0; i < count; i++ {
					starts = append(starts, pos)
					if err := read(elem); err != nil {
						return err
					}
				}
				w.elems[n] = starts
			}
		case node.nextSib == n+1:
			if node.size < 0 {
				return errors.New("a field without a size in the type tree")
			}
			pos += node.size
		default:
			for c := n + 1; c < node.nextSib; c = o.tree[c].nextSib {
				if err := read(c); err != nil {
					return err
				}
			}
		}
		if node.align {
			pos = (pos + 3) / 4 * 4
		}
		if pos > len(o.body) {
			return errors.New("field past the object")
		}
		return nil
	}
	if err := read(0); err != nil {
		return nil, err
	}
	return w, nil
}

// child is the index of node n's k-th field (0-based), or -1.
func child(tree []treeNode, n, k int) int {
	if n < 0 || n >= len(tree) {
		return -1
	}
	for c := n + 1; c < tree[n].nextSib; c = tree[c].nextSib {
		if k == 0 {
			return c
		}
		k--
	}
	return -1
}

// named is the index of the first node called name, or -1.
func named(tree []treeNode, name string) int {
	for i, n := range tree {
		if n.name == name {
			return i
		}
	}
	return -1
}
