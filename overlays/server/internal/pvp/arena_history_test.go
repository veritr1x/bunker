package pvp

import (
	"encoding/json"
	"math/rand/v2"
	"testing"

	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/store"
)

func TestArenaHistoryKeepsTheDeckFaced(t *testing.T) {
	c := &Catalog{}
	cpu := CPU{PlayerId: CpuIdBase + 1, Point: 1200, Costumes: [3]int32{11, 22, 33}}
	ladder := &Ladder{cpus: []CPU{cpu}, points: []int32{cpu.Point}, order: []int{0}}
	deck := BattleDeck(cpu, Profile{Power: 193714}, Strength(cpu.Point, 1000))
	started := store.PvpState{Opponent: cpu.PlayerId, Point: 1000, BattleDeck: deck}
	data, err := json.Marshal(started)
	if err != nil {
		t.Fatal(err)
	}
	var u store.UserState
	if err := json.Unmarshal(data, &u.Ext.Pvp); err != nil {
		t.Fatal(err)
	}

	// The opponent's current appearance may change before a battle finishes.
	cpu.Costumes = [3]int32{44, 55, 66}
	r := rand.New(rand.NewPCG(1, 2))
	c.Finish(&u, masterdata.EntityMPvpSeason{}, ladder, cpu, false, 1, r)
	p := &u.Ext.Pvp
	if got := p.AttackLog[0].Deck; got != deck || p.Opponent != 0 || p.BattleDeck.Power != 0 {
		t.Fatalf("completed battle: deck %+v, pending %+v, opponent %d", got, p.BattleDeck, p.Opponent)
	}

	// A battle started by an older version uses its pre-result strength.
	p.Opponent = cpu.PlayerId
	expected := BattleDeck(cpu, Profile{}, Strength(cpu.Point, p.Point))
	c.Finish(&u, masterdata.EntityMPvpSeason{}, ladder, cpu, false, 2, r)
	if got := p.AttackLog[0].Deck; got != expected {
		t.Fatalf("legacy battle: got %+v, want %+v", got, expected)
	}
}

func TestDefenseHistoryUsesPointsBeforeEachAttack(t *testing.T) {
	dir := dataDir
	SetDataDir(t.TempDir())
	t.Cleanup(func() { SetDataDir(dir) })
	c := &Catalog{}
	cpu := CPU{PlayerId: CpuIdBase + 1, Point: 1000, Costumes: [3]int32{10, 20, 30}}
	ladder := &Ladder{cpus: []CPU{cpu}, points: []int32{cpu.Point}, order: []int{0}}
	var u store.UserState
	p := &u.Ext.Pvp
	p.DefenseDeckNumber, p.DefenseChecked, p.Point = 1, 1, 1200
	points := p.Point
	c.simulateDefense(&u, ladder, 1+2*defenseEvery)
	if len(p.DefenseLog) != 2 {
		t.Fatalf("got %d defense battles", len(p.DefenseLog))
	}
	for i := len(p.DefenseLog) - 1; i >= 0; i-- {
		record := p.DefenseLog[i]
		expected := BattleDeck(cpu, Profile{}, Strength(cpu.Point, points))
		if record.Deck != expected {
			t.Fatalf("defense at %d points: got %+v, want %+v", points, record.Deck, expected)
		}
		points = max(0, points+record.Fluctuation)
	}
}
