# Validation

## Texture packs on the Windows and Linux players, and an upload another view of the page deleted — 2026-12-13

Host tests, one Windows computer (Windows 11, GeForce RTX 4090) and its Linux side (WSL 2, Ubuntu 24.04,
the same GPU through Mesa's d3d12 driver, the game in a 1280×720 Xvfb window). The players were reincomp
0.7.3's with the server and Pod Programs built from this commit's parent; no release was made. No phone,
iPhone or iPad was used, and no Linux computer without WSL.

- A 21.5 GB pack (43,155 files, ASTC 6×6, textures up to 4096) was sent to each player through the
  Texture packs page's own requests (`/textures/upload` in 32 MB pieces, `/textures/upload/finish`,
  `/textures/progress`, `/textures/switch`), not through a browser.
- Linux: upload 191 s, import 83 s, the page then lists the pack; switched on, the server log reads
  "43155 files from the packs switched on", the game showed its return to the title, asked for 69 MB
  and then 226.83 MB, and the field loaded with the floor near the camera visibly finer than before
  (same spot, same camera). No conversion failure in the player's logs.
- Windows: the first attempt failed at 7.7 GB with `409 {"size":0}`: the Texture packs page had been
  opened in the game's own Bunker while the file was being sent, and a view of the page removed an
  upload whenever no import was running. With this change (an upload that took a piece within the last
  60 seconds is left alone) the same pack went through: upload 276 s, import 214 s, switched on, the
  game returned to its title, downloaded and loaded the field with the finer floor. No `.error` file
  among the converted bundles.
- Host tests: `android/tools/test_textures_page.py` (41): the new test fails without the change
  (`{'size': 0} != {'size': 12}`) and passes with it; the android/tools (739), ios/tools (64) and web
  (23) lists of `scripts/unit_tests.sh` pass.
- Not checked: a pack added from a link on these players, a battle or a menu with the pack on, the
  pack's menu art on screen, removing or reordering packs there, a computer with less memory or
  graphics memory than this one, and the page in a real browser view on either player.

## Texture packs: the game stuck at its start after the packs changed while it was closed — 2026-12-13

Host tests and one Android emulator (Android 16 ARM64, Google APIs image, on an Apple silicon Mac).
No phone, iPhone, iPad or desktop player was used.

- The fault, on the build before this change: with a 23 GB pack on, a second pack was added (and
  later the first set changed again) while the game was closed. At its next start the game showed
  "Failed to connect. Retrying." before its title screen, at every start, with the packs on or off
  and after the emulator was restarted. A capture of the requests showed it asking for one title
  picture again and again (`ui/still/season1/...`): the server sent the original file (198,818
  bytes) to a game whose list named the pack's (1,160,137 bytes). The server log shows nothing,
  since bundle requests are not logged.
- Host tests: `go test ./...` in `server/` passes but for `mobile.TestMissingAssetsDoesNotOpenPorts`
  (port 3000 was held by another program on that computer). The four new tests in
  `internal/translation` fail without the change ("served ORIGINAL to a game that holds the pack's
  list") and pass with it; `android/tools/test_textures_page.py` (35) passes.
- Emulator, with the change: the game took a list with two packs on (`held.android.json` then names
  both); the second was switched off in `enabled.json` with the game closed; at the next start the
  log reads "49393 files of the list the game holds ([hd-2k bake-span]), until it takes the list", the
  title screen came up, the game took the new list (`held.android.json` then names one pack) and the
  field loaded.
- The order of the packs switched on (Move up, Move down): `go test ./mobile/` and
  `android/tools/test_textures_page.py` (40) pass. On the emulator, with two packs on, the page shows
  the note and one button on each; Move up on the second wrote `["bake-v4-6x6","hd-2k"]` to
  `enabled.json`, the page said the order changed and listed them so, and Move down put it back.
  The game was not started between the two.
- Not checked on a device: a pack removed while the game holds its list (host tests only: its files
  stay, it is not listed, and they go after the next list), iOS, a computer serving several devices
  (the packs remembered are those of the last list given to any of them), and a pack replaced by
  another build under the same id while the game holds the first (its files are replaced at once, so
  the game could ask for bytes that are gone).

## Display: one and a half and two times the screen's resolution — 2026-12-13

Host tests, one Android emulator (Android 16 ARM64, Google APIs image, on an Apple silicon Mac, its
screen 2856×1280) and one iPhone 18 Pro Max (iOS 27.2, screen 2868×1320). No Android phone, iPad or
desktop player was used.

- Host tests: `android/tools/test_display.py` (52, 3 skipped without the game library) and ios/tools (100)
  pass; `scripts/check_translations.py` passes. `LunarDisplay.m` and `render_supersample.c` compile for
  an iPhone (`clang -fsyntax-only`, iPhoneOS SDK). The whole of android/tools has 21 failures in
  `test_type_scale`, `test_calendar_timeline`, `test_archive` and `test_story_jump`; they fail the same
  way without this change.
- Emulator, `resolution=native200`: the log reads "Supersampling: 5712x2560 drawn for a 2856x1280
  screen"; screenshots stay 2856×1280. In the field the hat brim, hair, bandages and leaf edges are
  smooth where the screen's own resolution shows stair steps. The field's menu button, Loadout and a
  character's equipment opened from taps at their on-screen places.
- Emulator, `resolution=native150`: "4284x1920 drawn for a 2856x1280 screen"; edges are smoother than at
  the screen's own resolution, less than at two times.
- iPhone 18 Pro Max, a build of this change signed for the device, `resolution=native` then
  `resolution=native200` (display.conf written into the app's container, the app started again each
  time): `display.status` reads `ok`; at the same spot in the first chapter's field the walls, the
  railing, Mama's outline and the dress show stair steps at the screen's own resolution and are smooth
  at two times. Screenshots stay 2868×1320. The title's tap and the field's menu button answered at
  their on-screen places. Frame rate, heat and memory were not measured, and `native150` was not run.
- Tried first and dropped: the render pipeline's own scale (LWRP `m_RenderScale` 1.5 and 2). The game's
  pipeline does not shrink the larger picture: the screen showed a part of it, enlarged.
- Not checked: an Android phone (frame rate, heat, memory, how its compositor shrinks the picture), an
  iPad, battles, story scenes, a Japanese build, a screen
  whose larger size passes 8192 pixels, and the option together with FSR 1 or SGSR (the upscaler is
  left out above the screen's resolution; only the code path was read).

## Texture packs, and the language pack's deleted builds — 2026-12-12

Host tests and one Android emulator (Android 16 ARM64, Google APIs image, on an Apple silicon Mac; the game
drawn at 5712×2560). No phone, iPhone, iPad or desktop player was used.

- Host tests: `go test ./...` and `go vet ./...` in `server/` pass, but for
  `mobile.TestMissingAssetsDoesNotOpenPorts` (port 3000 was held by another program on that computer).
  android/tools (724), ios/tools (64) and web (23) pass; scripts (260) pass but for
  `test_serve.test_one_command_starts_both_and_ends_both_when_one_ends`, which fails on `main` too on macOS
  (`/private/var` against `/var`).
- Emulator, with test packs of two characters' colour textures at twice the size, served from the computer
  with byte ranges, the 3D Viewer as the check, and the game's download cache read after each step:
  - A pack added by link is listed off; switched on, the game shows it. Its six cache entries link to the
    pack's files.
  - Switched off while the game runs: the game returns to its title screen and shows the originals.
  - Removed while off (the game plays on), then the same files added as a pack of another name and switched
    on while the game runs: no wait at loading, no broken cache entry, none left pointing at the removed
    pack. This sequence left the game at "Loading… 50%" before.
  - A pack with a wrong md5 in its index: "A file in the pack is damaged."; nothing installed, the installed
    pack untouched.
  - Two packs on that replace the same files: the one switched on later is used (all twelve of its files
    are the cached ones).
  - A pack that is on, removed while the game runs: title screen, no wait, the other pack's files shown.
  - A pack added from a file through the page's file chooser (Android's picker, Downloads): copied in
    pieces, added, the copy deleted.
  - The Italian pack on with both texture packs on: the game in Italian, the packs' textures shown.
  - The language pack's hang: the Italian pack again under another version (a new build of the same 6,308
    bundles): after the new list was served the old build was deleted, no cache entry was broken or left
    pointing at it, and the game loaded.
  - Pod Programs in Italian shows the page with its shared words translated and its numbers written the
    Italian way; the page's own words are English until translated.
  - With the build that has the review's fixes: both packs removed (one on, one off; no cache entry broken
    or left pointing at either), the same pack added again and switched on: shown, no wait.
  - The Story characters mod with a character pack on (Mods › World, the story played as Dimos, Departed
    Gunman, whose colour textures the pack replaces): the field loaded with him in the protagonist's place;
    the served list names the language build, the banners, the packs and the motions, the pack's six files
    and the motions' are the cached ones, none broken.
- Not run: a link import interrupted and resumed, and an unfinished pack's Discard (the test packs are too
  small to stop between files; host tests cover both); a file upload refused for lack of room; a pack that
  stops fitting after the game files change (host test only).
- Not checked: an iPhone or iPad (its bridge call is unrun); the Windows and Linux players, their converter
  with a pack's bundles and its cache; a computer serving both platforms' files; a real phone's memory with
  large packs; packs of several GB.

## One server, every device (docs/REMOTE.md) — 2026-12-10

A contributor's runs, on their own devices. No iPhone or iPad was used.

- Computer: Ubuntu 24.04 x86-64, started with `python3.11 scripts/serve.py` on the Global Android resource dump
  and master (20240404193219), port offset 0, reached over a LAN and over Tailscale.
- Android (Pixel, Android 17), the APK built from this branch with `scripts/build.py`: Server set to the
  computer's address, the game played on its save with no game files on the phone; Pod Programs and the
  Archive opened from the launcher; a change in Pod Programs (gems) returned the game to its title screen
  within a few seconds; Server changed and cleared from the ⋮ menu, while stopped and while running.
- Windows, reincomp 0.6.5's package with its launcher, launcher page, server and Pod Programs built from
  the two branches (reincomp's own build steps; the recompiled player is 0.6.5's): played on the Linux
  computer's server; a wrong address reopened the launcher with the error; `-server` served the save and the
  same EXE then played on that server.
- Linux: reincomp's Linux Bunker step (build/linux_player/bunker_runtime.py) built from this branch, and its
  launcher's `--server` brought up the server, Pod Programs and the Archive. No Linux player was run.
- iOS: the iOS branch build (framework, Python runtime, the simulator's controller check) passes. Nothing was
  run on a device: the Server setting, the forwarder and the settings sync on iOS are unverified.
- Not run: a phone on a Windows computer's server; the second screen's pages (served without live values).

## Battle mods in story battles — 2026-12-10

Host only: no emulator, device or desktop player was used.

- Host tests: android/tools/test_battle_mods.py (24 pass with test_title_now.py): `story=on|off` is read and
  written, a file without the line reads as off, the Arena gets the chosen mods whatever Story Battles is,
  other battles get none with it off and the chosen ones with it on.
- battle_mods.c, battle_mods_settings.c and battle_mods_ui.c compile with gcc -std=gnu11 -Wall -Wextra.
- Not checked: the dialog's four rows on a screen (the rows are 1.2 button heights apart where three were
  1.5), the MODS button in a quest's HUD, and the player's party being found in a story battle with a guest
  or a party the story supplies.

## Content's unnamed summons — 2026-12-05

Host only: no emulator, device or desktop player was used.

