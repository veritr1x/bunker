# iPhone and iPad

The iOS build puts the Lunar Tear server inside the game itself. iOS pauses
apps in the background, so a separate server app could not answer the game
while you play. Once the game files are on the device, you can play
without a computer or Internet.

The standard Python bundle includes External Mods. The framework build requires Rust 1.86 or newer and Cargo. Run `rustup target add aarch64-apple-ios` for a device or `rustup target add aarch64-apple-ios-sim` for the ARM64 simulator. The iOS app on Apple silicon Macs uses the same mod target. See [multiplayer setup](MULTIPLAYER.md).

## How it works

- `ios/launcher/` is a small framework, `LunarTear.framework`. It contains
  the same Go server as Android, built for iOS, plus a native launcher screen.
- The build adds the framework to your patched game and adds one load
  instruction to the game's executable. The server starts when the game
  opens, before Unity's first request, and listens only on `127.0.0.1`.
- Game files live in the app's Documents folder, which Finder and the Files
  app can see. Saves are in `Documents/saves`.
- The launcher screen appears when game files are missing or the server
  fails. A three-finger double-tap during play opens it at any time, and so
  does **Bunker menu** when you long-press the app icon on the Home Screen.
- With the radios off, Unity sees no network and refuses downloads. As in the
  Android build, the launcher tells only Unity that a local network exists.

## Build

