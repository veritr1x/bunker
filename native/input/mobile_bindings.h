#pragma once
#include "control_bindings.h"
#include "controller_actions.h"

// GameController GCKeyCode and Android KeyEvent are translated to these
// compact positions. The first 36 follow the USB keyboard page (A..Z, 1..0).
enum { MB_ENTER=36, MB_TAB, MB_SPACE, MB_SHIFT, MB_PAGEUP, MB_PAGEDOWN,
       MB_F1, MB_F6=MB_F1+5, MB_UP=MB_F1+12, MB_LEFT, MB_DOWN, MB_RIGHT, MB_KEYS };
enum { MB_FORWARD=16, MB_WEST, MB_BACKWARD, MB_EAST, MB_WALK, MB_TOGGLE };
#define MB_BIT(n) (1u<<(n))
typedef struct {
    ControlBindings bindings;
    uint64_t keys, block_keys;
    unsigned held, block_pad, key_buttons;
    int scope, started;
    float lt, rt;
} MobileBindings;

static inline void mb_load(MobileBindings *m,const char *path) {
    char text[4096];
    FILE *file=path?fopen(path,"rb"):NULL;
    size_t n=file?fread(text,1,sizeof text-1,file):0;
    if (file) fclose(file);
    text[n]=0;
    cb_parse(&m->bindings,text);
    m->block_pad=m->held;
    m->block_keys=m->keys;
}
static inline int mb_index(int code) {
    if (code>='a' && code<='z') return code-'a';
    if (code>='1' && code<='9') return 26+code-'1';
    if (code=='0') return 35;
    if (code>=282 && code<=293) return MB_F1+code-282;
    switch(code) {
    case 13:return MB_ENTER;
    case 9:return MB_TAB;
    case 32:return MB_SPACE;
    case 304:return MB_SHIFT;
    case 280:return MB_PAGEUP;
    case 281:return MB_PAGEDOWN;
    default:return -1;
    }
}
static inline int mb_key(const MobileBindings *m,int key) {
    int i=mb_index(cb_key(&m->bindings,m->scope,key));
    return i>=0 && ((m->keys & ~m->block_keys)>>i&1);
}
// Each bit is a logical controller_rules button. Both mobile clients feed
// their existing press/release, pointer, scrolling and analog camera paths.
static inline unsigned mb_sample(MobileBindings *m,int scope,unsigned held,uint64_t keys,float lt,float rt) {
    if (scope<0 || scope>=CB_COUNT) scope=CB_FIELD;
    if (m->started && m->scope!=scope) {
        m->block_pad=m->held;
        m->block_keys=m->keys;
    }
    m->started=1; m->scope=scope; m->held=held; m->keys=keys;
    m->block_pad&=held; m->block_keys&=keys;
    held&=~m->block_pad;
    unsigned out=0;
    for(int i=1;i<CB_PAD_END;++i)
        if (held & MB_BIT(cb_pad(&m->bindings,scope,i))) out|=MB_BIT(i);
    unsigned pad=out;
    m->key_buttons=0;
    if (scope==CB_FIELD || scope==CB_CAMERA || scope==CB_REALTIME) {
        const int directions[]={'w','a','s','d'};
        for(int i=0;i<4;++i)
            if (mb_key(m,directions[i]) || ((keys&~m->block_keys)>>(MB_UP+i)&1)) out|=MB_BIT(MB_FORWARD+i);
    }
    if (mb_key(m,287)) out|=MB_BIT(MB_TOGGLE);
    if (scope==CB_CAMERA) {
#if defined(BUNKER_REAL_TIME) && (defined(__ANDROID__) || defined(__APPLE__))
        extern void rein_game_buttons(unsigned) __attribute__((weak));
        if (rein_game_buttons) rein_game_buttons(0);
#endif
        float values[CB_PAD_END]={0};
        for (int i=1;i<CB_PAD_END;++i) if (held&MB_BIT(i)) values[i]=1;
        if (lt>0 && !(m->block_pad&MB_BIT(PAD_BTN_LT))) values[PAD_BTN_LT]=lt;
        if (rt>0 && !(m->block_pad&MB_BIT(PAD_BTN_RT))) values[PAD_BTN_RT]=rt;
        cb_buttons(&m->bindings,scope,values);
        m->lt=mb_key(m,'q')?1:values[PAD_BTN_LT];
        m->rt=mb_key(m,'e')?1:values[PAD_BTN_RT];
        if (mb_key(m,288)) out|=MB_BIT(PAD_BTN_X);
        if (mb_key(m,289)) out|=MB_BIT(PAD_BTN_Y);
        if (mb_key(m,304)) out|=MB_BIT(PAD_BTN_A);
        return out;
    }
    if (mb_key(m,13)) out|=MB_BIT(PAD_BTN_A);
    if (mb_key(m,'m')) out|=MB_BIT(PAD_BTN_MENU);
    if (scope!=CB_FIELD) {
        if (mb_key(m,'q')) out|=MB_BIT(PAD_BTN_LB);
        if (mb_key(m,'e')) out|=MB_BIT(PAD_BTN_RB);
    }
    if (scope==CB_FIELD || scope==CB_MENUS) {
        if (mb_key(m,32)) out|=MB_BIT(PAD_BTN_Y);
        if (scope==CB_FIELD) {
            if (mb_key(m,'r')) out|=MB_BIT(PAD_BTN_X);
            if (mb_key(m,9)) out|=MB_BIT(PAD_BTN_L3);
            if (mb_key(m,304)) out|=MB_BIT(MB_WALK);
        } else {
            if (mb_key(m,280)) out|=MB_BIT(PAD_BTN_DPAD_UP);
            if (mb_key(m,281)) out|=MB_BIT(PAD_BTN_DPAD_DOWN);
        }
    } else {
        if (mb_key(m,'1')) out|=MB_BIT(scope==CB_REALTIME?PAD_BTN_DPAD_LEFT:PAD_BTN_X);
        if (mb_key(m,'2')) out|=MB_BIT(PAD_BTN_Y);
        if (mb_key(m,'3')) out|=MB_BIT(PAD_BTN_RT);
        if (mb_key(m,'4')) out|=MB_BIT(PAD_BTN_LT);
        if (mb_key(m,'t')) out|=MB_BIT(PAD_BTN_R3);
        if (mb_key(m,'f')) out|=MB_BIT(PAD_BTN_DPAD_UP);
        if (mb_key(m,'g')) out|=MB_BIT(PAD_BTN_DPAD_RIGHT);
        if (scope==CB_REALTIME) {
            if (mb_key(m,'j')) out|=MB_BIT(PAD_BTN_X);
            if (mb_key(m,'k')) out|=MB_BIT(PAD_BTN_B);
            if (mb_key(m,'c')) out|=MB_BIT(PAD_BTN_DPAD_DOWN);
        }
    }
#if defined(BUNKER_REAL_TIME) && (defined(__ANDROID__) || defined(__APPLE__))
    extern void rein_game_buttons(unsigned) __attribute__((weak));
    if (rein_game_buttons) {
        unsigned game=out;
        if(mb_key(m,'q'))game|=MB_BIT(PAD_BTN_LB);
        if(mb_key(m,'f'))game|=MB_BIT(PAD_BTN_RB);
        if(mb_key(m,'e'))game|=MB_BIT(PAD_BTN_A);
        rein_game_buttons(scope==CB_FIELD ? game : 0);
    }
#endif
    m->key_buttons=out & ~pad;
    return out;
}

// A mod's control program reads the whole controller while the player walks in
// a field. Sticks count right and up as positive, after the player's dead zones.
static inline void mb_game_pad(int field,float lx,float ly,float rx,float ry,float lt,float rt) {
#if defined(BUNKER_REAL_TIME) && (defined(__ANDROID__) || defined(__APPLE__))
    extern void rein_game_pad(int,float,float,float,float,float,float,float) __attribute__((weak));
    if (rein_game_pad) rein_game_pad(field,lx,ly,rx,ry,lt,rt,0);
#else
    (void)field; (void)lx; (void)ly; (void)rx; (void)ry; (void)lt; (void)rt;
#endif
}

// The game checks keyboard focus and applies the direct-action keyboard
// rules in menus and battles. Field walk, run and skip use the pad actions.
static inline int mb_request(const MobileBindings *m,int button) {
    if (button<=0 || button>=CB_PAD_END || !(m->key_buttons&MB_BIT(button))) return button;
    if (button==PAD_BTN_Y && m->scope==CB_MENUS) return button;
    if (m->scope==CB_FIELD && button!=PAD_BTN_A && button!=PAD_BTN_MENU) return button;
    return button | BUNKER_PAD_KEY;
}
