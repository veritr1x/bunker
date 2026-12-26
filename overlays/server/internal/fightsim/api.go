// Package fightsim runs Deck Builder's fights: the Arena fight and the
// Subjugation wave of Pod Programs' Python simulator
// (android/app/src/main/python/deckbuilder/sim), ported statement by
// statement so that every result is the same number, about 25 to 50 times
// as fast.
//
// Python still builds the fighters (stats, compiled skills) and sends them
// with the rules' numbers; this package only fights. See Answer for the
// request.
//
// Three things keep the results bit-identical, and a change here must keep
// them:
//   - a product that is then added or subtracted is written float64(x*y), so
//     Go does not fuse the two operations (it would on ARM), which rounds once
//     where Python rounds twice;
//   - the rules' numbers are variables, never Go constants: constant
//     arithmetic is exact, Python's is not;
//   - Rand draws exactly as Python's random.Random does.
package fightsim

import (
	"encoding/json"
	"errors"
	"fmt"
	"math"
	"runtime"
	"strconv"
	"sync"
)

// Rules are the simulator's numbers (rules.PARAMS and the tables beside it)
// and the names met while reading the fighters.
type Rules struct {
	pBlighted, pHaste, pWeaponShare, pBoardElem, pChainWeight, pTickFrames     float64
	pGaugeWS, pGaugeComp, pGaugeHit, pCdRate, pAgiDouble, pTimeoutMargin, pFPS float64
	game                                                                       bool
	gameSlot                                                                   []int
	pGameNABase, pGameNAHit, pGameKill, pGameWS, pGameCS, pGameComp            float64
	pLifeRate                                                                  float64
	buffCurve                                                                  []float64
	pOpenDelay, pOpenAnim, pFirstNaFrac                                        float64
	pAnimCS, pAnimWS, pAnimNA, pAnimComp, pStep, pFrames                       int
	pGaugeNA                                                                   [6]float64
	pSumCompensated                                                            bool
	runs                                                                       int

	buffKeys  map[string]int
	elems     map[string]int
	elemNName map[int]string
	slotRank  map[string]int
	adv       [8][8]float64
	advRows   [][3]any
	comboBy   []float64

	// Subjugation (subjugation_battle.SUBJUGATION and the constants beside it)
	sCdRate, sBlighted, sAnimScale, sBossTurnS, sOpenS float64
	sHitCapDown, sGaugeShare, sBossResist              float64
	sBossCast                                          map[int]float64
	sFlowGame, sCharSkills, sCompSkills, sSkillHold    bool
	sCompTurn                                          []int // by slot rank: its place in the companions' turns; nil = no turns
	sLifeRate, sHaste, sGameScale                      float64
	sBossPair, sBossRest, sBossNaTime                  float64
	sBossFirst, sBossTime                              map[int]float64
	sBossChains                                        map[int][][]int
	sNoCooldown                                        map[int]bool
	pveK                                               [8][8]float64 // PvE coefficient / the Arena's, by attacker and target element
	weakTo                                             [8]int        // the element with the advantage over this one, or -1
}

// RulesJ is the rules part of a request.
type RulesJ struct {
	P     map[string]any `json:"P"`     // rules.PARAMS
	Combo []float64      `json:"combo"` // the combo coefficient for every count (rules._combo_table)
	// BuffCurve: what an attack or defence buff total of 0, 1, 2... thousandths adds, in thousandths (rules.buff_curve)
	BuffCurve []float64         `json:"buff_curve"`
	Adv       [][]any           `json:"adv"`   // rules.ADV as [attacker element, target element, coefficient], in its order
	Elemn     map[string]string `json:"elemn"` // rules.ELEMN
	// Sum is how the sender's Python adds floats in sum(): "compensated"
	// (Python 3.12 and later) or "plain". The HP shares differ in the last
	// digit between the two.
	Sum string `json:"sum"`
}

