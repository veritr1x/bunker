## AI usage disclosure

This is a **personal hobby project** built with extensive AI assistance from OpenAI Codex and Anthropic Claude for coding, integration, testing, and documentation. It is an unofficial, experimental project, not an official game release.

# Bunker

Run Nier Reincarnation and its Lunar Tear server on the same phone or tablet, on Android or iOS. After setup, no computer connection or Internet is needed to play.

- **Android:** one APK with the launcher, server, content patcher and save editors.
- **iPhone and iPad:** one IPA with the server and launcher inside the game. See [iOS](docs/IOS.md).

## The new launcher

The [visual overview, Pod Programs and Archive](docs/LAUNCHER.md) are on by
default in Bunker 2.0. **Options** (the sliders on a phone) opens the menu
called **⋮** in the original launcher. Turn off **Use new design** there if
you prefer the original layout. Your choice stays on this device.

**Esc** goes back one view at a time. In the Archive, press **Esc** or use
**Close** to return from full artwork. In the in-game overview, **Esc**
returns to play.

## Features

- **Offline play.** The game and its Lunar Tear server run on the same device. After setup, it
  needs no computer or Internet connection. In-game downloads load from the device, even in
  airplane mode.

- **The Bunker**, the launcher: imports the resource dump (`.7z`, `.zip` or an extracted folder,
  copied or used in place), starts Lunar Tear and opens the game, and checks that the game can
  reach it. Turn off ⋮ → Auto deploy to have it open on the launcher until you tap Deploy.

