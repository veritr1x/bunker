package mobile

import (
	"context"
	"encoding/json"
	"fmt"
	"log"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"sync"
	"time"

	"google.golang.org/grpc"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/credentials/insecure"
	"google.golang.org/grpc/metadata"
	"google.golang.org/grpc/status"
	"google.golang.org/protobuf/types/known/emptypb"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/masterdata/memorydb"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/userdump"
)

// Pod Programs on a Lunar Tear server as its own project runs it (lunar_tear.go).
// That server keeps no Pod Programs of its own and gives no way to send a whole
// save back, but it answers the game's own protocol. So three things a device
// can still do, each as the calls the game itself makes, signed in as the
// player the game plays (its uuid):
//
//   - Mirror: read the entire save (DataService) into a game.db of its own
//     (MirrorDir): a copy in Bunker's format that never replaces a local save.
//   - Gems: a private server treats a real-money purchase as free
//     (store.DeductPrice, PriceTypePlatformPayment), so buying a gem-pack shop
//     product (ShopService) credits its gems at no cost.
//   - Story Jump: replay each quest up to a target (QuestService start, scene,
//     finish), which the server accepts in order with no battle.
//
// Each dials 127.0.0.1 (local): the forwarder pipes it to the server exactly
// as the game's own traffic. These are refused unless a Lunar Tear server is
// being played, so they never touch Bunker's own server, which has real
// editors. The uuid must be the game's own; signing in with another is another
// player. A second sign-in does not end the game's session.

// conn signs in as uuid and holds the session the other calls carry.
type conn struct {
	grpc   *grpc.ClientConn
	ctx    context.Context
	cancel context.CancelFunc
	uuid   string // the player's device id, as the game signs in with it
}

// opTime bounds one whole op, so a server that stops answering cannot hold a
// page request (and the op lock) for ever. A full story replay takes a minute.
const opTime = 10 * time.Minute

// connectAs opens a game connection through the forwarder and authenticates as
// uuid, so every call acts on that player's save. register creates the player
// first, for a brand-new game on a server that allows it. The caller closes it.
func connectAs(uuid string, register bool) (*conn, error) {
	lifecycle.Lock()
	f := forwarding
	lifecycle.Unlock()
	if f == nil || f.server(false) != serverLunarTear {
		return nil, fmt.Errorf("not playing on a Lunar Tear server")
	}
	// No id given means the player the game is signed in as, caught from its
	// sign-in through the forwarder (lunar_uuid.go). Empty until it has played.
	if uuid == "" {
		uuid = f.gameUUID()
	}
	if uuid == "" {
		return nil, fmt.Errorf("the game has not signed in yet; open the game once, then try again")
	}
	c, err := grpc.NewClient(local(8003), grpc.WithTransportCredentials(insecure.NewCredentials()))
	if err != nil {
		return nil, err
	}
	users := pb.NewUserServiceClient(c)
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	if register {
		if _, err := users.RegisterUser(ctx, &pb.RegisterUserRequest{Uuid: uuid, TerminalId: "bunker"}); err != nil {
			c.Close()
			return nil, fmt.Errorf("register: %w", err)
		}
	}
	auth, err := users.Auth(ctx, &pb.AuthUserRequest{Uuid: uuid})
	if err != nil {
		c.Close()
		if status.Code(err) == codes.NotFound || strings.Contains(err.Error(), "not found") {
			return nil, fmt.Errorf("no player on this server has this device's id yet; play the game once first")
		}
		return nil, fmt.Errorf("sign in: %w", err)
	}
	op, stop := context.WithTimeout(context.Background(), opTime)
	return &conn{grpc: c, ctx: metadata.AppendToOutgoingContext(op, "x-apb-session-key", auth.SessionKey), cancel: stop, uuid: uuid}, nil
}

func (c *conn) close() {
	c.cancel()
	c.grpc.Close()
}

// save reads the signed-in player's whole save as the game does (every table
// of GetUserDataNameV2, through GetUserData) and turns it into a UserState.
func (c *conn) save() (*store.UserState, *userdump.Report, error) {
	data := pb.NewDataServiceClient(c.grpc)
	names, err := data.GetUserDataNameV2(c.ctx, &emptypb.Empty{})
	if err != nil {
		return nil, nil, fmt.Errorf("list save tables: %w", err)
	}
	tables := userdump.Tables{}
	for _, list := range names.TableNameList {
		got, err := data.GetUserData(c.ctx, &pb.UserDataGetRequest{TableName: list.TableName})
		if err != nil {
			return nil, nil, fmt.Errorf("read save tables: %w", err)
		}
		for name, jsonText := range got.UserDataJson {
			tables[name] = []byte(jsonText)
		}
	}
	return userdump.Convert(tables)
}

