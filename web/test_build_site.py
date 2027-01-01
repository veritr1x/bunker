"""Tests for build_site.py: site files, worker output and the browser builder."""

import ast
import base64
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import zipfile
import zlib
from pathlib import Path

import build_site
import pytest
import webbuild
from game_apk_testlib import BEFORE, CHOSEN, CODE, COMPLETE, DATA, LIBRARIES


@pytest.mark.parametrize("damage", [None, "name", "checksum", "missing", "dependency", "desktop"])
def test_pages_uses_checked_local_python_for_mobile(tmp_path, damage):
    mirror = tmp_path / "mirror"
    mirror.mkdir()
    target = tmp_path / "site/windows/pyodide"
    target.mkdir(parents=True)
    packages = {}
    for name in ("msgpack", "lz4", "pycryptodome", "fonttools"):
        data = name.encode()
        wheel = (mirror if name == "fonttools" else target) / f"{name}-1.0.whl"
        wheel.write_bytes(data)
        packages[name] = {"file_name": wheel.name, "sha256": hashlib.sha256(data).hexdigest(), "depends": []}
    (mirror / "other.whl").write_bytes(b"unrelated")
    font = packages["fonttools"]
    if damage == "name":
        font["file_name"] = "../other.whl"
    elif damage == "checksum":
        font["sha256"] = "0" * 64
    elif damage == "missing":
        (mirror / font["file_name"]).unlink()
    elif damage == "dependency":
        font["depends"] = ["another-package"]
    elif damage == "desktop":
        (target / packages["lz4"]["file_name"]).write_bytes(b"wrong")
    (target / "pyodide-lock.json").write_text(json.dumps({"packages": packages}))
    if damage:
        with pytest.raises((ValueError, FileNotFoundError)):
            build_site.mobile_python(tmp_path / "site", mirror)
        assert not (target / "fonttools-1.0.whl").exists()
    else:
        build_site.mobile_python(tmp_path / "site", mirror)
        assert (target / font["file_name"]).read_bytes() == b"fonttools"
    assert not (target / "other.whl").exists()


def test_android_site_bundle_omits_build_time(tmp_path):
    source = tmp_path / "mobile.apk"
    with zipfile.ZipFile(source, "w") as archive:
        archive.writestr("classes.dex", b"class" * 1024)
        archive.writestr("assets/lunar/original.bin.e", b"private")
    build_site.android_bundle(source, tmp_path / "bundle.zip")
    with zipfile.ZipFile(tmp_path / "bundle.zip") as bundle:
        assert bundle.namelist() == ["classes.dex"]
        entry = bundle.getinfo("classes.dex")
        assert entry.date_time == (1980, 1, 1, 0, 0, 0)
        assert entry.compress_type == zipfile.ZIP_DEFLATED
        assert bundle.read(entry) == b"class" * 1024


def added_paths(source):
    """Folders a file puts on sys.path as Path(__file__).resolve().parents[N] / "name"."""
    folders = [
        source.resolve().parents[node.left.slice.value] / node.right.value
        for node in ast.walk(ast.parse(source.read_text(encoding="utf-8")))
        if (
            isinstance(node, ast.BinOp)
            and isinstance(node.op, ast.Div)
            and isinstance(node.right, ast.Constant)
            and isinstance(node.left, ast.Subscript)
            and isinstance(node.left.value, ast.Attribute)
            and node.left.value.attr == "parents"
            and isinstance(node.left.slice, ast.Constant)
        )
    ]
    return [f for f in folders if f.is_dir()]


LINUX_RELEASE = {
    "reincompVersion": "1.2.3",
    "bunkerVersion": "2.0.6",
    "size": 123,
    "sha256": "b" * 64,
    "asset": "reincomp-linux-jp-x86_64-1.2.3.tar.gz",
}
RELEASE_METADATA = {
    "version": "2.0.6",
    "reincompVersion": "1.2.3",
    "windows": True,
    "windowsRuntime": "a" * 64,
    "linuxRelease": {"reincompVersion": "1.2.3"},
}
BASE_INFO = {
    "windows": True,
    "windowsRuntime": "c" * 64,
    "separateSite": True,
    "reincompVersion": "1.2.3",
    "linuxRelease": LINUX_RELEASE,
}
LINUX_RELEASE_PIN = {
    "reincompVersion": "0.3.1",
    "bunkerVersion": "1.12.23",
    "asset": "reincomp-linux-x86_64-0.3.1.tar.gz",
    "size": 123,
    "sha256": "a" * 64,
}
LINUX_RELEASE_METADATA = {"version": "1.12.23", "reincompVersion": "0.3.1"}


