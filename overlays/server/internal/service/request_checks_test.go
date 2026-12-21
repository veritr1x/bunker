package service

// Requests a real client never sends, refused without changing the save
// (Lunar Tear 212ddfc and aa3c654, ported to Bunker).

import (
	"context"
	"math"
	"testing"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

func TestShopRefusesBadQuantities(t *testing.T) {
	holder, users := harness(t)
	cat := holder.Get()
	var itemId int32
	for id, item := range cat.Shop.Items {
		if item.Price > 1 && item.PriceType == model.PriceTypeConsumableItem {
			itemId = id
			break
		}
	}
	if itemId == 0 {
		t.Fatal("no shop item priced in an item")
	}
	item := cat.Shop.Items[itemId]
	users.user.ConsumableItems[item.PriceId] = 1000
	srv := NewShopServiceServer(users, users, holder)
	for _, qty := range []int32{-1, 0, math.MaxInt32} {
		if _, err := srv.Buy(context.Background(), &pb.BuyRequest{ShopItems: map[int32]int32{itemId: qty}}); err == nil {
			t.Fatalf("bought %d of shop item %d", qty, itemId)
		}
	}
	if users.user.ConsumableItems[item.PriceId] != 1000 || users.user.ShopItems[itemId].BoughtCount != 0 {
		t.Fatalf("a refused purchase changed the save: price item %d, bought %d", users.user.ConsumableItems[item.PriceId], users.user.ShopItems[itemId].BoughtCount)
	}
}

func TestCostumeEnhanceRefusesANegativeMaterialCount(t *testing.T) {
	holder, users := harness(t)
	cat := holder.Get().Costume
	var costumeId, materialId int32
	for id := range cat.Costumes {
		costumeId = id
		break
	}
	for id := range cat.Materials {
		materialId = id
		break
	}
	users.user.Costumes["c1"] = store.CostumeState{UserCostumeUuid: "c1", CostumeId: costumeId, Level: 1}
	users.user.Materials[materialId] = 3
	_, err := NewCostumeServiceServer(users, users, holder).Enhance(context.Background(), &pb.EnhanceRequest{
		UserCostumeUuid: "c1", Materials: map[int32]int32{materialId: -5},
	})
	if err == nil || users.user.Materials[materialId] != 3 {
		t.Fatalf("err %v, material %d left (want 3)", err, users.user.Materials[materialId])
	}
}

func TestWeaponIsNotFedToItself(t *testing.T) {
	holder, users := harness(t)
	cat := holder.Get().Weapon
	var weaponId int32
	for id := range cat.Weapons {
		if _, ok := cat.ExpByEnhanceId[cat.LevelingEnhanceIdByWeaponId[id]]; ok {
			weaponId = id
			break
		}
	}
	if weaponId == 0 {
		t.Fatal("no weapon that levels in the master data")
	}
	users.user.Weapons["w1"] = store.WeaponState{UserWeaponUuid: "w1", WeaponId: weaponId, Level: 1}
	srv := NewWeaponServiceServer(users, users, holder)
	if _, err := srv.EnhanceByWeapon(context.Background(), &pb.EnhanceByWeaponRequest{UserWeaponUuid: "w1", MaterialUserWeaponUuids: []string{"w1"}}); err == nil {
		t.Fatal("enhanced a weapon with itself")
	}
	if _, err := srv.LimitBreakByWeapon(context.Background(), &pb.LimitBreakByWeaponRequest{UserWeaponUuid: "w1", MaterialUserWeaponUuids: []string{"w1"}}); err == nil {
		t.Fatal("ascended a weapon with itself")
	}
	if _, ok := users.user.Weapons["w1"]; !ok {
		t.Fatal("the weapon was consumed into itself")
	}
}

func TestSummonRefusesAnOverflowingCount(t *testing.T) {
	holder, users := harness(t)
	cat := holder.Get()
	for _, entry := range cat.GachaEntries {
		if entry.JapaneseCampaign || entry.GachaModeType == model.GachaModeStepup {
			continue
		}
		for _, phase := range entry.PricePhases {
			if phase.Price <= 0 || phase.LimitExecCount > 0 || phase.PriceType != model.PriceTypeGem {
				continue
			}
			users.user.Gem.FreeGem = 1000
			for _, count := range []int32{-1, math.MaxInt32} {
				if _, err := cat.GachaHandler.HandleDraw(&users.user, entry, phase.PhaseId, count); err == nil {
					t.Fatalf("summon %d phase %d drawn %d times", entry.GachaId, phase.PhaseId, count)
				}
			}
			if users.user.Gem.FreeGem != 1000 {
				t.Fatalf("a refused draw spent gems: %d left", users.user.Gem.FreeGem)
			}
			return
		}
	}
	t.Fatal("no summon priced in gems")
}

// A real-money pack whose stock is bought up stays sold out until its period
// resets, instead of starting over (Lunar Tear 854d42b).
func TestSoldOutPackIsNotSoldAgain(t *testing.T) {
	holder, users := harness(t)
	cat := holder.Get().Shop
	var itemId, maxCount int32
	for id, item := range cat.Items {
		if m, ok := cat.LimitedStock[item.ShopItemLimitedStockId]; ok && item.ShopItemLimitedStockId > 0 && m.MaxCount > 0 &&
			!modUnlimitedStock(cat, item) && !isLimitedOffer(id) {
			itemId, maxCount = id, m.MaxCount
			break
		}
	}
	if itemId == 0 {
		t.Fatal("no stock-limited shop item in the master data")
	}
	users.user.ShopItems[itemId] = store.UserShopItemState{ShopItemId: itemId, BoughtCount: maxCount, LatestBoughtCountChangedDatetime: math.MaxInt64 / 2}
	srv := NewShopServiceServer(users, users, holder)
	if _, err := srv.CreatePurchaseTransaction(context.Background(), &pb.CreatePurchaseTransactionRequest{ShopId: 1, ShopItemId: itemId}); err == nil {
		t.Fatalf("sold shop item %d again past its stock of %d", itemId, maxCount)
	}
	if got := users.user.ShopItems[itemId].BoughtCount; got != maxCount {
		t.Fatalf("bought count %d, want %d", got, maxCount)
	}
}

// Unlimited packs: a real-money pack with a lifetime limit that sold out shows
// in stock again and sells however often.
func TestUnlimitedPacksSellASoldOutPackAgain(t *testing.T) {
	holder, users := harness(t)
	cat := holder.Get().Shop
	var itemId, maxCount int32
	for id, item := range cat.Items {
		m, ok := cat.LimitedStock[item.ShopItemLimitedStockId]
		if ok && item.ShopItemLimitedStockId > 0 && m.MaxCount > 0 && item.PriceType == model.PriceTypePlatformPayment &&
			cat.LimitedStockReset[item.ShopItemLimitedStockId].Type == masterdata.ShopAutoResetNone && !isLimitedOffer(id) {
			itemId, maxCount = id, m.MaxCount
			break
		}
	}
	if itemId == 0 {
		t.Fatal("no real-money pack with a lifetime limit in the master data")
	}
	users.user.ShopItems[itemId] = store.UserShopItemState{ShopItemId: itemId, BoughtCount: maxCount, LatestBoughtCountChangedDatetime: math.MaxInt64 / 2}
	useServiceMods(t, `{"shopPacksUnlimited": true}`)
	srv := NewShopServiceServer(users, users, holder)
	for i := 0; i < 3; i++ {
		if _, err := srv.CreatePurchaseTransaction(context.Background(), &pb.CreatePurchaseTransactionRequest{ShopId: 1, ShopItemId: itemId}); err != nil {
			t.Fatalf("purchase %d of pack %d: %v", i+1, itemId, err)
		}
	}
	if got := users.user.ShopItems[itemId].BoughtCount; got != 0 {
		t.Fatalf("bought count %d, want 0 so the game shows it in stock", got)
	}
	// Restocking items alone don't make a pack unlimited.
	useServiceMods(t, `{"shopUnlimited": true}`)
	if modUnlimitedStock(cat, cat.Items[itemId]) {
		t.Fatal("Unlimited shop stock lifted a lifetime limit")
	}
}