// MirrorDir is the folder, inside this device's saves folder, that holds what
// was taken from a Lunar Tear server: the copy of the save and the server's
// master data. The saves folder itself holds this device's own game.db when
// it has played here, which a copy must never replace.
const MirrorDir = "lunar-tear"

// MirrorSave writes the player's live save on the Lunar Tear server to
// savesDir/lunar-tear/game.db: the save as it is now, in Bunker's own format.
// Nothing is sent back, and this device's own save is not touched. The new
// copy replaces an earlier one only once it is complete.
// Returns {"ok":true,"player":name,"level":n,"path":...} or {"ok":false,"error":...}.
func MirrorSave(uuid, savesDir string) string {
	c, err := connectAs(uuid, false)
	if err != nil {
		return opError(err)
	}
	defer c.close()
	user, report, err := c.save()
	if err != nil {
		return opError(err)
	}
	// A rewind can leave paid quests invisible to the game. Keep those
	// receipts if the player later adopts this copy for offline play.
	receipts, err := pb.NewStoryRewindClient(c.grpc).Receipts(c.ctx, &emptypb.Empty{})
	if err != nil && status.Code(err) != codes.Unimplemented {
		return opError(fmt.Errorf("read story rewards: %w", err))
	}
	for _, id := range receipts.GetQuest() {
		q := user.Quests[id]
		q.QuestId, q.IsRewardGranted = id, true
		user.Quests[id] = q
	}
	// The copy keeps the id the game signs in with, so a server on this device
	// that is given this save (AdoptCopy) finds the game's player in it.
	user.Uuid = c.uuid
	dir := filepath.Join(savesDir, MirrorDir)
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return opError(err)
	}
	game, fresh := filepath.Join(dir, "game.db"), filepath.Join(dir, "game.db.new")
	for _, suffix := range []string{"", "-wal", "-shm"} {
		os.Remove(fresh + suffix)
	}
	if err := userdump.WriteSave(fresh, user); err != nil {
		return opError(err)
	}
	if err := os.Rename(fresh, game); err != nil {
		os.Remove(fresh)
		return opError(err)
	}
	// Whose server the copy is from: the launcher's home shows it only there.
	if f := currentForward(); f != nil {
		os.WriteFile(filepath.Join(dir, mirrorHost), []byte(f.host), 0o644)
	}
	log.Printf("[LunarTear] copied the save to %s (player %d)", game, user.UserId)
	b, _ := json.Marshal(map[string]any{"ok": true, "player": user.Profile.Name, "level": user.Status.Level, "path": game, "skipped": report.Skipped})
	return string(b)
}

// loadMaster reads the master data at path into memory unless that same file
// is what is there already: the ops share one copy, and reading it again for
// every click costs a phone seconds and memory.
var loadedMaster struct {
	sync.Mutex
	path string
	size int64
	time time.Time
}

func loadMaster(path string) error {
	info, err := os.Stat(path)
	if err != nil {
		return fmt.Errorf("the game data is not here: %w", err)
	}
	loadedMaster.Lock()
	defer loadedMaster.Unlock()
	if loadedMaster.path == path && loadedMaster.size == info.Size() && loadedMaster.time.Equal(info.ModTime()) {
		return nil
	}
	loadedMaster.path = ""
	if err := memorydb.Init(path); err != nil {
		return fmt.Errorf("read the game data: %w", err)
	}
	loadedMaster.path, loadedMaster.size, loadedMaster.time = path, info.Size(), info.ModTime()
	return nil
}

// gemPack is a real-money shop product that gives paid gems, free here.
type gemPack struct {
	shopItemID int32
	gems       int32
}

