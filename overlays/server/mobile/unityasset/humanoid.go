package unityasset

// The story cast's Humanoid clips animate muscles, with ordinary transform
// tracks only for accessories. Decode the avatar's joint frames in Unity space
// and mirror once, when writing the same Three tracks used by generic clips.

import (
	"math"
	"path/filepath"
	"strings"
)

type jointRotation [4]float64
type jointPoint [3]float64

func (q jointRotation) inverse() jointRotation { return jointRotation{-q[0], -q[1], -q[2], q[3]} }

func (q jointRotation) unit() jointRotation {
	n := math.Sqrt(q[0]*q[0] + q[1]*q[1] + q[2]*q[2] + q[3]*q[3])
	if n < 1e-9 {
		return jointRotation{0, 0, 0, 1}
	}
	for i := range q {
		q[i] /= n
	}
	return q
}

func (a jointRotation) mul(b jointRotation) jointRotation {
	return jointRotation{
		a[3]*b[0] + a[0]*b[3] + a[1]*b[2] - a[2]*b[1],
		a[3]*b[1] + a[1]*b[3] + a[2]*b[0] - a[0]*b[2],
		a[3]*b[2] + a[2]*b[3] + a[0]*b[1] - a[1]*b[0],
		a[3]*b[3] - a[0]*b[0] - a[1]*b[1] - a[2]*b[2],
	}
}

func (q jointRotation) apply(p jointPoint) jointPoint {
	r := q.mul(jointRotation{p[0], p[1], p[2], 0}).mul(q.inverse())
	return jointPoint{r[0], r[1], r[2]}
}

func (a jointPoint) add(b jointPoint) jointPoint {
	return jointPoint{a[0] + b[0], a[1] + b[1], a[2] + b[2]}
}
func (a jointPoint) sub(b jointPoint) jointPoint {
	return jointPoint{a[0] - b[0], a[1] - b[1], a[2] - b[2]}
}
func (a jointPoint) scale(n float64) jointPoint { return jointPoint{a[0] * n, a[1] * n, a[2] * n} }

func avatarField(v any, keys ...string) any {
	for _, key := range keys {
		fields, _ := v.(map[string]any)
		v = fields[key]
	}
	return v
}
func avatarList(v any, keys ...string) []any {
	items, _ := avatarField(v, keys...).([]any)
	return items
}
func rotationOf(v any) (q jointRotation) {
	copy(q[:], vec(v, "x", "y", "z", "w"))
	return q.unit()
}

// Unity 2019 human bone order. Each triple gives the muscle for twist,
// lateral swing and vertical swing. A missing axis stays at the neutral pose.
var humanAxes = [][3]int{
	{-1, -1, -1}, // Hips are solved in body space.
	{23, 22, 21}, {31, 30, 29}, {25, -1, 24}, {33, -1, 32}, {-1, 27, 26}, {-1, 35, 34},
	{2, 1, 0}, {5, 4, 3}, {8, 7, 6}, {11, 10, 9}, {14, 13, 12},
	{-1, 38, 37}, {-1, 47, 46}, {41, 40, 39}, {50, 49, 48},
	{43, -1, 42}, {52, -1, 51}, {-1, 45, 44}, {-1, 54, 53},
	{-1, -1, 28}, {-1, -1, 36}, {-1, 16, 15}, {-1, 18, 17}, {-1, 20, 19},
}

type humanJoint struct {
	parent                  int
	name                    string
	offset, sign, low, high jointPoint
	pre, post, rest         jointRotation
	index                   [3]int
	length                  float64
	driven                  bool
}
type humanoidRig struct {
	scale  float64
	joints []humanJoint
	hip    int
	feet   [2]int
}

