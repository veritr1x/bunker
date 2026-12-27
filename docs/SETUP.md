# Install and update Bunker

[Open the builder](https://veritr1x.github.io/bunker/) · [Game files](#game-files) · [Updates](#updating) · [Troubleshooting](#troubleshooting)

[Android](#play-on-android) · [iPhone and iPad](#play-on-iphone-or-ipad) · [Mac](#play-on-a-mac) · [Windows](#play-on-windows) · [Linux](#play-on-linux) · [Switch homebrew](SWITCH.md)

## Build in your browser

Use a desktop browser with about 2 GB of free memory. The browser processes your files locally.
Choose the platform you want to play on and select the [matching game and master files](../README.md#what-you-need).
The builder checks the edition. Keep the resource dump for the first launch.

Many downloads of the Android game come in two parts. Choose the whole `.apkm`, `.xapk` or `.apks`
file, or both APKs inside it at once: `base.apk` and the one with `arm64_v8a` in its name (on a
phone, hold the first one to choose two). The page puts the original APK together from them.

### Android signing

- **The Android APK is signed with a public key**, so you can install it directly. The game still
  displays 3.7.1. Android uses Bunker's release number to order updates. For example, Bunker 2.8.1
  uses version code 2008001. Keep the same App ID and signing key for updates. Android rejects
  older APKs with lower version codes, including earlier builds that kept the game's original code.
  The key ([`web/signing/bunker-key.p12`](../web/signing/bunker-key.p12),
  password and alias `bunker`) is public: anyone can sign a build that installs over yours. To
  avoid that, re-sign with your own key, and keep using that key for updates. To switch to a
  different key, you must uninstall the app first, and that deletes its data.

### Apple signing

- **The iOS IPA is unsigned.** Install it with Sideloadly or AltStore, or sign it with your own
  certificate. Keep the same bundle ID for updates.

### Mobile build options

- **The Android web build has no in-game Facebook account link**, because that patch needs a
  decompiler. Offline play, Pod Programs, the Archive and save backup and import all work. The
  iOS web build is the same as the command-line build.
- **Experimental: port offset.** If another app on the device already uses the game's local
  ports (8003, 8080 or 3000), the launcher tells you. A build with a port offset moves all three.
- **Experimental: custom name (a second copy).** Give the build an App ID and a name, and it
  installs as a separate app beside the one you have, with its own saves and game files, for
  example `com.example.nier2` and "NieR 2". The page checks the ID as you type (Android: letters,
  digits and `_`; iOS: letters, digits and `-`; parts separated by dots). With the same port offset
  as your other copy, only one copy can run at a time; give it its own offset (for example 10000)
  to run both. Use the same App ID, name and offset for every update. Android's in-app updates keep
  them by themselves; on iOS, sign with the same App ID.

- **Android regions:** Global (English/Korean) and Japanese 3.7.1 ARM64 APKs are
  detected automatically. Japanese support is experimental; emulator startup and
  opening gameplay are checked. See [Android regions](ANDROID-REGIONS.md).
- **The Japanese IPA** (`com.square-enix.NieRSPjp`) builds too, detected by its code, with
  `20240405123139.bin.e`. It is experimental and has not yet been played on a device; see
  [The Japanese game](IOS.md#the-japanese-game).

## Game files

Copy the resource archive to your device and choose it in Bunker. The app unpacks only `revisions/0`, the part the game uses. It skips the other 817 revisions,
which are 28 GB of old catalogs. A `.zip` of the dump works too. While importing, you need free
space for the archive plus about 25 GB. You can delete the archive afterwards.

Or extract just that folder yourself:

```sh
# Android
7zz x ~/Downloads/resource_dump_android.7z 'revisions/0/*' -o"$HOME/Downloads/android-dump"

# iPhone/iPad
7zz x ~/Downloads/resource_dump_ios.7z 'revisions/0/*' -o"$HOME/Downloads/ios-dump"
```

or on the phone with an app such as ZArchiver. A full extraction also works, because the app
copies only revision 0. But it needs about 49 GB free while extracting.

Android and iOS files are different. Use the dump for your platform.

Optional: the following command turns the extracted files into a ready `assets` folder and checks
it. Use it when you copy files into the app with Finder, because Finder skips the
app's own import.

```sh
uv run --locked python scripts/prepare_assets.py --source ~/Downloads/android-dump \
  --output phone-assets/android/assets
```

## Play on Android

1. Install the APK, from the web builder or your own build.

2. Open it and tap **Choose** under **Game files**. Then choose the resource dump's `.7z` or an extracted folder, which Bunker copies or uses in place, or paste a link to the `.7z` (a progress bar shows the time left).

3. Tap **Deploy**. The server starts and the game opens.

On later launches, the Bunker opens and starts the game by itself, unless **Auto deploy** is off
in the ⋮ menu: then it opens on the launcher and waits for **Deploy**. To return to it, tap the Lunar
Tear notification, or long-press the NieR icon and choose **Open the Bunker menu**. **Pod Programs** and **Archive** are on the Bunker. Pod Programs opens beside the
running game, and a change sends the game to its title screen to load it. Tap **⋮** for save backup and
import, the Lunar Tear log and its export, Auto deploy, Display (light/dark/system), settings, help and about.

On Android 11 or later you can select **Extracted folder → Use in place** to
avoid a second copy. Grant **All files access** when prompted. Keep the folder in
place. See [Android import options](BUILD.md#4-prepare-the-phones-game-files).

## Play on iPhone or iPad

1. Install the IPA, from the web builder or your own build, signed with Sideloadly, AltStore or your own certificate.

2. Open it and tap **Choose** under **Game files**. Then choose the resource dump's `.7z` or an extracted folder, which Bunker copies or uses in place, or paste a link to the `.7z` (a progress bar shows the time left).

3. The server starts and the game continues. A three-finger double-tap opens the launcher during play
   (⌘B with a keyboard). Long-pressing the NieR icon on the Home Screen offers **Bunker menu**,
   which opens the launcher too.

Tap **⋮** for Lunar Tear control, Auto deploy, master-data import, save backup and restore, the Lunar Tear log and its export, Display (light/dark/system), help and about.
With **Auto deploy** off, the launcher opens over the game at each launch until you tap **Deploy**;
Lunar Tear still starts with the app. **Open Pod Programs** and **Open Archive** are on the Bunker itself.

To use a folder from an external drive, leave it connected while playing. For Finder,
iCloud Drive, partial downloads and local copies, see [iOS game files](IOS.md#game-files).

## Play on a Mac

The iPhone/iPad build runs natively on a Mac with Apple silicon (M1 or later), as an iPad app.
For Windows and Linux, see [Play on Windows](#play-on-windows) and [Play on Linux](#play-on-linux).

1. Sign the IPA with your own Apple developer team (see [iOS](IOS.md#build)). The
   provisioning profile must include the Mac: add its **Provisioning UDID** (System Information ›
   Hardware) as a device. Sideloadly and AltStore install only on iPhone and iPad.

2. Build with a port offset. On a Mac, the game shares ports with all other apps.
   Development servers often use port 3000:
   ```sh
   uv run --locked python scripts/build.py --ipa ~/Downloads/com.square-enix.NieRSPww_3.7.1.ipa \
     --master ~/Downloads/20240404193219.bin.e --port-offset 30000 \
     --bundle-id <your bundle ID> --sign-identity <identity> --profile <profile>
   ```
   Keep the same offset for every update.

3. Double-click `artifacts/bunker.ipa`; macOS installs it into Applications as **NieR**.

4. Open NieR and click **Choose** under **Game files**, as on iPhone. The app can read only files
   you pick there.

5. **Bunker › Open Bunker** (⌘B) opens the launcher during play.

To update, quit NieR first and double-click the new IPA. If Applications then has more than
one NieR (for example **NieR 2**), keep the newest and move the others to the Trash. They all share
the same data.

## Play on Windows

For the [native Windows player](https://github.com/veritr1x/reincomp/blob/main/docs/windows-web-builder.md), choose **Windows** and supply the Android files.
Save the EXE and its matching PAK together in a writable folder. Open the EXE,
choose the Android resource pack, then select **Deploy**. Install Global and
Japanese editions in different folders to keep saves and settings separate.

For the older emulator option, see [Bunker.exe and the Android Emulator](WINDOWS.md).

## Play on Linux

For the [native Linux player](https://github.com/veritr1x/reincomp/blob/main/docs/linux-web-builder.md), choose **Linux** and supply the Android files.
Extract the TAR into its own writable folder and run `./Play.sh` there.
The first launch downloads and verifies the matching runtime. In Bunker,
select the Android resource pack and choose **Deploy**.

For the older Android option, see [Waydroid and the Android Emulator](LINUX.md).

## Updating

**Export a save backup** before changing installations. Open **Options**
(**⋮** in the original launcher) to find the backup and update commands.

**Import save backup** accepts a ZIP or `game.db`. It keeps the receiving
device's content calendar, speed and custom banners. On a fresh installation,
or if an earlier import reset your calendar, choose the schedule again in
**Pod Programs → Content**.

On Android, choosing a file immediately adds all its players to the existing
list. Your active player stays signed in. Choose **Pod Programs → Players**
to switch. Importing the same file again adds another copy of each player.

You can also import a dump of an official account's user tables in a ZIP of
`EntityIUser…Table.json` files, as made by the save tools written before the end of
service. The imported player keeps their level,
costumes, weapons, memoirs, decks and progress. Missions keep the progress the
game counted. A dump has no gift box, friends or summon pity counts, so those
start empty, and the player gets a new ID. It has no play history either: the
profile's counters start from what the dump's missions and collection show,
which is the least the player did. Event summons, picture books and black
birds found start at 0. Use a dump from the same edition (Global or Japanese)
as the game. To see what a dump holds without importing it:

```sh
bunker-server saves convert -from userdata.zip -out game.db
```

Bunker checks for a newer release when the launcher opens and the device is
online. It then shows an update notice with **What's new**, **Update**, **Later** and
**Skip** (**Web builder** instead of Update when the app can't update itself). It does not check
when offline. An update downloads only Bunker's own files. It reuses the game files already in the
app.

- **Later** hides the notice until the app next starts. **Skip** hides that version until a newer
  one is released.
- **Check for updates now** in the ⋮ menu checks straight away and shows a skipped version again.
  Clearing **Check for updates** turns the automatic check off.

- **Android:** Update rebuilds the app on the phone. Android then asks you to confirm the
  install. The first time, allow NieR to install apps. Only builds signed with the public Bunker
  key (every web build) can update themselves. To update a build signed with your own key, or one
  older than 1.0.0, use the web builder.
- **iPhone and iPad:** iOS only installs apps signed by your own tools, so Update builds
  `Bunker-<version>.ipa` in Files (On My iPhone/iPad › NieR) and opens the share sheet. Open it in
  SideStore or AltStore to install it on the device, or copy it to a Mac and sideload it as
  before. It needs about 700 MB free.
- **Your saves stay.** The first time a new version starts, it copies your save to Pod Programs
  › Save data as **Before update**, then updates it. An older Bunker refuses a save that a newer
  one has updated, so the save is not damaged. Install the newer version, or restore the snapshot.
- A few releases change how the game itself is patched. For those, the launcher says **This
  update needs the web builder**: build again with the same game files and install over the old app.

## Build from source

[Android build guide](BUILD.md) · [Apple build guide](IOS.md#build) · [Desktop builds](https://github.com/veritr1x/reincomp/blob/main/BUILDING.md)

### Get the code

```sh
git clone --recurse-submodules https://github.com/veritr1x/bunker.git
cd bunker
```

If you cloned without `--recurse-submodules`, run `git submodule update --init --recursive`.

### Build with the Global files

Run the build through [`uv`](https://docs.astral.sh/uv/getting-started/installation/)
with `uv run --locked python scripts/build.py ...` (see
[BUILD.md](BUILD.md#python-development-environment-uv--direnv)). `uv` uses the
project's pinned Python 3.11 environment; the build checks its tools first and
names anything missing. The first build downloads dependencies and takes several
minutes.

**Android:**

```sh
uv run --locked python scripts/build.py \
  --apk ~/Downloads/game.apk \
  --master ~/Downloads/20240404193219.bin.e
```

`--apk` also takes a split download: the whole `.apkm`, `.xapk` or `.apks` file, or one of its two
APKs with the other in the same folder.

The result is `artifacts/bunker.apk`, signed with the same public key as the web builder.
Updates with the same App ID and an equal or higher version code keep the installed build's data.

**iPhone/iPad:**

```sh
uv run --locked python scripts/build.py \
  --ipa ~/Downloads/com.square-enix.NieRSPww_3.7.1.ipa \
  --master ~/Downloads/20240404193219.bin.e
```

Result: an unsigned `artifacts/bunker.ipa`. Install it with Sideloadly or
AltStore and your Apple ID, or sign it with your own Apple developer team as described in
[iOS](IOS.md#build).

For the Japanese edition, change both the game path and the master data
to the [corresponding Japanese pair](../README.md#what-you-need).

## Troubleshooting

| Message or symptom | Fix |
| --- | --- |
| `Missing <tool>` | Follow the prerequisites for [Android](BUILD.md#2-install-the-build-tools) or [iOS](IOS.md#build). |
| Errors mentioning `filter` or `tarfile` | Run the build with `uv run --locked python scripts/build.py` (Python 3.11). |
| Gradle or `jlink` fails | Check the [Android build tools](BUILD.md#2-install-the-build-tools) and select JDK 21. |
| `Missing the iOS SDK` | Install Xcode and open it once. |
| `Install Python 3.13` | Run `uv python install 3.13`. |
| `Not the ARM64 game APK: … is missing` | The APK is only one part of a split app. The [web builder](https://veritr1x.github.io/bunker/) takes both parts together. For a command-line build, keep both in one folder. |
| The new APK will not install over the old one | Check the version code and signing key. For a downgrade error, use a current build. Earlier command-line builds used `inputs/lunar-local.keystore`. Reuse the original key where possible. Export and verify a backup before uninstalling, as uninstalling deletes local data. |
| Game files stop unpacking, fail an integrity check or show `sevenzip: error seeking: EOF` | [Test the copy on your device](#check-a-7z-import) before downloading it again. |
| Android: loading waits for minutes (for example at 20% or 60%) or shows "Failed to connect", but works in airplane mode | A VPN, proxy or "network accelerator" app was intercepting the game's requests to its own server on the phone. Builds from 2026-10-03 on send those requests directly. Rebuild, or turn the app off while playing. |
| "Port 8080 is already used by another app on this device…" (or 8003, 3000) | Another app holds one of the game's local ports. Close or uninstall it, or build with `--port-offset 30000` (or the web builder's experimental port offset) and keep using that offset for updates. ⋮ → **Check Lunar Tear** shows whether the game can reach its server. |
| Android: black screen after the logo when reopening the game from Recent apps (for example after an update) | The game was opened without its server. Builds from 2026-10-04 on open the launcher first, and it starts the server. With older builds, open the app from its icon. |
| Anything else | ⋮ → **Export logs** saves the available Bunker, game and Pod Programs logs with device information in one ZIP. Attach it to your report. Server log history is also available under `Android/data/<package>/files/logs/` on Android and in the app's `logs` folder in Files on iOS. |
| Android 17: importing a `.7z` fails with `open /proc/self/fd/…: permission denied` | Fixed in builds from 2026-10-03 on. Rebuild, or choose an extracted folder instead. |

More detail: [Android setup guide](BUILD.md) and [iOS guide](IOS.md).

### Check a .7z import

If Bunker stops unpacking a file, the archive may be incomplete, the device may have stopped
reading it, or Bunker may have trouble unpacking it. Keep the file until you know which.

1. Check that the download or transfer finished. If you chose a cloud file or an SD card,
   save a copy in **Downloads** on the device and try that copy.
2. Use **Test** in ZArchiver or 7-Zip on the **same copy Bunker read**. Opening the file list
   alone can work even when the data is damaged. On a computer you can also run
   `7z t resource_dump_android.7z` on the file copied back from the phone.
3. **If the test fails**, verify or repair the download, or copy it again from a source that
   passes the test. **If the test passes and Bunker still fails**, choose **⋮ → Export logs**.
   Include the logs, the test result and where the file was stored in your report.
   Keep the archive private. To keep playing, [extract `revisions/0`](#game-files) and choose
   the folder containing `revisions` under **Game files → Choose → Extracted folder**.

For comparison, one tested Android `resource_dump_android.7z` is **14,928,186,871 bytes**
with SHA-256 `06de0ba5011a28854d18a2a7b4d7f861561a5ff04d4f6729dd9b5d40692580e6`.
Matching that hash confirms an identical copy. Repacking the same files can change both
the size and hash, so a different archive can still work.

## Pinned upstream projects

All four are Git submodules fixed to the tested commits. Both platforms build from these exact versions.

| Project | Pinned commit |
| --- | --- |
| [Lunar Tear](https://github.com/Walter-Sparrow/lunar-tear) | `9e88aebf39a9` |
| [Lunar Scripts](https://gitlab.com/walter-sparrow-group/lunar-scripts) | `6c608f2d779e` |
| [Lunar Base](https://github.com/NMeliksah/lunar-base) | `b39154099b8f` |
| [Master-data patcher](https://github.com/NavHobbyDev/lunar-tear-masterdata-patcher) | `ab64a74403a4` |

Full pins: [upstream.lock.json](../upstream.lock.json). Credits: [third-party notes](../android/THIRD-PARTY.md).

## Status

iOS 14+ on iPhone and iPad: the opening story plays on an iPad Pro (M4), with the server running inside the game. Pod Programs and the Archive work there too, and the game runs at 120 fps with walking and battles at normal speed.

Android 9+ on ARM64. Offline opening gameplay, touch movement, content patching, save restoration and the Archive were tested on an Android 16 emulator; folder import with progress, save import and 120 fps play were tested on a Samsung Galaxy Z Fold, including a build from the web builder. The full campaign is not tested yet. Missions, summon details and the Arena (a full battle and its rewards) were tested on the Android emulator; they are not yet tested on iPhone or iPad. See [validation](VALIDATION.md).


What changed, day by day: [CHANGELOG.md](../CHANGELOG.md).