// SubjugationJ holds the Subjugation numbers, the bosses and the waves to run.
type SubjugationJ struct {
	Sub            map[string]any     `json:"sub"` // subjugation_battle.SUBJUGATION
	BossCast       map[string]float64 `json:"boss_cast"`
	BossNoCooldown []int              `json:"boss_no_cooldown"`
	BossTime       map[string]float64 `json:"boss_time"`    // FLOW "game": frames a boss skill takes, by slot
	BossNaTime     float64            `json:"boss_na_time"` // and its normal attack
	BossChains     map[string][][]int `json:"boss_chains"`  // the skills the boss asks for, by wave
	HitCapDown     float64            `json:"hit_cap_down"`
	GaugeShare     float64            `json:"gauge_skill_share"`
	Pve            []float64          `json:"pve"` // advantage, disadvantage
	BossResist     float64            `json:"boss_resist"`
	Bosses         []BossJ            `json:"bosses"`
	Waves          []WaveJ            `json:"waves"`
}

type BossJ struct {
	Unit   tmplJ    `json:"unit"`
	Phases []PhaseJ `json:"phases"`
}

type PhaseJ struct {
	Order      int                    `json:"order"`
	Frames     float64                `json:"frames"`
	Thresholds [][]any                `json:"thresholds"` // [at, down, frames, ratio]
	GaugeRows  map[string][][]float64 `json:"gauge_rows"`
}

// WaveJ is one wave: a party (an index into sides) against a boss's phase.
type WaveJ struct {
	Party int     `json:"party"`
	Boss  int     `json:"boss"`
	Phase int     `json:"phase"`
	Gauge float64 `json:"gauge"`
	Seed  uint32  `json:"seed"`
}

// Request is what Answer reads.
type Request struct {
	Rules RulesJ `json:"rules"`
	// Units: fighters that sides name by index ("of") in place of repeating
	// them. A side's fighter is then {"of", "slot", "hp", "atk", "df", "agi",
	// "crit", "critdmg", "comp_atk"}: the same skills with those stats.
	Units []tmplJ   `json:"units"`
	Sides [][]tmplJ `json:"sides"` // each side: its fighters in slot order, each with "slot"
	// Arena: pairs of [attacker, defender] indexes into sides, each scored as
	// battle.score does (both openings, runs seeds; 0 = the rules' "runs").
	Arena [][2]int `json:"arena"`
	Runs  int      `json:"runs"`
	// Fights: single fights, [attacker, defender, 1 when the attacker's start
	// skills go first (0: the defender's), seed].
	Fights      [][4]int      `json:"fights"`
	Threads     int           `json:"threads"` // 0: every processor thread
	Subjugation *SubjugationJ `json:"subjugation"`
}

// WaveResult is subjugation_battle's result of a wave, without "per".
type WaveResult struct {
	Damage     float64  `json:"damage"`
	Knockdowns int      `json:"knockdowns"`
	KdAt       *float64 `json:"kd_at"`
	Gauge      float64  `json:"gauge"`
	T          float64  `json:"t"`
	Standing   int      `json:"standing"`
	BossCasts  [][2]int `json:"boss_casts"`
}

// Reply is Answer's data.
type Reply struct {
	Arena [][2]float64 `json:"arena,omitempty"` // (win share, margin) per pair
	// Fights: [1 when the attacker won, the attacker's HP share, the defender's, seconds, chance draws] per fight
	Fights [][5]float64 `json:"fights,omitempty"`
	Waves  []WaveResult `json:"waves,omitempty"`
}

type crash string

func must(ok bool, format string, a ...any) {
	if !ok {
		panic(crash(fmt.Sprintf(format, a...)))
	}
}

func num(m map[string]any, k string) float64 {
	v, ok := m[k].(float64)
	must(ok, "the rule %s is not a number", k)
	return v
}

