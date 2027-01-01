package translation

import (
	"bytes"
	"encoding/binary"
	"errors"
	"fmt"
	"hash/crc32"
	"math"
	"os"
	"slices"
	"sort"
	"strings"

	"lunar-tear/server/mobile/unityasset"
)

// What a stand-in's own walk does not have.
//
// The story sends its characters up ladders and down drops and then waits
// until they have done it. Kainé in Yurie's place stayed at the foot of the
// library's ladder and the story never went on (reincomp issue 64,
// 2027-01-01). Three things were missing there and a fourth below the drop in
// Rion and Yudil's story, each of which stops it alone:
//
//   - The moves. Every field-motion controller has the same states for the
//     body, but of the 34 families only five have a ladder's climb in them,
//     Yurie and 063y among them; Hina and Yuzuki, whose walk the guests
//     borrow, are not. So a stand-in's controller gets, for each state of the
//     body it leaves empty and the protagonist it stands in for fills, that
//     protagonist's clip: the copy at the model's size, which is made for
//     every clip anyway (motionclips.go). States that play something keep
//     what they play.
//   - What the game knows of the moves. Before a climb, a fall or a turn it
//     asks the walker's settings, 3d)actor)<family>001)setting)animation, how
//     long the move takes and how far it carries, and without an answer the
//     walker does not make it. A family without field motions has no answers
//     at all. So with a borrowed walk it gets its lender's, and with a
//     protagonist's clip that protagonist's.
//   - Silence. Thirteen of the story's maps wait until a character is in one
//     certain state and no other, and the controllers of Hina and Yuzuki
//     (alone) have a layer for the upper body whose resting state counts as
//     one more, always. So a stand-in's does not report it, unless who it
//     stands in for has it too.
//   - Room. The story's own models are 0.5 wide to a wall, most costumes 0.6
//     and some 1.2. Whoever jumps down in Yudil's place ends beside a wall and
//     was held 0.1 from the spot the story waits for them to reach. So a
//     stand-in is no wider than who it stands in for.

const (
	animatorControllerClass = 91
	bodyLayer               = "base."
	noClip                  = ^uint32(0)
	stateNodeBytes          = 1024 // more than one blend tree of one clip takes in the game's memory
)

// clipPointer names a clip as another bundle does: the bundle file that holds it, and the clip's path id there.
type clipPointer struct {
	file string // "CAB-…"
	id   int64
}

// controllerState is a state of a controller's body layer.
type controllerState struct {
	name  string
	clip  clipPointer // when it plays exactly one clip
	empty bool        // it plays nothing
	tree  []byte      // m_BlendTreeConstantIndexArray and m_BlendTreeConstantArray
	node  int         // where tree holds the clip's index
	play  []byte      // m_Speed … m_Mirror
	sets  uint32      // the length of m_BlendTreeConstantIndexArray

	treeAt, playAt int // where the object holds both
}

// controller is a controller bundle's file, read for its states.
type controller struct {
	object serializedObject
	order  binary.ByteOrder
	files  []string // the files it names, in its table's order
	states map[uint32]controllerState
	rests  map[uint32]int // the resting states of other layers that are reported: where each one's count of reporters is
	clips  int            // where m_AnimationClips has its count
	after  int            // where m_AnimationClips ends
	size   int            // where m_ControllerSize is
}

// arrayOf is the array node of a list field.
func arrayOf(tree []treeNode, n int) int {
	if n >= 0 && !tree[n].array {
		n = child(tree, n, 0)
	}
	if n < 0 || !tree[n].array {
		return -1
	}
	return n
}

// part is the element of o's array node n that starts at, as an object of its own.
func part(o serializedObject, n, at int) serializedObject {
	elem := n + 2
	tree := append([]treeNode(nil), o.tree[elem:o.tree[elem].nextSib]...)
	for i := range tree {
		tree[i].nextSib -= elem
	}
	return serializedObject{body: o.body[at:], tree: tree}
}

