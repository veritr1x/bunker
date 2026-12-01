package translation

import (
	"bytes"
	"crypto/md5"
	"encoding/binary"
	"encoding/hex"
	"errors"
	"fmt"
	"hash/crc32"
	"math"
	"strings"

	"lunar-tear/server/mobile/unityasset"
)

// Borrowed field motions at the model's own size.
//
// A motion clip turns the bones and moves the hips (root/center), whose height
// above the ground is the character's leg length. Played as they are on a
// taller model, the donor's clips hold its hips at the donor's height: the
// model sinks and stands with bent knees. Some clips (the Cage girl's) also
// place and scale every other bone, which gives any model her limbs: 2P came
// out child-sized (2026-12-01). So a model that plays another character's
// clips gets its own copies of them: the hips' movement scaled by the two
// models' hip heights at rest, and every other bone only turned, so it keeps
// the place and size the model gives it. And only the body's own bones are
// turned: the bones of skirts, hair and ribbons, which the game swings by
// itself, and the helpers under the limbs (sub_…) are left alone. A clip holds
// them as its own character's clothes hang, and where the model has bones of
// the same names that held 2P's skirt out stiffly to one side (2026-12-01).

const (
	gameObjectClass    = 1
	transformClass     = 4
	animationClipClass = 74
	hipBone            = "center" // root/center in every character's skeleton
	hipPath            = "root/center"
	positionAttribute  = 1
	scaleAttribute     = 3
	noBone             = 0xB0B0B0B0 // a path no skeleton has
	minHipScale        = 0.005      // a smaller difference is not worth a copy of every clip
	personaPath        = "root/persona"
)

func skeletonPath(model string) string { return "3d)actor)" + model + ")mesh)sk_" + model }

// helperBone: a bone a clip of another character must not move (see above):
// any but the body's own, which every character's skeleton names alike.
func helperBone(name string) bool {
	if bodyBones[name] {
		return false
	}
	for _, prefix := range []string{"spine", "left_hand", "right_hand", "pos_"} { // the spine, the fingers, where weapons and effects go
		if strings.HasPrefix(name, prefix) {
			return false
		}
	}
	return true
}

var bodyBones = map[string]bool{
	"root": true, "center": true, "hip": true, "neck": true, "head": true,
	"left_shoulder": true, "left_arm": true, "left_forearm": true, "left_upleg": true, "left_leg": true, "left_foot": true, "left_toe": true,
	"right_shoulder": true, "right_arm": true, "right_forearm": true, "right_upleg": true, "right_leg": true, "right_foot": true, "right_toe": true,
}

// skeleton is what fitting a clip needs of a model, from its skeleton bundle
// (masked as path): the rest height of its hips, and its helper bones as
// clips name them (the checksum of the bone's path below the skeleton).
func skeleton(raw []byte, path string) (hips float64, helpers map[uint32]bool, err error) {
	hips, err = hipHeight(raw, path)
	if err != nil {
		return 0, nil, err
	}
	plain, _ := unityasset.Unmask(raw, path)
	b, _ := readNodes(plain)
	objects, order, err := readObjects(b.nodes[0].data)
	if err != nil {
		return 0, nil, err
	}
	names := map[int64]string{} // GameObject -> its name
	type bone struct{ object, father int64 }
	bones := map[int64]bone{} // Transform -> its GameObject and the Transform above it
	for _, o := range objects {
		if o.classID != gameObjectClass && o.classID != transformClass {
			continue
		}
		w, err := walkObject(o, order)
		if err != nil {
			return 0, nil, err
		}
		if o.classID == gameObjectClass {
			if a, ok := w.arrays[child(o.tree, child(o.tree, 0, 2), 0)]; ok {
				names[o.pathID] = string(o.body[a[0] : a[0]+a[1]])
			}
			continue
		}
		owner, father := child(o.tree, 0, 0), child(o.tree, 0, 5) // m_GameObject … m_Children, m_Father
		if owner < 0 || father < 0 || w.at[owner]+12 > len(o.body) || w.at[father]+12 > len(o.body) {
			return 0, nil, errors.New("unreadable Transform")
		}
		bones[o.pathID] = bone{int64(order.Uint64(o.body[w.at[owner]+4:])), int64(order.Uint64(o.body[w.at[father]+4:]))}
	}
	helpers = map[uint32]bool{}
	for _, b := range bones {
		if !helperBone(names[b.object]) {
			continue
		}
		path := names[b.object]
		for up, steps := bones[b.father], 0; steps < 64; up, steps = bones[up.father], steps+1 {
			if _, above := bones[up.father]; !above {
				break // up is the skeleton itself, which a clip's paths start below
			}
			path = names[up.object] + "/" + path
		}
		helpers[crc32.ChecksumIEEE([]byte(path))] = true
	}
	return hips, helpers, nil
}

