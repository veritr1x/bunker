package fightsim

import (
	"strings"
)

// ---- the exported fighters, as Python built them ----

type stJ struct {
	Type      int         `json:"type"`
	Ben       bool        `json:"ben"`
	Life      []any       `json:"life"`
	Stun      bool        `json:"stun"`
	Provoke   bool        `json:"provoke"`
	Dauntless bool        `json:"dauntless"`
	Defiance  bool        `json:"defiance"`
	Regen     float64     `json:"regen"`
	HitMult   float64     `json:"hit_mult"`
	DealtAdd  float64     `json:"dealt_add"`
	TakenMult *float64    `json:"taken_mult"`
	Chain     []float64   `json:"chain"`
	Resist    [][]float64 `json:"resist"`
	Attr      [][]any     `json:"attr"`
}

type opJ struct {
	Op       string   `json:"op"`
	Scope    *string  `json:"scope"`
	ID       int      `json:"_id"`
	Power    float64  `json:"power"`
	Hits     float64  `json:"hits"`
	Pierce   bool     `json:"pierce"`
	Key      string   `json:"key"`
	Value    float64  `json:"value"`
	Frames   float64  `json:"frames"`
	Prob     *float64 `json:"prob"`
	St       *stJ     `json:"st"`
	Ratio    float64  `json:"ratio"`
	Which    string   `json:"which"`
	Frac     float64  `json:"frac"`
	Mult     float64  `json:"mult"`
	Kinds    float64  `json:"kinds"`
	N        float64  `json:"n"`
	Positive bool     `json:"positive"`
	H0       *float64 `json:"h0"`
}

// corrJ: damage corrections (units.skill_corr), rows as Python lists.
type corrJ struct {
	Attr   [][]any `json:"attr"`
	Recv   [][]any `json:"recv"`
	Hp     [][]any `json:"hp"`
	Always [][]any `json:"always"`
	Hit    [][]any `json:"hit"`
	Crit   [][]any `json:"crit"`
}

type skillJ struct {
	Gauge float64 `json:"gauge"`
	Timed bool    `json:"timed"`
	Cd    float64 `json:"cd"`
	Atk   float64 `json:"atk"`
	Ops   []opJ   `json:"ops"`
	Hits  float64 `json:"hits"`
	Combo *bool   `json:"combo"`
	Corr  *corrJ  `json:"corr"`
}

type tmplJ struct {
	// Of: this fighter is units[Of] of the request with these stats (units.with_stats); the rest is not read.
	Of       *int      `json:"of"`
	CompAtk  *float64  `json:"comp_atk"`
	Slot     string    `json:"slot"`
	Cid      int       `json:"cid"`
	Elem     string    `json:"elem"`
	Cs       skillJ    `json:"cs"`
	Wskills  []skillJ  `json:"wskills"`
	Comp     *skillJ   `json:"comp"`
	Passives []opJ     `json:"passives"`
	Team     [][]any   `json:"team"`
	Na       []float64 `json:"na"`
	Hp       float64   `json:"hp"`
	Atk      float64   `json:"atk"`
	Df       float64   `json:"df"`
	Agi      float64   `json:"agi"`
	Crit     float64   `json:"crit"`
	Critdmg  float64   `json:"critdmg"`
	Corr     *struct {
		Self  corrJ `json:"self"`
		Party corrJ `json:"party"`
		Board bool  `json:"board"`
	} `json:"corr"`
	Mods struct {
		LowStatic  [][]float64 `json:"low_static"`
		LowDyn     float64     `json:"low_dyn"`
		HighStatic [][]float64 `json:"high_static"`
		HighDyn    float64     `json:"high_dyn"`
		Pursuit    [][]float64 `json:"pursuit"`
		FullHp     float64     `json:"full_hp"`
	} `json:"mods"`
}

// ---- the same, ready for the engine ----

const (
	opDmg = iota
	opBuff
	opStatus
	opHeal
	opRevive
	opHpcost
	opAdvance
	opCdmult
	opCleanse
	opPurge
	opRemovebuff
	opOther
)

const (
	scSelf = iota
	scParty
	scSingleAlly
	scDead
	scAllEnemy
	scEnemy
)

type Scope struct {
	kind                                                   int
	withoutSelf, matchAttr, enemy, single, highest, notBad bool
}

type attrMod struct {
	elem  int
	dealt bool
	v     float64
}

type StP struct {
	typ                                     int
	ben, stun, provoke, dauntless, defiance bool
	regen, hitMult, dealtAdd                float64
	hasTaken                                bool
	takenMult                               float64
	hasChain                                bool
	chainLo, chainMult                      float64
	resist                                  [][3]float64
	attr                                    []attrMod
	lifeKind                                byte // f t k h
	lifeV                                   float64
}

type Op struct {
	kind     int
	scope    Scope
	id       int
	power    float64
	hits     int
	h0       int
	pierce   bool
	key      int
	value    float64
	frames   float64
	prob     float64
	st       *StP
	ratio    float64
	cs       bool
	frac     float64
	mult     float64
	kinds    int
	n        int
	positive bool
}