// parts are the elements of the list field called name.
func parts(o serializedObject, w *treeWalk, name string) (out []serializedObject, at []int, err error) {
	n := arrayOf(o.tree, named(o.tree, name))
	if n < 0 {
		return nil, nil, fmt.Errorf("the controller has no %s", name)
	}
	starts, ok := w.elems[n]
	if !ok {
		return nil, nil, fmt.Errorf("the controller's %s holds plain values", name)
	}
	for _, s := range starts {
		out = append(out, part(o, n, s))
	}
	return out, starts, nil
}

// serializedFiles reads the names of the files a format-21 serialized file refers to, and where their table starts
// and ends. It is the same walk as readObjects', carried on behind the objects.
func serializedFiles(sf []byte) (names []string, start, end int, err error) {
	_, order, objects, err := objectTable(sf)
	if err != nil {
		return nil, 0, 0, err
	}
	if len(objects) == 0 {
		return nil, 0, 0, errors.New("serialized file has no objects")
	}
	r := &byteReader{b: sf, p: objects[len(objects)-1].at + 12} // byte_start, byte_size, type index
	for i, scripts := 0, r.count(order, 12); i < scripts && r.err == nil; i++ {
		r.u32(order)
		r.align(4)
		r.u64(order)
	}
	start = r.p
	for i, files := 0, r.count(order, 22); i < files && r.err == nil; i++ {
		r.cstring()
		r.take(16 + 4) // guid, kind
		names = append(names, r.cstring())
	}
	if r.err != nil {
		return nil, 0, 0, r.err
	}
	return names, start, r.p, nil
}

func filePath(cab string) string { return "archive:/" + cab + "/" + cab }

// addSerializedFiles adds files to the ones sf refers to, behind those it has.
func addSerializedFiles(sf []byte, cabs []string) ([]byte, error) {
	dataOffset, order, _, err := objectTable(sf)
	if err != nil {
		return nil, err
	}
	names, start, end, err := serializedFiles(sf)
	if err != nil {
		return nil, err
	}
	var added bytes.Buffer
	for _, cab := range cabs {
		added.WriteByte(0)
		added.Write(make([]byte, 16+4))
		added.WriteString(filePath(cab) + "\x00")
	}
	const header = 20
	meta := int(binary.BigEndian.Uint32(sf))
	if header+meta < end || header+meta > dataOffset {
		return nil, errors.New("serialized file header is damaged")
	}
	out := bytes.Clone(sf[:end])
	order.PutUint32(out[start:], uint32(len(names)+len(cabs)))
	out = append(append(out, added.Bytes()...), sf[end:header+meta]...)
	binary.BigEndian.PutUint32(out, uint32(len(out)-header))
	out = append(out, make([]byte, (16-len(out)%16)%16)...)
	binary.BigEndian.PutUint32(out[12:], uint32(len(out)))
	out = append(out, sf[dataOffset:]...)
	binary.BigEndian.PutUint32(out[4:], uint32(len(out)))
	return out, nil
}

