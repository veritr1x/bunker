#pragma once
#include <algorithm>
#include <array>
#include <cstdint>
#include <vector>

namespace reincomp::stories {
// Straight-line integer operations from external_mods/formula.py. Every
// offset, operand and stack effect is checked before a book is opened.
struct Formula {
    std::vector<int> program;
    template<class R>
    void read(R &r,int variables,int &budget,bool optional=false) {
        int n=r.word(128,optional?0:1);
        if (!n) return;
        budget-=n;
        r.require(budget>=0);
        int depth=0;
        while (n>0) {
            int op=r.word(21);
            --n;
            program.push_back(op);
            if (op<=1) {
                r.require(n>0 && (!op || variables>0));
                program.push_back(r.word(op?variables-1:1000000));
                --n;
                ++depth;
            } else {
                int arity=op<=4?1:op<=19?2:3;
                r.require(depth>=arity);
                depth-=arity-1;
            }
        }
        r.require(depth==1);
    }
    int eval(const std::vector<int> &values) const {
        // Max 64 simultaneous values in a 128 word program. Widen math
        // before saturation so the result is identical on phones and PCs.
        std::array<int64_t,64> stack;
        int n=0;
        for (size_t i=0;i<program.size();++i) {
            int op=program[i];
            if (op==0) { stack[n++]=program[++i]; continue; }
            if (op==1) { stack[n++]=values[program[++i]]; continue; }
            auto c=op>=20?stack[--n]:0;
            auto b=op>=5?stack[--n]:0;
            auto &a=stack[n-1];
            switch (op) {
                case 2: a=-a; break;
                case 3: a=!a; break;
                case 4: if (a<0) a=-a; break;
                case 5: a+=b; break;
                case 6: a-=b; break;
                case 7: a*=b; break;
                case 8: a=b?a/b:0; break;
                case 9: a=b?a%b:0; break;
                case 10: a=a<b; break;
                case 11: a=a<=b; break;
                case 12: a=a>b; break;
                case 13: a=a>=b; break;
                case 14: a=a==b; break;
                case 15: a=a!=b; break;
                case 16: a=a && b; break;
                case 17: a=a || b; break;
                case 18: a=std::min(a,b); break;
                case 19: a=std::max(a,b); break;
                case 20: a=a?b:c; break;
                case 21: a=std::clamp(a,std::min(b,c),std::max(b,c)); break;
            }
            a=std::clamp<int64_t>(a,-1000000,1000000);
        }
        return n?int(stack[0]):1;
    }
};
} // namespace reincomp::stories