// Corr: the client's damage corrections of a fighter's passives or of one skill.
type attrCorr struct {
	elem    int
	v       float64
	largest bool
}
type hpCorr struct {
	high  bool
	th, v float64
}
type alwaysCorr struct {
	v  float64
	op int // 0 always, 1 at or above an HP share, 2 at or below
	th float64
}
type hitCorr struct {
	lo, up, at float64
	v          float64
}
type critCorr struct {
	critical bool
	v        float64
}
type Corr struct {
	attr, recv []attrCorr
	hp         []hpCorr
	always     []alwaysCorr
	hit        []hitCorr
	crit       []critCorr
}

func (r *Rules) mkCorr(j *corrJ) *Corr {
	c := &Corr{}
	for _, x := range j.Attr {
		c.attr = append(c.attr, attrCorr{r.elemID(x[0].(string)), x[1].(float64), x[2].(bool)})
	}
	for _, x := range j.Recv {
		c.recv = append(c.recv, attrCorr{r.elemID(x[0].(string)), x[1].(float64), x[2].(bool)})
	}
	for _, x := range j.Hp {
		c.hp = append(c.hp, hpCorr{x[0].(bool), x[1].(float64), x[2].(float64)})
	}
	for _, x := range j.Always {
		c.always = append(c.always, alwaysCorr{x[0].(float64), int(x[1].(float64)), x[2].(float64)})
	}
	for _, x := range j.Hit {
		c.hit = append(c.hit, hitCorr{x[0].(float64), x[1].(float64), x[2].(float64), x[3].(float64)})
	}
	for _, x := range j.Crit {
		c.crit = append(c.crit, critCorr{x[0].(bool), x[1].(float64)})
	}
	return c
}

type Skill struct {
	corr       *Corr
	ops        []Op
	hits       float64
	combo      bool
	cd, gauge  float64
	timed      bool
	atk        float64
	anyDmg     bool
	compSingle bool
}

type teamMod struct {
	stat byte // a d h r c
	cond int  // element, or -1
	v    float64
}

type Tmpl struct {
	slotRank                int
	cid, elem               int
	cs                      Skill
	ws                      []Skill
	comp                    *Skill
	passives                []Op
	team                    []teamMod
	naPw, naHits            float64
	hp, atk, df, agi        float64
	crit, critdmg           float64
	lowStatic, highStatic   [][2]float64
	pursuit                 [][2]float64
	lowDyn, highDyn, fullHp float64
	reliance                float64
	corrSelf, corrParty     *Corr
	corrBoard               bool
}

const (
	kAgility = iota
	kAttack
	kCritRatio
	kCritAttack
	kVitality
)

func mkScope(s *string) Scope {
	sc := "self_01"
	if s != nil {
		sc = *s
	}
	out := Scope{enemy: strings.Contains(sc, "enemy"), single: strings.Contains(sc, "single"), highest: strings.Contains(sc, "highest_attack"), notBad: strings.Contains(sc, "not_bad")}
	switch {
	case sc == "self_01":
		out.kind = scSelf
	case strings.HasPrefix(sc, "alive_all_self_party"):
		out.kind = scParty
		out.withoutSelf = strings.Contains(sc, "without_self")
		out.matchAttr = strings.Contains(sc, "match_attribute")
	case strings.HasPrefix(sc, "alive_single_ally"):
		out.kind = scSingleAlly
	case strings.HasPrefix(sc, "dead"):
		out.kind = scDead
	case sc == "alive_all_enemy_01":
		out.kind = scAllEnemy
	case out.enemy:
		out.kind = scEnemy
	default:
		out.kind = scSelf
	}
	return out
}

func (r *Rules) mkSt(j *stJ) *StP {
	p := &StP{typ: j.Type, ben: j.Ben, stun: j.Stun, provoke: j.Provoke, dauntless: j.Dauntless, defiance: j.Defiance,
		regen: j.Regen, hitMult: j.HitMult, dealtAdd: j.DealtAdd}
	if j.TakenMult != nil {
		p.hasTaken, p.takenMult = true, *j.TakenMult
	}
	if len(j.Chain) == 2 {
		p.hasChain, p.chainLo, p.chainMult = true, j.Chain[0], j.Chain[1]
	}
	for _, r := range j.Resist {
		p.resist = append(p.resist, [3]float64{r[0], r[1], r[2]})
	}
	for _, a := range j.Attr {
		el := -2
		if name, ok := r.elemNName[int(a[0].(float64))]; ok {
			el = r.elemID(name)
		}
		p.attr = append(p.attr, attrMod{el, a[1].(string) == "dealt", a[2].(float64)})
	}
	must(len(j.Life) == 2, "a status has no lifetime")
	p.lifeKind = j.Life[0].(string)[0]
	if j.Life[0].(string) == "ticks" {
		p.lifeKind = 'k'
	}
	p.lifeV = j.Life[1].(float64)
	return p
}

