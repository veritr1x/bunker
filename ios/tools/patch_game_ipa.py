#!/usr/bin/env python3
"""Patch a game IPA for loopback: lunar-scripts' ios/patch_ipa.py for the Global game,
the same changes at the Japanese game's own addresses for the Japanese one.

Takes lunar-scripts' arguments. The game is told by its code (ios_regions.identify_ipa),
not the file name. The Global game goes through ios/patch_ipa.py exactly as before.
lunar-scripts writes Global addresses without looking at them, so the Japanese game
never goes there: its changes (ios_region_map.JP_GAME) are checked word by word against
the original first, and nothing is written on any other word. The Japanese game has no
Facebook frameworks; its endpoints, including a web address that carries credentials,
are whole metadata literals (android/tools/game_patch.patch_metadata, as for its APK).

unpack_ipa and repack_ipa are this module's, so the browser build can replace them
(web/webbuild.py), as it does lunar-scripts'.
"""

import argparse
import importlib.util
import os
from pathlib import Path
import shutil
import struct
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ios/python"))
sys.path.insert(0, str(ROOT / "android/tools"))
import ios_region_map  # noqa: E402
import ios_regions  # noqa: E402

import game_patch  # noqa: E402

UPSTREAM = ROOT / "upstream/lunar-scripts/ios/patch_ipa.py"


def _upstream():
    spec = importlib.util.spec_from_file_location("patch_ipa", UPSTREAM)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def unpack_ipa(ipa_path, dest_dir):
    _upstream().unpack_ipa(ipa_path, dest_dir)


def repack_ipa(src_dir, out_path):
    _upstream().repack_ipa(src_dir, out_path)


_OWN = {"unpack_ipa": unpack_ipa, "repack_ipa": repack_ipa}


def movz(register, value):
    return struct.pack("<I", 0x52800000 | value << 5 | register)


def jp_game_patches(port):
    """(what, offset, original bytes, replacement bytes) for the Japanese UnityFramework."""
    if not 1 <= port <= 0xFFFF:
        raise ValueError(f"gRPC port must be 1..65535, got {port}")
    replacements = {"port:w0ret": movz(0, port) + struct.pack("<I", 0xD65F03C0), "port:w2": movz(2, port), "port:w20": movz(20, port)}
    patches = []
    for name, offset, original, replacement in ios_region_map.JP_GAME:
        new = replacements.get(replacement) or bytes.fromhex(replacement)
        if len(new) != len(original) // 2:
            raise RuntimeError(f"{name}: the change is not the original's length")
        patches.append((name, offset, bytes.fromhex(original), new))
    return patches


def patch_jp_unity(path, port, log=print):
    """Writes the Japanese game's changes into its UnityFramework where it lies. Each place
    must hold its original (or the change, already made); else nothing is written."""
    patches = jp_game_patches(port)
    with open(path, "r+b") as handle:
        for name, offset, original, new in patches:
            handle.seek(offset)
            found = handle.read(len(original))
            if found not in (original, new):
                raise RuntimeError(f"Unsupported Japanese UnityFramework at 0x{offset:X} ({name}); nothing was changed")
        for name, offset, original, new in patches:
            handle.seek(offset)
            handle.write(new)
            log(f"  {name} @ 0x{offset:X}")
    return len(patches)


def patch_jp_app(app_root, grpc_port, http_port, log=print):
    """The Japanese game's patches, in an unpacked NieR.app."""
    app = Path(app_root)
    metadata = app / "Data/Managed/Metadata/global-metadata.dat"
    # The gRPC port is set in code below; the metadata keeps the host only. The web, master data and
    # resource addresses are loopback URLs on the HTTP port (game_patch adds 8080 to the offset).
    metadata.write_bytes(game_patch.patch_metadata(metadata.read_bytes(), "jp", http_port - 8080))
    log("  game endpoints -> 127.0.0.1")
    _upstream().patch_info_plist(str(app / "Info.plist"))
    return patch_jp_unity(app / ios_regions.UNITY, grpc_port, log)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("ipa", help="The original decrypted 3.7.1 IPA, Global or Japanese")
    p.add_argument("--grpc-addr", required=True, help="host:port of the game server (127.0.0.1 for Bunker)")
    p.add_argument("--http-addr", required=True, help="host:port of the asset server")
    p.add_argument("--auth-host", help="Global game only: the account server, for Facebook sign-in")
    p.add_argument("--output", "-o", default="patched.ipa")
    args = p.parse_args(sys.argv[1:] if argv is None else argv)
    region = ios_regions.identify_ipa(args.ipa)
    if region == "global":
        upstream = _upstream()
        for name, own in _OWN.items():  # the browser build's replacements, if it made any
            if globals()[name] is not own:
                setattr(upstream, name, globals()[name])
        old = sys.argv
        sys.argv = [
            UPSTREAM.name,
            args.ipa,
            "--grpc-addr",
            args.grpc_addr,
            "--http-addr",
            args.http_addr,
            *(("--auth-host", args.auth_host) if args.auth_host else ()),
            "-o",
            args.output,
        ]
        try:
            upstream.main()
        finally:
            sys.argv = old
        return region
    grpc_host, grpc_port = args.grpc_addr.rsplit(":", 1)
    http_host, http_port = args.http_addr.rsplit(":", 1)
    if (grpc_host, http_host) != ("127.0.0.1", "127.0.0.1"):
        sys.exit("The Japanese game is patched for Bunker's own server on 127.0.0.1 only")
    print(f"\n[*] Patching the Japanese game for gRPC={args.grpc_addr}, HTTP={args.http_addr}")
    work = tempfile.mkdtemp(prefix="nier_ipa_")
    try:
        unpack_ipa(args.ipa, work)
        apps = list((Path(work) / "Payload").glob("*.app"))
        if len(apps) != 1:
            sys.exit("[!] Expected one app in Payload/")
        count = patch_jp_app(apps[0], int(grpc_port), int(http_port))
        print(f"    {count} UnityFramework changes")
        repack_ipa(work, args.output)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return region


if __name__ == "__main__":
    main()
