// The new-player voice language step's rules (voice_language.c): what to do
// each check, from what the game shows. Plain C, tested on the host.
#ifndef VOICE_LANGUAGE_STEP_H
#define VOICE_LANGUAGE_STEP_H

enum { VOICE_WAIT, VOICE_OPENING, VOICE_OPEN, VOICE_DONE };
/** Checks (frames) the screen gets to set itself up before its choice counts: it passes through values meanwhile. */
#define VOICE_SETTLE 30
/** Checks to wait for the screen once asked for, before giving up. */
#define VOICE_OPEN_LIMIT 900

typedef struct {
    int phase;       // VOICE_*
    int original;    // the voice language when the screen opened
    int applied;     // the choice last applied
    int settle;      // checks left before the screen's choice counts
    int waited;      // checks since the screen was asked for
    int cancelled;   // the screen's Cancel was pressed
} VoiceStep;

/** What the game shows at one check. */
typedef struct {
    int asked;        // this device was asked before (the marker file exists)
    int name_entry;   // a new player's name entry is the front dialog
    int screen;       // the voice screen (Settings > Game) is open
    int choice;       // the screen's voice choice
    int saved;        // the voice language the game uses now
    int cancel;       // the screen's Cancel was pressed
} VoiceSeen;

/** What to do now. */
typedef struct {
    int open;   // ask for the voice screen
    int mark;   // write the marker: this device has been asked
    int cut;    // cut the screen down to the voice choice
    int voice;  // set the voice language to this, or -1
} VoiceDo;

void voice_step_start(VoiceStep *step);
VoiceDo voice_step(VoiceStep *step, VoiceSeen seen);

#endif