// readController reads the one controller of a serialized file.
func readController(sf []byte) (*controller, error) {
	objects, order, err := readObjects(sf)
	if err != nil {
		return nil, err
	}
	c := &controller{order: order, states: map[uint32]controllerState{}, rests: map[uint32]int{}}
	found := 0
	for _, o := range objects {
		if o.classID == animatorControllerClass {
			c.object = o
			found++
		}
	}
	if found != 1 {
		return nil, fmt.Errorf("%d controllers, want 1", found)
	}
	files, _, _, err := serializedFiles(sf)
	if err != nil {
		return nil, err
	}
	for _, f := range files {
		c.files = append(c.files, f[strings.LastIndexByte(f, '/')+1:])
	}
	o := c.object
	w, err := walkObject(o, order)
	if err != nil {
		return nil, err
	}
	clips := arrayOf(o.tree, named(o.tree, "m_AnimationClips"))
	size := named(o.tree, "m_ControllerSize")
	if clips < 0 || size < 0 {
		return nil, errors.New("the controller's fields are not where they should be")
	}
	c.clips, c.size = w.at[clips], w.at[size]
	pointers := w.elems[clips]
	c.after = c.clips + 4 + 12*len(pointers)

	names := map[uint32]string{}
	pairs, _, err := parts(o, w, "m_TOS")
	if err != nil {
		return nil, err
	}
	for _, p := range pairs {
		r := &byteReader{b: p.body}
		k := r.u32(order)
		names[k] = string(r.take(int(r.u32(order))))
	}

	machines, machineAt, err := parts(o, w, "m_StateMachineArray")
	if err != nil {
		return nil, err
	}
	for i, m := range machines {
		mw, err := walkObject(m, order)
		if err != nil {
			return nil, err
		}
		states, stateAt, err := parts(m, mw, "m_StateConstantArray")
		if err != nil {
			return nil, err
		}
		for k, s := range states {
			if err := c.readState(s, machineAt[i]+stateAt[k], names, pointers); err != nil {
				return nil, err
			}
		}
	}

	// m_StateMachineBehaviourRanges: (state, layer) and (first reporter, count of them)
	reporters, reporterAt, err := parts(o, w, "m_StateMachineBehaviourRanges")
	if err != nil {
		return nil, err
	}
	for i, r := range reporters {
		id := order.Uint32(r.body)
		_, resting := c.rests[id]
		if count := reporterAt[i] + 12; resting && order.Uint32(o.body[count:]) > 0 {
			c.rests[id] = count
		}
	}
	for id, count := range c.rests {
		if count == 0 {
			delete(c.rests, id)
		}
	}
	return c, nil
}

func (c *controller) readState(s serializedObject, at int, names map[uint32]string, pointers []int) error {
	w, err := walkObject(s, c.order)
	if err != nil {
		return err
	}
	// The state's own fields: its transitions and blend tree nodes have some of the same names.
	top := 0
	for child(s.tree, top, 0) >= 0 && child(s.tree, top, 1) < 0 {
		top = child(s.tree, top, 0)
	}
	field := func(name string) int {
		for n := child(s.tree, top, 0); n > 0 && n < s.tree[top].nextSib; n = s.tree[n].nextSib {
			if s.tree[n].name == name {
				return w.at[n]
			}
		}
		err = fmt.Errorf("the controller's states have no %s", name)
		return 0
	}
	index, trees, nameID, full := field("m_BlendTreeConstantIndexArray"), field("m_BlendTreeConstantArray"), field("m_NameID"), field("m_FullPathID")
	speed, mirror := field("m_Speed"), field("m_Mirror")
	if err != nil {
		return err
	}
	if !(index < trees && trees < nameID && nameID < full && full < speed && speed < mirror) {
		return errors.New("the controller's states are laid out another way")
	}
	id := c.order.Uint32(s.body[full:])
	name := names[id]
	empty := c.order.Uint32(s.body[trees:]) == 0
	if !strings.HasPrefix(name, bodyLayer) {
		if empty {
			c.rests[id] = 0
		}
		return nil
	}
	state := controllerState{
		name:   name,
		empty:  empty,
		sets:   c.order.Uint32(s.body[index:]),
		tree:   s.body[index:nameID],
		play:   s.body[speed : mirror+1],
		treeAt: at + index,
		playAt: at + speed,
	}
	if c.order.Uint32(s.body[trees:]) == 1 {
		blend, blendAt, err := parts(s, w, "m_BlendTreeConstantArray")
		if err != nil {
			return err
		}
		bw, err := walkObject(blend[0], c.order)
		if err != nil {
			return err
		}
		nodes, nodeAt, err := parts(blend[0], bw, "m_NodeArray")
		if err != nil {
			return err
		}
		if len(nodes) == 1 {
			nw, err := walkObject(nodes[0], c.order)
			if err != nil {
				return err
			}
			n := named(nodes[0].tree, "m_ClipID")
			if n < 0 {
				return errors.New("the controller's states name no clips")
			}
			state.node = blendAt[0] + nodeAt[0] + nw.at[n] - index
			if clip := c.order.Uint32(state.tree[state.node:]); clip != noClip && int(clip) < len(pointers) {
				p := c.object.body[pointers[clip]:]
				if file := int(int32(c.order.Uint32(p))); file > 0 && file <= len(c.files) {
					state.clip = clipPointer{c.files[file-1], int64(c.order.Uint64(p[4:]))}
				}
			}
		}
	}
	c.states[id] = state
	return nil
}

