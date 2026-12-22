// Plays the field as another character in place, the way story maps hand the
// player role to an actor placed in the map: the game's own actor factory
// creates that character's actor, and ActorUtility.ReplaceCurrentUserActor
// makes it the player. A guest names a costume id or an ActorId from the
// master data, never a name, path or object. Every step is polled on Unity's thread, and the
// factory is given no callbacks.
#pragma once
#include "game_unity.h"
#include <cstdio>

namespace reincomp::game {
struct ActorSwap {
    // Swapped-in actors get object ids above every ActorObjectId the master
    // data uses (those stay below 100000), one per ActorId, so a character is
    // found again in the factory instead of being created twice.
    static constexpr int objectBase=600000000, firstActor=1000000, lastActor=1999999;
    // Seconds. The game's first ReplaceCurrentUserActor often fails while it
    // still sets the new actor up, so a take is retried until the deadline.
    static constexpr double deadline=10, retry=.3, fitting=3, settling=20;
    enum class Phase { Idle, Loading, Taking, Fitting, Settling };

    U *u=nullptr;
    void (*log)(const char *)=nullptr;
    P master=nullptr,costumes=nullptr,findCostume=nullptr,actorOf=nullptr;
    P factory=nullptr,keyOf=nullptr,assetName=nullptr,create=nullptr,tryGet=nullptr,fit=nullptr;
    P replace=nullptr,objectId=nullptr,makeId=nullptr,idValue=nullptr;
    P state=nullptr,user=nullptr,userId=nullptr,party=nullptr,navi=nullptr,naviController=nullptr;
    P addActor=nullptr,partyCount=nullptr,partyAt=nullptr;
    P controllerType=nullptr,getPosition=nullptr,setPosition=nullptr,getDirection=nullptr,turn=nullptr;
    P ignore=nullptr,accessor=nullptr,collider=nullptr,movement=nullptr,play=nullptr,componentId=nullptr;
    P setOffset=nullptr;
    size_t offset=0,strategies=0;
    // Strategies that follow an actor, and the method that names their target.
    std::vector<std::pair<P,P>> followers;
    bool ready=false;

    // The latest request, as the guest sees it.
    uint32_t costume=0;
    SwapState result=SwapState::Idle;
    Phase phase=Phase::Idle;
    int actorId=0,object=0;
    unsigned scene=0,madeScene=0;
    double started=0,tried=-1;
    P key=nullptr,made=nullptr,source=nullptr;
    field::World pins;
    // Object ids this host asked the factory for in the current scene.
    std::vector<int> mine;
    int original=0;

    void say(const char *what,long a=0,long b=0) {
        if(!log)return;
        char line[192];
        std::snprintf(line,sizeof line,"Game hook swap: %s (%ld, %ld)",what,a,b);
        log(line);
    }
    // Swap calls never mark the shared bindings failed: an exception is an
    // expected answer here, for example while the game sets a new actor up.
    P call(P m,P self=nullptr,std::initializer_list<P> args={}) {
        if(!m)return nullptr;
        P ex=nullptr;
        P r=u->runtime_invoke(m,self,args.size()?const_cast<P*>(args.begin()):nullptr,&ex);
        return ex?nullptr:r;
    }
    bool yes(P box){return box && u->value<bool>(box);}
    int number(P box){return box?u->value<int>(box):0;}

