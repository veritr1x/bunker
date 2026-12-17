#pragma once
#include "mod_progress.h"
#include "mod_story_input.h"
#include <queue>

namespace reincomp::stories {
constexpr float radians=.0174532925199433f;
inline float shortestAngle(float angle) { return std::remainder(angle,360.f); }
inline Ground unit(Ground a) { return a*(1.f/std::max(a.length(),1e-6f)); }

struct Lens {
    Ground center;
    float yaw=0,pitch=30,span=10;
    float rightX=1,rightZ=0,tilt=.5f,up=.8660254f;
    void update(const Shot &shot,Ground hero,float dt,bool snap) {
        float amount=(snap || shot.ease<=0)?1:1-std::exp(-dt*4/shot.ease);
        Ground goal=shot.fixed?shot.target:hero;
        center=center+(goal-center)*amount;
        yaw=shortestAngle(yaw+shortestAngle(shot.yaw-yaw)*amount);
        pitch+=(shot.pitch-pitch)*amount;
        span+=(shot.span-span)*amount;
        rightX=std::cos(yaw*radians); rightZ=-std::sin(yaw*radians);
        tilt=std::sin(pitch*radians); up=std::cos(pitch*radians);
    }
    Ground direction(float side,float forward) const {
        return {rightX*side-rightZ*forward,rightZ*side+rightX*forward};
    }
    Vertex project(Vertex p,float h=720) const {
        float x=p.x-center.x,z=p.z-center.z,scale=h/span;
        float right=x*rightX+z*rightZ,depth=z*rightX-x*rightZ;
        return {h*(8.f/9)+scale*right,h*.5f+scale*(depth*tilt+p.y*up),depth*up-p.y*tilt};
    }
    Ground floor(float x,float y) const {
        return center+direction((x-640)*span/720,(360-y)*span/(720*tilt));
    }
};

// Navigate the free space between axis-aligned blockers. Corners form a
// reusable visibility graph. Clear paths cost a single segment check.
struct Navigation {
    const Level *level=nullptr;
    std::vector<Ground> nodes;
    std::vector<std::vector<std::pair<int,float>>> edges;
    static bool crosses(Ground p,Ground q,const Area &b) {
        float lo=0,hi=1;
        auto slab=[&](float a,float d,float low,float high) {
            if (std::abs(d)<1e-7f) return a>low && a<high;
            float t0=(low-a)/d,t1=(high-a)/d;
            if (t0>t1) std::swap(t0,t1);
            lo=std::max(lo,t0); hi=std::min(hi,t1);
            return lo<hi;
        };
        return slab(p.x,q.x-p.x,b.x1,b.x2) && slab(p.z,q.z-p.z,b.z1,b.z2);
    }
    bool clear(Ground p,Ground q) const {
        for (auto &b:level->blockers) if (crosses(p,q,b)) return false;
        return true;
    }
    void graph() {
        if (!edges.empty()) return;
        for (auto &b:level->blockers)
            for (float x:{b.x1,b.x2}) for (float z:{b.z1,b.z2})
                if (level->walkable({x,z})) nodes.push_back({x,z});
        edges.resize(nodes.size());
        for (int i=0;i<int(nodes.size());++i) for (int j=0;j<i;++j) if (clear(nodes[i],nodes[j])) {
            float d=(nodes[i]-nodes[j]).length();
            edges[i].push_back({j,d}); edges[j].push_back({i,d});
        }
    }
    Ground nearest(Ground q) const {
        q=level->bounds.clamp(q);
        float best=1e10f;
        Ground hit=q;
        for (auto &b:level->blockers) if (b.contains(q))
            for (Ground p:{Ground{b.x1,q.z},Ground{b.x2,q.z},Ground{q.x,b.z1},Ground{q.x,b.z2}}) {
                float d=(p-q).length();
                if (d<best && level->walkable(p)) { best=d; hit=p; }
            }
        return hit;
    }
    // Return in reverse order so a walker can pop a reached corner.
    std::vector<Ground> route(Ground p,Ground q) {
        q=nearest(q);
        if (!level->walkable(q)) return {};
        if (clear(p,q)) return {q};
        graph();
        std::vector<float> distance(nodes.size(),1e10f);
        std::vector<int> via(nodes.size(),-1);
        using Cost=std::pair<float,int>;
        std::priority_queue<Cost,std::vector<Cost>,std::greater<Cost>> open;
        for (int i=0;i<int(nodes.size());++i) if (clear(p,nodes[i])) {
            distance[i]=(p-nodes[i]).length();
            open.emplace(distance[i]+(nodes[i]-q).length(),i);
        }
        while (!open.empty()) {
            auto [score,i]=open.top();
            open.pop();
            if (score>distance[i]+(nodes[i]-q).length()) continue;
            if (clear(nodes[i],q)) {
                std::vector<Ground> path{q};
                for (int j=i;j>=0;j=via[j]) path.push_back(nodes[j]);
                return path;
            }
            for (auto [j,length]:edges[i]) if (distance[j]>distance[i]+length) {
                distance[j]=distance[i]+length;
                via[j]=i;
                open.emplace(distance[j]+(nodes[j]-q).length(),j);
            }
        }
        return {};
    }
    Ground slide(Ground from,Ground d) const {
        auto to=level->bounds.clamp(from+d);
        if (clear(from,to)) return to;
        auto limit=[&](Ground a,Ground b) {
            if (clear(a,b)) return b;
            float l=0,h=1;
            for (int i=0;i<12;++i) {
                float m=(l+h)*.5f;
                if (clear(a,a+(b-a)*m)) l=m; else h=m;
            }
            return a+(b-a)*l;
        };
        Ground side=limit(from,{to.x,from.z});
        return limit(side,{side.x,to.z});
    }
};

struct Walker {
    Ground at;
    float yaw=0,travel=0,stride=0,cooldown=0,replan=0;
    int waypoint=0,order=-2;
    std::vector<Ground> path;
    bool following=false;
    void walk(Ground destination,float distance) {
        while (!path.empty()) {
            auto delta=path.back()-destination;
            float step=delta.length();
            if (step>distance) {
                destination=destination+unit(delta)*distance;
                break;
            }
            destination=path.back();
            distance-=step;
            path.pop_back();
        }
        at=destination;
    }
    void animate(Ground from,float dt) {
        auto delta=at-from;
        if (delta.length()>1e-5f) {
            travel+=delta.length();
            float angle=std::atan2(delta.x,delta.z)/radians;
            yaw=shortestAngle(yaw+shortestAngle(angle-yaw)*(1-std::exp(-17*dt)));
            stride=std::min(1.f,stride+dt*9);
        } else stride=std::max(0.f,stride-6*dt);
    }
};

struct Exploration {
    const Level *level=nullptr;
    Lens lens;
    Navigation nav;
    Walker hero;
    std::vector<Walker> units;
    std::vector<bool> inside;
    int nearest=-1;
    float time=0;
    void camera(const Progress &p,float dt,bool snap=false) {
        for (const auto &shot:level->cameras) if (p.allows(shot.when)) {
            lens.update(shot,hero.at,dt,snap);
            break;
        }
    }
    void start(const Level &l,const Progress &p,const Place *saved=nullptr) {
        *this={};
        nav.level=level=&l;
        hero.at=l.spawn;
        if (saved && l.walkable(saved->at)) {hero.at=saved->at; hero.yaw=saved->yaw;}
        for (auto &a:l.actors) {
            auto &unit=units.emplace_back();
            unit.at={a.at.x,a.at.z};
            unit.yaw=a.yaw;
            if (saved && !a.id.empty()) {
                auto found=saved->actors.find(a.id);
                if (found!=saved->actors.end() && l.walkable(found->second.at)) {
                    unit.at=found->second.at;
                    unit.yaw=found->second.yaw;
                    if (found->second.waypoint<int(a.path.size())) unit.waypoint=found->second.waypoint;
                }
            }
        }
        inside.resize(l.triggers.size());
        camera(p,0,true);
    }
    Place checkpoint() const {
        Place saved{hero.at,hero.yaw,0};
        for (size_t i=0;i<units.size();++i) {
            auto &id=level->actors[i].id;
            if (id.empty()) continue;
            auto &u=units[i];
            saved.actors.emplace(id,ActorPlace{u.at,u.yaw,u.waypoint});
        }
        return saved;
    }
    void move(const Input &keys,float dt) {
        Ground from=hero.at;
        auto dir=lens.direction(float(int(keys.right)-int(keys.left))+keys.dragX,float(keys.vertical)+keys.dragY);
        float step=dt*level->speed*(keys.slow?.45f:1.f);
        if (dir.length()>.05f) {
            hero.path.clear();
            hero.at=nav.slide(from,dir*(step/std::max(1.f,dir.length())));
        } else if (!hero.path.empty()) hero.walk(from,step);
        hero.animate(from,dt);
    }
    int updateUnit(size_t i,const Progress &p,float dt,int &routes) {
        auto &a=level->actors[i];
        auto &walker=units[i];
        if (!p.allows(a.when)) return -1;
        if (a.path.empty() && a.orders.empty()) return -1;
        auto from=walker.at;
        int selected=-1;
        for (int j=0;j<int(a.orders.size());++j)
            if (p.allows(a.orders[j].when)) { selected=j; break; }
        if (selected!=walker.order) {
            walker.order=selected;
            walker.path.clear();
            walker.cooldown=walker.replan=0;
            walker.following=false;
        }
        auto order=selected<0?nullptr:&a.orders[selected];
        auto mode=order?order->move:a.path.empty()?Order::Hold:Order::Patrol;
        float dtStep=a.speed*dt;
        walker.replan-=dt;
        auto plan=[&](Ground target) {
            if (nav.clear(from,target)) walker.path={target};
            else if (walker.replan<=0 && routes>0) {
                --routes;
                walker.replan=.32f;
                walker.path=nav.route(from,target);
            }
        };
        Ground delta=hero.at-from;
        float d=delta.length();
        if (mode==Order::Patrol) {
            if (walker.path.empty()) plan(a.path[walker.waypoint]);
            if (!walker.path.empty()) {
                walker.walk(from,dtStep);
                if (walker.path.empty()) walker.waypoint=(walker.waypoint+1)%int(a.path.size());
            }
        } else if (mode==Order::Follow) {
            // A wider start radius than the stop radius prevents shivering
            // when both characters have reached the same destination.
            // Do not stop on the opposite side of a wall across a narrow gap.
            bool direct=d>order->distance+std::max(.12f,dtStep) || nav.clear(from,hero.at);
            if (!direct || d>order->distance+.12f) walker.following=true;
            if (direct && d<=order->distance+.005f) walker.following=false;
            if (walker.following) {
                if (walker.path.empty() || (walker.path.front()-hero.at).length()>.05f) plan(hero.at);
                walker.walk(from,direct?std::min(dtStep,d-order->distance):dtStep);
            }
        } else if (mode==Order::Flee && d<order->distance) {
            Ground direction=d<1e-5f?Ground{1,0}:unit(delta);
            walker.at=nav.slide(from,direction*(-std::min(dtStep,order->distance-d)));
        }
        walker.animate(from,dt);
        if (order && order->action>=0) {
            if ((walker.at-hero.at).length()>order->radius || !nav.clear(walker.at,hero.at)) walker.cooldown=0;
            else if ((walker.cooldown+=dt*1000)>=order->interval) {
                walker.cooldown=0;
                if (p.enabled(order->action)) return order->action;
            }
        }
        return -1;
    }
    void step(const Progress &p,const Input &keys,float dt,std::vector<int> &actions) {
        time+=dt;
        move(keys,dt);
        // Limit simultaneous path searches and commands independent of actor count.
        int routes=4;
        for (size_t i=0;i<units.size();++i) {
            int action=updateUnit(i,p,dt,routes);
            if (action>=0 && actions.size()<32) actions.push_back(action);
        }
        camera(p,dt);
        nearest=-1;
        float best=1e10f;
        for (int i=0;i<int(level->triggers.size());++i) {
            auto &t=level->triggers[i];
            float d=(t.at-hero.at).length();
            bool active=d<=t.radius && p.allows(t.when) && p.enabled(t.action);
            if (active && !t.label.empty() && d<best) {
                nearest=i;
                best=d;
            } else if (active && t.label.empty() && !inside[i] && actions.size()<32) {
                actions.push_back(t.action);
            }
            inside[i]=active;
        }
    }
    void goTo(float x,float y) { hero.path=nav.route(hero.at,lens.floor(x,y)); }
};
} // namespace reincomp::stories