- The report (an install's prepared data, catalogue() run in a process of its own): 11 tiles "Summons #N".
  Reproduced with android/tools/test_content_names_live.py on the global game data (20240404193219), the
  Android resource dump's revisions and the server's summon-list.json: prepare_data as an install runs it, then
  catalogue() with no game text where the process looks. 1.15.2 gives exactly those 11; after, 465 tiles, none
  unnamed and no two alike. The game text names 469, 470, 525 and 528-531 (text/en/gacha_title_0250200 and
  _0300300); 124 and 536-538 have no gacha.title at all (notice 1239, Bunker's recreated notice for 124).
- The CrossOver install on the Mac (reincomp-play, its own prepared data read in place, nothing written; data
  prepared by 1.15.2 as catalog format 4): with its game text (data/assets/assets/revisions, all 92
  gacha_title bundles) 1.15.2 leaves 124 and 536-538 unnamed, and all 11 without it; after, none either way
  (test_content_names_live.py --pods).
- Host tests: test_content_choices.py's InstallTiles fails without the change. Go tests of masterdata,
  service, runtime and gametime pass with BUNKER_TEST_MASTER set; `scripts/unit_tests.sh` passes (in a worktree
  with the main checkout's submodules and prepared server linked in).
- Not checked: the Choose page in a running install (prepare_data reruns once after the update, format 5).

## Content's summon names in Choose — 2026-12-05

Host only: no emulator, device or desktop player was used.

- Host tests: test_content_choices.py's SummonTiles (the two Abstract Ruler summons get their own titles, a
  paid-only twin named by its shard gets "Paid gems", weekly summons the month and free summon days the day
  they first ran, no two tiles alike, also without the game text) fail without the change;
  bunker_content_summons_test.go checks the list's first runs and paid-only summons. Go tests of
  masterdata, service, runtime and gametime pass with BUNKER_TEST_MASTER set; `scripts/unit_tests.sh`
  passes (run in a worktree with the main checkout's submodules and prepared server linked in).
- The global game data (20240404193219): the server's summon-list.json built from it (calendar off), then
  Content's Choose tiles from Pod Programs' patcher configuration, with the global English game text
  (translations/game/shop/en.json) standing in for the game's text bundles: before, 465 tiles, 290 of them
  sharing 96 names (two "Paid Only: Abstract Ruler Summons", 105 weekly summons on 11 names); after, all
  465 named apart (Abstract Ruler Summons and Paid Only: Abstract Ruler Summons), 165 of them with a date,
  "Paid gems" or a summon number. Without the game text the names are apart as well (221 marked).
- Not checked: the Choose page itself on a device, and other languages' month names.

## Event login bonuses catch up the days the calendar skips — 2026-12-05

Host only: no emulator, device or desktop player was used.

- Host tests (bunker_login_bonus_test.go) on the global game data (20240404193219), with card 9
  (open 11-17 August 2021, seven stamps): at 7 weeks a week, a login the next real day on
  18 August gives all seven stamps although the card has ended (none before the change); away
  two real days at 7 weeks a week, six (the day the clock stood on at the first reset is a day
  not played); Next week on the same real day, seven (one before); away nine real days at speed
  1 and then Next week, the jumped week's five days of the card (none before); away five real
  days at speed 1, only today's stamp, as before. Nothing is caught up on a first login, after
  the clock went back, or on another calendar than the last login's; a new loop carries on; with
  the calendar off nothing is stamped and the saved login clock is cleared. They fail without
  the change. Go tests of the whole server pass with BUNKER_TEST_MASTER set, except
  server/mobile's TestMissingAssetsDoesNotOpenPorts, which needs port 3000 (another program held
  it); `scripts/unit_tests.sh` passes.

## Content's Summons choice on every summon — 2026-12-05

Host only: no emulator, device or desktop player was used.

- Host tests: the server's side (bunker_content_summons_test.go: None closes the added and
  medal-only summons and keeps the event summons, Choose opens only the chosen ones and a chosen
  twin without its regular summon, All and game data Content did not make are left alone, the
  notice windows do not reopen what the patcher or Content closed, and the list for Content) and
  Pod Programs' (test_content_choices.py: the server's summons listed and counted, what
  content.json says for None, Choose and All, a chosen summon kept while the list is missing,
  activate writing and removing content.json). They fail without the change. Go tests of
  masterdata, service, runtime and gametime pass with BUNKER_TEST_MASTER set;
  `scripts/unit_tests.sh` passes.
- The global game data (20240404193219) patched by Pod Programs' own patcher with the arguments
  Content builds, then the server's catalog built from it (calendar off) and the premium summons
  open now counted, one per banner art, as GetGachaList lists them:
  - before the change, Summons on None: 286 open, 250 of them premium (129 the game data has by
    their medal only, 121 added from notices and banner art) and 36 event summons; on All, 475
    premium summons, while Choose listed 155;
  - after: None, no premium summon (the event summons and Mama's Dream stay); All, 472, and
    Choose lists the same 472 summons; Choose with two home banners, two other summons and a
    paid-only twin, exactly those five.
- Android emulator, the APK built from this branch, Story only: content.json and
  summon-list.json were written and the home banner showed only Mama's Dream, but the Summons
  screen stayed in fog with no tabs and no list. The game opens it on its Premium tab
  (GachaTopScreenPresenter.SetSelected falls back to label 1 when no summon is picked) and draws
  nothing when that tab has no summon. The nine ticket summons (every draw takes a summon
  ticket, 970001-970009) now always stay open and are left out of Choose, which lists 463; the
  None note says so. Host test: None leaves exactly the ticket summons; it fails without the
  change. The Summons screen with them has not been seen yet.
- Not checked: the Choose page with its tiles (the added summons' art comes from their banner
  bundles where the game files have one), iOS and the desktop players.

## Voice language for a new player — 2026-12-04

- Host tests: the step's rules (android/tools/test_voice_language.py: asked once per device,
  opened once when the name entry comes up, nothing applied while the screen sets itself up,
  the choice applied as it is made, Cancel restoring it, giving up when the screen never
  opens) and the Android and iOS wiring; they fail without the change. voice_language.c
  compiles with the NDK (-Wall -Wextra, no warnings) and with MinGW for Windows.
- Android 16 emulator (bunker_api36), global game, the library built from this branch put
  over the installed one, a new player made by freeing the device's ID in a copy of the save:
  - Tap to Start: the name entry came up and the voice screen opened over it at once, showing
    only Language > Voice (English, Japanese) with Cancel and OK; the name entry did not show
    through.
  - Japanese, OK: saved and live voice 23, voices read from "ko" (the global game's Japanese
    dub); the name entry came back; a name was registered and the prologue started.
  - English, then Cancel: English applied (voices from "en"), then Japanese put back ("ko").
  - English, OK, then another new player on the same device: no voice screen; the step hooks
    nothing once the marker is there.
- The voice was not listened to (the emulator recordings have no sound): it was checked
  through the game's own voice folder.
- Not checked: iOS (built from the same C; not run), the Japanese game (the step is off
  there), a real device, and a controller on the voice screen.
- The emulator's save, players and voice setting were put back afterwards.

## Second screen (Map, Battle and Bunker on a lower display) — 2026-12-02

No two-screen device was used. Everything here was seen on an Android 16 emulator (a copy of
bunker_api36) with a simulated second display of 1240 by 1080 at 240 dpi, the game 3.7.1 with the
20240404193219 game data, and the option set to On (Auto takes only a display Android calls built
in, which a simulated one is not).

- Host tests: the display choice, the manifest, the pages' server, the map and battle data, both
  pages, the live values' format, the player's place and the close paths (267 pass in the ten
  second-screen test files). `scripts/unit_tests.sh` passes. Connected tests on the emulator: 20 of 21 pass, with
  SecondDisplayTest among them; `UpdaterTest.testPlayerFacingErrors` fails as it does on main (it
  expects English from `Updater.explain`, which gives the catalogue's reference since the
  launcher's text was moved to the catalogue).
- Opening and closing: the second screen opened beside the game about 3 s after the game
  started, on the lower display, in a process of its own (129 MB with the map shown). The game
  kept the focus: after taps below, the focused window was still the game's. Opened in the same
  moment as the game, the game's display stayed upright with the game drawn sideways; the wait
  that fixed it is 2.5 s after the game's process appears. Taking the display away while the
  game ran closed the screen and ended its process; putting it back opened the screen again.
  Stopping the server closed it.
- Map: the chapter the save was in showed with its picture turned as the game turns it, the
  start points, scarecrows and the pickups the game had been given. Places were compared with
  the game's own Map screen for two of the four ways a picture can be turned (chapters 15 and
  16); the other two rest on the same formula. One finger moved the map; a tap on an icon
  showed its card; the chapter list followed the game and refused chapters ahead of the save.
  Two-finger zoom, and a pickup going from not found to found, were seen only in a desktop
  browser against the same pages.
- Where the player is, on the map: the game wrote the character's place five times a second
  while the second screen was open (`saves/map.now`). Standing at the chapter's first scarecrow
  the pin was on that scarecrow's icon; after a short walk it had moved along the path the same
  way, with its arrow the way walked, and the map kept it in the middle. A drag let go of it
  (Follow me unlit) and the map stayed where it was put. The place is read from the game's step
  counter: the character object's own position stayed at the level's start while it walked.
  The arrow is the way last walked (the game keeps no facing there), so it does not turn while
  the character stands. Not seen: the pin in Mama's Room (the save says when the player is
  there; host tests only), after a change of level or chapter, on a map turned the other two
  ways, during the game's auto-walk, and with the character on a moving platform.
- Notices and counts: the Notices button showed how many pickups are left in the chapters
  reached, and its list a line for each kind in each chapter, the chapter the save is in
  first; the chapter list showed how many are left in each. The lines for Lost Items, Hidden
  Black Birds and Lost Archives use the game's own sentences as its Notifications list showed
  them; the other kinds' sentences are Bunker's. The game's list gives a date with each line;
  this one gives the chapter and the number left. Tapping a line to open its chapter was not
  tried on the emulator.
- Live battle values: the game wrote them in a story quest, a three-wave event quest and an
  Arena battle, and only while the second screen was open. Removing the screen's marker removed
  the file within 2 s; sending the game to the background removed it within 3 s. The game marks a
  fight as won after its first wave and leaves it so; the file says won only on the last wave
  with no opponent left. "Paused" was never seen.
- Battle tab: in each of those three fights the lower screen went to Battle about 2 s after the
  first values, the HP bars and cooldown bars followed the fight, and the wave counted up. The
  card showed the quest's missions, each wave's enemies with element and weakness, and the drops;
  the Arena card showed the opponent's three characters. On the result screen the tab showed Won
  or Lost with the card still there, and went back to the Map when the result was left. With the
  game's process killed mid-fight the bars were gone within 3 s. A fight quit from the game's
  Resume prompt left the server's battle flag on in the save; the tab no longer reads that flag,
  and after the quit it showed the Map.
- Deck on the card: shown for a quest in play outside a fight. During a story quest that uses the
  game's temporary deck no deck was shown. In the Arena none was shown on the emulator; the card
  now takes the deck the server notes at the wave's start, checked against a save taken during
  an Arena fight (three characters with their pictures), not seen again on the screen.
- After a review of the whole change: a game left for the home screen above stayed behind it
  when a Bunker screen was opened and closed below (before, the game was brought forward). With
  the choice set to Off while the game ran, the game's Bunker button opened the launcher over
  the game and no second screen. Changed and covered by host tests only: an opponent or a
  Subjugation quest left noted by a game closed mid-fight no longer names a later quest's
  fight; a map read while its picture or level files were still missing is read again (after a
  minute, or when the screen next opens), as is a kept map file cut off mid-write; the game
  opened from the launcher on the main display goes where the launcher is, as before the second
  screen; changing the choice between Auto and On leaves an open screen open.
- Bunker tab: the launcher, Pod Programs and the Archive each opened on the lower display and
  closed back to the tab. While one was open the game kept animating and its audio player stayed
  started (read from `dumpsys audio`, not heard); the keys went to the screen below, as
  expected. After each close the game was again the focused window, and a held W walked the
  character. Pod Programs opened from the lower launcher closed back to that launcher. DEPLOY on
  the lower launcher brought the running game forward without starting it again. The game's
  Bunker button showed the Bunker tab and left the game uncovered.
- One display: with the simulated display removed and the option at Auto, the game's Bunker
  button opened the launcher over the game as before, Pod Programs and the Archive opened and
  closed, DEPLOY went back to the game and a story fight was played. No `:second` process ran
  and neither `saves/second.on` nor `saves/battle.now` was made.
- For the owner of an AYN Thor or another two-screen handheld to confirm: that Auto picks the
  lower panel (and that a phone plugged into a television is left alone); that a touch on the
  lower screen leaves the controller and the keys with the game; that the game's sound carries
  on while a Bunker screen is open below and after it closes; that the game's picture is the
  right way up when both screens open; and that nothing flickers when the second screen opens.
- Not checked: Ctrl+B with a second screen (the same code path as the Bunker button), a
  Subjugation battle and an extra quest on the Battle tab (host tests only), a change made in
  Pod Programs from the lower screen (the game goes to its title screen as before, by the same
  server code), a display unplugged while a Bunker screen is open on it, and any language but
  English.

## Quest skips on campaign subquests and the Arena opponents' force — 2026-12-01

- Skip price, found on the Android 16 emulator (bunker_api36) with 1.12.29 and
  the Original calendar: the Dark Lair's Easy quest showed a skip price of 7
  stamina and the server took 15 (`ConsumeStamina cost=15`). Skips of a story
  quest and of an event quest without a campaign, with and without stamina
  items, went through; with stamina shown at 999 (1005 on the server) a
  1000-stamina skip went through too.
- The fix on the game data (`TestSkipPriceOnTheGameData`): that skip costs 7
  during a half-stamina campaign. Over every skippable quest, the old and new
  prices differ for 189 of 4,500 on the emulator's data and date, and for none
  of 3,453 on a default install (its game-wide campaign halves every quest
  either way). The same skip on the Windows build (reincomp 0.5.1 under
  CrossOver, default data) was charged the 7 it showed.
- Arena force, from a player's log on 1.12.27: the defense deck was Arena deck
  3, whose force the game never sent (only deck 1's, once), and the list showed
  opponents at 100 and 104. `TestProfilePowerIgnoresTheUnreportedPlaceholder`
  covers a reported deck, an unreported one beside a reported one, and none
  reported.
- Host tests: `scripts/unit_tests.sh` passes; `go test ./...` passes except one
  test that needs port 3000, which another program holds on this Mac.
- Not checked: neither fix in the game itself (no build was installed), the
  refused skip's "Process failed" screen, and the reporting player's own log
  for the skip.

## The desktop builds' server and Pod Programs changes on Android and iOS — 2026-11-30

- What moved: reincomp 0.5.0 applied 88 patches to Bunker 1.12.28's server and
  Pod Programs at build time. They are now Bunker's own source (overlays,
  five `lunar-tear-zzzzzzzzzzz-*` patches, one `lunar-base` patch), with their
  Go tests. Left out as desktop-only: the Windows resource import, the desktop
  consumable names, Licenses and Contact pages, the resource index, the notice
  pack path and Notices compression. A prepare from the new sources gave the
  same tree, byte for byte, as the patches applied by hand.
