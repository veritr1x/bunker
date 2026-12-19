package masterdata

import "lunar-tear/server/internal/utils"

// isJapaneseMaster says whether the installed master data is Japan's. Its
// event quest link 7 opens shop 10001 for consumable 11, Global's for 35;
// android_calendar.py tells the regions apart the same way.
func isJapaneseMaster() bool {
	rows, err := utils.ReadTable[EntityMEventQuestLink]("m_event_quest_link")
	if err != nil {
		return false
	}
	for _, r := range rows {
		if r.EventQuestLinkId == 7 {
			return r.DestinationDomainType == 3 && r.DestinationDomainId == 10001 && r.PossessionType == 6 && r.PossessionId == 11
		}
	}
	return false
}
