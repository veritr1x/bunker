package fightsim

import "math"

// The Arena fight of Deck Builder's simulator (android/app/src/main/python/deckbuilder/sim/battle.py: (Battle, queue engine, hybrid action model), statement by statement.
// A product that is then added or subtracted is written float64(x*y): Go may otherwise fuse the two into one
// operation (it does on ARM, and on x86 built with GOAMD64=v3), which rounds once where Python rounds twice.

type Buff struct {
	key  int
	v    float64
	left float64
	src  int
}

type Status struct {
	p        *StP
	left     float64
	hasLeft  bool
	cnt      float64
	hasCnt   bool
	turns    float64
	hasTurns bool
	src      int
}

type Unit struct {
	t                                    *Tmpl
	side                                 int // 0 attacker, 1 defender
	elem                                 int
	maxhp, atk, df, hp                   float64
	alive                                bool
	st                                   []Status
	bf                                   []Buff
	teamAtk, teamDef, teamCrit, teamCdmg float64
	gauge, gmult, wmult                  float64
	w                                    []float64
	comp                                 float64
	hasComp                              bool
	csWaits                              bool // the costume skill is ready since csReady (ACTION_MODEL "game")
	csReady                              float64
	// damage corrections: the fighter's own and its party's (gatherCorr)
	attrDeal  float64
	attrParty float64   // for its companion's hits: without the fighter's own adding bonuses
	recv      []float64 // by element: what is added to an attacker's element bonus
	cHp       []hpCorr
	cAlways   []alwaysCorr
	cHit      []hitCorr
	cCrit     []critCorr
}

// gatherCorr puts together a fighter's damage corrections, as battle.Battle.gather_corr does.
func (b *Battle) gatherCorr(u *Unit, party []*Unit) {
	var parts []*Corr
	if u.t.corrSelf != nil {
		parts = append(parts, u.t.corrSelf)
	}
	for _, a := range party {
		if a.t.corrParty != nil {
			parts = append(parts, a.t.corrParty)
		}
	}
	cum := b.r.pBoardElem
	if u.t.corrSelf != nil && u.t.corrBoard {
		cum = 0.0
	}
	top := 0.0
	shared := 0.0
	n := len(b.r.adv)
	sum, low := make([]float64, n), make([]float64, n)
	for ci, c := range parts {
		for _, a := range c.attr {
			if a.elem != u.elem {
				continue
			}
			if a.largest {
				if a.v > top {
					top = a.v
				}
			} else {
				cum += a.v
				if ci != 0 || u.t.corrSelf == nil {
					shared += a.v
				}
			}
		}
		for _, a := range c.recv {
			if a.largest {
				if a.v < low[a.elem] {
					low[a.elem] = a.v
				}
			} else {
				sum[a.elem] += a.v
			}
		}
		u.cHp = append(u.cHp, c.hp...)
		u.cAlways = append(u.cAlways, c.always...)
		u.cHit = append(u.cHit, c.hit...)
		u.cCrit = append(u.cCrit, c.crit...)
	}
	u.attrDeal = 1 + cum + top
	u.attrParty = 1 + shared + top
	u.recv = make([]float64, n)
	for i := range sum {
		u.recv[i] = sum[i] + low[i]
	}
}

type Battle struct {
	r                                *Rules
	sides                            [2][]*Unit
	rng                              *Rand
	t                                float64
	frames                           float64
	cdRate, blighted                 float64
	animCS, animWS, animNA, animComp float64
	haste, lifeRate                  float64 // weapon cooldown share and buff lifetime a frame (the Arena's, or Subjugation's own)
	gNABase, gNAHit, gWS, gCS, gComp float64 // ACTION_MODEL "game": frames an action lasts
	sub                              *Sub
	boss                             *Unit
	manual                           bool
	chanceDraws                      int
	combo                            [2]int
	comboTarget                      bool
	takenAdd                         float64 // what the target adds to the attacker's element bonuses of statuses (a boss's resist)
	wsHold                           bool    // the party's weapon skill cooldowns stand still for now (Subjugation)
	skillCorr                        *Corr   // of the skill that is hitting; nil for a normal attack
	turn                             []*Unit
	kinds                            []int
}

// Result is what battle.Battle.run returns, without the first kill and the Compromise notes.
type Result struct {
	Win, How       string
	T, HpA, HpD    float64
	KillsA, KillsD int
	Chance         int // draws that could have changed the fight (Battle.chance_draws)
}

func NewBattle(r *Rules, att, dfn []*Tmpl, rng *Rand, manual bool) *Battle {
	b := &Battle{r: r, rng: rng, manual: manual, frames: float64(r.pFrames), cdRate: r.pCdRate, blighted: r.pBlighted,
		haste: r.pHaste, lifeRate: r.pLifeRate, gNABase: r.pGameNABase, gNAHit: r.pGameNAHit, gWS: r.pGameWS, gCS: r.pGameCS, gComp: r.pGameComp,
		animCS: float64(r.pAnimCS), animWS: float64(r.pAnimWS), animNA: float64(r.pAnimNA), animComp: float64(r.pAnimComp)}
	b.setUp(att, dfn)
	return b
}

