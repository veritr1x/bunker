"""Builds the next Bunker APK on the device from the installed one and a release bundle.

The launcher (Updater.java) downloads the release's Android bundle and calls
build_android; the result is signed with the public Bunker key, like a web
build, so it installs over the running app. The build tools come from
android/tools (copied into bunker_tools by build_native.sh): the release's
own, read from its bundle, so a fix to them reaches the update that brings
it. 2.12.0 and 2.13.0 built with their installed tools, which could not
load, and so could not update at all.
"""

import contextlib
import hashlib
import importlib
import io
import sys
import zipfile
from pathlib import Path

import bunker_text


def _sha256(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _installed_tools():
    """The folder of the tools this app was built with."""
    import bunker_tools  # noqa: PLC0415 - optional tools package located at runtime

    return Path(bunker_tools.__path__[0])


def _load(folder):
    # The tools import each other by plain name (axml, build_info).
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
    apk_sign = importlib.import_module("apk_sign")
    assemble_apk = importlib.import_module("assemble_apk")
    if not callable(getattr(assemble_apk, "update", None)) or not callable(getattr(apk_sign, "sign", None)):
        raise ImportError  # noqa: TRY004 - not Bunker's build tools: handled as a module that did not load
    return assemble_apk, apk_sign


# Where a release bundle keeps its Python (Chaquopy's app.imy, a zip) and, in it, the tools.
RELEASE_PYTHON = "assets/chaquopy/app.imy"
RELEASE_TOOLS = "bunker_tools/"


def _unpack_release_tools(bundle_zip, folder):
    """Writes the release's tools into folder; False when the bundle has none (a release before 2.13.1 has)."""
    with zipfile.ZipFile(bundle_zip) as bundle:
        if RELEASE_PYTHON not in bundle.namelist():
            return False
        python = zipfile.ZipFile(io.BytesIO(bundle.read(RELEASE_PYTHON)))
    with python:
        files = {
            name[len(RELEASE_TOOLS) :]: name
            for name in python.namelist()
            if name.startswith(RELEASE_TOOLS) and not name.endswith(("/", ".pyc"))
        }
        # Only the tools' own files, side by side: nothing is written outside folder.
        files = {plain: name for plain, name in files.items() if "/" not in plain and "\\" not in plain and plain not in (".", "..")}
        if "assemble_apk.py" not in files or "apk_sign.py" not in files:
            return False
        folder.mkdir(parents=True, exist_ok=True)
        for plain, name in files.items():
            (folder / plain).write_bytes(python.read(name))
    return True


@contextlib.contextmanager
def _tools(bundle_zip, work):
    """(assemble_apk, apk_sign) for this update: the release's own, or this app's when the release's don't load.

    The caller has checked the bundle against the release's update.json: code from it runs only
    when it is the release's. The release's modules stay in place while the update is built (they
    import each other as they go), then this app's come back.
    """
    installed = _installed_tools()
    release = Path(work) / "tools"
    names = {path.stem for path in installed.glob("*.py")}
    try:
        unpacked = _unpack_release_tools(bundle_zip, release)
    except (OSError, zipfile.BadZipFile, KeyError):
        unpacked = False
    if unpacked:
        names |= {path.stem for path in release.glob("*.py")}
    before = {name: sys.modules.pop(name) for name in names if name in sys.modules}
    try:
        tools = None
        if unpacked:
            try:
                tools = _load(release)
                print("update: building with the new version's tools")  # the app's log
            except Exception as error:  # any fault in the release's tools leaves this app's
                print(f"update: the new version's tools did not load ({error}); building with this app's")
                if str(release) in sys.path:
                    sys.path.remove(str(release))
                for name in names:
                    sys.modules.pop(name, None)
        if tools is None:
            tools = _load(installed)
        yield tools
    finally:
        if str(release) in sys.path:
            sys.path.remove(str(release))
        for name in names:
            sys.modules.pop(name, None)
        sys.modules.update(before)


def build_android(installed, bundle_zip, expected_sha256, work_dir, key_pem, cert_der, reporter, notices_zip=None, notices_sha256=None):
    """Returns the path of the signed APK; raises RuntimeError with a message for the player.

    notices_zip is the release's notice pack, downloaded only when it differs
    from the installed one; without it the installed notices stay.
    """
    with contextlib.suppress(Exception):  # the chosen language's words; English when it cannot be read
        bunker_text.reload()
    work = Path(work_dir)
    work.mkdir(parents=True, exist_ok=True)
    reporter(bunker_text.t("pods.update.checking"))
    if _sha256(bundle_zip) != expected_sha256:
        raise RuntimeError(bunker_text.t("pods.update.damaged"))
    if notices_zip and _sha256(notices_zip) != notices_sha256:
        raise RuntimeError(bunker_text.t("pods.update.damaged"))
    output = work / "bunker-update.apk"
    with _tools(bundle_zip, work) as (assemble_apk, apk_sign):
        reporter(bunker_text.t("pods.update.building"))
        assemble_apk.update(Path(installed), Path(bundle_zip), output, log=reporter, notices=Path(notices_zip) if notices_zip else None)
        reporter(bunker_text.t("pods.update.signing"))
        apk_sign.sign(output, key_pem, cert_der)
    return str(output)
