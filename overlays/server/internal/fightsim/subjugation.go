package fightsim

import (
	"math"
	"strconv"
)

// A Subjugation wave: deckbuilder/sim/subjugation_battle.py (SubjugationBattle), statement by statement.

type Threshold struct {
	at     float64
	down   bool
	frames float64
	ratio  float64
}

type Phase struct {
	order      int
	frames     float64
	thresholds []Threshold
	gaugeRows  map[int][][3]float64
	maxRow     int
}

func (p *Phase) gauge(hits, damage float64) float64 {
	k := hits
	if float64(p.maxRow) < k {
		k = float64(p.maxRow)
	}
	if !(k > 1) {
		k = 1
	}
	lo, base, permil := 0.0, 0.0, 0.0
	for _, r := range p.gaugeRows[int(k)] {
		if damage >= r[0] {
			lo, base, permil = r[0], r[1], r[2]
		}
	}
	return base + (damage-lo)*permil/1000
}

type request struct {
	u    *Unit
	slot int
}

type Sub struct {
	phase                             *Phase
	normal                            float64
	kd                                *Threshold
	gaugeValue, skillGauge            float64
	downUntil, ratio, kdFrames, dealt float64
	knockdowns                        int
	kdAt                              float64
	hasKdAt                           bool
	queue                             []request
	aiInit                            bool
	s1, s2, s4, l3, l4                int
	casting                           bool
	castSlot                          int
	castLeft                          float64
	bossCasts                         [][2]int
	order                             []*Unit
	// FLOW "game": the skills the boss has asked for, which list comes next and when it asks
	asked  []ask
	chain  int
	askAt  float64
	askSet bool
	// the place in the turns of the companion that cast last, -1 before the first (COMP_TURNS)
	compLast int
	charSk   bool
	compSk   bool
	naFirst  float64
}

type ask struct {
	since float64
	slot  int
}

func (b *Battle) bossDown(u *Unit) bool {
	return b.sub != nil && u == b.boss && b.t < b.sub.downUntil
}

func (b *Battle) down() bool { return b.t < b.sub.downUntil }

func (b *Battle) bad(e *Unit) bool {
	if b.boss.elem < 0 || e.elem < 0 {
		return false
	}
	return b.r.adv[b.boss.elem][e.elem] < 1
}

func NewSub(r *Rules, party []*Tmpl, boss *Tmpl, phase *Phase, rng *Rand, gauge float64) *Battle {
	b := &Battle{r: r, rng: rng, manual: true, frames: float64(r.pFrames), cdRate: r.sCdRate, blighted: r.sBlighted,
		haste: r.pHaste, lifeRate: r.pLifeRate,
		animCS: float64(r.pAnimCS) * r.sAnimScale, animWS: float64(r.pAnimWS) * r.sAnimScale, animNA: float64(r.pAnimNA) * r.sAnimScale, animComp: float64(r.pAnimComp) * r.sAnimScale}
	if r.sFlowGame {
		b.haste, b.lifeRate = r.sHaste, r.sLifeRate
		b.gNABase, b.gNAHit = r.pGameNABase*r.sGameScale, r.pGameNAHit*r.sGameScale
		b.gWS, b.gCS, b.gComp = r.pGameWS*r.sGameScale, r.pGameCS*r.sGameScale, r.pGameComp*r.sGameScale
	}
	b.setUp(party, []*Tmpl{boss})
	s := &Sub{phase: phase, normal: phase.frames * b.r.pFPS / 30, gaugeValue: gauge, downUntil: -1.0, ratio: 1.0, compLast: -1}
	if r.sFlowGame {
		first, ok := r.sBossFirst[phase.order]
		if !ok {
			first = 350
		}
		s.askAt, s.askSet = first+float64(r.sOpenS*r.pFPS), true
	}
	for i := range phase.thresholds {
		if phase.thresholds[i].down {
			s.kd = &phase.thresholds[i]
			break
		}
	}
	b.sub = s
	b.boss = b.sides[1][0]
	b.boss.gmult = 1e9
	for i := range b.boss.w {
		if b.r.sNoCooldown[i] {
			b.boss.w[i] = 0.0
		} else {
			b.boss.w[i] = b.boss.t.ws[i].cd * b.boss.wmult
		}
	}
	return b
}

func (b *Battle) clock() float64 { return (b.t - b.sub.kdFrames) / b.r.pFPS }

