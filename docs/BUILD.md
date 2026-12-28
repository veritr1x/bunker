# Build once, then play on the phone

## 1. Get your files

You need your own **original Android ARM64 game APK, version 3.7.1**, the matching
master data and the Android resource dump. A split download of the game works too:
pass the `.apkm`, `.xapk` or `.apks` file as the APK, or one of its two `.apk` files
with the other in the same folder. Use `20240404193219.bin.e` for Global or
`20240405123139.bin.e` for Japanese. The steps below use Global.
The guarded binary patch recognizes the tested Global (English/Korean) and
Japanese 3.7.1 ARM64 APKs. Japanese support is experimental: packaging and opening
gameplay are checked on an emulator. See [Android regions](ANDROID-REGIONS.md)
for verified binaries and remaining checks. The scripts read your original files
and change only copies.

## 2. Install the build tools

The standard Android build includes the local External Mods manager. Install Rust 1.86 or newer and Cargo, then run `rustup target add aarch64-linux-android` before the native build. The build uses field_vm/Cargo.lock. See [multiplayer setup](MULTIPLAYER.md) for shared servers.

Use macOS or Linux with:

- Git, Make, Go 1.25.8 or newer, `protoc`, and `apktool`.
- [`uv`](https://docs.astral.sh/uv/getting-started/installation/). It manages the
  project's Python 3.11.18 environment (pinned in `.python-version`; downloaded if
  needed). `uv sync --locked` creates `.venv` with the `[project]` runtime
  dependencies and the default `dev` group (build, notice tools, browser tests
  and lint checks). On Unix shells, `direnv allow` can do this automatically
  through `.envrc`; CI and Windows use the `uv sync` and `uv run` commands
  directly. The Android and iOS builds export the same runtime pins from
  `uv.lock`.
- A JDK, 17 or newer (the latest works). Java is always compiled with JDK 21:
  Gradle uses an installed JDK 21 or downloads one the first time (newer JDKs
  cannot compile for Android themselves). When the `java` it finds is older
  than 17 or missing, `build.py` looks for an installed JDK itself and says
  which one it uses; set `JAVA_HOME` to choose one yourself.
- Android SDK platform 36, build-tools 36.0.0, and NDK 27.2.12479018.

Install the SDK components with Android Studio's SDK Manager. If `ANDROID_HOME` is not
set, the build looks for the SDK at `~/Library/Android/sdk` on macOS or `~/Android/Sdk` on
Linux. The computer needs Internet access to download build dependencies.
On macOS with Homebrew: `brew install go protobuf apktool uv`.

For the iPhone build, see [iOS](IOS.md): it needs a Mac with Xcode and a host
Python 3.13 (`uv python install 3.13`) instead of the Android tools.

### Python development environment (uv + direnv)

