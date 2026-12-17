#pragma once
// Observe native quest progress from Unity's update on Android and iOS.
#include "runner.h"

namespace reincomp::field {
// A restart can select the new scene while the completed event map and its
// state machine still exist. Claim each map instance once. Keep the managed
// wrapper rooted until the next map so an address cannot be recycled.
struct EventMap {
    uint32_t handle=0;
    P current() const {return handle?unity.gchandle_get_target(handle):nullptr;}
    void clear() {
        if(handle)unity.gchandle_free(handle);
        handle=0;
    }
    bool claim(P map) {
        if(!alive(map) || map==current())return false;
        clear();
        handle=unity.gchandle_new(map,0);
        verify(handle!=0,"Cannot retain the active event map");
        return true;
    }
    bool live(P root) const {
        return alive(current()) && (!root || alive(root));
    }
};

struct Handheld {
    EventMap eventMap;
    Runner runner;
    ReincompSceneHost bridge{};
    unsigned last=0,fromMenu=0;
    float every=0;
    bool started=false,running=false,failed=false;
    P current=nullptr;
    std::filesystem::file_time_type stamp{};

    template<class T=P> static T field(P obj,const char *key) {
        if(!obj)return {};
        auto f=unity.class_get_field_from_name(unity.object_get_class(obj),key);
        return f?U::read<T>(obj,unity.field_get_offset(f)):T{};
    }
    static void caption(P text,const char *label) {
        if(!alive(text))return;
        static auto type=klass("TMP_Text","TMPro");
        static auto get=unity.method(type,"get_text");
        static auto set=unity.method(type,"set_text",1);
        auto value=unity.call(get,text);
        size_t size=std::strlen(label);
        if(value && size==U::read<unsigned>(value,16)) {
            size_t i=0;
            while(i<size && U::read<uint16_t>(value,20+i*2)==label[i])++i;
            if(i==size)return;
        }
        unity.call(set,text,{unity.string_new(label)});
    }
    static unsigned chapterId(P row) {
        return field<unsigned>(row,"<EventQuestChapterId>k__BackingField");
    }
    void select(const Pack *pack=nullptr,P view=nullptr) {
        runner.select(pack,uintptr_t(view));
    }
    void menu() {
        auto root=find("/containers/window_system/event_quest_top/all/left_parts/vertical_tab");
        if(!root){select();return;}
        constexpr auto ns="Dark.View.UserInterface.Outgame";
        static auto vertical=klass("VerticalTab",ns);
        auto tab=component(root,vertical);
        auto presenter=field(field(tab,"_onChange"),"m_target");
        if(!presenter || field(presenter,"_eventQuestVerticalTab")!=tab)return;
        auto rows=field(presenter,"_eventQuestChapterDataList");
        auto array=field(rows,"_items"),buttons=field(tab,"_tabButtons");
        if(!buttons||!array)return;
        unsigned count=std::min({field<unsigned>(rows,"_size"),U::read<unsigned>(array,24),
                                 U::read<unsigned>(buttons,24),1024u});
        for(unsigned i=0;i<count;i++) {
            auto pack=runner.chapter(chapterId(U::read<P>(array,32+sizeof(P)*i)));
            if(!pack)continue;
            auto button=U::read<P>(buttons,32+sizeof(P)*i);
            if(!alive(button))continue;
            static auto entry=klass("EventQuestTabContent",ns);
            auto item=component(object(button),entry);
            for(auto key:{"_activeText","_inActiveText"})
                caption(field(item,key),pack->title.c_str());
        }
        // The selected tab and its contents can change on different frames.
        // Only paint the view that is actually presenting our own chapter.
        auto page=field(presenter,"_eventQuestPresenter");
        auto pack=runner.chapter(chapterId(field(presenter,"_currentViewChapterData")));
        if(!pack || field<unsigned>(page,"_eventQuestChapterId")!=pack->chapter) {
            select();return;
        }
        auto view=field(page,"_view");
        if(!alive(view))return;
        select(pack,view);
        auto &card=runner.card;
        if(card.view==view)card.cover.show();
        static auto slot=klass("EventQuestButton",ns);
        for(auto item:instances(slot)) {
            auto row=field(field(item,"_eventQuestData"),"<Quest>k__BackingField");
            auto entity=field(row,"<EntityQuest>k__BackingField");
            if(field<unsigned>(entity,"<QuestId>k__BackingField")!=pack->quest)continue;
            // The view sizes the text box before the localized name exists.
            auto label=field(item,"_questNameText");
            if(alive(label)) {
                static auto text=klass("TMP_Text","TMPro");
                static auto wrap=unity.method(text,"set_enableWordWrapping",1);
                static auto overflow=unity.method(text,"set_overflowMode",1);
                unity.set(wrap,label,false);
                unity.set(overflow,label,0);
                caption(label,pack->subtitle.c_str());
            }
            auto dialog=find("/containers/dialog_manager/quest_confirmation/content/quest_info/sub_title/"
                             "sub_title_contents/subtutle_text");
            if(dialog) {
                caption(component(dialog,klass("TextMeshProUGUI","TMPro")),pack->subtitle.c_str());
                fromMenu=pack->quest;
            }
        }
    }