func (b *Battle) setUp(att, dfn []*Tmpl) {
	for s, ts := range [2][]*Tmpl{att, dfn} {
		for _, t := range ts {
			u := &Unit{t: t, side: s, elem: t.elem, maxhp: t.hp, atk: t.atk, df: t.df, hp: t.hp, alive: true, gmult: 1.0, wmult: b.haste}
			u.w = make([]float64, len(t.ws))
			for i := range t.ws {
				u.w[i] = t.ws[i].cd * (1 - b.blighted)
			}
			if t.comp != nil {
				u.comp, u.hasComp = t.comp.cd, true
			}
			b.sides[s] = append(b.sides[s], u)
		}
	}
	for s := 0; s < 2; s++ {
		for _, u := range b.sides[s] {
			b.gatherCorr(u, b.sides[s])
		}
	}
	for s := 0; s < 2; s++ {
		for _, u := range b.sides[s] {
			b.startPassives(u)
		}
	}
	for s := 0; s < 2; s++ {
		for _, u := range b.sides[s] {
			u.hp = u.maxhp
		}
	}
}

// buffed: the share an attack or defence buff total really adds (rules.buffed).
func (r *Rules) buffed(total float64) float64 {
	p := int(math.RoundToEven(math.Abs(total) * 1000))
	if p > len(r.buffCurve)-1 {
		p = len(r.buffCurve) - 1
	}
	v := r.buffCurve[p] / 1000
	if total >= 0 {
		return v
	}
	return -v
}

func bsum(u *Unit, k int) float64 {
	total := 0.0
	for i := range u.bf {
		if u.bf[i].key == k {
			total += u.bf[i].v
		}
	}
	return total
}

func (b *Battle) anyEnemy(u *Unit) bool {
	if b.bossDown(u) {
		return false
	}
	for _, x := range b.sides[1-u.side] {
		if x.alive {
			return true
		}
	}
	return false
}

func anyAlive(us []*Unit) bool {
	for _, x := range us {
		if x.alive {
			return true
		}
	}
	return false
}

func hasStun(u *Unit) bool {
	for i := range u.st {
		if u.st[i].p.stun {
			return true
		}
	}
	return false
}

func hasProvoke(u *Unit) bool {
	for i := range u.st {
		if u.st[i].p.provoke {
			return true
		}
	}
	return false
}

func hasDauntless(u *Unit) bool {
	for i := range u.st {
		if u.st[i].p.dauntless {
			return true
		}
	}
	return false
}

func hasDefiance(u *Unit) bool {
	for i := range u.st {
		if u.st[i].p.defiance {
			return true
		}
	}
	return false
}

func agility(u *Unit) float64 {
	return u.t.agi * (1 + bsum(u, kAgility))
}

func (b *Battle) startPassives(u *Unit) {
	for _, tm := range u.t.team {
		for _, a := range b.sides[u.side] {
			if tm.cond >= 0 && a.elem != tm.cond {
				continue
			}
			share := 1.0
			if tm.cond >= 0 {
				share = b.r.pWeaponShare
			}
			switch tm.stat {
			case 'a':
				a.teamAtk += float64(tm.v * share)
			case 'd':
				a.teamDef += float64(tm.v * share)
			case 'h':
				a.maxhp *= 1 + float64(tm.v*share)
			case 'r':
				a.teamCrit += tm.v
			case 'c':
				a.teamCdmg += tm.v
			}
		}
	}
	for i := range u.t.passives {
		o := &u.t.passives[i]
		switch o.kind {
		case opAdvance:
			if o.cs {
				u.gauge += float64(o.frac * u.t.cs.gauge)
			} else {
				for k := range u.w {
					u.w[k] = pymax0(u.w[k] - float64(o.frac*u.t.ws[k].cd))
				}
			}
		case opCdmult:
			tg, n := b.scope(u, &o.scope, nil)
			for _, a := range tg[:n] {
				if o.cs {
					a.gmult *= o.mult
				} else {
					a.wmult *= o.mult
				}
			}
		case opStatus, opBuff:
			b.apply(u, o, nil)
		}
	}
}

// pymax0 is Python's max(0, x).
func pymax0(x float64) float64 {
	if x > 0 {
		return x
	}
	return 0
}

