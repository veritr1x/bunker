#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>

namespace bunker::battle {
// A fixed-size, pointer-free copy crosses the desktop module boundary.
// Placement is in the same virtual coordinates as the battle canvas.
struct QuickBar {
    struct Slot {
        char label[49]{};
        uint16_t remaining=0, cooldown=0;
    };
    std::array<Slot,4> slots{};
    // Keep the strip centred even when a pack uses only the outer slots.
    // The hit targets and artwork share this geometry on every player.
    float x(int i) const {
        int left=0, count=0;
        for (int j=0;j<4;++j) if (slots[j].label[0]) {
            left+=j<i;
            ++count;
        }
        return (2*left+1-count)*88.f;
    }
    static constexpr unsigned key(int i) { return 1u<<(i+5); }
    static constexpr unsigned mask=15u<<5;
    unsigned hit(float px,float py,int w,int h) const {
        if (w<320 || h<180) return 0;
        float scale=std::min(h/720.f,w/960.f);
        if (std::abs((h-py)/scale-92)>25) return 0;
        for (int i=0;i<4;++i)
            if (slots[i].label[0] && std::abs((px-w*.5f)/scale-x(i))<=84) return key(i);
        return 0;
    }
};
} // namespace bunker::battle