    bool bind(U &unity,const ReincompSceneHost &h) {
        u=&unity;log=h.log;
        auto k=[&](const char *ns,const char *name)->P{
            P c=nullptr;size_t n=0;
            auto all=u->domain_get_assemblies(u->domain_get(),&n);
            for(size_t i=0;i<n && !c;++i)c=u->class_from_name(u->assembly_get_image(all[i]),ns,name);
            return c;
        };
        auto m=[&](P c,const char *name,int args=0)->P{return c?u->class_get_method_from_name(c,name,args):nullptr;};
        auto f=[&](P c,const char *name)->size_t{
            P field=c?u->class_get_field_from_name(c,name):nullptr;
            return field?u->field_get_offset(field):0;
        };
        auto db=k("Dark","DatabaseDefine"),table=k("Dark.Tables","EntityMCostumeTable");
        master=m(db,"get_Master");
        costumes=m(k("Dark","DarkMasterMemoryDatabase"),"get_EntityMCostumeTable");
        findCostume=m(table,"TryFindByCostumeId",2);actorOf=m(k("Dark","EntityMCostume"),"get_ActorId");
        auto fa=k("Dark","FactoryActor");
        factory=m(fa,"get_Instance");keyOf=m(fa,"GenerateKeyForEventObject",1);
        assetName=m(fa,"GetAssetName",1);create=m(fa,"CreateAsset",4);tryGet=m(fa,"TryGetAsset",2);
        fit=m(fa,"CheckAnimatorController",4);
        replace=m(k("Dark.Calculator.EventObject","ActorUtility"),"ReplaceCurrentUserActor",1);
        objectId=k("Dark.Variable","ActorObjectId");makeId=m(objectId,".ctor",1);idValue=m(objectId,"GetValue");
        auto sa=k("Dark.Variable","StateActor"),ap=k("Dark.Component.EventMap","ActorParty");
        state=m(k("Dark","KernelState"),"get_StateActor");
        user=m(sa,"get_CurrentUserActor");userId=m(sa,"get_CurrentActorObjectId");party=m(sa,"get_Party");
        navi=m(sa,"get_NaviFollowingAgent");naviController=m(sa,"get_NaviActorController");
        addActor=m(ap,"AddActor",1);partyCount=m(ap,"get_ActorCount");partyAt=m(ap,"GetActorControllerWithIndex",1);
        controllerType=k("Dark.Animation.Actor","ActorController");
        getPosition=m(controllerType,"get_Position");setPosition=m(controllerType,"set_Position",1);
        getDirection=m(controllerType,"get_Direction");turn=m(controllerType,"ResetDirection",1);
        ignore=m(controllerType,"IgnoreCollision",2);accessor=m(controllerType,"get_Accessor");
        movement=m(controllerType,"get_ActorMovementStrategy");
        collider=m(k("Dark.Animation.Actor","ActorAccessor"),"get_Collision");
        auto strategy=k("Dark.Animation.Actor.Strategy","ActorMovementStrategy");
        play=m(strategy,"Play",1);strategies=f(strategy,"_strategies");
        componentId=m(k("Dark.Animation.Actor.Component","ComponentBase"),"get_Id");
        auto agent=k("Dark.Animation.Actor.Strategy","MovementStrategyAttachingActorByAgent");
        setOffset=m(agent,"SetTargetOffset",1);offset=f(agent,"_targetOffset");
        for(auto [name,setter]:{std::pair{"MovementStrategyAttachingActorByAgent","SetTarget"},
                                {"MovementStrategyFollowingActorByAgent","SetTarget"},
                                {"MovementStrategyFollowingActorClimbing","SetTarget"},
                                {"MovementStrategyAttachingActor","SetActor"},
                                {"MovementStrategyFollowingActor","SetActor"}}) {
            P c=k("Dark.Animation.Actor.Strategy",name),s=m(c,setter,1);
            if(c && s)followers.push_back({c,s});
        }
        // These make the swap. The follower, collision and animator fix-ups
        // below are each skipped when missing.
        ready=master && costumes && findCostume && actorOf && factory && keyOf && assetName && create &&
              tryGet && replace && objectId && makeId && idValue && state && user && userId && party &&
              addActor && controllerType && getPosition && setPosition && getDirection && turn;
        return ready;
    }

    bool busy() const {return phase!=Phase::Idle && phase!=Phase::Settling;}
    void report(Input &in) const {
        if(ready)in.capabilities|=Swap;
        in.swap=costume;in.swapState=result;
    }
    P newId(int id) {
        P o=u->object_new(objectId);
        if(o)call(makeId,o,{&id});
        return o;
    }
    P stateActor(){return call(state);}
    P current(){P s=stateActor();return s?call(user,s):nullptr;}
    int currentId() {
        P s=stateActor(),id=s?call(userId,s):nullptr;
        return id?number(call(idValue,id)):0;
    }
    P lookup(P name) {
        P f=call(factory),go=nullptr;
        if(!f || !name)return nullptr;
        return yes(call(tryGet,f,{name,&go})) && field::alive(go)?go:nullptr;
    }
    P controllerOf(P go){return field::alive(go)?field::component(go,controllerType):nullptr;}
    P keyFor(int id){return call(keyOf,nullptr,{&id});}

