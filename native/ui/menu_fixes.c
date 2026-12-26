// Three menus that showed stale or wrong values, fixed in place as on the
// desktop builds (reincomp game/patches.json and bunker-library-patches.c).
//
// Enhancement preview (UserDataBasicView.UpdateExp): the EXP bar and numbers
// were measured from the current level's start even when the selected
// materials carry the item past it. The preview now counts from the projected
// level's threshold, and shows nothing left at the level cap.
//
// Friends (FriendDialogPresenter.OnAddRecommendedUserId): with the local
// server a recommended player accepts at once, but the parent list and its
// count stayed as they were until the dialog was reopened. The method keeps
// its presenter and ends in OnRefreshApproveListAccept.
//
// Hidden Stories (LibrarySecretReportPresenter.ChangeSelectSeason): the -1
// passed to RecycleListSetup.Setup reuses the previous season's scroll
// position, so a shorter season opened blank until it was scrolled. Row 0.
//
// RVAs from the 3.7.1 Global ARM64 game. Every word is checked first; on any
// unknown instruction nothing is changed. The Japanese library is laid out
// differently and these sites have not been located in it.
#include "menu_fixes.h"
#include "../game_region.h"

#include <string.h>

static const struct { uint32_t rva, original, patched; } kSites[] = {
    {0x2E2F06C, 0xb94013b8u, 0x0b1402b8u},  // UpdateExp: ldr w24, [x29, #0x10] -> add w24, w21, w20 (current plus selected EXP)
    {0x2E2F078, 0x4b190359u, 0x1a98c338u},  // sub w25, w26, w25 -> csel w24, w25, w24, gt (the projected level's start below the cap)
    {0x2E2F0A8, 0x2a1903e4u, 0x4b190344u},  // mov w4, w25 -> sub w4, w26, w25 (next threshold less the projected one)
    {0x3196A68, 0xf81d0ff5u, 0xa9bd03f5u},  // OnAddRecommendedUserId: str x21, [sp, #-0x30]! -> stp x21, x0, [sp, #-0x30]!
    {0x3196AE0, 0xf84307f5u, 0xa8c303f5u},  // ldr x21, [sp], #0x30 -> ldp x21, x0, [sp], #0x30
    {0x3196AE4, 0xd65f03c0u, 0x17ffff83u},  // ret -> b OnRefreshApproveListAccept
    {0x2DC6D50, 0x12800002u, 0x2a1f03e2u},  // ChangeSelectSeason: mov w2, #-1 -> mov w2, wzr
};

int menu_fixes_apply(uint8_t *base, int (*write_word)(uint32_t *address, uint32_t value)) {
    if (bunker_game_japanese) return 0;
    const int count = sizeof kSites / sizeof kSites[0];
    for (int i = 0; i < count; i++) {
        uint32_t now = *(uint32_t *)(base + kSites[i].rva);
        if (now != kSites[i].original && now != kSites[i].patched) return -1;
    }
    for (int i = 0; i < count; i++) {
        uint32_t *address = (uint32_t *)(base + kSites[i].rva);
        if (*address != kSites[i].patched && write_word(address, kSites[i].patched)) return -1;
    }
    return 0;
}

// Only the deck screen, whose Resources.LoadAsync stalled the main thread.
// organization_detail keeps the game's own asynchronous load: from the field's
// "Begin battle?" Loadout, a character opened in the same frame left only the
// room behind, with no screen and no way out. Compare the complete IL2CPP string
// (object header, signed length, UTF-16 data), without needing a terminator.
void *loadout_try_prefab(uint8_t *path, void *type, resource_load_fn load) {
    static const uint16_t top[] = u"2D/Prefab/HeadUpDisplay/outgame/organization/screen/organization_top";
    if (!path || !type) return NULL;
    int32_t length = *(int32_t *)(path + 16);
    if (length == sizeof top / sizeof *top - 1 && !memcmp(path + 20, top, sizeof top - 2))
        return load(path, type, NULL);
    return NULL;
}