- **Pod Programs**, on the device:

  - **Content patcher**: events and shops, with presets and rollback.

  - **Save data**: automatic snapshots, backups and restore.

  - **Players**: choose which player the game signs in as, or start a new one, and set a
    player's Arena points (0 to 999,999; 52,000 is rank 1). The points count for the week's
    and season's rewards like any others.

  - **Editors**: items, costumes, weapons, companions, upgrades, memoirs and more.

  - **Summon rates**: the odds of the next summons.

  - **Gift**: send yourself anything the game can hold, from gems and summon tickets to
    characters, weapons, memoirs and debris, sorted by what each is for. It arrives in the game's
    own Gift Box as "From Bunker, with love." and is claimed there like any other gift, with the
    game still running.

  - **Mods**: optional changes to how the game plays, all off by default, in nine groups.
    Quests: free stamina, unlimited daily plays, free skips, quest rewards and EXP ×2 to
    ×10. Items & shops: stamina items and premium tickets that arrive as gold and gems, unlimited
    restocking shop items, Lost Items that give gems. Summons: no duplicate ★4, summon medals
    traded for gems. World: friends from the story, and story characters, which lets you walk
    the main story and the Cage as any costume in place of a protagonist. Challenges: hard
    enemies, weakness only and slow skills, for a reward bonus up to ×10. Camera: the free
    camera, below. Under **Startup**, turn on **Skip splash screens and startup videos**
    and save. From the next launch the game skips the opening notice, logos, sound reminder
    and automatic movies after login. Tap to Start, story scenes and movies you select
    yourself stay available. Skipping a movie leaves its watched status unchanged.
    **Skip Mama’s daily news** is a separate choice and keeps feature introductions and login bonuses.
    Under **Interface**, hide the mission and gift counts or hide Mama’s roulette button.
    Hiding counts leaves your rewards in Missions and Gift Box for you to claim. Gifts can still expire.
    Startup and interface changes take effect on the next launch.
    "Comfort" turns on the Comfort Mod's set and "Everything" turns on the gameplay mods
    except challenges. Presets leave Battle, Startup, Interface and Camera alone. Most of the Comfort set comes from the
    [Lunar Tear Comfort Mod](https://github.com/NavHobbyDev/lunar-tear-comfort-mod) by NavHobbyDev.

  - **Voice language** (in the game, not Pod Programs): a new player chooses English or
    Japanese voices before entering a name, on the game's own Settings > Game screen cut down
    to the voice choice. It applies at once, without a restart, and is asked once per device.
  - **Real-time battles** is a switch under **Pod Programs › Mods › Battle**. Check it
    and save to control one party member in ordinary quest battles. Clear it and save
    to return to turn-based play. The change applies at the next wave, even during
    a quest. Tutorials, Arena, Big Hunt and auto-repeat keep their usual rules.
    A solid diamond marks **YOU** and an open one marks your **TARGET**.
    On touchscreens, drag on the left to move and tap or hold **Attack** on the right.
    Tap **Dodge** while steering to dash, or let go of the stick to step back.
    **Target** cycles enemies and **Switch** selects the next available party member.
    On desktop, use **WASD**, **J**, **K**, **T** and **Q / E** respectively.
    A controller uses the left stick, **X / Square**, **B / Circle**, right stick
    click and the shoulder buttons. Party skills keep their usual controls.
  - **Battle mods** (in the game, not Pod Programs): in Arena battles a **MODS** button beside
    fast-forward opens **BATTLE MODS**, the game's own dialog, with No death (your characters
    cannot be defeated), One hit (any hit defeats an opponent) and Zero cooldown (your skills
    are always ready). Each takes effect at once, mid-battle too; the battle pauses while the
    dialog is open. The choices are kept for later battles and after a restart. Other battles
    are left as they are unless you turn on the dialog's fourth row, **Story Battles**: the
    button and the three mods then work in quests and story battles too, until you turn it
    off. It is off at first; without an Arena battle to open the dialog in, add the line
    `story=on` to `battle_mods.conf` beside the saves. A fight the story means you to lose
    may not play out as written with the mods on.
  - **Free camera** works in the story's 3D scenes and the 3D Viewer. Enable it under
    **Mods › Camera**, then tap **CAM**, press both sticks or press **F6** on desktop.
    Drag on the left to move and on the right to look. On a controller, the left stick
    moves, the right stick looks, the triggers lower and raise the camera and A speeds it up.
    Once you have the shot, choose **TURN** (X or F7) to follow the character's turns
    smoothly. Start behind them to keep a back view, or beside them to keep a profile.
    Movement uses the game's normal camera direction while the shot swings around.
    **FIXED** (Y or F8) follows their movement while facing the same world direction.
    Both keep your framing and zoom and give movement back to the character.
    Tap the selected mode or **CAM** to detach in place. Tap **CAM** again to restore
    the game camera. The controls hide after three seconds. Tap the scene to show them again.

  - **Deck Builder**: decks for the Arena and for Subjugation, from what you own or with
    everything maxed. Each deck shows its characters and gear, why each piece was picked, the
    game's exact Force and its win rate; filter by element, strategy, effects and characters,
    sort by best match, Force or fewest pieces to add, and write it to the Arena or Loadout deck
    you pick, with a snapshot taken first. All maxed is ranked from all 3.2 million decks of the
    playable costumes, fought ahead of time in their best gear and karma.

  - **Story Jump**: bring a save forward to the start of a main-story chapter, or a quest in
    one, without playing what comes before. Every quest before it counts as cleared and gives
    its first-clear rewards (the characters, weapons, companions and gems the story gives), the
    story tutorials before it are done, and the game picks up there. Season 2 asks which route;
    a preview lists what a jump gives, and a snapshot is taken first. Forward only.

  - **Mission Editor**: every mission by category, with what the save has done of each. Tick one
    to complete it, ready to claim in the game or as already claimed; untick it to reset it.
    Whole categories, or every mission, can be completed or reset at once. A snapshot is taken
    first.

  - **Start a new day** (Content): everything daily starts over at once.

  - **Display**: frame rate up to the screen's maximum refresh rate, and resolution up to the
    screen's own, or one and a half or two times it: the game draws larger and the picture is
    shrunk to the screen, which smooths the stair-stepped edges of its 3D at the cost of that
    many more pixels every frame. Walking, battles and the Flying Mama minigame keep their normal speed.
    Experimental: it uses more battery.
    At 120 fps, 1080p is easier on the GPU than the screen's own resolution.
    On an iPad with Stage Manager the game's window can be resized, or moved to an external
    display such as a TV and made full screen there; the picture is stretched to the window,
    or keeps the game's shape with black bars.

    **Scene color** adjusts saturation, hue, warmth, contrast and midtones in 3D scenes.
    Saturation starts at **100%**. Under **3D shadows**, try **Enhance shadows** for
    High (2048) resolution, 120% cast strength and 25% dark detail. Ultra (4096) uses
    more graphics memory. Dark detail helps reveal textures even with cast shadows off.
    Save and restart the game to apply the changes.

    **Scene HDR** is experimental and starts off. Android 10 and later need an HDR10
    display and a compatible 10-bit OpenGL ES driver. On iOS and iPadOS 16 and later,
    the game uses Metal on screens with extended dynamic range. Other setups keep
    SDR and can still use scene color and shadows. Adjust paper white for ordinary
    surfaces, peak brightness for small highlights and UI brightness for menus.
    In 3D scenes the renderer looks for the original floating-point lighting and
    checks it against the camera image. When those textures are unavailable it
    brightens small highlights in the final image. That fallback cannot recover
    detail already clipped to white.
    A server keeps separate settings for Android, iOS, Windows and Linux clients.

  - **Texture packs** lets you add packs of replacement textures from a link or a file, and switch each
    on or off. Bunker ships none. See [Texture packs](docs/TEXTURE-PACKS.md).