    void finish(SwapState how) {
        result=how;phase=Phase::Idle;
        key=made=source=nullptr;pins.close();
    }
    // A request names a costume. Only one runs at a time; a request made while
    // another is working is refused, not queued, so two quick picks can never
    // undo each other.
    void request(uint32_t id,unsigned sceneNow,double now) {
        if(busy()) {say("refused while another swap is working",long(id),long(costume));return;}
        if(phase==Phase::Settling)finish(result);
        costume=id;
        if(!ready){result=SwapState::Failed;return;}
        int actor=int(id&~swapActor);
        if(!(id&swapActor)) {
            P db=call(master),table=db?call(costumes,db):nullptr,entity=nullptr;
            if(!table){result=SwapState::Failed;say("master data not loaded",long(id));return;}
            if(!yes(call(findCostume,table,{&actor,&entity})) || !entity) {
                result=SwapState::Unknown;say("unknown costume",long(id));return;
            }
            actor=number(call(actorOf,entity));
        }
        // An id FactoryActor cannot name makes the game retry the load until
        // its stack overflows, so only actors with an asset are requested.
        P f=call(factory);
        if(actor<firstActor || actor>lastActor || !f || !call(assetName,f,{&actor})) {
            result=SwapState::Unknown;say("no playable actor",long(id),actor);return;
        }
        if(sceneNow!=madeScene){mine.clear();original=0;madeScene=sceneNow;}
        P from=current();
        if(!from){result=SwapState::Failed;return;}
        if(!original)original=currentId();
        actorId=actor;object=objectBase+(actor-firstActor);scene=sceneNow;
        result=SwapState::Working;started=now;tried=-1;
        if(currentId()==object){finish(SwapState::Done);return;}
        P name=keyFor(object);
        if(!name){finish(SwapState::Failed);return;}
        key=pins.keep(name);source=pins.keep(from);
        if(P go=lookup(key)){made=pins.keep(go);phase=Phase::Taking;return;}
        phase=Phase::Loading;
        if(std::find(mine.begin(),mine.end(),object)==mine.end()) {
            mine.push_back(object);
            call(create,f,{key,&actorId,nullptr,nullptr});
        }
    }