// hipHeight is the rest height of a model's hips, from its skeleton bundle (masked as path).
func hipHeight(raw []byte, path string) (float64, error) {
	plain, err := unityasset.Unmask(raw, path)
	if err != nil {
		return 0, err
	}
	b, err := readNodes(plain)
	if err != nil || len(b.nodes) == 0 {
		return 0, errors.Join(err, errors.New("no skeleton file"))
	}
	objects, order, err := readObjects(b.nodes[0].data)
	if err != nil {
		return 0, err
	}
	var hip int64
	found := false
	for _, o := range objects {
		if o.classID != gameObjectClass {
			continue
		}
		w, err := walkObject(o, order)
		if err != nil {
			return 0, err
		}
		// m_Component, m_Layer, m_Name: a string is an array of characters
		if a, ok := w.arrays[child(o.tree, child(o.tree, 0, 2), 0)]; ok && string(o.body[a[0]:a[0]+a[1]]) == hipBone {
			hip, found = o.pathID, true
			break
		}
	}
	if !found {
		return 0, fmt.Errorf("no %s bone", hipBone)
	}
	for _, o := range objects {
		if o.classID != transformClass {
			continue
		}
		w, err := walkObject(o, order)
		if err != nil {
			return 0, err
		}
		owner, position := child(o.tree, 0, 0), child(o.tree, 0, 2) // m_GameObject, m_LocalRotation, m_LocalPosition
		if owner < 0 || position < 0 || w.at[owner]+12 > len(o.body) || w.at[position]+12 > len(o.body) {
			return 0, errors.New("unreadable Transform")
		}
		if int64(order.Uint64(o.body[w.at[owner]+4:])) == hip {
			y := float64(math.Float32frombits(order.Uint32(o.body[w.at[position]+4:])))
			if y <= 0 || math.IsNaN(y) || math.IsInf(y, 0) {
				return 0, fmt.Errorf("hip height %v", y)
			}
			return y, nil
		}
	}
	return 0, fmt.Errorf("the %s bone has no place", hipBone)
}

// fitClip fits an AnimationClip object to another model, in place: the hips'
// movement is multiplied by ratio, and the curves that place or scale any
// other bone are let go (their binding is pointed at a bone no model has, so
// the game plays them on nothing). It reports the hips' curves scaled and the
// bindings let go. A clip keeps its curves in three stores, in this order:
// streamed (keys with cubic coefficients), dense (a sample per frame) and
// constant; a binding names what each run of curves moves.
// helpers are the model's helper bones, let go in every way.
func fitClip(o serializedObject, order binary.ByteOrder, ratio float32, helpers map[uint32]bool) (curves, freed int, err error) {
	curves, err = scaleHips(o, order, ratio, helpers, &freed)
	return curves, freed, err
}

