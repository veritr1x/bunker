# Validation

## Mama’s News and the first anniversary countdown — 2026-12-29

- On the Windows Global player, isolated announcement 140 in a test save and advanced through the three captions. With the old download, the game accepted taps and Skip but stayed on the third caption. No confirmation reached the server. Skipping early worked, as did enabling **Skip Mama’s daily news** before launching.
- With the corrected download, the same input reached the closing line, confirmed 140 once, continued to the login bonus and reached Quests. Group 240 now ends at page 3 in Global. Japan keeps page 4. The Android ARM64 server library built successfully. A phone was not tested.
- `TestScheduledMamaNewsCaptions` checks every scheduled page in the client download against the language rows in the same download. With calendar data it checked 394 Global announcements (1,207 pages in English and Korean) and 513 Japanese announcements (1,570 pages). Original, fresh and Everything open data also passed. The calendar restores two more Global announcements. Dates parked in 2099 and empty date ranges were excluded.
- `TestRealGlobalMamaNews` checked all 394 Global announcements, including 6 feature introductions, against the English and Korean files. With complete media, the download matched the caption-corrected master byte for byte. With only the generated card, all pages retained their captions. With no media, the download left the affected announcements out of the queue. Fresh and Everything open each passed with 392 announcements.
- The Windows Global player ran with the localized file for movie 31 missing, English slides 321 and 322 missing, and Korean slide 385 missing. On the last page of 61, 105 and 140 the on-screen Skip button worked. The server received one confirmation per announcement and the player continued through login to Quests. The English and Korean clients share a download, so it uses only images available to both and follows the dump’s movie redirects. No Korean UI session was run.
- In a second Global run, removing the generated English card changed the download version and bypassed 105. The on-screen Skip button dismissed 61 and 140. The isolated save showed only 61 and 140 confirmed among these three.
- In the Japanese calendar, 30 daily announcements referenced 49 missing image IDs. Announcements 18 and 20 also referenced missing movies `mv_prm016` and `mv_prm017`. Bunker keeps each caption, replacing missing media with an available picture from the same announcement or a generated letter card. The server checks the platform’s catalog, file sizes and generated slides on startup. Restoring missing files changes the version of the download.
- `TestRealJapaneseMamaNews` checked all 1,543 daily page references against the local catalog. All 30 announcements kept their schedules and page counts. Calendar, fresh and Everything open data passed. With the letter card unavailable, 6 announcements still used their own pictures and 24 had an empty display interval in the download. The source data and confirmations remain unchanged.
- In the Windows Japanese player, the on-screen Skip button dismissed 18, 20 and 123 and the player reached Quests. A second check advanced 18 to the missing video page, 67 to the third page and 378 to the fourth. Skip registered each confirmation once, followed by the login bonus and a return to the field.
- With the generated card removed from the isolated Windows installation, the download bypassed 18 and 20. Skip dismissed 83, 118 and 186 using their own artwork. The player reached Quests. Of those five announcements, only the three that appeared were marked seen in the test save.

## A game closed on a main-story win screen started in the won battle every time — 2026-12-29

