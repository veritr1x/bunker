package store

// The element ★★★★ Guaranteed Summons Tickets (Fire, Water, Wind, Light,
// Dark) came in four issues, each with its own item id and expiry term:
// 1205-1209, 1210-1214, 1215-1219 and 1220-1224. They share a name and an
// icon, and each element has one ticket summon (970003-970007), which takes
// the first issue. Nothing expires here, so the later issues are kept as the
// first: one stack per element, all of it usable on that summon.
const (
	elementTicketFirst int32 = 1205
	elementTicketLast  int32 = 1224
	elementTicketKinds int32 = 5
)

// TicketStack is the item a summon ticket is kept as: the first issue of an
// element ticket, any other item itself.
func TicketStack(id int32) int32 {
	if id < elementTicketFirst+elementTicketKinds || id > elementTicketLast {
		return id
	}
	return elementTicketFirst + (id-elementTicketFirst)%elementTicketKinds
}

// MergeAllTickets moves the later issues of the element tickets a save holds
// into their first issue's stack (a save from before they were one stack, an
// imported account).
func MergeAllTickets(user *UserState) {
	for id := elementTicketFirst + elementTicketKinds; id <= elementTicketLast; id++ {
		count, held := user.ConsumableItems[id]
		if !held {
			continue
		}
		if count > 0 {
			user.ConsumableItems[TicketStack(id)] += count
		}
		delete(user.ConsumableItems, id)
	}
}