func scaleHips(o serializedObject, order binary.ByteOrder, ratio float32, helpers map[uint32]bool, freed *int) (curves int, err error) {
	w, err := walkObject(o, order)
	if err != nil {
		return 0, err
	}
	array := func(vector int) ([2]int, bool) { a, ok := w.arrays[child(o.tree, vector, 0)]; return a, ok }
	streamedNode, denseNode, constantNode := named(o.tree, "m_StreamedClip"), named(o.tree, "m_DenseClip"), named(o.tree, "m_ConstantClip")
	streamed, ok1 := array(child(o.tree, streamedNode, 0))
	dense, ok2 := array(child(o.tree, denseNode, 4))
	constant, ok3 := array(child(o.tree, constantNode, 0))
	bindings, ok4 := w.elems[child(o.tree, named(o.tree, "genericBindings"), 0)]
	if !ok1 || !ok2 || !ok3 || (!ok4 && named(o.tree, "genericBindings") < 0) {
		return 0, errors.New("the clip's curves were not found")
	}
	u32 := func(at int) uint32 { return order.Uint32(o.body[at:]) }
	streamedCurves := int(u32(w.at[child(o.tree, streamedNode, 1)]))
	denseFrames, denseCurves := int(u32(w.at[child(o.tree, denseNode, 0)])), int(u32(w.at[child(o.tree, denseNode, 1)]))
	if denseFrames < 0 || denseCurves < 0 || denseFrames*denseCurves != dense[1] {
		return 0, errors.New("the clip's dense curves are damaged")
	}
	scale := func(at int) {
		order.PutUint32(o.body[at:], math.Float32bits(math.Float32frombits(u32(at))*ratio))
	}
	hips := crc32.ChecksumIEEE([]byte(hipPath))
	keep := map[uint32]bool{hips: true, crc32.ChecksumIEEE([]byte("root")): true, 0: true} // the skeleton itself, its root and the hips move as the clip says
	wanted := map[int]bool{}                                                               // curve indexes of the hips' position
	index := 0
	for _, at := range bindings {
		if at+24 > len(o.body) {
			return 0, errors.New("unreadable curve binding")
		}
		path, attribute, typeID := u32(at), u32(at+4), int32(u32(at+20))
		size := 1
		if typeID == transformClass {
			switch attribute {
			case 2:
				size = 4 // a rotation
			case 1, 3, 4:
				size = 3
			}
		}
		if typeID == transformClass && attribute == positionAttribute && path == hips {
			for i := 0; i < 3; i++ {
				wanted[index+i] = true
			}
		}
		if typeID == transformClass && path != noBone && (helpers[path] || (attribute == positionAttribute || attribute == scaleAttribute) && !keep[path]) {
			order.PutUint32(o.body[at:], noBone)
			if freed != nil {
				*freed++
			}
		}
		index += size
	}
	if len(wanted) == 0 || ratio == 1 {
		return len(wanted), nil
	}
	// Streamed: frames of (time, key count, keys of (curve, four coefficients)).
	for p, end := 0, streamed[1]; p < end; {
		if p+2 > end {
			return 0, errors.New("the clip's streamed curves are damaged")
		}
		keys := int(u32(streamed[0] + (p+1)*4))
		p += 2
		if keys < 0 || keys > (end-p)/5 {
			return 0, errors.New("the clip's streamed curves are damaged")
		}
		for k := 0; k < keys; k, p = k+1, p+5 {
			if wanted[int(u32(streamed[0]+p*4))] {
				for c := 1; c <= 4; c++ {
					scale(streamed[0] + (p+c)*4)
				}
			}
		}
	}
	for curve := range wanted {
		switch {
		case curve < streamedCurves:
		case curve < streamedCurves+denseCurves:
			for f := 0; f < denseFrames; f++ {
				scale(dense[0] + (f*denseCurves+curve-streamedCurves)*4)
			}
		case curve-streamedCurves-denseCurves < constant[1]:
			scale(constant[0] + (curve-streamedCurves-denseCurves)*4)
		default:
			return 0, errors.New("a curve past the clip's stores")
		}
	}
	return len(wanted), nil
}

