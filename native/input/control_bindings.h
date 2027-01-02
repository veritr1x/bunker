#pragma once
// Shared with Bunker's input_bindings.py. Index by the original input, so the
// game keeps its existing edge detection, touch gestures and action dispatch.
#include <stdint.h>
#include <stdio.h>
#include <string.h>

enum { CB_FIELD, CB_BATTLE, CB_MENUS, CB_REALTIME, CB_CAMERA, CB_COUNT };
enum { CB_PAD_END=16, CB_KEY=32, CB_SIZE=CB_KEY+305 };
// The mouse's inputs, in Unity's order of the buttons.
enum { CB_LEFT, CB_RIGHT, CB_MIDDLE, CB_BACK, CB_FORWARD, CB_WHEEL_UP, CB_WHEEL_DOWN, CB_MOUSE };
typedef struct {
    uint16_t source[CB_COUNT][CB_SIZE];
    uint16_t mouse[CB_COUNT][CB_MOUSE]; // the action, as the slot of its key. Read it with cb_mouse.
    unsigned active;
} ControlBindings;

static inline int cb_valid(int group, int code) {
    if (code>0 && code<CB_PAD_END) {
        if (code==3 && group!=CB_REALTIME) return 0;
        if (group==CB_FIELD && (code==11 || code==12 || code>=14)) return 0;
        if (group==CB_MENUS && (code==12 || code==14)) return 0;
        if (group==CB_CAMERA && (code==5 || code==8 || code==9)) return 0;
        return 1;
    }
    int key=code-CB_KEY;
    if (group==CB_REALTIME && key>='5' && key<='8') return 0;
    return (key>='a' && key<='z') || (key>='0' && key<='9') ||
        key==9 || key==13 || (key==32 && group!=CB_CAMERA) || key==304 ||
        (key>=280 && key<=293 && key!=287 && key!=290 && key!=292);
}
// Left click taps everywhere but in the arena of a real-time battle. The free
// camera looks around with the right button and changes its speed by the wheel.
static inline int cb_mouse_valid(int group,int input) {
    if (group==CB_CAMERA) return input>=CB_MIDDLE && input<=CB_FORWARD;
    return input>=(group==CB_REALTIME ? CB_LEFT : CB_RIGHT) && input<CB_MOUSE;
}
static inline int cb_mouse_default(int group,int input) {
    if (group!=CB_REALTIME) return 0;
    return input==CB_LEFT ? 'j'+CB_KEY : input==CB_RIGHT ? 'k'+CB_KEY : 0;
}
static inline void cb_parse(ControlBindings *b, const char *text) {
    memset(b,0,sizeof *b);
    for (int i=0; i<CB_COUNT; ++i)
        for (int j=0; j<CB_MOUSE; ++j) b->mouse[i][j]=(uint16_t)cb_mouse_default(i,j);
    for (int i=0; i<CB_COUNT; ++i)
        for (int j=0; j<CB_SIZE; ++j) b->source[i][j]=(uint16_t)j;
    for (const char *line=text; line && *line;) {
        const char *end=strchr(line,'\n');
        int scope,slot,input,n=0;
        if (!strncmp(line,"bind.",5) && sscanf(line,"bind.%1d.%3d=%3d%n",&scope,&slot,&input,&n)==3 &&
            (!line[n] || line[n]=='\n' || line[n]=='\r') && scope>=0 && scope<CB_COUNT &&
            cb_valid(scope,slot) && cb_valid(scope,input) && (slot<CB_PAD_END)==(input<CB_PAD_END)) {
            // Taking a free input must not also trigger its old fallback.
            if (b->source[scope][input]==input) b->source[scope][input]=0;
            b->source[scope][slot]=(uint16_t)input;
            b->active|=1u<<scope;
        } else if (!strncmp(line,"mouse.",6) && sscanf(line,"mouse.%1d.%1d=%3d%n",&scope,&slot,&input,&n)==3 &&
            (!line[n] || line[n]=='\n' || line[n]=='\r') && scope>=0 && scope<CB_COUNT && cb_mouse_valid(scope,slot) &&
            (!input || (input>=CB_PAD_END && cb_valid(scope,input)))) {
            b->mouse[scope][slot]=(uint16_t)input;
            b->active|=1u<<CB_COUNT;
        }
        line=end?end+1:NULL;
    }
}
static inline int cb_key(const ControlBindings *b,int scope,int key) {
    if (scope<0 || scope>=CB_COUNT || !(b->active & (1u<<scope)) || key<0 || key>=CB_SIZE-CB_KEY) return key;
    int source=b->source[scope][key+CB_KEY];
    return source?source-CB_KEY:-1;
}
// The action of a mouse input, as the slot of its key, or 0.
static inline int cb_mouse(const ControlBindings *b,int scope,int input) {
    if (scope<0 || scope>=CB_COUNT) return 0;
    return b->active & (1u<<CB_COUNT) ? b->mouse[scope][input] : cb_mouse_default(scope,input);
}
// Those inputs that have an action, and whether one of PRESSED does what KEY does by default.
static inline unsigned cb_mouse_used(const ControlBindings *b,int scope) {
    unsigned used=0;
    for (int i=0; i<CB_MOUSE; ++i) if (cb_mouse(b,scope,i)) used|=1u<<i;
    return used;
}
static inline int cb_mouse_key(const ControlBindings *b,int scope,unsigned pressed,int key) {
    for (int i=0; i<CB_MOUSE; ++i) if (pressed & (1u<<i) && cb_mouse(b,scope,i)==key+CB_KEY) return 1;
    return 0;
}
static inline int cb_pad(const ControlBindings *b,int scope,int button) {
    return scope>=0 && scope<CB_COUNT && button>=0 && button<CB_PAD_END && (b->active & (1u<<scope)) ? b->source[scope][button] : button;
}
// Preserve the travel of an analog trigger, even when the two are swapped.
static inline void cb_buttons(const ControlBindings *b,int scope,float *values) {
    if (scope<0 || scope>=CB_COUNT || !(b->active & (1u<<scope))) return;
    float physical[CB_PAD_END];
    memcpy(physical,values,sizeof physical);
    for (int i=1;i<CB_PAD_END;++i) values[i]=physical[b->source[scope][i]];
}
