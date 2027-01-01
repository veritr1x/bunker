#pragma once

#include "real_time_arena.h"
#include "real_time_camera.h"

namespace bunker::battle {

// Inputs, scene updates and camera callbacks run on the Unity thread.
// Only copy values from the order conductor. Never retain a guest pointer.
struct Scene {
    View view;
    Arena arena;
    CameraRig rig;
    Display state;
    uint64_t received = 0, lateAt = 0;
    bool touch = false;
    int camera = -1;
    uint64_t noteUntil = 0;

    void update(const Display *data,uint64_t now) {
        state=data ? *data : Display{};
        received=now;
    }

    // The player's camera style, each frame. A new one is named on screen.
    void watch(int style,uint64_t now) {
        if (style!=camera && camera>=0) noteUntil=now+1800;
        camera=rig.style=style;
        static const char *const names[CameraStyles]{"CAMERA   CINEMATIC","CAMERA   TACTICAL","CAMERA   ORIGINAL"};
        view.note=now<noteUntil ? names[style>=0 && style<CameraStyles ? style : CinematicCamera] : nullptr;
    }

    bool active(uint64_t now) const {
        return state.wave && state.player && now-received<=250;
    }

    void render(Resolve api,Log log,uint64_t now) {
        if (!active(now)) {
            if (!state.wave) {
                arena.restore();
                rig.wave=0;
            }
            view.hide();
            return;
        }
        if (arena.init(api,log)) arena.frame(state);
        if (view.init(api,log) && now-lateAt>250) view.render(state,touch);
    }

    void late(Resolve api,Log log,Object brain,uint64_t now,bool freeCamera=false) {
        if (!active(now) || !view.prepared) return;
        if (!freeCamera && rig.init(api,log)) rig.late(brain,state,view);
        view.render(state,touch);
        lateAt=now;
    }
};
} // namespace bunker::battle