func (b *Battle) scope(u *Unit, sc *Scope, target *Unit) (out [3]*Unit, n int) {
	switch sc.kind {
	case scSelf:
		out[0], n = u, 1
	case scParty:
		for _, a := range b.sides[u.side] {
			if !a.alive || (sc.withoutSelf && a == u) || (sc.matchAttr && a.elem != u.elem) {
				continue
			}
			out[n] = a
			n++
		}
	case scSingleAlly:
		var best *Unit
		for _, a := range b.sides[u.side] {
			if a.alive && (best == nil || a.atk > best.atk) {
				best = a
			}
		}
		if best != nil {
			out[0], n = best, 1
		}
	case scDead:
		for _, a := range b.sides[u.side] {
			if !a.alive {
				out[0], n = a, 1
				break
			}
		}
	case scAllEnemy:
		for _, a := range b.sides[1-u.side] {
			if a.alive && !b.bossDown(u) {
				out[n] = a
				n++
			}
		}
	case scEnemy:
		if target != nil && target.alive {
			out[0], n = target, 1
		} else if b.anyEnemy(u) {
			out[0], n = b.pick(u, sc.highest, sc.notBad), 1
		}
	}
	return
}

func (b *Battle) pick(u *Unit, highest, notBad bool) *Unit {
	es := b.sides[1-u.side]
	if b.sub != nil && u == b.boss && b.r.sFlowGame {
		return b.bossPick(notBad)
	}
	if notBad && u == b.boss {
		var best *Unit
		bestV := 0.0
		for _, e := range es {
			if !e.alive || b.bad(e) {
				continue
			}
			if v := e.hp / e.maxhp; best == nil || v < bestV {
				best, bestV = e, v
			}
		}
		if best != nil {
			return best
		}
	}
	for _, e := range es {
		if e.alive && hasProvoke(e) {
			return e
		}
	}
	var best *Unit
	if highest {
		for _, e := range es {
			if e.alive && (best == nil || e.atk > best.atk) {
				best = e
			}
		}
		return best
	}
	anyLive := false
	for _, e := range es {
		if e.alive && !hasDauntless(e) {
			anyLive = true
			break
		}
	}
	bestV := 0.0
	for _, e := range es {
		if !e.alive || (anyLive && hasDauntless(e)) {
			continue
		}
		v := e.hp / e.maxhp
		if best == nil || v < bestV {
			best, bestV = e, v
		}
	}
	return best
}

func (b *Battle) apply(src *Unit, o *Op, target *Unit) {
	switch o.kind {
	case opBuff:
		if o.prob < 1 {
			b.chanceDraws++
		}
		if b.rng.Random() > o.prob {
			return
		}
		tg, n := b.scope(src, &o.scope, target)
		for _, a := range tg[:n] {
			var stack *Buff
			for i := range a.bf {
				if a.bf[i].key == o.key && (a.bf[i].v > 0) == (o.value > 0) {
					stack = &a.bf[i]
					break
				}
			}
			if stack == nil {
				a.bf = append(a.bf, Buff{o.key, o.value, o.frames, o.id})
			} else {
				stack.v += o.value
				if o.frames > stack.left {
					stack.left = o.frames
				}
			}
		}
	case opStatus:
		if o.prob < 1 {
			b.chanceDraws++
		}
		if b.rng.Random() > o.prob {
			return
		}
		p := o.st
		tg, n := b.scope(src, &o.scope, target)
		for _, a := range tg[:n] {
			if p.ben {
				blocked := false
				for i := range a.st {
					if a.st[i].p.typ == 43 {
						blocked = true
						break
					}
				}
				if blocked {
					continue
				}
			} else {
				counted, resisted := false, false
				for i := range a.st {
					for _, r := range a.st[i].p.resist {
						if r[0] == 3 && (r[1] == 0 || r[1] == float64(p.typ)) && 0 < r[2] && r[2] < 1 && !counted {
							b.chanceDraws++
							counted = true
						}
					}
				}
			draws:
				for i := range a.st {
					for _, r := range a.st[i].p.resist {
						if r[0] == 3 && (r[1] == 0 || r[1] == float64(p.typ)) {
							if b.rng.Random() < r[2] {
								resisted = true
								break draws
							}
						}
					}
				}
				if resisted {
					continue
				}
			}
			rec := Status{p: p, src: o.id}
			switch p.lifeKind {
			case 'f':
				rec.hasLeft = true
				if p.lifeV < 54000 {
					rec.left = p.lifeV
				} else {
					rec.left = 1e9
				}
			case 't':
				if p.lifeV < 999 {
					rec.hasTurns, rec.turns = true, p.lifeV
				}
			case 'k':
				rec.hasLeft, rec.left = true, p.lifeV*b.r.pTickFrames
			case 'h':
				rec.hasCnt, rec.cnt = true, p.lifeV
			}
			k := 0
			for i := range a.st {
				if !(a.st[i].p.typ == p.typ && a.st[i].src == o.id) {
					a.st[k] = a.st[i]
					k++
				}
			}
			a.st = append(a.st[:k], rec)
		}
	case opHeal:
		tg, n := b.scope(src, &o.scope, target)
		for _, a := range tg[:n] {
			v := a.hp + float64(o.ratio*a.maxhp)
			if v < a.maxhp {
				a.hp = v
			} else {
				a.hp = a.maxhp
			}
		}
	case opRevive:
		tg, n := b.scope(src, &o.scope, target)
		for _, a := range tg[:n] {
			a.alive = true
			a.hp = o.ratio * a.maxhp
			a.st = a.st[:0]
			a.bf = a.bf[:0]
		}
	case opHpcost:
		v := src.hp * (1 - o.ratio)
		if v > 1 {
			src.hp = v
		} else {
			src.hp = 1
		}
	case opAdvance:
		tg, n := b.scope(src, &o.scope, target)
		for _, a := range tg[:n] {
			if o.cs {
				a.gauge += float64(o.frac * a.t.cs.gauge)
			} else {
				for k := range a.w {
					a.w[k] = pymax0(a.w[k] - float64(o.frac*a.t.ws[k].cd))
				}
			}
		}
	case opCleanse, opPurge:
		wantBen := o.kind == opPurge
		tg, n := b.scope(src, &o.scope, target)
		for _, a := range tg[:n] {
			kinds := b.kinds[:0]
			for i := range a.st {
				if a.st[i].p.ben != wantBen {
					continue
				}
				ty, pos := a.st[i].p.typ, len(kinds)
				dup := false
				for j, k := range kinds { // a sorted set
					if k == ty {
						dup = true
						break
					}
					if k > ty {
						pos = j
						break
					}
				}
				if dup {
					continue
				}
				kinds = append(kinds, 0)
				copy(kinds[pos+1:], kinds[pos:])
				kinds[pos] = ty
			}
			if len(kinds) > o.kinds {
				b.chanceDraws++
			}
			b.rng.ShuffleInts(kinds)
			cut := kinds
			if o.kinds < len(cut) {
				cut = cut[:o.kinds]
			}
			for _, k := range cut {
				j := 0
				for i := range a.st {
					if a.st[i].p.typ != k {
						a.st[j] = a.st[i]
						j++
					}
				}
				a.st = a.st[:j]
			}
			b.kinds = kinds
		}
	case opRemovebuff:
		tg, n := b.scope(src, &o.scope, target)
		for _, a := range tg[:n] {
			count := 0
			for i := range a.bf {
				if (a.bf[i].v > 0) == o.positive {
					count++
				}
			}
			skip := 0 // pos[-n:] : the last n of them (all of them when n is 0 or more than there are)
			if o.n > 0 && o.n < count {
				skip = count - o.n
			}
			j, seen := 0, 0
			for i := range a.bf {
				if (a.bf[i].v > 0) == o.positive {
					seen++
					if seen > skip {
						continue
					}
				}
				a.bf[j] = a.bf[i]
				j++
			}
			a.bf = a.bf[:j]
		}
	}
}

