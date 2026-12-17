#pragma once
#include <algorithm>
#include <cmath>

namespace reincomp::field {
constexpr float pi=3.14159265f;
inline float sat(float a) { return std::clamp(a,0.f,1.f); }
inline float ease(float x) { x=sat(x); return x*x*(3-2*x); }
inline float between(float a,float b,float t) { return ease((t-a)/(b-a)); }
struct V2 {float x=0,y=0;};
struct V {
    float x=0,y=0,z=0;
    V operator+(V b) const {return {x+b.x,y+b.y,z+b.z};}
    V operator-(V b) const {return {x-b.x,y-b.y,z-b.z};}
    V operator-() const {return {-x,-y,-z};}
    V operator*(float f) const {return {x*f,y*f,z*f};}
    float dot(V b) const {return x*b.x+y*b.y+z*b.z;}
    V cross(V b) const {return {y*b.z-z*b.y,z*b.x-x*b.z,x*b.y-y*b.x};}
    float length() const {return std::sqrt(dot(*this));}
    V unit() const {return *this*(1.f/std::max(.00001f,length()));}
};
struct Color {float r=1,g=1,b=1,a=1;};
constexpr V up{0,1,0};
template<typename T> T mix(T a,T b,float t) {return a+(b-a)*t;}
struct Q {
    float x=0,y=0,z=0,w=1;
    Q inverse() const {return {-x,-y,-z,w};}
    Q operator*(Q b) const {
        return {w*b.x+x*b.w+y*b.z-z*b.y,w*b.y+y*b.w+z*b.x-x*b.z,
                w*b.z+z*b.w+x*b.y-y*b.x,w*b.w-x*b.x-y*b.y-z*b.z};
    }
    V rotate(V v) const {
        V u{x,y,z};
        return v+u.cross(v*w+u.cross(v))*2;
    }
};
inline Q turn(V axis,float angle) {
    float s=std::sin(.5f*angle);
    return {axis.x*s,axis.y*s,axis.z*s,std::cos(.5f*angle)};
}
inline Q align(V from,V to) {
    from=from.unit();to=to.unit();
    V cross=from.cross(to);
    float w=1+from.dot(to);
    if (w<.00001f) return turn(from.cross(std::abs(from.x)<.8f?V{1,0,0}:up).unit(),pi);
    float r=1.f/std::sqrt(w*w+cross.dot(cross));
    return {cross.x*r,cross.y*r,cross.z*r,w*r};
}
inline Q pitch(float a){return turn({1,0,0},a);}
inline Q roll(float a){return turn({0,0,1},a);}
inline Q yaw(float angle) {return turn(up,angle);}
inline Q look(V toward) {
    auto d=toward.unit();
    return yaw(std::atan2(d.x,d.z))*turn({1,0,0},-std::asin(std::clamp(d.y,-1.f,1.f)));
}
struct Shot {
    V eye,target;
    float fov=42;
    Q rotation() const {return look(target-eye);}
};
} // namespace reincomp::field
