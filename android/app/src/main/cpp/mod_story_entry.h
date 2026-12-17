#pragma once
#include "mod_story_input.h"
#include "mod_story_card.h"

namespace reincomp::stories {
// Keep chapter entries in their owner's canvas. They inherit its clipping,
// animations and sorting, and disappear when the corresponding screen closes.
struct StoryEntry {
    struct Rect { float x,y,w,h; };
    using Point=bunker::battle::Point;
    using Vec3=bunker::battle::Vec3;
    View ui{};
    Handle button,owner;
    std::array<Handle,2> extraButtons{};
    int menuCount=0,selectedSlot=-1;
    Handle &slot(int index) { return index?extraButtons.at(index-1):button; }
    bool intact() {
        for (int i=0;i<menuCount;++i) if (!alive(slot(i).get(ui.u))) return false;
        return true;
    }
    bool subquests=false,pressed=false;
    Point origin{};
    float checkAfter=0;
    std::filesystem::file_time_type revision{};

    Object call(Object obj,const char *name,std::initializer_list<Object> args={}) {
        auto &u=ui.u;
        return obj?u.call(u.method(u.object_get_class(obj),name,int(args.size())),obj,args):nullptr;
    }
    Object field(Object obj,const char *name) {
        auto &u=ui.u;
        return obj?Unity::read<Object>(obj,u.offset(u.object_get_class(obj),name)):nullptr;
    }
    Object find(const char *ns,const char *name) {
        auto &u=ui.u;
        auto items=u.call(ui.find,nullptr,{u.type(u.klass(ns,name))});
        return Unity::read<uintptr_t>(items,24)?Unity::read<Object>(items,32):nullptr;
    }
    static bool alive(Object obj) { return Unity::read<Object>(obj,16)!=nullptr; }
    void clear() {
        auto &u=ui.u;
        bool failed=u.failed;
        u.failed=false;
        for (int i=0;i<3;++i) {
            auto &link=slot(i);
            if (auto obj=link.get(u);alive(obj)) {
                u.set(ui.active,obj,false);
                u.call(ui.destroy,nullptr,{obj});
            }
            link.reset(u);
        }
        menuCount=0;
        selectedSlot=-1;
        card.reset(ui);
        owner.reset(u);
        u.failed|=failed;
        pressed=false;
        request={}; authored.clear(); selectedChapter=confirming=0; hasExtra=false;
    }
    // Clone the display object only. Non-serialized delegates and the quest
    // presenter's list of IDs remain untouched.
    Object copy(Object source,Object parent,int index=0) {
        auto &u=ui.u;
        if (!source || !parent) return nullptr;
        bool keep=false;
        auto method=u.method(u.klass("UnityEngine","Object"),"Internal_CloneSingleWithParent",3);
        auto obj=u.call(method,nullptr,{call(source,"get_gameObject"),parent,&keep});
        if (!obj) return nullptr;
        slot(index).reset(u,obj);
        const char *names[]={"local_story","local_story_2","local_story_3"};
        call(obj,"set_name",{u.string_new(names[index])});
        return u.call(ui.transform,obj);
    }
    void caption(Object text,const string &title) {
        if (!text) return;
        auto &u=ui.u;
        bool off=false,on=true;
        auto size=u.value<float>(call(text,"get_fontSize"));
        call(text,"set_richText",{&off});
        call(text,"set_fontSizeMax",{&size});
        float minimum=.7f*size;
        call(text,"set_fontSizeMin",{&minimum});
        call(text,"set_enableAutoSizing",{&on});
        call(text,"set_text",{u.string_new(title.c_str())});
    }
    bool addMenu(Object screen,const string &title,int index) {
        auto &u=ui.u;
        auto above=u.call(ui.componentTr,field(screen,"_allDownloadButton"));
        auto last=u.call(ui.componentTr,field(screen,"_variousInformationButton"));
        if (!above || !last) return false;
        auto tr=copy(last,call(last,"get_parent"),index);
        if (!tr) return false;
        auto a=u.value<Point>(call(above,"get_anchoredPosition"));
        auto b=u.value<Point>(call(last,"get_anchoredPosition"));
        u.set(ui.position,tr,Point{b.x,b.y+(b.y-a.y)});
        bool inactive=true;
        auto text=call(tr,"GetComponentInChildren",{u.type(ui.tmp),&inactive});
        if (!text) return false;
        caption(text,title);
        return !u.failed;
    }
    bool addSubquest(Object presenter,const string &title) {
        auto &u=ui.u;
        auto tab=field(presenter,"_eventQuestVerticalTab");
        if (!tab || !Unity::read<bool>(tab,u.offset(u.object_get_class(tab),"_isEndSetup"))) return false;
        auto list=field(tab,"_content");
        int count=u.value<int>(call(list,"get_childCount"));
        if (!count) return false;
        int index=count>1?1:0;
        auto source=call(list,"GetChild",{&index});
        auto row=call(source,"GetComponent",{u.type(u.klass("Dark.View.UserInterface.Outgame","EventQuestTabContent"))});
        if (!row) return false;
        // Keep the native row height, inactive artwork and font without the
        // event animator. Its entrance and badges require a server quest ID.
        auto group=field(call(row,"get_DarkTabButton"),"_inactiveCanvasGroup");
        auto original=field(row,"_inActiveText");
        auto bounds=u.value<Rect>(call(source,"get_rect"));
        if (!original || bounds.w<=0 || bounds.h<=0) return false;
        bool inactive=true;
        auto art=call(group,"GetComponentInChildren",{u.type(ui.kImage),&inactive});
        auto sprite=call(art,"get_sprite");
        auto tr=copy(source,list);
        if (!tr) return false;
        int first=0;
        auto contents=call(tr,"GetChild",{&first});
        u.set(ui.active,call(contents,"get_gameObject"),false);
        ui.scale=1;
        float w=bounds.w,h=bounds.h;
        Colour bg{.45f,.42f,.41f,1};
        if (sprite) bg=u.value<Colour>(call(art,"get_color"));
        // The list draws a pale inset rule around each inactive tab. Keep
        // the left edge flush and use the tab's own angled cap at the right.
        auto kind=u.value<int>(call(art,"get_type"));
        auto layer=[&](float inset,Colour colour) {
            auto piece=ui.piece(tr,-inset/2,0,w-inset,h-inset*2,colour);
            if (sprite) {
                call(piece.graphic,"set_sprite",{sprite});
                call(piece.graphic,"set_type",{&kind});
            }
            return piece;
        };
        auto frame=layer(0,bg);
        layer(h*.035f,{.76f,.74f,.69f,1});
        layer(h*.072f,bg);
        u.set(ui.raycast,frame.graphic,true);
        ui.v.face=u.call(ui.readFace,original);
        ui.v.gameFont=true;
        auto size=u.value<float>(call(original,"get_fontSize"));
        auto text=ui.piece(tr,-.025f*w,0,w*.86f,h*.73f,{.91f,.89f,.82f,1},"",int(size+.5f));
        u.set(ui.tmpAlign,text.graphic,0x201);
        caption(text.graphic,title);
        call(tr,"SetSiblingIndex",{&first});
        return !u.failed;
    }
    // A data pack can request a particular Subquest confirmation. Drive
    // the game's visible chapter and quest controls, never the confirmation,
    // battle, result buttons or server. Discard requests on screen changes.
    struct Authored { NativeBattle battle; string title; int target; };
    NativeBattle request;
    std::vector<Authored> authored;
    ChapterCard card;
    int attempts=0,selectedChapter=0,confirming=0;
    bool switched=false,hasExtra=false;
    void queue(const NativeBattle &battle) {
        if (!subquests || !owner.id) return;
        request=battle;
        attempts=14;
        switched=false;
        checkAfter=.05f;
    }
    int number(Object obj,const char *name) {
        auto &u=ui.u;
        if (!obj) return 0;
        auto key=u.class_get_field_from_name(u.object_get_class(obj),name);
        return key?Unity::read<int>(obj,u.field_get_offset(key)):0;
    }
    int chapterId(Object obj) { return number(obj,"<EventQuestChapterId>k__BackingField"); }
    bool tap(Object obj) {
        auto &u=ui.u;
        auto dark=u.klass("Dark.View.UserInterface.Parts","DarkButton");
        bool inactive=false;
        auto target=call(obj,"GetComponentInChildren",{u.type(dark),&inactive});
        if (!alive(target) || !u.value<bool>(call(call(target,"get_gameObject"),"get_activeInHierarchy"))) return false;
        bool restore=target==card.control.get(u);
        if (restore) u.set(card.enabled,target,true);
        Point point{};
        u.call(u.method(dark,"OnTap",1),target,{&point});
        if (restore && alive(target)) u.set(card.enabled,target,false);
        return !u.failed;
    }
    void confirmTitle(const string &title) {
        auto &u=ui.u;
        auto path="/containers/dialog_manager/quest_confirmation/content/quest_info/sub_title/sub_title_contents/subtutle_text";
        auto dialog=u.call(u.method(ui.kObject,"Find",1),nullptr,{u.string_new(path)});
        if (dialog) caption(call(dialog,"GetComponent",{u.type(ui.tmp)}),title);
    }
    void encounters(const Path &dir,Object presenter) {
        if (!request.quest && authored.empty()) return;
        auto &u=ui.u;
        if (request.quest && --attempts<=0) {
            if (u.report) u.report("External stories: native encounter is unavailable on this page");
            request={};
        }
        auto tab=field(presenter,"_eventQuestVerticalTab");
        if (!tab || !Unity::read<bool>(tab,u.offset(u.object_get_class(tab),"_isEndSetup"))) return;
        auto rows=field(presenter,"_eventQuestChapterDataList");
        auto entries=field(rows,"_items"),buttons=field(tab,"_tabButtons");
        if (!entries || !buttons) return;
        int count=std::min({number(rows,"_size"),Unity::read<int>(entries,24),Unity::read<int>(buttons,24),1024});
        int visible=chapterId(field(presenter,"_currentViewChapterData"));
        if (card.chapter!=visible) { card.reset(ui); confirming=0; }
        constexpr auto ns="Dark.View.UserInterface.Outgame";
        int primary=0;
        for (int i=0;i<count;++i) {
            int id=chapterId(Unity::read<Object>(entries,32+i*sizeof(Object)));
            auto widget=Unity::read<Object>(buttons,32+i*sizeof(Object));
            if (!alive(widget)) continue;
            for (auto &slot:authored) if (slot.battle.chapter==id) {
                auto row=call(widget,"GetComponent",{u.type(u.klass(ns,"EventQuestTabContent"))});
                if (row) {
                    caption(field(row,"_activeText"),slot.title);
                    caption(field(row,"_inActiveText"),slot.title);
                }
                if (visible==id) primary=slot.battle.quest;
                break;
            }
            if (!switched && request.quest && request.chapter==id && id!=visible) {
                switched=tap(widget);
                if (switched) return;
            }
        }
        if (!primary && (!request.quest || visible!=request.chapter)) return;
        auto page=field(presenter,"_eventQuestPresenter");
        if (number(page,"_eventQuestChapterId")!=visible) return;
        auto quests=u.call(ui.find,nullptr,{u.type(u.klass(ns,"EventQuestButton"))});
        std::vector<Object> extra;
        Object pending=nullptr;
        for (int i=0;i<std::min(1024,Unity::read<int>(quests,24));++i) {
            auto item=Unity::read<Object>(quests,32+i*sizeof(Object));
            auto row=field(field(item,"_eventQuestData"),"<Quest>k__BackingField");
            auto entity=field(row,"<EntityQuest>k__BackingField");
            int id=number(entity,"<QuestId>k__BackingField");
            for (auto &slot:authored) if (slot.battle.chapter==visible && slot.battle.quest==id) {
                if (id==primary) {
                    caption(field(item,"_questNameText"),slot.title);
                    card.bind(*this,dir,field(page,"_view"),item,visible,slot.target);
                } else extra.push_back(item);
                // A controller or an accessibility activation can reach the
                // native list directly. Only a queued action can select one
                // of the hidden secondary fights.
                if (id==(confirming?confirming:primary)) confirmTitle(slot.battle.title);
                break;
            }
            if (id && request.quest==id && request.chapter==visible) pending=item;
        }
        for (auto item:extra) card.conceal(*this,item);
        if (pending && tap(pending)) {
            confirming=request.quest;
            request={};
        }
    }
    void refresh(const Path &dir,const Input &keys,bunker::battle::Resolve resolve,bunker::battle::Log log) {
        checkAfter-=std::clamp(keys.dt,.001f,.1f);
        if (checkAfter>0) return;
        checkAfter=request.quest?.1f:.25f;
        std::error_code ec;
        auto file=dir/"external-scenes.bin";
        auto updated=std::filesystem::last_write_time(file,ec);
        if (dir.empty() || ec) { clear(); return; }
        if (!ui.init(resolve,log)) return;
        auto &u=ui.u;
        auto screen=find("Dark.View.UserInterface.Outgame.Quest","EventQuestTopScreenPresenter");
        bool quest=screen!=nullptr;
        if (!quest) screen=find("Dark.View.UserInterface.OutGame","MenuTopScreenView");
        if (screen && screen==owner.get(u) && intact() && revision==updated) {
            if (quest) {
                try { encounters(dir,screen); }
                catch (const std::exception &e) { log(e.what()); card.reset(ui); }
                u.failed=false;
            }
            return;
        }
        clear();
        if (!screen) return;
        auto data=bytes(file,16*1024*1024);
        if (data.empty()) return;
        Book book;
        try { book=Reader{data}.decode(); }
        catch (const std::exception &) { return; }
        if (quest) for (auto &m:book.menu) {
            int id=book.chapter(m);
            if (!id) continue;
            auto &campaign=book.campaigns.at(book.scenes[m.target].campaign);
            for (auto &a:campaign.actions) if (!a.battle.title.empty() && a.battle.chapter==id) {
                authored.push_back({a.battle,m.label,m.target});
            }
        }
        hasExtra=book.filter(quest);
        if (hasExtra) {
            menuCount=quest?1:std::min(3,int(book.menu.size()));
            for (int i=0;i<menuCount;++i) {
                string title=quest && book.menu.size()>1?"Side Stories":
                             i==2 && book.menu.size()>3?"More":"";
                if (title.empty()) title=book.menu[i].label;
                if (!(quest?addSubquest(screen,title):addMenu(screen,title,i))) {
                    clear();
                    return;
                }
            }
        }
        owner.reset(u,screen);
        revision=updated;
        subquests=quest;
        if (!authored.empty()) checkAfter=0;
    }