// gemPacks are the platform-payment shop items whose contents are paid gems
// and that carry no enforced stock limit, so each can be bought any number of
// times. Largest first, from the master data at path. Limited one-time packs
// (first-purchase bonuses) are left out: a repeat of one is refused.
func gemPacks(path string) ([]gemPack, error) {
	if err := loadMaster(path); err != nil {
		return nil, err
	}
	shop, err := masterdata.LoadShopCatalog()
	if err != nil {
		return nil, fmt.Errorf("load shop catalog: %w", err)
	}
	var packs []gemPack
	for id, item := range shop.Items {
		if item.PriceType != model.PriceTypePlatformPayment {
			continue
		}
		if stock, ok := shop.LimitedStock[item.ShopItemLimitedStockId]; ok && stock.IsEnforced() {
			continue
		}
		var gems int32
		for _, content := range shop.Contents[id] {
			if content.PossessionType == int32(model.PossessionTypePaidGem) {
				gems += content.Count
			}
		}
		if gems > 0 {
			packs = append(packs, gemPack{id, gems})
		}
	}
	if len(packs) == 0 {
		return nil, fmt.Errorf("this master data has no repeatable gem-pack products")
	}
	sort.Slice(packs, func(i, j int) bool { return packs[i].gems > packs[j].gems })
	return packs, nil
}

// planGemPurchases is the shop items to buy so paid gems rise by at least
// need, fewest purchases first (largest pack that still fits, the smallest to
// finish). It never reduces gems, so a target already met buys nothing.
func planGemPurchases(packs []gemPack, need int32) []int32 {
	var buy []int32
	for need > 0 {
		pick := packs[len(packs)-1] // smallest, if nothing smaller than need
		for _, p := range packs {
			if p.gems <= need {
				pick = p
				break
			}
		}
		buy = append(buy, pick.shopItemID)
		need -= pick.gems
	}
	return buy
}

// TopUpGems raises the player's paid gems to at least target by buying free
// gem-pack products on the Lunar Tear server. masterDataPath names the gem
// packs. Returns {"ok":true,"bought":n,"paidGems":after}.
func TopUpGems(uuid string, target int32, masterDataPath string) string {
	packs, err := gemPacks(masterDataPath)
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
	buy := planGemPurchases(packs, target-user.Gem.PaidGem)
	shop := pb.NewShopServiceClient(c.grpc)
	for i, shopItemID := range buy {
		tx, err := shop.CreatePurchaseTransaction(c.ctx, &pb.CreatePurchaseTransactionRequest{ShopId: 1, ShopItemId: shopItemID, ProductId: "bunker"})
		if err != nil {
			return opError(fmt.Errorf("after %d of %d purchases: %w", i, len(buy), err))
		}
		// The game sends this next; on a private server it grants nothing, but
		// it settles the transaction the way the game does.
		shop.PurchaseGooglePlayStoreProduct(c.ctx, &pb.PurchaseGooglePlayStoreProductRequest{PurchaseTransactionId: tx.PurchaseTransactionId})
	}
	after, _, err := c.save()
	if err != nil {
		return opError(err)
	}
	log.Printf("[LunarTear] bought %d gem packs; paid gems %d -> %d", len(buy), user.Gem.PaidGem, after.Gem.PaidGem)
	if len(buy) > 0 {
		askTitle()
	}
	b, _ := json.Marshal(map[string]any{"ok": true, "bought": len(buy), "paidGems": after.Gem.PaidGem, "before": user.Gem.PaidGem})
	return string(b)
}

// storyPath is the main story in play order, from the master data at path.
func storyPath(path string) (*masterdata.StoryPath, error) {
	if err := loadMaster(path); err != nil {
		return nil, err
	}
	return masterdata.LoadStoryPath()
}

// scenesOf is a main-story quest's scenes in the order the game plays them.
func scenesOf(p *masterdata.StoryPath, quest int32) []int32 {
	var scenes []int32
	for scene, q := range p.SceneQuest {
		if q == quest {
			scenes = append(scenes, scene)
		}
	}
	sort.Slice(scenes, func(i, j int) bool {
		if a, b := p.SceneOrder[scenes[i]], p.SceneOrder[scenes[j]]; a != b {
			return a < b
		}
		return scenes[i] < scenes[j]
	})
	return scenes
}

