// Native IL2CPP adapter for the mobile players. Keep the game's skill,
// damage, quest and reward state machines. Change who is next to act at
// the order conductor's own simulation tick, independent of render FPS.
#pragma once
#include "real_time_unity.h"
#include "real_time_battle.h"
#include "../mods/mod_tactics.h"

namespace bunker::battle {
struct Orders {
    Unity u{};
    Battle fight;
    using Poll = void (*)(const Display *,Input *);
    using Present = void (*)(const Display *);
    bool (*configured)()=nullptr;
    Poll poll{};
    Present present{};
    Object conductorClass{}, update{}, onDestroy{}, parameter{}, frame{}, story{}, repeat{}, container{};
    Object battleType{}, master{}, number{}, pause{}, paused{}, inFlow{}, cutIn{}, ending{};
    Object request{}, setRequest{}, running{}, setRunning{}, orderManager{}, interrupt{}, immediate{};
    Object peek{}, next{}, transition{}, refill{}, stopSkills{}, runSkills{}, retire{}, checkEnd{}, cool{}, ai{}, companion{};
    Object actors{}, list{}, current{}, hash{}, mine{}, slot{}, active{}, alive{}, faint{}, hp{}, hpMax{}, agility{};
    Object casting{}, counter{}, autoActor{}, setAuto{}, freeRun{}, transparent{}, actions{}, getAction{}, previousActor{}, nextActor{};
    Object party{}, targeting{}, target{}, onTarget{}, select{}, owner{}, flow{}, source{}, received{};
    Object evadeClass{}, calculate{}, fromActor{}, toActor{}, setEvaded{}, controller{}, speed{}, resetSpeed{};
    size_t tutorial{}, sequence{}, enabled{}, isRetiring{}, endingCheck{}, needAi{}, needCompanion{}, needCool{};
    size_t machines{}, link{}, queue{}, forced{}, velocity{};
    // Optional: without them every fighter is neutral and has no weapon rule.
    Object attribute{}, mainWeapon{}, weaponStatus{}, weaponKind{};
    Id traitsOf = 0, traitsAgainst = 0;
    void (*store)(Object,Object *,Object){};
    uint32_t conductor = 0;
    uint32_t dashHandle = 0;
    unsigned wave = 0;
    int lastFrame = 0;
    bool runningWave = false;
    bool live = false;