class TestSiteFiles:
    @pytest.mark.parametrize(
        "change",
        [
            pytest.param({"windowsRuntime": "a" * 64}, id="windows-runtime"),
            pytest.param({"windows": False}, id="not-windows"),
            pytest.param({"separateSite": False}, id="not-separate-site"),
            pytest.param({"reincompVersion": "0.0.1"}, id="reincomp-version"),
            pytest.param({"linuxRelease": {**LINUX_RELEASE, "bunkerVersion": "2.0.4"}}, id="linux-bunker-version"),
            pytest.param({"linuxRelease": {**LINUX_RELEASE, "asset": "reincomp-linux-x86_64-1.2.3.tar.gz"}}, id="linux-asset"),
        ],
    )
    def test_published_companion_cannot_substitute_a_different_release(self, change):
        metadata, info = RELEASE_METADATA, BASE_INFO
        assert build_site.published_jp({**info, "url": "invalid"}, metadata) == info
        with pytest.raises(ValueError, match=r"published Japanese desktop site|Linux release must match"):
            build_site.published_jp({**info, **change}, metadata)

    @pytest.mark.parametrize(
        ("key", "value"),
        [
            pytest.param("sha256", "bad", id="sha256"),
            pytest.param("size", 0, id="size"),
            pytest.param("asset", "../other", id="asset"),
            pytest.param("bunkerVersion", "1.12.22", id="bunker-version"),
            pytest.param("reincompVersion", "0.3.0", id="reincomp-version"),
        ],
    )
    def test_linux_release_matches_the_browser_kit(self, tmp_path, key, value):
        pin = LINUX_RELEASE_PIN
        metadata = LINUX_RELEASE_METADATA
        path = tmp_path / "linux-release.json"
        path.write_text(json.dumps(pin))
        assert build_site.linux_release(path, metadata) == pin
        path.write_text(json.dumps({**pin, key: value}))
        with pytest.raises(ValueError, match="Linux release must match"):
            build_site.linux_release(path, metadata)

    def test_windows_compiler_requires_complete_verified_kit(self, tmp_path):
        root = tmp_path
        kit, target = root / "kit", root / "site"
        files = {}
        for name in build_site.WINDOWS_FILES:
            path = kit / name
            path.parent.mkdir(parents=True, exist_ok=True)
            data = {
                "game-plan.json": json.dumps({"apkSHA256": build_site.DESKTOP_APKS["global"]}).encode(),
                "link/runtime-link.json": b"{}",
            }.get(name, name.encode())
            path.write_bytes(data)
            files[name] = hashlib.sha256(data).hexdigest()
        manifest = kit / "kit.json"
        manifest.write_text(json.dumps({"format": 1, "files": {"compiler.mjs": files["compiler.mjs"]}}))
        with pytest.raises(ValueError, match="Incomplete"):
            build_site.windows_bundle(kit, target, "1.2.3")
        manifest.write_text(json.dumps({"format": 1, "bunkerVersion": "1.2.3", "files": files}))
        with pytest.raises(ValueError, match=r"Bunker 1\.2\.4"):
            build_site.windows_bundle(kit, target, "1.2.4")
        assert build_site.windows_bundle(kit, target, "1.2.3") is None
        info = json.loads(manifest.read_bytes())
        info["reincompVersion"] = "invalid"
        manifest.write_text(json.dumps(info))
        with pytest.raises(ValueError, match="reincomp"):
            build_site.windows_bundle(kit, target, "1.2.3")
        info["reincompVersion"] = "0.2.6"
        manifest.write_text(json.dumps(info))
        assert build_site.windows_bundle(kit, target, "1.2.3") == "0.2.6"
        assert (target / "coff.wasm").read_bytes() == b"coff.wasm"
        compact = root / "published"
        build_site.windows_bundle(kit, compact, "1.2.3", prepared_only=True)
        assert not (compact / "coff.wasm").exists()
        assert (compact / "compiler.mjs").is_file()
        assert (compact / "player.part01").is_file()
        assert (compact / "pyodide/pyodide.asm.wasm").is_file()
        with pytest.raises(ValueError, match="prepared Windows runtime"):
            build_site.desktop_release(root / "no-runtime", "1.2.3", kit, pages=True)
        release = build_site.desktop_release(root / "legacy", "1.2.3", kit)
        assert "windowsFirstLaunch" not in release
        with pytest.raises(ValueError, match="offline compiler"):
            build_site.desktop_release(root / "missing", "1.2.3", kit, first_launch=True)
        info["firstLaunchCompiler"] = {"parts": ["compiler.part01"], "members": ["game/compiler/node.exe"]}
        (kit / "compiler.part01").write_bytes(b"compiler")
        info["files"]["compiler.part01"] = hashlib.sha256(b"compiler").hexdigest()
        manifest.write_text(json.dumps(info))
        with pytest.raises(ValueError, match="explicitly select"):
            build_site.desktop_release(root / "implicit", "1.2.3", kit)
        release = build_site.desktop_release(root / "local", "1.2.3", kit, first_launch=True)
        assert release["windowsFirstLaunch"]
        assert "windowsRuntime" not in release
        assert (root / "local/windows/compiler.part01").read_bytes() == b"compiler"
        (kit / "coff.wasm").write_bytes(b"changed")
        with pytest.raises(ValueError, match="does not match"):
            build_site.windows_bundle(kit, compact, "1.2.3", prepared_only=True)
        with pytest.raises(ValueError, match="does not match"):
            build_site.windows_bundle(kit, target, "1.2.3")

    def test_japanese_release_keeps_its_own_kit_and_linux_pin(self, tmp_path):
        kit, out = tmp_path / "jp", tmp_path / "site"
        files = {}
        for name in build_site.WINDOWS_FILES:
            path = kit / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(name.encode())
            files[name] = hashlib.sha256(path.read_bytes()).hexdigest()

        def write_kit(guest, master="jp"):
            filename, digest = build_site.DESKTOP_MASTERS[master]
            for name, data in (
                (
                    "game-plan.json",
                    {"region": "jp", "apkSHA256": build_site.DESKTOP_APKS[guest], "masterName": filename, "masterSHA256": digest},
                ),
                ("link/runtime-link.json", {"region": "jp"}),
            ):
                (kit / name).write_text(json.dumps(data))
                files[name] = hashlib.sha256((kit / name).read_bytes()).hexdigest()
            (kit / "kit.json").write_text(
                json.dumps({"format": 1, "region": "jp", "files": files, "bunkerVersion": "2.0.5", "reincompVersion": "1.0.4"})
            )

        write_kit("global")
        with pytest.raises(ValueError, match="Game plan"):
            build_site.desktop_release(out, "2.0.5", kit, region="jp")
        write_kit("jp", "global")
        with pytest.raises(ValueError, match="Wrong master"):
            build_site.desktop_release(out, "2.0.5", kit, region="jp")
        write_kit("jp")
        with pytest.raises(ValueError, match="global desktop kit"):
            build_site.desktop_release(out, "2.0.5", kit)
        linux = tmp_path / "linux-jp-release.json"
        pin = {
            "reincompVersion": "1.0.4",
            "bunkerVersion": "2.0.5",
            "size": 123,
            "sha256": "a" * 64,
            "asset": "reincomp-linux-jp-x86_64-1.0.4.tar.gz",
        }
        linux.write_text(json.dumps(pin))
        result = build_site.desktop_release(out, "2.0.5", kit, linux=linux, region="jp")
        assert result == {"windows": True, "reincompVersion": "1.0.4", "linuxRelease": pin}
        assert (out / "windows-jp/kit.json").read_bytes() == (kit / "kit.json").read_bytes()
        assert not (out / "windows").exists()
        pin["asset"] = "reincomp-linux-x86_64-1.0.4.tar.gz"
        linux.write_text(json.dumps(pin))
        with pytest.raises(ValueError, match="must match"):
            build_site.desktop_release(out, "2.0.5", kit, linux=linux, region="jp")
        for name in ("runtime/fake", "kit.json", "game.db", "original.pak"):
            files[name] = "a" * 64
            write_kit("jp")
            with pytest.raises(ValueError, match="Unexpected file"):
                build_site.desktop_release(out, "2.0.5", kit, region="jp")
            del files[name]

    def test_check_output_scans_both_site_layouts(self, tmp_path):
        for name in ("bunker", "reincomp"):
            root = tmp_path / name
            root.mkdir()
            with zipfile.ZipFile(root / "pack.zip", "w") as entry:
                entry.writestr("release/20240405123139.bin.e", b"private")
            with pytest.raises(SystemExit, match="master data"):
                build_site.check_output(root)

    @pytest.mark.parametrize("region", ["global", "jp"])
    def test_dual_runtime_stages_only_its_half_of_the_shared_tools(self, tmp_path, region):
        kit = tmp_path / "kit"
        runtime = tmp_path / "runtime"
        runtime.mkdir()
        master, sha = build_site.DESKTOP_MASTERS[region]
        plan = {"region": region, "apkSHA256": build_site.DESKTOP_APKS[region], "masterName": master, "masterSHA256": sha}
        special = {"game-plan.json": json.dumps(plan), "link/runtime-link.json": json.dumps({"region": region})}
        parts = ["compiler.common01", "compiler.common02", "compiler.part01"]
        files = {}
        for name in (*build_site.WINDOWS_FILES, *parts):
            path = kit / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(special.get(name, name).encode())
            files[name] = hashlib.sha256(path.read_bytes()).hexdigest()
        manifest = json.dumps(
            {
                "format": 1,
                "region": region,
                "bunkerVersion": "1.2.3",
                "preparedRuntimeFormat": 1,
                "files": files,
                "firstLaunchCompiler": {"parts": parts, "exeSHA256": "b" * 64},
            }
        ).encode()
        (kit / "kit.json").write_bytes(manifest)
        (runtime / "runtime.part001").write_bytes(b"runtime")
        (runtime / "runtime.json").write_text(
            json.dumps(
                {
                    "format": 1,
                    "kitSHA256": hashlib.sha256(manifest).hexdigest(),
                    "size": 1,
                    "chunks": ["a" * 64],
                    "parts": [{"size": 7, "sha256": hashlib.sha256(b"runtime").hexdigest()}],
                }
            )
        )
        out = tmp_path / "pages"
        release = build_site.desktop_release(out, "1.2.3", kit, runtime, region=region, pages=True)
        assert release["windowsLocal"] is True
        assert release["windowsRuntime"] == hashlib.sha256((runtime / "runtime.json").read_bytes()).hexdigest()
        built = out / ("windows-jp" if region == "jp" else "windows")
        assert (built / "compiler.common01").exists() == (region == "global")
        assert (built / "compiler.common02").exists() == (region == "jp")
        assert (built / "compiler.part01").is_file()
        (kit / "compiler.common02").write_bytes(b"corrupt")
        with pytest.raises(ValueError, match="does not match its manifest"):
            build_site.desktop_release(tmp_path / "bad", "1.2.3", kit, runtime, region=region, pages=True)

    def test_prepared_runtime_requires_matching_kit_and_intact_parts(self, tmp_path):
        root = tmp_path
        kit, pack = root / "kit", root / "pack"
        kit.mkdir()
        pack.mkdir()
        kit_file = kit / "kit.json"
        kit_file.write_bytes(b'{"format":1}')
        data = b"example stored bytes"
        digest = hashlib.sha256(data).hexdigest()
        part = pack / "runtime.part001"
        part.write_bytes(data)
        manifest = {"format": 1, "kitSHA256": "0" * 64, "size": 1, "chunks": [digest], "parts": [{"size": len(data), "sha256": digest}]}
        metadata = pack / "runtime.json"
        metadata.write_text(json.dumps(manifest))
        with pytest.raises(ValueError, match="support"):
            build_site.prepared_windows_runtime(pack, kit, root)
        kit_file.write_bytes(b'{"format":1,"preparedRuntimeFormat":1}')
        with pytest.raises(ValueError, match="different Windows kit"):
            build_site.prepared_windows_runtime(pack, kit, root)
        manifest["kitSHA256"] = hashlib.sha256(kit_file.read_bytes()).hexdigest()
        metadata.write_text(json.dumps(manifest))
        target = root / "ok"
        target.mkdir()
        assert build_site.prepared_windows_runtime(pack, kit, target) == hashlib.sha256(metadata.read_bytes()).hexdigest()
        assert (target / "runtime" / part.name).read_bytes() == data
        part.write_bytes(bytes(len(data)))
        with pytest.raises(ValueError, match="runtime part 1"):
            build_site.prepared_windows_runtime(pack, kit, root)

    def test_notice_parts_preserve_the_archive_and_fit_the_limit(self, tmp_path):
        source = tmp_path / "source.zip"
        with zipfile.ZipFile(source, "w") as archive:
            archive.writestr("notices/notices.json", b"[]" * 100)
        for limit in (64, source.stat().st_size):
            out = tmp_path / str(limit)
            build_site.notice_bundle(source, out, part_size=limit)
            manifest = json.loads((out / "notices.json").read_text(encoding="utf-8"))
            chunks = [(out / name).read_bytes() for name in manifest["parts"]]
            assert all(len(chunk) <= limit for chunk in chunks)
            assert b"".join(chunks) == source.read_bytes()
            assert manifest["size"] == source.stat().st_size
            assert manifest["sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
            if limit == source.stat().st_size:
                assert manifest["parts"] == ["notices.zip"]

    def test_split_notices_cannot_publish_master_data(self, tmp_path):
        source = tmp_path / "source.zip"
        with zipfile.ZipFile(source, "w") as archive:
            archive.writestr("private/master.bin.e", b"private")
        with pytest.raises(SystemExit, match="master data"):
            build_site.notice_bundle(source, tmp_path / "out", part_size=16)

    def test_every_local_import_is_published(self):
        published = {path for path in build_site.PYTHON if path.endswith(".py")}
        missing = []
        for path in sorted(published):
            folders = [(build_site.ROOT / path).parent, *added_paths(build_site.ROOT / path)]
            for node in ast.walk(ast.parse((build_site.ROOT / path).read_text(encoding="utf-8"))):
                if isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                    names = [node.module]
                else:
                    continue
                for name in names:
                    module = next((f / (name.split(".")[0] + ".py") for f in folders if (f / (name.split(".")[0] + ".py")).exists()), None)
                    if module:
                        relative = module.relative_to(build_site.ROOT).as_posix()
                        if relative not in published:
                            missing.append(f"{path} imports {relative}")
        assert missing == []


class TestLunarTearLicence:
    def test_repo_licence_path_serves_lunar_tears(self):
        # Release tags up to 1.12.23 read /repo/LICENSE as Lunar Tear's licence: never Bunker's.
        assert "LICENSE" in build_site.PYTHON
        assert "upstream/lunar-tear/LICENSE" in build_site.PYTHON
        assert build_site.SOURCES["LICENSE"] == "upstream/lunar-tear/LICENSE"
        upstream = (build_site.ROOT / "upstream/lunar-tear/LICENSE").read_bytes()
        assert b"Ilya Groshev" in upstream


class TestFonts:
    def test_fonts_are_published(self):
        # game_fonts.py reads fonts/noto/ next to the repo's other files (/repo in the browser).
        published = set(build_site.PYTHON)
        assert "android/tools/game_fonts.py" in published
        noto = sorted(p.relative_to(build_site.ROOT).as_posix() for p in (build_site.ROOT / "fonts/noto").iterdir())
        assert "fonts/noto/OFL.txt" in noto
        assert [p for p in noto if p not in published] == []

    def test_worker_loads_fonttools(self):
        worker = (build_site.ROOT / "web/worker.js").read_text(encoding="utf-8")
        load = next(line for line in worker.splitlines() if "loadPackage(" in line)
        assert '"fonttools"' in load


class TestWorkerFetch:
    def test_worker_revalidates_what_it_downloads(self):
        # A release must not run with Python files or bundles a browser cached from the last one.
        worker = (build_site.ROOT / "web/worker.js").read_text(encoding="utf-8")
        fetches = [line for line in worker.splitlines() if "await fetch(" in line]
        assert fetches
        assert [line for line in fetches if 'cache: "no-cache"' not in line] == []


MESSAGES = {
    (
        "appId",
        "android",
    ): "The App ID must be at least two parts separated by dots, each starting with a letter "
    "and using only letters, digits and _ (Android).",
    ("appId", "ios"): "The App ID must be at least two parts separated by dots, using only letters, digits and - (iOS).",
    ("appId", "long"): "The App ID is too long.",
    ("appId", "game"): "That is the game's own ID: leave the field empty for it.",
    ("appName", None): "The name must be 30 characters or fewer, without control characters.",
}
PORT_WARNING = (
    "With port offset 0 this copy uses the same ports as the other: only one can run at a time. Stop the other "
    "copy's server before opening this one, or give this copy its own offset (for example 10000)."
)
HERE = Path(__file__).resolve().parent
IDENTITY_CASES = json.loads((HERE / "app_identity_cases.json").read_text(encoding="utf-8"))


def _identity_case_id(index, case):
    outcome = "ok" if case["ok"] else f"error-{case['field']}"
    if case.get("warn"):
        outcome = f"{outcome}-{case['warn']}"
    return f"{index:02d}-{case['platform']}-{outcome}"


IDENTITY_CASE_PARAMS = [pytest.param((index, case), id=_identity_case_id(index, case)) for index, case in enumerate(IDENTITY_CASES)]


def expected_messages(case):
    if case["field"] != "appId":
        return {MESSAGES[(case["field"], None)]}
    return {MESSAGES[("appId", case["platform"])], MESSAGES[("appId", "long")], MESSAGES[("appId", "game")]}


def stored_game():
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_STORED) as z:
        z.writestr("classes.dex", b"dex\n035\0" + bytes(120))
        z.writestr("lib/arm64-v8a/libil2cpp.so", b"ELF" + bytes(4000))
    return bytearray(data.getvalue())


