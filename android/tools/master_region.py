"""Which game's master data a .bin.e is, by its contents: Global's (20240404193219.bin.e) or
Japan's (20240405123139.bin.e). A browser names a second download "20240405123139.bin (1).e",
so the name says nothing.

The rule is the server's (overlays/server/internal/service/bunker_region_test.go): login
bonus 2 is each game's launch bonus, Japan's ending 2021-03-31, Global's opening in July 2021.
"""
import argparse

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# The prepared copy (scripts/prepare.py) is the one the browser builder carries; the submodule's otherwise.
PATCHERS = (
    ROOT / "android/app/src/main/python/patcher/patch_masterdata.py",
    ROOT / "upstream/lunar-tear-masterdata-patcher/patch_masterdata.py",
)
JAPANESE_LAUNCH_END = 1617235200000  # 2021-04-01 00:00 UTC, in ms
MASTERS = {"global": "20240404193219.bin.e", "jp": "20240405123139.bin.e"}


def _patcher():
    path = next(p for p in PATCHERS if p.is_file())
    spec = importlib.util.spec_from_file_location("patch_masterdata", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def master_region(data):
    """ "global" or "jp" for master data (the .bin.e's bytes); None when it can't be read as master data."""
    try:
        import msgpack  # noqa: PLC0415 - optional decoder inside guarded try block
        from Crypto.Cipher import AES  # noqa: PLC0415 - optional decoder inside guarded try block
        from Crypto.Util.Padding import unpad  # noqa: PLC0415 - optional decoder inside guarded try block

        patcher = _patcher()
        plain = unpad(
            AES.new(bytes.fromhex(patcher.DEFAULT_KEY), AES.MODE_CBC, bytes.fromhex(patcher.DEFAULT_IV)).decrypt(data), AES.block_size
        )
        try:
            toc, blob = msgpack.unpackb(plain, raw=False, strict_map_key=False), b""
        except msgpack.ExtraData as extra:
            toc, blob = extra.unpacked, extra.extra
        rows = patcher._load_decoded_table(toc, blob, "m_login_bonus") or []
    except Exception:  # not master data (the caller's own check refuses it), or no tools to read it
        return None
    for row in rows:
        if row[0] == 2:
            return "jp" if row[4] < JAPANESE_LAUNCH_END else "global"
    return None


def pairing_warning(game_region, data, game_label):
    """A warning when the master data is the other game's, else None."""
    region = master_region(data)
    if region is None or region == game_region:
        return None
    return (
        f"The {game_label} game takes {MASTERS[game_region]}, but this master data is "
        f"{MASTERS[region]}: the game can show 'unknown' in menus and miss content. "
        f"Build again with {MASTERS[game_region]} unless you mean to mix them."
    )


def main(argv=None):

    p = argparse.ArgumentParser(description="Warns when master data is the other game's.")
    p.add_argument("--game", choices=sorted(MASTERS), required=True, help="the game being built")
    p.add_argument("--label", default=None, help="the game's name in the warning")
    p.add_argument("master", type=Path)
    args = p.parse_args(argv)
    warning = pairing_warning(args.game, args.master.read_bytes(), args.label or {"global": "Global", "jp": "Japanese"}[args.game])
    if warning:
        print("Warning: " + warning)


if __name__ == "__main__":
    main()
