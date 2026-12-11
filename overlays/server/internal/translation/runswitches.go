package translation

import (
	"bytes"
	"hash/crc32"

	"lunar-tear/server/mobile/unityasset"
)

// Run variations, for the Story characters mod (Pod Programs > Mods > World).
//
// Hina and Yuzuki walk the second season's tower with a part no other model
// has: the game adds their run variations (ActorAnimationComponent's
// AdditionalRunningDifference) only to a model named ch020001 or ch021001. The
// tower's scripts switch that part on and off for them, by their actor object
// (the conductor EventObjectActorMotionEnableChanger, motion type 1), without
// asking whether it is there. With another model in their place the switch
// fails as its state starts, and the game gives up setting the scene up: the
// scene still plays, but its end is never acted on. In "The Moon V" the
// platform's ride ended and the next scene, with the Black Scarecrow, never
// came (reincomp issue 25).
//
// A switch of another motion type does nothing, and none of these switches
// leads on to another state. So the scripts are served with the replaced
// walker's switches set to no type: there are no run variations to switch.

// runSwitchMaps are the event maps whose scripts hold such switches: every
// one of the game's files (eventmap/, 2,220 bundles, all read 2026-12-11).
var runSwitchMaps = []string{
	"eventmap)main)0201003006020c", "eventmap)main)0201003007010c", "eventmap)main)0201004007020c",
	"eventmap)main)0201007001020c", "eventmap)main)0201007006020c", "eventmap)main)0201007007005c",
	"eventmap)main)0201007007010c", "eventmap)main)0201008003010c",
	"eventmap)main)0202003006020c", "eventmap)main)0202003007010c", "eventmap)main)0202004007020c",
	"eventmap)main)0202007001020c", "eventmap)main)0202007006020c", "eventmap)main)0202007007005c",
	"eventmap)main)0202007007010c", "eventmap)main)0202008003010c",
}

const (
	scriptClass         = 114 // MonoBehaviour: a script's state and its conductors
	runVariationsMotion = 1   // EventObjectActorMotionEnableChanger.MotionType: the run variations
)

// withoutRunSwitches is an event map's bundle (raw, masked as path) with the
// run-variation switches of actors (actor objects) set to no motion type. It
// reports how many it changed; with none, out is nil. crc is list.bin's.
func withoutRunSwitches(raw []byte, path string, actors map[int32]bool) (out []byte, crc uint32, switched int, err error) {
	plain, err := unityasset.Unmask(raw, path)
	if err != nil {
		return nil, 0, 0, err
	}
	b, err := readNodes(plain)
	if err != nil {
		return nil, 0, 0, err
	}
	var all []byte
	for i := range b.nodes {
		data := bytes.Clone(b.nodes[i].data)
		objects, order, err := readObjects(data)
		if err != nil {
			objects = nil // not a serialized file: kept as it is
		}
		for _, o := range objects {
			if o.classID != scriptClass {
				continue
			}
			// The conductor is known by its fields: the scripts' classes are named in another bundle.
			motion, actor := named(o.tree, "_motionType"), child(o.tree, named(o.tree, "_actorId"), 0)
			if motion < 0 || actor < 0 || named(o.tree, "_isEnable") < 0 || o.tree[motion].size != 4 || o.tree[actor].size != 4 {
				continue
			}
			w, err := walkObject(o, order)
			if err != nil {
				return nil, 0, 0, err
			}
			at, id := w.at[motion], w.at[actor]
			if at+4 > len(o.body) || id+4 > len(o.body) {
				continue
			}
			if actors[int32(order.Uint32(o.body[id:]))] && order.Uint32(o.body[at:]) == runVariationsMotion {
				order.PutUint32(o.body[at:], 0)
				switched++
			}
		}
		b.nodes[i].data = data
		all = append(all, data...)
	}
	if switched == 0 {
		return nil, 0, 0, nil
	}
	bundle, err := writeNodes(b)
	if err != nil {
		return nil, 0, 0, err
	}
	marker := raw[0]
	if marker != 0x31 && marker != 0x32 {
		marker = 0x32
	}
	return Mask(bundle, path, marker), crc32.ChecksumIEEE(all), switched, nil
}