@pytest.fixture
def game_file(tmp_path):
    def build(game_bytes):
        game = tmp_path / "game.apk"
        game.write_bytes(game_bytes)
        return webbuild, game

    return build


class TestDamagedGame:
    """A game file damaged on its way to the device gets a sentence, not a zipfile traceback."""

    def test_a_bad_crc_in_the_game_names_the_entry(self, game_file):
        raw = stored_game()
        raw[raw.index(b"ELF") + 100] = 1  # one byte of the library changed
        webbuild, game = game_file(bytes(raw))
        with pytest.raises(ValueError, match="game APK is damaged") as caught, webbuild._reading_game(game), zipfile.ZipFile(game) as z:
            z.read("lib/arm64-v8a/libil2cpp.so")
        assert "game APK is damaged (lib/arm64-v8a/libil2cpp.so does not match its checksum)" in str(caught.value)

    def test_a_game_that_is_not_a_zip(self, game_file):
        webbuild, game = game_file(bytes(stored_game())[:-200])
        with pytest.raises(ValueError, match="game APK is damaged") as caught, webbuild._reading_game(game):
            zipfile.ZipFile(game)
        assert "game APK is damaged:" in str(caught.value)

    def test_a_damaged_bundle_is_not_blamed_on_the_game(self, game_file):
        webbuild, game = game_file(bytes(stored_game()))
        with pytest.raises(zipfile.BadZipFile), webbuild._reading_game(game):
            raise zipfile.BadZipFile("Bad CRC-32 for file 'assets/launcher.bin'")


