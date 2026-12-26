// The new-player voice language step's rules: see voice_language_step.h and voice_language.c.
#include "voice_language_step.h"

void voice_step_start(VoiceStep *step) {
    *step = (VoiceStep){VOICE_WAIT, -1, -1, 0, 0, 0};
}

VoiceDo voice_step(VoiceStep *step, VoiceSeen seen) {
    VoiceDo act = {0, 0, 0, -1};
    switch (step->phase) {
    case VOICE_WAIT:
        // Once per device: a device asked before (or a player who is not new) never sees it.
        if (seen.asked) step->phase = VOICE_DONE;
        else if (seen.name_entry) {
            act.open = act.mark = 1;
            step->phase = VOICE_OPENING;
            step->waited = 0;
        }
        break;
    case VOICE_OPENING:
        if (seen.screen) {
            act.cut = 1;
            step->phase = VOICE_OPEN;
            step->original = seen.saved;
            step->settle = VOICE_SETTLE;
            step->cancelled = 0;
        } else if (++step->waited > VOICE_OPEN_LIMIT) {
            step->phase = VOICE_DONE;  // the game never opened it: the name entry goes on as before
        }
        break;
    case VOICE_OPEN:
        if (!seen.screen) {
            // Closed. The choice is already in place (applied as it was made, so the game's OK finds
            // nothing changed and needs no restart); Cancel puts the voice back.
            if (step->cancelled && step->original >= 0 && seen.saved != step->original) act.voice = step->original;
            step->phase = VOICE_DONE;
            break;
        }
        step->cancelled = seen.cancel;
        if (step->settle > 0) {
            if (--step->settle == 0) step->applied = seen.choice;
        } else if (seen.choice != step->applied) {
            step->applied = seen.choice;
            act.voice = seen.choice;
        }
        break;
    }
    return act;
}
