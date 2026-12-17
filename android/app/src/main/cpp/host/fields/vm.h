#pragma once
#include "../../sdk/field/frame.h"
#include <memory>
#include <stdexcept>
#include <vector>

namespace reincomp::field {
extern "C" {
struct Vm;
Vm *rein_field_create(const void *,size_t,const void *,size_t);
bool rein_field_frame(Vm *,const void *,size_t,void *,size_t);
void rein_field_free(Vm *);
bool rein_field_matches(const void *,size_t,const char *);
}

struct Program {
    std::unique_ptr<Vm,decltype(&rein_field_free)> vm{nullptr,rein_field_free};
    Input input;
    Output output;

    void open(const std::vector<uint8_t> &program,const std::vector<uint8_t> &tracks) {
        vm.reset(rein_field_create(program.data(),program.size(),tracks.data(),tracks.size()));
        if(!vm)throw std::runtime_error("Cannot start the external field program");
        input.first=1;
    }
    const Output &tick() {
        if(!rein_field_frame(vm.get(),&input,sizeof input,&output,sizeof output) || output.version!=abi)
            throw std::runtime_error("The field program stopped or exceeded its frame limit");
        input.first=0;
        return output;
    }
};
} // namespace reincomp::field