- Host tests: `scripts/unit_tests.sh` passes. `go vet` is clean and `go test
  ./...` passes except three tests that fail the same way without the change
  on this Mac (port 3000 in use by another program; one test needs patched
  game data).
- Host crawl with a real save and game files: every Pod Programs page that
  needs no form input (36 routes) under Python 3.11 and 3.13, and 106 Archive
  pages of 37 kinds plus three searches under Python 3.13 after building the
  index from the game files. No server errors.
- Android 16 emulator (bunker_api36), installed over 1.12.28 with its save:
  the update start, login, and the field. Restore Stamina showed 100 gems and
  took 100 (free gems 208,601 to 208,501). Record: City of Discontent quest 1
  started, cleared and paid its rewards and missions (`FinishEventQuest OK`).
  Pod Programs: Content patcher with the calendar on, Save data, Display,
  Language, Summon rates, Mods, Gift, Deck Builder (its pieces prepared), the
  player list and a player's page. Archive: Home, Story, Records, Characters,
  Music, Schedule and a search.
- Found there and fixed: the Archive did not build ("no such module: fts5").
  Android's Python ships SQLite 3.50.4 without FTS5. The search index is now
  optional (`test_archive_search`).
- Android menu fixes (`menu_fixes.c`): the seven original instructions match
  the Global game library and the module applied without its warning. The
  three screens themselves were not opened.
- iOS: `ios/tools/simulator_smoke.sh` passes with the new server. iPhone 18
  Pro Max, installed over 1.12.25 with its save: the server started, the game
  logged in and reached the field. Launcher: Archive ready. Archive: Home, a
  search (60 story lines for "mama"), Records and Schedule. Pod Programs:
  Content patcher, Save data (its backup before the update listed), Mods,
  Gift, Deck Builder (its pieces prepared), the player list and the player's
  page. No quest was played and no purchase made on the phone.
- Not checked: the Japanese Android game, the Hard enemies
  rebuild of an install that had the multiplier on, memoir, Arena, Exalt and
  Awakening changes in the game (their Go tests pass), and the player editors'
  grant and upgrade actions on a device.

## Daily quests from a loop's first week — 2026-11-26

- The weekly masters from launch: chapters 1-6 and 8 dated 2020-05-06 to 9999
  and their schedules (2, 4, 6, 8, 10, 12, 42) 2020-01-02 to 2030, until the
  file of 17 October 2021. A check of every rotating table for rows open at
  launch under a placeholder date found these 14 and mission term 1002.
- Host tests: test_history_runs and the Android calendar tests pass. A loop
  built from the final game data opens the seven chapters and schedules at
  its start.
- Android 16 emulator (bunker_api36), the save from 2026-11-23 (backed up
  first), the calendar's clock set back to week 4 (26 Nov 2026 = 19 Aug
  2021). Before (1.12.20+dev, already installed): Subquests listed the three
  Records, Guerrilla Quests, Dungeons and Character Quests, no Daily Quests.
  After (this change installed over it): the calendar's data rebuilt on the
  first start (data version 9), Subquests listed Daily Quests (Enhancement
  Materials, 19 hours left), and Daily Quest: Easy started, cleared and gave
  its rewards. The save, calendar and game data were put back afterwards; the
  build with the change stays installed.
- Not checked: iOS, the "Show original dates" view, and a calendar turned on
  fresh rather than updated.

## Android keyboard in Pod Programs — 2026-11-15

- Host tests: test_landscape_layout.py, test_archive_landscape.py and
  test_info_buttons.py (31 pass).
- Android 16 emulator (Medium Phone, API 36), the on-screen keyboard on, the
  screen set to 1080x1920 (wm size) so that, as on the reporting Samsung
  phone, the page with the keyboard open is wider than tall. Before (the
  build already installed): tapping Item Editor's +amount turned the page
  into the side-column layout under the keyboard. After (the 1.12.5 launcher
  with the fixed pages, assembled with assemble_apk.py): the page stayed
  upright, the keyboard stayed open and "250" was typed in +amount (cleared,
  nothing granted); Consumables › Filter took "medal" the same way. Turned on
  its side, Pod Programs still showed the side column.
- Not checked: a real phone, and the Archive's search fields (the same rule).

## Launcher Auto deploy on iOS — 2026-11-14

- iPad Pro (M4): ⋮ shows Auto deploy: On under Lunar Tear. Turned off, the
  launcher said so; after the app was closed and opened again, the Bunker
  opened over the game and Deploy went to the game. Turned on again, a
  restart opened the game directly, as before.

## Arena battle mods and Pod Programs › Arena points — 2026-11-13

- Host tests: the settings file and the per-frame rules (android/tools/test_battle_mods.py, 7 pass);
  Pod Programs › Players › Arena points (test_arena_points.py, 5 pass, the real player page
  rendered); the catalogue, player and text tests pass. Server Go tests: pvp SetPoint (enters the
  season, out of range refused unchanged, best rank kept, no season refused) and the editing
  shim's set_arena_points on the patched game data (52,000 points, rank 1) and on the original
  data (every season ended: refused, save unchanged).