- **Archive**, read from your game files: the whole story by season and chapter, with the speaker of
  each line, the records, every costume with its art, story and voice lines, 3D models with field
  and battle motions, the soundtrack, a gallery, the movies (full screen in landscape on Android,
  in the system player on iOS), and search. The game keeps running while it is open.

- **Missions**: daily, challenge, special and mission pass missions progress
  and pay their rewards (Lunar Tear left them at 0). The first time, progress already in your
  save is counted. Missions also cover the daily quest set reward, skipping
  several quests at once, and story choices.

- **Second screen** (Android, two-screen handhelds such as the AYN Thor): the lower display
  shows a Map of the chapter you are in (where you are, followed as you walk; start points,
  scarecrows and pickups, with a list of what is left to find; drag and zoom), a
  Battle tab with the fight's HP, skill cooldowns and wave, the quest's missions, enemies and
  drops, and a Bunker tab that opens the launcher, Pod Programs and the Archive below while the
  game plays on above. The game's Bunker button opens that tab. ⋮ › Second screen sets Auto, On
  or Off. Tested on an emulator only; see [validation](docs/VALIDATION.md).

- **Optional Server Mode**: Optionally, run bunker server and play from Android, iPhone,
  iPad and reincomp's Windows and Linux players. Each launcher has a Server setting for the
  computer's name or IP address. A device that names a server needs no game files of its own:
  the save, Pod Programs, the Archive, and the Display and Controller settings come from the
  server. For one player, with no password and no encryption, on a network you trust.
  See [one server](docs/REMOTE.md).

- **Arena**: battles against computer players on a ladder of 5,000, with decks
  raised to match yours. Points, grades, rank, win rewards, battle points,
  history, defense battles while you are away, weekly rewards and season
  rewards. Each season lasts four weeks, then the next starts from 0 points
  with a new ladder; your final rank pays the season's rank reward. Once
  Deck Builder has been opened, computer players field its decks, matched to
  how strong yours are. Opens after quest 61, as in the original.

- **Summon rates** (Pod Programs, experimental): the ★4 and ★3 rates, the
  costume and featured shares, the 10-draw guarantee and the multi-step boost;
  the game's Rates page shows them.

- **Summon details**: each banner's Details page lists its dates, cost,
  medal exchange, featured items and every item with its rate (names come
  from the Archive once it has been built).

- **Server fixes**: friend actions and other calls that Lunar Tear did not
  answer no longer fail. Shop purchases add their items to the inventory.
  If the game was closed during a download, reward icons that stayed blank are
  downloaded again.

- **Game Mode**: the app tells the system it is a game, so iOS Game Mode and Android's Game Mode and
  Game Dashboard work with it.

- **Light and dark**: follows the device, or choose one in ⋮ → Display.

## Android and iOS controller controls