- The fault, from a player's two logs (iOS, Bunker 2.5.0 and 2.17.0): quest 33 was won on 24 December and the game was closed on the win screen, before it reported field 277. Every later start called `UpdateMainQuestSceneProgress` for battle 215 with no `StartMainQuest`, sent `FinishMainQuest` with `isMainFlow=false` after a win or a retire, and then asked the server for nothing more (a black screen with the battle music).
- The game's `Story.ApplyNewestMainScene` (read from the 3.7.1 Android library) starts from `IUserMainQuestMainFlowStatus.currentQuestSceneId` when `IUserMainQuestProgressStatus` names no scene. A win kept that scene on the battle until the game's next report. 150 main-story quests show their full result on a battle and go on to a field.
- Host tests on the Global data (20240404193219): `go test ./...` in `server/` passes. The six new tests fail without the change and pass with it: the calls from the log through the quest and sign-in services, the save as the earlier versions left it, and a win in every main-story battle that has a result.
- Story Jump to the next quest moves such a save on 2.17.0 (checked with the server's own jump on the Global data, not in the page).
- Not checked: the game itself on any device or player. Story replays from the World Map keep their own scene and were not looked at.

## Remote Lunar Tear › Rewind Story — 2026-12-28

- On Windows, the Bunker forwarder connected over loopback to a Lunar Tear v1.0.5 game server built with the extension. A test HTTP service supplied the Global catalog. Chromium exercised review, cancel and confirmation in the visual and classic pages. On signing in again, one player moved from Season 3 scene 2029 to Yuzuki's scene 1201 and the other to Hina's scene 601. Both used the main story flow.
- Each player retained 10,980 gems and identical inventory rows. Only the login, main quest, Cage, quest and quest mission tables changed among the player tables. Both device copies kept all 126 paid quest records. The offline restore tool returned both players to Season 3.
- With Global and Japanese data, the server tests played each route through Season 3, rewound, reconnected and completed all 62 quests on the opposite route over authenticated game RPCs. There were no repeat first-clear or completed mission rewards. The tests also checked refusal of stale, reused and cross-player confirmations, and rollback on backup failure.
- A stock server refused the preview and still supported Save copy. The Linux server tools were cross-compiled. These checks did not include the remote game client on a physical device.

## Pod Programs › Story Jump › Rewind Story — 2026-12-28

- On the Windows Global player, two isolated saves reached Season 3 quest 502 by jumping through opposite routes. Each rewind preview showed 64 cleared quests to reset. Both edits created backups. Comparing the database before and after each rewind showed changes only to main-story position, quests, quest missions and the Cage location. Both saves kept 10,520 gems, 16 costumes, 17 weapons and 5 companions.
- After **Continue**, the game started Yuzuki's prologue (401) on the save that had finished Hina's route and Hina's prologue (301) on the save that had finished Yuzuki's route. Both used the main story flow. The Windows checks covered the prologues.
- With Global (20240404193219) and Japanese (20240405123139) data, `TestRewindStorySave` reloaded each rewind from SQLite and ran all 62 quests on the other route through the server's quest handlers. No first-clear or previously completed mission reward paid again. Jumping forward to quest 502 from the same checkpoint also gave zero gems and no items.
- The Story Jump page tests covered the classic layout and the visual layout at four viewport sizes, including preview, confirmation and backup feedback. These were browser tests. Mobile devices were not tested.

## Texture packs on the Windows and Linux players, and an upload another view of the page deleted — 2026-12-13

- On: one Windows computer (Windows 11, GeForce RTX 4090) and its Linux side (WSL 2, Ubuntu 24.04, same GPU through Mesa's d3d12 driver, game in a 1280×720 Xvfb window). Players: those of reincomp 0.7.3, with the server and Pod Programs built from this commit's parent; no release was made. No phone, iPhone or iPad, and no Linux computer without WSL.
- A 21.5 GB pack (43,155 files, ASTC 6×6, textures up to 4096) was sent to each player through the Texture packs page's own requests (`/textures/upload` in 32 MB pieces, `/textures/upload/finish`, `/textures/progress`, `/textures/switch`), not through a browser.
- Linux: upload 191 s, import 83 s. Switched on: log "43155 files from the packs switched on", the game returned to its title, asked for 69 MB then 226.83 MB, and the field's floor near the camera was visibly finer (same spot, same camera). No conversion failure in the player's logs.
- Windows: the first attempt failed at 7.7 GB with `409 {"size":0}`: a view of the page (opened in the game's own Bunker during the upload) removed an upload whenever no import was running. With this change (an upload that took a piece within the last 60 seconds is left alone): upload 276 s, import 214 s, same result in the game. No `.error` file among the converted bundles.
- Host tests: `android/tools/test_textures_page.py` (41); the new test fails without the change and passes with it. The android/tools (739), ios/tools (64) and web (23) lists of `scripts/unit_tests.sh` pass.
- Not checked: a pack added from a link on these players, a battle or a menu with the pack on, the pack's menu art on screen, removing or reordering packs there, a computer with less memory or graphics memory than this one, and the page in a real browser view on either player.

## Texture packs: the game stuck at its start after the packs changed while it was closed — 2026-12-13

- On: host tests and one Android emulator (Android 16 ARM64, Google APIs image, on an Apple silicon Mac). No phone, iPhone, iPad or desktop player.
- The fault, before this change: with a 23 GB pack on, the packs were changed while the game was closed. At every later start the game showed "Failed to connect. Retrying." before its title, with packs on or off. It asked for one title picture again and again (`ui/still/season1/...`): the server sent the original file (198,818 bytes) to a game whose list named the pack's (1,160,137 bytes).
- Host tests: `go test ./...` in `server/` passes except for `mobile.TestMissingAssetsDoesNotOpenPorts` (port 3000 held by another program). The four new tests in `internal/translation` fail without the change and pass with it. `android/tools/test_textures_page.py` (35) passes.
- Emulator, with the change: the game took a list with two packs on; the second was switched off in `enabled.json` with the game closed; at the next start the log reads "49393 files of the list the game holds ([hd-2k bake-span]), until it takes the list", the title came up, the game took the new list (`held.android.json` then names one pack) and the field loaded.
- Pack order (Move up, Move down): `go test ./mobile/` and `test_textures_page.py` (40) pass. Emulator, two packs on: Move up on the second wrote `["bake-v4-6x6","hd-2k"]` to `enabled.json` and the page listed them in that order; Move down put it back. The game was not started between the two.
- Not checked on a device: a pack removed while the game holds its list (host tests only: its files stay, it is not listed, and they go after the next list), iOS, a computer serving several devices (the packs remembered are those of the last list given to any of them), and a pack replaced by another build under the same id while the game holds the first (its files are replaced at once, so the game could ask for bytes that are gone).

## Display: one and a half and two times the screen's resolution — 2026-12-13

- On: host tests, one Android emulator (Android 16 ARM64, Google APIs image, on an Apple silicon Mac, screen 2856×1280) and one iPhone 18 Pro Max (iOS 27.2, screen 2868×1320). No Android phone, iPad or desktop player.
- Host tests: `android/tools/test_display.py` (52, 3 skipped without the game library), ios/tools (100) and `scripts/check_translations.py` pass. `LunarDisplay.m` and `render_supersample.c` compile for an iPhone (`clang -fsyntax-only`). The whole of android/tools has 21 failures in `test_type_scale`, `test_calendar_timeline`, `test_archive` and `test_story_jump`; they fail the same way without this change.
- Emulator: `resolution=native200` logs "Supersampling: 5712x2560 drawn for a 2856x1280 screen", `native150` "4284x1920 drawn". Screenshots stay 2856×1280. Edges in the field (hat brim, hair, bandages, leaves) are smooth at two times, in between at 1.5, stair-stepped at the screen's own resolution. Taps on the field's menu button, Loadout and a character's equipment landed at their on-screen places.
- iPhone 18 Pro Max, a build signed for the device, `resolution=native` then `native200`: `display.status` reads `ok`; the same spot in the first chapter's field is stair-stepped at native and smooth at two times. Screenshots stay 2868×1320. The title's tap and the field's menu button worked. Frame rate, heat and memory were not measured, and `native150` was not run.
- Tried first and dropped: the render pipeline's own scale (LWRP `m_RenderScale` 1.5 and 2); the screen showed a part of the larger picture, enlarged.
- Not checked: an Android phone (frame rate, heat, memory, how its compositor shrinks the picture), an iPad, battles, story scenes, a Japanese build, a screen whose larger size passes 8192 pixels, and the option together with FSR 1 or SGSR (the upscaler is left out above the screen's resolution; only the code path was read).

## Texture packs, and the language pack's deleted builds — 2026-12-12

- On: host tests and one Android emulator (Android 16 ARM64, Google APIs image, on an Apple silicon Mac; game drawn at 5712×2560). No phone, iPhone, iPad or desktop player.
- Host tests: `go test ./...` and `go vet ./...` in `server/` pass, except for `mobile.TestMissingAssetsDoesNotOpenPorts` (port 3000 held). android/tools (724), ios/tools (64) and web (23) pass; scripts (260) pass except for `test_serve.test_one_command_starts_both_and_ends_both_when_one_ends`, which fails on `main` too on macOS (`/private/var` against `/var`).
- Emulator, with test packs of two characters' colour textures at twice the size, the 3D Viewer as the check and the game's download cache read after each step:
  - Add by link (listed off), switch on, switch off while the game runs (title screen, originals shown).
  - Remove while off, add the same files under another name and switch on while the game runs: no wait at loading, no cache entry broken or pointing at the removed pack. This left the game at "Loading… 50%" before.
  - A wrong md5 in a pack's index: "A file in the pack is damaged."; nothing installed, the installed pack untouched.
  - Two packs replacing the same files: the one switched on later is used. A pack that is on, removed while the game runs: the other pack's files shown.
  - A pack added from a file through Android's picker (Downloads): copied in pieces, added, the copy deleted.
  - The Italian pack on with both texture packs on. The language pack's hang: the Italian pack again under another version (a new build of the same 6,308 bundles): the old build was deleted after the new list was served, and the game loaded.
  - Pod Programs in Italian: shared words translated, numbers the Italian way; the page's own words are English until translated.
  - Build with the review's fixes: both packs removed (one on, one off), the same pack added again and switched on: shown, no wait, no cache entry broken.
  - The Story characters mod with a character pack on (the story played as Dimos, Departed Gunman): the field loaded with him in the protagonist's place; the served list names the language build, the banners, the packs and the motions.
- Not run: a link import interrupted and resumed, and an unfinished pack's Discard (the test packs are too small to stop between files; host tests cover both); a file upload refused for lack of room; a pack that stops fitting after the game files change (host test only).
- Not checked: an iPhone or iPad (its bridge call was not run); the Windows and Linux players, their converter with a pack's bundles and its cache; a computer serving both platforms' files; a real phone's memory with large packs; packs of several GB.

## One server, every device (docs/REMOTE.md) — 2026-12-10

- A contributor's runs, on their own devices. No iPhone or iPad was used.
- Computer: Ubuntu 24.04 x86-64, `python3.11 scripts/serve.py` on the Global Android resource dump and master (20240404193219), port offset 0, reached over a LAN and over Tailscale.
- Android (Pixel, Android 17), APK built from this branch with `scripts/build.py`: with Server set to the computer's address the game played on its save with no game files on the phone; Pod Programs and the Archive opened from the launcher; a change in Pod Programs (gems) returned the game to its title within a few seconds; Server changed and cleared from the ⋮ menu, while stopped and while running.
- Windows, reincomp 0.6.5's package with its launcher, launcher page, server and Pod Programs built from the two branches (the recompiled player is 0.6.5's): played on the Linux computer's server; a wrong address reopened the launcher with the error; `-server` served the save and the same EXE then played on that server.
- Linux: reincomp's Linux Bunker step (build/linux_player/bunker_runtime.py) built from this branch, and its launcher's `--server` brought up the server, Pod Programs and the Archive. No Linux player was run.
- iOS: the iOS branch build (framework, Python runtime, the simulator's controller check) passes. Nothing was run on a device: the Server setting, the forwarder and the settings sync on iOS are unverified.
- Not run: a phone on a Windows computer's server; the second screen's pages (served without live values).

## Battle mods in story battles — 2026-12-10

- Host only: no emulator, device or desktop player was used.
- android/tools/test_battle_mods.py (24 pass with test_title_now.py): `story=on|off` is read and written, a file without the line reads as off, the Arena gets the chosen mods whatever Story Battles is set to, other battles get them only with it on. battle_mods.c, battle_mods_settings.c and battle_mods_ui.c compile with gcc -std=gnu11 -Wall -Wextra.
- Not checked: the dialog's four rows on a screen (the rows are 1.2 button heights apart where three were 1.5), the MODS button in a quest's HUD, and the player's party being found in a story battle with a guest or a party the story supplies.

## Content's unnamed summons — 2026-12-05

- Host only: no emulator, device or desktop player was used.
- The report: 11 tiles "Summons #N". Reproduced with android/tools/test_content_names_live.py on the global game data (20240404193219), the Android resource dump's revisions and the server's summon-list.json, with no game text where the process looks: 1.15.2 gives exactly those 11; after, 465 tiles, none unnamed and no two alike. The game text names 469, 470, 525 and 528-531; 124 and 536-538 have no gacha.title at all.
- The CrossOver install on the Mac (reincomp-play, its own prepared data read in place, nothing written): with its game text 1.15.2 leaves 124 and 536-538 unnamed, and all 11 without it; after, none either way (`--pods`).
- Host tests: test_content_choices.py's InstallTiles fails without the change. Go tests of masterdata, service, runtime and gametime pass with BUNKER_TEST_MASTER set; `scripts/unit_tests.sh` passes (in a worktree with the main checkout's submodules and prepared server linked in).
- Not checked: the Choose page in a running install (prepare_data reruns once after the update, format 5).

## Content's summon names in Choose — 2026-12-05

- Host only: no emulator, device or desktop player was used.
- Host tests: test_content_choices.py's SummonTiles fail without the change (the two Abstract Ruler summons get their own titles, a paid-only twin named by its shard gets "Paid gems", weekly summons get the month and free summon days the day they first ran, no two tiles alike, also without the game text). bunker_content_summons_test.go checks the list's first runs and paid-only summons. Go tests and `scripts/unit_tests.sh` pass as in the entry above.
- Global game data (20240404193219), calendar off, the global English game text (translations/game/shop/en.json) standing in for the game's text bundles. Before: 465 tiles, 290 of them sharing 96 names (two "Paid Only: Abstract Ruler Summons", 105 weekly summons on 11 names). After: all 465 have different names, 165 of them with a date, "Paid gems" or a summon number. Without the game text the names differ as well (221 marked).
- Not checked: the Choose page itself on a device, and other languages' month names.

## Event login bonuses catch up the days the calendar skips — 2026-12-05

- Host only: no emulator, device or desktop player was used.
- bunker_login_bonus_test.go on the global game data (20240404193219), card 9 (open 11-17 August 2021, seven stamps); the tests fail without the change. At 7 weeks a week, a login the next real day on 18 August gives all seven stamps although the card has ended (none before); away two real days, six; Next week on the same real day, seven (one before); away nine real days at speed 1 and then Next week, the jumped week's five days (none before); away five real days at speed 1, only today's stamp, as before. Nothing is caught up on a first login, after the clock went back, or on a calendar other than the last login's; a new loop carries on; with the calendar off nothing is stamped and the saved login clock is cleared.
- Go tests of the whole server pass with BUNKER_TEST_MASTER set, except server/mobile's TestMissingAssetsDoesNotOpenPorts (port 3000 held); `scripts/unit_tests.sh` passes.

## Content's Summons choice on every summon — 2026-12-05

- Host tests and one Android emulator run. No device or desktop player was used.
- Host tests, failing without the change: bunker_content_summons_test.go (None closes the added and medal-only summons and keeps the event summons, Choose opens only the chosen ones, All and game data Content did not make are left alone, the notice windows do not reopen what was closed) and test_content_choices.py (the summons listed and counted, content.json for None, Choose and All, a chosen summon kept while the list is missing). Go tests of masterdata, service, runtime and gametime pass with BUNKER_TEST_MASTER set; `scripts/unit_tests.sh` passes.
- Global game data (20240404193219) patched by Pod Programs' own patcher, the server's catalog built from it (calendar off), open premium summons counted one per banner art. Before, None: 286 open (250 premium, 36 event); All: 475 premium, while Choose listed 155. After: None, no premium summon (the event summons and Mama's Dream stay); All, 472, and Choose lists the same 472; Choose with five picks opens exactly those five.
- Android emulator, APK built from this branch, Story only: content.json and summon-list.json were written and the home banner showed only Mama's Dream, but the Summons screen stayed in fog with no tabs and no list (the game opens on its Premium tab and draws nothing when that tab is empty). The nine ticket summons (970001-970009) now always stay open and are left out of Choose, which lists 463; a host test covers it. The Summons screen with them has not been seen yet.
- Not checked: the Choose page with its tiles (the added summons' art comes from their banner bundles where the game files have one), iOS and the desktop players.

## Voice language for a new player — 2026-12-04

- Host tests, failing without the change: android/tools/test_voice_language.py (asked once per device, opened once when the name entry comes up, the choice applied as it is made, Cancel restoring it, giving up when the screen never opens) and the Android and iOS wiring. voice_language.c compiles with the NDK (-Wall -Wextra, no warnings) and with MinGW for Windows.
- Android 16 emulator (bunker_api36), global game, the library built from this branch put over the installed one, a new player made in a copy of the save. Tap to Start: the voice screen opened over the name entry at once, showing only Language > Voice (English, Japanese) with Cancel and OK. Japanese, OK: saved and live voice 23, voices read from "ko" (the global game's Japanese dub); a name was registered and the prologue started. English, then Cancel: English applied ("en"), then Japanese put back. English, OK, then another new player on the same device: no voice screen.
- The voice was not listened to (the emulator recordings have no sound): it was checked through the game's own voice folder.
- Not checked: iOS (built from the same C; not run), the Japanese game (the step is off there), a real device, and a controller on the voice screen.

## Second screen (Map, Battle and Bunker on a lower display) — 2026-12-02

- No two-screen device was used. Everything was seen on an Android 16 emulator (a copy of bunker_api36) with a simulated second display of 1240 by 1080 at 240 dpi, the game 3.7.1 with the 20240404193219 game data, and the option set to On (Auto takes only a display Android calls built in, which a simulated one is not).
- Host tests: 267 pass in the ten second-screen test files; `scripts/unit_tests.sh` passes. Connected tests on the emulator: 20 of 21 pass, SecondDisplayTest among them; `UpdaterTest.testPlayerFacingErrors` fails as it does on main.
- Opening and closing: the second screen opened about 3 s after the game started, in a process of its own (129 MB with the map shown), and the game kept the focus. When the second screen opened at the same moment as the game, the game was drawn sideways; fixed by a wait of 2.5 s after the game's process appears. Removing the display closed the screen and ended its process; putting it back reopened it. Stopping the server closed it.
- Map: the save's chapter showed with start points, scarecrows and pickups. Places were compared with the game's own Map screen for two of the four ways a picture can be turned (chapters 15 and 16); the other two rest on the same formula. Moving, icon cards and the chapter list worked. Two-finger zoom, and a pickup going from not found to found, were seen only in a desktop browser against the same pages.
- Player's place: written five times a second while the second screen was open (`saves/map.now`), read from the game's step counter. The pin sat on the first scarecrow's icon when standing there and followed a short walk; a drag let go of it. The arrow shows the direction last walked, so it does not turn while the character stands. Not seen: the pin in Mama's Room (host tests only), after a change of level or chapter, on a map turned the other two ways, during the game's auto-walk, and with the character on a moving platform.
- Notices and counts: the Notices button, its list and the chapter list showed the pickups left. Tapping a line to open its chapter was not tried on the emulator.
- Battle: live values were written in a story quest, a three-wave event quest and an Arena battle, only while the second screen was open; the file was gone within 2 s of removing the screen's marker and within 3 s of the game going to the background. "Paused" was never seen. In each fight the Battle tab opened about 2 s after the first values, bars and waves followed, the card showed missions, enemies and drops (the Arena card the opponent's three characters), the result showed Won or Lost, then the Map came back. With the game killed mid-fight the bars were gone within 3 s.
- Deck on the card: shown for a quest in play outside a fight; none during a story quest that uses the game's temporary deck. In the Arena none was shown on the emulator; the card now takes the deck the server notes at the wave's start, checked against a save taken during an Arena fight, not seen again on the screen.
- Bunker tab: the launcher, Pod Programs and the Archive each opened on the lower display and closed back. The game kept animating and its audio player stayed started (read from `dumpsys audio`, not heard); after each close the game was the focused window and a held W walked the character. DEPLOY on the lower launcher brought the running game forward without restarting it. With the choice Off, or with one display and Auto, the Bunker button opened the launcher over the game as before; with one display no `:second` process ran and neither `saves/second.on` nor `saves/battle.now` was made.
- Covered by host tests only (changed after a review): an opponent or a Subjugation quest left noted by a game closed mid-fight no longer names a later quest's fight; a map read while its files were missing, or a kept map file cut off mid-write, is read again; the game opened from the launcher on the main display goes where the launcher is; changing the choice between Auto and On leaves an open screen open.
- For the owner of an AYN Thor or another two-screen handheld to confirm: that Auto picks the lower panel (and that a phone plugged into a television is left alone); that a touch on the lower screen leaves the controller and the keys with the game; that the game's sound carries on while a Bunker screen is open below and after it closes; that the game's picture is the right way up when both screens open; and that nothing flickers when the second screen opens.
- Not checked: Ctrl+B with a second screen (the same code path as the Bunker button), a Subjugation battle and an extra quest on the Battle tab (host tests only), a change made in Pod Programs from the lower screen, a display unplugged while a Bunker screen is open on it, and any language but English.

## Quest skips on campaign subquests and the Arena opponents' force — 2026-12-01

- Skip price, found on the Android 16 emulator (bunker_api36) with 1.12.29 and the Original calendar: the Dark Lair's Easy quest showed a skip price of 7 stamina and the server took 15. Other skips (a story quest, an event quest without a campaign, a 1000-stamina skip) went through.
- The fix on the game data (`TestSkipPriceOnTheGameData`): that skip costs 7 during a half-stamina campaign. Old and new prices differ for 189 of 4,500 skippable quests on the emulator's data and date, and for none of 3,453 on a default install. The same skip on the Windows build (reincomp 0.5.1 under CrossOver, default data) was charged the 7 it showed.
- Arena force, from a player's log on 1.12.27: the defense deck was Arena deck 3, whose force the game never sent, and the list showed opponents at 100 and 104. `TestProfilePowerIgnoresTheUnreportedPlaceholder` covers it.
- Host tests: `scripts/unit_tests.sh` passes; `go test ./...` passes except one test that needs port 3000 (held on this Mac).
- Not checked: either fix in the game itself (no build was installed), the refused skip's "Process failed" screen, and the reporting player's own log for the skip.

## The desktop builds' server and Pod Programs changes on Android and iOS — 2026-11-30

- What moved: the 88 patches reincomp 0.5.0 applied to Bunker 1.12.28's server and Pod Programs are now Bunker's own source, with their Go tests (desktop-only parts left out). A prepare from the new sources gave the same tree, byte for byte, as the patches applied by hand.
- Host tests: `scripts/unit_tests.sh` passes; `go vet` is clean; `go test ./...` passes except three tests that fail the same way without the change on this Mac (port 3000 in use; one needs patched game data). Host crawl with a real save and game files: 36 Pod Programs routes under Python 3.11 and 3.13, and 106 Archive pages of 37 kinds plus three searches under Python 3.13; no server errors.
- Android 16 emulator (bunker_api36), installed over 1.12.28 with its save: update start, login, field. Restore Stamina showed 100 gems and took 100. Record: City of Discontent quest 1 started, cleared and paid (`FinishEventQuest OK`). Pod Programs pages opened: Content patcher with the calendar on, Save data, Display, Language, Summon rates, Mods, Gift, Deck Builder, the player list and a player's page. Archive: Home, Story, Records, Characters, Music, Schedule and a search. Found and fixed: the Archive did not build on Android's Python (SQLite 3.50.4 without FTS5); the search index is now optional (`test_archive_search`).
- Android menu fixes (`menu_fixes.c`): the seven original instructions match the Global game library and the module applied without its warning. The three screens themselves were not opened.
- iOS: `ios/tools/simulator_smoke.sh` passes. iPhone 18 Pro Max, installed over 1.12.25 with its save: server started, login, field; Archive (Home, a search, Records, Schedule) and Pod Programs (Content patcher, Save data, Mods, Gift, Deck Builder, the player list and the player's page) opened. No quest was played and no purchase made on the phone.
- Not checked: the Japanese Android game, the Hard enemies rebuild of an install that had the multiplier on, memoir, Arena, Exalt and Awakening changes in the game (their Go tests pass), and the player editors' grant and upgrade actions on a device.

## Daily quests from a loop's first week — 2026-11-26

- The weekly masters from launch: chapters 1-6 and 8 dated 2020-05-06 to 9999 and their schedules (2, 4, 6, 8, 10, 12, 42) 2020-01-02 to 2030, until the file of 17 October 2021. A check of every rotating table for rows open at launch under a placeholder date found these 14 and mission term 1002.
- Host tests: test_history_runs and the Android calendar tests pass.
- Android 16 emulator (bunker_api36), the save from 2026-11-23, the calendar's clock set back to week 4 (26 Nov 2026 = 19 Aug 2021). Before (1.12.20+dev): Subquests had no Daily Quests. After: the calendar's data rebuilt on the first start (data version 9), Subquests listed Daily Quests, and Daily Quest: Easy started, cleared and gave its rewards.
- Not checked: iOS, the "Show original dates" view, and a calendar turned on fresh rather than updated.

## Android keyboard in Pod Programs — 2026-11-15

- Host tests: test_landscape_layout.py, test_archive_landscape.py and test_info_buttons.py (31 pass).
- Android 16 emulator (Medium Phone, API 36), on-screen keyboard on, screen set to 1080x1920 so that, as on the reporting Samsung phone, the page with the keyboard open is wider than tall. Before: tapping Item Editor's +amount turned the page into the side-column layout under the keyboard. After (the 1.12.5 launcher with the fixed pages): the page stayed upright and "250" was typed in +amount; Consumables › Filter took "medal" the same way. On its side, Pod Programs still showed the side column.
- Not checked: a real phone, and the Archive's search fields (the same rule).

## Launcher Auto deploy on iOS — 2026-11-14

- iPad Pro (M4): ⋮ shows Auto deploy: On. With it turned off, after the app was closed and opened again, the Bunker opened over the game and Deploy went to the game. With it turned on again, a restart opened the game directly, as before.

## Arena battle mods and Pod Programs › Arena points — 2026-11-13

- Host tests: android/tools/test_battle_mods.py (7 pass), test_arena_points.py (5 pass, the real player page rendered), and the catalogue, player and text tests. Server Go tests: pvp SetPoint, and the editing shim's set_arena_points on the patched game data (52,000 points, rank 1) and on the original data (every season ended: refused, save unchanged).
- iPad Pro 11-inch (M4), iOS build: with all three mods on, Arena battles were won in about 16 s (52,049 → 52,090 and on); HP showed 1,000,000,000; quests and other battles were left alone. A first build treated the player as the opponent and lost one Arena battle (−70 points); fixed before any release. MODS sits left of fast-forward and opens BATTLE MODS; the battle pauses while it is open; flips save to saves/battle_mods.conf at once and survive a restart; No death switched off gave each character their own max HP back.
- Android 16 emulator (bunker_api36), the same shared code: two Arena battles recognised and won (0 → 100 → 195 points); MODS showed; One Hit flipped to OFF and the file followed.
- Known: with No death on, a character's HP number keeps its old value until the character is hit.
- Not checked: a Japanese build (the popup's Japanese words), an iPhone, and a battle ending or the app going to the background with BATTLE MODS open.

## TV launch, black bars, updates by the new updater — 2026-11-09

- iPad Pro 11-inch (M4), iPadOS 26.6, a TV on a cable (3008x1692 points). Opened straight onto the TV, the picture was small and upright (Unity's window 834x1210 in a 3008x1630 scene); with window and view both fitted to the scene ({{0, 0}, {3008, 1692}}) the game drew 1280x720 then 1440x992 in landscape and looked right. Opened on the iPad: unchanged.
- Black bars (window=fit): MetalFX wrote the game's shape inside the window (4912x3384 in 6016x3384 full screen, 2987x2058 in 3008x1029), centred with bars; confirmed on the TV.
- Updates: a dev build updated to a 1.10.5 test release served from this Mac; each build logged "Building with the new version's updater", and the release's real 1.10.1 bundle loads its updater and its 89 game fixes from the zip. The panel showed no buttons while building.
- A landscape lock was tried and taken out (iPadOS refused: "The current windowing mode does not allow for programmatic changes to interface orientation"). The game turns with the iPad, upright included (834x1210, drawing 1440x2089).
- Deck Builder's page tests fail on 1.10.3's page and pass on this one.
- Not checked: an iPhone, and the [App] memory and heat lines (no warning happened).

## iPad on a TV and Deck Builder on a big screen — 2026-11-09

- iPad Pro 11-inch (M4) with Stage Manager, a TV on a cable (3008x1692 points, drawn at 6016x3384), upscaling on at 1080: through window resizes on the iPad and the TV, moves between them and full screen, MetalFX wrote the window's own pixels every time (2420x1668, 2234x1424, 6016x3088, 6016x3384, 6016x3248) while the game drew 1044x720 or 1566x1080; the picture filled the TV. Before, a resize or a move could leave it in a corner or offset.
- The picture-shape fix of 1.10.3 broke in an upright window on the TV (834x1210, drawing 1079x1566); withdrawn. A 4K cap on MetalFX's output on an external display worked (3840x2160) but was taken out on request: iPadOS reports 6016x3384 as the TV's only mode.
- Deck Builder in headless Chrome with stand-in results (30 decks): at 3008x1692 the list stopped at 6 before and fills with 12 now, all 30 after scrolling; at iPad and phone sizes 6, then 30, as before. Three filter taps on a character kept the same portrait images (each tap replaced all 12 before).
- iOS tests (39) pass. Not checked: Deck Builder on the device itself, and an iPhone.

## iPad window, external display and updates in the game — 2026-11-09

- iPad Pro 11-inch (M4) with Stage Manager and a 16:9 TV (3008×1692 points) on a cable, a build of a8671e8: the game's window took the sizes it was dragged to; full screen on the TV the game drew 1920×1080 at the 1080 setting (1566×1080 stretched before). In a window resized on the iPad the picture followed (1400×720, 1335×720, back to 1045×720).
- Updates in the game: "ZIP does not support timestamps before 1980" reproduced on this Mac (a file dated 1980-01-01 00:00 in India time, Python in UTC). iOS tests pass in UTC, India, Los Angeles and Kiritimati (39). On the iPad, a dev build of 7753994 updated to a 1.10.2 test release served from this Mac: the game built Bunker-1.10.2.ipa with no entry dated 1980-01-01, the zip checked clean; signed and installed, it opened as 1.10.2. The Bunker menu, with that update offered, kept its two full-width columns (60a6c42).
- The web builder's IPAs keep the game's and the build's dates, so they were never affected.
- Not checked: an install through SideStore or AltStore, and an iPhone.

## Limited-time packs on their triggers — 2026-11-09

- Server tests on the final game data: a completion pack opens when its chapter is cleared at its difficulty, for 72 hours, once, and is bought only then; nothing opens outside its sale period; the Jumpstart pack opens from the loadout tutorial's end (48 hours before 30 March 2023, 24 after); the Ch. 6 pack only from 1 November 2021; with everything open every offer is listed. Every offer has a trigger and every trigger chapter has quests at its difficulty.
- Android 16 emulator (bunker_api36), the save from 2026-11-08, the Original calendar on (8 Nov 2026 = 1 Aug 2021): at sign-in the save opened the Ch. 12 Completion Pack and the Mythic Slab Material Pack, each for 72 hours. The Premium Shop's Limited-Time Pack tab showed those two ("Ends In: 71:56") and no "on sale for a limited time" banners for the others.

## Each event run replayed as it was — 2026-11-09

- Audit of a loop built with the Original calendar from the final game data: no two same-name medal exchanges open at once, every open event's exchange open with it, no exchange taking a medal no open event gives, every medal valid while its exchange and events are, every exchange offer shown. Without this change the audit found 26 duplicate exchanges and 53 exchanges taking medals nothing gave.
- Server, end to end on that loop: an Automata quest (200271) finished in each run paid that run's medal only: 25, then 46, then 149.
- iPad, the calendar started 2026-11-04 (loop 1): after the update its data rebuilt (data version 3) and only the 2021 Automata Medal Exchange (6008) was open.
- Android 16 emulator (bunker_api36), the Original calendar on (8 Nov 2026 = 1 Aug 2021): one Automata Medal Exchange (5 Nov–18 Dec 2026, the 2021 rewards). Quest 1 of Record: The Cage of Reincarnation gave 100 Automata Medals (25) and no Bronze Automata Medal. The result screen named the Bronze medal for the two bonus lines, which the game works out from its own data.

## Pod Programs › Story Jump — 2026-11-09

- Server Go tests with the Global (20240404193219) and Japanese (20240405123139) game data pass (the story path, the jump, the editing shim's story_jump). The two have the same story. Python tests: 583 run, all pass.
- On this Mac, a copy of the save from 2026-11-08 (start of chapter 16, route 2) and the real editing shim: the jump to the start of chapter 18 previewed its grants (two characters, their weapons, six parts, Sol Fragment ×2, 2,000 gems), cleared 20 quests, put the story on quest 325's first scene and took a "story jump" snapshot first. A jump back (quest 306) and one on the other route (quest 405, route 3) were refused, with no snapshot. At 360 px the page has no sideways scroll.
- Android 16 emulator (bunker_api36), calendar off, the same save: the jump went through with the game running. Signed in again, the game downloaded chapter 18's files (272 MB) and played its opening scene; the save moved on from scene 771 to 772.
- In a browser with a slowed connection: a preview with the game running no longer sends it to its title; two quick Jump taps show the second chapter's list; Cancel waits for a running jump's result.
- iPad, 1.10.1: a jump worked there too (checked by the user).
- Not checked on a device: a jump on iPhone, a jump under the Original calendar's first loop (the game data rebuild: tests only), and a Japanese build.

## Fixes from the Lunar Tear forks — 2026-11-08

- Server Go tests with the patched game data and a save from 2026-10-06: 417 pass, ten of them new. The same four tests fail as without these changes (TestBattle, TestEventSummonsOnTheGameData, TestLabyrinthSeasonsMoveOn, TestEventLoginBonusesStampDaily).
- Android 16 emulator (bunker_api36), calendar off, the save from 2026-11-08, the APK built at bc369ac and signed with the web build key: sign-in sent every table with no new pop-up; a Subjugation battle left open was resumed and finished (FinishBigHuntQuest OK), a Subjugation mission cleared during it; the Sun/Moon map loaded with its ornaments. No errors in the log. The Premium Shop showed the same limited packs as on 1.10.0.
- The same save, edited to the state that turning the calendar off after a jump leaves it in (things done on a day in Dec 2028). On 1.10.0: no login bonus, the roulette at 0 draws, "Clear a quest 5 times" stuck at 5/5 and "Log in" missions at 0/1. On this build: quest missions started over at 0/5, every daily "Log in" mission cleared, the roulette showed its 6 draws; with the game's day markers cleared (client-days.reset) the login bonus appeared and took its stamp. The game then showed limited-sale banners ending in 2099 (their dates come only from IUserLimitedOpen).
- Variation: Blazing Dynast (chapter 321), Quest 1, cleared twice: the second clear added memoir 9114 (series 456, rarity 30) beside the quest's own. Dungeon: The Witch's Memories, 1st Floor, under its drop-rate campaign: each of its four memoirs ×2 (92 to 100 memoirs).

## Auto-repeat with the calendar on — 2026-11-08

- Android emulator, Global, Original calendar (week 1). Character Quests › Rion Quest 1, Auto-repeat ×10: after the first clear the game showed "The quest period has ended." and stopped. With the calendar off, Record: Pure Hills Quest 1 went on to its second clear.
- Cause: the calendar's game data had m_event_quest_chapter and six tables keyed by it out of first-column order (338 chapter rows, 35 out of place), and the game finds rows by binary search, so the retry's quest type lookup (TryGetEventQuestType) failed.
- With those tables sorted the run asked for its second clear (`autoOrbit continue cleared=1/10`). The build with the fix rebuilt the emulator's calendar data on its first start (data version 2), every table in order.

## Launcher Auto deploy — 2026-11-08

- Android emulator: ⋮ shows AUTO DEPLOY: ON by default. With it turned off, a normal launch stayed on the launcher with Lunar Tear standing by after 15 s. With it turned on again, a normal launch opened the game.

## Deck Builder — 2026-11-08

- iPhone 15 Pro, All maxed: pages of six decks loaded in about 2.4 s each when simulated against 50 opponents (stage preparation 12.5 s); with the baked numbers shown they load without simulating. On a copy of a real save the first 12 attack and defense decks show the values they were ranked by, in order.
- iPad: a deck written to Arena decks 1, 2 and 4 landed in the save (deck type 2), so the Loadout screen (deck type 1) did not show it. The deck picker now offers Loadout decks, ticks nothing by itself and lists what each pick replaces before REPLACE.
- A stage prepared as the phone prepares it, with each costume's baked karma, matches the bake's fingerprint (test_deckbuilder_session).
- Pod Programs readability: every page at phone and iPad sizes, portrait and landscape, light and dark, popups and ⓘ notes open: no text under 12 px, none cut off or off screen, contrast at least 4.5:1, apart from checkboxes and radio buttons inside rows that can be tapped anywhere.

## Mods expansion — 2026-11-07

- Android emulator, Global, Comfort mods, game running. The Mods page showed its six groups. Hard enemies ×2 and Slow skills saved: the device's game data then had 9,459 of 9,553 enemy costume rows at twice their level and 28,314 skill cooldowns ×1.5, with the gift text kept and an unchallenged copy beside it; the game returned to its title and signed in again with no crash. Challenges off (and the Comfort preset later): the game data's SHA-256 matched the original (a204a35b…) and no copy was left.
- Start a new day: saves/day-start.json and client-days.reset written, the game closed; after Deploy, Mama's News played again and the friend list's cheers read 0/100. The login bonus did not come on this save: its last stamp is dated 2028-12-22 from an earlier calendar jump, and the server counts a stamp at or after today as received (a calendar-off issue, not Start a new day's).
- Friends from the story: 2B and 9S in the game's friend list with their portraits, 28/100 friends.
- Dark Lair: Easy, deck force 216,226 against 66,000, on auto. No challenges: won in about a minute. Unlimited daily plays and EXP ×3: the daily count stayed 0 and each clear gave +1,944 player EXP (648 ×3) and +96 character rank EXP (32 ×3). Free skips: a skip kept the tickets at 2,680; with 0 tickets the game greys out Skip by itself, so Free skips needs one ticket in hand. Hard enemies ×2: lost at the wave-3 boss. Weakness only with Slow skills: won in about 100 seconds against about 60.
- Tests on the real master: 9,000+ enemy levels doubled (subjugation and player-range costumes untouched, the 66 cubic-curve enemies within 2%), 27,000+ player cooldowns ×1.5 (enemy-only ones and shared fill tables untouched), weakness halving only the player's normal-battle table, stat curves byte-identical; challenges applied once through activate, restore, gift text and the calendar's next loop, and removed exactly.

## Pod Programs › Gift — 2026-11-07

- Android emulator, Global, All content, game running throughout. Sending Premium Summon Ticket ×3 left the game running, never at the title; the Gift Box listed it ("From Bunker, with love. — Deadline 01/01/2100") and Receive gave it (as 900 gems with the Comfort mod's tickets-as-gems: 278,201 → 279,101). Small Character Enhancement held at 99,989 (limit 99,999): room 10, sending 11 refused. Collection › Debris: 196 of 233 shown as Owned and not selectable.
- Found and fixed on the way: built masters lacked the gift text; the room check was refused while the server ran; the shim's granter had no possession limits; backups refused the reason "gift"; and a gift with no deadline made the game fetch the Gift Box but never open it, so Bunker gifts expire 2099-12-31.
- After the branch review: with the server running, the room comes from the running server's granter (32 ms, no second master-data load). With the Comfort mods on, Small Stamina Recovery's room was 7,783,272 (the gold cap left ÷ 120) and Premium Summon Ticket's 7,157,585 (gems ÷ 300). A count of 50 against a room of 10 was refused with SEND disabled.
- Game data without the gift text (an older snapshot restored, the game running): the first gift added the text (the result is byte for byte this build's All content, a204a35…; the old data kept as a snapshot), the game went to its title and the Gift Box then listed the gift.
- Content with the calendar off: choosing Original calendar hid the Content section and showed the start panel; Everything open brought it back.
- `go test ./...` passes with either master; all 31 Android tool test files and the notice and web builder tests pass. The CI unit-test jobs now prepare the sources.
- iOS not run; the Original calendar's gift dates not checked on a device.

## Draw buttons without a false sale — 2026-11-06

- Cause (from the iOS UnityFramework): GachaDrawButton.SetData shows the sale group whenever regularPrice differs from kInvalidRegularPrice, which is 0; Lunar Tear sent each phase's price as its regular price. Fix [38629bd]: the regular price is cleared unless it is above the price. Tests pass with either master. Emulator: Mama's Exciting Festival shows "1 time 300" and "10 times 3000", nothing struck through.

## Summon prices against their art — 2026-11-06

- Of 533 premium summons (Global), 235 take their prices from a recovered notice and 90 from their art; the other 198 used the usual prices by default. Their summon-screen art (297 images) was read by eye beside the server's prices.
- Wrong on the server, fixed [a9c4d27] in both masters (their recovered notices agree): 43, 52, 60, 85 (Japanese art), 9000007 "10x summon for 1,500 paid gems"; 9000021, 9000034, 9000046, 9000060, 9000069, 9000091, 9000100, 9000104 "10x summon for 2,000 gems" with a bonus 5 or 20 times; 9000082 "a 10x summon for free"; 9002 Advanced Handbook x2, 10 times.
- 9000086 (anniversary multi-step): its art gives no prices; its notice's steps are the server's. 186, 194, 405 have no limit on their art, which states limits elsewhere.
- Notices: sync_notice_prices.py on the pinned pack rewrote 10 reconstructed notices [3ede598]. Emulator: notices 1500000186, 1500000060 and 1509000082 and Summon Details for 60 show the fixed prices.

## Calendar off without the dialog — 2026-11-06

- Android emulator, 1.9.0 plus [0ae30da]. Before: after a jump to week 112 (December 2028) and Calendar off, the game's day markers stayed on the 2028 day; signing in showed no login bonus, Mama's News or FREE badges until the markers were cleared by hand.
- Tried first: clearing them inside the running game. Signing in again in the same process still showed no Mama's News; the next start did. So the game is closed instead.
- After: Calendar off from the page's form: no dialog, the game process ended, client-days.reset written. Applied All content, Deploy: "the clock went back: cleared the game's day markers" before the game started, and Mama's News at 2026-11-06.
- Android tool tests pass (test_calendar_view, test_tools_live). The iOS launcher compiles (clang -fsyntax-only); not run on a device.

## Shards on every summon — 2026-11-06

- Both masters (Global 20240404193219, Japan 20240405123139). Premium summons without a shard were checked against their real notice (Global, 1,167 notices) and the summon-screen art, read with text recognition (EN 166 images, JA 130).
- Notices or art name a shard on 17 summons that gave none: 506, 507, 9505061/62/71/72, 10107, 10108, 554, 581, 523001, 563001, 900003, 581001, 582001, 586001, 587001. After the fix exactly these change: 17 on Global, 16 on Japan (900003 stays without one there: Japan's Lacrima Soldier exchange closed in 2021). Premium summons with a shard: 423 of 533 (Global), 404 of 514 (Japan). Healer & Support exchange (shop 8170): its offers rebuild 506's and 507's notice lineups exactly.
- Calendar on (both masters rebuilt by android_calendar.build_master for a loop starting 2026-11-04): all 17 give their shard (Japan 16), each exchange open for the whole moved run; against the code before the audit, only those summons' shards changed. 183 and 184 start three days before their exchange opens, in the game's own dates too. `go test ./...` passes with either master.
- Android emulator, Global, calendar off, All content: 506 showed no Held/Exchange bar and a draw gave no medal, because the preset had closed shop 8170 and 134 other medal exchanges. After the fix [d0641d4] all 135 were open; 507's daily draw gave Healer/Support medals 0 → 10 and Exchange opened its offers.
- Emulator, calendar on, moved to week 112: 581001 listed for 12/22-12/29/2028 with Held 95 / Exchange; step 1 gave 10 shards and Exchange opened its offers (open 12/15/2028-01/07/2029). The rerun 9505071 showed Held 10 / Exchange.

## Mods on the Android emulator — 2026-11-06

- 1.9.0 on the Android 16 emulator, the save from 2026-11-03. Mods page: Comfort set every mod and ×10 in mods.json, Original removed the file, single options saved; no restart or title request.
- Seen working: Free stamina (Daily Quest: Easy logged "cost=5 free (mod)", stamina stayed 124); Rewards ×10 (gold 1,400 against 140, drops ×10, mission and first-clear rewards unchanged); Stamina items as gold (20 Small Stamina Recovery gave 2,400 gold, two Medium from the gift box 480); Tickets as gems (a Premium Summon Ticket gave 3,000 free gems); Shop restocks ("Remaining: 20" stayed 20 after buying 20); No duplicate ★4 (swaps logged on banners 186, 123 and 444; a costume pool fully owned, banner 439, was kept); Medals as gems (banner 439 at 95 medals: 100 traded, 5 left, 1,000 paid gems and 100 Mama Points in the gift box).
- Not seen: Lost Items as gems (no Lost Item came up on the field; Go tests only).
- Found, not changed: banners 444 and 474 show "medals included" but the server's catalog has no medal for them, so they give none; banner 186 ("Paid Gems Only") took free gems.

## Back to the title screen at once — 2026-11-06

- Android 16 emulator, the APK built at 9fea028: an item grant in Pod Programs beside the game wrote saves/title.now; after Close and Deploy, with no touch in the game, it showed "Process failed. Returning to title screen." at once and the marker was gone. Tap to Start signed in, gold up by 1, and no call failed in between. iPad: the same, as checked by the player.
- interceptor tests: the marker is written with a request, removed by the redirect and by signing in, a removed marker lets the next call through, a marker that could not be written still redirects, and a stale one is removed when Lunar Tear starts.
- Not checked: a change while a battle runs (the dialog should wait for the battle to end).

## Review fixes on Android — 2026-11-06

- Android 16 emulator (bunker_api36), the APK built at 1c8737f, signed with the public build key over the installed app, 60 fps: the log showed "Badge pacing: ready" and "Bunker button: ready". The Bunker button sat in both headers (field and Quests) and opened the menu. Subquests showed every campaign badge's "Left: 999d", also straight after scrolling rows out of view and back.
- Pod Programs beside the game: choosing the player already in use restarted Lunar Tear and asked for no title screen [ea82989]. Two item grants in a row: both restarts passed the launcher's health check [1c8737f], the game stayed open, its next call showed "Process failed. Returning to title screen.", and Tap to Start signed in with gold up by 2.
- Not run on a device: a backup that fails with a restart that fails too (Android closes the game; Java compiled), the desktop master data reload, gifts that arrive as something else at a full stack (Go tests), and the once-a-second mods.json check (Go tests).

## Bunker menu in landscape — 2026-11-06

- Android 16 emulator on its side (about 914×411 dp): two columns (System left; Play and Programs right), nothing below the screen; the Pod Programs and Archive rows opened them. Portrait as before.
- iOS: the two-column launcher compiled on a macOS runner (`ios-branch.yml`, Xcode, `-Wall`), and an unsigned IPA was packaged from it and the game's decrypted 3.7.1 IPA.
- iPad, installed with iloader: two columns on its side as on Android. Turned upright the menu stayed on its side, and opening ⋮ turned it upright inside part of the screen with the rest black. The menu, Pod Programs and the Archive now allow only landscape [219bfbf]; that build is packaged but not yet installed.
- iPad Pro 11-inch (M4), iPadOS 26.6.2, windowed apps, held upright, driven with WebDriverAgent [a00d7af]: the menu filled the screen upright with one column; a three-finger double tap during play opened it over the game; Deploy returned the game to its landscape window, and it took taps.
- Not checked: a tablet on its side (two columns with the longer top bar and the footer); the update panel shown in landscape; on the iPad, turning the device with the menu open (the driver's rotate did not turn the screen), Pod Programs and the Archive.

## Bunker button frame cost — 2026-11-06

- iPad Pro 11-inch (M4), 120 fps, 1080 with MetalFX, scrolling Subquests, Time Profiler: the button's counter search took about 30% of the main thread (about 1.3 ms a search). With a state per header [0c72350] about 3%; searching under the heads-up display [88c928f] 0.2 ms a search; with campaign badges updated once a second [a90b04a] the main thread was busy 39% of the time, against 63% before and 95% on the first build.
- Still 80 fps on Subquests (GPU about 7–9 ms a frame). With the iPad cool, the field showed 109 fps at 4.2 ms of GPU a frame and 80 fps at 9.4 ms while opening Quests: the GPU is the limit there now.
- Final build [5327e59], idle and heat pacing on: six camera drags showed no hangs; scrolling Subquests was smooth; held upright, the Bunker menu turned upright and the game stayed on its side. Half-second freezes on every drag came with 1.8.4 too and with MetalFX, pacing and the Metal HUD all off; restarting the iPad ended them.
- Tests: `android/tools/test_bunker_button.py` (13 passed); `test_display.py` badge and frame pacing tests passed (the Settings tests need fastapi, missing on this Mac). Not run on Android.

## Spendable event medals — 2026-11-06

- Master data (2024-04-04): event chapter 508 (Coffin of Repose) links shop 6005, priced in medal 22, but its quests drop 53 and 54; chapter 513 (Rhythm's Citadel) links shop 6010, priced in 29, and drops 63, 64 and 65. Only shop 6030 takes 63–65 and no chapter links to it; no shop takes 53 or 54.
- Go tests: `questflow` (53/54 drops become 22, 63–65 become 29, counts kept, other possession types untouched); full `go test ./...` passed. The migration on a copy of the table: 22 ×10, 53 ×5, 54 ×2, 63 ×1, 64 ×1 became 22 ×17 and 29 ×2.
- Android 16 emulator, the save from 2026-11-03 with 53 ×5, 54 ×2 and 63 ×3 added: after installing the build and starting the game, the save held 22 ×7 and 29 ×3 and none of the variants.
- Not checked in game: a drop from either event (neither was scheduled).
- Not changed: cage ornament visits and big hunt knocked-out costumes (the client has no table for either, so storing them would show nothing). Story replay: the server already writes `IUserMainQuestReplayFlowStatus`, the only replay state the client reads.

## Pod Programs in landscape — 2026-11-06

- Android 16 emulator on its side (CSS height about 390 px): one short top bar, the tabs in a column on the left, the program list filling the rest. In portrait the screen rebuilt as before. The same pages in a browser at 844×390 and 375×812, light and dark.
- Not checked: iPhone (the bar follows the compact height size class) and iPad, built but not run.

## Mods — 2026-11-05

- Go tests: `internal/mods` (no file means no mods, the file is read again when it changes, an invalid file turns every mod off), `questflow` (the multiplier scales consumables, materials and free gems but not memoirs, costumes or important items, nor Dark Memory quests; the player level never falls back), `service` (unlimited stock only for daily, weekly and monthly restocks; Lost Item gems only for Lost Items), `gacha` (owned ★4 swapped for missing ones only in premium summons; medals traded in whole hundreds), `runtime` (stamina items to gold and tickets to gems only with their mods). Python: the Mods page and mods.json (8 tests).
- Android 16 emulator, the save from 2026-11-03, the game running beside Pod Programs: the Comfort preset saved with no prompt and no restart. Anniversary Eve Pack D (50 stamina items, 30 skip tickets, 980 paid gems) gave 6,000 gold instead of the stamina items; Remaining went from 3 to 2. Skipping Story Quest 1-3 cost no stamina, paid 1,000 gold (100 ×10) and showed its two drops as 10 each. A 10-summon of Mama's Exciting Festival ran with every mod on.
- That skip also showed the save's level 100 falling to 1 (the save had been edited to level 100 with 0 exp). With this build the same skip showed Player Lv. 100 ▶ 100.
- Not checked in the game: restocking shop items, tickets arriving as gems, Lost Items, a duplicate ★4 swap and the medal trade (the summon used has no medals). Unit tests cover them.

## Changes beside the running game — 2026-11-05

- The 3.7.1 client's error handling, read from `libil2cpp.so`: for the response trailer `x-apb-screen-transition-type: 3` the game calls `HandleNet.ShowMoveTitleError`; the dialog's text comes from `x-apb-message-text-id`, and without it the game hides its menus and waits forever. Codes 100000-100002, 102002 and 103000 open other dialogs, and 290041/290043/290044 are ignored. The server sends code 104000 with text 900000.
- Android 16 emulator, Google APIs image, a save from 2026-11-03: with the game open, the Item Editor granted 1,000 paid gems with no prompt to close the game; Lunar Tear stopped and started and the game process kept its PID. The game's next call showed "Refresh / Process failed. Returning to title screen."; Tap to Start signed in with a full GetUserData and the gems showed 1,098,000 (from 1,097,000). With master data reloaded on the running server, the game cached a new copy after the title screen.
- Go tests: `internal/bunkercache`, `internal/interceptor` (one call fails with the three trailers; battle results pass and keep it pending; signing in ends it), and the server's existing tests with the patched master data. Python: `android/tools/test_tools_live.py` (11 tests).
- Not checked: iPhone/iPad (the launcher's pause and resume are built but not run), the content patcher's Apply and the calendar on the device, and a change made while a battle is in progress.

## Arena season dates in the game — 2026-11-04

- `arena_season.c` (Android and iOS) gives the turn seasons the dates of their four-week turns, so the Arena's Period line no longer shows 2099. A host build of the same code against the server's `Season` at 20,468 times from 2021 to 2029 picked the same season every time with Bunker's patched Global and Japanese master data, and changed nothing with the original master data, a calendar loop's data and the original-dates view.
- Android emulator, global 3.7.1 APK with this change, Everything open: log "9 season dates set to their four-week turns; season 202037 in force"; the Arena showed Season 036, Period 10/26 13:30 to 11/23 13:30 (India time), the turn holding 4 November. With the Original calendar at 7× speed moved to week 9: log "the game's own dates (no turns)"; Season 002, Period 01/04 13:30 to 02/01 13:29.
- Season end in the game (emulator, 1,113 points in 202037, clock moved to Tuesday 24 November): no reward at login, because the game's check needs a finished weekly result, which the server records at the first Arena visit after the turn. The Arena then showed Season 037 (202038), and on the way back to Home the game claimed the Season 036 report (rank 3919, three season rewards) and the week's report, paid once.
- Two season ends before a claim now pay both rewards (`TestTwoSeasonEndsBeforeAClaimKeepBothRewards`, patched Global and Japanese master data; it fails without the change).
- iPad Pro 11-inch (M4), iPadOS 26.6.2, a build of f422c7e (Original calendar with original dates, loop 1): the Arena showed Season 001 with season 202001's own dates (Period 09/01 07:30 to 08/31 07:29); nothing was changed, as with the calendar on Android.
- iPhone 15 Pro, the same build, Everything open, a level-14 test player: Season 036 with the Period 10-26 13:30 to 11-23 13:30, as on Android.

## Arena season turns — 2026-11-04

- With Bunker's patched master data, 38 seasons are open at once (all end in 2099). Nine of them share reward tables (202029-202032, 202034-202038) and now take four-week turns from 202038's first Monday, changing at the weekly reset. With the original master data the one open season is used as before.
- `internal/pvp` unit tests: turns change only on a Monday reset, in order, every four weeks, and wrap around; seasons with other reward tables, invalid seasons and seasons not yet started are never chosen. With the patched master data and the emulator's save: 6,000 points in season 202037 gave final rank 2911 at the end of its turn, a pending season reward (three items), and season 202038 started from 0 points. The other Arena tests pass with both master data.
- An Android 9 emulator, global 1.7.0 APK with this server: the first Arena visit moved the test player from 202038 (47 points) to 202037 with 0 points and rank 4931, and kept 202038's final rank for its reward. No reward screen appeared then: the client asks for Arena rewards only when the latest weekly result is for a finished week, so the season reward is paid with the weekly claim.
- With the emulator clock moved to Tuesday 10 November, the game called `ReceivePvpReward` at login, which paid 4 items, and showed three reports: Season 037 (202038) at rank 4689 with its three season rewards, the closing week at weekly rank 4600 with its rank reward, and its 95 points. The first start on the moved clock reopened straight into the Arena and skipped the login pop-ups, so the claim came at the next login.
- Original calendar at 7×, with the original Japanese master data (`TestCalendarSpeedPaysSeasonEnd`): the season end is recorded and paid once, and the next season follows. Not run in the game.

## Arena against computer players — 2026-10-08

- Added: the nine PvP calls, the defense deck, weekly rewards and the three Arena tables, with a ladder of 5,000 computer opponents per season. Battle points (100, 1 back every 180 s, 10 a battle, 5 a refresh), grades and rewards come from the game's tables.
- `internal/pvp` tests with the patched master data and the emulator's save: the ladder is the same each start and ranks the player; battle points are spent and come back on time; opponent decks stay within the game's level limits; wins and losses move points and rank; 12 hours away gives 8 defense battles; a new week records last week's result and its rewards are due once. `mobile/pvp_test.go` runs every Arena call over gRPC on the on-device server.
- Emulator, on a copy of the save with quest 61 marked cleared: the Arena opened (season 037, rank 4934), listed three computer players, and a battle was played and won (rank 4934 → 4574, 0 → 100 points); History showed it.
- Two client problems found and worked around: the opponent screen hangs without an Arena deck (the first visit copies quest deck 1 to Arena deck 1), and battle loading stops on a null weapon awaken ability (the server now always sends it).

## Missions, rewards and summon rates — 2026-10-07

- Against the 3.7.1 client: the same 40 services and 174 calls, 28 of which had no handler. Added: missions, the mission pass, the daily quest set reward, multi-skip, costume level bonus confirmation, story choices, labyrinth season rewards, unread pop-ups, Portal Cage drops and the friend actions (which succeed offline, with no friends). Arena (since added) and the Apple account calls remain unhandled.
- Mission rules: of the 6,436 missions, 5,635 get a rule from their English names (`scripts/gen_mission_rules.py`). Most of the rest are Arena missions, named Mythic Slab boards and subjugation bosses, and missions with conditions the names only hint at.
- Tests on the emulator's save with the patched master data: `internal/missions` (53 missions backfilled, all 56 cleared missions paid, state survives a reload, daily reset) and `mobile/missions_test.go` over gRPC (the new calls answer; the game's Rates page shows the rates saved in Pod Programs). `internal/gacha`: 20,000 draws land within 1 point of the set ★4 rate and featured share, and the 10-draw guarantee follows the setting.
- Emulator (Android 16): the APK started and logged in without errors, and Pod Programs > Summon rates saved a preset to `saves/gacha_rates.json`. The in-game Missions menu was not reached: the emulator's save is at the start of the story.

## Display settings and Game Mode — 2026-10-06

- Galaxy Fold (Android 16, 120 Hz): at 60 fps characters walked at 7.4 m/s instead of 3.7. With the physics step set to the frame time, walking measured 3.7-3.8 m/s at both 60 and 30 fps, and battles kept their speed. The game ran at a steady 120 fps at 1080p; at the screen's own 2448x1848 the GPU limits it to about 52.
- iPad Pro (M4): the same change (LunarDisplay.m) gave 116-120 frames/s at Screen maximum and 1080p; walking and battles were normal.
- Web builder (live site after the merge): the Android APK built in Chrome carries libbunkerdisplay.so, the Display page and appCategory="game"; installed, it imported the game files, played, and switched frame rate and resolution from Pod Programs.
- Summon crash (2026-10-07): above 30 fps the summon reveal crashed on the Fold, the iPad and the emulator. Bisected on the emulator to the fractional battle step. Battles now get one whole step every 1/30 s; three 10x summons at Screen maximum no longer crash.

## The Archive — 2026-10-05

- Real Android dump: revision 0 holds 6,633 English text bundles, 270 MP4 movies, ASTC textures, Vorbis-in-FSB5 audio (24k English voice lines, 524 music tracks) and Unity 2019.4 meshes and animations. `android/tools/test_archive.py` (10 tests) passes, including a full index build: 0 of 6,633 bundles failed, 4,666 scenes and 23,638 story lines in about 4 seconds on a PC. All 144,911 text entries render with balanced italics.
- Android 16 emulator (x86_64 with ARM translation), APK built with `scripts/build.py` in WSL. With a reduced dump the Archive built its index on the device, listed Season 1, paged scenes, searched lines, played a movie and followed dark mode. With a 64 GB data partition the real 15 GB `.7z` imported 20.91 GB in about 20 minutes; the index rebuilt in under 30 seconds, all 145 movies were listed, and Deploy reached the game's title screen.
- Textures (`server/mobile/unityasset`): Go tests compare eight real textures (ASTC 5x5, 6x6 and 8x8) with texture2ddecoder's output, every byte matching. The emulator listed 35 characters and 284 costumes with portraits, costume art and gallery stills, all decoded on the device.
- Audio (`unityasset/audio.go`): Go tests rebuild six real clips as Ogg and match python-fsb5 packet for packet; ffmpeg decodes them without errors. 21,396 of 23,638 story lines have an English voice. On the emulator "Play scene" read a scene line by line, a soundtrack part played with loop and seek, and a character's profile line played (Android reported the app playing 44.1 kHz mono).
- 3D viewer (`model.go`, `animation.go`, three.js r160 bundled): Go tests convert all 323 costumes that have a skeleton (3 variants have no linked materials and show untextured). The emulator first drew the costume white (page policy blocked blob: textures); fixed with connect-src blob:, covered by a test.
- Audit: a crawl of every link from the home page opened 7,951 pages without an error. Every linked file converted without a failure: 7,368 images, 21,921 sounds, 282 models and 22,503 motions. A dozen page and conversion faults were fixed on the way. On the emulator: 2P's Mock Machine rendered whole, a snapshot and a still saved to Downloads as PNGs, and Noelle's Dissenting Weapon (no Avatar) played its motions.
- Speakers and chapters: 5,562 of the 7,909 main-story scene lines are named from the event maps (Go reads the same 6,751 map lines as UnityPy). Narration, title cards, the unnamed girl and event, character and side scenes stay unlabelled. All 112 story groups are named; the Library's 535 summaries are filed by chapter, Record or character (all 45 event keys checked against the scenes they quote).
- Counts: 639 of 640 weapon folders convert (wp003001 has no mesh or art) and all 1,280 weapon art images decode; 180 movies listed (8 as "Other clips"); 312 of 352 music tracks placed (40 never play and are "Other"; track 9999, 8 s of silence, is left out); 396 of 535 summaries show Library art; all 53 companions, 144 Memoirs, 181 of 182 Debris.
- Other models: Mama and the cast, story characters and enemies: 10, 248 and 230 models (mt042001 has no skeleton and is left out). All 542 cast, enemy and companion models convert textured except two enemy eyes and the Cursed Gods' grey placeholder material. Left as they are: 9 enemy looks numbered, family mt043 unnamed, 36 story families under Unnamed, pc figures in grey (their textures are greyscale in the game files), props (oa) left out, character voice lines with numbered labels (no subtitles in the dump).
- Web builder (Edge-based pane on Windows, local test server): the Android APK built in the browser in under a minute. Against the command-line build, the launcher's native libraries, all 20 Chaquopy assets and the launcher dex are byte-identical, and the patched master data decodes to the same 607 tables. Re-signed with the local key, it updated the emulator in place, reached the title screen, and its Archive showed a textured cast model and the Memoirs.
- Not checked on iOS or a physical phone (stated for Music).

## Signed web APKs and the download fix — 2026-10-04

- `android/tools/test_apk_sign.py` passed: an APK signed by `apk_sign.py` (APK Signature Scheme v2, public key in `web/signing`) verifies with `apksigner`, and an already signed APK can't be signed again.
- Download failure found and fixed: the page's `<main>` and the BUILD button both had `id="build"`, so clicking the download link started another build and Chrome reported a network failure. In Chrome with real clicks on the site assembled as CI does: the build ran once and the link saved `bunker.apk` (304,320,690 bytes), which verifies with `apksigner`.
- Emulator: the downloaded APK could not install over a copy signed with a different key (`INSTALL_FAILED_UPDATE_INCOMPATIBLE`), as documented. After uninstalling, it installed and opened; a separately assembled APK signed with the same public key then installed over it as an update and opened with its server running.

## Web builder redesign and rename to Bunker — 2026-10-04

- The site assembled as CI does (`web/build_site.py`), both builds run in Chrome against the real game files. Android `bunker.apk`: all 5,003 entries match `android/tools/assemble_apk.py` exactly except the patched master data (compression differs; all 607 tables decode identically). iOS `bunker.ipa` carries the current launcher framework, Pod Programs code and templates. Each build ran once even when the button was pressed twice, with no console errors. The command-line build now writes `artifacts/bunker.apk` / `artifacts/bunker.ipa`.

## Bunker and Pod Programs redesign, choosing players — 2026-10-04

- The new look (light or dark by the system or ⋮ → Display) was checked on the Android 17 emulator, the Galaxy Z Fold, the iPad and the iOS simulator smoke test.
- Every Pod Programs action was exercised on the emulator: save backup and restore; content preset, previous master data, export, load an original; grants of gems, an important item, a costume, a weapon and a memoir set; an Upgrade Manager action. Fixed on the way: state file writes are now atomic, unowned karma slots say "locked", karma pickers fit a phone.
- Use this player: `android/tools/test_players.py` (6 tests). On the emulator and iPad the game signed in as the chosen player. New player (needs `patches/lunar-tear-new-player.patch`): on the emulator, iPad and Fold the game asked for a name and started a new player, and switching back restored the original.

## Persistent server log and export — 2026-10-04

- Go tests: the log file keeps lines across restarts, rotates to `server.log.1` at 5 MB, and the export ZIP holds both files and `info.txt`.
- Galaxy Z Fold (Android 17): after an update and a restart, `server.log` in `Android/data/<package>/files/logs/` held both sessions and `adb pull` read it without root. ⋮ → **Export server log** saved a ZIP through the system picker.
- iOS simulator smoke test: the log is saved in `Documents/logs`. It also found that builds without `LunarPortOffset` reset a test offset to 0; fixed. Export on iOS uses the same Go code and is covered by the Go tests; the share sheet itself was not exercised on a device.

## Server checks, port conflicts and port offset — 2026-10-04

- Black screen after the logo, reproduced on an Android 17 emulator by holding port 8080 with another process. Now the server checks itself after starting, the launcher names the busy port and shows "Not running", and a game opened directly goes to the launcher. Same results on the Fold. Go tests cover the check.
- Port offset (`scripts/build.py --port-offset`, and the web builder's experimental option): at first an offset build still failed, because Unity keeps the first install's extracted code data (with its addresses) until the Unity version changes. The game process now deletes that copy after each install or update. Afterwards the web-built and command-line offset builds reached player registration on 38003/38080/33000 with 8080 held, and a default build played normally again, also on the Fold.

## Game reopened without its server — 2026-10-04

- On the Fold, the game reopened from Recent apps after an update waited on a black screen (updating ends the server process). Fix: the game's process checks that the server answers and otherwise hands over to the launcher. On the Fold, after installing and opening the game directly, the server was listening within about 2 seconds and the game reached its title screen without any taps.

## Proxy stall and Android 17 archive import — 2026-10-03

- Report: on a OnePlus 13, loading stayed at 20% for minutes unless the phone was in airplane mode. Reproduced on an Android 17 emulator with Google Play services, the full game files and an HTTP proxy that cannot reach the phone's loopback: loading stopped at 60% with "Failed to connect. Retrying." for over three minutes. Without the proxy the same game loaded in about 20 seconds.
- Fix: loopback addresses bypass the phone's proxy. With the same proxy, the fixed build loaded to player registration in about 12 seconds and no loopback request reached the proxy. Checked for both the command-line build and the web builder's APK.
- Android 17 refused to reopen a picked archive through /proc/self/fd; the import now reads the descriptor Android opened (a Go test covers it). On the Android 17 emulator the real 15 GB .7z imported 20.91 GB in about 11 minutes, with the progress bar following the real progress.

## Archive import and use in place — 2026-10-03

- Go tests: a .7z or .zip of the dump unpacks only revision 0; unsafe paths, other formats and archives without a catalog are refused; cancel works. The real 15 GB Android .7z unpacked on a Mac to 201,073 files that match the prepared folder by name and size (3,002 also by hash).
- iOS Simulator smoke test, all cases passing: .7z and .zip import, moving a folder already inside the app's Documents, refusing a bad one, and use in place (linked, survives relaunch, refuses to start without the folder, a later copy removes only the link).
- iPad Pro 11-inch (M4): the real 14.9 GB iOS .7z unpacked 20.96 GB in about 6½ minutes and the game started. Use in place on a folder in On My iPad: revisions/0 became a link, and after a cold relaunch the game loaded into the 3D world from the linked files.
- Samsung Galaxy Z Fold: use in place on a folder in Download, with All files access, linked the files without copying. Importing the real 15 GB Android .7z afterwards unpacked 20.91 GB in about 15 minutes and left the linked folder's 201,073 files intact. The first builds' progress bar showed 100% too early; fixed.

## iOS — 2026-10-03

- The combined repository still generates the same 291 Android sources byte for byte, and its Android build passed with the same signing key. The iOS build applied all 4 address patches, 11 sign-in framework patches and 13 game-code patches from the pinned lunar-scripts IPA patcher, injected the launcher, and signed for a development team. Go server tests passed.
- iOS Simulator (stand-in app, real launcher and server): setup screen, bundled master data, server start, sign-in page, save creation, restart with the same auth key, folder import, invalid-folder rejection and split-archive import with long paths all passed.
- iPad Pro 11-inch (M4), iPadOS 26.6.2, development-signed IPA: the 20.9 GB iOS assets were copied as 11 archive pieces over USB and unpacked by the app in under two minutes. The embedded server started; the game reached its title screen, registered a new player, downloaded 19 MB from the device itself, and played the opening story.
- Tools: in the iOS Simulator with a copy of the iPad save, all 13 editor actions succeeded with a valid backup each, restore worked, the save passed SQLite's integrity check, and "All content" produced a master file identical to the same patch run on the Mac. On the iPad: granting 50,000 free gems wrote `user_gem.free_gem = 50000`, "All content" applied, and the game reopened on the edited save and patched master data.
- Import progress: the Fold imported the 20.9 GB folder with a progress bar in the app and its notification (estimated 15 minutes at 11:50, finished at about 12:06). Save import (Go tests, iOS Simulator, Fold): an iPad export imported on the Fold loaded as the Fold's player with no new player registered; re-importing the Fold's original export restored it exactly. Bad backups are refused without changing the save.
- Web builder (Chrome on macOS, local test server): the Android APK built in 18 s and matched the command-line build entry for entry; signed with the existing key, it updated the Fold and played offline in airplane mode. The iOS IPA built in 37 s with the same files as the command-line build; installed on the iPad, it kept the game files and save, reached the title screen and opened Tools.
- Raw dump import: on the Fold, a raw-dump layout (revisions/0 plus catalog-only revisions 1-3) copied 20.91 GB, revision 0 only, and the game loaded into a battle. The iOS Simulator check does the same for a folder and a split archive, and refuses a dump that points at another revision.
- Not yet verified on iOS: airplane-mode play, Safari sign-in for an existing account, sustained play and battles, iPhone, and the folder picker with a 20 GB folder.

## Android — 2026-09-20

## Repository build

- All four submodules are fixed to the commits in `upstream.lock.json`. Preparing these pins plus the Android overlays and patches reproduced all 291 generated source files byte-for-byte from the tested integration.
- The complete build passed: protobuf generation, Go tests with real master data, ARM64 native build, Gradle build and Android lint. The combined APK passed signature verification and 16 KB ZIP alignment; its checksum is written to `artifacts/SHA256SUMS` on every build.
- Editor integration checks passed against this repository's generated sources (isolated copies of the private save and master data). Five synthetic asset-copy checks passed, including preservation of existing files, rejection of cross-revision dumps and cleanup after a failed copy.

## Runtime checks on the same integration sources

- These checks ran before the sources were moved into this repository. The newly packaged APK has not had another full emulator playthrough.
- Android 16 ARM64 emulator, airplane mode and no default network: player setup, opening story and touch-controlled movement passed. A cold restart rebuilt the game's download cache from the phone's embedded server and retained the save. All three server listeners belonged to the app and bound only to loopback. SQLite save integrity passed.
- Tools opened in portrait and landscape. Applying the Story preset, granting one free gem and restoring its automatic snapshot passed through the Android UI and native bridge (gem balance 0 → 1 → 0). Host integration checks exercised every editor page and its writes, session checks, inventory overflow rejection without partial writes, oldest retained snapshot restoration and master-data rollback.
- Native Android instrumentation passed master loading, SQLite, server health, stop/restart and backup preparation. A small folder import through Android's document picker passed and opened the game.
- Android 17 with 16 KB kernel pages passed native server checks and game title startup. The original game's libraries use Android's page-size compatibility loader; full gameplay was checked on Android 16 with 4 KB pages.

## Still unverified

- Updated 2026-11-04. Earlier items now covered by later checks: the Galaxy Z Fold (120 fps play, a 20.9 GB folder import through the document picker, use in place and a 15 GB `.7z` import, see 2026-10-03 and 2026-10-06), and importing an exported save ZIP, which passed on the Fold, the iPad and the iOS Simulator.
- Folding and resizing on the Fold, sustained performance, battery use and Samsung background-process management.
- Full campaign and battle coverage.

Private game files, saved games, screenshots and runtime logs remain outside Git.