// takeoff32 is scale * (1 - 1/(2 - exp(-x))) in the client's single precision; the exponential itself is taken in double.
func takeoff32(x, scale float32) float32 {
	e := float32(math.Exp(float64(-x)))
	return float32(scale * float32(1.0-float32(1.0/float32(2.0-e))))
}

// baseDamage is rules.base_damage: the client's base damage, whole numbers in and single-precision steps.
func baseDamage(atk, dfv float64, pierce bool) float64 {
	a, d := int(atk), int(dfv)
	if a < 1 {
		a = 1
	}
	if d < 1 {
		d = 1
	}
	m := a
	if pierce == (d > a) {
		m = d
	}
	r := float32(float32(a+m) / float32(d+m))
	s := float32(float32(a) * takeoff32(float32(r/400.0), 400.0))
	return math.Floor(float64(takeoff32(float32(s/600000.0), 600000.0)))
}

const hitCap = 1500000

func (b *Battle) hit(u, tgt *Unit, power, hitsInSkill float64, normal, pierce bool, compAtk float64, idx int) {
	if b.sub != nil {
		power = b.subPower(u, tgt, power)
	}
	if !tgt.alive {
		return
	}
	if normal && hasDefiance(tgt) {
		return
	}
	base := u.atk
	if compAtk != 0 {
		base = compAtk
	}
	atk := base * (1 + b.r.buffed(bsum(u, kAttack)) + u.teamAtk)
	if !(atk > 1.0) {
		atk = 1.0
	}
	crit := u.t.crit + bsum(u, kCritRatio) + u.teamCrit
	if !(crit < 1) {
		crit = 1
	}
	if !(crit > 0.0) {
		crit = 0.0
	}
	cd := u.t.critdmg + bsum(u, kCritAttack) + u.teamCdmg
	if !(cd > 1.0) {
		cd = 1.0
	}
	sc := b.skillCorr
	own := compAtk == 0 // a companion's hit has none of its owner's critical hits and own bonuses
	m := 1.0
	if own {
		m = 1 + float64(crit*(cd-1))
	}
	if own && (len(u.cCrit) > 0 || (sc != nil && len(sc.crit) > 0)) {
		on, off := 1.0, 1.0
		for _, x := range u.cCrit {
			if x.critical {
				on *= x.v
			} else {
				off *= x.v
			}
		}
		if sc != nil {
			for _, x := range sc.crit {
				if x.critical {
					on *= x.v
				} else {
					off *= x.v
				}
			}
		}
		m = float64(crit*cd*on) + float64((1-crit)*off)
	}
	if u.elem >= 0 && tgt.elem >= 0 {
		m *= b.r.adv[u.elem][tgt.elem]
	}
	ab := u.attrDeal
	if !own {
		ab = u.attrParty
	}
	if u.elem >= 0 {
		ab += tgt.recv[u.elem]
	} else {
		ab += 0.0
	}
	if !(ab > 0.0) {
		ab = 0.0
	}
	m *= ab
	r := u.hp / u.maxhp
	hpf := 1.0
	hpRow := func(x *hpCorr) {
		if x.high {
			if r >= x.th {
				if x.th < 1 {
					hpf += float64(x.v * ((r - x.th) / (1 - x.th)))
				} else {
					hpf += x.v
				}
			}
		} else if r <= x.th {
			if x.th > 0 {
				hpf += float64(x.v * ((x.th - r) / x.th))
			} else {
				hpf += x.v
			}
		}
	}
	for i := range u.cHp {
		if own {
			hpRow(&u.cHp[i])
		}
	}
	if sc != nil {
		for i := range sc.hp {
			hpRow(&sc.hp[i])
		}
	}
	m *= hpf
	alwaysRow := func(x *alwaysCorr) {
		if x.op == 0 || (x.op == 1 && r >= x.th) || (x.op == 2 && r <= x.th) {
			m *= x.v
		}
	}
	for i := range u.cAlways {
		if own {
			alwaysRow(&u.cAlways[i])
		}
	}
	if sc != nil {
		for i := range sc.always {
			alwaysRow(&sc.always[i])
		}
	}
	at := float64(idx)
	hitRow := func(x *hitCorr) {
		if x.at == at && x.lo <= hitsInSkill && hitsInSkill <= x.up {
			m *= x.v
		}
	}
	for i := range u.cHit {
		if own {
			hitRow(&u.cHit[i])
		}
	}
	if sc != nil {
		for i := range sc.hit {
			hitRow(&sc.hit[i])
		}
	}
	sa := b.takenAdd
	add := 0.0
	for i := range u.st {
		p := u.st[i].p
		for _, a := range p.attr {
			if a.dealt && a.elem == u.elem {
				sa += a.v - 1
			}
		}
		if p.ben {
			add += p.dealtAdd
		} else {
			add += 0
		}
		if p.hasChain && hitsInSkill >= p.chainLo {
			add += float64((p.chainMult - 1) * b.r.pChainWeight)
		}
		if p.hitMult != 0 {
			m *= p.hitMult
		}
	}
	t := u.t
	for _, x := range t.lowStatic {
		if r < x[1] {
			add += x[0]
		}
	}
	if t.lowDyn != 0 && r <= 0.7 {
		add += t.lowDyn * (0.7 - r) / 0.7
	}
	for _, x := range t.highStatic {
		if r > x[1] {
			add += x[0]
		}
	}
	if t.highDyn != 0 && r >= 0.7 {
		add += t.highDyn * (r - 0.7) / 0.3
	}
	if t.fullHp != 0 && r >= 0.999 {
		add += t.fullHp
	}
	if !normal {
		for _, x := range t.pursuit {
			if hitsInSkill >= x[1] {
				add += x[0]
			}
		}
	}
	m *= 1 + add
	for i := range tgt.st {
		for _, a := range tgt.st[i].p.attr {
			if !a.dealt && a.elem == u.elem {
				sa += a.v - 1
			}
		}
	}
	sa = 1 + sa
	if !(sa > 0.0) {
		sa = 0.0
	}
	m *= sa
	dfv := tgt.df * (1 + b.r.buffed(bsum(tgt, kVitality)) + tgt.teamDef)
	if !(dfv > 1.0) {
		dfv = 1.0
	}
	if b.comboTarget && !normal {
		m *= b.comboCoef(u.side)
		b.combo[u.side]++
	}
	// damage cuts: the strongest applies, every active one uses up a hit
	found, least := false, 0.0
	for i := range tgt.st {
		s := &tgt.st[i]
		if s.p.hasTaken && (!s.hasCnt || s.cnt > 0) {
			if !found || s.p.takenMult < least {
				least = s.p.takenMult
			}
			found = true
		}
	}
	if found {
		m *= least
		for i := range tgt.st {
			s := &tgt.st[i]
			if s.p.hasTaken && s.hasCnt && s.cnt > 0 {
				s.cnt--
			}
		}
	}
	k := 0
	for i := range tgt.st {
		if !tgt.st[i].hasCnt || tgt.st[i].cnt > 0 {
			tgt.st[k] = tgt.st[i]
			k++
		}
	}
	tgt.st = tgt.st[:k]
	d := dfv
	if pierce {
		d = 1
	}
	dmg := float64(baseDamage(atk, d, pierce) * power * m)
	if hitCap < dmg {
		dmg = hitCap
	}
	if !(dmg > 0.0) {
		dmg = 0.0
	}
	floor := 0.0
	if hasDauntless(tgt) {
		floor = 1
	}
	hp := tgt.hp - dmg
	if !(hp > floor) {
		hp = floor
	}
	tgt.hp = hp
	if b.sub != nil {
		b.onHit(u, tgt, dmg, hitsInSkill, normal)
	}
	tgt.gauge += b.r.pGaugeHit
	if tgt.hp <= 0 {
		tgt.alive = false
		tgt.st = tgt.st[:0]
		tgt.bf = tgt.bf[:0]
	}
}