func (b *Battle) subPower(u, tgt *Unit, power float64) float64 {
	k := 1.0
	if u.elem >= 0 && tgt.elem >= 0 {
		k = b.r.pveK[u.elem][tgt.elem]
	}
	b.takenAdd = 0.0
	if tgt == b.boss && (b.boss.elem < 0 || u.elem != b.r.weakTo[b.boss.elem]) {
		b.takenAdd = b.r.sBossResist - 1
	}
	if b.down() {
		b.comboTarget = false
	}
	return power * k
}

func (b *Battle) onHit(u, tgt *Unit, dmg, hitsInSkill float64, normal bool) {
	if tgt != b.boss {
		return
	}
	s := b.sub
	dealt := dmg
	if b.down() {
		dealt = float64(dmg * s.ratio)
	}
	if b.r.sHitCapDown < dealt {
		dealt = b.r.sHitCapDown
	}
	s.dealt += dealt
	if normal || b.down() || s.kd == nil || s.knockdowns != 0 {
		return
	}
	limit := float64(b.r.sGaugeShare*s.kd.at) - s.skillGauge
	if !(limit > 0.0) {
		limit = 0.0
	}
	add := s.phase.gauge(hitsInSkill, dmg)
	if limit < add {
		add = limit
	}
	s.skillGauge += add
	g := s.gaugeValue + add
	if s.kd.at < g {
		g = s.kd.at
	}
	s.gaugeValue = g
	if s.gaugeValue >= s.kd.at {
		s.knockdowns = 1
		s.ratio = s.kd.ratio
		s.kdAt, s.hasKdAt = round1(b.clock()), true
		s.downUntil = b.t + s.kd.frames*b.r.pFPS/30
		s.casting = false
		s.asked = s.asked[:0]
		s.askAt, s.askSet = s.downUntil+b.r.sBossRest, true
	}
}

// round1 is Python's round(x, 1).
func round1(x float64) float64 {
	v, _ := strconv.ParseFloat(strconv.FormatFloat(x, 'f', 1, 64), 64)
	return v
}

func (b *Battle) advance(frames float64) {
	s := b.sub
	if b.down() {
		left := s.downUntil - b.t
		if left < frames {
			s.kdFrames += left
		} else {
			s.kdFrames += frames
		}
	}
	b.tick(frames)
	if s.casting && !b.down() {
		s.castLeft -= frames
	}
}

func (b *Battle) over() bool {
	if !anyAlive(b.sides[0]) {
		return true
	}
	return (b.t-b.sub.kdFrames) >= b.sub.normal && !b.down()
}

func (b *Battle) partyAI() {
	s := b.sub
	for _, u := range b.sides[0] {
		if !u.alive {
			continue
		}
		waiting := false
		for _, r := range s.queue {
			if r.u == u {
				waiting = true
				break
			}
		}
		if waiting {
			continue
		}
		var ready [8]int
		n := 0
		for i, x := range u.w {
			if x <= 0 {
				ready[n] = i
				n++
			}
		}
		if n == 1 {
			s.queue = append(s.queue, request{u, ready[0]})
		} else if n > 1 {
			s.queue = append(s.queue, request{u, ready[b.rng.below(n)]})
		}
	}
}

func (b *Battle) bossAI() {
	s, boss := b.sub, b.boss
	if !boss.alive || s.casting {
		return
	}
	if !s.aiInit {
		s.aiInit = true
		return
	}
	if b.down() {
		return
	}
	s.s1++
	s.s2++
	s.s4++
	wave := s.phase.order
	ready := func(i int) bool { return boss.w[i] <= 0 }
	pick := -1
	notBad := false
	for _, e := range b.sides[0] {
		if e.alive && !b.bad(e) {
			notBad = true
			break
		}
	}
	switch {
	case ready(4) && notBad:
		pick = 4
	case wave == 2 && s.l3 == 0 && ready(2):
		pick = 2
		s.l3++
	case wave == 3 && s.l4 == 0 && s.s4 >= 20 && s.knockdowns == 0 && ready(3):
		pick = 3
		s.l4 = 1
	case s.s1 >= 12 && ready(0):
		pick = 0
		s.s1 = 0
	case s.s2 >= 18 && ready(1):
		pick = 1
		s.s2 = 0
	}
	if pick >= 0 {
		s.casting, s.castSlot, s.castLeft = true, pick, b.r.sBossCast[pick]
	}
}

func (b *Battle) finished() {
	b.bossAI()
	b.partyAI()
}

func (b *Battle) partySkill(u *Unit, i int) {
	ws := &u.t.ws[i]
	u.w[i] = ws.cd * u.wmult
	b.runOps(u, ws, ws.hits, 0)
	b.advance(b.animWS)
	b.finished()
}