    // Ask the actual EventSystem for the frontmost hit. Dialogs and scrolled
    // or disabled entries must never open a story underneath another control.
    bool hit(const Input &keys,Handle &handle) {
        auto &u=ui.u;
        auto obj=handle.get(u);
        if (!alive(obj) || !u.value<bool>(call(obj,"get_activeInHierarchy"))) return false;
        auto tr=u.call(ui.transform,obj);
        Point at{keys.x,keys.y};
        if (keys.openEntry) {
            auto caster=call(tr,"GetComponentInParent",{u.type(u.klass("UnityEngine.UI","GraphicRaycaster"))});
            if (!caster) return false;
            auto r=u.value<Rect>(call(tr,"get_rect"));
            Vec3 mid{r.x+r.w*.5f,r.y+r.h*.5f,0};
            auto world=u.value<Vec3>(call(tr,"TransformPoint",{&mid}));
            auto utility=u.klass("UnityEngine","RectTransformUtility");
            at=u.value<Point>(u.call(u.method(utility,"WorldToScreenPoint",2),nullptr,{call(caster,"get_eventCamera"),&world}));
        }
        constexpr auto events="UnityEngine.EventSystems";
        auto system=u.call(u.method(u.klass(events,"EventSystem"),"get_current"));
        auto cache=field(call(system,"get_currentInputModule"),"m_RaycastResultCache");
        if (!cache) return false;
        auto pointer=u.object_new(u.klass(events,"PointerEventData"));
        auto results=u.object_new(u.object_get_class(cache));
        if (!pointer || !results) return false;
        call(pointer,".ctor",{system});
        call(results,".ctor");
        call(pointer,"set_position",{&at});
        call(system,"RaycastAll",{pointer,results});
        if (!u.value<int>(call(results,"get_Count"))) return false;
        int first=0;
        auto top=u.value<Object>(call(results,"get_Item",{&first}));
        return top && u.value<bool>(call(u.call(ui.transform,top),"IsChildOf",{tr}));
    }
    bool selected(const Input &keys) {
        if (keys.inactive) { pressed=false; return false; }
        if (!button.id && !card.hit.id) return false;
        if (keys.click || keys.openEntry) {
            selectedChapter=card.hit.id && hit(keys,card.hit)?card.chapter:0;
            selectedSlot=-1;
            if (!selectedChapter) for (int i=0;i<menuCount;++i) if (hit(keys,slot(i))) {
                selectedSlot=i;
                break;
            }
            bool tapped=selectedChapter || selectedSlot>=0;
            // The controller shortcut opens the picker when several native
            // buttons share a row. Pointer presses open their own entry.
            if (keys.openEntry) { selectedSlot=-1; return tapped; }
            pressed=tapped;
            origin={keys.x,keys.y};
        }
        if (!pressed) return false;
        float slop=std::max(5.f,keys.height*.015f);
        if (std::abs(keys.x-origin.x)>slop || std::abs(keys.y-origin.y)>slop) pressed=false;
        if (!keys.release || !pressed) return false;
        pressed=false;
        return selectedChapter?(selectedChapter==card.chapter && hit(keys,card.hit)):
               selectedSlot>=0 && selectedSlot<menuCount && hit(keys,slot(selectedSlot));
    }
};
} // namespace reincomp::stories
