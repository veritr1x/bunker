#pragma once
namespace reincomp::stories {
// POD shared by the input shim and GameAssembly. Unity coordinates start at bottom left.
struct Input {
    int width, height;
    float x, y, dt;
    bool back, up, down, choose, click, left, right, slow, openEntry, release;
    bool gamepad, inactive;
    signed char vertical; // held axis for branching fields, separate from UI presses
    unsigned gameButtons=0;
    bool pointerHeld=false;
    unsigned short bindings; // bit 0 selects controls, bits 1..9 are shortcuts
    float dragX,dragY; // normalized single finger direction, positive up
};

struct Controller {
    int previous=0;
    void update(Input &input,int x,int y,bool a,bool b,bool openEntry) {
        int held=(a?1:0)|(b?2:0)|(openEntry?4:0)|(y>16384?8:0)|(y< -16384?16:0);
        int edge=held & ~previous;
        previous=held;
        input.gamepad=held!=0 || x< -8000 || x>8000;
        input.gameButtons|=(a?1u:0u)|(b?2u:0u)|(openEntry?4u:0u)|(y>16384?64u:0u)|
                           (y< -16384?128u:0u)|(x< -16384?256u:0u)|(x>16384?512u:0u);
        input.choose|=(edge&1)!=0;
        input.back|=(edge&2)!=0;
        input.openEntry=(edge&4)!=0;
        input.up|=(edge&8)!=0;
        input.down|=(edge&16)!=0;
        if(held&24)input.vertical=(held&8)?1:-1;
        input.left|=x< -8000;
        input.right|=x>8000;
        if (x> -19000 && x<19000 && (x< -8000 || x>8000)) input.slow=true;
    }
};

template<typename Press, typename Hold>
Input sample(int w,int h,float x,float y,float dt,bool focus,bool click,Press press,Hold hold) {
    Input result{};
    result.width=w; result.height=h;
    result.x=x; result.y=y; result.dt=dt;
    if (!focus) {result.inactive=true;return result;}
    result.back=press(27);
    result.up=press(273) || press('w');
    result.down=press(274) || press('s');
    result.vertical=(hold(273) || hold('w')) - (hold(274) || hold('s'));
    result.choose=press(13) || press('e') || press(' ');
    result.click=click;
    result.left=hold('a') || hold(276);
    result.right=hold('d') || hold(275);
    result.gameButtons=((hold(13)||hold('e'))?1u:0u)|(hold(27)?2u:0u)|(hold('r')?4u:0u)|
                       (hold(32)?8u:0u)|(hold('q')?16u:0u)|(hold('f')?32u:0u)|
                       (result.vertical>0?64u:0u)|(result.vertical<0?128u:0u)|
                       (result.left?256u:0u)|(result.right?512u:0u);
    result.slow=hold(303) || hold(304);
    if (press(9)) result.bindings|=1;
    for (int n=1;n<=9;++n) if (press('0'+n)) result.bindings|=1<<n;
    return result;
}
} // namespace reincomp::stories