func (b *Battle) normalAttack(u *Unit) {
	if !b.anyEnemy(u) {
		return
	}
	tgt := b.pick(u, false, false)
	n := math.RoundToEven(u.t.naHits)
	if n < 1 {
		n = 1
	}
	for i := 0; i < int(n); i++ {
		b.hit(u, tgt, u.t.naPw/n, n, true, false, 0, i+1)
	}
	b.advance(b.animNA)
	b.finished()
}

func (b *Battle) bossSkill() {
	s, boss := b.sub, b.boss
	i := s.castSlot
	s.casting = false
	ws := &boss.t.ws[i]
	if !b.r.sNoCooldown[i] {
		boss.w[i] = ws.cd * boss.wmult
	}
	s.bossCasts = append(s.bossCasts, [2]int{int(math.RoundToEven(b.clock())), i + 1})
	b.runOps(boss, ws, ws.hits, 0)
	b.advance(b.animWS)
	b.finished()
}

// nextRound: every living unit, the boss included, by agility x random 950-1050 permil, fastest first.
func (b *Battle) nextRound(order []*Unit) []*Unit {
	var keys [8]float64
	start, n := len(order), 0
	for sd := 0; sd < 2; sd++ {
		for _, u := range b.sides[sd] {
			if !u.alive {
				continue
			}
			k := u.t.agi * float64(950+b.rng.below(101))
			i := n
			for i > 0 && k > keys[i-1] {
				i--
			}
			order = append(order, nil)
			copy(order[start+i+1:], order[start+i:start+n])
			copy(keys[i+1:n+1], keys[i:n])
			order[start+i], keys[i] = u, k
			n++
		}
	}
	return order
}

// bossPick is subjugation_battle.pick for the boss in the game flow: any fighter it can reach, drawn at random.
func (b *Battle) bossPick(notBad bool) *Unit {
	var es, ok [3]*Unit
	n, k := 0, 0
	for _, e := range b.sides[0] {
		if !e.alive {
			continue
		}
		if hasProvoke(e) {
			return e
		}
		es[n] = e
		n++
		if !b.bad(e) {
			ok[k] = e
			k++
		}
	}
	if notBad && k > 0 {
		es, n = ok, k
	}
	if n > 1 {
		b.chanceDraws++
		return es[b.rng.below(n)]
	}
	return es[0]
}

// bossAsks: the boss asks for its next skills once it has rested (subjugation_battle.boss_asks).
func (b *Battle) bossAsks() {
	s := b.sub
	if len(s.asked) > 0 || !s.askSet || b.t < s.askAt || b.down() || !b.boss.alive {
		return
	}
	chains := b.r.sBossChains[s.phase.order]
	if chains == nil {
		chains = [][]int{{4}, {4}}
	}
	i := s.chain
	if i >= len(chains) {
		i = len(chains) - 2 + (s.chain-len(chains))%2
	}
	s.chain++
	for k, slot := range chains[i] {
		s.asked = append(s.asked, ask{s.askAt + float64(k)*b.r.sBossPair, slot})
	}
	s.askSet = false
}

// runSubGame is subjugation_battle.run_game: a wave as a recorded fight goes.
// companionTurn is the fighter whose companion casts next (COMP_TURNS): the one ready first opens, then in turns.
func (b *Battle) companionTurn() *Unit {
	turn, n := b.r.sCompTurn, len(b.r.sCompTurn)
	var best *Unit
	var bestComp float64
	bestAt := 0
	for _, u := range b.sides[0] {
		if !u.alive || !u.hasComp {
			continue
		}
		at := turn[u.t.slotRank]
		if b.sub.compLast >= 0 {
			at = ((at-b.sub.compLast-1)%n + n) % n
			if best == nil || at < bestAt {
				best, bestAt = u, at
			}
		} else if best == nil || u.comp < bestComp || (u.comp == bestComp && at < bestAt) {
			best, bestComp, bestAt = u, u.comp, at
		}
	}
	return best
}