func readHumanoid(file *loadedFile) *humanoidRig {
	if file == nil {
		return nil
	}
	avatars, err := file.sf.Objects(classIDs["Avatar"])
	if err != nil || len(avatars) == 0 {
		return nil
	}
	avatar := avatars[0].Fields
	h := avatarField(avatar, "m_Avatar", "m_Human", "data")
	skeleton := avatarField(h, "m_Skeleton", "data")
	nodes := avatarList(skeleton, "m_Node")
	ids := avatarList(skeleton, "m_ID")
	axes := avatarList(skeleton, "m_AxesArray")
	poses := avatarList(h, "m_SkeletonPose", "data", "m_X")
	mapping := avatarList(h, "m_HumanBoneIndex")
	scale, _ := avatarField(h, "m_Scale").(float64)
	if scale <= 0 || len(nodes) < 7 || len(ids) != len(nodes) || len(poses) != len(nodes) || len(mapping) < len(humanAxes) {
		return nil
	}
	names := map[uint32]string{}
	for _, pair := range avatarList(avatar, "m_TOS") {
		name, _ := avatarField(pair, "second").(string)
		names[uint32(num(avatarField(pair, "first")))] = name[strings.LastIndex(name, "/")+1:]
	}
	rig := &humanoidRig{scale: scale, joints: make([]humanJoint, len(nodes)), hip: num(mapping[0]), feet: [2]int{num(mapping[5]), num(mapping[6])}}
	for _, i := range []int{rig.hip, rig.feet[0], rig.feet[1]} {
		if i < 0 || i >= len(nodes) {
			return nil
		}
	}
	for i, node := range nodes {
		bone := &rig.joints[i]
		bone.parent = num(avatarField(node, "m_ParentId"))
		if bone.parent >= i {
			return nil
		}
		bone.name = names[uint32(num(ids[i]))]
		bone.offset = point3(avatarField(poses[i], "t"))
		bone.rest = rotationOf(avatarField(poses[i], "q"))
	}
	bind := func(i int, dof [3]int) {
		if i < 0 || i >= len(nodes) {
			return
		}
		k := num(avatarField(nodes[i], "m_AxesId"))
		if k < 0 || k >= len(axes) {
			return
		}
		axis := axes[k]
		b := &rig.joints[i]
		b.driven, b.index = true, dof
		b.pre = rotationOf(avatarField(axis, "m_PreQ"))
		b.post = rotationOf(avatarField(axis, "m_PostQ"))
		b.sign = point3(avatarField(axis, "m_Sgn"))
		b.low = point3(avatarField(axis, "m_Limit", "m_Min"))
		b.high = point3(avatarField(axis, "m_Limit", "m_Max"))
		b.length, _ = avatarField(axis, "m_Length").(float64)
	}
	for i, indices := range humanAxes {
		bind(num(mapping[i]), indices)
	}
	for side, key := range []string{"m_LeftHand", "m_RightHand"} {
		for i, id := range avatarList(h, key, "data", "m_HandBoneIndex") {
			if i >= 15 {
				break
			}
			start := 55 + side*20 + (i/3)*4
			// Each finger has three curls and one spread at its base.
			bind(num(id), [3][3]int{{-1, start + 1, start}, {-1, -1, start + 2}, {-1, -1, start + 3}}[i%3])
		}
	}
	return rig
}

func storyRig(skeleton *loadedFile, folder string) *humanoidRig {
	if rig := readHumanoid(skeleton); rig != nil {
		return rig
	}
	// Costume variants without an Avatar use their family's original rig.
	id := filepath.Base(folder)
	if len(id) != 8 || id[5:] == "001" {
		return nil
	}
	primary := id[:5] + "001"
	src := filepath.Join(filepath.Dir(folder), primary, "mesh", "sk_"+primary+".assetbundle")
	a := &assets{byCAB: map[string]*loadedFile{}}
	if a.add(src) != nil {
		return nil
	}
	return readHumanoid(a.byCABOfBundle(src))
}