// storyPlan is the main-story quests still to clear to reach a target quest,
// in order, with the route chosen the way a jump chooses it.
func storyPlan(user *store.UserState, p *masterdata.StoryPath, questID, season2Route int32) ([]int32, error) {
	season := p.SeasonOf(questID)
	if season == 0 {
		return nil, fmt.Errorf("quest %d is not a main-story quest", questID)
	}
	taken := season2RouteOfSave(user, p)
	route := season2Route
	if route == 0 {
		switch {
		case season == 2:
			route = p.RouteOf[questID]
		case taken != 0:
			route = taken
		default:
			route = 2
		}
	}
	path, err := p.Path(questID, route)
	if err != nil {
		return nil, err
	}
	path = append(path, questID)
	var todo []int32
	for _, q := range path {
		if qs := user.Quests[q]; qs.ClearCount > 0 || qs.QuestStateType == model.UserQuestStateTypeCleared {
			continue
		}
		todo = append(todo, q)
	}
	return todo, nil
}

// season2RouteOfSave reads which season-2 route a save took from its cleared
// quests, or 0 before season 2.
func season2RouteOfSave(user *store.UserState, p *masterdata.StoryPath) int32 {
	if head := p.SceneQuest[user.MainQuest.HeadQuestSceneId]; p.SeasonOf(head) == 2 {
		return p.RouteOf[head]
	}
	best := int32(0)
	bestOrder := int32(-1)
	for q, qs := range user.Quests {
		if qs.ClearCount == 0 && qs.QuestStateType != model.UserQuestStateTypeCleared {
			continue
		}
		if p.SeasonOf(q) != 2 {
			continue
		}
		if o := p.SceneOrder[p.FirstScene[q]]; o > bestOrder {
			bestOrder, best = o, p.RouteOf[q]
		}
	}
	return best
}

// PreviewStoryJump reads the live save and reports the main-story quests a jump
// to questID would still clear, without changing anything.
// Returns {"ok":true,"cleared":[...],"count":n}.
func PreviewStoryJump(uuid string, questID, season2Route int32, masterDataPath string) string {
	p, err := storyPath(masterDataPath)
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
	todo, err := storyPlan(user, p, questID, season2Route)
	if err != nil {
		return opError(err)
	}
	b, _ := json.Marshal(map[string]any{"ok": true, "cleared": todo, "count": len(todo)})
	return string(b)
}

// JumpStoryLive brings the player's live save forward to questID by replaying
// each main-story quest before it as the game reports a clear: start, each
// scene, finish. The server grants that quest's rewards each time, so this
// gives at least as much as a jump. The story is in order, so it stops at the
// first quest the server refuses and says which.
// Returns {"ok":true,"cleared":n} or {"ok":false,"cleared":n,"stopped":quest,"error":...}.
func JumpStoryLive(uuid string, questID, season2Route int32, masterDataPath string) string {
	p, err := storyPath(masterDataPath)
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
	todo, err := storyPlan(user, p, questID, season2Route)
	if err != nil {
		return opError(err)
	}
	quest := pb.NewQuestServiceClient(c.grpc)
	done := 0
	stopped := func(id int32, step string, err error) string {
		log.Printf("[LunarTear] story replay stopped at quest %d (%s) after %d: %v", id, step, done, err)
		if done > 0 {
			askTitle()
		}
		b, _ := json.Marshal(map[string]any{"ok": false, "cleared": done, "stopped": id,
			"error": fmt.Sprintf("the server refused quest %d (%s) after %d cleared: %v", id, step, done, err)})
		return string(b)
	}
	for _, id := range todo {
		if _, err := quest.StartMainQuest(c.ctx, &pb.StartMainQuestRequest{QuestId: id, IsMainFlow: true, UserDeckNumber: 1}); err != nil {
			return stopped(id, "start", err)
		}
		for _, scene := range scenesOf(p, id) {
			if _, err := quest.UpdateMainFlowSceneProgress(c.ctx, &pb.UpdateMainFlowSceneProgressRequest{QuestSceneId: scene}); err != nil {
				return stopped(id, "scene", err)
			}
		}
		if _, err := quest.FinishMainQuest(c.ctx, &pb.FinishMainQuestRequest{QuestId: id, IsMainFlow: true}); err != nil {
			return stopped(id, "finish", err)
		}
		done++
	}
	log.Printf("[LunarTear] story replay to quest %d: %d cleared", questID, done)
	if done > 0 {
		askTitle()
	}
	b, _ := json.Marshal(map[string]any{"ok": true, "cleared": done})
	return string(b)
}

func opError(err error) string {
	b, _ := json.Marshal(map[string]any{"ok": false, "error": err.Error()})
	return string(b)
}
