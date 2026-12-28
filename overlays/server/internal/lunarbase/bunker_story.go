package lunarbase

import (
	"errors"
	"fmt"
	"time"

	"lunar-tear/server/internal/campaign"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/masterdata/memorydb"
	"lunar-tear/server/internal/missions"
	"lunar-tear/server/internal/questflow"
	"lunar-tear/server/internal/store"
)

// Bunker: Pod Programs › Story Jump (android_story.py). "story_jump" brings a
// save forward to the start of a main-story quest (questflow.JumpMainStory),
// or with dry_run works out what that would clear and give without writing.
// A jump loads the master data, so like every edit it runs with the server
// stopped. A dry run beside the running server reads that server's own quest
// handler and tables instead (liveStoryHandler), so a preview stops nothing;
// the page reads where a save is from the save itself.

type storySpec struct {
	QuestID      int32 `json:"quest_id"`
	Season2Route int32 `json:"season2_route"`
	DryRun       bool  `json:"dry_run"`
	Rewind       bool  `json:"rewind"`
	FromQuestID  int32 `json:"from_quest_id"`
}

type storyGrant struct {
	PossessionType int32 `json:"possession_type"`
	PossessionID   int32 `json:"possession_id"`
	Count          int32 `json:"count"`
}

// storyHandler builds the quest handler the way the server does at start
// (runtime/build.go), for the master data at path.
func storyHandler(path string) (*questflow.QuestHandler, *masterdata.StoryPath, error) {
	if path == "" {
		return nil, nil, errors.New("master_data_path required")
	}
	if err := memorydb.Init(path); err != nil {
		return nil, nil, fmt.Errorf("init master data: %w", err)
	}
	gameConfig, err := masterdata.LoadGameConfig()
	if err != nil {
		return nil, nil, fmt.Errorf("load game config: %w", err)
	}
	parts, err := masterdata.LoadPartsCatalog()
	if err != nil {
		return nil, nil, fmt.Errorf("load parts catalog: %w", err)
	}
	quests, err := masterdata.LoadQuestCatalog(parts)
	if err != nil {
		return nil, nil, fmt.Errorf("load quest catalog: %w", err)
	}
	campaigns, err := campaign.Load()
	if err != nil {
		return nil, nil, fmt.Errorf("load campaign catalog: %w", err)
	}
	rebirth, err := masterdata.LoadCharacterRebirthCatalog()
	if err != nil {
		return nil, nil, fmt.Errorf("load character rebirth catalog: %w", err)
	}
	p, err := masterdata.LoadStoryPath()
	if err != nil {
		return nil, nil, err
	}
	sideStories, err := masterdata.LoadSideStoryCatalog()
	if err != nil {
		return nil, nil, fmt.Errorf("load side story catalog: %w", err)
	}
	return questflow.NewQuestHandler(quests, gameConfig, sideStories, campaigns, rebirth), p, nil
}

// liveStoryHandler is the running server's quest handler with the story path
// of the tables it serves, or nil when no server runs (LiveGranter is how the
// app says one does; the caller holds its lifecycle). Only a dry run uses it:
// it works on a copy of the save and loads nothing, where storyHandler would
// replace the tables the server reads.
func liveStoryHandler() (*questflow.QuestHandler, *masterdata.StoryPath, error) {
	if LiveGranter == nil || LiveGranter() == nil {
		return nil, nil, nil
	}
	holder := missions.RunningHolder()
	if holder == nil {
		return nil, nil, nil
	}
	cats := holder.Get()
	if cats == nil || cats.QuestHandler == nil {
		return nil, nil, nil
	}
	p, err := masterdata.LoadStoryPath()
	if err != nil {
		return nil, nil, err
	}
	return cats.QuestHandler, p, nil
}

func runStoryJump(req *request) (int, error) {
	if req.Story == nil || req.Story.QuestID == 0 {
		return 0, errors.New("story.quest_id required")
	}
	var h *questflow.QuestHandler
	var p *masterdata.StoryPath
	var err error
	if req.Story.DryRun {
		h, p, err = liveStoryHandler()
	}
	if err == nil && h == nil {
		h, p, err = storyHandler(req.MasterDataPath)
	}
	if err != nil {
		return 0, err
	}
	db, st, err := openDB(req.DBPath)
	if err != nil {
		return 0, err
	}
	defer db.Close()
	target := questflow.StoryTarget{QuestId: req.Story.QuestID, Season2Route: req.Story.Season2Route}
	now := time.Now().UnixMilli()
	var res questflow.JumpResult
	move := h.JumpMainStory
	if req.Story.Rewind {
		move = h.RewindMainStory
	}
	apply := func(u *store.UserState) error {
		if req.Story.Rewind && (req.Story.FromQuestID == 0 || req.Story.FromQuestID != p.SceneQuest[u.MainQuest.HeadQuestSceneId]) {
			return errors.New("the story has moved, reopen Story Jump and review the rewind again")
		}
		var moveErr error
		res, moveErr = move(u, p, target, now)
		return moveErr
	}
	if req.Story.DryRun {
		user, err := st.LoadUser(req.UserID)
		if err != nil {
			return 0, fmt.Errorf("load user: %w", err)
		}
		copy := store.CloneUserState(user)
		if err := apply(&copy); err != nil {
			return 0, err
		}
	} else {
		var jumpErr error
		_, err = st.UpdateUser(req.UserID, func(u *store.UserState) {
			jumpErr = apply(u)
		})
		if jumpErr != nil {
			return 0, jumpErr
		}
		if err != nil {
			return 0, fmt.Errorf("story jump: %w", err)
		}
	}
	if req.Story.Rewind {
		readData = map[string]any{"rewind": true, "reset_count": res.Reset, "carried_count": res.Carried, "dry_run": req.Story.DryRun}
		return res.Reset, nil
	}
	grants := []storyGrant{}
	for _, g := range res.Grants {
		grants = append(grants, storyGrant{PossessionType: int32(g.PossessionType), PossessionID: g.PossessionId, Count: g.Count})
	}
	cleared := res.Cleared
	if cleared == nil {
		cleared = []int32{}
	}
	readData = map[string]any{"cleared": cleared, "grants": grants, "gems": res.Gems, "dry_run": req.Story.DryRun}
	return len(res.Cleared), nil
}
