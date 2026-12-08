"""serve.py starts bunker-server and Pod Programs together, here with stand-ins for both."""
import importlib.util
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest

HERE = Path(__file__).resolve().parent

# Each stand-in writes what it was given to <name>.log, waits for its standard input to close (unless told to
# end), then writes "stopped".
FAKE = """#!{python}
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


@unittest.skipIf(os.name == "nt", "the stand-in server is a script run by its #! line")
class Serve(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "scripts").mkdir()
        shutil.copy2(HERE / "serve.py", self.root / "scripts/serve.py")
        (self.root / "server").mkdir()
        python = self.root / "android/app/src/main/python"
        (python / "web").mkdir(parents=True)
        self.server = self.root / "server/fake-server"
        self.server.write_text(FAKE.format(python=sys.executable, name="fake-server",
                                           start='print(\'{"control":"http://127.0.0.1:4567"}\', flush=True)'))
        self.server.chmod(0o755)
        (python / "desktop_runtime.py").write_text(FAKE.format(python=sys.executable, name="runtime", start=""))
        self.packages = self.root / "packages"  # what Pod Programs imports, present
        for module in ("fastapi", "uvicorn", "jinja2", "multipart", "msgpack", "lz4", "Crypto", "fontTools"):
            (self.packages / module).mkdir(parents=True)
            (self.packages / module / "__init__.py").touch()

    def serve(self, *extra, env=None):
        return subprocess.Popen([sys.executable, str(self.root / "scripts/serve.py"), "--data", str(self.root / "saves"),
                                 "--assets", "files", "--server", str(self.server), *extra], text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                env=dict(os.environ, PYTHONPATH=str(self.packages), **(env or {})))

    def log(self, name):
        return (self.root / name).read_text().splitlines()

    def test_one_command_starts_both_and_ends_both_when_one_ends(self):
        serve = self.serve("--port-offset", "100", env={"END_RUNTIME": "1"})
        out, _ = serve.communicate(timeout=30)
        self.assertEqual(serve.returncode, 3, out)
        server, runtime = self.log("server/fake-server.log"), self.log("android/app/src/main/python/runtime.log")
        self.assertEqual(eval(server[0]), ["-data", str(self.root / "saves"), "-assets", "files", "-listen", "0.0.0.0",
                                           "-port-offset", "100", "-control", "127.0.0.1:0", "-stdin"])
        self.assertEqual(eval(runtime[0]), ["--data", str(self.root / "saves"), "--assets", "files", "--tools",
                                            str(self.root / "pod-programs"), "--control", "http://127.0.0.1:4567",
                                            "--listen", "0.0.0.0", "--port-offset", "100"])
        self.assertEqual(server[1], runtime[1])  # one token for both, made for this run
        self.assertGreaterEqual(len(server[1]), 16)
        self.assertEqual(server[2:], ["stopped"])  # the server was stopped as Pod Programs ended
        for line in ("fake-server running", "runtime running", "8103  game", "8191  Archive", "port offset 100"):
            self.assertIn(line, out)

    def test_ctrl_c_stops_both(self):
        serve = self.serve("--listen", "192.0.2.7")
        shown = ""
        while "Ctrl+C" not in shown:
            line = serve.stdout.readline()
            self.assertTrue(line, shown)
            shown += line
        self.assertIn("Server = 192.0.2.7,", shown)
        while not (self.root / "android/app/src/main/python/runtime.log").exists():
            time.sleep(0.05)
        serve.send_signal(signal.SIGINT)
        serve.communicate(timeout=30)
        self.assertEqual(self.log("server/fake-server.log")[2:], ["stopped"])
        self.assertEqual(self.log("android/app/src/main/python/runtime.log")[2:], ["stopped"])

    def test_missing_packages_are_named(self):
        shutil.rmtree(self.packages / "multipart")
        shutil.rmtree(self.packages / "lz4")
        if importlib.util.find_spec("multipart") or importlib.util.find_spec("lz4"):
            self.skipTest("installed here")
        serve = self.serve()
        out, _ = serve.communicate(timeout=30)
        self.assertEqual(serve.returncode, 2)
        self.assertIn("Pod Programs needs python-multipart, lz4 in", out)
        self.assertIn("-m pip install -r scripts/requirements-test.txt", out)
        self.assertFalse((self.root / "server/fake-server.log").exists())


if __name__ == "__main__":
    unittest.main()
