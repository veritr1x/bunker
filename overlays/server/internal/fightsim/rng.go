package fightsim

// Python's random.Random: MT19937 seeded as CPython seeds it from an int,
// with random() and shuffle() drawing as CPython draws.

type Rand struct {
	mt  [624]uint32
	idx int
	// the state right after seeding and its first twist, for the seeds seen: a bake starts millions of fights
	// from the same few seeds, and seeding cost a sixth of a fight
	seeded map[uint32]*[624]uint32
}

const seedsKept = 64

func NewRand(seed uint32) *Rand {
	r := &Rand{}
	r.Seed(seed)
	return r
}

func (r *Rand) initGenrand(s uint32) {
	r.mt[0] = s
	for i := 1; i < 624; i++ {
		r.mt[i] = 1812433253*(r.mt[i-1]^(r.mt[i-1]>>30)) + uint32(i)
	}
	r.idx = 624
}

// Seed is random.seed(n) for 0 <= n < 2**32: init_by_array with the one key n.
func (r *Rand) Seed(seed uint32) {
	if st, ok := r.seeded[seed]; ok {
		r.mt, r.idx = *st, 0
		return
	}
	r.seedFresh(seed)
	r.twist() // a draw would do it first anyway
	if len(r.seeded) < seedsKept {
		if r.seeded == nil {
			r.seeded = map[uint32]*[624]uint32{}
		}
		st := r.mt
		r.seeded[seed] = &st
	}
}

func (r *Rand) seedFresh(seed uint32) {
	r.initGenrand(19650218)
	i, j := 1, 0
	for k := 624; k > 0; k-- {
		r.mt[i] = (r.mt[i] ^ ((r.mt[i-1] ^ (r.mt[i-1] >> 30)) * 1664525)) + seed + uint32(j)
		i++
		j = 0 // the key has one word
		if i >= 624 {
			r.mt[0] = r.mt[623]
			i = 1
		}
	}
	for k := 623; k > 0; k-- {
		r.mt[i] = (r.mt[i] ^ ((r.mt[i-1] ^ (r.mt[i-1] >> 30)) * 1566083941)) - uint32(i)
		i++
		if i >= 624 {
			r.mt[0] = r.mt[623]
			i = 1
		}
	}
	r.mt[0] = 0x80000000
}

func (r *Rand) twist() {
	const upper, lower = 0x80000000, 0x7fffffff
	mt := &r.mt
	for k := 0; k < 624; k++ {
		y := (mt[k] & upper) | (mt[(k+1)%624] & lower)
		v := mt[(k+397)%624] ^ (y >> 1)
		if y&1 != 0 {
			v ^= 0x9908b0df
		}
		mt[k] = v
	}
	r.idx = 0
}

func (r *Rand) u32() uint32 {
	if r.idx >= 624 {
		r.twist()
	}
	y := r.mt[r.idx]
	r.idx++
	y ^= y >> 11
	y ^= (y << 7) & 0x9d2c5680
	y ^= (y << 15) & 0xefc60000
	y ^= y >> 18
	return y
}

func (r *Rand) Random() float64 {
	a := r.u32() >> 5
	b := r.u32() >> 6
	return (float64(a)*67108864.0 + float64(b)) * (1.0 / 9007199254740992.0)
}

// below is random._randbelow_with_getrandbits for n < 2**32.
func (r *Rand) below(n int) int {
	k := 0
	for x := n; x > 0; x >>= 1 {
		k++
	}
	for {
		v := int(r.u32() >> (32 - uint(k)))
		if v < n {
			return v
		}
	}
}

// ShuffleInts is random.shuffle on a list of ints.
func (r *Rand) ShuffleInts(x []int) {
	for i := len(x) - 1; i >= 1; i-- {
		j := r.below(i + 1)
		x[i], x[j] = x[j], x[i]
	}
}