    V vector(P getter,P self){P box=self?call(getter,self):nullptr;return box?u->value<V>(box):V{};}
    void ignorePair(P a,P b) {
        if(!ignore || !accessor || !collider)return;
        P accA=call(accessor,a),accB=call(accessor,b);
        P ca=accA?call(collider,accA):nullptr,cb=accB?call(collider,accB):nullptr;
        bool on=true;
        if(cb)call(ignore,a,{cb,&on});
        if(ca)call(ignore,b,{ca,&on});
    }
    template<class F> void eachStrategy(P controller,F fn) {
        P ams=movement?call(movement,controller):nullptr;
        P list=ams && strategies?U::read<P>(ams,strategies):nullptr;
        if(!list)return;
        auto lk=u->object_get_class(list);
        P itemsField=u->class_get_field_from_name(lk,"_items"),sizeField=u->class_get_field_from_name(lk,"_size");
        if(!itemsField || !sizeField)return;
        P items=U::read<P>(list,u->field_get_offset(itemsField));
        int n=U::read<int>(list,u->field_get_offset(sizeField));
        if(!items || n<0 || n>256 || unsigned(n)>U::read<unsigned>(items,24))return;
        for(int i=0;i<n;i++)if(P s=U::read<P>(items,32+i*sizeof(P)))fn(s);
    }
    // What the game does once at map load for the player, redone for the new
    // one: party members and Mama, the navigator, follow it and do not
    // collide with it. Mama keeps her own offset and starts following again,
    // or she stands still or sinks to the new actor's origin.
    void refollow(P now) {
        P s=stateActor();
        if(!s)return;
        P agent=navi?call(navi,s):nullptr,mama=naviController?call(naviController,s):nullptr;
        V keep{};
        bool kept=agent && offset;
        if(kept)keep=U::read<V>(agent,offset);
        if(P members=call(party,s)) {
            int n=partyCount?number(call(partyCount,members)):0;
            for(int i=0;i<n && i<32;i++) {
                P other=partyAt?call(partyAt,members,{&i}):nullptr;
                if(!other || other==now)continue;
                ignorePair(other,now);
                eachStrategy(other,[&](P strategy){
                    P k=u->object_get_class(strategy);
                    for(auto &[c,setter]:followers)if(k==c){call(setter,strategy,{now});break;}
                });
            }
        }
        if(agent) {
            for(auto &[c,setter]:followers)if(u->object_get_class(agent)==c){call(setter,agent,{now});break;}
            if(kept && setOffset)call(setOffset,agent,{&keep});
            P ams=mama && movement?call(movement,mama):nullptr;
            int id=componentId?number(call(componentId,agent)):0;
            if(ams && play)call(play,ams,{&id});
        }
        if(mama && mama!=now)ignorePair(mama,now);
    }
    // Everything but the player stays switched off: a model that is only
    // "not the player" keeps standing in the map with its own colliders.
    void hideOthers(P keep) {
        std::vector<int> ids=mine;
        if(original)ids.push_back(original);
        for(int id:ids) {
            P go=lookup(keyFor(id));
            if(go && go!=keep)field::visible(go,false);
        }
    }
    // One take. The pose is copied from the character swapped away from, also
    // on a retry, when the new actor may already be the current one.
    bool take() {
        P was=current();
        if(was && was!=made && was!=source)source=pins.keep(was);
        P from=source;
        P to=field::tr(made),at=from?field::tr(from):nullptr;
        if(to && at)field::place(to,field::position(at),field::rotation(at));
        field::visible(made,true);
        // ActorParty.SetCurrentUserActor ignores an actor outside the party,
        // while ReplaceCurrentUserActor still returns true.
        P s=stateActor(),members=s?call(party,s):nullptr;
        if(members)call(addActor,members,{newId(object)});
        bool ok=yes(call(replace,nullptr,{newId(object)}));
        bool now=current()==made;
        if(now && from) {
            // The controller's own position and direction override the
            // transform, so copy those too or the actor stands at the map's
            // start point facing its default way.
            P a=controllerOf(from),b=controllerOf(made);
            if(a && b) {
                V p=vector(getPosition,a),d=vector(getDirection,a);
                call(setPosition,b,{&p});call(turn,b,{&d});
                refollow(b);
            }
        }
        if(!ok || !now)return false;
        if(from && from!=made)field::visible(from,false);
        hideOthers(made);
        return true;
    }
    // Called once per frame before the actor is observed. calm is false while
    // the game blocks play, runs an event or loads; a take waits for it.
    void step(double now,bool calm,unsigned sceneNow) {
        if(!busy())return;
        if(sceneNow!=scene){say("scene changed during a swap",long(costume));abandon(now);return;}
        if(phase==Phase::Loading) {
            if(P go=lookup(key)){made=pins.keep(go);phase=Phase::Taking;}
        }
        if(phase==Phase::Taking && calm && now-tried>=retry) {
            tried=now;
            if(take()){phase=Phase::Fitting;started=now;return;}
        }
        if(phase==Phase::Fitting) {
            // FactoryActor fits the field animator controller only to an actor
            // that already had an ActorController when it was made; a swapped-in
            // actor gets one when it becomes the player. Run the same check.
            P f=call(factory),c=controllerOf(made);
            if(now-started>fitting || !fit || (f && c && yes(call(fit,f,{key,&actorId,made,c})))) finish(SwapState::Done);
            return;
        }
        if(now-started>deadline){say("swap timed out",long(costume));abandon(now);}
    }
    // The program went away or the swap could not finish. The character on
    // screen stays. A made actor that is not the player is switched off, and
    // one still loading is switched off when it arrives. Done only if the new
    // actor already is the player.
    void abandon(double now) {
        if(!busy())return;
        bool shown=made && current()==made;
        if(made && !shown)field::visible(made,false);
        if(shown) {
            if(source && source!=made)field::visible(source,false);
            hideOthers(made);
        }
        result=shown?SwapState::Done:SwapState::Failed;
        if(phase==Phase::Loading && key){made=source=nullptr;phase=Phase::Settling;started=now;return;}
        finish(result);
    }
    void settle(double now,unsigned sceneNow) {
        if(phase!=Phase::Settling)return;
        if(sceneNow!=scene || now-started>settling){finish(result);return;}
        if(P go=lookup(key)) {
            if(go!=current())field::visible(go,false);
            finish(result);
        }
    }
};
} // namespace reincomp::game