// gapFill is a state of a stand-in's controller that is to play a clip, and how.
type gapFill struct {
	state uint32
	from  controllerState // as the protagonist's controller has it
	clip  clipPointer     // the clip's copy at the stand-in's size
	copy  copiedClip
}

// copiedClip is a protagonist's clip's copy at a stand-in's size.
type copiedClip struct {
	file   string // "CAB-…"
	number uint64 // in the list
	donor  string // "ch025": whose clip it is
	move   string // "climbup_01_lp", as the settings name it
}

// gapsOf are the body's states own leaves empty and protagonist plays one clip in. copied has the clips' copies by the
// clips' files: a clip without a copy fills nothing.
func gapsOf(own, protagonist *controller, copied map[string]copiedClip, taken map[uint32]bool) (fills []gapFill) {
	for id, s := range own.states {
		from, ok := protagonist.states[id]
		if !ok || !s.empty || from.clip.file == "" || from.sets != s.sets || taken[id] {
			continue
		}
		if c, ok := copied[from.clip.file]; ok {
			taken[id] = true
			fills = append(fills, gapFill{id, from, clipPointer{c.file, from.clip.id}, c})
		}
	}
	sort.Slice(fills, func(i, j int) bool { return fills[i].state < fills[j].state }) // the same build from the same files
	return fills
}

// restsOf are the resting states own reports and protagonist does not have.
func restsOf(own, protagonist *controller) (rests []uint32) {
	for id := range own.rests {
		if _, ok := protagonist.rests[id]; !ok {
			rests = append(rests, id)
		}
	}
	return rests
}

// fitController has the controller of a serialized file play fills and keep silent about rests.
func fitController(sf []byte, fills []gapFill, rests []uint32) ([]byte, error) {
	c, err := readController(sf)
	if err != nil {
		return nil, err
	}
	known := map[string]int{}
	for i, f := range c.files {
		known[f] = i + 1
	}
	var files []string
	var pointers bytes.Buffer
	o, at := c.object, c.order
	count := at.Uint32(o.body[c.clips:])
	type change struct {
		from, to int
		bytes    []byte
	}
	var changes []change
	for i, f := range fills {
		own, ok := c.states[f.state]
		if !ok || !own.empty {
			return nil, fmt.Errorf("state %08x is not empty", f.state)
		}
		file, ok := known[f.clip.file]
		if !ok {
			files = append(files, f.clip.file)
			file = len(c.files) + len(files)
			known[f.clip.file] = file
		}
		binary.Write(&pointers, at, int32(file))
		binary.Write(&pointers, at, f.clip.id)
		tree := bytes.Clone(f.from.tree)
		at.PutUint32(tree[f.from.node:], count+uint32(i))
		changes = append(changes, change{own.treeAt, own.treeAt + len(own.tree), tree}, change{own.playAt, own.playAt + len(own.play), f.from.play})
	}
	word := func(v uint32) []byte {
		b := make([]byte, 4)
		at.PutUint32(b, v)
		return b
	}
	changes = append(changes,
		change{c.size, c.size + 4, word(at.Uint32(o.body[c.size:]) + uint32(len(fills)*stateNodeBytes))},
		change{c.clips, c.clips + 4, word(count + uint32(len(fills)))},
		change{c.after, c.after, pointers.Bytes()})
	for _, id := range rests {
		if at, ok := c.rests[id]; ok {
			changes = append(changes, change{at, at + 4, word(0)})
		}
	}
	sort.Slice(changes, func(i, j int) bool { return changes[i].from < changes[j].from })

	sf, n, err := rewriteObjects(sf, animatorControllerClass, func(body []byte, _ binary.ByteOrder) ([]byte, error) {
		var out []byte
		p := 0
		for _, c := range changes {
			if c.from < p {
				return nil, errors.New("the controller's fields overlap")
			}
			out = append(append(out, body[p:c.from]...), c.bytes...)
			p = c.to
		}
		return append(out, body[p:]...), nil
	})
	if err != nil || n != 1 {
		return nil, errors.Join(err, fmt.Errorf("%d controllers", n))
	}
	if len(fills) == 0 {
		return sf, nil
	}
	// The bundle's record lists what the game loads with the controller.
	sf, n, err = rewriteObjects(sf, assetBundleClass, func(body []byte, order binary.ByteOrder) ([]byte, error) {
		return preloadClips(body, order, pointers.Bytes())
	})
	if err != nil || n != 1 {
		return nil, errors.Join(err, fmt.Errorf("%d bundle records", n))
	}
	return addSerializedFiles(sf, files)
}