- iPad Pro 11-inch (M4), iOS build: in Arena battles the engine found the battle with
  FindObjectOfType(BattleContext) (TurnbaseFrameCounterController._instance stays null in the
  Arena) and both teams (the player's party hash is 0 there; team 1 is taken as the player's,
  as logged). With all three mods on, Arena battles were won in about 16 s (52,049 → 52,090
  and on); HP showed 1,000,000,000; quests and other battles were left alone (logged "not an
  Arena battle"). A first build without the team-1 fallback treated the player as the opponent
  and lost one Arena battle (−70 points); fixed before any release.
- iPad: MODS sits left of fast-forward in the battle HUD, plain frame, bright lettering. It
  opens BATTLE MODS (the game's message dialog: a label and an ON or OFF button per mod, and
  CLOSE). The battle pauses while it is open. Flips save to saves/battle_mods.conf at once;
  No death switched off gave each character their own max HP back (726,425 / 421,632 /
  657,729); after a restart the engine read the saved choices.
- Android 16 emulator (bunker_api36), the same shared code: the engine read the settings at
  start, recognised two Arena battles and won both (0 → 100 → 195 points, win streak 2); MODS
  showed beside fast-forward; BATTLE MODS opened, One Hit flipped to OFF and the file followed.
  The emulator's save was put back afterwards.
- With No death on, a character's HP number keeps its old value until the character is hit
  (the HUD redraws HP on damage).
- Not checked: a Japanese build (the popup's Japanese words), an iPhone, and a battle ending or
  the app going to the background with BATTLE MODS open.

## TV launch, black bars, updates by the new updater — 2026-11-09

- iPad Pro 11-inch (M4), iPadOS 26.6, a TV on a cable (3008x1692 points),
  the [Display] window line with the scene's orientation and the window's and
  Unity's view's frames. Opened straight onto the TV, iPadOS called the scene
  portrait and Unity's window was 834x1210 at {1087, 209.75} in a 3008x1630
  scene (the picture small and upright); with the window fitted to its scene
  Unity's view stayed at {1087, 209.5} (the top-left quarter on screen); with
  both fitted, window and view {{0, 0}, {3008, 1692}}, the game drew 1280x720
  then 1440x992 in landscape and looked right. Opened on the iPad: unchanged.
- Black bars (window=fit): MetalFX wrote the game's shape inside the window
  (4912x3384 in 6016x3384 full screen, 2987x2058 in 3008x1029), the picture
  centred with bars; confirmed on the TV.
- Updates: a dev build updated to a 1.10.5 test release served from this Mac;
  each build logged "Building with the new version's updater", and the
  release's real 1.10.1 bundle loads its updater and its 89 game fixes from
  the zip on this Mac. The panel showed no buttons while building.
- A landscape lock was tried and taken out: the game's controller allowing
  one landscape changed nothing, and asking iPadOS for an orientation was
  refused ("The current windowing mode does not allow for programmatic
  changes to interface orientation"). The game turns with the iPad, upright
  included (834x1210, drawing 1440x2089).
- Deck Builder's page tests fail on 1.10.3's page and pass on this one.
  Not checked: an iPhone, and the [App] memory and heat lines (no warning
  happened).

## iPad on a TV and Deck Builder on a big screen — 2026-11-09

- iPad Pro 11-inch (M4) with Stage Manager, a TV on a cable (3008x1692
  points, drawn at 6016x3384), upscaling on at 1080, the [Display] lines in
  the server log: through windows resized on the iPad and on the TV, moves
  between them and full screen, MetalFX wrote the window's own pixels every
  time (2420x1668, 2234x1424, 6016x3088, 6016x3384, 6016x3248) while the game
  drew 1044x720 or 1566x1080; the picture filled the TV. Before, a resize or a
  move could leave it in a corner or offset with the rest black (photos).
- The picture-shape fix of 1.10.3: in an upright window on the TV (834x1210)
  the game drew 1079x1566 and broke; withdrawn. A cap on MetalFX's output on
  an external display (4K) worked (3840x2160) but was taken out on request:
  iPadOS reports 6016x3384 as the TV's only mode, so its own resolution can't
  be read.
- Deck Builder in headless Chrome with stand-in results (30 decks): at
  3008x1692 the list stopped at 6 before and fills with 12 now, all 30 after
  scrolling; at iPad and phone sizes 6, then 30, as before. Filters: three
  taps on a character kept the same portrait images (each tap replaced all 12
  before), with the same marks and summary.
- iOS tests (39) pass. Not checked: Deck Builder on the device itself, and
  an iPhone.

## iPad window, external display and updates in the game — 2026-11-09

- iPad Pro 11-inch (M4) with Stage Manager and a 16:9 TV (3008×1692 points)
  on a cable, a build of a8671e8: the game's window took the sizes it was
  dragged to on the iPad; moved to the TV and made full screen with a mouse
  it filled the TV, and the game drew 1920×1080 at the 1080 setting (it drew
  1566×1080, the iPad's shape, stretched, before). In a window resized on the
  iPad the picture followed (1400×720, 1335×720, back to 1045×720).
- Updates in the game: "ZIP does not support timestamps before 1980"
  reproduced on this Mac with a file dated 1980-01-01 00:00 in India time
  and Python in UTC. iOS tests pass in UTC, India, Los Angeles and
  Kiritimati (39). On the iPad, a dev build of 7753994 updated to a 1.10.2
  test release served from this Mac (Documents/update-test.json): the game
  built Bunker-1.10.2.ipa; the files it changes were dated that minute, no
  entry 1980-01-01, the zip checked clean; signed and installed, it opened as
  1.10.2. The Bunker menu with that update offered kept its two full-width
  columns (60a6c42); without an update it was unchanged.
- The web builder: the local site matched the live one file for file before
  the change; its IPAs keep the game's and the build's dates, so they were
  never affected. Not checked: an install through SideStore or AltStore, and
  an iPhone.

## Limited-time packs on their triggers — 2026-11-09

- Server tests on the final game data: a completion pack opens when its
  chapter is cleared at its difficulty (and not on Normal for a Hard pack),
  for 72 hours, once, and is bought only then; nothing opens outside its sale
  period; the Jumpstart pack opens from the loadout tutorial's end, 48 hours
  before 30 March 2023 and 24 after; the Ch. 6 pack only from 1 November
  2021; with everything open every offer is listed. Every offer has a
  trigger and every trigger chapter has quests at its difficulty.
- Android 16 emulator (bunker_api36), the save from 2026-11-08 (backed up
  first), the Original calendar turned on (8 Nov 2026 = 1 Aug 2021): at
  sign-in the save opened two packs, the Ch. 12 Completion Pack (chapter 14
  cleared) and the Mythic Slab Material Pack (quest 42 cleared), each for 72
  hours. The Premium Shop's Limited-Time Pack tab showed those two, "Ends
  In: 71:56", and no "on sale for a limited time" banners for the others.
  The save and game data were put back afterwards.

## Each event run replayed as it was — 2026-11-09

- A loop built with the Original calendar from the final game data was
  audited: no two same-name medal exchanges open at once, every open event's
  exchange open with it, no exchange taking a medal no open event gives, every
  medal valid while its exchange and events are, and every exchange offer
  shown. The same audit on a loop built without this change found the 26
  duplicate exchanges and 53 exchanges taking medals nothing gave.
- Server, end to end on that loop: an Automata quest (200271) finished in each
  run paid that run's medal only: 25, then 46, then 149.
- iPad, the calendar started 2026-11-04 (loop 1): after the update its data
  rebuilt (data version 3) and only the 2021 Automata Medal Exchange (6008) was
  open; 6020 and 6064 open with their own runs in 2027 and 2028.
- Android 16 emulator (bunker_api36), the Original calendar turned on
  (8 Nov 2026 = 1 Aug 2021): the Exchange screen had one Automata Medal
  Exchange (5 Nov–18 Dec 2026, the 2021 rewards); the event page showed the
  single 2021 medal. Quest 1 of Record: The Cage of Reincarnation, cleared on
  Auto, gave 100 Automata Medals (25: 70 dropped, 30 from quest bonuses) and
  no Bronze Automata Medal. The result screen named the Bronze medal for the
  two bonus lines, which the game works out from its own data. The emulator's
  save and game data were put back afterwards.

## Pod Programs › Story Jump — 2026-11-09

- Server Go tests with the Global (20240404193219) and Japanese
  (20240405123139) game data: pass, the story path, the jump and the editing
  shim's story_jump on both. The two have the same story: routes, chapters,
  quest order, scenes, starter grants and story tutorials (only the chapters'
  dates and one menu tutorial differ). Python tests: 583 run, all pass.
- On this Mac, against a copy of the save from 2026-11-08 (start of chapter 16,
  route 2) and the real editing shim: to the start of chapter 18 the preview
  listed Saryu (Avowed Witch) and Priyet (Verboten Werebeast), their weapons,
  six parts, Sol Fragment ×2 and 2,000 gems; the jump cleared 20 quests, put
  the story on quest 325's first scene and finished the story tutorials; a
  "story jump" snapshot was taken first. A jump back (quest 306) and one on the
  other route (quest 405, route 3) were refused, with no snapshot taken. At
  360 px the page has no sideways scroll.
- Android 16 emulator (bunker_api36), calendar off, the save from 2026-11-08
  (copied off first): Programs › Story Jump opened for the player in use,
  with chapter names from the game; Jump to start on chapter 18 showed the same
  preview, and the jump went through with the game running. Signed in again,
  the game downloaded chapter 18's files (272 MB) and played its opening
  scene; the save moved on from scene 771 to 772. The emulator's save was put
  back afterwards.
- A preview with the game running no longer sends it to its title screen;
  two Jump taps in quick succession show the second chapter's list; Cancel
  waits for a running jump's result (checked in the browser with a slowed
  connection).
- iPad, 1.10.1: a jump worked there too (checked by the user).
- Not checked on a device: a jump on iPhone, a jump under the Original
  calendar's first loop (the game data rebuild: tests only), and a Japanese
  build.

## Fixes from the Lunar Tear forks — 2026-11-08

- Server Go tests with the patched game data and a save from 2026-10-06: 417
  pass, ten of them new. The same four tests fail as without these changes
  (TestBattle, TestEventSummonsOnTheGameData, TestLabyrinthSeasonsMoveOn,
  TestEventLoginBonusesStampDaily), with the same messages.
- Android 16 emulator (bunker_api36), calendar off, the save from 2026-11-08
  (backed up first), the APK built at bc369ac and signed with the web build
  key. Sign-in sent every table (GetUserData, then GameStart) with no new
  pop-up. A Subjugation battle left open was resumed and finished
  (FinishBigHuntQuest OK), and a Subjugation mission cleared during it. The
  Sun/Moon map loaded with its ornaments; its two UpdateSequence calls
  answered in the same second. The log had no errors.
- The Premium Shop showed the same limited packs on 1.10.0 and on this
  build: with the calendar off the patched game data keeps them open.
- The same emulator and save, edited as turning the calendar off after a
  jump leaves it: the login bonus, the roulette and the daily quest missions
  done on a day in Dec 2028; and, for the first-day login missions, the day's
  login already counted with no daily "Log in" mission records. On 1.10.0 no
  login bonus came, the roulette showed 0 draws with a countdown, "Clear a
  quest 5 times" stayed at 5/5 and the "Log in" missions at 0/1. On this
  build, with the same save, the server moved those times to the end of the
  previous day: the quest missions started over at 0/5, every daily "Log
  in" mission cleared (1/1), and the roulette showed its 6 draws again. With
  the game's day markers cleared (client-days.reset, as Pod Programs leaves
  when the calendar goes off), the login bonus appeared and took its stamp,
  after the day's news and promotions.
- After the markers were cleared this build showed the game's limited-sale
  banners ("Chapter 12 Completion Pack on sale for a limited time", and other
  packs, ending in 2099): their dates come only from IUserLimitedOpen.
- Variation: Blazing Dynast (chapter 321), Quest 1, cleared twice: the
  second clear added memoir 9114 (series 456, rarity 30), one the chapter
  shows that no quest drops, beside the quest's own (series 455, rarity 10);
  the reward screen showed both.
- Dungeon: The Witch's Memories, 1st Floor, under its drop-rate campaign
  ("Drop Rate Increased"): the reward screen showed each of its four memoirs
  ×2, and the save gained 8 memoirs (92 to 100), two of each.
- The emulator's save was put back afterwards and 1.10.0 reinstalled.

## Auto-repeat with the calendar on — 2026-11-08

- Android emulator, Global, Original calendar (week 1). Character Quests ›
  Rion Quest 1, Auto-repeat ×10: the first clear finished
  (`autoOrbit iter cleared=1/10`), then the game showed "The quest period
  has ended." and sent FinishAutoOrbit without asking for the next run. With
  the calendar off, Record: Pure Hills Quest 1 went on to its second clear.
- In the game's code the retry (SubQuestResultAction.OnTapRetryButton) calls
  CalculatorQuest.IsValidStartQuestTerm, which checks the chapter's dates and
  then looks its type up with TryGetEventQuestType. A temporary hook on
  CalculatorDateTime.IsWithinThePeriod showed the chapter's dates passing
  (Aug 2025 to 9999) and no schedule check after it: the type lookup failed.
  The calendar's game data had m_event_quest_chapter and six tables keyed
  by it out of first-column order (338 chapter rows, 35 out of place), and the
  game finds rows by binary search.
- The same game data with those tables sorted: the run asked for its second
  clear (`autoOrbit continue cleared=1/10`). The build with the fix rebuilt
  the emulator's calendar data on its first start (data version 2), every
  table in order.

## Launcher Auto deploy — 2026-11-08

- Android emulator: ⋮ shows AUTO DEPLOY: ON by default. Turned off, a normal
  launch stayed on the launcher with Lunar Tear standing by after 15 s.
  Turned on again, a normal launch opened the game.

## Deck Builder — 2026-11-08

- iPhone 15 Pro, All maxed: pages of six decks loaded in about 2.4 s each
  when simulated against 50 opponents (stage preparation 12.5 s); with the
  baked numbers shown they load without simulating. On a copy of a real save
  the first 12 attack and defense decks show the values they were ranked by,
  in order.
- iPad: a deck written to Arena decks 1, 2 and 4 landed in the save (deck
  type 2), so the Loadout screen (deck type 1) did not show it. The deck
  picker now offers Loadout decks, ticks nothing by itself and lists what each
  pick replaces before REPLACE.
- The phone-style stage check: a stage prepared as the phone prepares it,
  with each costume's baked karma (set_costume_karma_batch), matches the
  bake's fingerprint (test_deckbuilder_session).
- Pod Programs readability: every page at phone and iPad sizes, portrait
  and landscape, light and dark, popups and ⓘ notes open: no text under 12
  px, none cut off or off screen, contrast at least 4.5:1, apart from
  checkboxes and radio buttons inside rows that can be tapped anywhere.

## Mods expansion — 2026-11-07

- Android emulator, Global, Comfort mods, game running. Mods page: six
  groups (Preset, Quests, Items & shops, Summons, World, Challenges), open,
  each folding; the bonus line read "×1 Turn on a challenge to earn it.".
- Hard enemies ×2 and Slow skills saved on the page: "Saved. Challenges are
  in the game data. The game returns to its title screen to load it." The
  device's game data then had 9,459 of 9,553 enemy costume rows at twice
  their level and 28,314 skill cooldowns ×1.5, with the gift text kept; an
  unchallenged copy sat beside it. The game showed its "Returning to title
  screen" and signed in again on the challenged data with no crash.
- Challenges off: the game data's SHA-256 matched the unchallenged original
  (a204a35b…) and no copy was left.
- Start a new day: saves/day-start.json and client-days.reset written beside
  mods.json, the game closed; after Deploy, Mama's News played again and the
  friend list's cheers read 0/100.
- Friends from the story: 2B and 9S in the game's friend list with their
  portraits, 28/100 friends.
- Dark Lair: Easy (1 time daily), deck force 216,226 against 66,000, on
  auto. No challenges: won in about a minute. Unlimited daily plays and EXP
  ×3: the clear left its daily count at 0 and Try Again played it again;
  each clear gave +1,944 player EXP (648 ×3) and +96 character rank EXP
  (32 ×3). Free skips: a skip kept the tickets at 2,680. With 0 tickets the
  game greys out Skip by itself, so Free skips needs one ticket in hand.
- Hard enemies ×2: the same quest was lost at its wave-3 boss. Weakness only
  with Slow skills: won in about 100 seconds against about 60.
- Start a new day after the build with the review fixes: Mama's News played
  again. The login bonus did not, because this save's last stamp is dated
  2028-12-22 from an earlier calendar jump; the server counts a stamp at or
  after today as received, so a stamp from the future blocks it whatever the
  day (a calendar-off issue, not Start a new day's).
- Comfort preset afterwards: "Comfort preset saved. Challenges are off: the
  game data is as it was."; the game data's SHA-256 was the original's again.
- Tests: 9,000+ enemy levels doubled on the real master, subjugation and
  player-range costumes untouched, ×1.5 rounding and the 66 cubic-curve
  enemies within 2%, weakness halving only the player's normal-battle table,
  27,000+ player cooldowns ×1.5 with enemy-only ones and the shared fill
  tables untouched, stat curves byte-identical; challenges applied once
  through activate, restore, gift text and the calendar's next loop, and
  removed exactly.

## Pod Programs › Gift — 2026-11-07

- Android emulator, Global, All content, game running throughout. Gift
  opened from the Bunker menu; Summoning › Summon tickets › Premium Summon
  Ticket: "Up to 99,999 more." Sent 3: "Sent: Premium Summon Ticket ×3. It is
  in the game's Gift Box."; the game process kept running and never went to
  the title screen. The Gift Box listed "Premium Summon Ticket x3 — From
  Bunker, with love. — Deadline 01/01/2100"; Receive gave it (with the
  Comfort mod's tickets-as-gems on, as 900 gems: 278,201 → 279,101).
- Small Character Enhancement held at 99,989 (limit 99,999): room 10; sending
  11 refused "only 10 more can be claimed now". Collection › Debris: 196 of
  233 shown as Owned and not selectable. The Item Editor showed "14 gifts are
  waiting in the Gift Box" linking to Gift; Gift's waiting list was empty
  after the claim.
- Found and fixed on the way: builds ran the upstream patcher, so built
  masters lacked the gift text; the room check was refused while the server
  ran; the shim's granter had no possession limits (room read 2,147,483,647);
  backups refused the reason "gift"; and a gift with no deadline made the
  game fetch the Gift Box but never open it (the same gift with a date
  opened, without one it did not), so Bunker gifts expire 2099-12-31.
- After the branch review: with the server running, the room comes from the
  running server's granter (32 ms, no second master-data load in the log);
  with the Comfort mods on, Small Stamina Recovery's room was 7,783,272
  (the gold cap left ÷ 120) and Premium Summon Ticket's 7,157,585 (gems ÷
  300). A count of 50 against a room of 10 was refused ("That is more than
  can be claimed now: up to 10.") with SEND disabled. The CI unit-test jobs
  now prepare the sources; a clean checkout's web builder test failed without
  that and passes with it.
- Game data without the gift text: restored a snapshot from before it
  (Content › Previous versions, the game running). Gift showed "The first
  gift also adds its text…" and a working Send. Sending Small Character
  Enhancement ×1 added the text (the result is byte for byte this build's
  All content, a204a35…; the old data kept as a snapshot; the label stays
  "Restored snapshot"), the game showed its Refresh dialog and went to the
  title screen, and after signing in the Gift Box listed "Small Character
  Enhancement — From Bunker, with love.".
- Content with the calendar off: choosing Original calendar hid the Content
  section and showed the start panel; Everything open brought it back.
- `go test ./...` passes with either master; all 31 Android tool test files
  and the notice and web builder tests pass. iOS not run; the Original
  calendar's gift dates not checked on a device.

## Draw buttons without a false sale — 2026-11-06

- Cause, from the iOS UnityFramework the dump was made from:
  GachaDrawButton.SetData(priceType, regularPrice, price) shows the sale group
  and the regular price, and colours the price, whenever regularPrice differs
  from kInvalidRegularPrice; the class has no static constructor, so that is 0.
  Lunar Tear sent each phase's price as its regular price.
- Fix [38629bd]: the regular price is cleared unless it is above the price. Tests
  pass with either master. Emulator: Mama's Exciting Festival shows "1 time
  300" and "10 times 3000", nothing struck through.

## Summon prices against their art — 2026-11-06

- Of 533 premium summons (Global), 235 take their prices from a recovered
  notice and 90 from their art; the other 198 used the usual prices by
  default. Their summon-screen art (297 images) read by eye on labelled
  sheets beside the server's prices.
- Wrong on the server: 43, 52, 60, 85 (Japanese art), 9000007 "10x summon for
  1,500 paid gems"; 9000021, 9000034, 9000046, 9000060, 9000069, 9000091,
  9000100, 9000104 "10x summon for 2,000 gems" with a bonus 5 or 20 times;
  9000082 "a 10x summon for free"; 9002 Advanced Handbook x2, 10 times. Their
  recovered notices agree. Fixed [a9c4d27]; both masters price them so.
- 9000086 (anniversary multi-step): its art gives no prices; its notice's
  steps (2,000 paid, free, 3,000 paid, free, 5,000 paid) are the server's.
  186, 194, 405 have no limit on their art, which states limits elsewhere.
- Notices: sync_notice_prices.py on the pinned pack rewrote 10 reconstructed
  notices [3ede598]. Emulator, from the device's server: notice 1500000186 one 10x
  for 3,000 paid gems with its bonuses, 1500000060 1,500 paid gems,
  1509000082 free once a day; Summon Details for 60 "1500 paid gems".

## Calendar off without the dialog — 2026-11-06

- Android emulator, 1.9.0 plus [0ae30da]. Before: after a jump to week 112
  (December 2028) and Calendar off, the game's day markers stayed on the 2028
  day (only "Show original dates" changes cleared them). With the clock moved
  to 2026-11-07, signing in showed no login bonus, Mama's News or FREE badges;
  with the markers cleared by hand, Mama's News and FREE on Gift Box and
  Summons came back.
- Tried first: clearing them inside the running game on its way to the title
  screen (PlayerPrefs.DeleteKey, the cached PreferenceKeyValue states and
  maps). The store was cleared, but signing in again in the same process still
  showed no Mama's News; the next start did. So the game is closed instead.
- After: calendar on and the jump with the game running (no reset file, the
  game back at the title screen); Mama's News at the 2028 date. Calendar off
  from the page's form: no dialog, the game process ended, client-days.reset
  written. Applied All content, Deploy: "the clock went back: cleared the
  game's day markers" before the game started, and Mama's News at
  2026-11-06.
- Android tool tests pass (test_calendar_view: the reset file only when the
  clock goes back; test_tools_live: the game closed without asking). The iOS
  launcher compiles (clang -fsyntax-only); not run on a device.

## Shards on every summon — 2026-11-06

- Both masters (Global 20240404193219, Japan 20240405123139) loaded through
  the runtime catalog. Premium summons without a shard: their real notice
  (Global, 1,167 notices) and the summon-screen art from the client bundles,
  read with text recognition (EN 166 images, JA 130).
- Notices or art name a shard on 17 summons that gave none: 506, 507,
  9505061/62/71/72 (notices 1142, 1300, 1620), 10107, 10108 (notice 1106),
  554, 581, 523001, 563001, 900003, 581001, 582001, 586001, 587001 (art).
  After the fix exactly these change: 17 on Global, 16 on Japan, where
  900003 stays without one because Japan's Lacrima Soldier exchange closed
  in 2021. Premium summons with a shard: 423 of 533 (Global), 404 of 514
  (Japan).
- The other date matches are other summons' shards: their notices and art
  name none (199, 405, 410, 433, 452, 494, 514, 529, 534, 589, 590,
  527001, 533001, 539001 and others).
- Healer & Support exchange (shop 8170): its offers dated in the shop data
  rebuild 506's and 507's notice lineups exactly; the reruns get the offers
  from their start. 9505071's ★4 weapons 33 → 29.
- Calendar on: both masters rebuilt by Pod Programs' calendar code
  (android_calendar.build_master) for a loop starting 2026-11-04, then
  loaded with the calendar set. All 17 give their shard (Japan 16), and each
  exchange is open for the whole moved run. Against the code before the
  audit, only those summons' shards changed: no date, price or kind. 554,
  581 and the Healer & Support reruns now feature their exchange as
  intended; 523001 and 900003 lose weapons of other summons starting the
  same week and now match 180 and 82, the main summons of their shards, as
  they already did with the calendar off. 183 and 184 start three days
  before their exchange opens, in the game's own dates too.
- `go test ./...` passes with either master.
- Android emulator, Global, calendar off, All content: 506's art showed the
  medal but no Held/Exchange bar, and a draw gave none. The preset had
  closed shop 8170 (end date 2020), with 134 other medal exchanges. After
  the fix [d0641d4] and applying All content again, all 135 were open; 507's
  daily draw gave Healer/Support medals 0 → 10 ("Held 10"), its two ★4s from
  the Light/Dark lineup, and Exchange opened its offers.
- Calendar on, loop from 2026-11-04, moved to week 112: 581001 (Tale of
  Resistance, Mechanical Hunter) listed for 12/22-12/29/2028 with Held 95 /
  Exchange; step 1 gave 10 shards (the Comfort mod then traded 100 for gems,
  95 → 5), and Exchange opened Moonbow Gun and Type-0 Sword at 90, open
  12/15/2028-01/07/2029. The Healer & Support rerun 9505071 showed Held 10 /
  Exchange. Calendar off and All content restored afterwards.

## Mods on the Android emulator — 2026-11-06

- 1.9.0 on the Android 16 emulator, the save from 2026-11-03 (backed up
  first). Mods page: Comfort set every mod and ×10 in mods.json, Original
  removed the file, saving single options wrote them; no restart or title
  request on either.
- Free stamina: Daily Quest: Easy logged "cost=5 free (mod)"; stamina stayed
  124. Rewards ×10: gold 1,400 against the quest's 140 in master data; drops
  ×10; mission and first-clear rewards unchanged.
- Stamina items as gold: 20 Small Stamina Recovery bought (2,400 gold) gave
  2,400 gold and no potion; two Medium ones from the gift box gave 480 gold.
  Tickets as gems: a Premium Summon Ticket from the gift box gave 3,000 free
  gems and no ticket. Shop restocks: "Remaining: 20" stayed 20 after buying
  20.
- No duplicate ★4 (Summon Rates at ★4 100%): swaps logged on banners 186,
  123 and 444, an owned weapon or a repeat within the summon each time; a
  costume pool fully owned (banner 439) was kept, as described.
- Medals as gems: banner 439 with its medals (8135) at 95: "1×100 medals of
  item 8135 -> gifts", 5 medals left, 1,000 paid gems and 100 Mama Points
  in the gift box.
- Not seen: Lost Items as gems (no Lost Item came up on the field; Go
  tests only).
- Found, not changed: banners 444 and 474 show "medals included" but the
  server's catalog has no medal for them, so they give none; banner 186
  ("Paid Gems Only") took free gems.

## Back to the title screen at once — 2026-11-06

- Android 16 emulator, the APK built at 9fea028: an item grant in Pod Programs
  beside the game wrote saves/title.now; after Close and Deploy, with no touch
  in the game, it showed "Process failed. Returning to title screen." at once
  ("Title now: back to the title screen" in the log) and the marker was gone.
  OK, Tap to Start: signed in (GetAndroidArgs ended the request), gold up by
  1, and no call was failed in between.
- iPad: the same, as checked by the player.
- interceptor tests: the marker is written with a request, removed by the
  redirect and by signing in, a removed marker lets the next call through,
  a marker that could not be written still redirects, and a stale one is
  removed when Lunar Tear starts.
- Not checked: a change while a battle runs (the dialog should wait for the
  battle to end).

## Review fixes on Android — 2026-11-06

- Android 16 emulator (bunker_api36), the APK built at 1c8737f, signed with
  the public build key over the installed app (save and game files kept),
  60 fps: the log showed "Badge pacing: ready" and "Bunker button: ready".
  The Bunker button sat in both headers (field and Quests) and opened the
  menu. Subquests showed every campaign badge's "Left: 999d", also straight
  after scrolling rows out of view and back.
- Pod Programs beside the game: POST /users/1/use for the player already in
  use restarted Lunar Tear and asked for no title screen [ea82989]. Two item
  grants in a row (1 gold each): both restarts passed the launcher's health
  check with the return pending [1c8737f], the game stayed open (same
  process), its next call (GetGiftList) showed "Process failed. Returning to
  title screen.", and Tap to Start signed in with gold up by 2. The Bunker
  button was in the top row again after the title screen.
- Not run on a device: a backup that fails with a restart that fails too
  (Android closes the game; Java compiled), the desktop master data reload,
  gifts that arrive as something else at a full stack (Go tests), and the
  once-a-second mods.json check (Go tests).

## Bunker menu in landscape — 2026-11-06

- Android 16 emulator on its side (about 914×411 dp): the Bunker menu
  showed BUNKER and the options button on one line, System on the left
  and Play (Deploy) above a Programs panel on the right, both columns
  ending level, with nothing below the screen. Tapping the Pod Programs
  row opened Pod Programs and the Archive row opened the Archive.
  Turned to portrait, the menu was as before.
- Not checked: a tablet on its side (two columns with the longer top bar
  and the footer) and the update panel shown in landscape.
- iOS: the launcher with the two-column layout compiled on a macOS runner
  (`ios-branch.yml`, Xcode, `-Wall`), and an unsigned IPA was packaged from
  it and the game's decrypted 3.7.1 IPA as the web builder does.
- iPad, installed with iloader: on its side the menu showed the two columns
  as on Android. Turned upright it stayed on its side (the game allows only
  landscape), and opening ⋮ then turned the menu upright inside part of the
  screen with the rest black. The menu, Pod Programs and the Archive now
  allow only landscape [219bfbf]; that build is packaged but not yet
  installed.
- iPad Pro 11-inch (M4), iPadOS 26.6.2, windowed apps, held upright,
  driven with WebDriverAgent [a00d7af]: the menu filled the screen upright
  with one column; a three-finger double tap during play opened it upright
  over the game; Deploy returned the game to its landscape window, and it
  took taps. Not checked: turning the device with the menu open (the
  driver's rotate did not turn the screen), Pod Programs and the Archive.

## Bunker button frame cost — 2026-11-06

- iPad Pro 11-inch (M4), 120 fps, 1080 with MetalFX, scrolling Subquests:
  Time Profiler put about 30% of the main thread's samples in the
  button's counter search. A temporary log showed `ingame_header` and
  `outgame_header` alternating every frame, each search over the whole
  interface taking about 1.3 ms. With a state per header [0c72350] the
  search fell to about 3%. The screen still showed 80 fps (frames of 8.3
  and 16.7 ms) with the GPU at about 7–9 ms a frame.
- `android/tools/test_bunker_button.py`: 13 tests passed. Not run on
  Android.
- The search under the heads-up display [88c928f]: it holds the same 9
  counters as the whole interface on Subquests; 0.2 ms a search against
  1.3. Function names from the game's metadata (Il2CppDumper) put the
  campaign badges' `UpdateRemainingTime` at 4.4% of the main thread and
  the label rebuilds it caused at about 5%. With badges once a second
  [a90b04a] the main thread was busy 39% of the time scrolling Subquests,
  against 63% before and 95% on the first build; neither shows in the
  profile. `test_display.py`: the badge tests and the frame pacing tests
  passed (the Settings tests need fastapi, missing on this Mac).
- Still 80 fps on Subquests. With the iPad cool, the field showed 109 fps
  at 4.2 ms of GPU a frame and 80 fps at 9.4 ms while opening Quests: the
  GPU is the limit there now. Not run on Android.
- Final build [5327e59] on the iPad Pro 11-inch (M4), 120 fps, 1080 with
  MetalFX, idle and heat pacing on: six camera drags under Time Profiler
  showed no hangs; scrolling Subquests was smooth; held upright, the Bunker
  menu turned upright and the game stayed on its side.
- Half-second freezes on every drag (the app's frames presented but not
  shown, Unity then waiting up to 1 s for a drawable) came with 1.8.4 too
  and with MetalFX, pacing and the Metal HUD all off; restarting the iPad
  ended them.

## Spendable event medals — 2026-11-06

- Master data (2024-04-04): event chapter 508 (Coffin of Repose) links shop
  6005, priced in medal 22, but its quests' pickup drops are 53 (33) and 54
  (2); chapter 513 (Rhythm's Citadel) links shop 6010, priced in 29, and
  drops 63 (35), 64 (4) and 65 (2). Only shop 6030 takes 63–65, and no
  chapter links to it; no shop takes 53 or 54.
- Go tests: `questflow` (53/54 drops become 22, 63–65 become 29, counts
  kept, other possession types untouched); full `go test ./...` in the
  build passed.
- The migration on a copy of the table: 22 ×10, 53 ×5, 54 ×2, 63 ×1,
  64 ×1 became 22 ×17 and 29 ×2, and another user's 65 ×7 became 29 ×7.
- Android 16 emulator, the save from 2026-11-03 with 53 ×5, 54 ×2 and
  63 ×3 added: after installing the build and starting the game, the save
  held 22 ×7 and 29 ×3 and none of the variants.
- Not checked in game: a drop from either event (neither was scheduled).
- Not changed: cage ornament visits and big hunt knocked-out costumes.
  The client has no table for either (no `IUserCageOrnament` access table;
  the big hunt report has no alive field), so storing them would show
  nothing. Story replay: the server already writes
  `IUserMainQuestReplayFlowStatus`, the only replay state the client reads.

## Pod Programs in landscape — 2026-11-06

- Android 16 emulator on its side (CSS height about 390 px): Pod Programs
  showed one short top bar (POD PROGRAMS, Close) and the tabs in a column
  on the left; the program list filled the rest of the screen. Turned to
  portrait, the screen rebuilt with the full top bar, the row of tabs and
  the sign-off at the bottom, as before.
- The same pages in a browser at 844×390 and 375×812, light and dark.
- Not checked: iPhone (the bar follows the compact height size class) and
  iPad, built but not run.

## Mods — 2026-11-05

- Go tests: `internal/mods` (no file means no mods, the file is read again
  when it changes, an invalid file turns every mod off), `questflow` (the
  multiplier scales consumables, materials and free gems but not memoirs,
  costumes or important items, nor Dark Memory quests; gold; the player
  level never falls back), `service` (unlimited stock only for daily,
  weekly and monthly restocks; Lost Item gems only for Lost Items, by
  weight), `gacha` (owned ★4 swapped for missing ones, also within one
  summon, only in premium summons and only with the mod; medals traded in
  whole hundreds for paid gems and Mama Points), `runtime` (stamina items
  to gold and tickets to gems only with their mods and only for items the
  master data has). Python: the Mods page and mods.json (8 tests).
- Android 16 emulator, the save from 2026-11-03, the game running beside
  Pod Programs: the Comfort preset saved with no prompt and no restart.
  In the Premium Shop, Anniversary Eve Pack D (lifetime stock 3, with 50
  stamina items, 30 skip tickets and 980 paid gems) gave 6,000 gold instead
  of the stamina items, the tickets and the gems; Remaining went 3 to 2.
  Skipping Story Quest 1-3 cost no stamina (999 stayed 999), paid 1,000
  gold (100 ×10) and showed its two drops as 10 each. A 10-summon of
  Mama's Exciting Festival ran with every mod on.
- That skip also showed the save's level 100 falling to 1: the save had
  been edited to level 100 with 0 exp. With the level set back to 100 and
  this build, the same skip showed Player Lv. 100 ▶ 100 (exp 40 → 80).
- Not checked in the game: restocking shop items, tickets arriving as gems,
  Lost Items, a duplicate ★4 swap and the medal trade (the summon used has
  no medals). Unit tests cover them.

## Changes beside the running game — 2026-11-05

- The 3.7.1 client's error handling, read from `libil2cpp.so` with the NDK's
  `llvm-objdump`, Il2CppDumper's `script.json` and the library's relative
  relocations: `ErrorHandlingInterceptor.ErrorHandling` reads the response
  trailers (`ResponseContextExtensions.GetCommonResponse`) and, for
  `x-apb-screen-transition-type: 3`, calls `HandleNet.ShowMoveTitleError`.
  The dialog's text comes from `x-apb-message-text-id`
  (`NetworkTextKey.ConvertTextKey`, falling back to the title error text);
  without it the game hides its menus and waits forever. Codes 100000-100002,
  102002 and 103000 open other dialogs, and 290041/290043/290044 are ignored.
  The server sends code 104000 (`HandleNet.DateUpdateId`) with text 900000.
- Android 16 emulator, Google APIs image, a save from 2026-11-03 (player
  level 100): from the home screen, the in-game Bunker button and Open Pod
  Programs; the banner said the game returns to its title screen. The Item
  Editor granted 1,000 paid gems with no prompt to close the game; the log
  showed Lunar Tear stop and start, and the game process kept its PID.
  Back in the game, opening the Gift Box showed "Refresh / Process failed.
  Returning to title screen."; OK reached the title screen, Tap to Start
  signed in with GetLatestMasterDataVersion and a full GetUserData, and the
  gems showed 1,098,000 (from 1,097,000).
- Same emulator, master data reloaded on the running server: the version
  changed and, after the title screen, the game cached a new copy of the
  master data (`cache/mst-…`).
- Go tests: `internal/bunkercache` (values built again after Invalidate),
  `internal/interceptor` (one call fails with the three trailers; battle
  results pass and keep it pending; signing in ends it), and the server's
  existing tests with the patched master data. Python: Pod Programs' guard
  (`android/tools/test_tools_live.py`, 11 tests).
- Not checked: iPhone/iPad (the launcher's pause and resume are built but not
  run), the content patcher's Apply and the calendar on the device, and a
  change made while a battle is in progress.

## Arena season dates in the game — 2026-11-04

- The game reads a season's dates from its master data, so the Arena's
  Period line showed 2099. `arena_season.c` (Android and iOS, called when
  the top row starts) gives the loaded master data's turn seasons the dates
  of their four-week turns: the season in force its current turn, the others
  their last turn, or their first when it is still to come. The season the
  game sees in force matches the server: a host build of the same code
  against the server's `Season` at 20,468 times from 2021 to 2029 (every
  3 h 17 min) picked the same season every time with Bunker's patched Global
  and Japanese master data, and changed nothing with the original Global and
  Japanese master data, a calendar loop's data and the original-dates view.
- Android emulator, global 3.7.1 APK built with this change, Everything open:
  the log said "9 season dates set to their four-week turns; season 202037
  in force", and the Arena showed Season 036 with the Period 10/26 13:30 to
  11/23 13:30 (India time, Monday 00:00 GMT-8), the turn holding 4 November.
- Same build with the Original calendar at 7× speed, moved to week 9 (game
  date Tuesday 5 January 2027, 62 days ahead of real time; original
  28 September 2021): the log said "the game's own dates (no turns)" and the
  Arena showed Season 002 with the Period 01/04 13:30 to 02/01 13:29, that
  season's dates as the calendar moved them. The emulator's save and master
  data were restored afterwards.
- Season end in the game: the emulator save was given 1,113 points in
  202037 and the clock moved to Tuesday 24 November, after that turn. The
  game asked for no reward at login: its check (`HasRewardReceiveArena`)
  needs a finished weekly result, which the server records at the first
  Arena visit after the turn. The Arena then showed Season 037 (202038),
  Period 11/23 13:30 to 12/21 13:30, and on the way back to Home the game
  claimed: the Season 036 report (rank 3919, three season rewards) and the
  week's report (1,113 points), paid once. That claim comes from the weekly
  check, which already worked before the dates change. The save and clock
  were restored afterwards.
- Two season ends before a claim (an Arena visit after a turn, then no Home
  visit until the next turn has ended) used to replace the first season's
  unpaid reward with the second's. The earlier one now stays due and the
  claim pays both (`TestTwoSeasonEndsBeforeAClaimKeepBothRewards`, patched
  Global and Japanese master data; it fails without the change).
- iPad Pro 11-inch (M4), iPadOS 26.6.2, a build of f422c7e installed over
  the user's app (Original calendar with original dates, loop 1, real-time
  speed). A copy of the save was given a cleared quest 61 to open the Arena.
  The Arena showed Season 001 with the Period 09/01 07:30 to 08/31 07:29
  (India time): season 202001's own dates, 1 September 2020 to 31 August
  2021, as the original-dates view shows them. Nothing was changed, as with
  the calendar on Android. The device log shows the Arena line as
  `<private>` (the Subjugation line before it is readable). The user's save
  was restored afterwards.
- iPhone 15 Pro, the same build, Everything open, a level-14 test player with
  the Arena open (1,113 points in 202038): the Arena showed Season 036 with
  the Period 10-26 13:30 to 11-23 13:30, the four-week turn holding
  4 November, as on Android. The save was restored afterwards.

## Arena season turns — 2026-11-04

- With Bunker's patched master data, 38 seasons are open at once (all end in
  2099), so the one that started last (202038) never ended. Nine of them use
  its grade, season rank and weekly rank tables (202029-202032,
  202034-202038); they now take four-week turns from 202038's first Monday,
  changing at the weekly reset. With the original master data at most one
  season is open at a time, and that season is used as before.
- `internal/pvp` unit tests: turns change only on a Monday reset, in order,
  every four weeks, and wrap around; seasons with other reward tables, invalid
  seasons and seasons not yet started are never chosen; with the game's own
  dates seasons follow each other and close after the last one.
- With the patched master data and the emulator's save: 6,000 points in season
  202037 gave final rank 2911 at the end of its turn, a pending season reward
  from its rank 1001-5000 tier (three items), the week's result kept and
  season 202038 started from 0 points. The other Arena tests pass with the
  patched and the original master data.
- An Android 9 emulator, global 1.7.0 APK with this server: the level-100
  test player had 47 points in season 202038 (shown as Season 036 after the
  change, Season 037 before: the game numbers seasons one below the id's last
  digits). The first Arena visit moved it to 202037 with 0 points and rank
  4931, and kept 202038's final rank for its reward. The Period line still
  showed the master data's dates (to 2099); see the entry below.
- No reward screen appeared, on that visit or after a restart. The client's
  `CalculatorArena.HasRewardReceiveArena` (disassembled) asks for Arena
  rewards only when the latest weekly result is for a finished week (else it
  looks at the one before) and its weekly version is not yet received; the
  season-only path also needs the season's master end date to have passed,
  which the patched 2099 dates never do. So the season reward is paid with
  the weekly claim. Turns change on the weekly reset, so the closing week is
  already finished then; the mid-week change after updating waits for the
  week's end. That second week result for the same week is now merged.
- With the emulator clock moved to Tuesday 10 November (after that week's
  reset), the game called `ReceivePvpReward` from the Home pop-ups at login,
  which paid 4 items. It then showed three reports in turn: Season 037
  (202038) at rank 4689 with its three season rewards; the closing week at
  weekly rank 4600 with its rank reward; and its 95 points (that grade pays
  nothing). Every reward said it was sent to the gift box. The first start
  on the moved clock reopened straight into the Arena and skipped the login
  pop-ups (no login bonus either), so the claim came at the next login.
  Automatic time was switched back on afterwards.
- Original calendar at 7×, with the original Japanese master data
  (`TestCalendarSpeedPaysSeasonEnd`): visiting once a real day, the game
  clock jumped a week three times; the visit after it passed season 202042's
  end recorded rank 3801 and the last week it was played (1,500 points),
  that week was over so the game would claim, the season reward (three
  items) and week were due once, and 202043 followed. Not run in the game.

## Arena against computer players — 2026-10-08

- The server had no Arena support at all: none of the nine PvP calls, the
  defense deck, weekly rewards or the three Arena tables. Each season has a
  ladder of 5,000 computer opponents. They use playable costumes and their
  paired weapons, raised to a share of the player's deck (a larger share for
  those with more points). These values come from the game: 100 battle
  points, 1 point back every 180 s, 10 points a battle and 5 a refresh.
  Grades and the win, weekly grade and weekly rank rewards come from the
  Arena tables. Season 202038 is the current one: Bunker's patched seasons
  all run to 2099, and it is the one that started last.
- `internal/pvp` tests with the patched master data and the emulator's save:
  the ladder is the same each start and ranks the player; a battle costs
  battle points that come back on time; opponent decks stay within the
  game's level limits; a win raises points and rank and pays the grade's win
  reward, a loss lowers them; 12 hours away gives 8 defense battles; a new
  week records last week's result and its rewards are due once.
- `mobile/pvp_test.go` runs every Arena call over gRPC on the on-device
  server: top data, matching list and refresh, battle start and finish with
  the reward in the diff, ranking with the player in place, season result,
  attack and defense logs, weekly reward claim, computer player profiles and
  the Arena info on the player's profile, and the Arena tables in the user data.
- Emulator, on a copy of the save with quest 61 marked cleared (the real
  save is restored afterwards): the Arena opened (season 037, rank 4934), the
  opponent screen listed three computer players, a battle played to the end
  and won (rank 4934 → 4574, 0 → 100 points, a coin and materials), and
  History showed it.
- Two client problems were found along the way. First, the opponent screen
  hangs without an Arena deck, so the first visit copies quest deck 1 to
  Arena deck 1 (also the defense deck). Second, battle loading stops on a
  null weapon awaken ability
  (`CalculatorDataBattleDeckForPvp.SetWeaponAwakenInfo`). A temporary hook on
  il2cpp's null-reference raise found it. The server now always sends it,
  even when empty.

## Missions, rewards and summon rates — 2026-10-07

- Checked against the 3.7.1 client: client and server define the same 40
  services and 174 calls, and 28 had no handler. This adds missions, the mission
  pass, the daily quest set reward, multi-skip, costume level bonus
  confirmation, story choices, labyrinth season rewards, unread pop-ups,
  Portal Cage drops and the friend actions (which succeed offline, with no
  friends). Arena (PvP, since added) and the Apple account calls remain
  unhandled.
- Mission rules: `scripts/gen_mission_rules.py` reads the 6,436 missions'
  English names; 5,635 get a rule. Most of the rest are Arena missions, named
  Mythic Slab boards and subjugation bosses, and missions with conditions the
  names only hint at.
- `internal/missions` tests on the emulator's save with the patched master
  data: the first request backfilled 53 missions (main quest and chapter
  clears, favourite character, logins), a quest clear counted for the daily
  quest mission, all 56 cleared missions paid their rewards, the state
  survived a reload, and the next day reset the daily missions. Checking the
  backfilled list found a fallback that cleared "conditional" quest missions,
  and it was removed.
- `mobile/missions_test.go` runs the on-device server with the same save over
  gRPC: mission progress and rewards arrive in the response diffs; bulk skip,
  the daily set reward (once a day), level bonus confirmation, story choices,
  `GetUnreadPop`, `GetDropItem` and the friend actions answer; the user data carries the new
  tables; the game's Rates page shows the rates saved in Pod Programs.
- `internal/gacha` tests: the defaults equal Lunar Tear's table, the settings
  file is read and validated, 20,000 draws land within 1 point of the set ★4
  rate and featured share, and the 10-draw guarantee follows the setting.
- Emulator (Android 16): the APK started, logged in through the new
  interceptor without errors, and Pod Programs > Summon rates saved a preset
  to `saves/gacha_rates.json`. The in-game Missions menu was not reached: the
  emulator's save is at the start of the story.

## Display settings and Game Mode — 2026-10-06

- Galaxy Fold (Android 16, 120 Hz): at 60 fps characters walked at 7.4 m/s
  instead of 3.7. ActorController.FixedUpdate runs once per rendered frame,
  while the physics step stays 1/30 s. With the physics step set to the
  frame time, walking measured 3.7-3.8 m/s at both 60 and 30 fps. Battles
  (30 x frame time per frame) kept their speed. The game ran at a steady 120
  fps at 1080p. At the screen's own 2448x1848, the GPU limits it to about 52.
- iPad Pro (M4): the same change through the IL2CPP API (LunarDisplay.m)
  gave 116-120 frames/s at Screen maximum and 1080p. Walking and battles
  were normal.
- Web builder (live site after the merge): the Android APK built in Chrome
  carries libbunkerdisplay.so, the Display page and appCategory="game";
  installed with the public key, it imported the game files, played, and
  switched frame rate and resolution from Pod Programs.
- Summon crash (2026-10-07): above 30 fps the summon reveal crashed on the
  Fold, the iPad and the emulator, always at the same address. Bisected on the
  emulator (host GPU): the frame rate alone, and the frame rate with the
  physics step, each ran three 10x summons without a crash. The frame rate
  with the fractional battle step crashed. Battles now get one whole step
  every 1/30 s and no step on the frames in between (BattleGame.Update skips
  a zero step). Three 10x summons at Screen maximum no longer crash.

## The Archive — 2026-10-05

- Phase 0 on the real Android dump: revision 0 holds 6,633 English text
  bundles, 270 MP4 movies in `resources/`, ASTC textures (stills, art,
  icons), Vorbis-in-FSB5 audio clips (24k English voice lines, 524 music
  tracks) and Unity 2019.4 meshes and animations. Octo's header mask covers
  the first 256 bytes, including the version byte. By default, lunar-scripts'
  `decrypt_assetbundle.py` masks one byte too many. This breaks bundles whose
  data starts inside the header. Text bundles were unaffected.
- `android/tools/test_archive.py` (8 tests) passed, including a full index
  build from the real dump: 0 of 6,633 bundles failed, 4,666 scenes and
  23,638 story lines in about 4 seconds on a PC, and every page answered.
  All 144,911 text entries render with balanced italics.
- Android 16 emulator (x86_64 with ARM translation), APK built with
  `scripts/build.py` in WSL: the Archive section sits below Pod Programs and
  stays off until game files are ready. With a reduced dump (English text,
  catalog, three movies), the Archive built its index on the device, listed
  Season 1 with chapter titles, paged scenes, showed the weapon stories,
  searched lines, played a movie streamed from its own server, and followed
  dark mode. Opening the Archive from adb is refused (not exported).
- Same emulator with a 64 GB data partition: the real 15 GB `.7z` imported
  20.91 GB in about 20 minutes. The Archive rebuilt its index on the device
  in under 30 seconds and listed all 145 movies with their Library titles.
  Deploy then reached the game's title screen.
- Characters and Gallery: textures decode in the Go library
  (`server/mobile/unityasset`: Octo mask, UnityFS, serialized files read by
  their type trees, Texture2D and a Go port of texture2ddecoder's ASTC
  decoder). Go tests compare eight real textures (ASTC 5x5, 6x6 and 8x8,
  102x102 to 2048x2048) with texture2ddecoder's output: every byte matches.
  On the emulator the Archive listed 35 characters and 284 costumes with
  portraits, showed a costume's 2048x2048 art trimmed to the figure with its
  story, and the gallery's stills, all decoded on the device. Decoded images
  are kept as PNGs under the Archive's folder.
- Voices and music: Unity's FSB5 Vorbis is rebuilt as Ogg in the Go library
  (`unityasset/audio.go`). FMOD strips the Vorbis setup header and keeps its
  CRC32. The dump uses three setup headers. They were regenerated once with
  libvorbis 1.3.7 and checked against those CRCs (`vorbis_setups.go`). Go
  tests rebuild six real clips (music, story and character voices) and match
  python-fsb5's output packet for packet, with the same granule positions.
  ffmpeg decodes the files without errors at the right length. 21,396 of 23,638
  story lines have an English voice. On the emulator "Play scene" read a scene
  line by line (Android reported the app playing 44.1 kHz mono and moved to the
  next line), a soundtrack part played in stereo with loop and seek, and a
  character's profile line played.
- 3D viewer: the Go library writes a costume as glTF (`unityasset/model.go`:
  the skeleton, every enabled skinned mesh with its weights and bind poses,
  and each material's colour texture, mirrored into glTF's right-handed
  space) and a Mecanim clip as three.js clip JSON (`animation.go`: streamed
  Hermite keys, dense and constant curves, bones named through the Avatar's
  path table, root motion kept in place). Go tests convert all 323 costumes
  that have a skeleton without a failure (3 variants have no linked
  materials and show untextured) and check a run cycle: unit rotations,
  finite values, moving legs. three.js r160 is bundled (MIT) so it works
  offline. On the PC the costume rendered textured in its rest pose and with
  the idle and run motions. On the emulator the first build drew it white.
  three.js fetches embedded textures from blob: URLs, and the page policy
  blocked fetch(). The same policy reproduced this on the PC. The fix is
  connect-src blob:, which the Archive now sets itself and a test covers.
- Audit of every page and conversion: a crawl of every link from the home
  page opened 7,951 pages without an error, then checked their text for
  template leftovers, escaped game markup and "1 lines". Every file the pages
  link to was converted by the Go library: 7,368 images, 21,921 sounds, 282
  models and 22,503 motions, all without a failure. Fixed on the way: story
  previews and search results showed raw `<i>`/`<align>` tags and cut words
  in half; "Rest pose" scattered multi-mesh costumes (three.js posed each
  skin from its own stale bind matrices; the saved pose is restored
  instead), and costumes with only battle motions opened in that pose; four
  costumes ship without an Avatar, so their motions now take bone paths
  from the skeleton (matching the Avatar's exactly where both exist); each
  costume listed every other costume's signature moves; three library
  backdrops are ETC2 (decoder ported from texture2ddecoder, every pixel
  matches); two costumes have no full art and show their large card;
  `bgm_delay_settings` was listed as a track; the viewer linked costumes
  without a model; "Save PNG" and the 3D snapshot did nothing in WebView and
  now open the system save dialog; tapping a second voice line quickly
  stopped both; uppercase `<I>`, a stray `</I.` and "<3" in game text were
  mishandled. `test_archive.py` (10 tests) and the Go tests pass. On the
  emulator: 2P's Mock Machine renders whole in its battle idle and rest
  pose, a snapshot and a still saved to Downloads as PNGs, and Noelle's
  Dissenting Weapon (no Avatar) played its motions.
- Speakers and chapters: the main story's event maps (`eventmap/main`, read
  by the Go library's `scenario.go`) list the lines each map plays, the actor
  each is attached to and any speaker shown instead; Go reads the same 6,751
  map lines as UnityPy. Names are the game's own actor names. 5,562 of the
  7,909 main-story scene lines are named. These are the lines the maps name,
  plus lines with the same voice code in the same scene, or in the same
  season when at least 90% of that code's lines are one actor's. Narration,
  title cards and the unnamed girl stay unlabelled, as do event, character and
  side scenes, which the game narrates without speakers (one voice code per
  scene). The maps are named by quest map number (season, route, chapter order).
  This regroups the main story into the game's chapters, with their own names:
  both Season 2 routes, the intermissions and Season 1's Interval Prologue. Both
  routes' finales play the two Season 2 endings, which are filed under the first
  route. The other stories are named the same way: the event maps in
  `character`, `endcontents`, `limitcontents`, `marathon` and `side` name the
  text files they read, and their quest map numbers lead through the event
  quests to the Character Quest's character (shared by that character's Dark
  Memories and Recollections of Dusk), the Record event's title, or the side
  story's character. All 112 story groups are named. The battle prompts that
  every side map shares are filed as "Other scenes". The Library's 535 summaries
  are filed the same way: the main story's under each season's chapter names
  (titled by quest where the game titles them), the events' by Record name
  (their key number is the event chapter's SortOrder; all 45 checked against the
  scenes they quote), and the Character Quests', Recollections of Dusk' and
  Dark Memories' by character.
- Weapons: 639 of the 640 weapon folders convert to glTF with the costume
  code (the last, wp003001, has no mesh or art). 52 variants have only a
  prefab, and their mesh is in a sibling's skeleton bundle. That sibling is
  in the same series (wp005528 draws wp005505's) or, for 19 of them, in
  another series of the same type. All 1,280 weapon art images decode. Records
  show each weapon's art and open it in the 3D viewer, standing up and framed
  whole; the two "Defective" weapons are listed too. The viewer now frames any
  model by its whole bounding sphere in the narrower view angle and zooms out to
  four times that.
- Movies: the Library's categories are the seasons (the game labels the
  first two "2020" and "2021" and leaves the third unnamed) plus the
  title-screen movies. Each season now also lists its story scenes, named
  by chapter from their codes (mm + season, route, chapter, part), and the
  English-voice cut plays where there is one. The 108 dated clips that the
  game's announcements played are grouped by the year they ran. Each is
  titled by its caption, preferring a line that names a character. 180 movies
  are listed (35 exist only in Korean or Japanese cuts and were hidden before);
  8 with no announcement or caption are "Other clips".
- Music: the game has no track titles (each event map's _bgm string is the
  same leftover default), but every map names the track it starts
  (_bgms: track and stem, bgm_1071_2), and the battle tables name theirs.
  Each track is filed where it is first heard (a season's chapter, a
  character's stories, a Record event, a side story, or battle) with the
  other places. 312 of the 352 tracks are placed. The other 40 never play
  anywhere and are filed as "Other". Track 9999 is 8 s of silence (3.9 KB of
  Vorbis) that maps play to stop the music. It is left out. Not checked on iOS
  or a physical phone.
- Gallery names: stills are filed by main-story chapter (still_main_ +
  season, route, chapter id, number), event scenes by Record event (the
  2d/ev folder's code is the event's) and part, and Library art by the
  summary it sits beside (bg + the summary key's numbers; 396 of 535
  summaries have one and now show it), report, Lost Archive, movie or
  record. Photos have no names in the data and are numbered.
- Companions, Memoirs, Debris: all 53 companions show their art,
  description and 3D model with motions; 144 Memoirs are listed by series
  with their art; 181 of 182 Debris show their picture.
- Other models: the Characters tab lists Mama and the cast (ma), story
  characters (np, pc, pe, sp, um) and enemies (mt) by family: 10, 248
  and 230 models (110 enemy looks borrow their family's skeleton; mt042001
  has none and is left out). An enemy is named by the game's own name for
  its model (costume.name.mt…, 148 looks: Beast Type, Puppet Type, Sea
  Creature Type…), otherwise by the boss names of the quests it fights in
  (quest -> scenes -> battle groups -> NPC deck -> boss-type member ->
  costume skeleton and variation). Event puppets are never marked as bosses.
  When a boss name has no marked boss, it goes to the look that is fought in
  every such quest and seldom elsewhere (Birthday Puppet is mt002046). Looks
  still unnamed take their family's name and element (variation 1xx-5xx is Fire,
  Wind, Water, Light, Dark in all 99 named looks). 9 enemy looks stay numbered
  and one family (mt043, whose boss name is the garbled "%ol13##") is
  unnamed. The cast's names come from actor.object.name (by actor object
  and by m_actor's name id: the um models are "Box"); 36 story families,
  mostly silent extras and props, have no English name anywhere ("-" or
  absent, and never a speaker) and are listed last under Unnamed. Garbled
  names (■ blocks, "&f33") are skipped.
  Enemy looks drew their textures from the family's first look, so the
  model code now loads those too (mt008101). The story characters (pc, pe,
  sp, um and one ma) came out untextured, because their shader keeps the
  colour map in _BaseMap, not _MainTex. pc009001's hair leaves the slot empty
  and takes the texture named for the part (t_pc009001_hair_aaaa). All 542 cast,
  enemy and companion models now convert textured except two enemy eyes
  that use another family's face texture (mt019 -> mt007001) and the Cursed
  Gods' grey placeholder material. The pc textures are greyscale in the
  game files, so those figures show in grey. The props (oa) are left out.
  mt043001 is modelled 85 units tall (a costume is about 2), and its idle
  motion holds it 60 units up. The viewer's clip planes and floor now
  follow the model's size. After a motion fades in, the viewer frames the
  model again if it has left the view (checked on the emulator).
  Character voice lines keep their numbered labels: the outgame voice
  files have no subtitles in the dump.
- Web builder (Edge-based pane on Windows, local test server, site assembled
  by web/build_site.py from this branch's launcher APK): the Android APK built
  in the browser in under a minute. Against the command-line build, the
  launcher's native libraries, all 20 Chaquopy assets (the Archive's Python
  among them) and the launcher dex holding the Archive are byte-identical, and
  the patched master data decodes to the same 607 tables. The rest differs as
  designed (the command line rebuilds resources and dex with apktool; the web
  builder edits the original in place). The APK verifies with the Bunker
  public key. Re-signed with the local key, it updated the emulator in place,
  reached the game's title screen, and its Archive showed a textured cast model
  in 3D and the Memoirs with their art.

## Signed web APKs and the download fix — 2026-10-04

- `android/tools/test_apk_sign.py` passed: an APK signed by `apk_sign.py`
  (APK Signature Scheme v2, public key in `web/signing`) verifies with
  `apksigner`, and an APK that is already signed can't be signed again.
- Download failure found and fixed: the page's `<main>` and the BUILD button
  both had `id="build"`, so the build handler was attached to the whole page
  section. Clicking the download link revoked the finished APK's link and
  started another build; Chrome reported the download as a network failure.
  The section is now `id="terminal"` and the page has no duplicate ids.
- The site was assembled as CI does and run in Chrome with real clicks: BUILD
  enabled once both files were chosen, the build ran once, and the download
  link saved `bunker.apk` (304,320,690 bytes) without starting another build.
  It verifies with `apksigner` (v2, Bunker public key).
- On the emulator, the downloaded APK could not install over a copy signed
  with a different key (`INSTALL_FAILED_UPDATE_INCOMPATIBLE`), as documented.
  After uninstalling, it installed and opened the Bunker. A separately assembled
  APK signed with the same public key then installed over it as an update
  (first-install time kept) and opened with its server running.

## Web builder redesign and rename to Bunker — 2026-10-04

- The site was assembled as CI does (`web/build_site.py` with a fresh Android
  launcher, iOS framework and Python bundle) and both builds were run in Chrome
  against the real game files. Android produced `bunker.apk`: all 5,003 entries
  match `android/tools/assemble_apk.py` exactly except the patched master data,
  whose compression differs between Pyodide and native libraries; all 607 of its
  tables decode identically. iOS produced `bunker.ipa` with the current launcher
  framework, Pod Programs code and templates. Each build ran once even when the
  button was pressed twice, with no console errors. The command-line build now
  writes `artifacts/bunker.apk` / `artifacts/bunker.ipa`.

## Bunker and Pod Programs redesign, choosing players — 2026-10-04

- The launcher (Bunker) and Pod Programs use the NieR:Automata terminal look on
  Android and iOS, light or dark by the system or ⋮ → Display. Checked on the
  Android 17 emulator, the Galaxy Z Fold, the iPad and the iOS simulator smoke test.
- Every Pod Programs action was exercised on the emulator: create and restore a
  save backup; apply a content preset, restore the previous master data, export
  it and load an original; grant gems, an important item, a costume, a weapon
  and a memoir set; run an Upgrade Manager action. Fixed on the way: the
  content patcher no longer breaks on a half-written state file (writes are now
  atomic), unowned karma slots say "locked", and karma pickers fit a phone.
- Use this player: `android/tools/test_players.py` (6 tests) covers swapping,
  switching back, a device that has not signed in, and New player. On the
  emulator and iPad the game then signed in as the chosen player. New player
  needs the server to register a device ID it does not know
  (`patches/lunar-tear-new-player.patch`); on the emulator, iPad and Fold the
  game then asked for a name and started a new player, and switching back
  restored the original.

## Persistent server log and export — 2026-10-04

- Go tests: the log file keeps lines across restarts (one "log opened" marker
  per session), rotates to `server.log.1` at 5 MB, and the export ZIP holds both
  files and `info.txt`, also when written over a longer file through a descriptor.
- Galaxy Z Fold (Android 17): after an update and a restart, `server.log` in
  `Android/data/<package>/files/logs/` held both sessions and `adb pull` read it
  without root. ⋮ → **Export server log** saved a ZIP through the system picker
  with `server.log` and `info.txt` (package, Android version, model, port offset).
- iOS simulator smoke test: the server log is saved in `Documents/logs`. The
  log folder is set when the server starts, not while the app loads, because
  calling Go that early delayed the launcher. The smoke test also found that

  builds without `LunarPortOffset` reset a test offset to 0. The offset is now
  set only when the build has one. Export on iOS uses the same Go code as
  Android and is covered by the Go tests; the share sheet itself was not
  exercised on a device.

## Server checks, port conflicts and port offset — 2026-10-04

- Another device showed a black screen after the logo. Reproduced on an
  Android 17 emulator by holding port 8080 with another process: the old build
  showed the raw "address already in use" error with the server card still
  "Ready", and the game, opened directly, stayed on a black screen. Now the
  server checks itself after starting (game, assets and accounts ports, and that
  this server answers), the launcher names the busy port and shows "Not
  running", and a game opened directly goes to the launcher instead. Same
  results on the Fold. Go tests cover the check, including another program on a
  port.
- Port offset (scripts/build.py --port-offset, and the web builder's
  experimental option): at first, an offset build still failed with port 8080
  held ("Failed to connect"). Unity extracts the game's code data to
  Android/data/…/files/il2cpp on first launch and re-extracts only when the
  Unity version changes, so every update had kept running the first install's
  copy, including its addresses. The game process now deletes that copy after
  each install or update, and drops the cached asset list when the offset
  changes. Afterwards the web-built and command-line offset builds reached
  player registration on 38003/38080/33000 with 8080 held, and switching back
  to a default build re-extracted the copy and played normally, also on the
  Fold.

## Game reopened without its server — 2026-10-04

- On the Fold, after an update the game was reopened from Recent apps. Updating
  ends the server process, and Recent apps opens the game directly rather than
  through the launcher, so the game waited on a black screen after the logo;
  the server log ended with "Server stopped".
- Fix: the provider in the game's process checks that the server answers when
  the game opens, and otherwise replaces the game with the launcher, which
  starts the server and the game. On the Fold, after installing (server
  stopped) and opening the game directly, the launcher took over, the server
  was listening within about 2 seconds and the game reached its title screen
  without any taps.

## Proxy stall and Android 17 archive import — 2026-10-03

- Report: on a OnePlus 13, loading the game stayed at 20% for minutes unless
  the phone was in airplane mode. Reproduced on an Android 17 emulator with
  Google Play services and the full game files, with an HTTP proxy set that
  cannot reach the phone's loopback (as a VPN or accelerator app would be):
  loading stopped at 60% and showed "Failed to connect. Retrying." for over
  three minutes, while the game's asset requests to 127.0.0.1:8080 and its
  Facebook SDK requests to 127.0.0.1:3000 arrived at the proxy and were retried
  every 10 seconds (Octo's stall timeout). Without the proxy the same game
  loaded in about 20 seconds.
- Fix: a provider created in the game's process at start installs a proxy
  selector that sends loopback addresses directly and keeps the phone's proxy
  for everything else, and reinstalls it when Android replaces it. With the
  same proxy, the fixed build loaded to player registration in about 12
  seconds and no loopback request reached the proxy. Checked for both the
  command-line build and the web builder's APK.
- Android 17 refused to reopen a picked archive through /proc/self/fd
  ("permission denied"). The import now reads the descriptor Android opened,
  with positioned reads shared by the unpacking workers. A Go test imports an
  archive whose file was deleted after opening. On the Android 17 emulator the
  real 15 GB .7z imported 20.91 GB in about 11 minutes, with the progress bar
  following the real progress.

## Archive import and use in place — 2026-10-03

- Go tests: a .7z of the dump unpacks only revision 0 and decompresses only
  the archive blocks that hold it; a .zip unpacks only revision 0; unsafe
  paths, other formats and archives without a catalog are refused; cancel
  works. The real 15 GB Android .7z unpacked on a Mac to 201,073 files that
  match the prepared folder by name and size (3,002 also compared by hash).
- iOS Simulator smoke test, all cases passing, including: .7z and .zip import,
  moving a folder already inside the app's Documents, refusing a bad one and
  putting it back, and use in place (linked, survives relaunch, refuses to
  start without the folder, and a later copy removes only the link). Run on
  offset ports while another service used port 3000.
- iPad Pro 11-inch (M4): the real 14.9 GB iOS .7z, imported by the app,
  unpacked 20.96 GB in about 6½ minutes; the archive was removed and the game
  started.
- iPad, use in place: a copy of the game files in On My iPad (outside NieR)
  was chosen with Game files › Change › Extracted folder: use in place. NieR's
  revisions/0 became a link and its own copy was removed. After a cold
  relaunch the saved bookmark reopened the folder, the game reached its title
  screen and loaded into the 3D world from the linked files.
- Samsung Galaxy Z Fold: use in place on an extracted folder in Download, with
  All files access, linked the files without copying (the old 21 GB copy was
  freed) and opened Tools. Importing the real 15 GB Android .7z afterwards
  unpacked 20.91 GB in about 15 minutes, and the linked folder's 201,073 files
  were left intact. The first builds' progress bar showed 100% too early.
  The time-left estimate used a partial total, read while the archive was
  still being listed (12.7 of 20.9 GB on a Mac). Totals are now published
  once the listing is complete.

## iOS — 2026-10-03

- The combined repository still generates the same 291 Android sources
  byte for byte, and its Android build passed with the same signing key.
- The iOS build applied all 4 address patches, 11 sign-in framework patches
  and 13 game-code patches from the pinned lunar-scripts IPA patcher, injected
  the launcher, and signed for a development team. Go server tests passed.
- iOS Simulator (stand-in app, real launcher and server): setup screen, bundled
  master data, server start, sign-in page, save creation, restart with the
  same auth key, folder import, invalid-folder rejection and split-archive
  import with long paths all passed.
- iPad Pro 11-inch (M4), iPadOS 26.6.2, development-signed IPA: the launcher
  showed the setup screen without files. The 20.9 GB iOS assets were copied as
  11 archive pieces over USB and unpacked by the app in under two minutes.
  The embedded server started on the device. The game reached its title screen,
  accepted the terms, registered a new player, downloaded 19 MB from the
  device itself, and played the opening story.
- Remote control from the Mac (screenshots, taps and typing) worked through
  the UI-test helper.

- Tools in the iOS Simulator, with the real launcher framework and a copy of
  the iPad save: all 13 editor actions succeeded with a valid backup each,
  restoring a backup worked, the save passed SQLite's integrity check, and
  the server restarted on the edited save. The "All content" preset produced
  a master file identical to the same patch run on the Mac.
- Tools on the iPad: the three-finger gesture opened the launcher, ⋮ › Tools
  stopped the server and opened the editors on the iPadTest save. Granting
  50,000 free gems wrote `user_gem.free_gem = 50000`; "All content" applied;
  Close showed the restart screen, Close game ended the app, and the game
  reopened on the edited save and patched master data.

- Import progress: the Fold imported the 20.9 GB folder with a progress bar
  in the app and its notification; the 11:50 estimate of 15 minutes finished
  at about 12:06. The iOS Simulator showed the same bar for a 20.9 GB folder.
- Save import (Go tests, iOS Simulator, Fold): an iPad export imported on the
  Fold loaded in the game as the Fold's player (the server log shows the
  Fold's own game ID signing in to the imported player, with no new player
  registered). Re-importing the Fold's original export restored it exactly
  (identical database dump and sign-in key). Bad backups are refused without
  changing the save.

- Web builder (Chrome on macOS, local test server): the Android APK built in
  18 s and matched the command-line build entry for entry (master data decodes
  to identical tables); signed with the existing key, it updated the Fold and
  played offline in airplane mode. The same APK built by
  `android/tools/assemble_apk.py` on the command line also opened Tools offline. The iOS IPA built in
  37 s with the same files as the command-line build; signed and installed on
  the iPad, it kept the game files and save, reached the title screen and
  opened Tools.

- Raw dump import: none of the four pinned projects reads revisions other than
  0 (the server serves revision 0 for every request; lunar-base only scans for
  text bundles, which only revision 0 has). On the Fold, choosing a raw-dump
  layout (revisions/0 with the real files, plus catalog-only revisions 1-3)
  copied 20.91 GB, revision 0 only, and the game then loaded into a battle. The
  iOS Simulator check imports a raw-dump folder and a split archive of one,
  copies only revision 0, and refuses a dump that points at another revision.

Not yet verified on iOS: airplane-mode play, Safari sign-in for an existing
account, sustained play and battles, iPhone, and the folder picker with a
20 GB folder.

## Android — 2026-09-20

## Repository build

- All four submodules are fixed to the commits in `upstream.lock.json`.
- Preparing these pins plus the Android overlays and patches reproduced all
  291 generated source files byte-for-byte from the tested integration.
- The new repository's complete build passed: protobuf generation, Go tests
  with real master data, ARM64 native build, Gradle build and Android lint.
- The combined APK passed signature verification and 16 KB ZIP alignment.
  Its checksum is written locally to `artifacts/SHA256SUMS` on every build.
- Editor integration checks also passed against this repository's generated
  sources, using isolated copies of the private save and master data.
- Five synthetic asset-copy checks passed, including preservation of existing
  files, rejection of cross-revision dumps and cleanup after a failed copy.

## Runtime checks on the same integration sources

These checks ran before the sources were moved into this repository. The
newly packaged APK has not had another full emulator playthrough.

- Android 16 ARM64 emulator, airplane mode and no default network: player setup,
  opening story and touch-controlled movement passed. A cold restart rebuilt the
  game's download cache from the phone's embedded server and retained the save.
- All three server listeners belonged to the app and bound only to loopback.
  Playing required no desktop server. SQLite save integrity passed.
- Tools opened in portrait and landscape. Applying the Story preset, granting
  one free gem and restoring its automatic snapshot passed through the Android
  UI and native bridge; the gem balance changed 0 → 1 → 0.
- Host integration checks exercised every editor page and writes for inventory,
  costumes, weapons, companions, upgrades, karma, slabs, debris and memoirs.
  Session checks, inventory overflow rejection without partial writes, oldest
  retained snapshot restoration and master-data rollback passed.
- Native Android instrumentation passed master loading, SQLite, server health,
  stop/restart and backup preparation. A small folder import through Android's
  document picker passed and automatically opened the game.
- Android 17 with 16 KB kernel pages passed native server checks and game title
  startup. The original game's libraries use Android's page-size compatibility
  loader; full gameplay was checked on Android 16 with 4 KB pages.

## Still unverified

Updated 2026-11-04. Earlier items now covered by later checks: the Galaxy
Z Fold (120 fps play, a 20.9 GB folder import through the document picker,
use in place and a 15 GB `.7z` import, see 2026-10-03 and 2026-10-06), and
importing an exported save ZIP, which is implemented and passed on the
Fold, the iPad and the iOS Simulator.

- Folding and resizing on the Fold, sustained performance, battery use and
  Samsung background-process management.
- Full campaign and battle coverage.

Private game files, saved games, screenshots and runtime logs remain outside Git.
