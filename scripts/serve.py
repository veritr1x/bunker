#!/usr/bin/env python3
"""The computer the devices play on, in one command (docs/REMOTE.md): bunker-server -listen and Pod Programs
--listen, with a control token made for this run.

    uv run python scripts/serve.py --data <saves> --assets <game files> [--tools <Pod Programs' folder>]
        [--listen 0.0.0.0] [--port-offset N] [--name <host>] [--server <bunker-server>]

Without --server it runs .build/bunker-server, built with Go if missing. Both programs' output is shown here;
Ctrl+C, or either one ending, stops both."""

import argparse, contextlib, importlib.util, json, os, secrets, socket, subprocess, sys, threading, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "app/desktop_runtime.py"
PACKAGES = {
    "fastapi": "fastapi",
    "uvicorn": "uvicorn",
    "jinja2": "jinja2",
    "multipart": "python-multipart",
    "msgpack": "msgpack",
    "lz4": "lz4",
    "Crypto": "pycryptodome",
    "fontTools": "fonttools",
}
PORTS = ((8003, "game"), (8080, "game files, settings"), (3000, "accounts"), (8090, "Pod Programs"), (8091, "Archive"))


def server_program():
    built = ROOT / ".build" / ("bunker-server.exe" if os.name == "nt" else "bunker-server")
    if not built.exists():
        print(f"Building {built}", flush=True)
        tools = ROOT / ".build" / "bin"
        env = dict(os.environ, GOBIN=str(tools), PATH=str(tools) + os.pathsep + os.environ["PATH"])
        steps = [["go", "build", "-o", str(built), "./cmd/bunker-server"]]
        # A checkout prepared before Story Rewind already has gen/proto.
        generated = ROOT / "server/gen/proto"
        required = ["gacha.pb.go", "gacha_grpc.pb.go"]
        if (ROOT / "server/proto/bunker_rewind.proto").is_file():
            required.extend(["bunker_rewind.pb.go", "bunker_rewind_grpc.pb.go"])
        if not all((generated / name).is_file() for name in required):
            steps = [
                ["go", "install", "google.golang.org/protobuf/cmd/protoc-gen-go@v1.36.11"],
                ["go", "install", "google.golang.org/grpc/cmd/protoc-gen-go-grpc@v1.6.1"],
                ["make", "proto"],
            ] + steps
        try:
            for step in steps:
                subprocess.run(step, cwd=ROOT / "server", env=env, check=True)
        except (OSError, subprocess.CalledProcessError) as e:
            sys.exit(f"serve.py: bunker-server could not be built ({e}); install Go, protoc and make, or give --server <bunker-server>")
    return str(built)


def addresses(listen):
    if listen not in ("0.0.0.0", "::"):
        return [listen]
    found = set()
    with contextlib.suppress(OSError):
        found.update(info[4][0] for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET))
    with contextlib.suppress(OSError), socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(("192.0.2.1", 9))  # sends nothing: only picks the address of the default route
        found.add(s.getsockname()[0])
    return sorted(a for a in found if not a.startswith("127.")) or ["(this computer's name or address)"]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", required=True)
    parser.add_argument("--assets", required=True)
    parser.add_argument("--tools", help="Pod Programs' own files (default: pod-programs beside --data)")
    parser.add_argument("--listen", default="0.0.0.0")
    parser.add_argument("--port-offset", type=int, default=0)
    parser.add_argument(
        "--name",
        action="append",
        default=[],
        metavar="HOST",
        help="another name this computer is reached by, for the pages opened in a browser (repeatable)",
    )
    parser.add_argument("--server")
    args = parser.parse_args(argv)
    missing = [package for module, package in PACKAGES.items() if importlib.util.find_spec(module) is None]
    if missing:
        parser.error(
            f"Pod Programs needs {', '.join(missing)} in {sys.executable}: "
            "run `uv sync --locked` and start with `uv run python scripts/serve.py ...`"
        )
    if not (ROOT / "server").is_dir() or not (RUNTIME.parent / "lunar_base" / "web").is_dir():
        subprocess.run([sys.executable, str(ROOT / "scripts/prepare.py")], check=True)
    tools, offset = args.tools or str(Path(args.data).resolve().parent / "pod-programs"), str(args.port_offset)
    env = dict(os.environ, BUNKER_CONTROL_TOKEN=secrets.token_urlsafe(24), PYTHONUTF8="1")
    # Their own process group: Ctrl+C reaches this script, which then closes their standard input.
    group = dict(stdin=subprocess.PIPE, env=env, start_new_session=True, creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    children = [
        subprocess.Popen(
            [
                args.server or server_program(),
                "-data",
                args.data,
                "-assets",
                args.assets,
                "-listen",
                args.listen,
                "-port-offset",
                offset,
                "-control",
                "127.0.0.1:0",
                "-stdin",
            ],
            stdout=subprocess.PIPE,
            text=True,
            **group,
        )
    ]
    try:
        for line in children[0].stdout:
            print(line, end="", flush=True)
            if line.startswith('{"control"'):
                break
        else:
            return children[0].wait() or 1
        threading.Thread(target=lambda: [print(rest, end="", flush=True) for rest in children[0].stdout], daemon=True).start()
        children.append(
            subprocess.Popen(
                [
                    sys.executable,
                    str(RUNTIME),
                    "--data",
                    args.data,
                    "--assets",
                    args.assets,
                    "--tools",
                    tools,
                    "--control",
                    json.loads(line)["control"],
                    "--listen",
                    args.listen,
                    "--port-offset",
                    offset,
                    *(part for name in args.name for part in ("--name", name)),
                ],
                **group,
            )
        )
        print(
            f"\nOther devices: Server = {' or '.join(addresses(args.listen))}, port offset {offset}. Open these ports:\n"
            + "".join(f"  {port + args.port_offset}  {what}\n" for port, what in PORTS)
            + "Ctrl+C stops both.",
            flush=True,
        )
        while all(child.poll() is None for child in children):
            time.sleep(0.2)
    except KeyboardInterrupt:
        pass
    code = next((child.returncode for child in children if child.poll() is not None), 0)
    for child in children:  # each stops when its standard input closes (-stdin; desktop_runtime always)
        with contextlib.suppress(OSError):
            child.stdin.close()
    for child in children:
        with contextlib.suppress(subprocess.TimeoutExpired):
            child.wait(15)
        child.kill()
    return code


if __name__ == "__main__":
    sys.exit(main())
