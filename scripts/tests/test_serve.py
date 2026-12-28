"""serve.py starts bunker-server and Pod Programs together, here with stand-ins for both."""

import ast
import os
import select
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
import serve

HERE = Path(__file__).resolve().parents[1]
# Must match serve.PACKAGES.
PACKAGES = ("fastapi", "uvicorn", "jinja2", "multipart", "msgpack", "lz4", "Crypto", "fontTools")
WAIT_SECONDS = 30

# Each stand-in writes what it was given to <name>.log, waits for its standard input to close (unless told to
# end), then writes "stopped".
STAND_IN = """#!{python}
import os, sys
from pathlib import Path
log = Path(__file__).parent / "{name}.log"
log.write_text(repr(sys.argv[1:]) + "\\n" + os.environ["BUNKER_CONTROL_TOKEN"] + "\\n")
print("{name} running", flush=True)
{start}
if os.environ.get("END_RUNTIME") and "{name}" == "runtime":
    sys.exit(3)
sys.stdin.read()
with log.open("a") as f:
    f.write("stopped\\n")
"""


def test_build_refreshes_protocols_after_rewind_is_added(tmp_path, monkeypatch):
    generated = tmp_path / "server/gen/proto"
    generated.mkdir(parents=True)
    (generated / "gacha.pb.go").touch()
    (generated / "gacha_grpc.pb.go").touch()
    commands = []
    monkeypatch.setattr(serve, "ROOT", tmp_path)
    monkeypatch.setattr(serve.subprocess, "run", lambda command, **kwargs: commands.append(command[:2]))

    serve.server_program()
    assert commands == [["go", "build"]]
    protocol = tmp_path / "server/proto/bunker_rewind.proto"
    protocol.parent.mkdir()
    protocol.touch()
    commands.clear()
    serve.server_program()
    assert commands[-2:] == [["make", "proto"], ["go", "build"]]
    for name in ("bunker_rewind.pb.go", "bunker_rewind_grpc.pb.go"):
        (generated / name).touch()
    commands.clear()
    serve.server_program()
    assert commands == [["go", "build"]]


def stand_in(name, start=""):
    return STAND_IN.format(python=sys.executable, name=name, start=start)


def read_log(root, name):
    return (root / name).read_text().splitlines()


@pytest.fixture
def serve_tree(tmp_path):
    if os.name == "nt":
        pytest.skip("the stand-in server is a script run by its #! line")
    (tmp_path / "scripts").mkdir()
    shutil.copy2(HERE / "serve.py", tmp_path / "scripts/serve.py")
    (tmp_path / "server").mkdir()
    fake_server = tmp_path / "server/fake-server"
    fake_server.write_text(stand_in("fake-server", start='print(\'{"control":"http://127.0.0.1:4567"}\', flush=True)'))
    fake_server.chmod(0o755)
    python = tmp_path / "app"
    (python / "lunar_base" / "web").mkdir(parents=True)
    (python / "desktop_runtime.py").write_text(stand_in("runtime"))
    return tmp_path


@pytest.fixture
def fake_packages(tmp_path):
    packages = tmp_path / "packages"
    for module in PACKAGES:
        (packages / module).mkdir(parents=True)
        (packages / module / "__init__.py").touch()
    return packages


@pytest.fixture
def start_serve(serve_tree, fake_packages):
    processes = []

    def start(*extra, extra_env=None):
        # Only the fixture packages on PYTHONPATH should satisfy the dependency check.
        process = subprocess.Popen(  # noqa: S603
            [
                sys.executable,
                "-S",
                str(serve_tree / "scripts/serve.py"),
                "--data",
                str(serve_tree / "saves"),
                "--assets",
                "files",
                "--server",
                str(serve_tree / "server/fake-server"),
                *extra,
            ],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env={**os.environ, "PYTHONPATH": str(fake_packages), **(extra_env or {})},
        )
        processes.append(process)
        return process

    yield start
    for process in processes:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        if process.stdout:
            process.stdout.close()


def wait_for_output(process, expected, timeout=WAIT_SECONDS):
    # Read the pipe itself: readline() would move several lines into Python's buffer, where select cannot see them.
    pipe = process.stdout.fileno()
    shown = b""
    deadline = time.monotonic() + timeout
    while expected.encode() not in shown:
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not select.select([pipe], [], [], remaining)[0]:
            pytest.fail(f"timed out waiting for {expected!r} in output: {shown!r}")
        chunk = os.read(pipe, 65536)
        if not chunk:
            pytest.fail(f"serve.py exited before {expected!r} in output: {shown!r}")
        shown += chunk
    return shown.decode(errors="replace")


def wait_for_file(process, path, timeout=WAIT_SECONDS):
    deadline = time.monotonic() + timeout
    while not path.exists():
        if process.poll() is not None:
            pytest.fail(f"serve.py exited before creating {path.name} (exit {process.returncode})")
        if time.monotonic() > deadline:
            pytest.fail(f"timed out waiting for {path.name}")
        time.sleep(0.05)


def test_one_command_starts_both_and_ends_both_when_one_ends(serve_tree, start_serve):
    serve = start_serve("--port-offset", "100", extra_env={"END_RUNTIME": "1"})
    out, _ = serve.communicate(timeout=WAIT_SECONDS)
    assert serve.returncode == 3, out
    server = read_log(serve_tree, "server/fake-server.log")
    runtime = read_log(serve_tree, "app/runtime.log")
    assert ast.literal_eval(server[0]) == [
        "-data",
        str(serve_tree / "saves"),
        "-assets",
        "files",
        "-listen",
        "0.0.0.0",  # noqa: S104
        "-port-offset",
        "100",
        "-control",
        "127.0.0.1:0",
        "-stdin",
    ]
    assert ast.literal_eval(runtime[0]) == [
        "--data",
        str(serve_tree / "saves"),
        "--assets",
        "files",
        "--tools",
        str(serve_tree.resolve() / "pod-programs"),
        "--control",
        "http://127.0.0.1:4567",
        "--listen",
        "0.0.0.0",  # noqa: S104
        "--port-offset",
        "100",
    ]
    assert server[1] == runtime[1]  # one token for both, made for this run
    assert len(server[1]) >= 16
    assert server[2:] == ["stopped"]  # the server was stopped as Pod Programs ended
    expected = ("fake-server running", "runtime running", "8103  game", "8191  Archive", "port offset 100")
    assert all(line in out for line in expected), out


def test_ctrl_c_stops_both(serve_tree, start_serve):
    serve = start_serve("--listen", "192.0.2.7")
    shown = wait_for_output(serve, "Ctrl+C")
    assert "Server = 192.0.2.7," in shown
    wait_for_file(serve, serve_tree / "app/runtime.log")
    serve.send_signal(signal.SIGINT)
    out, _ = serve.communicate(timeout=WAIT_SECONDS)
    assert serve.returncode == 0, out
    assert read_log(serve_tree, "server/fake-server.log")[2:] == ["stopped"]
    assert read_log(serve_tree, "app/runtime.log")[2:] == ["stopped"]


def test_missing_packages_are_named(serve_tree, fake_packages, start_serve):
    shutil.rmtree(fake_packages / "multipart")
    shutil.rmtree(fake_packages / "lz4")
    serve = start_serve()
    out, _ = serve.communicate(timeout=WAIT_SECONDS)
    assert serve.returncode == 2, out
    assert "Pod Programs needs python-multipart, lz4 in" in out
    assert "uv sync --locked" in out
    assert not (serve_tree / "server/fake-server.log").exists()