    bool init(Resolve api,Log log,Poll read,Present draw) {
        poll=read;
        present=draw;
        if (!read || !draw || !u.init(api,log)) return false;
        store=reinterpret_cast<decltype(store)>(api("il2cpp_gc_wbarrier_set_field"));
        if (!store) { u.error("missing API","gc_wbarrier_set_field"); return false; }
        constexpr auto tb="Dark.Game.TurnBattle";
        auto kernel=u.klass(tb,"KernelTurnBattle");
        auto k=conductorClass=u.klass(tb,"BattleOrderConductorAction");
        update=u.method(k,"Adam.Framework.GameKit.TurnBattle.IBattleComponent.TurnbaseUpdate");
        onDestroy=u.method(k,"OnDestroy");
        enabled=u.offset(k,"_enableUpdate");
        isRetiring=u.offset(k,"_isRequestRetireBattle");
        endingCheck=u.offset(k,"_isRequestCheckEndBattle");
        needAi=u.offset(k,"_isRequestRunSkillAi");
        needCompanion=u.offset(k,"_isRequestRunCompanionSkillAi");
        needCool=u.offset(k,"_isRequestAdjustSkillCoolTime");
        machines=u.offset(k,"_runSkills");
        link=u.offset(k,"_isRequeiredOrderExecute");
        stopSkills=u.method(k,"CheckStopSkills",1);
        runSkills=u.method(k,"ExecuteRunSkills");
        retire=u.method(k,"CheckRetire");
        checkEnd=u.method(k,"CheckEndBattle");
        cool=u.method(k,"AdjustSkillCoolTime");
        ai=u.method(k,"RunActorSkillAI");
        companion=u.method(k,"RunCompanionSkillAI");
        next=u.method(k,"CheckRequestPlayNextActor");
        flow=u.method(k,"GetSkillFlowData",1);
        source=u.method(u.klass("Dark.Game.TurnBattle.Field","FieldSkillFlow"),"FieldTurnBattleSkillFlowFromActor",1);
        // There are three one-argument Transition overloads. Pass the link,
        // never an integer ID made from the address of a managed object.
        auto states=u.klass("Adam.Framework.Gameplay.Paradigm.Core","StateConductor");
        if (!u.failed) {
            auto methods=reinterpret_cast<Object(*)(Object,Object *)>(api("il2cpp_class_get_methods"));
            auto param=reinterpret_cast<Object(*)(Object,uint32_t)>(api("il2cpp_method_get_param"));
            auto arity=reinterpret_cast<uint32_t(*)(Object)>(api("il2cpp_method_get_param_count"));
            auto type=reinterpret_cast<Object(*)(Object)>(api("il2cpp_field_get_type"));
            auto equal=reinterpret_cast<bool(*)(Object,Object)>(api("il2cpp_type_equals"));
            Object it=nullptr;
            if (methods && param && arity && type && equal) {
                auto linkType=type(u.class_get_field_from_name(k,"_isRequeiredOrderExecute"));
                while (auto m=methods(states,&it)) {
                    if (arity(m)==1 && !std::strcmp(u.method_get_name(m),"Transition") &&
                        equal(param(m,0),linkType)) { transition=m; break; }
                }
            }
            if (!transition) u.error("missing method","Transition(StateLink)");
        }
        parameter=u.method(kernel,"GetParameterBattle");
        frame=u.method(kernel,"get_ElapsedTurnbaseFrameCount");
        story=u.method(kernel,"GetCurrentStoryType");
        repeat=u.method(kernel,"IsAutoOrbit");
        container=u.method(kernel,"GetContainer");
        tutorial=u.offset(u.klass("Dark","ContainerTurnBattle"),"_tutorialManager");
        sequence=u.offset(u.klass("Dark.Game.TurnBattle.Tutorial","TurnBattleTutorialManager"),"_tutorialSequence");
        pause=u.method(kernel,"IsPauseGameFlow");
        auto b=u.klass(tb,"FieldBattle");
        battleType=u.method(b,"FieldTurnBattleParameterBattleType",1);
        master=u.method(b,"FieldTurnBattleBattleMaster",1);
        number=u.method(b,"FieldTurnBattleWaveNumber",1);
        paused=u.method(b,"FieldTurnBattleIsGamePaused",1);
        inFlow=u.method(b,"FieldTurnBattleIsInGameFlow",1);
        cutIn=u.method(b,"FieldTurnBattleIsPlayingHUDActSequence",1);
        ending=u.method(b,"FieldTurnBattleEndType",1);
        request=u.method(b,"FieldTurnBattleRequestNextActor",1);
        setRequest=u.method(b,"FieldTurnBattleRequestNextActor",2);
        running=u.method(b,"FieldTurnBattleRunningSkillFlowCount",1);
        setRunning=u.method(b,"FieldTurnBattleRunningSkillFlowCount",2);
        orderManager=u.method(u.klass(tb,"KernelManagerActorOrder"),"GetManager");
        auto orders=u.klass(tb,"ManagerActorOrder");
        queue=u.offset(orders,"_defaultSkillExecuteActorList");
        peek=u.method(orders,"PeekDefaultSkillExecuteActor");
        immediate=u.method(orders,"PeekImmediate");
        auto calc=u.klass(tb,"CalculatorOrder");
        interrupt=u.method(calc,"IsInterruptSkillReserved");
        refill=u.method(calc,"IsRequiredOrderExecute");
        owner=u.method(u.klass(tb,"FieldSkill"),"FieldTurnBattleSkillFromActorHash",1);
        actors=u.method(u.klass(tb,"KernelManagerActor"),"GetManager");
        list=u.method(u.klass(tb,"ManagerActor"),"GetParameterActors");
        auto actor=u.klass(tb,"FieldActor");
        auto ca=u.klass(tb,"CalculatorActor");
        current=u.method(ca,"GetMinePartyFreeRunTargetActor");
        mine=u.method(ca,"IsMinePartyActor",1);
        transparent=u.method(ca,"EnabledCameraDistanceTransparent",2);
        hash=u.method(actor,"FieldTurnBattleActorActorHash",1);
        slot=u.method(actor,"FieldTurnBattleActorPartyOrder",1);
        agility=u.method(actor,"FieldTurnBattleActorDynamicAgility",1);
        active=u.method(actor,"FieldTurnBattleActorIsActive",1);
        alive=u.method(actor,"FieldTurnBattleActorIsAlive",1);
        faint=u.method(actor,"FieldTurnBattleActorIsFaint",1);
        hp=u.method(actor,"FieldTurnBattleActorDynamicCurrentHp",1);
        hpMax=u.method(actor,"FieldTurnBattleActorDynamicHp",1);
        casting=u.method(actor,"FieldTurnBattleActorIsSkillFlowFromActor",1);
        received=u.method(actor,"FieldTurnBattleActorDoSkillIsReceived",1);
        counter=u.method(actor,"FieldTurnBattleActorIsCounterState",1);
        autoActor=u.method(actor,"FieldTurnBattleActorIsAuto",1);
        setAuto=u.method(actor,"FieldTurnBattleActorIsAuto",2);
        freeRun=u.method(actor,"FieldTurnBattleActorIsFreeRun",2);
        evadeClass=u.klass(tb,"CalculateSkillEvade");
        calculate=u.method(evadeClass,"Calculate");
        auto attack=u.klass("Dark.Game.TurnBattle.SkillBehaviour","ActionConductorSkillBehaviourComputerAttack");
        fromActor=u.method(attack,"get_OwnParameterActor");
        toActor=u.method(attack,"get_TargetParameterActor");
        setEvaded=u.method(attack,"set_IsEvaded",1);
        controller=u.method(actor,"FieldTurnBattleActorActorController",1);
        auto ctrl=u.klass("Dark.Animation.Actor","ActorController");
        forced=u.offset(ctrl,"_isSetforceMoveVelocity");
        velocity=u.offset(ctrl,"_forceMoveSpeed");
        speed=u.method(ctrl,"SetMoveSpeed",1);
        resetSpeed=u.method(ctrl,"ResetMoveSpeed");
        actions=u.method(kernel,"GetTurnBattleActionManager");
        getAction=u.method(u.klass(tb,"TurnBattleActionManager"),"GetTurnBattleAction",1);
        auto change=u.klass(tb,"TurnBattleActionChangeFreeRunTargetActor");
        previousActor=u.method(change,"set_PreviousFreeRunTargetActor",1);
        nextActor=u.method(change,"set_NextFreeRunTargetActor",1);
        party=u.method(actor,"FieldTurnBattleActorParameterParty",1);
        auto p=u.klass(tb,"FieldParty");
        targeting=u.method(p,"FieldTurnBattlePartyActiveTargetActor",1);
        target=u.method(p,"FieldTurnBattlePartyTargetActorHash",1);
        onTarget=u.method(p,"FieldTurnBattlePartyChangeTargetActorCallback",1);
        select=u.method(u.klass(tb,"CalculatorParty"),"SetActiveTargetActor",2);
        if (u.failed) return false;
        auto optional=[&](const char *ns,const char *name,const char *call,int arity) -> Object {
            size_t n=0;
            auto assemblies=u.domain_get_assemblies(u.domain_get(),&n);
            for (size_t i=0;i<n;++i)
                if (auto found=u.class_from_name(u.assembly_get_image(assemblies[i]),ns,name))
                    return u.class_get_method_from_name(found,call,arity);
            return nullptr;
        };
        attribute=optional(tb,"CalculatorActor","GetActorAttribute",1);
        mainWeapon=optional(tb,"FieldActor","FieldTurnBattleActorDataMainWeapon",1);
        weaponStatus=optional("Dark","DataBattleWeapon","get_WeaponStatus",0);
        weaponKind=optional("Dark.Status","DataWeaponStatus","get_WeaponType",0);
        return true;
    }