func (b humanJoint) rotate(muscles []float64) jointRotation {
	if !b.driven {
		return b.rest
	}
	var half [3]float64
	for axis, index := range b.index {
		if index < 0 {
			continue
		}
		value := muscles[index]
		limit := b.high[axis]
		if value < 0 {
			limit = -b.low[axis]
		}
		half[axis] = value * b.sign[axis] * limit * .5
	}
	// Swing uses two tangent half angles in the avatar's joint frame.
	swing := jointRotation{0, math.Tan(half[1]), math.Tan(half[2]), 1}.unit()
	twist := jointRotation{math.Sin(half[0]), 0, 0, math.Cos(half[0])}
	return b.pre.mul(swing).mul(twist).mul(b.post.inverse()).unit()
}

// m_IndexArray locates each scalar in the combined stream, dense and constant
// curves. 7..13 is the normalized body, 14..41 the four goals, 42..136 the
// muscles. The root's travel is intentionally left out for an in-place viewer.
func (rig *humanoidRig) sample(clip *Clip, muscle map[string]any, times []float32, sample func(int, float32) float64) {
	indices := avatarList(muscle, "m_IndexArray")
	if len(indices) < 137 {
		return
	}
	for _, index := range indices[7:28] {
		if num(index) < 0 {
			return
		}
	}
	var slots [137]int
	for i := range slots {
		slots[i] = num(indices[i])
	}
	rotations := make([]jointRotation, len(rig.joints))
	world := make([]jointRotation, len(rig.joints))
	points := make([]jointPoint, len(rig.joints))
	tracks := make([]Track, len(rig.joints))
	position := Track{Name: rig.joints[rig.hip].name + ".position", Type: "vector", Times: times}
	for i, b := range rig.joints {
		if b.driven && b.name != "" {
			tracks[i] = Track{Name: b.name + ".quaternion", Type: "quaternion", Times: times}
		}
	}
	for _, t := range times {
		var v [137]float64
		for j := 7; j < len(slots); j++ {
			if slots[j] >= 0 {
				v[j] = sample(slots[j], t)
			}
		}
		for i, b := range rig.joints {
			rotations[i] = b.rotate(v[42:])
			if i == rig.hip || b.parent < 0 {
				world[i] = jointRotation{0, 0, 0, 1}
				continue
			}
			points[i] = points[b.parent].add(world[b.parent].apply(b.offset))
			world[i] = world[b.parent].mul(rotations[i])
		}
		// The stored foot axes include the avatar's post rotation. Undo the
		// joint chain to recover the hip orientation in normalized body space.
		body := jointRotation(v[10:14]).unit()
		left := rig.feet[0]
		hips := jointRotation(v[17:21]).unit().mul(world[left].mul(rig.joints[left].post).inverse()).unit()
		rotations[rig.hip] = body.mul(hips).unit()
		// Goals are at the sole, not the ankle. Average the two hip estimates
		// to absorb small limb length differences in a borrowed rig.
		var center jointPoint
		for side, f := range rig.feet {
			start := 14 + 7*side
			goal := jointPoint(v[start : start+3]).scale(rig.scale)
			sole := jointRotation(v[start+3 : start+7]).unit().apply(jointPoint{rig.joints[f].length, 0, 0})
			center = center.add(goal.sub(sole).sub(hips.apply(points[f])))
		}
		p := jointPoint(v[7:10]).scale(rig.scale).add(body.apply(center.scale(.5)))
		position.Values = append(position.Values, float32(-p[0]), float32(p[1]), float32(p[2]))
		for i, q := range rotations {
			if tracks[i].Name == "" {
				continue
			}
			tracks[i].Values = append(tracks[i].Values, float32(q[0]), float32(-q[1]), float32(-q[2]), float32(q[3]))
		}
	}
	clip.Tracks = append(clip.Tracks, position)
	for _, track := range tracks {
		if track.Name != "" {
			clip.Tracks = append(clip.Tracks, track)
		}
	}
}