Pair an Xbox or PlayStation controller in the device’s Bluetooth settings, or connect it over USB.
Buttons act directly on the screen the game shows. Pod Programs → Controller shows this table on the
device and holds the settings: cursor speed, stick dead zone, the battle and menu buttons, walking,
the DualSense touchpad and the cursor ring’s fade. With the free camera turned on (Mods › Camera),
press both sticks together to fly the camera. The sticks move and look, the triggers lower and raise
the camera, A speeds it up and B is still Back. X / Square follows the character's turns and
Y / Triangle keeps a fixed angle. Press both sticks to detach, then again to switch it off.

| Button (Xbox / PlayStation) | Field | Battle | Menus |
| --- | --- | --- | --- |
| Left stick | Move | Move | Scroll the list under the cursor |
| D-pad | Move | Up: Auto. Right: double speed | Scroll the list under the cursor |
| Right stick | Move the cursor | Move the cursor | Move the cursor |
| A / Cross | Tap at the cursor, or hold and drag. With the cursor at rest: OK on a dialog, Yes on a question, or examine, enter or talk | Tap. With the cursor at rest: OK on a dialog | Same as in a battle |
| B / Circle | Go back; closes a dialog or an item’s pop-up | Same | Same |
| X / Square | Auto-run on or off | Weapon skill 1 of the selected character | — |
| Y / Triangle | Skip | Weapon skill 2, or Skip when a Skip button shows | Skip |
| LB, RB / L1, R1 | — | Previous, next character | Previous, next tab of the menu bar |
| RT / R2 | — | Character skill of the selected character | — |
| LT / L2 | — | Open or close the companion skills | — |
| Left stick press / L3 | Walk on or off | — | — |
| Right stick press / R3 | — | Next target | — |
| Menu / Create | Open or close the game’s menu | Battle menu | Menu |
| View / Options | Open Bunker or return to the game | Same | Same |

In a battle the cursor ring rests on the selected character’s portrait. While the companion skills are
open, X, Y and RT (Square, Triangle and R2) use companion skill 1, 2 and 3 instead. A button presses the game’s
own button, so a skill that is cooling down, a locked Auto button or anything behind a dialog does
nothing. The ring fades a second after the cursor last moved; from then on A confirms: it presses a
dialog’s OK (or its Close when that is its only button), answers Yes where the field asks, or uses the
field’s mark over something to examine, enter or talk to. Move the cursor and A taps again. On iPhone and iPad, a finger on the
DualSense touchpad moves the cursor and pressing it taps; the Create button is the game’s while the
game is in front, so it takes no screenshots there.

## Screenshots

| The Bunker (launcher) | Options menu | Pod Programs |
| :---: | :---: | :---: |
| <img src="docs/screenshots/bunker.webp" width="220" alt="The Bunker: game files ready, Lunar Tear standing by, Deploy and Open Pod Programs"> | <img src="docs/screenshots/options.webp" width="220" alt="The options menu: data import and export, logs, display, settings, help and about"> | <img src="docs/screenshots/pod-programs.webp" width="220" alt="Pod Programs: content patcher, save data, players, items, costumes, weapons, upgrades and memoirs"> |
| **Players** | **The Bunker, dark** | **Pod Programs, dark** |
| <img src="docs/screenshots/players.webp" width="220" alt="Players: the one in use is marked, with New player to start another"> | <img src="docs/screenshots/bunker-dark.webp" width="220" alt="The Bunker in dark mode"> | <img src="docs/screenshots/pod-programs-dark.webp" width="220" alt="Pod Programs in dark mode"> |
| **Archive: characters** | **Archive: movies** | **Display: frame rate** |
| <img src="docs/screenshots/archive-characters.webp" width="220" alt="Archive characters: the playable cast with their costume counts"> | <img src="docs/screenshots/archive-movies.webp" width="220" alt="Archive movies: a movie playing above the list for Season 1"> | <img src="docs/screenshots/display-frame-rate.webp" width="220" alt="Display: frame rate choices from 30 fps to the screen maximum"> |

Light or dark follows the phone, or choose one in ⋮ → Display. Screenshots are from Android; iPhone and iPad look the same.

## Build in your browser

