#pragma once
#include "mod_story_media.h"

namespace reincomp::stories {
// The same receiver and controller that CollectBlackBird.PlayNextNovelText uses.
// No replay, quest data, localization keys or voice clips are replaced.
struct Novel {
    using Resolve=bunker::battle::Resolve;
    using Write=void (*)(Object,Object *,Object);
    Handle control,canvas,player,animator,request;
    Object tap{},stop{},order{},readOrder{};
    int originalOrder=0;
    size_t current=0,state=0,index=0,fading=0;
    bool started=false;
    int lines=0;
    float elapsed=0;

    static Object call(Unity &u,Object o,const char *name,std::initializer_list<Object> args={}) {
        return o ? u.call(u.method(u.object_get_class(o),name,int(args.size())),o,args) : nullptr;
    }
    static Object field(Unity &u,Object o,const char *name) {
        if (!o) return nullptr;
        auto offset=u.offset(u.object_get_class(o),name);
        return offset ? Unity::read<Object>(o,offset) : nullptr;
    }
    static Object create(Unity &u,Object k) {
        auto o=k && !u.failed ? u.object_new(k) : nullptr;
        if (o) u.call(u.method(k,".ctor"),o);
        return o;
    }
    static bool live(Object component) { return Unity::read<Object>(component,16)!=nullptr; }
    bool owns(Unity &u) const {
        return request.id && Unity::read<Object>(control.get(u),current)==request.get(u);
    }
    void clear(View &v) {
        Unity u=v.u;
        u.failed=false;
        if (owns(u) && live(player.get(u))) u.call(stop,control.get(u));
        u.failed=false;
        if (auto layer=canvas.get(u);live(layer) && u.value<int>(u.call(readOrder,layer))==32001)
            u.set(order,layer,originalOrder);
        for (auto p:{&control,&canvas,&player,&animator,&request}) p->reset(u);
        *this={};
    }
    // Blank lines turn the page. A single line break reveals the next
    // sentence at a tap. Wrap long paragraphs at the game's text width.
    static std::vector<string> paginate(const string &text) {
        // Authors supply plain text, including literal angle brackets. Keep
        // those visually readable without passing control tags to the game.
        string source;
        for (size_t i=0;i<text.size();++i) {
            char c=text[i];
            if (c=='<') source+="\xef\xbc\x9c";
            else if (c=='>') source+="\xef\xbc\x9e";
            else if (c!='\r') source+=c;
            else if (i+1==text.size() || text[i+1]!='\n') source+='\n';
        }
        std::vector<string> result;
        string page;
        int lines=0;
        auto flush=[&] {
            if (!page.empty()) result.push_back(std::move(page));
            page.clear(); lines=0;
        };
        for (size_t at=0;at<source.size();) {
            auto end=source.find('\n',at);
            if (end==string::npos) end=source.size();
            if (at==end) flush();
            while (at<end) {
                size_t pos=at,space=at;
                int width=0;
                while (pos<end && width<52) {
                    auto c=static_cast<unsigned char>(source[pos++]);
                    if (c==' ') space=pos;
                    width+=c<128?1:2;
                    while (pos<end && (source[pos]&0xc0)==0x80) ++pos;
                }
                if (pos<end && space>at) pos=space;
                if (!page.empty()) page+='\n';
                page.append(source,at,pos-at);
                if (++lines==5) flush();
                at=pos;
            }
            at=end+1;
        }
        flush();
        if (result.empty()) result.emplace_back();
        return result;
    }

