package mobile

import (
	"encoding/json"
	"fmt"
	"log"
	"os"
	"path/filepath"
	"sort"
	"sync"
	"sync/atomic"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// More of Pod Programs on a Lunar Tear server: the rewards of finished
// missions, claimed with the game's own call, and read-only looks at the live
// save (the player, items, costumes, weapons, missions). A look reads the
// save from the server as the game's player and changes nothing.

// claimBatch is how many missions one claim names, as a long list in the game.
const claimBatch = 100

// finished lists the missions whose rewards wait, lowest id first.
func finished(user *store.UserState) []int32 {
	var ids []int32
	for id, m := range user.Missions {
		if m.MissionProgressStatusType == int32(model.MissionProgressStatusTypeClear) {
			ids = append(ids, id)
		}
	}
	sort.Slice(ids, func(i, j int) bool { return ids[i] < ids[j] })
	return ids
}

// ClaimMissions collects the rewards of every finished mission, as the
// game's "claim all" does. The server decides what each gives and skips the
// ones whose time is over. Returns {"ok":true,"claimed":n,"rewards":m,"left":k}.
func ClaimMissions(uuid string) string {
	c, err := connectAs(uuid, false)
	if err != nil {
		return opError(err)
	}
	defer c.close()
	user, _, err := c.save()
	if err != nil {
		return opError(err)
	}
	ids := finished(user)
	missions := pb.NewMissionServiceClient(c.grpc)
	rewards := 0
	for start := 0; start < len(ids); start += claimBatch {
		batch := ids[start:min(start+claimBatch, len(ids))]
		got, err := missions.ReceiveMissionRewardsById(c.ctx, &pb.ReceiveMissionRewardsByIdRequest{MissionId: batch})
		if err != nil {
			return opError(fmt.Errorf("after %d of %d missions: %w", start, len(ids), err))
		}
		rewards += len(got.ReceivedPossession) + len(got.OverflowPossession)
	}
	left := len(ids)
	if len(ids) > 0 {
		after, _, err := c.save()
		if err != nil {
			return opError(err)
		}
		left = len(finished(after))
	}
	claimed := len(ids) - left
	log.Printf("[LunarTear] claimed %d of %d finished missions (%d rewards)", claimed, len(ids), rewards)
	if claimed > 0 {
		askTitle()
	}
	b, _ := json.Marshal(map[string]any{"ok": true, "claimed": claimed, "rewards": rewards, "left": left})
	return string(b)
}

// deviceTools is this device's Pod Programs folder, where its own programs
// keep the names of the game's things (names/*.json) once the game files are
// imported. Without them a look shows numbers in place of names; missions
// have no such file and are always shown by number.
var deviceTools atomic.Value // string

var named struct {
	sync.Mutex
	stamp map[string]string
	names map[string]map[int32]string
}

// namesOf reads the names of one kind (costumes, weapons, materials,
// consumables, missions) by id, or nil. It reads a file again only when it
// has changed.
func namesOf(kind string) map[int32]string {
	tools, _ := deviceTools.Load().(string)
	if tools == "" {
		return nil
	}
	// A phone keeps them in that folder; a computer's player in its own Pod
	// Programs folder, two up from the one a server's settings are written in.
	path := filepath.Join(tools, "names", kind+".json")
	info, err := os.Stat(path)
	if err != nil {
		path = filepath.Join(filepath.Dir(filepath.Dir(tools)), "pods", "names", kind+".json")
		if info, err = os.Stat(path); err != nil {
			return nil
		}
	}
	stamp := fmt.Sprintf("%s/%d/%d", path, info.ModTime().UnixNano(), info.Size())
	named.Lock()
	defer named.Unlock()
	if named.stamp[kind] == stamp {
		return named.names[kind]
	}
	data, err := os.ReadFile(path)
	if err != nil {
		return nil
	}
	var file struct {
		Records []struct {
			ID   int32  `json:"id"`
			Name string `json:"name"`
		} `json:"records"`
	}
	if json.Unmarshal(data, &file) != nil {
		return nil
	}
	names := make(map[int32]string, len(file.Records))
	for _, r := range file.Records {
		if r.Name != "" {
			names[r.ID] = r.Name
		}
	}
	if named.stamp == nil {
		named.stamp, named.names = map[string]string{}, map[string]map[int32]string{}
	}
	named.stamp[kind], named.names[kind] = stamp, names
	return names
}

func nameOf(names map[int32]string, word string, id int32) string {
	if n := names[id]; n != "" {
		return n
	}
	return fmt.Sprintf("%s %d", word, id)
}

// lookLimit is the most rows one look shows.
const lookLimit = 600

// look is one read-only table of the save.
type look struct {
	OK      bool       `json:"ok"`
	Columns []string   `json:"columns"`
	Rows    [][]string `json:"rows"`
	Note    string     `json:"note,omitempty"`
}

func lookAt(user *store.UserState, what string) (look, error) {
	out := look{OK: true}
	n := func(v any) string { return fmt.Sprint(v) }
	switch what {
	case "player":
		out.Columns = []string{"", ""}
		out.Rows = [][]string{
			{"Name", user.Profile.Name}, {"Level", n(user.Status.Level)}, {"Player id", n(user.PlayerId)},
			{"Paid gems", n(user.Gem.PaidGem)}, {"Free gems", n(user.Gem.FreeGem)}, {"Gold", n(user.ConsumableItems[1])},
			{"Costumes", n(len(user.Costumes))}, {"Weapons", n(len(user.Weapons))}, {"Companions", n(len(user.Companions))},
			{"Memoirs", n(len(user.Parts))}, {"Finished missions with rewards waiting", n(len(finished(user)))},
		}
	case "items":
		out.Columns = []string{"Item", "Kind", "Count"}
		add := func(kind, word string, owned map[int32]int32, names map[int32]string) {
			ids := make([]int32, 0, len(owned))
			for id, count := range owned {
				if count > 0 {
					ids = append(ids, id)
				}
			}
			sort.Slice(ids, func(i, j int) bool { return ids[i] < ids[j] })
			for _, id := range ids {
				out.Rows = append(out.Rows, []string{nameOf(names, word, id), kind, n(owned[id])})
			}
		}
		add("Item", "Item", user.ConsumableItems, namesOf("consumables"))
		add("Material", "Material", user.Materials, namesOf("materials"))
	case "costumes":
		out.Columns = []string{"Costume", "Level", "Ascended", "Awakened"}
		names := namesOf("costumes")
		list := make([]store.CostumeState, 0, len(user.Costumes))
		for _, c := range user.Costumes {
			list = append(list, c)
		}
		sort.Slice(list, func(i, j int) bool {
			if list[i].Level != list[j].Level {
				return list[i].Level > list[j].Level
			}
			return list[i].CostumeId < list[j].CostumeId
		})
		for _, c := range list {
			out.Rows = append(out.Rows, []string{nameOf(names, "Costume", c.CostumeId), n(c.Level), n(c.LimitBreakCount), n(c.AwakenCount)})
		}
	case "weapons":
		out.Columns = []string{"Weapon", "Level", "Ascended"}
		names := namesOf("weapons")
		list := make([]store.WeaponState, 0, len(user.Weapons))
		for _, w := range user.Weapons {
			list = append(list, w)
		}
		sort.Slice(list, func(i, j int) bool {
			if list[i].Level != list[j].Level {
				return list[i].Level > list[j].Level
			}
			if list[i].WeaponId != list[j].WeaponId {
				return list[i].WeaponId < list[j].WeaponId
			}
			return list[i].UserWeaponUuid < list[j].UserWeaponUuid
		})
		for _, w := range list {
			out.Rows = append(out.Rows, []string{nameOf(names, "Weapon", w.WeaponId), n(w.Level), n(w.LimitBreakCount)})
		}
	case "missions":
		out.Columns = []string{"Mission", "State", "Progress"}
		names := namesOf("missions")
		order := map[int32]int{int32(model.MissionProgressStatusTypeClear): 0, int32(model.MissionProgressStatusTypeInProgress): 1}
		state := map[int32]string{int32(model.MissionProgressStatusTypeClear): "Reward waiting", int32(model.MissionProgressStatusTypeInProgress): "In progress",
			int32(model.MissionProgressStatusTypeRewardReceived): "Done"}
		rank := func(m store.UserMissionState) int {
			if r, ok := order[m.MissionProgressStatusType]; ok {
				return r
			}
			return 2
		}
		list := make([]store.UserMissionState, 0, len(user.Missions))
		for _, m := range user.Missions {
			list = append(list, m)
		}
		sort.Slice(list, func(i, j int) bool {
			if rank(list[i]) != rank(list[j]) {
				return rank(list[i]) < rank(list[j])
			}
			return list[i].MissionId < list[j].MissionId
		})
		for _, m := range list {
			s := state[m.MissionProgressStatusType]
			if s == "" {
				s = "-"
			}
			out.Rows = append(out.Rows, []string{nameOf(names, "Mission", m.MissionId), s, n(m.ProgressValue)})
		}
	default:
		return out, fmt.Errorf("unknown look")
	}
	if len(out.Rows) > lookLimit {
		out.Note = fmt.Sprintf("The first %d of %d.", lookLimit, len(out.Rows))
		out.Rows = out.Rows[:lookLimit]
	}
	if out.Rows == nil {
		out.Rows = [][]string{}
	}
	return out, nil
}

// LookAt reads one part of the player's live save for a read-only page:
// what is player, items, costumes, weapons or missions.
// Returns {"ok":true,"columns":[...],"rows":[[...],...],"note":...}.
func LookAt(uuid, what string) string {
	c, err := connectAs(uuid, false)
	if err != nil {
		return opError(err)
	}
	defer c.close()
	user, _, err := c.save()
	if err != nil {
		return opError(err)
	}
	out, err := lookAt(user, what)
	if err != nil {
		return opError(err)
	}
	b, _ := json.Marshal(out)
	return string(b)
}