// comboCoef is the coefficient of a side's next skill hit: by the hits its skills have landed since the other side's last skill.
func (b *Battle) comboCoef(side int) float64 {
	n := b.combo[side]
	if len(b.r.comboBy) == 0 {
		return 1.0
	}
	if n < len(b.r.comboBy) {
		return b.r.comboBy[n]
	}
	return b.r.comboBy[len(b.r.comboBy)-1]
}

// comboAction ends the other side's combo when a skill that counts toward the combo has dealt damage (normal attacks do not).
func (b *Battle) comboAction(side int, counted bool) {
	if counted {
		b.combo[1-side] = 0
	}
}

func (b *Battle) countTurn(u *Unit) {
	any := false
	for i := range u.st {
		if u.st[i].hasTurns {
			u.st[i].turns--
			any = true
		}
	}
	if !any {
		return
	}
	k := 0
	for i := range u.st {
		if !u.st[i].hasTurns || u.st[i].turns > 0 {
			u.st[k] = u.st[i]
			k++
		}
	}
	u.st = u.st[:k]
}

func (b *Battle) runOps(u *Unit, sk *Skill, hitsInSkill, compAtk float64) {
	if b.sub != nil {
		b.sub.skillGauge = 0
	}
	var target *Unit
	if sk.compSingle && !b.bossDown(u) {
		es := b.sides[1-u.side]
		var best *Unit
		var bestR, bestH float64
		for _, e := range es {
			if e.alive && hasProvoke(e) {
				target = e
				break
			}
		}
		if target == nil {
			for _, e := range es {
				if !e.alive {
					continue
				}
				rel, h := e.t.reliance, -e.hp/e.maxhp
				if best == nil || rel > bestR || (rel == bestR && h > bestH) {
					best, bestR, bestH = e, rel, h
				}
			}
			target = best
		}
	}
	b.comboTarget = sk.combo
	b.skillCorr = sk.corr
	for i := range sk.ops {
		o := &sk.ops[i]
		if o.kind == opDmg {
			tg, n := b.scope(u, &o.scope, target)
			if n == 1 && o.scope.enemy {
				target = tg[0]
			}
			for _, x := range tg[:n] {
				for h := 0; h < o.hits; h++ {
					b.hit(u, x, o.power, hitsInSkill, false, o.pierce, compAtk, o.h0+h)
				}
			}
		} else {
			b.apply(u, o, target)
		}
	}
	b.comboAction(u.side, sk.anyDmg && b.comboTarget)
	b.skillCorr = nil
}