// NewRules reads the rules of a request. Only the default rules are ported
// (the queue engine with the game or the hybrid action model, the game's damage formula,
// smart targets); anything else is refused.
func NewRules(j *RulesJ) (r *Rules, err error) {
	defer catch(&err)
	r = &Rules{buffKeys: map[string]int{"Agility": kAgility, "Attack": kAttack, "CriticalRatio": kCritRatio, "CriticalAttack": kCritAttack, "Vitality": kVitality},
		elems: map[string]int{}, elemNName: map[int]string{}, slotRank: map[string]int{}}
	P := j.P
	for k, want := range map[string]any{"ENGINE": "queue", "DAMAGE": "game", "TARGET_RULE": "smart", "COMP_TARGET": "reliance",
		"TIE_ORDER": "defender_first", "TIMEOUT_RULE": "hp_ratio", "COMBO": "table", "COMBO_RESET": "other_side_acts", "COMBO_COUNT_NA": true,
		"AGI_BUILD": 0.0, "FOCUS_CID": 0.0, "OPEN_INTERLEAVE": false, "HOLD_VS_DAUNTLESS": false, "ATTACKER_MANUAL": true} {
		must(P[k] == want, "only %s = %v is ported, the rules say %v", k, want, P[k])
	}
	r.pBlighted, r.pHaste, r.pWeaponShare = num(P, "BLIGHTED"), num(P, "HASTE_MULT"), num(P, "WEAPON_SHARE")
	r.pBoardElem, r.pChainWeight, r.pTickFrames = num(P, "BOARD_ELEM_DMG"), num(P, "CHAIN_WEIGHT"), num(P, "TICK_FRAMES")
	r.pGaugeWS, r.pGaugeComp, r.pGaugeHit = num(P, "GAUGE_WS"), num(P, "GAUGE_COMP"), num(P, "GAUGE_HIT_TAKEN")
	r.pLifeRate = num(P, "LIFE_RATE")
	r.pGameNABase, r.pGameNAHit, r.pGameKill = num(P, "GAME_NA_BASE"), num(P, "GAME_NA_HIT"), num(P, "GAME_KILL")
	r.pGameWS, r.pGameCS, r.pGameComp = num(P, "GAME_WS"), num(P, "GAME_CS"), num(P, "GAME_COMP")
	switch P["ACTION_MODEL"] {
	case "hybrid":
	case "game":
		r.game = true
	default:
		must(false, "only ACTION_MODEL = hybrid or game is ported, the rules say %v", P["ACTION_MODEL"])
	}
	must(len(j.BuffCurve) > 1, "the rules carry no buff curve")
	r.buffCurve = j.BuffCurve
	r.pCdRate, r.pAgiDouble, r.pTimeoutMargin, r.pFPS = num(P, "CD_RATE"), num(P, "AGI_DOUBLE_RATIO"), num(P, "TIMEOUT_MARGIN"), num(P, "FPS")
	r.pOpenDelay, r.pOpenAnim, r.pFirstNaFrac = num(P, "OPEN_DELAY"), num(P, "OPEN_ANIM"), num(P, "FIRST_NA_FRAC")
	r.pAnimCS, r.pAnimWS, r.pAnimNA, r.pAnimComp = int(num(P, "ANIM_CS")), int(num(P, "ANIM_WS")), int(num(P, "ANIM_NA")), int(num(P, "ANIM_COMP"))
	r.pStep, r.pFrames = int(num(P, "STEP")), int(num(P, "DURATION_S")*num(P, "FPS"))
	r.runs = int(num(P, "runs"))
	gna, ok := P["GAUGE_NA"].(map[string]any)
	must(ok, "the rule GAUGE_NA is not a table")
	for i := range r.pGaugeNA {
		r.pGaugeNA[i] = 50
		if v, ok := gna[strconv.Itoa(i)].(float64); ok {
			r.pGaugeNA[i] = v
		}
	}
	order, ok := P["SLOT_ORDER"].([]any)
	must(ok, "the rule SLOT_ORDER is not a list")
	for i, s := range order {
		name, ok := s.(string)
		must(ok, "a slot of SLOT_ORDER is not a name")
		r.slotRank[name] = i
	}
	{
		order, ok := P["GAME_SLOT_ORDER"].([]any)
		must(ok && len(order) == len(r.slotRank), "the rule GAME_SLOT_ORDER does not name every slot")
		r.gameSlot = make([]int, len(order))
		for i, s := range order {
			name, _ := s.(string)
			rank, known := r.slotRank[name]
			must(known, "GAME_SLOT_ORDER names the slot %v, which SLOT_ORDER does not", s)
			r.gameSlot[rank] = i
		}
	}
	switch j.Sum {
	case "compensated":
		r.pSumCompensated = true
	case "plain":
	default:
		must(false, `"sum" must be "compensated" or "plain"`)
	}
	for k, name := range j.Elemn {
		id, e := strconv.Atoi(k)
		must(e == nil, "an element number is not a number: %s", k)
		r.elemNName[id] = name
		r.elemID(name)
	}
	for i := range r.adv {
		for k := range r.adv[i] {
			r.adv[i][k] = 1.0
		}
	}
	for _, row := range j.Adv {
		must(len(row) == 3, "a row of adv does not have 3 values")
		a, ok1 := row[0].(string)
		d, ok2 := row[1].(string)
		v, ok3 := row[2].(float64)
		must(ok1 && ok2 && ok3, "a row of adv is not [element, element, number]")
		r.adv[r.elemID(a)][r.elemID(d)] = v
		r.advRows = append(r.advRows, [3]any{r.elemID(a), r.elemID(d), v})
	}
	r.comboBy = j.Combo
	return r, nil
}