// preloadClips adds clips (12 bytes each) to an AssetBundle object that lists one asset (renameAssetBundle has its layout).
func preloadClips(body []byte, order binary.ByteOrder, clips []byte) ([]byte, error) {
	r := &byteReader{b: body}
	r.take(int(r.u32(order)))
	r.align(4)
	countAt := r.p
	preload := r.count(order, 12)
	r.take(preload * 12)
	end := r.p
	paths := r.count(order, 24)
	r.take(int(r.u32(order)))
	r.align(4)
	first := int(r.u32(order))
	sizeAt := r.p
	size := int(r.u32(order))
	if r.err != nil || paths != 1 || first+size != preload {
		return nil, errors.New("the bundle's record is not a lone controller's")
	}
	out := bytes.Clone(body[:end])
	order.PutUint32(out[countAt:], uint32(preload+len(clips)/12))
	out = append(append(out, clips...), body[end:]...)
	order.PutUint32(out[sizeAt+len(clips):], uint32(size+len(clips)/12))
	return out, nil
}

// loneFile reads a bundle of one file, masked as path.
func loneFile(raw []byte, path string) (*nodeBundle, error) {
	plain, err := unityasset.Unmask(raw, path)
	if err != nil {
		return nil, err
	}
	b, err := readNodes(plain)
	if err == nil && len(b.nodes) != 1 {
		err = fmt.Errorf("bundle has %d files, want 1", len(b.nodes))
	}
	return b, err
}

// controllerOf reads the controller of a bundle masked as path.
func controllerOf(raw []byte, path string) (*controller, error) {
	b, err := loneFile(raw, path)
	if err != nil {
		return nil, err
	}
	return readController(b.nodes[0].data)
}

// settingPath is what the game knows of a family's moves apart from the clips themselves.
func settingPath(family string) string { return "3d)actor)" + family + "001)setting)animation" }

// fieldMoves are a family's moves on the story's maps (CageMetadata): each one's name, how long it takes and how far
// it carries.
type fieldMoves struct {
	moves      []fieldMove
	start, end int // the list in the object, its count included
}

type fieldMove struct {
	name string
	data []byte // the whole record; it refers to nothing outside itself
}

