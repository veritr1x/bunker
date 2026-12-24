package store

import "slices"

// AllInOneChoice limits what Bunker's All in One gives (the summon screen's
// Select box, service/bunker_all_in_one_pick.go): the characters, weapon types
// and exact items picked, together. No picks is everything.
type AllInOneChoice struct {
	Picks []AllInOnePick `json:"picks,omitempty"`
	Lang  string         `json:"lang,omitempty"` // the page's language, for the box's label
}

// AllInOnePick is one character or weapon type, or exact items of it.
type AllInOnePick struct {
	Kind  int32   `json:"kind"`            // possession type: costumes or weapons
	Group int32   `json:"group"`           // the character, or the weapon type
	Items []int32 `json:"items,omitempty"` // exact costumes or weapons; none: all of them
}

func (c AllInOneChoice) clone() AllInOneChoice {
	c.Picks = slices.Clone(c.Picks)
	for i := range c.Picks {
		c.Picks[i].Items = slices.Clone(c.Picks[i].Items)
	}
	return c
}

func (c AllInOneChoice) equal(o AllInOneChoice) bool {
	return c.Lang == o.Lang && slices.EqualFunc(c.Picks, o.Picks, func(a, b AllInOnePick) bool {
		return a.Kind == b.Kind && a.Group == b.Group && slices.Equal(a.Items, b.Items)
	})
}