func (r *Rules) elemID(name string) int {
	if name == "" {
		return -1
	}
	if id, ok := r.elems[name]; ok {
		return id
	}
	id := len(r.elems)
	must(id < len(r.adv), "more elements than the table holds")
	r.elems[name] = id
	return id
}

// Sides reads the fighters of every side. units: the fighters a side may name by index.
func (r *Rules) Sides(units []tmplJ, in [][]tmplJ) (sides [][]*Tmpl, err error) {
	defer catch(&err)
	pool := make([]*Tmpl, len(units))
	for i := range units {
		if units[i].Slot == "" {
			for name := range r.slotRank { // a pooled fighter has no slot of its own
				units[i].Slot = name
				break
			}
		}
		pool[i] = r.mkTmpl(&units[i])
	}
	sides = make([][]*Tmpl, len(in))
	for i := range in {
		must(len(in[i]) <= 3, "side %d has %d fighters, at most 3 fight", i, len(in[i]))
		for k := range in[i] {
			j := &in[i][k]
			if j.Of == nil {
				sides[i] = append(sides[i], r.mkTmpl(j))
				continue
			}
			must(*j.Of >= 0 && *j.Of < len(pool), "side %d names unit %d, there are %d", i, *j.Of, len(pool))
			rank, known := r.slotRank[j.Slot]
			must(known, "a fighter stands in slot %q, which the rules do not name", j.Slot)
			t := *pool[*j.Of]
			t.slotRank, t.hp, t.atk, t.df, t.agi, t.crit, t.critdmg = rank, j.Hp, j.Atk, j.Df, j.Agi, j.Crit, j.Critdmg
			if t.comp != nil && j.CompAtk != nil {
				comp := *t.comp
				comp.atk = *j.CompAtk
				t.comp = &comp
			}
			sides[i] = append(sides[i], &t)
		}
	}
	return sides, nil
}

type boss struct {
	unit   *Tmpl
	phases []*Phase
}