    // A failed optional read must not switch real-time battles off.
    Object ask(Object method,Object self,Object argument=nullptr) {
        if (!method || u.failed) return nullptr;
        Object ex=nullptr;
        Object args[]{argument};
        auto value=u.runtime_invoke(method,self,argument ? args : nullptr,&ex);
        return ex ? nullptr : value;
    }
    // The controlled fighter's main weapon and how its affinity meets the
    // target's, read once per pairing.
    void traits(Object mine,Object theirs,Id target) {
        if (fight.control==traitsOf && target==traitsAgainst) return;
        traitsOf=fight.control;
        traitsAgainst=target;
        fight.edge=0;
        fight.weapon=Weapon::Unknown;
        if (!mine) return;
        int own=0, other=0, type=0;
        if (auto box=ask(attribute,nullptr,mine)) own=u.value<int>(box);
        if (auto box=theirs ? ask(attribute,nullptr,theirs) : nullptr) other=u.value<int>(box);
        if (auto weapon=ask(mainWeapon,nullptr,mine))
            if (auto stats=ask(weaponStatus,weapon))
                if (auto box=ask(weaponKind,stats)) type=u.value<int>(box);
        if (own>0 && own<=6 && other>0 && other<=6)
            fight.edge=advantage(Affinity(own),Affinity(other));
        fight.weapon=weaponOf(type);
    }