All Python tooling uses one locked environment defined in `pyproject.toml`,
`uv.lock` and `.python-version`: the `[project]` dependencies hold the runtime
libraries, and the `dev` dependency group (uv's default) includes the `build`,
`notices`, `test` and `lint` groups. Create or update `.venv` explicitly:

```sh
uv sync --locked
```

`.python-version` pins the default interpreter to Python 3.11.18; `uv` installs it
if needed and gives you the pinned tools and dependencies. `dev` is uv's
default group, so `uv sync` and `uv run` install the project dependencies and
included groups automatically.

If `uv sync --locked` reports `No interpreter found for Python 3.11.18`,
update `uv` with the tool you used to install it (for example, `brew upgrade uv`
on macOS) and retry. Older versions can lack the download for the pinned Python.

On Unix you can let [direnv](https://direnv.net/) (2.38 or newer) do this
automatically whenever you enter the checkout. The tracked `.envrc` loads local
configuration and activates the uv project with direnv's built-in `layout uv`:

- `.env` (KEY=VALUE) is loaded with `dotenv_if_exists` — put local values such
  as `ANDROID_HOME`, `BUNKER_DUMP`, `BUNKER_GAME_LIB`, or private test paths here.
- `.envrc.local` is sourced with `source_env_if_exists` for extra shell commands.
- `layout uv` syncs the project with `uv sync --frozen` and activates `.venv`.

After installing direnv, run `direnv allow` once in the checkout. Without
direnv (or on Windows), load `.env` manually if needed.

To change dependencies, edit `[project].dependencies` or the relevant group in
`[dependency-groups]` (installation goes through `dev`) and run `uv lock`.

### Running the Python tests

Run the full suite from the repository root on Linux or macOS, or in WSL on
Windows. On a fresh checkout or after updating the sources, initialize the
submodules and run `scripts/prepare.py` to generate the modules the tests import.
For browser coverage, install Chromium first with
`uv run --locked python -m playwright install chromium`. Browser tests are skipped
when no supported browser is available. The suite runs every `test_*.py` in
`scripts/tests`, `android/tests`, `ios/tools` and `web`; a new test file needs
no entry anywhere.

```sh
git submodule update --init --recursive
uv run --locked python scripts/prepare.py
uv run --locked python scripts/unit_tests.py
```

To run part of the suite, name groups or paths. The groups are `scripts`,
`android`, `ios`, `web` and `e2e`, the tests that drive a real browser.

```sh
uv run --locked python scripts/unit_tests.py android web        # two groups
uv run --locked python scripts/unit_tests.py e2e                # browser tests only
uv run --locked python scripts/unit_tests.py android/tests/test_mods.py
uv run --locked python scripts/unit_tests.py -k display         # by test name
uv run --locked python scripts/unit_tests.py -n 0               # one process
uv run --locked python scripts/unit_tests.py android -- -x --lf # the rest goes to pytest
```

A test that takes the `browser` fixture is marked `e2e` automatically. Mark a test
file that starts its own server with `pytestmark = pytest.mark.serial`. Both
kinds run in one process each; the rest run side by side.

The static checks have their own command:

```sh
uv run --locked python scripts/check_python_static.py
```

On every pull request, `tests.yml` runs this suite, the server's Go tests and
the Windows and Linux launcher's tests. The server tests that read the game's
master data are skipped there; `scripts/build.py` runs them with it.

`scripts/` holds the commands you run. The tools that rebuild the in-game
notices are in `scripts/notice_tools`, and those that bake Deck Builder's data
are in `scripts/deck_tools`.

`scripts/unit_tests.sh` and `scripts/check_python_static.sh` are Unix wrappers
around the Python test and static check runners.

## 3. Clone and build

```sh
git clone --recurse-submodules https://github.com/veritr1x/bunker.git
cd bunker
uv run --locked python scripts/build.py \
  --apk /path/to/original-game.apk \
  --master /path/to/20240404193219.bin.e
```

If you already cloned without submodules, run:

```sh
git submodule update --init --recursive
```

The build prepares the pinned sources, installs build-only Python packages in a
local virtual environment, generates protobuf code, runs Go tests and Android
lint, and signs the combined APK.

Your APK is **`artifacts/bunker.apk`**. Its checksum is in
`artifacts/SHA256SUMS`. It is signed with the public Bunker key
(`web/signing/bunker-key.p12`), the same key the web builder uses. So every build, local or
from the web builder, installs over the last one, keeps the app's data and can update
itself. The key is public: anyone's build can install over yours. To prevent that,
re-sign the APK with a key of your own and keep using it. Git ignores game files.

The game's Notices screen shows the official notices, recovered from archives.
They come from a notice pack that is not in this repository. Fetch the pinned
pack before building, or the build has no notices:

```sh
uv run --locked python scripts/notices.py
```

It downloads the file named in `notices.lock.json` to `inputs/bunker-notices-pinned.zip`
and writes `inputs/bunker-notices.zip` from it, after making the reconstructed notices'
summon prices match `summon_rules.json` (`scripts/notice_tools/sync_notice_prices.py`).
The three New Year's Grab Bag articles use the English title on the banners.
The server also accepts older copies labeled Lucky Bag when the article ID,
asset and volume match, so each volume keeps all four images.
`build.py` does the same and uses that file. To use another path, pass `--notices`.

The synced pack includes three reconstructed Japanese Record posters under
`web/bunker/banners/ja/` for Valley of Light (518), Coffin of Repose (529) and
Rhythm's Citadel (533). The same folder contains the 14 restored Japanese
home cards listed as PNGs in `app/archive/static/quest_art/home_banners.json`.
Changes to the PNGs in `app/archive/static/quest_art/` refresh the synced pack.
Installed original bundles take priority. The server uses its embedded copies
if a pack lacks an image or supplies a damaged or incorrectly sized file.
See the [rerun footage and master IDs](record-exchanges.md#japanese-rerun-posters).

The pack also carries Record: Garden of
Benediction's 2021 banner, recreated by `scripts/notice_tools/recreate_banners.py` from the
resource dump (`web/bunker/banners/<language>/event_banner_900.astc`: Android launchers accept only
`notices.json`, `img/*.webp` and `web/` files in a pack they update from, and each release checks
the pack for this). The server builds
the banner's bundles from the player's own game files and that image
(`overlays/server/internal/translation/banners.go`). It carries Mama's News images, too: the
2021 welcome-back pages the calendar restores for returning players survive only in Japanese, so
the game drew them pink in English and Korean. `scripts/notice_tools/recreate_promotions.py` swaps the Japanese
title of one for the game's own English lettering (`web/bunker/promotion/<language>/prm218.astc`), and
the server builds that and the other missing pages from another language's bundle. It also carries the notices
rebuilt for home banners whose announcements were not recovered: `scripts/notice_tools/build_event_notices.py`
builds the next pack from the pinned one, the weekly game data, the resource dump and Deck
Builder's master data, and `scripts/notice_tools/check_event_notices.py` compares the facts it uses with the
official notices that survive. Its `jpOnly` section holds an article for each Japan-only summon Global
can opt into, which the server shows only while that summon is open; re[in]comp's
`build/native_player/summons/pack_notices.py` adds it. Releases list the pack once,
as `noticePack`: launchers before 1.4 find no `notices` asset and keep the pack
they have.

The static web builder publishes large notice archives in 64 MiB parts listed
in `bundles/notices.json`, keeping each file below GitHub Pages' limit. Its
worker reassembles the original archive before packaging; a missing part or
incomplete download fails the build and allows a retry.

## 4. Prepare the phone's game files

Copy `resource_dump_android.7z` to the phone and choose it in the launcher
(**Choose → Archive (.7z or .zip)**). Only revision 0 is used, because the
server always serves it. The dump's 817 other revisions are 28 GB of old catalogs.
The app unpacks only revision 0. It decompresses only the parts of the archive
that hold it. A `.zip` of the dump works too.

Or extract `revisions/0` yourself, on the computer
(`7zz x resource_dump_android.7z 'revisions/0/*' -oandroid-dump`) or on the
phone (for example ZArchiver), and choose the folder (**Choose → Extracted
folder: copy into the app**). The app copies only revision 0, so a full extraction works too.

**Extracted folder: use in place** (Android 11+) reads the folder from where it
is instead of copying it. This saves 21 GB. It needs **All files access**. The
app asks you once to turn it on in Settings. The app only links to the folder;
it does not own it. If you choose other files later, the app removes only the
link. If the folder is moved or deleted, the launcher tells you. Choose it again.

The import refuses a dump if its revision 0 points to files in other revisions.
The tested dump does not do this. `uv run --locked python scripts/prepare_assets.py --source <extracted folder>`
is optional. It writes a ready `phone-assets/assets` folder with only revision 0
and checks it. This folder is smaller to copy. Its output is about 20.9 GB.
Allow at least 50 GB free on the phone during import. The game's cache may need
more. The APK already includes patched master data.

## 5. Install and play

1. Install `bunker.apk` on an ARM64 Android 9+ phone.
2. Open it. Under **1 Game files**, tap **Choose** and select the `.7z` or the copied folder.
3. Wait for the import. It first counts the files, then shows a progress bar with
   the time left. Lunar Tear starts and the game opens. Tap **Deploy** to retry.

Later launches start the server and the game automatically. When the game asks
to download files, it loads them from this phone, even in airplane mode.

The APK is signed with a different key than the publisher's APK. Before you
remove a conflicting installation, back up its saves. A later build signed with
the same local key can update this app normally.

Tap the Lunar Tear notification, or long-press the app icon and choose **Open the Bunker menu**, to
return to the Bunker (the launcher). **Open Pod Programs** opens:

- Content presets, custom configuration, master import/export and rollback.
- Player inventory, gems/materials, costumes, weapons, companions and upgrades.
- Karma, slabs, debris, memoir sets and stats.
- Automatic game-save snapshots, manual backups and restoration.
- **Users**: the player marked IN USE is the one the game signs in as on this
  device. **Use this player** switches to another player in the save, and
  **New player** starts a fresh one; the previous player is always kept, and
  the save is backed up first.

Pod Programs opens alongside the running game. The first time it opens, it prepares
names from your imported resources. Changes that require a reload return you to
the title screen.

Use **⋮ → Display** to choose light, dark or the phone's setting (the default) for
the Bunker and Pod Programs.

Each time the server starts, the launcher checks that the game can reach it on
its three local ports (8003, 8080 and 3000). It also checks that the server
answering is this app's own. If another app already uses one of the ports, the
launcher does not start the server. It shows which port is taken instead. **⋮ → Check server** runs the same check while the
server is running. If you cannot free the port, build with an offset. The
offset moves all three ports. This is experimental; use the same offset for every update:

```sh
uv run --locked python scripts/build.py --apk /path/to/game.apk --master /path/to/master.bin.e \
  --port-offset 30000
```

The server log is also kept between sessions in
`Android/data/<package>/files/logs/server.log`. At 5 MB, it is moved to
`server.log.1`. Read it with `adb pull` (no root needed), or use **⋮ → Export server
log**. It saves a ZIP with the log, the phone's model and the Android version.

Use **⋮ → Stop server** when finished. If Samsung pauses the server, set the
app's battery usage to **Unrestricted**.

VPN, proxy and "network accelerator" apps no longer slow the game down. Android
sends even requests to `127.0.0.1` through the phone's proxy. The proxy cannot
reach the game's server on the phone. So loading used to stall for minutes, and
it worked only in airplane mode. The app now sends the game's requests to its
own server directly. Everything else still uses the phone's proxy.

## Keep your saves

Stop the server and use **⋮ → Export save backup** before uninstalling or clearing
app storage. It exports `game.db`, `auth.db`, and `auth.key` in a ZIP.

To add players, stop the server and choose **Options → Import save backup**.
Select a backup ZIP or a bare `game.db` to add every player in it immediately.
Your current player stays signed in. Switch profiles in **Pod Programs → Players**.
Importing the same file again adds another copy of each player. On a new device,
open the game once first to create a local player.

Tools keeps the latest 50 game-database snapshots and can restore them on the
phone. Those snapshots stay inside the app. Uninstalling the app deletes them.
Master-data changes have a separate history of the latest 10 versions.

## Source layout and checks

- `upstream/`: pinned, unmodified submodules.
- `android/`: launcher, service, JNI build/packaging helpers and Python adapters.
- `ios/`: in-game launcher framework, IPA packaging, simulator check and device helpers. See [iOS](IOS.md).
- `web/`: the in-browser builder. `web/build_site.py` assembles it; `.github/workflows/pages.yml` builds
  its bundles from this repository and publishes it on GitHub Pages.
- `web/originals/`: what split downloads of the game lack, the manifest and signature of the
  original APK. `web/game-apk.js` and `android/tools/game_apk.py` use them to put it together again.
- `android/tools/assemble_apk.py`: builds the APK by editing the original's files directly (with
  `axml.py` for the manifest), without apktool or the Android SDK. The web builder runs it in the browser.
- `overlays/`, `patches/`: mobile adaptations applied to upstream sources. Both platforms share the embedded server.
- `server/` and the third-party Python packages: generated, ignored build inputs.
- `notices.lock.json`, `scripts/notices.py`: the pinned notice pack. Android builds carry it under
  `assets/notices/` and the server reads it from the installed APK; iOS builds carry `notices.zip`.
  Updates download it only when a release brings a different pack.
- `app/deckbuilder/`: Pod Programs › Deck Builder (the simulator, Force,
  equipping, the generator). `deckbuilder/data/baked/` holds All maxed's ranked decks, built ahead of
  time by `scripts/deck_tools/bake_deckbuilder.py` (stage, gear, karma, setkarma, bake, forcegear,
  forcebake, ship; several hours on a desktop) and committed, so a build needs no bake. Bake again
  only after changing the simulator, Force or equipping: Deck Builder compares the bake's
  fingerprint with the device's stage and searches live if they differ.

Edit overlays or patches, not the generated copies. `scripts/prepare.py`
refuses to overwrite edits to generated sources. Source pins are in both the Git
submodule entries and `upstream.lock.json`. Update both together, and only after
you test an upstream upgrade. Do not use `git submodule update --remote` for a
normal build.

For optional editor integration checks, use a disposable copy of a save with
player 1 and the prepared resources. The test makes its own working copies:

```sh
uv sync --locked
uv run --locked python android/tests/test_tools.py \
  --save /path/to/game.db \
  --assets /path/to/prepared/assets \
  --master android/app/src/main/assets/lunar/20240404193219.bin.e \
  --original-master /path/to/original/20240404193219.bin.e
```

To run the standalone companion's JNI smoke test, connect a development ARM64
Android emulator and run `cd android && ./gradlew connectedDebugAndroidTest`.
It does not install or clear the combined game's save. Full device testing is
separate from these checks. See [validation](VALIDATION.md).

The small asset-preparation safety checks need no game files:

```sh
uv run --locked python -m pytest scripts
```

To measure coverage and find changed lines without tests, run from the project
root (the uv test group includes pytest-cov and diff-cover):

```sh
uv run --locked python -m pytest scripts --cov=scripts --cov-report=xml:coverage.xml
uv run --locked diff-cover coverage.xml --compare-branch=upstream/main
```

Adjust `--cov` (and the test paths) to the package or directory under test, such
as `android/tools`, `ios/tools` or `web`.

## Releases

Before cutting a release, [prepare the test sources](#running-the-python-tests).
`scripts/release.py` runs `scripts/unit_tests.py`, the same suite CI runs
before every release and on every push to main.

To cut a release, write its `CHANGELOG.md` section first (`## 1.10.5 (YYYY-MM-DD)`, a summary,
and the dated sections under it; README.md and docs/VALIDATION.md may change with it). The release
commit takes those and VERSION. Then run:

```sh
uv run --locked python scripts/release.py 1.10.5 --dry-run   # the checks and the tests, nothing written
uv run --locked python scripts/release.py 1.10.5 --push      # commit "Release 1.10.5", tag v1.10.5, push both
```

It releases only from main as it is on GitHub, after the tests pass, and only a version later than
VERSION that has a CHANGELOG section dated today. The pushed tag starts `release.yml`, which builds
the bundles and publishes the GitHub release. The current web builder stays live while
reincomp builds and tests Windows and Linux. After it uploads both builds and pushes the matching
pins to main, the reincomp publisher dispatches `pages.yml`. A manual rerun takes a released
Bunker tag or defaults to the latest release. Deployment requires verified Android and iOS bundles,
the matching Windows kits and runtimes, Linux archives and empty Switch console templates for both
editions. The workflow checks the release pins and builds the [full platform page](SWITCH.md#full-platform-page).
The standalone Switch builder is for local use.
