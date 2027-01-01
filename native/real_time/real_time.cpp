// Unity 2019.4, ARM64, game 3.7.1. Access IL2CPP metadata only after
// startup, from the first full EventSystem.Update on the Unity thread.
#include "real_time.h"
#ifdef REINCOMP_MOBILE_STORIES
#include "../mobile-stories.h"
#include "../input/mobile-pad.h"
#endif
#include "real_time_handheld.h"
#include "../external-player.h"
#include "../input/controller_rules.h"
extern "C" {
#include "../battle/battle_mods.h"
}
#include <atomic>
#include <ctime>

extern "C" void DesktopBattleSelection(int presenter);

namespace {
using namespace bunker::battle;
static_assert(int(CinematicCamera)==BATTLE_CAMERA_CINEMATIC && int(TacticalCamera)==BATTLE_CAMERA_TACTICAL &&
              int(OriginalCamera)==BATTLE_CAMERA_ORIGINAL && int(CameraStyles)==BATTLE_CAMERAS,
              "the camera styles must match battle_mods_settings.h");

std::atomic<bool> initialized{false};
std::atomic<uint64_t> activeUntil{0};
char settingsPath[1100]{};

bool configured() {
    bool local=false;
#ifdef REINCOMP_MOBILE_STORIES
    local=reincomp::stories::mobileStories().local.load() && !std::getenv("REINCOMP_PLAY_REMOTE");
#endif
    tactics().load(local?std::filesystem::path(settingsPath).parent_path():std::filesystem::path{});
    if (tactics().scoped || tactics().techniques.enabled) return true;
    int choice=external_player((local || std::getenv("REINCOMP_PLAY_REMOTE"))?settingsPath:nullptr).real_time;
    if (choice>=0) return choice!=0;
    auto f=std::fopen(settingsPath,"r");
    if (!f) return false;
    char value[64]{};
    bool read=std::fgets(value,sizeof value,f)!=nullptr;
    std::fclose(f);
    value[std::strcspn(value,"\r\n")]='\0';
    return read && !std::strcmp(value,"enabled=on");
}
Resolve api=nullptr;
Log report=nullptr;
Orders orders;
Handheld phone;
Scene scene;
bool attempted=false, installed=false;

uint64_t now() {
    timespec t{};
    clock_gettime(CLOCK_MONOTONIC,&t);
    return uint64_t(t.tv_sec)*1000+uint64_t(t.tv_nsec)/1000000;
}

void input(const Display *display,Input *keys) {
    if (!display) phone.clear();
    else phone.keys.frame(display,keys,now());
}

void present(const Display *display) {
    DesktopBattleSelection(display ? display->portrait : 0);
    const auto at=now();
    activeUntil.store(display && !display->cleared ? at+250 : 0);
    scene.update(display,at);
}

using Method=void (*)(Object,Object);
using Calculate=bool (*)(Object,Object);
Method originalUpdate=nullptr,originalDestroy=nullptr;
Calculate originalCalculate=nullptr;

void update(Object self,Object method) {
    if (!installed || !orders.step(self)) originalUpdate(self,method);
}
bool calculate(Object self,Object method) {
    bool evaded=originalCalculate(self,method);
    return installed ? orders.resolve(self,evaded) : evaded;
}
void destroy(Object self,Object method) {
    if (installed && orders.conductor && orders.u.gchandle_get_target(orders.conductor)==self) {
        orders.reset();
        scene.render(api,report,now());
        scene.view.release();
    }
    originalDestroy(self,method);
}

// TurnbaseUpdate and Calculate are virtual calls. Match both halves of
// VirtualInvokeData before installing on their concrete classes. In
// particular, do not replace the methods on the base class or modify code.
// The 64-bit Unity player used by 3.7.1 stores the vtable at +0x130.
Object *slot(Object klass,Object method) {
    const auto count=Unity::read<uint16_t>(klass,0x122);
    const auto pointer=Unity::read<Object>(method,0);
    if (!pointer || count<1 || count>64) return nullptr;
    auto table=reinterpret_cast<Object *>(static_cast<uint8_t *>(klass)+0x130);
    for (int i=0;i<count;++i) {
        auto entry=table+2*i;
        if (entry[1]==method && entry[0]==pointer) return entry;
    }
    return nullptr;
}

bool install() {
    static_assert(sizeof(Object)==8,"Requires ARM64");
    if (!orders.init(api,report,input,present) || !phone.init(api,report) ||
        !scene.view.init(api,report)) return false;
    scene.touch=true;
    orders.configured=configured;
    auto init=reinterpret_cast<void(*)(Object)>(api("il2cpp_runtime_class_init"));
    if (!init) return false;
    init(orders.conductorClass);
    init(orders.evadeClass);
    auto tick=slot(orders.conductorClass,orders.update);
    auto evade=slot(orders.evadeClass,orders.calculate);
    auto cleanup=static_cast<Object *>(orders.onDestroy);
    if (!tick || !evade || !cleanup || !*cleanup) return false;
    originalUpdate=reinterpret_cast<Method>(*tick);
    originalCalculate=reinterpret_cast<Calculate>(*evade);
    originalDestroy=reinterpret_cast<Method>(*cleanup);
    __atomic_store_n(evade,reinterpret_cast<Object>(calculate),__ATOMIC_RELEASE);
    __atomic_store_n(cleanup,reinterpret_cast<Object>(destroy),__ATOMIC_RELEASE);
    __atomic_store_n(tick,reinterpret_cast<Object>(update),__ATOMIC_RELEASE);
    return true;
}
} // namespace

void real_time_init(void *(*resolve)(const char *),void (*log)(const char *),const char *mods_path) {
    if (!resolve || !mods_path || initialized.load()) return;
    const char *slash=std::strrchr(mods_path,'/');
    if (!slash) return;
    int n=std::snprintf(settingsPath,sizeof settingsPath,"%.*s/real_time_battles.conf",int(slash-mods_path),mods_path);
    if (n<=0 || size_t(n)>=sizeof settingsPath) return;
    api=resolve;
    report=log;
    initialized.store(true,std::memory_order_release);
}

void real_time_frame() {
    if (!initialized.load(std::memory_order_acquire)) return;
    #ifdef REINCOMP_MOBILE_STORIES
    if (report) reincomp::stories::mobileStories().frame(api,report,now());
    reincomp::mobile_pad::frame(api,now());
    #endif
    if (!attempted) {
        attempted=true;
        installed=install();
        if (report) report(installed ? "Real-time battles: control ready" :
                                      "Real-time battles: unsupported game bindings, using standard battles");
    }
    if (!installed) return;
    auto at=now();
    scene.watch(battle_mods_camera(),at);
    scene.render(api,report,at);
    if (scene.state.wave) phone.sample(scene,at);
}

void real_time_late(void *brain,int free_camera) {
    if (installed) scene.late(api,report,brain,now(),free_camera!=0);
}

int real_time_active() {
    return now()<activeUntil.load();
}

int real_time_pad(int button) {
    if (!installed || !real_time_active() || !phone.keys.active(now())) return button;
    auto &input=phone.keys.pending;
    switch (button) {
        case PAD_BTN_X: input.attack=true; break;
        case PAD_BTN_B: input.dodge=true; break;
        case PAD_BTN_LB: input.change=-1; break;
        case PAD_BTN_RB: input.change=1; break;
        case PAD_BTN_R3: input.cycle=true; break;
        case PAD_BTN_DPAD_LEFT: return PAD_BTN_X; // first skill remains available
        case PAD_BTN_DPAD_DOWN: battle_mods_next_camera(); break;
        default: return button;
    }
    return PAD_BTN_NONE;
}