func readFieldMoves(sf []byte) (*fieldMoves, error) {
	objects, order, err := readObjects(sf)
	if err != nil {
		return nil, err
	}
	for _, o := range objects {
		field := named(o.tree, "CageMetadata")
		if o.classID != scriptClass || field < 0 {
			continue
		}
		w, err := walkObject(o, order)
		if err != nil {
			return nil, err
		}
		list, next := arrayOf(o.tree, field), o.tree[field].nextSib
		starts, ok := w.elems[list]
		if !ok || next >= len(o.tree) || o.tree[next].name != "BattleMetadata" {
			return nil, errors.New("the settings are laid out another way")
		}
		m := &fieldMoves{start: w.at[list], end: w.at[next]}
		for i, at := range starts {
			end := m.end
			if i+1 < len(starts) {
				end = starts[i+1]
			}
			r := &byteReader{b: o.body[at:end]}
			name := string(r.take(int(r.u32(order))))
			if r.err != nil {
				return nil, r.err
			}
			m.moves = append(m.moves, fieldMove{name, o.body[at:end]})
		}
		return m, nil
	}
	return nil, errors.New("no settings in the file")
}

// withFieldMoves is family's settings (raw, masked as path) with moves in place of what it says of them, if anything.
// crc is list.bin's.
func withFieldMoves(raw []byte, path string, moves []fieldMove) (out []byte, crc uint32, err error) {
	b, err := loneFile(raw, path)
	if err != nil {
		return nil, 0, err
	}
	own, err := readFieldMoves(b.nodes[0].data)
	if err != nil {
		return nil, 0, err
	}
	all := slices.DeleteFunc(slices.Clone(own.moves), func(m fieldMove) bool {
		return slices.ContainsFunc(moves, func(n fieldMove) bool { return n.name == m.name })
	})
	all = append(all, moves...)
	data, n, err := rewriteObjects(b.nodes[0].data, scriptClass, func(body []byte, order binary.ByteOrder) ([]byte, error) {
		list := make([]byte, 4)
		order.PutUint32(list, uint32(len(all)))
		for _, m := range all {
			list = append(list, m.data...)
		}
		return slices.Concat(body[:own.start], list, body[own.end:]), nil
	})
	if err != nil || n != 1 {
		return nil, 0, errors.Join(err, fmt.Errorf("%d settings, want 1", n))
	}
	b.nodes[0].data = data
	return maskedLike(raw, b, path, data)
}

// withMovesOf is the settings of family, which moves with walk's controller and was given fills: what the settings of
// each clip's own family say of it. The clips' copies carry the walker as far as the clips do (only the hips are
// scaled), so it holds for them as it is.
func withMovesOf(assets, family, walk string, fills []gapFill) ([]byte, uint32, error) {
	read := func(family string) ([]byte, error) { return os.ReadFile(bannerBundlePath(assets, settingPath(family))) }
	known := map[string][]fieldMove{}
	movesOf := func(family string) ([]fieldMove, error) {
		if m, ok := known[family]; ok {
			return m, nil
		}
		raw, err := read(family)
		if err != nil {
			return nil, err
		}
		b, err := loneFile(raw, settingPath(family))
		if err != nil {
			return nil, err
		}
		m, err := readFieldMoves(b.nodes[0].data)
		if err != nil {
			return nil, err
		}
		known[family] = m.moves
		return m.moves, nil
	}
	var moves []fieldMove
	add := func(family string, wanted func(name string) bool) error {
		from, err := movesOf(family)
		for _, m := range from {
			if wanted(m.name) && !slices.ContainsFunc(moves, func(n fieldMove) bool { return n.name == m.name }) {
				moves = append(moves, m)
			}
		}
		return err
	}
	for _, f := range fills {
		if err := add(f.copy.donor, func(name string) bool { return name == f.copy.move }); err != nil {
			return nil, 0, err
		}
	}
	if walk != family {
		if err := add(walk, func(string) bool { return true }); err != nil {
			return nil, 0, err
		}
	}
	raw, err := read(family)
	if err != nil {
		return nil, 0, err
	}
	return withFieldMoves(raw, settingPath(family), moves)
}

// bodyPath is what the game knows of a model's body: its height, and how wide it is to walls and other bodies.
func bodyPath(model string) string { return "3d)actor)" + model + ")setting)behaviour" }