    static bool flag(Object object,size_t offset) { return Unity::read<uint8_t>(object,offset)!=0; }
    static void enable(Object object,size_t offset) { static_cast<uint8_t *>(object)[offset]=1; }

    // List<T> where T is a reference type. Both targets use Unity's
    // 64-bit object layout. Verify the backing array before indexing.
    struct List {
        Object array;
        int count;
        explicit List(Object obj) : array(Unity::read<Object>(obj,16)),count(Unity::read<int>(obj,24)) {
            if (!array || count<0 || unsigned(count)>Unity::read<uintptr_t>(array,24)) count=0;
        }
        Object get(int i) const {
            return i>=0 && i<count ? Unity::read<Object>(array,32+sizeof(Object)*i) : nullptr;
        }
    };
    struct Live : Roster {
        std::array<Object,maxActors> data{};
        bool ally=false,enemyAlive=false;
        Object get(Id id) const {
            auto *p=find(id);
            return p ? data[p-members.data()] : nullptr;
        }
    };
    int integer(Object m,Object obj) { return obj ? u.value<int>(u.call(m,nullptr,{obj})) : 0; }
    bool yes(Object m,Object obj) { return obj && u.value<bool>(u.call(m,nullptr,{obj})); }
    void change(Object m,Object obj,bool enabled) { u.call(m,nullptr,{obj,&enabled}); }

    bool read(Live &r) {
        auto map=u.call(actors);
        List entries(map ? u.call(list,map) : nullptr);
        if (entries.count<1 || entries.count>maxActors) return false;
        for (int i=0;i<entries.count;++i) {
            auto a=r.data[i]=entries.get(i);
            if (!a) return false;
            auto &p=r.members[i];
            p.id=Id(integer(hash,a));
            p.ally=yes(mine,a);
            p.slot=integer(slot,a);
            p.agility=integer(agility,a);
            if (!p.id || r.find(p.id) || (p.ally && (p.slot<1 || p.slot>3))) return false;
            const bool living=yes(alive,a) && integer(hp,a)>0;
            if (living) (p.ally ? r.ally : r.enemyAlive)=true;
            p.active=living && yes(active,a) && !yes(faint,a);
            p.busy=yes(casting,a) || yes(counter,a);
            ++r.count;
        }
        return !u.failed;
    }

