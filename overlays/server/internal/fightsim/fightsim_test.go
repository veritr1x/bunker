package fightsim

import (
	"encoding/json"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
)

// reference is a file written by android/tools/record_fightsim_golden.py:
// a request beside what the Python simulator found for it.
type reference struct {
	Python  string       `json:"python"`
	Names   []string     `json:"names"`
	Request Request      `json:"request"`
	Fights  [][][]any    `json:"fights"` // per pair: opening x seed, [win, how, t, hpA, hpD, kills A, kills D, chance draws]
	Scores  [][2]float64 `json:"scores"`
	Waves   []WaveResult `json:"waves"`
}

func readReference(t *testing.T, path string) (*reference, []byte) {
	t.Helper()
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	var ref reference
	if err := json.Unmarshal(raw, &ref); err != nil {
		t.Fatal(err)
	}
	return &ref, raw
}

// checkReference replays every fight of a reference file and asks for the
// same numbers, to the last digit.
func checkReference(t *testing.T, path string) {
	ref, _ := readReference(t, path)
	q := &ref.Request
	rules, err := NewRules(&q.Rules)
	if err != nil {
		t.Fatal(err)
	}
	sides, err := rules.Sides(q.Units, q.Sides)
	if err != nil {
		t.Fatal(err)
	}
	if len(ref.Fights) != len(q.Arena) || len(ref.Scores) != len(q.Arena) {
		t.Fatalf("%d pairs, %d fight rows, %d scores", len(q.Arena), len(ref.Fights), len(ref.Scores))
	}
	rng := NewRand(0)
	wrong := 0
	for i, p := range q.Arena {
		for k, want := range ref.Fights[i] {
			rng.Seed(uint32(k % q.Runs))
			r := NewBattle(rules, sides[p[0]], sides[p[1]], rng, k < q.Runs).Run()
			got := []any{r.Win, r.How, r.T, r.HpA, r.HpD, float64(r.KillsA), float64(r.KillsD), float64(r.Chance)}
			if !reflect.DeepEqual(got, want) {
				if wrong++; wrong <= 5 {
					t.Errorf("%s against %s, fight %d:\n python %v\n go     %v", ref.Names[p[0]], ref.Names[p[1]], k, want, got)
				}
			}
		}
	}
	if wrong > 0 {
		t.Errorf("%d Arena fights differ from Python", wrong)
	}

	// The same through the request, as the app asks: scores and waves.
	var answer struct {
		OK    bool   `json:"ok"`
		Error string `json:"error"`
		Data  Reply  `json:"data"`
	}
	request, _ := json.Marshal(q)
	if err := json.Unmarshal([]byte(Answer(request)), &answer); err != nil || !answer.OK {
		t.Fatalf("the request was refused: %v %s", err, answer.Error)
	}
	if !reflect.DeepEqual(answer.Data.Arena, ref.Scores) {
		for i := range ref.Scores {
			if i >= len(answer.Data.Arena) || answer.Data.Arena[i] != ref.Scores[i] {
				t.Errorf("score %d: python %v, go %v", i, ref.Scores[i], answer.Data.Arena)
				break
			}
		}
	}
	// Single fights: the first pairs' fights again, asked one by one.
	for i, f := range q.Fights {
		want := ref.Fights[i/(2*q.Runs)][i%(2*q.Runs)]
		won := 0.0
		if want[0] == "A" {
			won = 1
		}
		if i >= len(answer.Data.Fights) || !reflect.DeepEqual(answer.Data.Fights[i], [5]float64{won, want[3].(float64), want[4].(float64), want[2].(float64), want[7].(float64)}) {
			t.Errorf("single fight %d (%v): python %v, go %v", i, f, want, answer.Data.Fights)
			break
		}
	}
	if len(answer.Data.Waves) != len(ref.Waves) {
		t.Fatalf("%d waves answered, %d recorded", len(answer.Data.Waves), len(ref.Waves))
	}
	for i := range ref.Waves {
		if !reflect.DeepEqual(answer.Data.Waves[i], ref.Waves[i]) {
			got, _ := json.Marshal(answer.Data.Waves[i])
			want, _ := json.Marshal(ref.Waves[i])
			t.Errorf("wave %d (%+v):\n python %s\n go     %s", i, q.Subjugation.Waves[i], want, got)
		}
	}
	t.Logf("%s (Python %s): %d Arena fights, %d waves", path, ref.Python, len(q.Arena)*2*q.Runs, len(ref.Waves))
}

func TestTheFightsOfTheFixtureDecksEqualPythons(t *testing.T) {
	files, err := filepath.Glob("testdata/golden*.json")
	if err != nil || len(files) < 2 {
		t.Fatalf("testdata holds %v (%v)", files, err)
	}
	for _, p := range files {
		checkReference(t, p)
	}
}

// A larger recording, of decks that are not in the repository:
// record_fightsim_golden.py --out FILE --save game.db ... --costumes
func TestTheFightsOfALargerRecordingEqualPythons(t *testing.T) {
	path := os.Getenv("BUNKER_TEST_FIGHTS")
	if path == "" {
		t.Skip("BUNKER_TEST_FIGHTS names no recording")
	}
	for _, p := range strings.Split(path, string(os.PathListSeparator)) {
		checkReference(t, p)
	}
}

