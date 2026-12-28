"""Build the optional story rewind extension on Bunker's pinned plain Lunar Tear."""

import argparse
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from prepare import ROOT, export


def run(tool, *args, cwd, output=False):
    """Run a build tool from the local toolchain without a shell."""
    path = shutil.which(tool)
    if path is None:
        raise FileNotFoundError(f"Install {tool} and add it to PATH")
    return subprocess.run(  # noqa: S603 - project build commands, resolved tools
        [path, *args], cwd=cwd, check=True, stdout=subprocess.PIPE if output else None, text=True
    ).stdout


def stage(directory: Path):
    """Keep the original server's content, rules and accounts. Only add story rewind."""
    pin = json.loads((ROOT / "upstream.lock.json").read_text(encoding="utf-8"))["lunar-tear"]
    current = run("git", "rev-parse", "HEAD", cwd=ROOT / "upstream/lunar-tear", output=True).strip()
    if current != pin:
        raise RuntimeError(f"Expected Lunar Tear {pin}. Run git submodule update --init upstream/lunar-tear")
    export("lunar-tear", directory, "server")
    server = directory / "server"
    extras = ROOT / "lunar-rewind"
    shutil.copytree(extras / "server", server, dirs_exist_ok=True)
    for name in (
        "proto/bunker_rewind.proto",
        "internal/masterdata/bunker_story_path.go",
        "internal/questflow/bunker_story_position.go",
        "internal/questflow/bunker_story_rewind.go",
        "internal/userdata/bunker_story_rewind_test.go",
    ):
        shutil.copy2(ROOT / "overlays/server" / name, server / name)
    for patch in ("patches/555-story-rewind.patch", "patches/556-lunar-rewind-protocol.patch", "lunar-rewind/register.patch"):
        run("git", "apply", ROOT / patch, cwd=directory)
    protos = []
    for line in (server / "Makefile").read_text(encoding="utf-8").splitlines():
        if line.startswith("PROTO_USED "):
            protos.extend(line.split("=", 1)[1].split())
    run(
        "protoc",
        "-I",
        ".",
        *protos,
        "--go_out=.",
        "--go_opt=module=lunar-tear/server",
        "--go-grpc_out=.",
        "--go-grpc_opt=module=lunar-tear/server",
        cwd=server,
    )
    return server


def main():
    """Stage sources in a temporary directory and write the two executables."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="Directory for the server and offline restore tool")
    parser.add_argument("--test", action="store_true", help="Run extension tests before building")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="lunar-rewind-") as directory:
        server = stage(Path(directory))
        if args.test:
            run(
                "go",
                "test",
                "-count=1",
                "./cmd/lunar-tear",
                "./internal/store/sqlite",
                "./internal/userdata",
                "-run",
                "Rewind",
                cwd=server,
            )
        run(
            "go",
            "build",
            "-trimpath",
            "-buildvcs=false",
            "-o",
            args.out.resolve(),
            "./cmd/lunar-tear",
            "./cmd/restore-rewind",
            cwd=server,
        )


if __name__ == "__main__":
    main()