    int percent(Object a) {
        int maximum=integer(hpMax,a), value=integer(hp,a);
        return maximum>0 && value>0 ? int(std::clamp<int64_t>(100LL*value/maximum,1,100)) : 0;
    }
    void swap(Object from,Object to) {
        auto manager=u.call(actions);
        int key=20; // ChangeFreeRunTargetActor
        auto msg=manager ? u.call(getAction,manager,{&key}) : nullptr;
        if (!msg || !from || !to) return;
        change(freeRun,from,false);
        change(freeRun,to,true);
        u.call(previousActor,msg,{from});
        u.call(nextActor,msg,{to});
        change(transparent,from,false);
        change(transparent,to,true);
    }
    Id lock(Live &r,bool cycle) {
        auto p=u.call(party,nullptr,{r.get(fight.control)});
        if (!p) return 0;
        Id before=yes(targeting,p) ? Id(integer(target,p)) : 0;
        Id wanted=tactics().target(fight,r,before,cycle);
        if (wanted && wanted!=before && u.call(onTarget,nullptr,{p}))
            u.call(select,nullptr,{p,&wanted});
        return yes(targeting,p) ? Id(integer(target,p)) : 0;
    }

    void reset() {
        if (conductor) u.gchandle_free(conductor);
        conductor=0;
        runningWave=false;
        hide();
        fight={};
        traitsOf=traitsAgainst=0;
    }

    bool begin(Object self,Object battle,int at,unsigned n) {
        if (conductor && u.gchandle_get_target(conductor)==self && wave==n && at>=lastFrame) return runningWave;
        reset();
        conductor=u.gchandle_new(self,0);
        if (!conductor) return false;
        wave=n;
        lastFrame=at-1;
        // The launcher may save a new mode during this wave. Use it only
        // when the game creates the next conductor.
        if (configured && !configured()) return false;
        auto mgr=Unity::read<Object>(u.call(container),tutorial);
        const bool lesson=Unity::read<Object>(mgr,sequence)!=nullptr;
        runningWave=supported(Story(u.value<int>(u.call(story))),unsigned(integer(battleType,battle)),
                              yes(master,battle),u.value<bool>(u.call(repeat)),lesson);
        // Later waves of a quest press harder.
        fight.pace=std::clamp(int(n)-1,0,2);
        if (runningWave && u.report) u.report("Real-time battles: normal quest wave");
        return runningWave;
    }

    // Keep the conductor's normal upkeep. Its skill machines and all of the
    // end, retire, counter and refill checks are still the game's methods.
    bool advance(Object self,Object battle,Object player) {
        int count=List(Unity::read<Object>(self,machines)).count;
        if (integer(running,battle)!=count) u.call(setRunning,nullptr,{battle,&count});
        if (!flag(self,enabled)) return false;
        int stopped=0;
        u.call(stopSkills,self,{&stopped});
        if (stopped>0) {
            enable(self,endingCheck);
            enable(self,needAi);
            enable(self,needCompanion);
            enable(self,needCool);
        }
        u.call(runSkills,self);
        if (u.value<bool>(u.call(retire,self)) || u.value<bool>(u.call(checkEnd,self))) return false;
        u.call(cool,self);
        bool manual=flag(self,needAi) && yes(autoActor,player);
        if (manual) change(setAuto,player,false);
        u.call(ai,self);
        if (manual) change(setAuto,player,true);
        u.call(companion,self);
        if (u.value<bool>(u.call(refill))) {
            auto state=Unity::read<Object>(self,link);
            u.call(transition,self,{state});
            return false;
        }
        return !u.failed;
    }