// holdAtNoSize is an AnimationClip object with one more curve: the bone named
// by path (as clips name bones) held at scale 0 for the whole clip. The curve
// is a constant one, added as the last binding and the last three constants,
// which is the order a clip counts its curves in.
func holdAtNoSize(o serializedObject, order binary.ByteOrder, path uint32) ([]byte, error) {
	w, err := walkObject(o, order)
	if err != nil {
		return nil, err
	}
	constantArray := child(o.tree, child(o.tree, named(o.tree, "m_ConstantClip"), 0), 0)
	deltaArray := child(o.tree, named(o.tree, "m_ValueArrayDelta"), 0)
	bindingArray := child(o.tree, named(o.tree, "genericBindings"), 0)
	constant, ok1 := w.arrays[constantArray]
	deltas, ok2 := w.elems[deltaArray]
	bindings, ok3 := w.elems[bindingArray]
	if !ok1 || !ok2 || !ok3 || len(deltas) == 0 || len(bindings) < 2 {
		return nil, errors.New("the clip's curves were not found")
	}
	const deltaSize = 8 // m_Start, m_Stop
	bindingSize := bindings[1] - bindings[0]
	template := -1 // a binding of a bone's place, size or turn, to copy the fields a Transform binding has
	for _, at := range bindings {
		if at+bindingSize <= len(o.body) && int32(order.Uint32(o.body[at+20:])) == transformClass {
			template = at
			break
		}
	}
	if bindingSize < 24 || template < 0 {
		return nil, errors.New("unreadable curve binding")
	}
	binding := bytes.Clone(o.body[template : template+bindingSize])
	order.PutUint32(binding, path)
	order.PutUint32(binding[4:], scaleAttribute)
	body := bytes.Clone(o.body)
	add := func(at int, n uint32) { order.PutUint32(body[at:], order.Uint32(body[at:])+n) }
	add(w.at[constantArray], 3)
	add(w.at[deltaArray], 3)
	add(w.at[bindingArray], 1)
	if size := named(o.tree, "m_MuscleClipSize"); size >= 0 {
		add(w.at[size], 3*4+3*deltaSize)
	}
	// The three places grow in the order they lie in the object: the constants, the deltas, the bindings.
	cuts := []struct {
		at   int
		more []byte
	}{
		{constant[0] + constant[1]*4, make([]byte, 3*4)},
		{deltas[len(deltas)-1] + deltaSize, make([]byte, 3*deltaSize)},
		{bindings[len(bindings)-1] + bindingSize, binding},
	}
	out, from := make([]byte, 0, len(body)+64), 0
	for _, c := range cuts {
		if c.at < from || c.at > len(body) {
			return nil, errors.New("the clip's curves are not where they should be")
		}
		out = append(append(out, body[from:c.at]...), c.more...)
		from = c.at
	}
	return append(out, body[from:]...), nil
}