    bool play(View &v,Resolve resolve,const string &page) {
        clear(v);
        // Keep a failed optional binding out of the scene renderer.
        Unity u=v.u;
        auto write=reinterpret_cast<Write>(resolve("il2cpp_gc_wbarrier_set_field"));
        if (!write || !v.inlay.array || page.empty()) return false;
        constexpr auto radio="Dark.View.HeadUpDisplay.RadioMessage", data="Dark.Variable.UserInterface";
        auto param=create(u,u.klass(radio,"NovelRadioMessageInParameter"));
        auto k=u.klass("Dark.View.HeadUpDisplay","HeadUpDisplayRequestReceiver");
        auto all=u.call(v.find,nullptr,{u.type(k)});
        auto hud=Unity::read<int>(all,24)>0 ? Unity::read<Object>(all,32) : nullptr;
        int id=u.value<int>(call(u,param,"get_HeadUpDisplayType"));
        auto receivers=field(u,hud,"_headUpDisplayDictionary");
        auto ctl=field(u,call(u,receivers,"get_Item",{&id}),"_novelRadioMessageController");
        auto view=call(u,ctl,"get_View");
        if (!live(view)) return false;
        auto text=call(u,view,"get_TextPlayer"), anim=call(u,view,"get_Animator");
        auto parent=call(u,u.call(v.componentTr,view),"get_parent");
        auto layer=call(u,parent,"GetComponent",{u.type(v.kCanvas)});
        if (u.failed || !ctl || !live(text) || !live(layer) || !live(anim)) return false;

        auto kind=u.object_get_class(ctl), textKind=u.object_get_class(text);
        current=u.offset(kind,"_currentParameter");
        index=u.offset(kind,"_nextEventMessageParameterIndex");
        state=u.offset(textKind,"_state");
        fading=u.offset(u.object_get_class(anim),"_fadeOutCallbackCoroutine");
        tap=u.method(textKind,"DoTap");
        stop=u.method(kind,"ForceEnd");
        order=u.method(v.kCanvas,"set_sortingOrder",1);
        readOrder=u.method(v.kCanvas,"get_sortingOrder");
        originalOrder=u.value<int>(u.call(readOrder,layer));
        if (u.failed || Unity::read<int>(text,state)!=0) return false;

        // Build the managed parameters through the stock parser. Only we
        // supply tags. Local keys never request a scenario voice clip.
        auto entry=create(u,u.klass(data,"EventMessageParameter"));
        bool novel=true;
        call(u,param,"set_IsNovelRadioMessage",{&novel});
        call(u,param,"set_EventMessageParameter",{entry});
        auto line=u.klass(data,"NovelTextParameter");
        auto parse=u.method(u.klass("Dark.TextFormat","CalculatorNovelTextMessage"),
                            "ApplyNovelTextParameterParseText",3);
        auto key=u.offset(line,"ScenarioKey");
        lines=1+int(std::count(page.begin(),page.end(),'\n'));
        if (u.failed || !entry || lines>5) return false;
        auto array=v.inlay.array(line,lines);
        if (!array) return false;
        size_t from=0;
        for (int i=0;i<lines;++i) {
            auto end=page.find('\n',from);
            auto raw=(i?"\n":"")+page.substr(from,end-from)+":<TAP>";
            auto item=create(u,line);
            if (!item) return false;
            u.call(parse,nullptr,{&i,u.string_new(raw.c_str()),item});
            if (u.failed) return false;
            auto name="local_"+std::to_string(i);
            write(item,reinterpret_cast<Object *>(static_cast<uint8_t *>(item)+key),u.string_new(name.c_str()));
            write(array,reinterpret_cast<Object *>(static_cast<uint8_t *>(array)+32)+i,item);
            from=end+1;
        }
        call(u,param,"set_NovelTextParameters",{array});
        if (u.failed) return false;
        control.reset(u,ctl); player.reset(u,text); animator.reset(u,anim);
        request.reset(u,param); canvas.reset(u,layer);
        u.set(order,layer,32001);
        call(u,ctl,"In",{param});
        if (!u.failed && owns(u)) return true;
        clear(v);
        return false;
    }

    enum class Status { Playing, Finished, Unavailable };
    Status update(View &v,bool advance,float dt) {
        auto &u=v.u;
        auto text=player.get(u), anim=animator.get(u);
        if (!owns(u) || !live(text) || !live(anim)) return Status::Unavailable;
        int phase=Unity::read<int>(text,state);
        if (phase) {
            started=true;
            elapsed=0;
            if (advance) u.call(tap,text);
        } else {
            elapsed+=dt;
            if (started && Unity::read<int>(control.get(u),index)>=lines &&
                !Unity::read<Object>(anim,fading)) return Status::Finished;
            if (elapsed>4.f) return Status::Unavailable;
        }
        return Status::Playing;
    }
};
} // namespace reincomp::stories