**[Open the web builder](https://veritr1x.github.io/bunker/)** and select your
platform. Choose your own game file and master data, then download the build.
The browser processes both files locally.

Limitations:

- **You still need your own files**: the original 3.7.1 ARM64 APK or a decrypted 3.7.1 IPA, the
  `20240404193219.bin.e` master data (`20240405123139.bin.e` for the Japanese APK or IPA), and the resource
  dump. Other versions are refused.
- **The Android APK is signed with a public key**, so you can install it directly. Every web build
  installs over the previous one. The key ([`web/signing/bunker-key.p12`](web/signing/bunker-key.p12),
  password and alias `bunker`) is public: anyone can sign a build that installs over yours. To
  avoid that, re-sign with your own key, and keep using that key for updates. To switch to a
  different key, you must uninstall the app first, and that deletes its data.
- **The iOS IPA is unsigned.** Install it with Sideloadly or AltStore, or sign it with your own
  certificate. Keep the same bundle ID for updates.
- **A Windows build is two downloads**, the EXE and its data file. Keep them in one folder.
  Windows and Linux builds are [reincomp](https://github.com/veritr1x/reincomp)'s
  players and appear once its release for this Bunker version is published.
- **Use a desktop browser** with about 2 GB of free memory. Phones may run out of memory.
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
- **The resource dump is not part of the build.** Put its `.7z` on the phone and choose it in
  the app. The app unpacks only the files the game uses. On Android, you can do all of this
  without a computer. On iPhone and iPad, you usually need a computer once to sideload the IPA.
- **Android regions:** Global (English/Korean) and Japanese 3.7.1 ARM64 APKs are
  detected automatically. Japanese support is experimental; emulator startup and
  opening gameplay are checked. See [Android regions](docs/ANDROID-REGIONS.md).
- **The Japanese IPA** (`com.square-enix.NieRSPjp`) builds too, detected by its code, with
  `20240405123139.bin.e`. It is experimental and not yet played on a device; see
  [The Japanese game](docs/IOS.md#the-japanese-game).

To build everything locally instead, follow the step-by-step guide below.

## Updating

From version 1.0.0, Bunker checks for a newer release when the launcher opens and the device is
online. It then shows **Bunker 1.1.0 is available** with **What's new**, **Update**, **Later** and
**Skip** (**Web builder** instead of Update when the app can't update itself). It does not check
when offline. An update downloads only Bunker's own files. It reuses the game files already in the
app.

- **Later** hides the notice until the app next starts. **Skip** hides that version until a newer
  one is released.
- **Check for updates now** in the ⋮ menu checks straight away and shows a skipped version again.
  **Check for updates** turns the automatic check off.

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

## Play on Android

1. Install the APK, from the web builder or your own build.

2. Open it and tap **Choose** under **Game files**, then choose the resource dump's `.7z` or an extracted folder, to copy or use in place, or paste a link to the `.7z` (a progress bar shows the time left).

3. Tap **Deploy**. The server starts and the game opens.

On later launches, the Bunker opens and starts the game by itself, unless **Auto deploy** is off
in the ⋮ menu: then it opens on the launcher and waits for **Deploy**. To return to it, tap the Lunar
Tear notification, or long-press the NieR icon and choose **Open the Bunker menu**. **Pod Programs** and **Archive** are on the Bunker. Pod Programs opens beside the
running game, and a change sends the game to its title screen to load it. Tap **⋮** for save backup and
import, the Lunar Tear log and its export, Auto deploy, Display (light/dark/system), settings, help and about.

## Play on iPhone or iPad

1. Install the IPA, from the web builder or your own build, signed with Sideloadly, AltStore or your own certificate.

2. Open it and tap **Choose** under **Game files**, then choose the resource dump's `.7z` or an extracted folder, to copy or use in place, or paste a link to the `.7z` (a progress bar shows the time left).

3. The server starts and the game continues. Three-finger double-tap opens the launcher during play
   (⌘B with a keyboard). Long-pressing the NieR icon on the Home Screen offers **Bunker menu**,
   which opens the launcher too.

Tap **⋮** for Lunar Tear control, Auto deploy, master-data import, save backup and restore, the Lunar Tear log and its export, Display (light/dark/system), help and about.
With **Auto deploy** off, the launcher opens over the game at each launch until you tap **Deploy**;
Lunar Tear still starts with the app. **Open Pod Programs** and **Open Archive** are on the Bunker itself.

## Play on a Mac

The iPhone/iPad build runs natively on a Mac with Apple silicon (M1 or later), as an iPad app.
For Windows and Linux, see [Play on Windows](#play-on-windows) and [Play on Linux](#play-on-linux).

1. Sign the IPA with your own Apple developer team (see [iOS](docs/IOS.md#build)). The
   provisioning profile must include the Mac: add its **Provisioning UDID** (System Information ›
   Hardware) as a device. Sideloadly and AltStore install only on iPhone and iPad.

2. Build with a port offset. On a Mac, the game shares ports with all other apps.
   Development servers often use port 3000:
   ```sh
   python3.11 scripts/build.py --ipa ~/Downloads/com.square-enix.NieRSPww_3.7.1.ipa \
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

For the native x86-64 player, choose **Windows** in the web builder. Use
the original Global 3.7.1 ARM64 APK with `20240404193219.bin.e` or, on a
JP-enabled build, the Japanese APK with `20240405123139.bin.e`. The builder
checks both files and selects the runtime. Keep the EXE and PAK together
in a writable folder, start the EXE and select your Android resource dump.
Japanese and Global players keep separate saves.

Experimental. Each release includes `Bunker.exe`, which runs the Android build in Google's
Android Emulator. The first time, it downloads the emulator and an Android 16 image from Google
(about 2.3 GB, after you accept Google's license). Then it creates a phone next to itself,
installs your `bunker.apk`, copies in the game files from the resource dump's `.7z` and opens
the game. Later starts need no Internet. You need Windows 10 or 11 on an Intel or AMD processor,
with Windows Hypervisor Platform turned on. See [Windows](docs/WINDOWS.md).

## Play on Linux

For the native x86-64 player, choose **Linux** in the web builder once its
matching runtime is published. Supply one of the same APK and master pairs as on Windows,
extract the TAR, place the resource dump beside `Play.sh`, then run
`./Play.sh`. The first launch fetches the verified reincomp runtime.

Experimental. Each release includes the same program for Linux (`Bunker-<version>-linux-x86_64`
and `-linux-arm64`). With Waydroid installed, it installs your `bunker.apk` in Waydroid and copies
the game files from the `.7z` into the Bunker's own storage there, so no shared folder has to be
mounted. Without Waydroid, it uses Google's Android Emulator as on Windows. See
[Linux](docs/LINUX.md).

## Build it yourself, step by step

Everything below runs on your computer once. Playing needs only the phone or tablet.
Commands are for macOS with [Homebrew](https://brew.sh); Linux works for the Android build
with the same tools from your package manager.

### 1. Gather your own game files

None of these are included in this repository. Put them anywhere; the commands below use
`~/Downloads`.

| File | Needed for |
| --- | --- |
| Original game APK, version 3.7.1, ARM64 (`…nierspww_3.7.1…apk`) | Android |
| Decrypted game IPA, version 3.7.1 (`com.square-enix.NieRSPww_3.7.1.ipa`; the Japanese `com.square-enix.NieRSPjp` also works) | iPhone/iPad |
| Master data `20240404193219.bin.e` (`20240405123139.bin.e` for the Japanese APK or IPA) | both |
| Resource dump: `resource_dump_android.7z` and/or `resource_dump_ios.7z` | Android / iPhone/iPad |

### 2. Install the tools

Both platforms:

```sh
brew install git go protobuf python@3.11 sevenzip
```

For **Android**, also:

```sh
brew install apktool
```

Then install [Android Studio](https://developer.android.com/studio) and, in its SDK Manager,
add **Android SDK Platform 36**, **Build-Tools 36.0.0** and **NDK 27.2.12479018**. Use its
bundled JDK 21 (newer JDKs break the Android build):

```sh
export JAVA_HOME="/Applications/Android Studio.app/Contents/jbr/Contents/Home"
```

For **iPhone/iPad** (Mac only), also install Xcode from the App Store, open it once to finish
setup, then add Python 3.13 for the Tools runtime:

```sh
brew install uv
uv python install 3.13
```

### 3. Get the code

```sh
git clone --recurse-submodules https://github.com/veritr1x/bunker.git
cd bunker
```

If you cloned without `--recurse-submodules`, run `git submodule update --init --recursive`.

### 4. Build

Always run the build with `python3.11`. It checks its tools first and names anything missing.
The first build downloads dependencies and takes several minutes.

**Android:**

```sh
python3.11 scripts/build.py \
  --apk ~/Downloads/<original-game>.apk \
  --master ~/Downloads/20240404193219.bin.e
```

Result: `artifacts/bunker.apk`, signed with the public Bunker key, as the web builder signs: it
installs over any Bunker build, local or from the web builder, and keeps its data.

**iPhone/iPad:**

```sh
python3.11 scripts/build.py \
  --ipa ~/Downloads/com.square-enix.NieRSPww_3.7.1.ipa \
  --master ~/Downloads/20240404193219.bin.e
```

Result: an unsigned `artifacts/bunker.ipa`. Install it with Sideloadly or
AltStore and your Apple ID, or sign it with your own Apple developer team as described in
[iOS](docs/IOS.md#build).

### 5. Get the game files onto the device (about 21 GB)

The simplest way is to copy the dump's `.7z` itself to the phone or tablet (step 6) and choose
it in the app. The app unpacks only `revisions/0`, the part the game uses. It skips the other 817 revisions,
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

Optional: `python3.11 scripts/prepare_assets.py --source ~/Downloads/android-dump --output
phone-assets/android/assets` turns the extraction into a ready `assets` folder and checks it. Use
it when you copy files into the app with Finder, because Finder skips the app's own import.

### 6. Install and play

**Android (9 or later, ARM64):**

1. Put `resource_dump_android.7z` (or the extracted folder) on the phone, for example in
   `Download`: with a USB cable, or `adb push ~/Downloads/resource_dump_android.7z /sdcard/Download/`.

2. Install the APK: open it on the phone, or run `adb install artifacts/bunker.apk`.

3. Open the installed app, tap **Choose**, then **Archive (.7z or .zip)** and pick the `.7z`, or
   **Extracted folder: copy into the app** and pick the folder containing `revisions`. It unpacks
   or copies revision 0 into the app. A progress bar shows the time left. You can delete the
   archive or folder afterwards.

   To save 21 GB, pick **Extracted folder: use in place** instead (Android 11 or later). The app
   asks you once to turn on **All files access** for NieR in Settings. Then it reads the folder
   from where it is. Keep the folder there: if it is moved or deleted, choose it again.

4. Tap **Deploy**. The server starts on the phone and the game opens.

**iPhone/iPad (iOS 14 or later):**

1. Install the IPA (step 4).

2. Open **NieR**. The launcher appears because the game files are missing.

3. Under **Game files**, tap **Choose**, then **Archive (.7z or .zip)** and pick `resource_dump_ios.7z`, or an
   **Extracted folder** option and pick the extracted folder (the one
   containing `revisions`) from Files, iCloud Drive or a USB drive. You need about 25 GB free, plus
   space for the archive. If the folder is already inside NieR's own files (copied in with
   Finder), the app moves it instead of copying it. This is instant.

   **Link to the archive (download)** takes a link to the `.7z` (a direct link to a server that can send part of a file, or a
   Google Drive or Mega file link) and downloads only the parts holding revision 0, never the
   whole archive. It checks the free space before downloading. If the download stops, the finished
   parts are kept: choose the same link again to continue. Bunker does not say where to find the
   game files; bring your own link.

   **Extracted folder: use in place** reads a folder from where it is, outside NieR's files.
   It needs no extra space, but the folder must stay there, and a USB drive must stay connected
   while you play. iCloud Drive folders can only be copied. You can also use Finder to copy a
   prepared `assets` folder (step 5): drag it onto NieR (your device › Files) and tap **Check again**.

4. The server starts inside the game. Three-finger double-tap opens the launcher during play
   (⌘B with a keyboard, or **Bunker › Open Bunker** on a Mac), and so does **Bunker menu** when
   you long-press the NieR icon on the Home Screen.

### 7. Update later

```sh
git pull
git submodule update --init --recursive
```

Then build again with the same command. On Android, every build is signed with the same public
Bunker key, so it installs over the last. On iOS, sign with the same bundle ID. Either way, export a save backup from
**⋮** first. **⋮ → Import save backup** restores it, also on another device.
Importing a save keeps the receiving device's content calendar and custom
selection. On a new installation, choose the schedule under **Pod Programs →
Content**. A save backup by itself does not set the calendar.

### Troubleshooting

| Message or symptom | Fix |
| --- | --- |
| `Missing <tool>` | Install it as in step 2; the build lists each missing tool. |
| Errors mentioning `filter` or `tarfile` | You ran `python3`; use `python3.11`. |
| Gradle or `jlink` fails | `JAVA_HOME` is not JDK 21; set it as in step 2. |
| `Missing the iOS SDK` | Install Xcode and open it once. |
| `Install Python 3.13` | Run `uv python install 3.13`. |
| The new APK will not install over the old one | The installed app was signed with another key (command-line builds before this change made a local key, `inputs/lunar-local.keystore`). Export a save backup from **⋮**, uninstall, install the new APK and import the backup. |
| Android: loading waits for minutes (for example at 20% or 60%) or shows "Failed to connect", but works in airplane mode | A VPN, proxy or "network accelerator" app was intercepting the game's requests to its own server on the phone. Builds from 2026-10-03 on send those requests directly. Rebuild, or turn the app off while playing. |
| "Port 8080 is already used by another app on this device…" (or 8003, 3000) | Another app holds one of the game's local ports. Close or uninstall it, or build with `--port-offset 30000` (or the web builder's experimental port offset) and keep using that offset for updates. ⋮ → **Check Lunar Tear** shows whether the game can reach its server. |
| Android: black screen after the logo when reopening the game from Recent apps (for example after an update) | The game was opened without its server. Builds from 2026-10-04 on open the launcher first, and it starts the server. With older builds, open the app from its icon. |
| Anything else | ⋮ → **Export logs** saves the available Bunker, game and Pod Programs logs with device information in one ZIP. Attach it to your report. Server log history is also available under `Android/data/<package>/files/logs/` on Android and in the app's `logs` folder in Files on iOS. |
| Android 17: importing a `.7z` fails with `open /proc/self/fd/…: permission denied` | Fixed in builds from 2026-10-03 on. Rebuild, or choose an extracted folder instead. |

More detail: [Android setup guide](docs/BUILD.md) and [iOS guide](docs/IOS.md).

## Pinned upstream projects

All four are Git submodules fixed to the tested commits. Both platforms build from these exact versions.

| Project | Pinned commit |
| --- | --- |
| [Lunar Tear](https://gitlab.com/walter-sparrow-group/lunar-tear) | `63df7d70556a7` |
| [Lunar Scripts](https://gitlab.com/walter-sparrow-group/lunar-scripts) | `942dced617ea` |
| [Lunar Base](https://github.com/NMeliksah/lunar-base) | `b39154099b8f` |
| [Master-data patcher](https://github.com/NavHobbyDev/lunar-tear-masterdata-patcher) | `9b6cd167b51d` |

Full pins: [upstream.lock.json](upstream.lock.json). Credits: [third-party notes](android/THIRD-PARTY.md).

## Translating

The game and Bunker can be played in languages the game never had: its menus, items, missions and story, Mama's lines, and Bunker's own screens. Translations are plain text files in [`translations/`](translations/), sent as pull requests and checked automatically. No coding needed: see [Contributing a translation](CONTRIBUTING.md). Players load a language in Pod Programs › Language. Italiano ships with Bunker, by TedMosly.

## Status

iOS 14+ on iPhone and iPad: the opening story plays on an iPad Pro (M4), with the server running inside the game. Pod Programs and the Archive work there too, and the game runs at 120 fps with walking and battles at normal speed.

Android 9+ on ARM64. Offline opening gameplay, touch movement, content patching, save restoration and the Archive were tested on an Android 16 emulator; folder import with progress, save import and 120 fps play were tested on a Samsung Galaxy Z Fold, including a build from the web builder. The full campaign is not tested yet. Missions, summon details and the Arena (a full battle and its rewards) were tested on the Android emulator; they are not yet tested on iPhone or iPad. See [validation](docs/VALIDATION.md).


What changed, day by day: [CHANGELOG.md](CHANGELOG.md).
