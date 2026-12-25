"""Browser build driver: the same Python as scripts/build.py, run in Pyodide.

The page mirrors the repository under /repo, mounts the player's own files
read-only under /input and the prebuilt bundles under /bundles. Nothing is
uploaded anywhere; everything runs in the browser.
"""

import contextlib
import re
import shutil
import sys
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "android/tools"))
sys.path.insert(0, str(REPO / "ios/python"))
sys.path.insert(0, str(REPO / "ios/tools"))

import apk_sign  # noqa: E402
import assemble_apk  # noqa: E402
import ios_regions  # noqa: E402
import ipa_stream  # noqa: E402
import master_region  # noqa: E402

MASTER = "20240404193219.bin.e"


def game_damage(error, game):
    """The page's message when error comes from a damaged game file, else None.

    A zip entry whose bytes no longer match its CRC, or a file that is no longer a
    zip at all, means the APK or IPA was cut short or changed on its way to this
    device: building again from the same file fails the same way.
    """
    if not isinstance(error, zipfile.BadZipFile):
        return None
    try:
        with zipfile.ZipFile(game) as archive:
            names = set(archive.namelist())
    except (OSError, zipfile.BadZipFile):
        names = None
    entry = re.search(r"for file '([^']+)'", str(error))
    if names is not None and not (entry and entry[1] in names):
        return None  # Another archive (a bundle), or a fault the game file cannot explain.
    where = f" ({entry[1]} does not match its checksum)" if entry else ""
    kind = "IPA" if str(game).lower().endswith(".ipa") else "APK"
    return (
        f"The game {kind} is damaged{where}: it was probably cut short or changed while it was downloaded "
        f"or copied. Get the original 3.7.1 {kind} again, copy it to this device again, and build again."
    )


@contextlib.contextmanager
def _reading_game(game):
    try:
        yield
    except zipfile.BadZipFile as error:
        message = game_damage(error, game)
        if message:
            raise ValueError(message) from error
        raise


def addresses(port_offset=0):
    """The game's loopback addresses (game, assets, accounts), moved by the port offset."""
    port_offset = int(port_offset)
    if not 0 <= port_offset <= 65535 - 8080:
        raise ValueError(f"Port offset must be 0–{65535 - 8080}")
    return tuple(f"127.0.0.1:{port + port_offset}" for port in (8003, 8080, 3000))


# A second copy (the builder's App ID and Name): web/app_identity.js checks the same rules
# as the player types, with the same messages; web/app_identity_cases.json holds both to them.
APP_ID_RULES = {
    "android": (
        re.compile(r"[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+"),
        127,  # resources.arsc holds the package name in 128 UTF-16 units
        "The App ID must be at least two parts separated by dots, each starting with a letter and using only letters, digits and _ (Android).",
    ),
    "ios": (
        re.compile(r"[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+"),
        155,
        "The App ID must be at least two parts separated by dots, using only letters, digits and - (iOS).",
    ),
}
GAME_IDS = {
    "com.square_enix.android_googleplay.nierspww",
    "com.square_enix.android_googleplay.nierspjp",
    "com.square-enix.nierspww",
    "com.square-enix.nierspjp",
}
NAME_LIMIT = 30


PORT_WARNING = (
    "With port offset 0 this copy uses the same ports as the other: only one can run at a time. Stop the other "
    "copy's server before opening this one, or give this copy its own offset (for example 10000)."
)


def check_app_identity(platform, app_id, app_name, port_offset, log=print):
    """The App ID and Name for a second copy, trimmed (None when empty); raises ValueError with the page's message.

    A second copy on the default ports builds, with a warning in the log.
    """
    app_id, app_name = (app_id or "").strip() or None, (app_name or "").strip() or None
    if app_id:
        pattern, limit, message = APP_ID_RULES[platform]
        if len(app_id) > limit:
            raise ValueError("The App ID is too long.")
        if not pattern.fullmatch(app_id):
            raise ValueError(message)
        if app_id.lower() in GAME_IDS:
            raise ValueError("That is the game's own ID: leave the field empty for it.")
    if app_name and (len(app_name) > NAME_LIMIT or re.search(r"[\x00-\x1f\x7f]", app_name)):
        raise ValueError("The name must be 30 characters or fewer, without control characters.")
    if app_id and int(port_offset) == 0:
        log(PORT_WARNING)
    return app_id, app_name


def build_android(apk, master, companion, output, log=print, port_offset=0, notices=None, app_id=None, app_name=None):
    """Build the signed Android APK.

    Output is a path, or a function that takes the signed APK in pieces: it is then
    signed as it is written and never held whole (a browser keeps every file in memory).
    """
    addresses(port_offset)  # Validate before the slow steps.
    app_id, app_name = check_app_identity("android", app_id, app_name, port_offset, log)
    if not notices or not Path(notices).is_file():
        raise ValueError("The notice pack is missing; download the builder's notices bundle before building the APK")
    notices = Path(notices)
    with _reading_game(apk):
        _assemble_android(apk, master, companion, output, log, port_offset, notices, app_id, app_name)
    log("Signed APK ready to install.")


