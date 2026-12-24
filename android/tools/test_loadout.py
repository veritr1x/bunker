"""The Global ARM64 Loadout loader. BUNKER_GLOBAL_APK optionally checks the real call site."""

import os
import re
import shutil
import struct
import subprocess
import tempfile
import zipfile
from pathlib import Path

import game_patch
import pytest

CPP = Path(__file__).resolve().parents[1] / "app/src/main/cpp"
CC = shutil.which("cc") or shutil.which("gcc")


class TestLoadout:
    @pytest.mark.skipif(not CC, reason="needs a C compiler")
    def test_only_exact_top_screen_uses_one_typed_lookup(self):
        program = r"""
#include <assert.h>
#include <string.h>
#include "menu_fixes.h"
int bunker_game_japanese;
static struct { uint8_t header[16]; int32_t length; uint16_t text[96]; } path;
static int type, prefab, calls;
static void *result;
static void *load(void *name, void *kind, void *method) {
    assert(name == &path && kind == &type && !method);
    calls++;
    return result;
}
static void *lookup(void) { return loadout_try_prefab((uint8_t *)&path, &type, load); }
int main(void) {
    const char *names[] = {
        "2D/Prefab/HeadUpDisplay/outgame/organization/screen/organization_top",
        "2D/Prefab/HeadUpDisplay/outgame/organization/screen/organization_detail"
    };
    for (int i = 0; i < 2; i++) {
        path.length = (int32_t)strlen(names[i]);
        for (int j = 0; j < path.length; j++) path.text[j] = names[i][j];
        path.text[path.length] = 'X';  // IL2CPP length is authoritative.
        calls = 0;
        result = &prefab;
        // Detail must stay asynchronous, including from the field Loadout.
        assert(lookup() == (i == 0 ? &prefab : NULL));
        assert(calls == (i == 0 ? 1 : 0));
        result = NULL;
        assert(!lookup() && calls == (i == 0 ? 2 : 0));  // original request
        assert(!loadout_try_prefab(NULL, &type, load));
        assert(!loadout_try_prefab((uint8_t *)&path, NULL, load));
        path.length++;
        assert(!lookup());
        path.length -= 2;
        assert(!lookup());
        path.length++;
        path.text[path.length - 1] = 'x';
        assert(!lookup());
        path.text[path.length - 1] = names[i][path.length - 1];
        path.text[0] |= 0x100;
        assert(!lookup());
        path.length = -1;
        assert(!lookup() && calls == (i == 0 ? 2 : 0));
    }
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            main, exe = Path(tmp) / "main.c", Path(tmp) / "loadout.exe"
            main.write_text(program)
            subprocess.run(  # noqa: S603 - fixed argv of local C test build
                [CC, "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", CPP, main, CPP / "menu_fixes.c", "-o", exe],
                check=True,
            )
            subprocess.run([exe], check=True)  # noqa: S603

    @pytest.mark.skipif(not os.environ.get("BUNKER_GLOBAL_APK"), reason="set BUNKER_GLOBAL_APK")
    def test_global_loader_instructions(self):
        source = (CPP / "display_patch.c").read_text().split("static int hook_loadout(", 1)[1].split("\n}", 1)[0]
        assert "if (bunker_game_japanese) return 0;" in source
        rvas = {name: int(rva, 16) for name, rva in re.findall(r"(k\w+) = (0x[0-9A-F]+)", source)}
        with zipfile.ZipFile(os.environ["BUNKER_GLOBAL_APK"]) as apk:
            lib = apk.read(game_patch.LIB)
        for name, address in [("request", rvas["kRequest"]), ("loaded", rvas["kLoaded"] - 12), ("load", rvas["kLoad"])]:
            words = re.search(rf"uint32_t {name}\[\d*\] = \{{([^}}]+)\}}", source)[1]
            encoded = b"".join(struct.pack("<I", int(w, 16)) for w in re.findall(r"0x[0-9a-f]+", words))
            assert len(encoded) >= 16
            offset = game_patch.elf_offset(lib, address, len(encoded))
            assert lib[offset : offset + len(encoded)] == encoded, name
        # The fallback must call exactly the original BL target.
        call = rvas["kRequest"] + 8
        (word,) = struct.unpack_from("<I", lib, game_patch.elf_offset(lib, call, 4))
        assert word == 0x94000000 | ((rvas["kLoadAsync"] - call) // 4)