func (b *Battle) runSubGame() {
	s, r, boss := b.sub, b.r, b.boss
	b.advance(r.sOpenS * r.pFPS)
	order := s.order[:0]
	for !b.over() {
		b.bossAsks()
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
		bossSlot := -1
		if len(s.asked) > 0 && s.asked[0].since <= b.t && !b.down() {
			best, bt, bside, bslot, bkind = boss, s.asked[0].since, 0, 0, 0
			bossSlot = s.asked[0].slot
		}
		for _, u := range b.sides[0] {
			if !u.alive || hasStun(u) {
				continue
			}
			slot := r.gameSlot[u.t.slotRank]
			if r.sCharSkills && u.gauge >= u.t.cs.gauge*u.gmult {
				if !u.csWaits {
					u.csWaits, u.csReady = true, b.t
				}
				if better(u.csReady, 1, slot, 1) {
					best, bt, bside, bslot, bkind = u, u.csReady, 1, slot, 1
				}
			} else {
				u.csWaits = false
			}
			for i := range u.w {
				if u.w[i] <= 0 {
					if t := b.t + u.w[i]/b.cdRate; better(t, 1, slot, 2+i) {
						best, bt, bside, bslot, bkind = u, t, 1, slot, 2+i
					}
				}
			}
			if r.sCompSkills && u.hasComp && u.comp <= 0 && (r.sCompTurn == nil || b.companionTurn() == u) {
				if t := b.t + u.comp/b.cdRate; better(t, 1, slot, 0) {
					best, bt, bside, bslot, bkind = u, t, 1, slot, 0
				}
			}
		}
		var dur float64
		byBoss := false
		if best != nil {
			u := best
			switch {
			case u == boss:
				byBoss = true
				s.asked = s.asked[1:]
				ws := &boss.t.ws[bossSlot]
				s.bossCasts = append(s.bossCasts, [2]int{int(math.RoundToEven(b.clock())), bossSlot + 1})
				b.runOps(boss, ws, ws.hits, 0)
				dur = r.sBossTime[bossSlot]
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
				if r.sCompTurn != nil {
					s.compLast = r.sCompTurn[u.t.slotRank]
					for _, v := range b.sides[0] {
						if v.hasComp {
							v.comp = v.t.comp.cd
						}
					}
				}
				dur = b.gComp
			}
		} else {
			if len(order) == 0 {
				order = b.nextRound(order)
			}
			u := order[0]
			order = order[1:]
			if !u.alive || (u == boss && b.down()) {
				continue
			}
			stunned := hasStun(u)
			b.countTurn(u)
			if stunned || !b.anyEnemy(u) {
				b.advance(float64(r.pStep))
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
			if u == boss {
				dur = r.sBossNaTime
			} else {
				dur = b.gNABase + b.gNAHit*float64(g)
			}
		}
		b.wsHold = r.sSkillHold && best != nil && !byBoss
		b.advance(dur)
		b.wsHold = false
		if byBoss && len(s.asked) == 0 && !b.down() {
			s.askAt, s.askSet = b.t+r.sBossRest, true
		}
	}
}

func (b *Battle) RunSub() WaveResult {
	s := b.sub
	if b.r.sFlowGame {
		b.runSubGame()
	} else {
		b.advance(b.r.sOpenS * b.r.pFPS)
	}
	order := s.order[:0]
	heldUntil := -1.0
	for !b.r.sFlowGame && !b.over() {
		if s.casting && s.castLeft <= 0 && !b.down() {
			b.bossSkill()
		} else if b.t < heldUntil && !b.down() {
			b.advance(float64(b.r.pStep))
		} else {
			if len(order) < 2 {
				order = b.nextRound(order)
			}
			u := order[0]
			order = order[1:]
			if !u.alive {
				continue
			}
			if u == b.boss {
				if !b.down() {
					heldUntil = b.t + b.r.sBossTurnS*b.r.pFPS
					b.finished()
				}
				continue
			}
			found := -1
			for i, r := range s.queue {
				if r.u == u {
					found = i
					break
				}
			}
			if found >= 0 {
				slot := s.queue[found].slot
				s.queue = append(s.queue[:found], s.queue[found+1:]...)
				if u.w[slot] <= 0 {
					b.partySkill(u, slot)
				} else {
					b.normalAttack(u)
				}
			} else {
				b.normalAttack(u)
			}
		}
	}
	r := WaveResult{Damage: math.RoundToEven(s.dealt), Knockdowns: s.knockdowns, T: round1(b.clock()), BossCasts: s.bossCasts}
	if r.BossCasts == nil {
		r.BossCasts = [][2]int{}
	}
	if s.hasKdAt {
		at := s.kdAt
		r.KdAt = &at
	}
	if s.knockdowns == 0 {
		r.Gauge = s.gaugeValue
	}
	for _, u := range b.sides[0] {
		if u.alive {
			r.Standing++
		}
	}
	return r
}
