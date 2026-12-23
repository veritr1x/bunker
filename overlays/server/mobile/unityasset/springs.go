package unityasset

// Hair and cloth settings from an actor's prefab: the UTJ spring bones that the game simulates on top
// of each motion. They are written to the glTF's extras for the Archive's viewer (static/springs.js).

type matrix [16]float64 // column-major, as in glTF

func (m matrix) times(n matrix) (out matrix) {
	for c := 0; c < 4; c++ {
		for r := 0; r < 4; r++ {
			for k := 0; k < 4; k++ {
				out[c*4+r] += m[k*4+r] * n[c*4+k]
			}
		}
	}
	return
}

// localMatrix is a Transform's own placement, mirrored like the exported nodes.
func localMatrix(t Object) matrix {
	p := vec(t.Fields["m_LocalPosition"], "x", "y", "z")
	q := vec(t.Fields["m_LocalRotation"], "x", "y", "z", "w")
	s := vec(t.Fields["m_LocalScale"], "x", "y", "z")
	x, y, z, w := q[0], -q[1], -q[2], q[3]
	return matrix{
		(1 - 2*(y*y+z*z)) * s[0], 2 * (x*y + z*w) * s[0], 2 * (x*z - y*w) * s[0], 0,
		2 * (x*y - z*w) * s[1], (1 - 2*(x*x+z*z)) * s[1], 2 * (y*z + x*w) * s[1], 0,
		2 * (x*z + y*w) * s[2], 2 * (y*z - x*w) * s[2], (1 - 2*(x*x+y*y)) * s[2], 0,
		-p[0], p[1], p[2], 1,
	}
}

func scalar(o Object, key string) float64 { return vec(o.Fields, key)[0] }

func active(o Object, key string) bool {
	switch v := o.Fields[key].(type) {
	case bool:
		return v
	case int64:
		return v != 0
	}
	return false
}