def _assemble_android(apk, master, companion, output, log, port_offset, notices, app_id, app_name):
    if callable(output):
        pieces = _Pieces(output)
        log("Signing with the public Bunker key as the APK is written…")
        assemble_apk.assemble(
            Path(apk),
            Path(master),
            Path(companion),
            apk_sign.StreamSigner(pieces),
            log=log,
            port_offset=int(port_offset),
            notices=notices,
            app_id=app_id,
            app_name=app_name,
        )
        pieces.flush()
    else:
        assemble_apk.assemble(
            Path(apk),
            Path(master),
            Path(companion),
            Path(output),
            log=log,
            port_offset=int(port_offset),
            notices=notices,
            app_id=app_id,
            app_name=app_name,
        )
        log("Signing with the public Bunker key…")
        apk_sign.sign(Path(output))


class _Pieces:
    """Hands the IPA to the page's function in 4 MB pieces as it is written: it never sits whole in memory here."""

    def __init__(self, hand_over, size=4 << 20):
        self.hand_over, self.size, self.buffer = hand_over, size, bytearray()

    def write(self, data):
        self.buffer += data
        if len(self.buffer) >= self.size:
            self.flush()
        return len(data)

    def flush(self):
        if self.buffer:
            self.hand_over(bytes(self.buffer))
            self.buffer = bytearray()


def build_ios(ipa, master, framework_zip, python_zip, output, log=print, port_offset=0, notices=None, app_id=None, app_name=None):
    """See _build_ios; a damaged game IPA is reported as such."""
    with _reading_game(ipa):
        return _build_ios(ipa, master, framework_zip, python_zip, output, log, port_offset, notices, app_id, app_name)


def _build_ios(ipa, master, framework_zip, python_zip, output, log=print, port_offset=0, notices=None, app_id=None, app_name=None):
    """Builds the unsigned IPA without unpacking the game (ipa_stream): a browser holds every file in memory.

    output is a path, or a function that takes the IPA in pieces. The bundles are
    moved into the app or deleted once unpacked.
    """
    grpc, http, auth = addresses(port_offset)
    app_id, app_name = check_app_identity("ios", app_id, app_name, port_offset, log)
    work = Path("/work/ios")
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    try:
        region = ios_regions.identify_ipa(ipa)  # the Global or the Japanese game, by its code
        log(f"Game: {ios_regions.REGIONS[region]['label']} 3.7.1 IPA.")
        warning = master_region.pairing_warning(region, Path(master).read_bytes(), ios_regions.REGIONS[region]["label"])
        if warning:
            log("Warning: " + warning)
        log("Patching the game…")
        # lunar-scripts' ios/patch_ipa.py for the Global game; the same changes at the Japanese game's addresses for it.
        patcher = assemble_apk.load("patch_game_ipa", REPO / "ios/tools/patch_game_ipa.py")
        # The patcher takes out only the files it and Bunker change, and keeps them instead of repacking.
        patcher.unpack_ipa = ipa_stream.extract_for_patching
        patcher.repack_ipa = shutil.move
        edited = work / "edited"
        assemble_apk.run_cli(patcher, ipa, "--grpc-addr", grpc, "--http-addr", http, "--auth-host", auth, "-o", edited)
        log("Patching master data…")
        original = Path(master).read_bytes()
        patched_master = assemble_apk.patch_master(original)
        log("Adding the launcher and Tools…")
        with zipfile.ZipFile(framework_zip) as bundle:
            bundle.extractall(work / "framework")
        Path(framework_zip).unlink()
        framework = work / "framework/LunarTear.framework"
        (framework / MASTER).write_bytes(patched_master)
        (framework / "original-master.bin.e").write_bytes(original)
        del original, patched_master
        with zipfile.ZipFile(python_zip) as bundle:
            bundle.extractall(work / "python")
        Path(python_zip).unlink()
        packager = assemble_apk.load("package_ipa", REPO / "ios/tools/package_ipa.py")
        app = next((edited / "Payload").glob("*.app"))
        packager.prepare_app(
            app,
            framework,
            work / "python",
            Path(notices) if notices else None,
            bundle_id=app_id,
            port_offset=int(port_offset),
            move=True,
            display_name=app_name,
        )
        log("Writing the IPA…")
        if callable(output):
            pieces = _Pieces(output)
            ipa_stream.write_ipa(ipa, edited, pieces)
            pieces.flush()
        else:
            with Path(output).open("wb") as out:
                ipa_stream.write_ipa(ipa, edited, out)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    log("Unsigned IPA ready. Sign it with Sideloadly, AltStore or your own certificate.")
