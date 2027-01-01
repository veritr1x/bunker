// No game or Unity installation is needed. Exercise the same input and
// per-wave selection paths that run in the Android and iOS libraries.
#include "real_time/real_time.cpp"
#include <cassert>
#include <fstream>

extern "C" void DesktopBattleSelection(int) {}
static int camera=BATTLE_CAMERA_ORIGINAL;
extern "C" int battle_mods_camera(void) { return camera; }
extern "C" void battle_mods_next_camera(void) { camera=(camera+1)%BATTLE_CAMERAS; }

namespace {
using namespace bunker::battle;
constexpr auto attack=Controls::Attack, dodge=Controls::Dodge;
constexpr auto target=Controls::Target, next=Controls::Next;

void layout() {
    TouchLayout ui;
    assert(!ui.hit(0,0));
    struct Size { int w,h,safe; };
    for (auto size:{Size{1920,1080,0}, Size{2340,1080,90}, Size{1024,768,0}, Size{1280,800,24}}) {
        ui.fit(size.w,size.h,true,float(size.safe));
        for (auto b:TouchLayout::buttons) {
            float x=size.w-size.safe-b.right*ui.scale, y=b.bottom*ui.scale;
            assert(x>size.w/2 && x<size.w-size.safe && y>140*ui.scale && y<size.h);
            assert(ui.hit(x,y) && ui.hit(x,y)->key==b.key);
            assert(ui.hit(x+22*ui.scale,y-18*ui.scale)->key==b.key);
            assert(!ui.hit(size.w-x,y));
            assert(!ui.hit(x,45*ui.scale));
        }
        ui.fit(size.w,size.h,false,float(size.safe));
        for (auto b:TouchLayout::buttons) {
            auto k=ui.hit(size.w-size.safe-b.right*ui.scale,b.bottom*ui.scale);
            assert(b.key==next ? !k : k && k->key==b.key);
        }
    }
    ui.fit(0,0,true);
    assert(!ui.hit(10,22));
}

void twoThumbs() {
    Handheld h;
    TouchLayout ui;
    ui.fit(1600,720,true);
    constexpr Point a{1490,226}, d{1343,236}, t{1515,363}, s{1389,355};
    auto touch=[&](int id,Point p,int phase){h.contact(ui,id,p,phase);};
    h.contacts.begin();
    touch(5,a,0);
    touch(2,{160,260},0);
    assert(h.stickId==2 && h.contacts.finish()==attack);
    h.contacts.begin();
    touch(2,{220,340},1);
    touch(5,a,2);
    touch(9,d,0);
    assert(h.stick.x==.6f && h.stick.y==.8f);
    assert(h.contacts.finish()==(attack|dodge));
    h.contacts.begin();
    touch(5,t,1);  // drift off Attack onto Target
    touch(2,s,1);  // the steering finger crosses Switch
    touch(9,d,3);
    assert(!h.contacts.finish());
    h.contacts.begin();
    touch(5,a,1);  // drifting back does not restart a command
    touch(2,t,1);
    touch(9,d,4);
    assert(!h.contacts.finish());
    h.contacts.begin();
    touch(9,t,0);
    touch(5,s,0);
    assert(h.contacts.finish()==(target|next));
    h.contacts.begin();
    assert(!h.contacts.finish());
    h.clear();
    assert(h.stickId==-1 && !h.keys.active(0));
    h.contacts.begin();
    touch(2,{240,50},0); // tapping a portrait
    assert(h.stickId==-1 && !h.contacts.finish());
    h.contacts.begin();
    touch(7,{150,260},0);
    touch(3,a,0);
    assert(h.stickId==7 && h.contacts.finish()==attack);
}

void cancellation() {
    Controls keys;
    Display scene;
    scene.wave=1;
    Input cmd;
    keys.frame(&scene,&cmd,10);
    assert(cmd.cancel);
    keys.sample(11,true,0,false,0);
    keys.sample(12,true,attack|next,false,0);
    keys.frame(&scene,&cmd,13);
    assert(cmd.attack && cmd.held && cmd.change==1);
    keys.sample(14,true,attack|next,false,0);
    keys.frame(&scene,&cmd,15);
    assert(!cmd.attack && cmd.held && !cmd.change);
    keys.sample(16,true,attack|target,false,0);
    keys.sample(17,false,0,false,0);
    keys.frame(&scene,&cmd,18);
    assert(cmd.cancel && !cmd.cycle && !cmd.held);
    keys.sample(19,true,attack,false,0);
    keys.frame(&scene,&cmd,20);
    assert(!cmd.attack && !cmd.held);
    keys.sample(21,true,0,false,0);
    keys.sample(22,true,dodge,false,0);
    ++scene.wave;
    keys.frame(&scene,&cmd,23);
    assert(cmd.cancel && !cmd.dodge);
    assert(!keys.active(273));
    keys.frame(nullptr,nullptr,274);
    assert(!keys.active(275));
}

void controller() {
    // Back and the normal skill bindings must survive when the toggle is off.
    assert(real_time_pad(PAD_BTN_B)==PAD_BTN_B);
    assert(real_time_pad(PAD_BTN_X)==PAD_BTN_X);
    assert(real_time_pad(PAD_BTN_DPAD_DOWN)==PAD_BTN_DPAD_DOWN && camera==BATTLE_CAMERA_ORIGINAL);
    installed=true;
    Display display;
    display.wave=1;
    Input nextFrame;
    phone.keys.frame(&display,&nextFrame,now());
    present(&display);
    assert(real_time_active());
    assert(!real_time_pad(PAD_BTN_B) && phone.keys.pending.dodge);
    assert(!real_time_pad(PAD_BTN_X) && phone.keys.pending.attack);
    assert(!real_time_pad(PAD_BTN_LB) && phone.keys.pending.change==-1);
    assert(!real_time_pad(PAD_BTN_RB) && phone.keys.pending.change==1);
    assert(!real_time_pad(PAD_BTN_R3) && phone.keys.pending.cycle);
    assert(real_time_pad(PAD_BTN_DPAD_LEFT)==PAD_BTN_X);
    assert(!real_time_pad(PAD_BTN_DPAD_DOWN) && camera==BATTLE_CAMERA_CINEMATIC);
    assert(real_time_pad(PAD_BTN_Y)==PAD_BTN_Y);
    assert(real_time_pad(PAD_BTN_MENU)==PAD_BTN_MENU);
    display.cleared=true;
    present(&display);
    assert(!real_time_active() && real_time_pad(PAD_BTN_B)==PAD_BTN_B);
    present(nullptr);
    phone.clear();
    installed=false;
}

void styles() {
    Scene s;
    s.watch(CinematicCamera,1000);
    assert(!s.view.note && s.rig.style==CinematicCamera); // the saved style is not news
    s.watch(OriginalCamera,1016);
    assert(s.view.note && std::strstr(s.view.note,"ORIGINAL") && s.rig.style==OriginalCamera);
    s.watch(OriginalCamera,2800);
    assert(s.view.note);
    s.watch(OriginalCamera,2816);
    assert(!s.view.note);
    // The styles differ as asked: each lower view is also nearer, and a
    // change moves the camera there in well under a second.
    const auto &low=cameraStyle(OriginalCamera), &middle=cameraStyle(CinematicCamera), &high=cameraStyle(TacticalCamera);
    assert(low.pitch<middle.pitch && middle.pitch<high.pitch && low.base<middle.base && middle.base<high.base);
    assert(middle.wider>0 && !low.wider && !high.wider && &cameraStyle(99)==&middle && &cameraStyle(-1)==&middle);
    CameraStyle now=high;
    for (int i=0;i<60;++i) {
        const auto next=toward(now,low,1-std::exp(-5.f/60));
        assert(next.pitch<now.pitch && now.pitch-next.pitch<.035f);
        now=next;
    }
    assert(std::abs(now.pitch-low.pitch)<.005f);
    Lens lens;
    assert(lens.read(55)==55);
    lens.ours=59;
    assert(lens.read(59)==55 && lens.read(45)==45); // a frame the game's camera left alone, then one it set
}

int one=1, zero=0, checks=0;
Object self;
void waveSwitch() {
    std::strcpy(settingsPath,"real_time_battles.conf");
    assert(!configured());
    std::ofstream(settingsPath)<<"enabled=unknown\n";
    assert(!configured());
    Orders o;
    o.configured=[](){ ++checks; return configured(); };
    o.present=[](const Display *){};
    o.poll=[](const Display *,Input *){};
    o.u.object_unbox=[](Object box){return box;};
    o.u.runtime_invoke=[](Object m,Object,Object *,Object *){return m;};
    o.u.gchandle_new=[](Object object,int){self=object;return 1u;};
    o.u.gchandle_free=[](uint32_t){self=nullptr;};
    o.u.gchandle_get_target=[](uint32_t){return self;};
    o.story=o.master=o.battleType=&one;
    o.repeat=&zero;
    int conductor=0, battle=0;
    assert(!o.begin(&conductor,&battle,5,1));
    std::ofstream(settingsPath)<<"enabled=on\r\n";
    assert(configured());
    assert(!o.begin(&conductor,&battle,26,1) && checks==1);
    assert(o.begin(&conductor,&battle,29,2) && checks==2);
    assert(o.fight.pace==1);
    assert(std::remove(settingsPath)==0);
    assert(o.begin(&conductor,&battle,49,2) && checks==2);
    assert(!o.begin(&conductor,&battle,77,3) && checks==3);
    std::ofstream(settingsPath)<<"enabled=on\n";
    o.repeat=&one;
    assert(!o.begin(&conductor,&battle,85,4));
    o.repeat=&zero;
    int arena=int(Story::Arena);
    o.story=&arena;
    assert(!o.begin(&conductor,&battle,91,5));
    o.reset();
    assert(!self);
}

// Enemy attack kinds, the locked target, later waves, assist switches,
// companions and the run of hits.
void pressure() {
    static_assert(advantage(Affinity::Fire,Affinity::Wind)==1 && advantage(Affinity::Wind,Affinity::Fire)==-1);
    static_assert(advantage(Affinity::Light,Affinity::Dark)==1 && advantage(Affinity::Dark,Affinity::Light)==1);
    static_assert(advantage(Affinity::Water,Affinity::None)==0 && advantage(Affinity::Unknown,Affinity::Fire)==0);
    static_assert(strike(97,0)==Strike::Normal && strike(97,1)==Strike::Heavy && strike(99,1)==Strike::Quick);
    static_assert(lead(Strike::Normal,0)==windup && lead(Strike::Heavy,0)==45 && lead(Strike::Quick,0)==27);
    // Even the shortest warning leaves the whole dodge window.
    static_assert(lead(Strike::Quick,2)>invulnerable);
    static_assert(weaponOf(4)==Weapon::Fist && weaponOf(6)==Weapon::Gun && weaponOf(7)==Weapon::Unknown);

    Roster r;
    r.members[0]={1,1,1000,true,true,false};
    r.members[1]={2,2,1000,true,true,false};
    r.members[2]={97,1,1000,false,true,false};
    r.members[3]={99,2,1000,false,true,false};
    r.count=4;
    auto warn=[&](Battle &f,Id control) {
        for (int i=0;i<400 && !f.incoming;++i) f.advance(r,control,1);
        return f.incoming;
    };
    Battle f;
    assert(warn(f,1)==97 && f.clock(97)->kind==Strike::Normal && f.strikeAt-f.tick==windup);
    assert(f.display(r,1).threatKind==Strike::Normal && !f.display(r,1).assist);
    // Too early: an ordinary switch.
    f.select(2);
    assert(!f.assist(1) && !f.guarded(97,1));
    f.select(1);
    f.advance(r,1,windup-assistLead);
    f.select(2);
    assert(f.assist(1) && f.guarded(97,1) && f.guarded(97,2));
    assert(f.clock(2)->readyAt<=f.tick && f.display(r,1).assist);
    f.select(1);
    assert(!f.assist(2));
    f.advance(r,1,assistLead);
    f.focus=97;
    f.started(r.members[2]);
    assert(!f.incoming && f.clock(97)->attacks==1 && f.clock(97)->readyAt==f.tick+140*85/100);
    f.advance(r,1,assistShown);
    assert(!f.display(r,1).assist);
    // The enemy beside the locked target waits longer.
    f.started(r.members[3]);
    assert(f.clock(99)->readyAt==f.tick+140*110/100);
    // Its second attack is heavy: a longer warning and a longer rest.
    assert(warn(f,1)==97 && f.clock(97)->kind==Strike::Heavy && f.strikeAt-f.tick==45);
    assert(f.display(r,1).threatKind==Strike::Heavy);
    f.started(r.members[2]);
    assert(f.clock(97)->readyAt==f.tick+140*5/4*85/100);
    // A queued skill keeps the plain warning.
    f.clock(99)->kind=Strike::Quick;
    f.announce(99);
    assert(f.clock(99)->kind==Strike::Normal && f.strikeAt-f.tick==windup);

    Battle late;
    late.pace=2;
    assert(warn(late,1)==97 && late.strikeAt-late.tick==windup-8);
    late.started(r.members[2]);
    assert(late.clock(97)->readyAt==late.tick+140*80/100);

    // Companions hold back while the player attacks.
    Battle team;
    team.advance(r,1,1);
    team.started(r.members[1]);
    assert(team.clock(2)->readyAt==team.tick+126);
    team.started(r.members[0]);
    assert(team.clock(1)->readyAt==team.tick+46);
    team.started(r.members[1]);
    assert(team.clock(2)->readyAt==team.tick+126*14/10);
    team.advance(r,1,supportWindow);
    team.started(r.members[1]);
    assert(team.clock(2)->readyAt==team.tick+126);

    // The run of hits.
    Battle run;
    run.advance(r,1,1);
    run.landed(1,2);
    run.landed(2,97);
    assert(!run.combo);
    for (int i=0;i<4;++i) run.landed(1,97);
    assert(run.combo==4 && !run.surge && run.display(r,1).combo==4);
    run.landed(1,99);
    assert(run.combo==5 && run.surge);
    run.started(r.members[0]);
    assert(!run.surge && run.clock(1)->readyAt==run.tick+23);
    run.landed(97,2);
    assert(run.combo==5);
    run.landed(97,1);
    assert(!run.combo);
    run.weapon=Weapon::Staff;
    for (int i=0;i<4;++i) run.landed(1,97);
    assert(run.surge);
    run.surge=false;
    run.advance(r,1,comboGap+1);
    assert(!run.combo);
    run.weapon=Weapon::Fist;
    run.started(r.members[0]);
    assert(run.clock(1)->readyAt==run.tick+46*85/100);
    run.edge=-1;
    assert(run.display(r,1).edge==-1);
}

// Unity 2019.4 method and slot identity must both match. A class layout
// change must leave all entries alone.
void checkedSlots() {
    Object table[0x130/sizeof(Object)+4]{};
    uint16_t count=2;
    auto set=[&]{ std::memcpy(reinterpret_cast<char *>(table)+0x122,&count,sizeof count); };
    set();
    Object pointer=&one;
    Object *entries=table+0x130/sizeof(Object);
    entries[0]=pointer;
    entries[1]=nullptr;
    entries[2]=&zero;
    entries[3]=&pointer;
    assert(!slot(table,&pointer));
    entries[2]=pointer;
    assert(slot(table,&pointer)==&entries[2]);
    count=0;
    set();
    assert(!slot(table,&pointer));
    count=100;
    set();
    assert(!slot(table,&pointer));
}
} // namespace

int main() {
    layout();
    twoThumbs();
    cancellation();
    controller();
    styles();
    waveSwitch();
    pressure();
    checkedSlots();
}
