package mobile

import (
	"encoding/json"
	"errors"
	"fmt"
	"log"
	"os"
	"path/filepath"
	"sort"

	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/status"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/database"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// More that Pod Programs can do on a Lunar Tear server (lunartear_pod.go),
// each again as calls the game itself makes:
//
//   - Paid packs: the shop's real-money products cost nothing on a private
//     server (see TopUpGems). Besides the gem packs, which can be bought
//     without end, there are the limited ones (starter and monthly packs):
//     gold, enhancement materials, skill materials. ClaimPacks buys each up to
//     the limit the server keeps for it.
//   - Level up: the game raises a costume or weapon by spending enhancement
//     materials and gold. LevelUp does that for all of them with what the
//     player owns; the server takes only what each needs.
//   - Play the copy here: AdoptCopy makes the copied save (MirrorSave) this
//     device's own, keeping the save it replaces.
//
// After a change on the server the game is sent to its title screen
// (askTitle), where it reads the player again.

// askTitle sends the game on this device to its title screen, by the marker
// it watches in the saves folder (title_watch.go), so it shows what an action
// just changed on the server. Without a saves folder nothing is asked.
func askTitle() {
	saves := deviceSaves()
	if saves == "" {
		return
	}
	if e := os.WriteFile(filepath.Join(saves, "title.now"), nil, 0o644); e != nil {
		log.Printf("[LunarTear] title marker: %v", e)
	}
}

// refused says whether the server turned a call down as the game's rules do
// (sold out, not enough gold), not that the call failed to reach it.
func refused(err error) bool { return status.Code(err) == codes.FailedPrecondition }

// paidPack is a limited real-money shop product and how many of it the
// server lets one player buy.
type paidPack struct {
	shopItemID int32
	limit      int32
}

// paidPacks are the real-money shop products with a limit that give
// possessions only, in the master data at path. The gem packs without a limit
// are TopUpGems'; products that start missions (passes) are left alone.
func paidPacks(path string) ([]paidPack, error) {
	if err := loadMaster(path); err != nil {
		return nil, err
	}
	shop, err := masterdata.LoadShopCatalog()
	if err != nil {
		return nil, fmt.Errorf("load shop catalog: %w", err)
	}
	var packs []paidPack
	for id, item := range shop.Items {
		stock, limited := shop.LimitedStock[item.ShopItemLimitedStockId]
		if item.PriceType != model.PriceTypePlatformPayment || !limited || !stock.IsEnforced() || stock.MaxCount <= 0 {
			continue
		}
		if len(shop.Contents[id]) == 0 || len(shop.MissionPacks[id]) > 0 {
			continue
		}
		packs = append(packs, paidPack{id, stock.MaxCount})
	}
	sort.Slice(packs, func(i, j int) bool { return packs[i].shopItemID < packs[j].shopItemID })
	return packs, nil
}

// holdings sums what the page reports before and after an action.
type holdings struct {
	Gold      int64 `json:"gold"`
	PaidGems  int64 `json:"paidGems"`
	FreeGems  int64 `json:"freeGems"`
	Materials int64 `json:"materials"`
}

func holdingsOf(user *store.UserState, gold int32) holdings {
	h := holdings{Gold: int64(user.ConsumableItems[gold]), PaidGems: int64(user.Gem.PaidGem), FreeGems: int64(user.Gem.FreeGem)}
	for _, n := range user.Materials {
		h.Materials += int64(n)
	}
	return h
}

// ClaimPacks buys every limited real-money pack as often as the server still
// allows this player, at no cost. A pack already bought to its limit is
// refused by the server and skipped. Returns
// {"ok":true,"bought":n,"before":{...},"after":{...}}.
func ClaimPacks(uuid, masterDataPath string) string {
	packs, err := paidPacks(masterDataPath)
	if err != nil {
		return opError(err)
	}
	config, err := masterdata.LoadGameConfig()
	if err != nil {
		return opError(err)
	}
	c, err := connectAs(uuid, false)
	if err != nil {
		return opError(err)
	}
	defer c.close()
	user, _, err := c.save()
	if err != nil {
		return opError(err)
	}
	before := holdingsOf(user, config.ConsumableItemIdForGold)
	shop := pb.NewShopServiceClient(c.grpc)
	bought := 0
	for _, pack := range packs {
		for n := int32(0); n < pack.limit; n++ {
			_, err := shop.CreatePurchaseTransaction(c.ctx, &pb.CreatePurchaseTransactionRequest{ShopId: 1, ShopItemId: pack.shopItemID, ProductId: "bunker"})
			if refused(err) {
				break // bought to its limit already
			}
			if err != nil {
				if bought > 0 {
					askTitle()
				}
				return opError(fmt.Errorf("after %d packs: %w", bought, err))
			}
			bought++
		}
	}
	after, _, err := c.save()
	if err != nil {
		return opError(err)
	}
	log.Printf("[LunarTear] claimed %d paid packs", bought)
	if bought > 0 {
		askTitle()
	}
	b, _ := json.Marshal(map[string]any{"ok": true, "bought": bought, "before": before, "after": holdingsOf(after, config.ConsumableItemIdForGold)})
	return string(b)
}

// errNoGold ends a level-up: the server refused even the smallest spend.
var errNoGold = errors.New("out of gold")

// enhanceWith raises one costume or weapon with the materials in owned, as
// far as the server takes them: it uses what the target needs and reports
// the rest as surplus, which stays in owned. A request the server refuses
// costs more gold than the player has, so it is halved until one passes;
// tight then says gold is nearly gone. errNoGold: nothing could be spent.
func enhanceWith(owned map[int32]int32, call func(map[int32]int32) (map[int32]int32, error)) (tight bool, err error) {
	ask := map[int32]int32{}
	for id, n := range owned {
		if n > 0 {
			ask[id] = n
		}
	}
	if len(ask) == 0 {
		return false, nil
	}
	for {
		surplus, err := call(ask)
		if err == nil {
			for id, n := range ask {
				owned[id] -= n - surplus[id]
			}
			return tight, nil
		}
		if !refused(err) {
			return tight, err
		}
		tight = true
		smaller := false
		for id, n := range ask {
			if n > 1 {
				ask[id], smaller = n/2, true
			}
		}
		if !smaller {
			return true, errNoGold
		}
	}
}

// LevelUp spends the player's enhancement materials and gold on their
// costumes and weapons, highest level first, until each is at its cap or the
// materials or the gold run out. Returns
// {"ok":true,"costumes":n,"weapons":m,"gold":spent,"stopped":"..."} with the
// numbers of costumes and weapons that gained levels.
func LevelUp(uuid, masterDataPath string) string {
	if err := loadMaster(masterDataPath); err != nil {
		return opError(err)
	}
	materials, err := masterdata.LoadMaterialCatalog()
	if err != nil {
		return opError(err)
	}
	config, err := masterdata.LoadGameConfig()
	if err != nil {
		return opError(err)
	}
	c, err := connectAs(uuid, false)
	if err != nil {
		return opError(err)
	}
	defer c.close()
	user, _, err := c.save()
	if err != nil {
		return opError(err)
	}
	ownedOf := func(kind model.MaterialType) map[int32]int32 {
		owned := map[int32]int32{}
		for id := range materials.ByType[kind] {
			if n := user.Materials[id]; n > 0 {
				owned[id] = n
			}
		}
		return owned
	}
	type target struct {
		uuid  string
		level int32
	}
	byLevel := func(targets []target) []target {
		sort.Slice(targets, func(i, j int) bool {
			if targets[i].level != targets[j].level {
				return targets[i].level > targets[j].level
			}
			return targets[i].uuid < targets[j].uuid
		})
		return targets
	}
	var costumes, weapons []target
	for id, costume := range user.Costumes {
		costumes = append(costumes, target{id, costume.Level})
	}
	for id, weapon := range user.Weapons {
		weapons = append(weapons, target{id, weapon.Level})
	}
	costumeService, weaponService := pb.NewCostumeServiceClient(c.grpc), pb.NewWeaponServiceClient(c.grpc)
	stopped := ""
	run := func(targets []target, owned map[int32]int32, call func(string, map[int32]int32) (map[int32]int32, error)) error {
		for _, t := range targets {
			if stopped != "" {
				return nil
			}
			tight, err := enhanceWith(owned, func(ask map[int32]int32) (map[int32]int32, error) { return call(t.uuid, ask) })
			if err != nil && !errors.Is(err, errNoGold) {
				return err
			}
			if tight {
				stopped = "the gold ran out"
			}
		}
		return nil
	}
	err = run(byLevel(costumes), ownedOf(model.MaterialTypeCostumeEnhancement), func(id string, ask map[int32]int32) (map[int32]int32, error) {
		resp, err := costumeService.Enhance(c.ctx, &pb.EnhanceRequest{UserCostumeUuid: id, Materials: ask})
		if err != nil {
			return nil, err
		}
		return resp.SurplusEnhanceMaterial, nil
	})
	if err == nil {
		err = run(byLevel(weapons), ownedOf(model.MaterialTypeWeaponEnhancement), func(id string, ask map[int32]int32) (map[int32]int32, error) {
			resp, err := weaponService.EnhanceByMaterial(c.ctx, &pb.EnhanceByMaterialRequest{UserWeaponUuid: id, Materials: ask})
			if err != nil {
				return nil, err
			}
			return resp.SurplusEnhanceMaterial, nil
		})
	}
	after, _, readErr := c.save()
	if readErr != nil {
		return opError(readErr)
	}
	raisedCostumes, raisedWeapons := 0, 0
	for id, costume := range after.Costumes {
		if costume.Level > user.Costumes[id].Level {
			raisedCostumes++
		}
	}
	for id, weapon := range after.Weapons {
		if weapon.Level > user.Weapons[id].Level {
			raisedWeapons++
		}
	}
	gold := config.ConsumableItemIdForGold
	log.Printf("[LunarTear] level up: %d costumes, %d weapons, %d gold", raisedCostumes, raisedWeapons, user.ConsumableItems[gold]-after.ConsumableItems[gold])
	if raisedCostumes+raisedWeapons > 0 {
		askTitle()
	}
	if err != nil {
		return opError(fmt.Errorf("after %d costumes and %d weapons: %w", raisedCostumes, raisedWeapons, err))
	}
	b, _ := json.Marshal(map[string]any{"ok": true, "costumes": raisedCostumes, "weapons": raisedWeapons,
		"gold": user.ConsumableItems[gold] - after.ConsumableItems[gold], "stopped": stopped})
	return string(b)
}

// AdoptCopy makes the save copied from a Lunar Tear server (MirrorSave) this
// device's own, to play on with the server on this device. It goes in as a
// save backup does (ImportSaves): checked first, this device's settings kept,
// and the saves it replaces kept in <dataRoot>.before-import. A device that
// never played here has no player to take the game's ID from: the copy
// carries the ID the game signed in with. Returns {"ok":true} or an error.
func AdoptCopy(dataRoot string) string {
	lifecycle.Lock()
	defer lifecycle.Unlock()
	if active != nil {
		return opError(errors.New("stop the server on this device first"))
	}
	copied := filepath.Join(dataRoot, MirrorDir, "game.db")
	if _, e := os.Stat(copied); e != nil {
		return opError(errors.New("copy your save to this device first"))
	}
	device, e := copiedPlayer(copied)
	if e != nil {
		return opError(e)
	}
	if e := importSavesFor(dataRoot, copied, device); e != nil {
		return opError(e)
	}
	log.Printf("[LunarTear] the copied save is now this device's own; the saves before are in %s.before-import", dataRoot)
	return `{"ok":true}`
}

// copiedPlayer is the game's ID the copy was made with.
func copiedPlayer(game string) (string, error) {
	db, e := database.Open(game)
	if e != nil {
		return "", fmt.Errorf("the copy cannot be read: %w", e)
	}
	defer func() {
		db.Close()
		os.Remove(game + "-wal")
		os.Remove(game + "-shm")
	}()
	var uuid string
	if e = db.QueryRow("SELECT uuid FROM users ORDER BY user_id DESC LIMIT 1").Scan(&uuid); e != nil {
		return "", errors.New("the copy has no player in it")
	}
	return uuid, nil
}