You need a Mac with Xcode, plus the tools in [BUILD.md](BUILD.md) except the
Android ones, and a host Python 3.13 for the iOS Python runtime
(`uv python install 3.13` is enough). Use your own decrypted 3.7.1 IPA: the
Global game (`com.square-enix.NieRSPww`, English and Korean) or the Japanese
one (`com.square-enix.NieRSPjp`, experimental; see
[The Japanese game](#the-japanese-game)).

```sh
uv run --locked python scripts/build.py \
  --ipa /path/to/com.square-enix.NieRSPww_3.7.1.ipa \
  --master /path/to/20240404193219.bin.e
```

For the Japanese game, give its IPA and its master data, `20240405123139.bin.e`:

```sh
uv run --locked python scripts/build.py \
  --ipa /path/to/com.square-enix.NieRSPjp_v3.7.1.ipa \
  --master /path/to/20240405123139.bin.e
```

This writes an unsigned `artifacts/bunker.ipa`. Sideloadly or
AltStore can sign and install it with your Apple ID.

**Pick one bundle ID and keep it.** iOS keeps an app's saves and game files
under its bundle ID: an IPA signed with another ID installs as a second,
empty app, and deleting an app deletes its data. Keep the game's own ID,
`com.square-enix.NieRSPww` (`com.square-enix.NieRSPjp` for the Japanese game),
if your profile allows it (a wildcard profile does); otherwise use one of
your team's IDs for every build and update. Without `--bundle-id` the IPA keeps the
game's own ID. The Global and Japanese games have different IDs, so they
install side by side, each with its own saves and game files.
For a second copy beside the first, give the web builder's **Custom name** a
different App ID (and a name, so the two icons differ), then sign the IPA with
that same ID. Give it its own port offset if both should run at once.

To sign it yourself, give it a bundle ID your team owns and a development
profile that includes your device. One way to get the profile is to let
Xcode create it with the helper project:

```sh
uv run --locked python ios/devtools/generate_project.py
xcodebuild -project ios/devtools/LunarDevice.xcodeproj -scheme Provision \
  -destination 'id=<device UDID>' -derivedDataPath .build/ios-devtools \
  -allowProvisioningUpdates -allowProvisioningDeviceRegistration \
  LUNAR_TEAM=<team ID> LUNAR_BUNDLE_ID=<bundle ID> build
cp .build/ios-devtools/Build/Products/Debug-iphoneos/Provision.app/embedded.mobileprovision \
  inputs/ios-development.mobileprovision

uv run --locked python scripts/build.py --ipa ... --master ... \
  --bundle-id <bundle ID> --sign-identity '<codesign identity>' \
  --profile inputs/ios-development.mobileprovision
xcrun devicectl device install app --device <device UDID> artifacts/bunker.ipa
```

The provisioning build only creates the profile. It does not install anything.
Profiles expire. To keep saves, rebuild and reinstall with the same bundle ID.

To sign an IPA that is already built, such as the web builder's, use
`ios/tools/sign_ipa.py`. It changes only the bundle ID (when you give one) and
keeps everything else the builder set, such as the port offset:

```sh
uv run --locked python ios/tools/sign_ipa.py bunker.ipa --bundle-id com.square-enix.NieRSPww \
  --sign-identity '<codesign identity>' --profile inputs/ios-development.mobileprovision
xcrun devicectl device install app --device <device UDID> bunker-signed.ipa
```

## The Japanese game

The builder and the web builder take the Japanese 3.7.1 IPA as well as the
Global one, just as they take the Japanese APK. They tell the two apart by the game's
code (UnityFramework), not by the file's name; a bundle ID that belongs to one of the games must
match that game. Give the Japanese game its own master data,
`20240405123139.bin.e`: the build says which master data the game takes and
warns when it is given the other game's, judged by the master data's contents.

The Japanese UnityFramework has the same code as the Global one at other
addresses. Each change Bunker and lunar-scripts make in the Global game is made
at the Japanese game's own place, found by method name and full signature in
both games' IL2CPP metadata and checked against the original instructions
before anything is written (`ios/python/ios_region_map.py`, derived by
`ios/tools/derive_ios_regions.py`). The Global game is still patched by
lunar-scripts' `ios/patch_ipa.py`, unchanged. The Japanese game also needs:

- its endpoints rewritten as whole metadata literals, including a web address
  that carries credentials, as for its APK;
- its `NetworkConfig` asset's server name, which would override the metadata,
  ignored, so the game signs in to Bunker's server;
- no Facebook changes: the Japanese game has no Facebook frameworks.

At run time the launcher tells the games apart by where `il2cpp_init` is.
As on Android, the Japanese game shows バンカー on the Bunker button and
Japanese words on the MODS screen, and it is left unchanged where its APK is: no
roulette ad hook (it has no IronSource) and no voice step for a new player. The
in-app updater makes its changes at the Japanese game's places too.

Its game files are the iOS resource dump, as for the Global game. Like the
Japanese APK, it is experimental: its builds were checked against both games'
binaries and by the tests below, but not yet played on an iPhone, iPad or Mac. See
[Android regions](ANDROID-REGIONS.md) for what was checked on the Japanese APK.

To check every address against your own IPAs and master data (nothing is
changed):

```sh
uv sync --locked
export BUNKER_GLOBAL_IPA=/private/com.square-enix.NieRSPww_3.7.1.ipa
export BUNKER_JP_IPA=/private/com.square-enix.NieRSPjp_v3.7.1.ipa
export BUNKER_TEST_GLOBAL_MASTER=/private/20240404193219.bin.e
export BUNKER_TEST_JP_MASTER=/private/20240405123139.bin.e
uv run --locked python -m pytest ios/tools/test_ios_regions.py -v
```

To derive the map again, put each game's `UnityFramework`,
`global-metadata.dat` and Il2CppDumper's `dump/script.json` in a private
folder, then run
`uv run --locked python ios/tools/derive_ios_regions.py --global-dir /private/global --jp-dir /private/jp`.

## Updates

From 1.0.0, the launcher looks for a newer release when it opens. It checks
only when online, and ⋮ › Check for updates turns it off. **Later** hides the
notice until the app next starts, **Skip** hides that version until there is a newer one,
and ⋮ › Check for updates now shows it again. **Update** downloads
Bunker's launcher framework and Python runtime from the release. It then builds
`Bunker-<version>.ipa` from the installed app, in Documents (Files › On My
iPhone/iPad › NieR). It copies the game's files and leaves out the old
signatures. UnityFramework gets Bunker's current game fixes on the way, so an
app built before a fix gets it with the update. The updater belongs to the installed
app, so a fix it does not know yet arrives with the following update.
Then the share sheet opens. SideStore or AltStore can sign and install the IPA on
the device. Or copy it to a Mac and sideload it with the same bundle ID and
team, so the saves stay. The new version deletes the IPA when it first
opens. Before a new version updates a save, it copies the save to Pod Programs'
snapshots ("Before update").

To test an update before a release exists, put `Documents/update-test.json`
containing `{"latest": "http://<mac>:8000/latest.json"}` on the device. That URL
serves a GitHub-style release with `update.json` and the two bundles, made by
`scripts/release_assets.py`.

## Game files

iOS needs the iOS dump. Android asset bundles do not render on iPhone or iPad.
The launcher can import `resource_dump_ios.7z` directly (or a `.zip` of it) and
unpacks only `revisions/0`, the revision the server uses. Or extract that folder
yourself:

```sh
7zz x resource_dump_ios.7z 'revisions/0/*' -oclient/ios-dump
```

Then put the 20 GB of files on the device in one of these ways:

- Tap **Choose** under **Game files** on the launcher screen. It shows the same three
  options as on Android. Pick the `.7z`, or the
  extracted folder (the one containing `revisions`), from Files, iCloud Drive or
  a USB drive. Only revision 0 is used, so a full extraction works too. A split
  `.tar` of it works as well. The app copies or unpacks it into the app, so you need
  about 25 GB free, plus space for the archive. If the folder is already inside
  NieR's own files (put there with Finder or the Files app), the app moves it
  instead. This is instant. Your
  current files stay in place until the import completes. A progress bar shows
  the time left.
- **Extracted folder: use in place**: for a folder outside NieR's own files,
  nothing is copied. The app keeps a bookmark and reads the folder from where it
  is (on the device, another app's folder or a USB drive). Keep the folder there,
  and keep a drive connected while playing. Otherwise, the launcher asks you to
  reconnect it or choose again. iCloud Drive folders can only be copied, because
  iOS can remove their local copies.
- Finder: run
  `uv run --locked python scripts/prepare_assets.py --source client/ios-dump --output phone-assets/ios/assets`,
  then select the device, open **Files**, and drag `assets` onto **NieR**. Then
  tap **Check again**. (Finder skips the app's import, so use the prepared folder.)
- From a Mac with developer tools:
  `xcrun devicectl device copy to --device <UDID> --domain-type appDataContainer --domain-identifier <bundle ID> --source phone-assets/ios/assets --destination Documents/assets`

## Options menu

The launcher is the **Bunker**. **Open Pod Programs** (the save editors and
content presets, as on Android) is on the Bunker itself. Tap **⋮** for:

- **Display**: light, dark or the system setting (the default).
- **Stop Lunar Tear** or **Start Lunar Tear**, and **Check Lunar Tear**.
- **Auto deploy**: when on (the default), the game opens with the Bunker hidden. When off,
  the Bunker opens over the game at each launch until you tap **Deploy**, as on
  Android. Lunar Tear starts with the app either way: it must be running before the
  game starts.
- **Server**: this device (the default), or the name or IP address of a computer
  that runs `bunker-server -listen`. Lunar Tear then passes the game on to that
  computer instead of serving it here, and Pod Programs and the Archive are the
  computer's; the game files, master data and save stay there. A new server is
  used once NieR is opened again (iOS asks once to use the local network). The
  computer's Display, Controller and day settings are fetched as the game starts
  and apply from its next start.
- **Import master data** replaces the bundled master-data file.
- **Export save backup** saves `game.db`, `auth.db` and `auth.key` in a ZIP.
- **Import save backup** adds the players from an iOS or Android backup ZIP
  or a bare `game.db`. Start the game once first. Existing players and the
  current player selection are preserved. Repeating an import adds copies.
- **Lunar Tear log** shows the latest server lines. **Export logs** saves a ZIP with
  the server, crash, upscaler, Pod Programs and other available app log files and the iOS version.
  The server history is also visible in Files under `Documents/logs`.
- **App settings**, **Help** and **About**.

Stopping the server, importing master data or exporting saves disconnects the
game. Close it from the app switcher and open it again. After importing a save,
tap **Close game**, then open NieR again. Export a save backup before deleting
the app.

A save from another device takes over this device's player, because the game
finds its player by an ID it creates on each device. Open the game once on a
new device before importing, so that ID exists.

## Tools

Tools runs lunar-base's editors and the content patcher with the same code as
Android, on a Python 3.13 built for iOS
([BeeWare Python-Apple-support](https://github.com/beeware/Python-Apple-support),
pinned in `ios/python/native.json`). `ios/tools/build_python.py` builds it. It
installs the runtime packages pinned in `uv.lock`, compiles lz4 and
pycryptodome for iOS, and turns every compiled module into its own framework,
as iOS requires.

- Python loads only when Tools opens, so normal play is unaffected.
- Opening Tools stops the game server. Edits go through the server's own
  save code, and each one is backed up first.
- The game keeps its own copy of your data, so closing Tools asks you to
  restart the game: tap **Close game**, then open NieR again.
- The original master data is bundled, so content presets work without
  importing it.

## Real-time battles

Open **Pod Programs → Mods → Battle**, check **Real-time battles** and save.
The switch starts off. Clear it and save to restore turn-based combat.
The next wave uses the saved mode, so the current wave can finish normally.

In a regular quest, drag on the left to steer and tap or hold **Attack** on
the right. **Dodge** dashes in the direction you are moving. Release the
stick first for a backstep. **Target** cycles enemies and **Switch** changes
party members. A solid diamond marks you and an open diamond marks your
target. Tap **MODS** and then **Camera Style** for another camera.
Tutorials, auto-repeat, Arena and Big Hunt keep their original rules.
Enemies mix **QUICK** and **HEAVY** attacks. A switch just before an attack
lands is an **ASSIST** that makes it miss. A counter shows your hits in a
row. [Play](PLAY.md#battles-and-camera) has the rules.

## Controller

The buttons are listed in the README and in Pod Programs → Controller. On a PlayStation controller
the Create button opens the battle menu and the game's Menu. iOS normally uses that button for
screenshots and recordings; the game switches that off while it has the controller and restores it
when the app leaves the foreground or the controller disconnects. The DualSense touchpad moves the
cursor, and pressing it taps.

## Sign-in

The game's account page opens in Safari, which sends the game to the
background. The launcher asks iOS for a short time to keep running in the
background, so the page can still reach the server. Finish signing in quickly.

## Checks

Run these checks from the repository root. The controller test uses a
temporary iPhone simulator and needs no game files. The launcher smoke
test uses the master data from an iOS build.

```sh
uv sync --locked
uv run --locked python scripts/prepare.py
uv run --locked python -m pytest ios/tools
ios/tools/test_controller.sh
ios/tools/simulator_smoke.sh .build/ios/master/20240404193219.bin.e
```

The smoke test runs the real launcher and server in a stand-in app. It
covers the setup screen, server start, sign-in page, saves, restart and folder
import. It cannot run the game itself.

To drive a connected device, build the controller once and use
`ios/devtools/device.py`:

```sh
xcodebuild -project ios/devtools/LunarDevice.xcodeproj -scheme Control \
  -destination 'id=<UDID>' -derivedDataPath .build/ios-devtools \
  -allowProvisioningUpdates LUNAR_TEAM=<team ID> LUNAR_BUNDLE_ID=<bundle ID> build-for-testing
export LUNAR_DEVICE=<UDID> LUNAR_BUNDLE_ID=<bundle ID>
uv run --locked python ios/devtools/device.py screenshot shot.png
uv run --locked python ios/devtools/device.py tap 0.5 0.5
```