@pytest.fixture(scope="module")
def chosen_games(tmp_path_factory):
    """What the page makes of the files chosen as the game: the APK's bytes, or a message."""
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    folder = tmp_path_factory.mktemp("chosen")
    (folder / "complete.apk").write_bytes(COMPLETE)
    (folder / "missing").write_bytes(make_originals().missing(folder / "complete.apk"))
    for number, files in enumerate(CHOSEN.values()):
        for index, data in enumerate(files):
            (folder / f"{number}-{index}").write_bytes(data)
    script = """
        const fs = require("fs"), [module, folder, regions, counts] = process.argv.slice(1);
        const read = (name) => new Blob([fs.readFileSync(folder + "/" + name)]).arrayBuffer();
        import(module).then(async ({ gameApk }) => {
          const results = [];
          for (const [number, count] of JSON.parse(counts).entries()) {
            const files = await Promise.all([...Array(count).keys()].map(async (i) => new File([await read(`${number}-${i}`)], `chosen-${i}`)));
            const { file, error } = await gameApk(files, { regions: JSON.parse(regions), missing: () => read("missing") });
            results.push(error ?? Buffer.from(await file.arrayBuffer()).toString("base64"));
          }
          console.log(JSON.stringify(results));
        });"""
    regions = {"global": {DATA: 1, CODE: 1}, "jp": {DATA: zlib.crc32(BEFORE[1][1]), CODE: zlib.crc32(LIBRARIES[0][1])}}
    arguments = [(HERE / "game-apk.js").as_uri(), str(folder), json.dumps(regions), json.dumps([len(files) for files in CHOSEN.values()])]
    out = subprocess.run(  # noqa: S603 - a fixed script with files made here
        ["node", "-e", script, *arguments],  # noqa: S607
        capture_output=True,
        encoding="utf-8",
        check=True,
    )
    return dict(zip(CHOSEN, json.loads(out.stdout), strict=True))