    void close() {
        if(running)runner.close();
        eventMap.clear();
        running=failed=started=false;
        fromMenu=last=0;every=0;
    }
    bool refresh(const Path &tools,ReincompResolve api,void(*log)(const char *)) {
        std::error_code ec;
        auto date=std::filesystem::last_write_time(tools/"external-fields.bin",ec);
        if(ec) {close();return false;}
        if(stamp==date && (running||failed))return running;
        // A newly imported story takes effect on the next safe menu frame.
        if(running && (runner.pending.load()||runner.current))return true;
        close();
        stamp=date;
        try {
            runner.enter(tools,tools);
            bridge={api,reinterpret_cast<ReincompResolve>(api("il2cpp_resolve_icall")),log};
            verify(bridge.engine,"Missing field engine bindings");
            running=true;
        } catch(const std::exception &e) {
            log(e.what());failed=true;
        }
        return running;
    }
    void tick(const ReincompSceneInput &input) {
        if(!current) {
            host=&bridge;
            verify(unity.init(host->api,host->log),"Unity API unavailable");
            current=unity.method(klass("Story","Dark.Kernel"),"get_CurrentSceneId");
            verify(current,"Quest progress unavailable");
        }
        unsigned id=unity.value<unsigned>(unity.call(current));
        verify(!unity.failed,"Could not read quest progress");
        auto pack=runner.scene(id);
        if(id!=last) {
            runner.request(0);runner.stop();
            last=id;started=false;every=0;
            if(pack) {
                if(fromMenu==pack->quest && id==pack->scenes.front().id)runner.fresh=pack->quest;
                fromMenu=0;
                select();
            }
        }
        // Unity can tear down the field between callbacks without changing
        // the quest ID. Never animate destroyed transforms. Re-enter only on
        // a new map, using the last checkpoint within the selected scene.
        if(pack && started && !pack->scene(id)->battle && runner.pending.load()==id &&
           !eventMap.live(runner.current?runner.current->world.root:nullptr)) {
            runner.request(0);runner.stop();
            started=false;
        }
        // The native map may show its placeholder title before the first
        // frame, while the event graph or local audio is still loading.
        // The field owns its opening shot from the moment its scene is active.
        if(pack && !pack->scene(id)->battle && !runner.current) {
            visible(find("/containers/other/ev_common_title_ugui(Clone)"),false);
            visible(find("/containers/headupdisplay/auto_novel_button"),false);
        }
        if(pack && !started) {
            // Do not advance during loading. Wait until both the environment
            // and the shared idle event map (or the native battle HUD) exist.
            const auto &spec=*pack->scene(id);
            auto map=find("/containers/eventmap/9999999999999n");
            if(find(spec.stage().c_str())) {
                if(spec.battle) {
                    started=!map && find("/containers/battle_common/turnbattle_hud_canvas");
                } else if(map && map!=eventMap.current()) {
                    static auto fsm=klass("FiniteStateMachine","Adam.Framework.Gameplay.Paradigm");
                    static auto state=unity.method(fsm,"get_CurrentNodeState");
                    auto graph=component(map,fsm);
                    started=graph && unity.call(state,graph) && eventMap.claim(map);
                }
                if(started)runner.request(id);
            }
        } else if(!pack) {
            every-=input.dt;
            if(every<=0) {menu();every=.12f;}
        }
        runner.render(input,true);
    }
    bool render(const ReincompSceneInput &input) {
        if(!running)return false;
        try {
            tick(input);
            return runner.walking.load();
        } catch(const std::exception &e) {
            bridge.log(e.what());close();failed=true;return false;
        }
    }
};
} // namespace reincomp::field