    int sync(Object self,const Live &r) {
        List skills(Unity::read<Object>(self,machines));
        std::array<int,maxActors> pending{};
        for (int i=0; i<skills.count && i<maxActors; ++i) {
            auto machine=skills.get(i);
            if (!machine) continue;
            auto entry=u.call(flow,self,{machine});
            Object actor=entry ? u.call(source,nullptr,{entry}) : nullptr;
            auto *a=r.find(Id(integer(hash,actor)));
            if (!a) continue;
            ++pending[a-r.members.data()];
        }
        for (int i=0;i<r.count;++i) {
            auto id=r.members[i].id;
            auto *c=fight.clock(id);
            if (!c) continue;
            while (c->flows>pending[i]) fight.release(id);
            while (c->flows<pending[i]) fight.reserve(id);
            if (c->flows && yes(received,r.data[i])) fight.playing(id);
        }
        if (!skills.count) fight.preparing=0;
        return skills.count;
    }

    // Apply this after the normal skill lottery so its RNG stream is unchanged.
    // The same hit computation handles multi-hit skills and status effects.
    // Returns whether the hit misses.
    bool resolve(Object computer,bool evaded) {
        if (!live || !computer || u.failed) return evaded;
        Object victim=u.call(toActor,computer);
        auto id=Id(integer(hash,victim));
        Object attacker=u.call(fromActor,computer);
        auto from=Id(integer(hash,attacker));
        auto *clock=fight.clock(id);
        if (u.failed || !clock || !from) return evaded;
        if (!evaded && clock->ally && !yes(mine,attacker) && fight.avoids(from,id)) {
            u.set(setEvaded,computer,true);
            if (u.failed) return false;
            clock->evadedAt=fight.tick;
            return true;
        }
        if (!evaded) fight.landed(from,id);
        return evaded;
    }

    // Respect movement overrides owned by cutscenes, skills and knockback.
    // Release ours even when the party switches in the middle of a dodge.
    static constexpr float dashSpeed=8.4f;
    void dash(Object actor) {
        Object ctrl=actor ? u.call(controller,nullptr,{actor}) : nullptr;
        if (dashHandle) {
            auto old=u.gchandle_get_target(dashHandle);
            const bool ours=Unity::read<Object>(old,16) && flag(old,forced) &&
                            Unity::read<float>(old,velocity)==dashSpeed;
            if (ours && old==ctrl) return;
            if (ours) u.call(resetSpeed,old);
            u.gchandle_free(dashHandle);
            dashHandle=0;
        }
        if (Unity::read<Object>(ctrl,16) && !flag(ctrl,forced)) {
            dashHandle=u.gchandle_new(ctrl,0);
            if (dashHandle) u.set(speed,ctrl,dashSpeed);
        }
    }

    void hide() {
        dash(nullptr);
        live=false;
        fight.bufferedUntil=0;
        poll(nullptr,nullptr);
        present(nullptr);
    }

    // Substitute the head for one synchronous dequeue. CheckRequestPlayNextActor
    // still owns the actual pop, skill selection, targeting and reservation.
    // If it cannot start the skill, restore the head and retain the input.
    bool basic(Object self,Object battle,Object manager,Object selected) {
        auto q=Unity::read<Object>(manager,queue);
        List before(q);
        if (!selected || !before.count || !before.get(0)) return false;
        auto original=before.get(0);
        if (original!=u.call(peek,manager)) return false;
        auto head=reinterpret_cast<Object *>(static_cast<uint8_t *>(before.array)+32);
        if (!yes(request,battle)) change(setRequest,battle,true);
        if (u.failed) return false;
        store(before.array,head,selected);
        u.call(next,self);
        List after(q);
        if (after.count<before.count) return true;
        if (after.array==before.array && after.get(0)==selected)
            store(before.array,head,original);
        return false;
    }