// subjugation reads the Subjugation numbers and the bosses.
func (r *Rules) subjugation(j *SubjugationJ) (bosses []boss, err error) {
	defer catch(&err)
	switch j.Sub["FLOW"] {
	case "game":
		r.sFlowGame = true
		r.sCharSkills, r.sCompSkills = j.Sub["CHARACTER_SKILLS"] == true, j.Sub["COMPANION_SKILLS"] == true
		r.sSkillHold = j.Sub["SKILL_HOLD"] == true
		r.sCompTurn = nil
		if turns, _ := j.Sub["COMP_TURNS"].([]any); len(turns) > 0 {
			must(len(turns) == len(r.slotRank), "COMP_TURNS does not name every slot")
			r.sCompTurn = make([]int, len(turns))
			for i, s := range turns {
				name, _ := s.(string)
				rank, known := r.slotRank[name]
				must(known, "COMP_TURNS names the slot %v, which SLOT_ORDER does not", s)
				r.sCompTurn[rank] = i
			}
		}
		r.sLifeRate, r.sHaste, r.sGameScale = num(j.Sub, "LIFE_RATE"), num(j.Sub, "HASTE"), num(j.Sub, "GAME_SCALE")
		r.sBossPair, r.sBossRest, r.sBossNaTime = num(j.Sub, "BOSS_PAIR"), num(j.Sub, "BOSS_REST"), j.BossNaTime
		first, ok := j.Sub["BOSS_FIRST"].(map[string]any)
		must(ok, "BOSS_FIRST is not a table")
		r.sBossFirst, r.sBossTime, r.sBossChains = map[int]float64{}, map[int]float64{}, map[int][][]int{}
		for k, v := range first {
			i, e := strconv.Atoi(k)
			f, isNum := v.(float64)
			must(e == nil && isNum, "BOSS_FIRST holds %s: %v", k, v)
			r.sBossFirst[i] = f
		}
		for k, v := range j.BossTime {
			i, e := strconv.Atoi(k)
			must(e == nil, "a boss skill slot is not a number: %s", k)
			r.sBossTime[i] = v
		}
		for k, v := range j.BossChains {
			i, e := strconv.Atoi(k)
			must(e == nil && len(v) >= 2, "the boss's skills of wave %s are not two lists or more", k)
			r.sBossChains[i] = v
		}
	case "rounds":
		must(j.Sub["CHARACTER_SKILLS"] == false, "the rounds flow is only ported without character skills")
	default:
		must(false, "only FLOW = game or rounds is ported, the rules say %v", j.Sub["FLOW"])
	}
	must(len(j.Pve) == 2, "pve must hold the advantage and the disadvantage")
	r.sCdRate, r.sBlighted, r.sAnimScale = num(j.Sub, "CD_RATE"), num(j.Sub, "BLIGHTED"), num(j.Sub, "ANIM_SCALE")
	r.sBossTurnS, r.sOpenS = num(j.Sub, "BOSS_TURN_S"), num(j.Sub, "OPEN_S")
	r.sHitCapDown, r.sGaugeShare, r.sBossResist = j.HitCapDown, j.GaugeShare, j.BossResist
	r.sBossCast, r.sNoCooldown = map[int]float64{}, map[int]bool{}
	for k, v := range j.BossCast {
		i, e := strconv.Atoi(k)
		must(e == nil, "a boss skill slot is not a number: %s", k)
		r.sBossCast[i] = v
	}
	for _, i := range j.BossNoCooldown {
		r.sNoCooldown[i] = true
	}
	for i := range r.weakTo {
		r.weakTo[i] = -1
	}
	for i := range r.pveK {
		for k := range r.pveK[i] {
			a, pve := r.adv[i][k], 1.0
			if a > 1 {
				pve = j.Pve[0]
			} else if a < 1 {
				pve = j.Pve[1]
			}
			r.pveK[i][k] = pve / a
		}
	}
	for _, row := range r.advRows {
		if d := row[1].(int); row[2].(float64) > 1 && r.weakTo[d] < 0 {
			r.weakTo[d] = row[0].(int)
		}
	}
	for i := range j.Bosses {
		bj := &j.Bosses[i]
		b := boss{unit: r.mkTmpl(&bj.Unit)}
		must(len(b.unit.ws) >= 5, "a boss needs its 5 skills, this one has %d", len(b.unit.ws))
		for _, pj := range bj.Phases {
			p := &Phase{order: pj.Order, frames: pj.Frames, gaugeRows: map[int][][3]float64{}}
			for _, t := range pj.Thresholds {
				must(len(t) == 4, "a threshold does not have 4 values")
				at, ok1 := t[0].(float64)
				down, ok2 := t[1].(bool)
				frames, ok3 := t[2].(float64)
				ratio, ok4 := t[3].(float64)
				must(ok1 && ok2 && ok3 && ok4, "a threshold is not [number, true or false, number, number]")
				p.thresholds = append(p.thresholds, Threshold{at, down, frames, ratio})
			}
			for k, rows := range pj.GaugeRows {
				n, e := strconv.Atoi(k)
				must(e == nil, "a gauge row's hit count is not a number: %s", k)
				if n > p.maxRow {
					p.maxRow = n
				}
				for _, row := range rows {
					must(len(row) == 3, "a gauge row does not have 3 values")
					p.gaugeRows[n] = append(p.gaugeRows[n], [3]float64{row[0], row[1], row[2]})
				}
			}
			b.phases = append(b.phases, p)
		}
		bosses = append(bosses, b)
	}
	return bosses, nil
}

