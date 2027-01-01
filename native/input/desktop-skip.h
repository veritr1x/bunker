// The game-side helpers of the native controller (desktop-move.h, desktop-focus.h). Every player compiles
// them: Windows here, the others through pad-native-game.h, which gives them the IL2CPP calls.
#ifndef PAD_EXPORT
#define PAD_EXPORT extern "C" __declspec(dllexport)
#endif
#if defined(_WIN32) && !defined(PAD_RESOLVER_BUILD)  // the Windows player's shortcuts (press below, screen-route.h)
static P findScreenComponent(const char *ns,const char *name,P &type){
    size_t count=0;
    auto assemblies=static_cast<P *>(il2cpp_domain_get_assemblies(il2cpp_domain_get(),&count));
    static auto find=reinterpret_cast<P(*)(P)>(registry.at("UnityEngine.Object::FindObjectsOfType"));
    for(size_t i=0;i<count;++i){
        type=il2cpp_class_from_name(il2cpp_assembly_get_image(assemblies[i]),ns,name);
        if(!type)continue;
        P items=find(il2cpp_type_get_object(il2cpp_class_get_type(type)));
        if(!items || !invoke("il2cpp_array_length",items))return nullptr;
        P first;
        std::memcpy(&first,static_cast<const char *>(items)+il2cpp_array_object_header_size(),sizeof(first));
        return first;
    }
    return nullptr;
}
#endif
static P screenObjectField(P object,const char *name){
    if(!object)return nullptr;
    auto type=reinterpret_cast<P>(invoke("il2cpp_object_get_class",object));
    auto field=il2cpp_class_get_field_from_name(type,name);
    P value=nullptr;
    if(field)invoke("il2cpp_field_get_value",object,field,&value);
    return value;
}
// Resolve the current scene's own HUD control when a shortcut is pressed.
// Raycast at its centre so a modal, a disabled canvas, or a different scene
// cannot turn the shortcut into a click on an underlying button.
namespace desktop_skip {
static P type(const char *ns,const char *name){
    size_t count=0;
    auto assemblies=static_cast<P *>(il2cpp_domain_get_assemblies(il2cpp_domain_get(),&count));
    for(size_t i=0;i<count;++i)
        if(auto cls=il2cpp_class_from_name(il2cpp_assembly_get_image(assemblies[i]),ns,name))return cls;
    return nullptr;
}
static P classOf(P object){
    return object?reinterpret_cast<P>(invoke("il2cpp_object_get_class",object)):nullptr;
}
// Void methods return null on success too. Report dispatch separately.
static bool call(P cls,P instance,const char *name,std::initializer_list<P> args,P *out=nullptr){
    auto method=cls?il2cpp_class_get_method_from_name(cls,name,int(args.size())):nullptr;
    if(!method)return false;
    P error=nullptr;
    P result=reinterpret_cast<P>(invoke("il2cpp_runtime_invoke",method,instance,args.begin(),&error));
    if(out)*out=result;
    return !error;
}
static P get(P object,const char *name,std::initializer_list<P> args={}){
    P value=nullptr;
    return call(classOf(object),object,name,args,&value)?value:nullptr;
}
template<class T> static bool value(P box,T &out){
    if(!box)return false;
    std::memcpy(&out,reinterpret_cast<P>(invoke("il2cpp_object_unbox",box)),sizeof(out));
    return true;
}
struct HitTest {
    P system{},pointer{},results{},lastHit{};
    int casts=0;      // raycasts made since init()
    // The frontmost object at each point already cast since init(). Lists stack many cells at one point
    // (pooled or hidden rows); one raycast answers them all.
    std::vector<std::pair<uint64_t,P>> fronts;
    bool init(){
        static P systemType=type("UnityEngine.EventSystems","EventSystem");
        static P pointerType=type("UnityEngine.EventSystems","PointerEventData");
        fronts.clear();
        casts=0;
        if(!call(systemType,nullptr,"get_current",{},&system) || !system || !pointerType)return false;
        auto cache=screenObjectField(get(system,"get_currentInputModule"),"m_RaycastResultCache");
        if(!cache)return false;
        pointer=reinterpret_cast<P>(invoke("il2cpp_object_new",pointerType));
        results=reinterpret_cast<P>(invoke("il2cpp_object_new",classOf(cache)));
        return pointer && results && call(pointerType,pointer,".ctor",{system}) &&
               call(classOf(results),results,".ctor",{});
    }
    // Where a live control stands: its centre in Unity pixels from the bottom left. False when that is off the screen.
    static bool place(P control,float (&position)[2],int width,int height){
        bool active=false;
        if(!value(get(control,"get_isActiveAndEnabled"),active) || !active)return false;
        P transform=get(control,"get_transform");
        float rect[4],world[3];
        if(!value(get(transform,"get_rect"),rect))return false;
        float centre[]={rect[0]+rect[2]*.5f,rect[1]+rect[3]*.5f,0.f};
        if(!value(get(transform,"TransformPoint",{centre}),world))return false;
        static P casterClass=type("UnityEngine.UI","GraphicRaycaster");
        static P casterType=casterClass?il2cpp_type_get_object(il2cpp_class_get_type(casterClass)):nullptr;
        P caster=casterType?get(control,"GetComponentInParent",{casterType}):nullptr;
        if(!caster)return false;
        P camera=get(caster,"get_eventCamera"),box=nullptr;
        static P utility=type("UnityEngine","RectTransformUtility");
        if(!call(utility,nullptr,"WorldToScreenPoint",{camera,world},&box) || !value(box,position))return false;
        return position[0]>=0 && position[0]<width && position[1]>=0 && position[1]<height;
    }
    bool hits(P control,float (&position)[2],int width,int height){
        lastHit=nullptr;
        if(!place(control,position,width,height))return false;
#if defined(_WIN32) && !defined(PAD_RESOLVER_BUILD)
        using bunker::windows::BunkerView;
        if(BunkerView::HasControllerArea()){
            auto window=player_window::attached.load();
            RECT bounds{};
            if(!GetClientRect(window,&bounds))return false;
            auto x=long(position[0]*bounds.right/width);
            auto y=bounds.bottom-1-long(position[1]*bounds.bottom/height);
            uint32_t dashboard=0;
            if(BunkerView::ControllerTarget(window,x,y,&dashboard) || dashboard)return false;
        }
#endif
        const uint64_t at=uint64_t(uint32_t(std::lround(position[0])))<<32|uint32_t(std::lround(position[1]));
        P hit=nullptr;
        bool known=false;
        for(auto &front:fronts)if(front.first==at){hit=front.second;known=true;break;}
        if(!known){
            ++casts;
            int count=0,index=0;
            if(!call(classOf(pointer),pointer,"set_position",{position}) ||
               !call(classOf(system),system,"RaycastAll",{pointer,results}))return false;
            // RaycastResult starts with m_GameObject in the pinned Unity player.
            if(!value(get(results,"get_Count"),count) || !count || !value(get(results,"get_Item",{&index}),hit))hit=nullptr;
            fronts.push_back({at,hit});
        }
        if(!hit)return false;
        lastHit=hit;
        P transform=get(control,"get_transform"),hitTransform=get(hit,"get_transform");
        bool descendant=false;
        return hitTransform && value(get(hitTransform,"IsChildOf",{transform}),descendant) && descendant;
    }
};
// Dialogs open in the game's dialog managers (as Bunker's confirm finds them).
static int openDialogs(){
    int open=0;
    for(const char *name:{"CommonDialogManager","DialogManager"}){
        P manager=nullptr,managerClass=type("Dark.View.UserInterface.Dialog",name);
        if(!managerClass || !call(managerClass,nullptr,"get_Instance",{},&manager) || !manager)continue;
        auto listField=il2cpp_class_get_field_from_name(classOf(manager),"_dialogs");
        P list=nullptr;
        if(listField)invoke("il2cpp_field_get_value",manager,listField,&list);
        auto sizeField=list?il2cpp_class_get_field_from_name(classOf(list),"_size"):nullptr;
        int size=0;
        if(sizeField)invoke("il2cpp_field_get_value",list,sizeField,&size);
        open+=size;
    }
    return open;
}
#if defined(_WIN32) && !defined(PAD_RESOLVER_BUILD)
enum class Action { Skip, AutoRun };
static void press(Action action,int width,int height){
    struct Binding {const char *ns,*owner,*field;};
    static constexpr Binding skipButtons[]={
        {"Dark.View.MoviePlay","MoviePlayer","_closeButtonForCage"},
        {"Dark.View.MoviePlay","MoviePlayer","_closeButton"},
        {"Dark.View.HeadUpDisplay.Menu","ReplaySkipButtonAction","_skipButton"},
        {"Dark.View.HeadUpDisplay.MomPromotion","MomPromotionContentPlayer","_skipButton"},
        {"Dark.View.HeadUpDisplay.LoginBonus","LoginBonusPresenter","_skipButton"},
        {"Dark.View.HeadUpDisplay.Omikuji","OmikujiAction","_skipButton"},
        {"Dark.View.UserInterface","GachaProductionScreenView","_skipButton"},
        {"Dark.View.HeadUpDisplay.StorySkip","StorySkipAction","_storySkipToggle"},
        {"Dark.View.HeadUpDisplay.StorySkip","StorySkipAction","_battleSkipToggle"},
        // A movie with hidden transport controls first takes a tap to reveal them.
        {"Dark.View.MoviePlay","MoviePlayer","_tapScreenButton"},
        {"Dark.View.Movie","PreTitleMovie","tapScreenButton"},
        {"Dark.View.Title","SplashScreen","_splashNoteTap"},
        {"Dark.View.Title","SplashScreen","_splashTap"},
        {"Dark.View.Title","SplashScreen","_splashSoundTextTap"}
    };
    static constexpr Binding autoRunButtons[]={
        {"Dark.View.HeadUpDisplay.Menu","AutoRunButtonAction","_autoRunButton"}
    };
    const bool skipping=action==Action::Skip;
    const char *actionName=skipping?"skip":"auto-run";
    const Binding *buttons=skipping?skipButtons:autoRunButtons;
    const size_t count=skipping?std::size(skipButtons):std::size(autoRunButtons);
    const char *selected="none";
    HitTest hit;
    bool ready=hit.init();
    auto trace=std::getenv("REINCOMP_TRACE_DESKTOP_INPUT")?std::fopen("desktop-input.log","a"):nullptr;
    if(trace)std::fprintf(trace,"%s raycaster ready=%d\n",actionName,ready);
    if(ready)for(size_t i=0;i<count;++i){
        const auto &b=buttons[i];
        P cls=nullptr,owner=findScreenComponent(b.ns,b.owner,cls);
        P button=screenObjectField(owner,b.field);
        float position[2]{};
        if(!button)continue;
        bool matches=hit.hits(button,position,width,height);
        if(trace){
            auto name=reinterpret_cast<P(*)(P)>(registry.at("UnityEngine.Object::GetName"));
            std::fprintf(trace,"%s candidate=%s.%s at=%.0f,%.0f hit=%ls matches=%d\n",
                actionName,b.owner,b.field,position[0],position[1],hit.lastHit?playerString(name(hit.lastHit)).c_str():L"(none)",matches);
        }
        if(!matches)continue;
        const char *kind=il2cpp_class_get_name(classOf(button));
        bool enabled=false,pressed=false;
        if(!std::strcmp(kind,"DarkToggle")){
            if(value(get(button,"IsInteractable"),enabled) && enabled)
                pressed=call(classOf(button),button,"OnPointerClick",{hit.pointer});
        }else if(!std::strcmp(b.owner,"SplashScreen")){
            pressed=call(cls,owner,"OnTap",{position});
        }else if(value(get(button,"get_IsEnable"),enabled) && enabled){
            pressed=call(classOf(button),button,"OnTap",{position});
        }
        if(pressed){selected=b.field;break;}
    }
    // A story scene's SKIP (RecollectionMenuAction, top right) fades out a few seconds after the last
    // touch, and a tap in its corner (a double tap during a cut-in) first only brings it back. Y asks for
    // the skip dialog itself, as the button's own handler does, whenever a tap could bring it back: its
    // HUD layer is in (_masterEnabled, set by In/Out) and the game has not hidden skipping
    // (KernelGameplay.InvisibleSkipButton). _isEnabled only says whether it is showing right now.
    // Not over a dialog, such as the skip question itself.
    if(skipping && ready && !std::strcmp(selected,"none") && !openDialogs()){
        static P cls=type("Dark.View.HeadUpDisplay.Mission","RecollectionMenuAction");
        static auto find=reinterpret_cast<P(*)(P)>(registry.at("UnityEngine.Object::FindObjectsOfType"));
        P items=cls?find(il2cpp_type_get_object(il2cpp_class_get_type(cls))):nullptr;
        const size_t total=items?size_t(invoke("il2cpp_array_length",items)):0;
        static P kernel=type("Dark","KernelGameplay");
        P box=nullptr;
        bool hidden=false;
        if(kernel && call(kernel,nullptr,"get_InvisibleSkipButton",{},&box))value(box,hidden);
        for(size_t i=0;i<total && !hidden;++i){
            P menu;
            std::memcpy(&menu,static_cast<const char *>(items)+il2cpp_array_object_header_size()+i*sizeof(P),sizeof(menu));
            auto flag=[&](const char *name){
                bool on=false;
                if(auto field=il2cpp_class_get_field_from_name(cls,name))invoke("il2cpp_field_get_value",menu,field,&on);
                return on;
            };
            const bool showing=flag("_isEnabled"),master=flag("_masterEnabled");
            if(trace)std::fprintf(trace,"skip candidate=RecollectionMenuAction[%zu] layer=%d showing=%d\n",i,master,showing);
            if(master && call(cls,menu,"OnTapMenuButton",{})){
                selected="RecollectionMenuAction.OnTapMenuButton";
                break;
            }
        }
        if(trace && hidden)std::fprintf(trace,"skip candidate=RecollectionMenuAction hidden by the game\n");
    }
    if(trace){
        std::fprintf(trace,"%s control=%s\n",actionName,selected);
        std::fclose(trace);
    }
}
#endif
}