func (b *Battle) tick(fs float64) {
	cooldown := float64(fs * b.cdRate)
	life := float64(fs * b.lifeRate)
	for s := 0; s < 2; s++ {
		for _, u := range b.sides[s] {
			if !u.alive {
				continue
			}
			if !(b.wsHold && s == 0) {
				for i := range u.w {
					u.w[i] -= cooldown
				}
			}
			if u.hasComp {
				u.comp -= cooldown
			}
			if u.t.cs.timed {
				u.gauge += cooldown
			}
			k := 0
			for i := range u.bf {
				u.bf[i].left -= life
				if u.bf[i].left > 0 {
					u.bf[k] = u.bf[i]
					k++
				}
			}
			u.bf = u.bf[:k]
			for i := range u.st {
				s := &u.st[i]
				if s.hasLeft {
					before := s.left
					s.left -= life
					if s.p.regen != 0 && math.Floor(before/b.r.pTickFrames) != math.Floor(s.left/b.r.pTickFrames) {
						v := u.hp + float64(s.p.regen*u.maxhp)
						if v < u.maxhp {
							u.hp = v
						} else {
							u.hp = u.maxhp
						}
					}
				}
			}
			k = 0
			for i := range u.st {
				if !u.st[i].hasLeft || u.st[i].left > 0 {
					u.st[k] = u.st[i]
					k++
				}
			}
			u.st = u.st[:k]
		}
	}
	b.t += fs
}