// storyLooks are the models of a family the story shows its protagonists as (m_actor_object): the first seasons', and
// the third's and later ones. The others it shows, 012 to 019, are monsters.
var storyLooks = []string{"001", "050", "051", "052", "053"}

// bodyWidth reads the width of the one body of a serialized file, and where the object has it.
func bodyWidth(sf []byte) (width float32, at int, err error) {
	objects, order, err := readObjects(sf)
	if err != nil {
		return 0, 0, err
	}
	for _, o := range objects {
		field := named(o.tree, "CapsuleRadius")
		if o.classID != scriptClass || field < 0 {
			continue
		}
		w, err := walkObject(o, order)
		if err != nil {
			return 0, 0, err
		}
		at = w.at[field]
		return math.Float32frombits(order.Uint32(o.body[at:])), at, nil
	}
	return 0, 0, errors.New("no body in the file")
}

// withBodyWidth is a model's body (raw, masked as path) with another width. crc is list.bin's.
func withBodyWidth(raw []byte, path string, width float32) (out []byte, crc uint32, err error) {
	b, err := loneFile(raw, path)
	if err != nil {
		return nil, 0, err
	}
	_, at, err := bodyWidth(b.nodes[0].data)
	if err != nil {
		return nil, 0, err
	}
	data, n, err := rewriteObjects(b.nodes[0].data, scriptClass, func(body []byte, order binary.ByteOrder) ([]byte, error) {
		body = bytes.Clone(body)
		order.PutUint32(body[at:], math.Float32bits(width))
		return body, nil
	})
	if err != nil || n != 1 {
		return nil, 0, errors.Join(err, fmt.Errorf("%d bodies, want 1", n))
	}
	b.nodes[0].data = data
	return maskedLike(raw, b, path, data)
}

// maskedLike is b as a bundle masked as path, the way raw is, and the checksum of its one file.
func maskedLike(raw []byte, b *nodeBundle, path string, data []byte) ([]byte, uint32, error) {
	bundle, err := writeNodes(b)
	if err != nil {
		return nil, 0, err
	}
	marker := raw[0]
	if marker != 0x31 && marker != 0x32 {
		marker = 0x32
	}
	return Mask(bundle, path, marker), crc32.ChecksumIEEE(data), nil
}

// standInBodies are the models of the wants for a body alone, sorted, and the families each stands in for.
func standInBodies(wants []Motion) (models []string, donors map[string][]string) {
	donors = map[string][]string{}
	for _, w := range wants {
		if w.bodyAlone() && !slices.Contains(donors[w.Model], w.Donor) {
			donors[w.Model] = append(donors[w.Model], w.Donor)
		}
	}
	for model, d := range donors {
		models = append(models, model)
		sort.Strings(d)
	}
	sort.Strings(models)
	return models, donors
}

// narrowed is the body of model as wide as the narrowest the story shows any of donors as, or nil when it is no wider
// than that. known says which bodies the game has.
func narrowed(assets, model string, donors []string, known func(path string) bool) (out []byte, crc uint32, err error) {
	read := func(path string) ([]byte, float32, error) {
		raw, err := os.ReadFile(bannerBundlePath(assets, path))
		if err != nil {
			return nil, 0, err
		}
		b, err := loneFile(raw, path)
		if err != nil {
			return nil, 0, err
		}
		width, _, err := bodyWidth(b.nodes[0].data)
		return raw, width, err
	}
	raw, own, err := read(bodyPath(model))
	if err != nil {
		return nil, 0, err
	}
	width := own
	for _, donor := range donors {
		for _, look := range storyLooks {
			path := bodyPath(donor + look)
			if !known(path) {
				continue
			}
			_, theirs, err := read(path)
			if err != nil {
				return nil, 0, err
			}
			if theirs > 0 {
				width = min(width, theirs)
			}
		}
	}
	if width == own {
		return nil, 0, nil
	}
	return withBodyWidth(raw, bodyPath(model), width)
}
