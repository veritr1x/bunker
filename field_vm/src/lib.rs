//! Interpreter for the same portable field program on every player.
//! No WASI, native extensions, imports, callbacks, JIT or guest pointers in the host.
//! Only a bounded input frame, a read-only source copy of motion data and a
//! bounded output frame cross this boundary. Unity never sees guest memory.
use sha2::{Digest, Sha256};
use std::{panic::catch_unwind, panic::AssertUnwindSafe, ptr, slice};
use wasmi::{
    Config, EnforcedLimits, Engine, Linker, Memory, Module, Store, StoreLimits, StoreLimitsBuilder,
    TypedFunc,
};

const PROGRAM: usize = 512 * 1024;
const MOTION: usize = 12 * 1024 * 1024;
const RAM: usize = 16 * 1024 * 1024;
const BUDGET: u64 = 4_000_000;
const INIT: u64 = 1_000_000;

pub struct Vm {
    store: Store<StoreLimits>,
    memory: Memory,
    field: TypedFunc<i32, i32>,
    input: usize,
}

impl Vm {
    fn load(code: &[u8], motions: &[u8]) -> Option<Self> {
        if code.len() > PROGRAM || motions.len() > MOTION {
            return None;
        }
        let mut config = Config::default();
        config
            .consume_fuel(true)
            .enforced_limits(EnforcedLimits::strict())
            .set_max_recursion_depth(128)
            .set_max_stack_height(512 * 1024)
            .wasm_multi_memory(false)
            .wasm_reference_types(false)
            .wasm_tail_call(false);
        let engine = Engine::new(&config);
        let module = Module::new(&engine, code).ok()?;
        if module.imports().next().is_some() {
            return None;
        }
        let limits = StoreLimitsBuilder::new()
            .memory_size(RAM)
            .table_elements(256)
            .memories(1)
            .tables(1)
            .instances(1)
            .trap_on_grow_failure(true)
            .build();
        let mut store = Store::new(&engine, limits);
        store.limiter(|limits| limits);
        store.set_fuel(INIT).ok()?;
        let instance = Linker::new(&engine)
            .instantiate_and_start(&mut store, &module)
            .ok()?;
        let field = instance.get_typed_func::<i32, i32>(&store, "field").ok()?;
        let memory = instance.get_memory(&store, "memory")?;
        let input = field.call(&mut store, 0).ok()? as u32 as usize;
        let bank = field.call(&mut store, 1).ok()? as u32 as usize;
        memory.write(&mut store, bank, motions).ok()?;
        Some(Self {
            store,
            memory,
            field,
            input,
        })
    }

    fn tick(&mut self, input: &[u8], output: &mut [u8]) -> Option<()> {
        self.store.set_fuel(BUDGET).ok()?;
        self.memory.write(&mut self.store, self.input, input).ok()?;
        let at = self.field.call(&mut self.store, 2).ok()? as u32 as usize;
        self.memory.read(&self.store, at, output).ok()?;
        Some(())
    }
}

// Only called by the C++ adapter. Slices always describe owned host buffers.
// Recover from traps, budget exhaustion and library errors by closing the field.
#[no_mangle]
pub unsafe extern "C" fn rein_field_create(
    code: *const u8,
    length: usize,
    bank: *const u8,
    bytes: usize,
) -> *mut Vm {
    if code.is_null() || length > PROGRAM || bytes > MOTION || (bytes != 0 && bank.is_null()) {
        return ptr::null_mut();
    }
    catch_unwind(|| {
        let motion = if bytes == 0 {
            &[]
        } else {
            slice::from_raw_parts(bank, bytes)
        };
        Vm::load(slice::from_raw_parts(code, length), motion).map(Box::new)
    })
    .ok()
    .flatten()
    .map_or(ptr::null_mut(), Box::into_raw)
}

