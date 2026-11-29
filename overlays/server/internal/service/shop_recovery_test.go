package service

import (
	"context"
	"testing"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/pvp"
)

func TestRecoveryShopChargesDisplayedPrice(t *testing.T) {
	holder, users := harness(t)
	pvp.SetHolder(holder)
	t.Cleanup(func() { pvp.SetHolder(nil) })
	shop := NewShopServiceServer(users, users, holder)
	buy := func(shopId, itemId int32) {
		t.Helper()
		_, err := shop.Buy(context.Background(), &pb.BuyRequest{
			ShopId: shopId, ShopItems: map[int32]int32{itemId: 1},
		})
		if err != nil {
			t.Fatal(err)
		}
	}

	user := &users.user
	user.Gem.FreeGem = 200
	user.Gem.PaidGem = 0
	user.Status.Level = 1
	fullStamina := holder.Get().Shop.MaxStaminaMillis[1]
	user.Status.StaminaMilliValue = fullStamina
	buy(1, 1)
	if fullStamina <= 0 || user.Status.StaminaMilliValue != 2*fullStamina || user.Gem.FreeGem != 100 {
		t.Errorf("stamina purchase saved %d stamina and %d free gems", user.Status.StaminaMilliValue, user.Gem.FreeGem)
	}

	fullBattlePoints := pvp.Current().MaxBattlePoint * 1000
	user.Ext.Pvp.BattlePointMilli = fullBattlePoints
	buy(2, 2)
	if fullBattlePoints <= 0 || user.Ext.Pvp.BattlePointMilli != 2*fullBattlePoints || user.Gem.FreeGem != 0 || user.Gem.PaidGem != 0 {
		t.Errorf("arena recovery saved %d battle points, %d free gems and %d paid gems",
			user.Ext.Pvp.BattlePointMilli, user.Gem.FreeGem, user.Gem.PaidGem)
	}

	user.ConsumableItems[7001] = 3
	before := user.ConsumableItems[3001]
	buy(101, 10106)
	if user.ConsumableItems[7001] != 0 || user.ConsumableItems[3001] != before+10 {
		t.Errorf("item exchange saved %d medals and %d items", user.ConsumableItems[7001], user.ConsumableItems[3001])
	}
}