func catch(err *error) {
	if caught := recover(); caught != nil {
		if c, ok := caught.(crash); ok {
			*err = errors.New(string(c))
			return
		}
		*err = fmt.Errorf("fight simulator: %v", caught)
	}
}

// round4 is Python's round(x, 4).
func round4(x float64) float64 {
	v, _ := strconv.ParseFloat(strconv.FormatFloat(x, 'f', 4, 64), 64)
	return v
}

// Score is battle.score: the attacker's win share and margin over both
// openings and runs seeds. When seed 0's fight drew nothing that could change
// it, every seed is that fight.
func (r *Rules) Score(att, dfn []*Tmpl, runs int, rng *Rand) (winShare, margin float64) {
	if runs <= 0 {
		runs = r.runs
	}
	wins := 0.0
	for _, manual := range [2]bool{true, false} {
		var once *Result
		for seed := 0; seed < runs; seed++ {
			var res Result
			if once != nil {
				res = *once
			} else {
				rng.Seed(uint32(seed))
				res = NewBattle(r, att, dfn, rng, manual).Run()
				if seed == 0 && res.Chance == 0 {
					once = &res
				}
			}
			if res.Win == "A" {
				wins++
			}
			margin += res.HpA - res.HpD
		}
	}
	k := float64(runs * 2)
	return round4(wins / k), round4(margin / k)
}

// Wave is subjugation_battle.wave.
func (r *Rules) Wave(party []*Tmpl, b *boss, phase int, gauge float64, seed uint32, rng *Rand) WaveResult {
	rng.Seed(seed)
	return NewSub(r, party, b.unit, b.phases[phase], rng, gauge).RunSub()
}

// each runs do(i, rng) for every i below n on threads threads (0: all the processor's).
func each(n, threads int, do func(i int, rng *Rand)) (err error) {
	workers := runtime.NumCPU()
	if threads > 0 && threads < workers {
		workers = threads
	}
	if workers > n {
		workers = n
	}
	var wg sync.WaitGroup
	var mu sync.Mutex
	for w := 0; w < workers; w++ {
		wg.Add(1)
		go func(w int) {
			defer wg.Done()
			var e error
			defer func() {
				if e != nil {
					mu.Lock()
					err = e
					mu.Unlock()
				}
			}()
			defer catch(&e)
			rng := NewRand(0)
			for i := w; i < n; i += workers {
				do(i, rng)
			}
		}(w)
	}
	wg.Wait()
	return err
}

