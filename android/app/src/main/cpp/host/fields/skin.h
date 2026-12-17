#pragma once
#include "../../sdk/field/math3.h"
#include <cstdint>
#include <stdexcept>
#include <vector>

namespace reincomp::field {
// Global mobile 3.7.1 has mesh vertex streams but no runtime bind-pose or
// bone-weight setters. Apply the very same four influences in rig space.
struct SkinPalette {
    struct BindPose { float column[16]; };
    struct Matrix {
        V x,y,z,t;
        V transform(V v) const { return x*v.x+y*v.y+z*v.z+t; }
    };
    std::vector<BindPose> inverse;
    std::vector<Matrix> pose;
    void update(size_t i,V displacement,Q orientation) {
        auto b=inverse[i].column;
        auto column=[&](int j){
            return orientation.rotate({b[j],b[j+1],b[j+2]});
        };
        pose[i]={column(0),column(4),column(8),column(12)+displacement};
    }
    template<class Weights> void check(const Weights &weights,size_t count) const {
        if(weights.counts.size()!=count)throw std::runtime_error("Missing vertex weights");
        size_t total=0;
        for(auto n:weights.counts) {
            if(n>4)throw std::runtime_error("Invalid influence count");
            total+=n;
        }
        if(total!=weights.bones.size())throw std::runtime_error("Truncated skin");
        for(auto &b:weights.bones)
            if(size_t(b.index)>=inverse.size())throw std::runtime_error("Missing joint");
    }
    template<class Weights> void deform(const std::vector<V> &vertices,const Weights &weights,V *dst) const {
        size_t link=0;
        for(size_t i=0;i<vertices.size();++i) {
            V p=vertices[i],out{};
            unsigned count=weights.counts[i];
            for(unsigned k=0;k<count;++k) {
                auto &b=weights.bones[link++];
                out=out+pose[b.index].transform(p)*b.weight;
            }
            dst[i]=count?out:p;
        }
    }
};
} // namespace reincomp::field