// turnOrder: by agility, the defender first among equals, then by slot; units at twice the slowest's agility act again.
func (b *Battle) turnOrder() []*Unit {
	q := b.turn[:0]
	var agi [6]float64
	n := 0
	for s := 0; s < 2; s++ {
		for _, u := range b.sides[s] {
			if !u.alive {
				continue
			}
			a := agility(u)
			tie := 1 - u.side // defender 0, attacker 1
			i := n
			for i > 0 {
				p := q[i-1]
				pt := 1 - p.side
				less := a > agi[i-1] || (a == agi[i-1] && (tie < pt || (tie == pt && u.t.slotRank < p.t.slotRank)))
				if !less {
					break
				}
				i--
			}
			q = append(q, nil)
			copy(q[i+1:], q[i:n])
			copy(agi[i+1:n+1], agi[i:n])
			q[i], agi[i] = u, a
			n++
		}
	}
	if n == 0 {
		b.turn = q
		return q
	}
	slowest := agi[n-1]
	for i := 0; i < n; i++ {
		if agi[i] >= b.r.pAgiDouble*slowest {
			q = append(q, q[i])
		}
	}
	b.turn = q
	return q
}

func (b *Battle) runOpening() {
	if b.r.pOpenDelay != 0 {
		b.tick(float64(int(b.r.pOpenDelay * b.r.pFPS)))
	}
	var units [6]*Unit
	n := 0
	first := 1 // Auto: the defender's start skills first
	if b.manual {
		first = 0
	}
	for _, s := range [2]int{first, 1 - first} {
		var side [3]*Unit
		k := 0
		for _, u := range b.sides[s] {
			if u.alive && u.gauge >= u.t.cs.gauge*u.gmult {
				i := k
				for i > 0 && side[i-1].t.slotRank > u.t.slotRank {
					side[i] = side[i-1]
					i--
				}
				side[i] = u
				k++
			}
		}
		for _, u := range side[:k] {
			units[n] = u
			n++
		}
	}
	anim := float64(int(b.r.pOpenAnim * b.r.pFPS))
	for _, u := range units[:n] {
		if !u.alive || !b.anyEnemy(u) || hasStun(u) {
			continue
		}
		u.gauge = 0
		b.runOps(u, &u.t.cs, u.t.cs.hits, 0)
		b.tick(anim)
	}
}

// standing counts the fighters of both sides who are still up.
func (b *Battle) standing() int {
	n := 0
	for s := 0; s < 2; s++ {
		for _, u := range b.sides[s] {
			if u.alive {
				n++
			}
		}
	}
	return n
}

// runGame is battle.py's run_game: one action at a time, a ready skill before any normal attack.
func (b *Battle) runGame() {
	r := b.r
	turn := b.turn[:0]
	for b.t < b.frames {
		if !anyAlive(b.sides[0]) || !anyAlive(b.sides[1]) {
			break
		}
		standing := b.standing()
		var best *Unit
		var bt float64
		var bside, bslot, bkind int
		better := func(t float64, side, slot, kind int) bool {
			if best == nil || t != bt {
				return best == nil || t < bt
			}
			if side != bside {
				return side < bside
			}
			if slot != bslot {
				return slot < bslot
			}
			return kind < bkind
		}
		for s := 0; s < 2; s++ {
			for _, u := range b.sides[s] {
				if !u.alive || hasStun(u) || !b.anyEnemy(u) {
					continue
				}
				side, slot := 1-u.side, r.gameSlot[u.t.slotRank]
				if u.gauge >= u.t.cs.gauge*u.gmult {
					if !u.csWaits {
						u.csWaits, u.csReady = true, b.t
					}
					if better(u.csReady, side, slot, 1) {
						best, bt, bside, bslot, bkind = u, u.csReady, side, slot, 1
					}
				} else {
					u.csWaits = false
				}
				for i := range u.w {
					if u.w[i] <= 0 {
						if t := b.t + u.w[i]/r.pCdRate; better(t, side, slot, 2+i) {
							best, bt, bside, bslot, bkind = u, t, side, slot, 2+i
						}
					}
				}
				if u.hasComp && u.comp <= 0 {
					if t := b.t + u.comp/r.pCdRate; better(t, side, slot, 0) {
						best, bt, bside, bslot, bkind = u, t, side, slot, 0
					}
				}
			}
		}
		var dur float64
		if best != nil {
			u := best
			switch {
			case bkind == 1:
				u.gauge, u.csWaits = 0, false
				b.runOps(u, &u.t.cs, u.t.cs.hits, 0)
				dur = b.gCS
			case bkind >= 2:
				ws := &u.t.ws[bkind-2]
				u.w[bkind-2] = ws.cd * u.wmult
				b.runOps(u, ws, ws.hits, 0)
				u.gauge += r.pGaugeWS
				dur = b.gWS
			default:
				b.runOps(u, u.t.comp, 1, u.t.comp.atk)
				u.gauge += r.pGaugeComp
				u.comp = u.t.comp.cd
				dur = b.gComp
			}
		} else {
			if len(turn) == 0 {
				turn = b.turnOrder()
			}
			var u *Unit
			for len(turn) > 0 {
				c := turn[0]
				turn = turn[1:]
				if !c.alive {
					continue
				}
				stunned := hasStun(c)
				b.countTurn(c)
				if !stunned && b.anyEnemy(c) {
					u = c
					break
				}
			}
			if u == nil {
				b.tick(float64(r.pStep))
				continue
			}
			tgt := b.pick(u, false, false)
			n := math.RoundToEven(u.t.naHits)
			if n < 1 {
				n = 1
			}
			for i := 0; i < int(n); i++ {
				b.hit(u, tgt, u.t.naPw/n, n, true, false, 0, i+1)
			}
			g := int(n)
			if g > 5 {
				g = 5
			}
			u.gauge += r.pGaugeNA[g]
			dur = b.gNABase + b.gNAHit*float64(g)
		}
		if b.standing() < standing {
			dur += r.pGameKill
		}
		b.tick(dur)
	}
}