#[no_mangle]
pub unsafe extern "C" fn rein_field_frame(
    vm: *mut Vm,
    input: *const u8,
    length: usize,
    output: *mut u8,
    capacity: usize,
) -> bool {
    if vm.is_null() || input.is_null() || output.is_null() || length > RAM || capacity > RAM {
        return false;
    }
    catch_unwind(AssertUnwindSafe(|| {
        (*vm).tick(
            slice::from_raw_parts(input, length),
            slice::from_raw_parts_mut(output, capacity),
        )
    }))
    .ok()
    .flatten()
    .is_some()
}

#[no_mangle]
pub unsafe extern "C" fn rein_field_free(vm: *mut Vm) {
    if !vm.is_null() {
        drop(Box::from_raw(vm));
    }
}

#[no_mangle]
pub unsafe extern "C" fn rein_field_matches(
    data: *const u8,
    length: usize,
    hex: *const u8,
) -> bool {
    if data.is_null() || hex.is_null() || length > 256 * 1024 * 1024 {
        return false;
    }
    let digest = Sha256::digest(slice::from_raw_parts(data, length));
    let alphabet = b"0123456789abcdef";
    slice::from_raw_parts(hex, 64)
        .chunks_exact(2)
        .zip(digest)
        .all(|(s, b)| s[0] == alphabet[(b >> 4) as usize] && s[1] == alphabet[(b & 15) as usize])
}

#[cfg(test)]
mod tests {
    use super::*;
    fn program(body: &str) -> Vec<u8> {
        wat::parse_str(format!(
            r#"(module (memory (export "memory") 1)
            (func (export "field") (param i32) (result i32) {body}))"#
        ))
        .unwrap()
    }

    #[test]
    fn copies_are_bounded_and_isolated() {
        let mut vm = Vm::load(&program("local.get 0 i32.const 128 i32.mul"), &[9]).unwrap();
        let mut out = [9; 4];
        assert!(vm.tick(&[1, 2, 3], &mut out).is_some());
        assert_eq!(out, [0; 4]);
        assert!(vm.tick(&[0; 65537], &mut out).is_none());
        let bad = program(
            "local.get 0 i32.const 2 i32.eq if (result i32) i32.const -1 else i32.const 0 end",
        );
        assert!(Vm::load(&bad, &[]).unwrap().tick(&[], &mut out).is_none());
        assert!(Vm::load(&program("i32.const -1"), &[1]).is_none());
    }

    #[test]
    fn output_size_is_the_hosts_choice() {
        // game-v1 copies 864 output bytes and game-v2 copies 928. The host picks
        // the size from the package tag: an RGH1 frame ending at the top of
        // memory reads cleanly at its own size and fails at the larger one.
        let top = program(
            "local.get 0 i32.const 2 i32.eq if (result i32) i32.const 64672 else i32.const 0 end",
        );
        let mut vm = Vm::load(&top, &[]).unwrap();
        assert!(vm.tick(&[0; 144], &mut [0; 864]).is_some());
        assert!(vm.tick(&[0; 144], &mut [0; 928]).is_none());
        let mut low = Vm::load(&program("i32.const 0"), &[]).unwrap();
        assert!(low.tick(&[0; 152], &mut [0; 928]).is_some());
    }

    #[test]
    fn rejects_imports_traps_and_oversized_allocations() {
        for wat in [
            r#"(module (import "wasi_snapshot_preview1" "fd_read" (func))
             (memory (export "memory") 1) (func (export "field") (param i32) (result i32) i32.const 0))"#,
            r#"(module (memory (export "memory") 257)
             (func (export "field") (param i32) (result i32) i32.const 0))"#,
        ] {
            assert!(Vm::load(&wat::parse_str(wat).unwrap(), &[]).is_none());
        }
        for body in [
            "unreachable",
            "loop br 0 end i32.const 0",
            "i32.const 300 memory.grow",
        ] {
            assert!(Vm::load(&program(body), &[]).is_none());
        }
        let spin = program("local.get 0 i32.const 2 i32.eq if loop br 0 end end i32.const 0");
        assert!(Vm::load(&spin, &[]).unwrap().tick(&[], &mut [0]).is_none());
        assert!(Vm::load(&[0; PROGRAM + 1], &[]).is_none());
    }
}
