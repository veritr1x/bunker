package service

// renewOpponents puts three new opponents on the Arena's list, free of charge,
// once a battle is settled: near the player's new rank, picked as a paid
// refresh picks them. The game asks for the list each time it opens the window
// to choose one. Upstream keeps the old three until the player pays.
func (s *PvpServiceServer) renewOpponents(userId int64, state arenaState) error {
	entry, err := s.ensureEntry(state, userId)
	if err != nil {
		return err
	}
	shown, err := s.storedMatching(userId, state)
	if err != nil {
		return err
	}
	_, err = s.fillMatching(userId, entry, state, nil, shownIds(shown))

	return err
}