// springs reads the prefab's spring managers. The prefab and the exported skeleton number their
// objects differently, so bones are matched by name. Colliders exist only in the prefab: each is
// placed relative to its nearest exported ancestor.
func (a *assets) springs(prefab *loadedFile, nodes []map[string]any) []any {
	if prefab == nil {
		return nil
	}
	managers, _ := prefab.sf.ObjectsWith(classIDs["MonoBehaviour"], "springBones")
	if len(managers) == 0 {
		return nil
	}
	nodeNamed := map[string]int{}
	for i, n := range nodes {
		if name, _ := n["name"].(string); name != "" {
			if _, seen := nodeNamed[name]; !seen {
				nodeNamed[name] = i
			}
		}
	}
	list, _ := prefab.sf.Objects(classIDs["Transform"])
	transforms, ofObject := map[int64]Object{}, map[int64]int64{}
	names := map[int64]string{}
	for _, t := range list {
		transforms[t.PathID] = t
		if _, o, ok := a.resolve(prefab, t.Fields["m_GameObject"]); ok {
			ofObject[o.PathID] = t.PathID
			names[t.PathID], _ = o.Fields["m_Name"].(string)
		}
	}
	owner := func(o Object) int64 { _, id := pptr(o.Fields["m_GameObject"]); return ofObject[id] }

	var colliders []any
	colliderOf := map[int64]int{}
	addCollider := func(o Object, shape map[string]any) {
		if !active(o, "m_Enabled") {
			return
		}
		at := matrix{0: 1, 5: 1, 10: 1, 15: 1}
		for id := owner(o); id != 0; {
			t, ok := transforms[id]
			if !ok {
				return
			}
			if node, ok := nodeNamed[names[id]]; ok {
				shape["node"], shape["matrix"] = node, at[:]
				colliderOf[o.PathID] = len(colliders)
				colliders = append(colliders, shape)
				return
			}
			at = localMatrix(t).times(at)
			_, id = pptr(t.Fields["m_Father"])
		}
	}
	shapes, _ := prefab.sf.ObjectsWith(classIDs["MonoBehaviour"], "linkedRenderer")
	for _, o := range shapes {
		shape := map[string]any{}
		for _, key := range []string{"radius", "width", "height"} {
			if _, ok := o.Fields[key]; ok {
				shape[key] = scalar(o, key)
			}
		}
		addCollider(o, shape)
	}
	touching := func(o Object) []int {
		out := []int{}
		for _, key := range []string{"sphereColliders", "capsuleColliders", "panelColliders"} {
			refs, _ := o.Fields[key].([]any)
			for _, ref := range refs {
				if _, id := pptr(ref); id != 0 {
					if i, ok := colliderOf[id]; ok {
						out = append(out, i)
					}
				}
			}
		}
		return out
	}

	bones := map[int64]Object{}
	found, _ := prefab.sf.ObjectsWith(classIDs["MonoBehaviour"], "stiffnessForce")
	for _, o := range found {
		bones[o.PathID] = o
	}
	links := map[int64]Object{}
	found, _ = prefab.sf.ObjectsWith(classIDs["MonoBehaviour"], "boneAIndex")
	for _, o := range found {
		links[o.PathID] = o
	}
	limit := func(o Object, key string) any {
		fields, _ := o.Fields[key].(map[string]any)
		if !active(Object{Fields: fields}, "active") {
			return nil
		}
		return vec(fields, "min", "max")
	}
	var out []any
	for _, m := range managers {
		if !active(m, "m_Enabled") {
			continue
		}
		var chain []any
		refs, _ := m.Fields["springBones"].([]any)
		for _, ref := range refs {
			_, id := pptr(ref)
			o, ok := bones[id]
			if !ok || !active(o, "m_Enabled") {
				continue
			}
			node, ok := nodeNamed[names[owner(o)]]
			if !ok {
				continue
			}
			force := vec(o.Fields["springForce"], "x", "y", "z")
			force[0] = -force[0]
			bone := map[string]any{"node": node, "stiffness": scalar(o, "stiffnessForce"), "drag": scalar(o, "dragForce"),
				"force": force, "angular": scalar(o, "angularStiffness"), "radius": scalar(o, "radius"),
				"y": limit(o, "yAngleLimits"), "z": limit(o, "zAngleLimits"), "colliders": touching(o)}
			if _, pivot := pptr(o.Fields["pivotNode"]); pivot != 0 {
				if i, ok := nodeNamed[names[pivot]]; ok {
					bone["pivot"] = i
				}
			}
			chain = append(chain, bone)
		}
		if len(chain) == 0 {
			continue
		}
		var pairs []any
		if active(m, "enableLinkedBone") {
			refs, _ = m.Fields["springLinkedBones"].([]any)
			for _, ref := range refs {
				_, id := pptr(ref)
				o, ok := links[id]
				if !ok || !active(o, "m_Enabled") {
					continue
				}
				_, ta := pptr(o.Fields["a"])
				_, tb := pptr(o.Fields["b"])
				na, okA := nodeNamed[names[ta]]
				nb, okB := nodeNamed[names[tb]]
				if okA && okB {
					pairs = append(pairs, map[string]any{"a": na, "b": nb, "radius": scalar(o, "radius"), "colliders": touching(o)})
				}
			}
		}
		gravity := vec(m.Fields["gravity"], "x", "y", "z")
		gravity[0] = -gravity[0]
		spring := map[string]any{"rate": scalar(m, "simulationFrameRate"), "gravity": gravity,
			"ratio":  scalar(m, "dynamicRatio") * scalar(m, "applyRatio"),
			"limits": active(m, "enableAngleLimits"), "collide": active(m, "enableCollision"),
			"bones": chain, "links": pairs, "colliders": colliders}
		if active(m, "collideWithGround") {
			spring["ground"] = scalar(m, "groundHeight")
		}
		out = append(out, spring)
	}
	return out
}