// Run answers a request.
func Run(q *Request) (*Reply, error) {
	r, err := NewRules(&q.Rules)
	if err != nil {
		return nil, err
	}
	sides, err := r.Sides(q.Units, q.Sides)
	if err != nil {
		return nil, err
	}
	out := &Reply{}
	for _, p := range q.Arena {
		if p[0] < 0 || p[0] >= len(sides) || p[1] < 0 || p[1] >= len(sides) {
			return nil, fmt.Errorf("a pair names side %d or %d, there are %d", p[0], p[1], len(sides))
		}
	}
	if len(q.Arena) > 0 {
		out.Arena = make([][2]float64, len(q.Arena))
		if err := each(len(q.Arena), q.Threads, func(i int, rng *Rand) {
			w, m := r.Score(sides[q.Arena[i][0]], sides[q.Arena[i][1]], q.Runs, rng)
			out.Arena[i] = [2]float64{w, m}
		}); err != nil {
			return nil, err
		}
	}
	for _, f := range q.Fights {
		if f[0] < 0 || f[0] >= len(sides) || f[1] < 0 || f[1] >= len(sides) || f[3] < 0 {
			return nil, fmt.Errorf("a fight names side %d or %d (there are %d) or seed %d", f[0], f[1], len(sides), f[3])
		}
	}
	if len(q.Fights) > 0 {
		out.Fights = make([][5]float64, len(q.Fights))
		if err := each(len(q.Fights), q.Threads, func(i int, rng *Rand) {
			f := q.Fights[i]
			rng.Seed(uint32(f[3]))
			res := NewBattle(r, sides[f[0]], sides[f[1]], rng, f[2] != 0).Run()
			won := 0.0
			if res.Win == "A" {
				won = 1
			}
			out.Fights[i] = [5]float64{won, res.HpA, res.HpD, res.T, float64(res.Chance)}
		}); err != nil {
			return nil, err
		}
	}
	if s := q.Subjugation; s != nil {
		bosses, err := r.subjugation(s)
		if err != nil {
			return nil, err
		}
		for _, w := range s.Waves {
			if w.Party < 0 || w.Party >= len(sides) || w.Boss < 0 || w.Boss >= len(bosses) || w.Phase < 0 || w.Phase >= len(bosses[w.Boss].phases) {
				return nil, fmt.Errorf("a wave names party %d, boss %d or phase %d that is not there", w.Party, w.Boss, w.Phase)
			}
			if math.IsNaN(w.Gauge) {
				return nil, errors.New("a wave's gauge is not a number")
			}
		}
		out.Waves = make([]WaveResult, len(s.Waves))
		if err := each(len(s.Waves), q.Threads, func(i int, rng *Rand) {
			w := s.Waves[i]
			out.Waves[i] = r.Wave(sides[w.Party], &bosses[w.Boss], w.Phase, w.Gauge, w.Seed, rng)
		}); err != nil {
			return nil, err
		}
	}
	return out, nil
}

// IsRequest reports whether raw is a request for fights ({"action": "fights", ...}).
func IsRequest(raw []byte) bool {
	var q struct {
		Action string `json:"action"`
	}
	return json.Unmarshal(raw, &q) == nil && q.Action == "fights"
}

// Answer runs the fights of a JSON request and returns the JSON reply
// {"ok": true, "data": Reply} or {"ok": false, "error": "..."}, as the
// server's save edits answer.
func Answer(raw []byte) string {
	fail := func(err error) string {
		b, _ := json.Marshal(map[string]any{"ok": false, "error": err.Error()})
		return string(b)
	}
	var q Request
	if err := json.Unmarshal(raw, &q); err != nil {
		return fail(err)
	}
	reply, err := Run(&q)
	if err != nil {
		return fail(err)
	}
	b, err := json.Marshal(map[string]any{"ok": true, "data": reply})
	if err != nil {
		return fail(err)
	}
	return string(b)
}