// buildScaledClip is a donor's clip bundle (raw, masked as donorPath) for
// another family: masked as path, named for it, its hips' movement scaled by
// ratio. oldCAB and newCAB are the names of the bundle's file before and
// after, which the controller that plays the clip names it by.
// A clip that fits the model as it is gives errNoHips, unless always is set:
// then it is copied as it is (a gesture the game data names by the copy's name).
func buildScaledClip(raw []byte, donorPath, path string, ratio float32, helpers map[uint32]bool, always bool) (out []byte, crc uint32, oldCAB, newCAB string, err error) {
	plain, err := unityasset.Unmask(raw, donorPath)
	if err != nil {
		return nil, 0, "", "", err
	}
	b, err := readNodes(plain)
	if err != nil {
		return nil, 0, "", "", err
	}
	if len(b.nodes) != 1 {
		return nil, 0, "", "", fmt.Errorf("bundle has %d files, want 1", len(b.nodes))
	}
	data := bytes.Clone(b.nodes[0].data)
	objects, order, err := readObjects(data)
	if err != nil {
		return nil, 0, "", "", err
	}
	changed := 0
	var clipTree []treeNode
	for _, o := range objects {
		if o.classID == animationClipClass {
			n, freed, err := fitClip(o, order, ratio, helpers)
			if err != nil {
				return nil, 0, "", "", err
			}
			if ratio != 1 {
				changed += n
			}
			changed += freed
			clipTree = o.tree
		}
	}
	// A model with a Persona (Joker, Crow and the others of that collaboration) carries it as a second skeleton
	// under root/persona, which its battle motions keep out of sight. Nothing in a borrowed field motion does:
	// it stood beside the character with its arms out (2026-12-01). Every copy holds it at no size.
	if persona := crc32.ChecksumIEEE([]byte(personaPath)); helpers[persona] && clipTree != nil {
		var n int
		data, n, err = rewriteObjects(data, animationClipClass, func(body []byte, order binary.ByteOrder) ([]byte, error) {
			return holdAtNoSize(serializedObject{classID: animationClipClass, body: body, tree: clipTree}, order, persona)
		})
		if err != nil {
			return nil, 0, "", "", err
		}
		changed += n
	}
	if changed == 0 && !always {
		return nil, 0, "", "", errNoHips
	}
	slash := func(s string) string { return strings.ReplaceAll(s, ")", "/") }
	data, n, err := rewriteObjects(data, assetBundleClass, func(body []byte, order binary.ByteOrder) ([]byte, error) {
		return renameAssetBundle(body, order, func(s string) string {
			return strings.ReplaceAll(strings.ReplaceAll(s, donorPath, path), slash(donorPath), slash(path))
		})
	})
	if err != nil || n != 1 {
		return nil, 0, "", "", errors.Join(err, fmt.Errorf("%d bundle records", n))
	}
	sum := md5.Sum([]byte(path))
	oldCAB, newCAB = b.nodes[0].name, "CAB-"+hex.EncodeToString(sum[:])
	if len(oldCAB) != len(newCAB) || !strings.HasPrefix(oldCAB, "CAB-") {
		return nil, 0, "", "", fmt.Errorf("file name %q is not a CAB name", oldCAB)
	}
	b.nodes[0].data, b.nodes[0].name = data, newCAB
	bundle, err := writeNodes(b)
	if err != nil {
		return nil, 0, "", "", err
	}
	marker := raw[0]
	if marker != 0x31 && marker != 0x32 {
		marker = 0x32
	}
	return Mask(bundle, path, marker), crc32.ChecksumIEEE(data), oldCAB, newCAB, nil
}

// errNoHips: the clip fits the model as it is (it moves no hips at another height and places no bone:
// a facial or additive clip); the donor's own is played.
var errNoHips = errors.New("the clip fits the model as it is")

// withClipFiles is a bundle that plays clips (raw, masked as path) with the
// clips' files replaced: (the donor's file, the copy's), names of one length,
// which the bundle names its clips' files by. crc is list.bin's.
func withClipFiles(raw []byte, path string, files [][2]string) (out []byte, crc uint32, err error) {
	plain, err := unityasset.Unmask(raw, path)
	if err != nil {
		return nil, 0, err
	}
	b, err := readNodes(plain)
	if err != nil {
		return nil, 0, err
	}
	replaced := false
	var all []byte
	for i := range b.nodes {
		data := bytes.Clone(b.nodes[i].data)
		for _, f := range files {
			if len(f[0]) == len(f[1]) && bytes.Contains(data, []byte(f[0])) {
				data = bytes.ReplaceAll(data, []byte(f[0]), []byte(f[1]))
				replaced = true
			}
		}
		b.nodes[i].data = data
		all = append(all, data...)
	}
	if !replaced {
		return nil, 0, errNoClipFiles
	}
	bundle, err := writeNodes(b)
	if err != nil {
		return nil, 0, err
	}
	marker := raw[0]
	if marker != 0x31 && marker != 0x32 {
		marker = 0x32
	}
	return Mask(bundle, path, marker), crc32.ChecksumIEEE(all), nil
}

// errNoClipFiles: the bundle depends on the clips without naming their files
// (it plays them through another bundle, which is the one that changes).
var errNoClipFiles = errors.New("the bundle names none of its clips' files")
