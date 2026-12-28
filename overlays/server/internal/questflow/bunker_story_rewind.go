package questflow

import (
	"errors"
	"slices"

	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

var ErrNotEarlier = errors.New("choose an earlier main story quest to rewind")

func storyCleared(q store.UserQuestState) bool {
	return q.ClearCount > 0 || q.QuestStateType == model.UserQuestStateTypeCleared
}

// Sun and Moon pay the same story milestones under separate quest IDs. Pair
// them by chapter and quest order, never by reward group (many unrelated
// quests use the same 100-gem group). Refuse an unfamiliar route layout.
func storyPeers(p *masterdata.StoryPath) (map[int32]int32, error) {
	peers := make(map[int32]int32)
	routes := p.Seasons[2]
	if len(routes) < 2 {
		return peers, nil
	}
	a, b := p.Chapters[routes[0]], p.Chapters[routes[1]]
	mismatch := errors.New("cannot match the Sun and Moon chapters in this game data")
	if len(routes) != 2 || len(a) != len(b) {
		return nil, mismatch
	}
	for i, ch := range a {
		if len(ch.QuestIds) != len(b[i].QuestIds) {
			return nil, mismatch
		}
		for j, q := range ch.QuestIds {
			peer := b[i].QuestIds[j]
			peers[q], peers[peer] = peer, q
		}
	}
	return peers, nil
}

// RewindMainStory never runs the forward grant path. Keep first-clear receipts
// even when a quest has no clear left. Both normal victories and Story Jump
// check IsRewardGranted independently of the story's current clear count.
func (h *QuestHandler) RewindMainStory(user *store.UserState, p *masterdata.StoryPath, t StoryTarget, nowMillis int64) (JumpResult, error) {
	var res JumpResult
	if len(user.Costumes) == 0 {
		return res, ErrNoOpening
	}
	if user.QuestAutoOrbit.MaxAutoOrbitCount > 0 {
		return res, errors.New("finish auto-repeat before rewinding the story")
	}
	head := p.SceneQuest[user.MainQuest.HeadQuestSceneId]
	season, route := p.SeasonOf(t.QuestId), p.RouteOf[t.QuestId]
	if head == 0 || season == 0 || p.FirstScene[t.QuestId] == 0 {
		return res, ErrNotEarlier
	}
	chosen := t.Season2Route
	if season == 2 && chosen == 0 {
		chosen = route
	}
	if season == 3 {
		if taken := season2RouteOf(user, p); taken != 0 {
			chosen = taken
		} else if chosen == 0 {
			chosen = 2
		}
	}
	prefix, err := p.Path(t.QuestId, chosen)
	if err != nil {
		return res, err
	}
	// Compare positions on the selected path, not scene IDs across routes.
	// While still in season 2 the normal jump handles an unplayed route.
	if p.SeasonOf(head) < season || slices.Contains(prefix, head) ||
		(p.SeasonOf(head) == season && (head == t.QuestId || p.RouteOf[head] != route) && !storyCleared(user.Quests[t.QuestId])) {
		return res, ErrNotEarlier
	}
	keep := make(map[int32]bool, len(prefix))
	for _, q := range prefix {
		keep[q] = true
	}
	var peers map[int32]int32
	if season <= 2 {
		peers, err = storyPeers(p)
		if err != nil {
			return res, err
		}
	}

	// Don't touch difficulties, event quests, replay rewards, tutorials,
	// decks or inventory. Old imports may have clears but no paid flag.
	for q, peer := range peers {
		old := user.Quests[q]
		if old.IsRewardGranted || storyCleared(old) {
			other := user.Quests[peer]
			// Only carry an actual clear to the corresponding earlier quest
			// on the chosen route. A paid flag alone isn't story progress.
			if keep[peer] && storyCleared(old) && !storyCleared(other) {
				user.Quests[peer] = store.UserQuestState{QuestId: peer, QuestStateType: model.UserQuestStateTypeCleared,
					ClearCount: 1, LastClearDatetime: nowMillis, IsRewardGranted: true, LatestVersion: nowMillis}
				res.Carried++
			} else if !other.IsRewardGranted {
				other.QuestId, other.IsRewardGranted, other.LatestVersion = peer, true, nowMillis
				user.Quests[peer] = other
			}
		}
		for _, id := range h.MissionIdsByQuestId[q] {
			src := user.QuestMissions[store.QuestMissionKey{QuestId: q, QuestMissionId: id}]
			dst := store.QuestMissionKey{QuestId: peer, QuestMissionId: id}
			if src.IsClear && !user.QuestMissions[dst].IsClear && slices.Contains(h.MissionIdsByQuestId[peer], id) {
				src.QuestId, src.LatestVersion = peer, nowMillis
				user.QuestMissions[dst] = src
			}
		}
	}

	for q := range p.RouteOf {
		if p.SeasonOf(q) < season || keep[q] {
			continue
		}
		old, exists := user.Quests[q]
		if !exists {
			continue
		}
		if storyCleared(old) {
			res.Reset++
		}
		if old.IsRewardGranted || storyCleared(old) {
			user.Quests[q] = store.UserQuestState{QuestId: q, IsRewardGranted: true, LatestVersion: nowMillis}
		} else {
			delete(user.Quests, q)
		}
	}

	// The current ending choice must be playable again. Keep the history
	// of effects the player has already seen.
	for key, effect := range h.SceneChoiceEffectIdByKey {
		q := p.SceneQuest[key.QuestSceneId]
		if key.QuestFlowType == model.QuestFlowTypeMainFlow && p.SeasonOf(q) >= season && !keep[q] {
			if group, ok := h.SceneChoiceGroupingIdByEffectId[effect]; ok {
				delete(user.QuestSceneChoices, group)
			}
		}
	}
	setStoryPosition(user, p, t.QuestId, nowMillis)
	user.MainQuest.ReplayFlowCurrentQuestSceneId, user.MainQuest.ReplayFlowHeadQuestSceneId = 0, 0
	user.Battle.IsActive = false
	resetStoryExtras(user)
	store.ResetQuestBattle(user, 0)
	return res, nil
}