    void schedule(Object self,Object b,Object manager,const Live &r,int count,
                  bool interrupted,Object queued,Id sourceId) {
        const auto *caster=r.find(sourceId);
        const auto *timer=fight.clock(sourceId);
        const bool hostile=caster && caster->active && !caster->ally;
        if (queued && !caster && (fight.preparing || count>=maxActions)) return;
        if (interrupted || (queued && !caster)) {
            if (!count && !yes(request,b)) change(setRequest,b,true);
            u.call(next,self);
            return;
        }
        if (queued && timer && !fight.preparing && count<maxActions && !timer->flows &&
            (!hostile || fight.tick>=fight.strikeAt) && (hostile || !count || yes(request,b))) {
            if (!yes(request,b)) change(setRequest,b,true);
            u.call(next,self);
            sync(self,r);
            if (hostile && timer->flows) tactics().started(fight,*caster,false);
            return;
        }
        if (!r.ally || !r.enemyAlive) return;
        auto id=tactics().prefer(fight,r,fight.choose(r,count,sourceId));
        if (!id) return;
        // A special waiting for its caster must stay queued. Avoid an attack
        // from that caster, or a second reservation of the same skill.
        if (queued) return;
        if (basic(self,b,manager,r.get(id))) {
            sync(self,r);
            tactics().started(fight,*r.find(id));
        }
    }

    // Return false before consuming a tick to let the stock conductor run.
    // Once the state machines have advanced, never execute that tick twice.
    bool step(Object self) {
        if (u.failed || !self || !flag(self,enabled)) {
            if (live) hide();
            return false;
        }
        auto b=u.call(parameter);
        int at=u.value<int>(u.call(frame));
        if (!b || !begin(self,b,at,unsigned(integer(number,b)))) return false;
        const int elapsed=std::clamp(at-lastFrame,0,4);
        lastFrame=at;
        if (flag(self,isRetiring) || integer(ending,b)==3 || u.value<bool>(u.call(pause)) ||
            yes(paused,b) || !yes(inFlow,b) || yes(cutIn,b)) {
            if (live) hide();
            return false;
        }
        auto player=u.call(current);
        auto manager=u.call(orderManager);
        if (!manager || !player || u.failed) {
            if (live) hide();
            return false;
        }
        if (!advance(self,b,player)) {
            if (u.failed || flag(self,isRetiring)) hide();
            return true;
        }
        Live r;
        player=u.call(current);
        auto focus=Id(integer(hash,player));
        if (!read(r) || !r.find(focus)) {
            hide();
            u.call(next,self);
            return true;
        }
        live=true;
        tactics().advance(fight,r,focus,elapsed,wave,[&](Id id){ return percent(r.get(id)); });
        const int count=sync(self,r);
        bool interrupted=u.value<bool>(u.call(interrupt));
        auto queued=interrupted ? nullptr : u.call(immediate,manager);
        auto sourceId=Id(integer(owner,queued));
        auto *caster=r.find(sourceId);
        if (caster && caster->active && !caster->ally && !fight.clock(sourceId)->flows)
            tactics().announce(fight,*caster);
        auto preview=fight.display(r,wave,count,sourceId);
        Input keys;
        tactics().techniques.populate(preview,fight.tick);
        poll(&preview,&keys);
        if (r.enemyAlive) tactics().techniques.apply(keys,fight.tick);
        if (!keys.cancel && keys.change && r.ally && r.enemyAlive) {
            if (auto to=r.neighbour(focus,keys.change)) {
                swap(player,r.get(to));
                auto id=Id(integer(hash,u.call(current)));
                if (r.find(id)) {
                    fight.select(id);
                    if (fight.assist(focus) && u.report) u.report("Real-time battles: assist switch");
                }
            }
        }
        auto *selected=r.find(fight.control);
        tactics().suggest(fight,r,keys);
        if (selected && selected->active) fight.input(keys);
        auto d=fight.display(r,wave,count,sourceId);
        d.target=lock(r,!keys.cancel && keys.cycle);
        fight.focus=d.target;
        traits(r.get(fight.control),r.get(d.target),d.target);
        d.edge=fight.edge;
        d.health=percent(r.get(fight.control));
        d.targetHealth=percent(r.get(d.target));
        d.cleared=!r.enemyAlive;
        tactics().techniques.populate(d,fight.tick);
        d.pad=keys.pad;
        dash(d.dashLeft && !keys.cancel && !d.cleared ? r.get(d.player) : nullptr);
        present(&d);
        schedule(self,b,manager,r,count,interrupted,queued,sourceId);
        if (u.failed) hide();
        return true;
    }
};
} // namespace bunker::battle