def make_originals():
    spec = importlib.util.spec_from_file_location("make_originals", HERE / "originals/make.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestChosenGame:
    """Most downloads of the game hold the two parts that Google Play installs; the page makes the complete APK from them."""

    @pytest.mark.parametrize("name", list(CHOSEN)[:7])
    def test_gives_the_complete_apk_byte_for_byte(self, chosen_games, name):
        assert base64.b64decode(chosen_games[name]) == COMPLETE

    @pytest.mark.parametrize(
        ("name", "message"),
        [
            ("only the arm64 part", "This is only one part of the game."),
            ("only the base part", "This is only one part of the game."),
            ("an .apkm without the arm64 part", "This is only one part of the game."),
            ("parts of two versions", "These parts do not belong together"),
            ("a part cut short", "chosen-0 is damaged."),
            ("an .apkm cut short", "chosen-0 is damaged."),
            ("an .apkm with a part of the wrong size", "chosen-0 could not be unpacked."),
            ("another APK", "The game is not in this file."),
            ("another file", "The game is not in this file."),
        ],
    )
    def test_says_what_to_choose_instead(self, chosen_games, name, message):
        assert chosen_games[name].startswith(message)

    @pytest.mark.parametrize("region", ["global", "jp"])
    def test_the_missing_pieces_are_a_manifest_and_a_signature(self, region):
        data = (HERE / f"originals/{region}.bin").read_bytes()
        line = len(data) - 46 - len("AndroidManifest.xml")
        assert data[:4] == b"PK\3\4" and data[line : line + 4] == b"PK\1\2" and data.endswith(b"AndroidManifest.xml")
        assert data[line - 16 : line] == b"APK Sig Block 42"
        assert data[4:28] == data[line + 6 : line + 30]  # The manifest and its line in the list belong together.

    @pytest.mark.parametrize("region", ["global", "jp"])
    def test_the_missing_pieces_come_from_the_original(self, region):
        original = os.environ.get(f"BUNKER_{region.upper()}_APK")
        if not original:
            pytest.skip("needs the original APK (docs/ANDROID-REGIONS.md)")
        assert make_originals().missing(original) == (HERE / f"originals/{region}.bin").read_bytes()

    def test_every_android_and_pc_build_gets_the_complete_apk(self):
        app = (HERE / "app.js").read_text(encoding="utf-8")
        assert 'game = ios ? $("game").files[0] : chosenGame().file' in app
        assert 'id === "game" ? chosenGame() : ' in app

    def test_the_published_page_has_everything_it_loads(self):
        """The page comes from main, but the rest of the site from the release: main must bring what the page needs."""
        app, site = (HERE / "app.js").read_text(encoding="utf-8"), (HERE / "build_site.py").read_text(encoding="utf-8")
        published = re.search(
            r"cp -r \.publisher/web/\{(.+?)\} web/", (HERE.parent / ".github/workflows/pages.yml").read_text(encoding="utf-8")
        )
        names = published[1].split(",")
        for name in ["app.js", "worker.js", *re.findall(r'from "\./(.+?)"', app)]:
            assert name in names and f'"{name}"' in site
        assert "originals" in names and 'ROOT / "web/originals"' in site


@pytest.fixture(scope="module")
def js_identity_results():
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    script = (
        "const {checkAppIdentity}=require(process.argv[1]); const cases=require(process.argv[2]);"
        "console.log(JSON.stringify(cases.map(c=>checkAppIdentity(c.platform,c.appId,c.appName,c.portOffset))))"
    )
    out = subprocess.run(  # noqa: S603
        ["node", "-e", script, str(HERE / "app_identity.js"), str(HERE / "app_identity_cases.json")],  # noqa: S607
        capture_output=True,
        encoding="utf-8",
        check=True,
    ).stdout
    return json.loads(out)


class TestAppIdentity:
    @pytest.mark.parametrize("identity_case", IDENTITY_CASE_PARAMS)
    def test_app_identity_python_matches_cases(self, identity_case):
        case = identity_case[1]
        args = (case["platform"], case["appId"], case["appName"], case["portOffset"])
        if case["ok"]:
            warnings = []
            app_id, app_name = webbuild.check_app_identity(*args, log=warnings.append)
            assert app_id == (case["appId"].strip() or None)
            assert app_name == (case["appName"].strip() or None)
            assert warnings == ([PORT_WARNING] if case.get("warn") == "portOffset" else [])
        else:
            expected = "|".join(re.escape(message) for message in sorted(expected_messages(case)))
            with pytest.raises(ValueError, match=expected) as caught:
                webbuild.check_app_identity(*args)
            assert str(caught.value) in expected_messages(case)

    @pytest.mark.parametrize("identity_case", IDENTITY_CASE_PARAMS)
    def test_app_identity_js_matches_cases(self, identity_case, js_identity_results):
        index, case = identity_case
        result = js_identity_results[index]
        if case["ok"]:
            assert result["errors"] == {}
            assert result["warnings"].get("portOffset") == (PORT_WARNING if case.get("warn") == "portOffset" else None)
            assert result["appId"] == (case["appId"].strip() or None)
            assert result["appName"] == (case["appName"].strip() or None)
        else:
            assert list(result["errors"]) == [case["field"]]
            assert result["errors"][case["field"]] in expected_messages(case)

    def test_app_identity_messages_are_the_same_in_both(self):
        python, js = (HERE / "webbuild.py").read_text(encoding="utf-8"), (HERE / "app_identity.js").read_text(encoding="utf-8")
        for message in MESSAGES.values():
            assert message in python
            assert message in js
        assert webbuild.PORT_WARNING == PORT_WARNING
        assert PORT_WARNING in js

    def test_page_has_second_copy_fields(self):
        page = (HERE / "index.html").read_text(encoding="utf-8")
        for needle in (
            'id="app-id"',
            'id="app-name"',
            'maxlength="30"',
            "EXPERIMENTAL :: CUSTOM NAME",
            'id="app-id-error"',
            'id="app-name-error"',
            'id="port-offset-error"',
        ):
            assert needle in page

    def test_field_messages_are_announced_politely_and_only_when_they_change(self):
        page, app = (HERE / "index.html").read_text(encoding="utf-8"), (HERE / "app.js").read_text(encoding="utf-8")
        assert 'class="field-error" id="app-id-error" role="alert"' not in page
        for field in ("app-id", "app-name", "port-offset"):
            assert re.search(f'class="field-error" id="{field}-error" aria-live="polite"', page)
        assert "if (box.textContent !== message) box.textContent = message;" in app

    def test_worker_passes_app_identity(self):
        worker = (HERE / "worker.js").read_text(encoding="utf-8")
        assert re.search(r"const \{[^}]*appId = null, appName = null[^}]*\} = data", worker)
        assert "handOver, log, portOffset, notices, appId, appName);" in worker
        assert worker.count("portOffset, notices, appId, appName") == 2
        app = (HERE / "app.js").read_text(encoding="utf-8")
        assert "checkAppIdentity(" in app
        assert re.search(r"worker\.postMessage\(\{[^}]*appId[^}]*appName", app)

    def test_builds_refuse_a_bad_identity_before_work(self):
        with pytest.raises(ValueError, match=r"\(Android\)") as caught:
            webbuild.build_android("missing.apk", "m", "c", "o", port_offset=10000, notices="n", app_id="bad")
        assert "(Android)" in str(caught.value)
        with pytest.raises(ValueError, match=r"\(iOS\)") as caught:
            webbuild.build_ios("missing.ipa", "m", "f", "p", "o", port_offset=10000, app_id="com.example.nier_2")
        assert "(iOS)" in str(caught.value)

    def test_app_identity_js_is_published(self):
        assert '"app_identity.js"' in (HERE / "build_site.py").read_text(encoding="utf-8")
        page = (HERE / "index.html").read_text(encoding="utf-8")
        assert page.index('<script src="app_identity.js"></script>') < page.index('<script type="module" src="app.js"></script>')

    def test_linux_play_script_starts_the_launcher(self):
        script = (HERE / "linux-play.sh").read_text(encoding="utf-8")
        # The launcher's update fills in the same three marks and checks the same lines.
        for mark in ("@ASSET@", "@VERSION@", "@SHA256@"):
            assert script.count(mark) == 1
        assert script.startswith("#!/usr/bin/env bash\n")
        assert script.rstrip().endswith('exec "$runtime/launcher" "$@"')
        assert "web_launch.py" not in script
        if bash := shutil.which("bash"):
            subprocess.run([bash, "-n"], input=script.encode(), check=True)  # noqa: S603

    def test_linux_download_keeps_the_original_master(self):
        worker = (HERE / "linux-worker.js").read_text(encoding="utf-8")
        assert '["original-master.bin.e", data.master, 0o644]' in worker
        assert "[masterName, master, 0o644]" in worker
        profiles = (HERE / "desktop-inputs.js").read_text(encoding="utf-8")
        for name in ("20240404193219.bin.e", "20240405123139.bin.e"):
            assert f'masterName: "{name}"' in profiles