func (b *Battle) Run() Result {
	b.runOpening()
	if b.r.game {
		b.runGame()
	}
	turn := b.turn[:0]
	for !b.r.game && b.t < b.frames {
		if !anyAlive(b.sides[0]) || !anyAlive(b.sides[1]) {
			break
		}
		if len(turn) == 0 {
			turn = b.turnOrder()
		}
		var u *Unit
		for len(turn) > 0 {
			c := turn[0]
			turn = turn[1:]
			if !c.alive {
				continue
			}
			stunned := hasStun(c)
			b.countTurn(c)
			if !stunned && b.anyEnemy(c) {
				u = c
				break
			}
		}
		if u == nil {
			b.tick(float64(b.r.pStep))
			continue
		}
		dur := 0.0
		if u.hasComp && u.comp <= 0 {
			b.runOps(u, u.t.comp, 1, u.t.comp.atk)
			u.gauge += b.r.pGaugeComp
			u.comp = u.t.comp.cd
			dur += b.animComp
		}
		if u.gauge >= u.t.cs.gauge*u.gmult {
			u.gauge = 0
			b.runOps(u, &u.t.cs, u.t.cs.hits, 0)
			b.tick(dur + b.animCS)
			continue
		}
		fired := false
		for i := range u.w {
			if u.w[i] <= 0 {
				ws := &u.t.ws[i]
				u.w[i] = ws.cd * u.wmult
				b.runOps(u, ws, ws.hits, 0)
				u.gauge += b.r.pGaugeWS
				b.tick(dur + b.animWS)
				fired = true
				break
			}
		}
		if fired {
			continue
		}
		if dur != 0 {
			b.tick(dur)
		}
		if !b.anyEnemy(u) {
			continue
		}
		tgt := b.pick(u, false, false)
		n := math.RoundToEven(u.t.naHits)
		if n < 1 {
			n = 1
		}
		for i := 0; i < int(n); i++ {
			b.hit(u, tgt, u.t.naPw/n, n, true, false, 0, i+1)
		}
		g := int(n)
		if g > 5 {
			g = 5
		}
		u.gauge += b.r.pGaugeNA[g]
		b.tick(b.animNA)
	}
	aliveA, aliveD := anyAlive(b.sides[0]), anyAlive(b.sides[1])
	shareA, shareD := b.share(0), b.share(1)
	r := Result{T: b.t / b.r.pFPS, HpA: shareA, HpD: shareD, Chance: b.chanceDraws}
	switch {
	case aliveA && !aliveD:
		r.Win, r.How = "A", "KO"
	case aliveD && !aliveA:
		r.Win, r.How = "D", "KO"
	default:
		r.How, r.Win = "timeout", "D"
		if shareA > shareD+b.r.pTimeoutMargin {
			r.Win = "A"
		}
	}
	for _, u := range b.sides[1] {
		if !u.alive {
			r.KillsA++
		}
	}
	for _, u := range b.sides[0] {
		if !u.alive {
			r.KillsD++
		}
	}
	return r
}

// share is sum(max(0, u.hp) / u.maxhp for the living) / 3, summed as Python's sum() does.
func (b *Battle) share(s int) float64 {
	total, c := 0.0, 0.0
	for _, u := range b.sides[s] {
		if !u.alive {
			continue
		}
		x := pymax0(u.hp) / u.maxhp
		if b.r.pSumCompensated { // Python 3.12 and later: Neumaier summation
			t := total + x
			if math.Abs(total) >= math.Abs(x) {
				c += (total - t) + x
			} else {
				c += (x - t) + total
			}
			total = t
		} else {
			total += x
		}
	}
	if b.r.pSumCompensated && c != 0 && !math.IsInf(c, 0) && !math.IsNaN(c) {
		total += c
	}
	return total / 3
}