func TestRandDrawsAsPythonsRandom(t *testing.T) {
	r := NewRand(0)
	if a, b := r.Random(), r.Random(); a != 0.8444218515250481 || b != 0.7579544029403025 {
		t.Errorf("Random(0): %v %v", a, b)
	}
	if a := NewRand(7).Random(); a != 0.32383276483316237 {
		t.Errorf("Random(7): %v", a)
	}
	if a := NewRand(4294967295).Random(); a != 0.6353574441341173 {
		t.Errorf("Random(2**32-1): %v", a)
	}
	r.Seed(0)
	x := []int{0, 1, 2, 3, 4, 5, 6}
	r.ShuffleInts(x)
	if !reflect.DeepEqual(x, []int{4, 2, 1, 0, 5, 3, 6}) || r.Random() != 0.4049341374504143 {
		t.Errorf("shuffle with seed 0: %v", x)
	}
	r.Seed(0)
	r.ShuffleInts([]int{9}) // nothing to shuffle: no draw
	if r.Random() != 0.8444218515250481 {
		t.Error("a shuffle of one item drew")
	}
	r.Seed(3)
	var got []int
	for i := 0; i < 5; i++ {
		got = append(got, 950+r.below(101)) // randint(950, 1050)
	}
	if !reflect.DeepEqual(got, []int{980, 1025, 1019, 966, 997}) || []int{10, 20, 30}[r.below(3)] != 30 {
		t.Errorf("randint and choice with seed 3: %v", got)
	}
	r.Seed(1)
	for i := 0; i < 700; i++ { // past the first block of 624 words
		r.Random()
	}
	if a := r.Random(); a != 0.0601840957099572 {
		t.Errorf("the 701st draw of seed 1: %v", a)
	}
}

func TestRoundingIsPythons(t *testing.T) {
	for _, c := range [][2]float64{{0.12345, 0.1235}, {1e-5, 0}, {-0.00005, -0.0001}, {0.5, 0.5}} {
		if got := round4(c[0]); got != c[1] {
			t.Errorf("round(%v, 4) = %v, Python says %v", c[0], got, c[1])
		}
	}
	for _, c := range [][2]float64{{2.675, 2.7}, {0.25, 0.2}, {0.35, 0.3}, {59.95, 60.0}} {
		if got := round1(c[0]); got != c[1] {
			t.Errorf("round(%v, 1) = %v, Python says %v", c[0], got, c[1])
		}
	}
}

func TestARequestTheEngineDoesNotKnowIsRefused(t *testing.T) {
	ref, _ := readReference(t, "testdata/golden.json")
	refused := func(what string, change func(q map[string]any)) {
		t.Helper()
		raw, _ := json.Marshal(ref.Request)
		var q map[string]any
		json.Unmarshal(raw, &q)
		delete(q, "subjugation")
		q["arena"] = []any{[]any{0, 1}}
		change(q)
		raw, _ = json.Marshal(q)
		out := Answer(raw)
		if !strings.Contains(out, `"ok":false`) || !strings.Contains(out, `"error":"`) {
			t.Errorf("%s was answered: %.200s", what, out)
		}
	}
	rule := func(k string, v any) func(map[string]any) {
		return func(q map[string]any) { q["rules"].(map[string]any)["P"].(map[string]any)[k] = v }
	}
	refused("another action model", rule("ACTION_MODEL", "turn"))
	refused("another damage formula", rule("DAMAGE", "def_k"))
	refused("a focus target", rule("FOCUS_CID", 31029.0))
	refused("a missing rule", func(q map[string]any) { delete(q["rules"].(map[string]any)["P"].(map[string]any), "CD_RATE") })
	refused("an unknown way to add", func(q map[string]any) { q["rules"].(map[string]any)["sum"] = "" })
	refused("a side that is not there", func(q map[string]any) { q["arena"] = []any{[]any{0, 99}} })
	refused("a side of four", func(q map[string]any) {
		sides := q["sides"].([]any)
		side := sides[0].([]any)
		sides[0] = append(append([]any{}, side...), side[0])
	})
	refused("an unknown op", func(q map[string]any) {
		unit := q["units"].([]any)[0].(map[string]any)
		ops := unit["cs"].(map[string]any)["ops"].([]any)
		ops[0].(map[string]any)["op"] = "teleport"
	})
	refused("a fighter without a normal attack", func(q map[string]any) {
		delete(q["units"].([]any)[0].(map[string]any), "na")
	})
	refused("a fighter that is not among the units", func(q map[string]any) {
		q["sides"].([]any)[0].([]any)[0].(map[string]any)["of"] = 9999
	})
	refused("a fighter in a slot the rules do not name", func(q map[string]any) {
		q["sides"].([]any)[0].([]any)[0].(map[string]any)["slot"] = "X"
	})
	refused("a single fight of a side that is not there", func(q map[string]any) { q["fights"] = []any{[]any{0, 99, 1, 0}} })
	if out := Answer([]byte(`{"action":`)); !strings.Contains(out, `"ok":false`) {
		t.Errorf("broken JSON was answered: %s", out)
	}
}

// Both ways Python adds floats are kept: 3.12 and later compensate.
func TestBothOfPythonsSumsAreKept(t *testing.T) {
	ref, _ := readReference(t, "testdata/golden.json")
	differ := 0
	for _, sum := range []string{"compensated", "plain"} {
		q := ref.Request
		q.Rules.Sum = sum
		q.Subjugation = nil
		reply, err := Run(&q)
		if err != nil {
			t.Fatal(err)
		}
		for i := range reply.Arena {
			if reply.Arena[i] != ref.Scores[i] {
				differ++
			}
		}
	}
	// A score is rounded to 4 places: a last-digit difference in an HP share must not show.
	if differ != 0 {
		t.Errorf("%d scores change with the way floats are added", differ)
	}
}