func (r *Rules) mkOps(in []opJ) []Op {
	out := make([]Op, len(in))
	for i, j := range in {
		o := Op{scope: mkScope(j.Scope), id: j.ID, power: j.Power, hits: int(j.Hits), pierce: j.Pierce, value: j.Value, frames: j.Frames,
			prob: 1, ratio: j.Ratio, cs: j.Which == "cs", frac: j.Frac, mult: j.Mult, kinds: int(j.Kinds), n: int(j.N), positive: j.Positive}
		if j.Prob != nil {
			o.prob = *j.Prob
		}
		o.h0 = 1
		if j.H0 != nil {
			o.h0 = int(*j.H0)
		}
		switch j.Op {
		case "dmg":
			o.kind = opDmg
		case "buff":
			o.kind = opBuff
			k, ok := r.buffKeys[j.Key]
			if !ok {
				k = len(r.buffKeys)
				r.buffKeys[j.Key] = k
			}
			o.key = k
		case "status":
			o.kind = opStatus
			o.st = r.mkSt(j.St)
		case "heal":
			o.kind = opHeal
		case "revive":
			o.kind = opRevive
		case "hpcost":
			o.kind = opHpcost
		case "advance":
			o.kind = opAdvance
		case "cdmult":
			o.kind = opCdmult
		case "cleanse":
			o.kind = opCleanse
		case "purge":
			o.kind = opPurge
		case "removebuff":
			o.kind = opRemovebuff
		default:
			must(false, "an op the simulator does not know: %s", j.Op)
		}
		out[i] = o
	}
	return out
}

func (r *Rules) mkSkill(j *skillJ) Skill {
	s := Skill{ops: r.mkOps(j.Ops), hits: j.Hits, combo: j.Combo == nil || *j.Combo, cd: j.Cd, gauge: j.Gauge, timed: j.Timed, atk: j.Atk}
	if j.Corr != nil {
		s.corr = r.mkCorr(j.Corr)
	}
	for _, o := range s.ops {
		if o.kind == opDmg {
			s.anyDmg = true
		}
		if o.kind == opStatus && o.st.typ == 43 && o.scope.single {
			s.compSingle = true
		}
	}
	return s
}

func pairs2(in [][]float64) [][2]float64 {
	out := make([][2]float64, len(in))
	for i, x := range in {
		out[i] = [2]float64{x[0], x[1]}
	}
	return out
}

func (r *Rules) mkTmpl(j *tmplJ) *Tmpl {
	rank, known := r.slotRank[j.Slot]
	must(known, "a fighter stands in slot %q, which the rules do not name", j.Slot)
	must(len(j.Na) == 2, "a fighter's normal attack is not [power, hits]")
	must(len(j.Wskills) <= 8, "a fighter has %d weapon skills, at most 8 are read", len(j.Wskills))
	t := &Tmpl{slotRank: rank, cid: j.Cid, elem: r.elemID(j.Elem), cs: r.mkSkill(&j.Cs), passives: r.mkOps(j.Passives),
		naPw: j.Na[0], naHits: j.Na[1], hp: j.Hp, atk: j.Atk, df: j.Df, agi: j.Agi, crit: j.Crit, critdmg: j.Critdmg,
		lowStatic: pairs2(j.Mods.LowStatic), highStatic: pairs2(j.Mods.HighStatic), pursuit: pairs2(j.Mods.Pursuit),
		lowDyn: j.Mods.LowDyn, highDyn: j.Mods.HighDyn, fullHp: j.Mods.FullHp}
	if j.Corr != nil {
		t.corrSelf, t.corrParty, t.corrBoard = r.mkCorr(&j.Corr.Self), r.mkCorr(&j.Corr.Party), j.Corr.Board
	}
	for i := range j.Wskills {
		t.ws = append(t.ws, r.mkSkill(&j.Wskills[i]))
	}
	if j.Comp != nil {
		c := r.mkSkill(j.Comp)
		c.combo = false
		t.comp = &c
	}
	for _, row := range j.Team {
		cond := -1
		if s, ok := row[2].(string); ok && s != "" {
			cond = r.elemID(s)
		}
		var stat byte
		switch row[0].(string) {
		case "atk":
			stat = 'a'
		case "def":
			stat = 'd'
		case "hp":
			stat = 'h'
		case "critrate":
			stat = 'r'
		case "critdmg":
			stat = 'c'
		}
		t.team = append(t.team, teamMod{stat, cond, row[3].(float64)})
	}
	for _, o := range t.cs.ops {
		if o.kind == opStatus && o.st.ben && !o.scope.enemy {
			switch o.st.typ {
			case 44:
				t.reliance += 3
			case 45:
				t.reliance += 2
			case 24, 18:
				t.reliance += 1
			default:
				t.reliance += 0.5
			}
		}
		if o.kind == opHpcost {
			t.reliance += 2
		}
	}
	return t
}
