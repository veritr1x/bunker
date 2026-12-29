# Bunker launcher, Pod Programs and Archive

## Switching designs

Bunker 2.0 opens the new overview by default, including before sign-in.
Open **Options** (the sliders on a phone) and clear **Use new design** for
the original layout. To switch back, use **⋮ → Use new design** in the
original launcher. An explicit selection survives updates. The setting
applies to the launcher and both web views on this installation. It leaves the player, save, theme, Auto deploy and
calendar untouched.

The overview works before sign-in. With no files installed, the primary
action opens the native game file picker. Once resources are ready, a guest
can reach Deploy, Pod Programs and Archive. Missing player values use
dashes. Game art can illustrate a shortcut without marking anything owned.
Signing in replaces these placeholders with the current player's data.
On Android and iOS the overview stays in place while Lunar Tear starts or
stops, a program opens or closes, files are imported and the game must
restart. An import shows its progress and **Cancel** in the banner at the
top, errors appear as a notice, and Deploy changes to **Close game** when a
restart is needed. On a computer's server the overview shows no local
player and keeps the programs available. The original layout appears only
when it is chosen, or when the overview cannot load. Auto deploy can
skip the launcher. On desktop use `-launcher` on Windows or
`./Play.sh --launcher` on Linux to bring it up explicitly.

In portrait, scroll down past the player, Deploy, Pod Programs and Archive to reach the rest.
In landscape and on desktop, these actions stay together on the left.
Use **System** for game files, Lunar Tear, backups, Archive and the motion
control. Reduced motion and hidden views pause animation. **Options** keeps
the host's import, export, connection and other commands.

Use **Esc** to dismiss the current menu, dialog or artwork, then step back
through a program or the Archive. At the in-game overview, **Esc** resumes
play. On the startup screen it leaves the launcher open. Full artwork has
its own Close button. Use the zoom controls, pinch or scroll to zoom and
drag to pan. The 100% button fits the whole image again.

## Reading stories in the game

Under **Pod Programs → Mods → World**, enable **Unlock All Stories**, save
and restart. Once the game's **Library** is available, you can reread main,
character, event and extra stories there without clearing quests. This includes
Hidden Stories. The setting does not grant rewards or change mission progress.
To restore the normal locks, turn it off and restart. **Unlock Hidden Stories**
still works independently.

## What opens where

- The portrait opens Players. The balances open Items. Story Jump, Content,
  Missions, Deck Builder, Costumes and Weapons go straight to their programs.
- The searchable program list groups all 18 programs under System, Progress
  and Inventory. The grid icon opens the program list from an editor.
  The editors still use the same forms and game-state checks.
- **Texture packs** accepts a link or a ZIP. New packs start disabled. Use
  the arrows to set priority. The lower enabled pack wins if two replace
  the same file. A warning identifies changes that return a running game
  to the title screen. The list shows compatibility, size and import progress.
- **Display** uses the settings the selected player supports. In the new
  Windows view, move the Quality slider right for higher render resolution.
  The stops run from Ultra Performance to Native AA. Fine-tune sharpening
  in 1% steps. Supersampling appears at the bottom of Screen where available.
  It is off by default and can reduce performance. Windows and Linux
  offer 1.5× and 2× on the GPU. Software rendering disables supersampling.
  On Windows an active upscaler takes priority. Android and iOS store
  the higher scale as the resolution, which takes priority over upscaling.
  Fresh settings on all platforms keep the selected frame rate while
  idle or hot. Where offered, **When idle** and **When hot** let you
  reduce the rate. Saved choices stay in effect. The operating system
  can still limit performance.
  **Frame rate overlay** shows the frame rate, frame time, the slowest 1%
  and a 10-second graph in a corner of the game, with the resolution, the
  upscaler that is running and the cap under them. Phones apply a change the
  next time the game opens; the desktop players apply it at once.
- **Content** starts with Everything open, Custom banners and Follow the
  calendar. Inspect a banner by selecting the artwork. Use the checkbox
  to change availability. All, Open and Closed only filter the list.
  Record, Summons, Bonus and Variation show the original opening date
  when known. Repeated titles show a run number in regional release order,
  even when a Record changes chapters. Quests or summons that opened
  together use their quest IDs or group names to tell them apart.
  **Everything open** opens the latest run of each title in your region.
  In **Custom banners**, check any older run to play it alongside the
  latest one, or uncheck the latest to play just the older run.
  **Open shown** leaves earlier runs and JP-only options off unless you
  selected them individually.
  Review the changes before applying them. Importing a save keeps the
  receiving device's calendar, speed and custom choices.
  Start calendar activates the schedule. An active
  calendar keeps the timeline and controls to advance, adjust or stop it.
  On a fresh installation the server catalogues additional summons on the
  first Deploy. Reopen Content for the complete region-specific choices.
- **Deck Builder** covers Attack, Defense and Subjugation. Choose owned or
  maxed equipment and adjust filters. Cards show positions, costumes,
  strategy, force and the estimated result. Pin a team and compare another
  team against it.
- **Costumes** reads all collection bonus groups from the installed master.
  Select a series in **All groups** and combine it with a character,
  ownership, rarity or search filter to narrow the catalogue.
  The book button opens a matching Archive entry where one exists.
- **Archive** groups Story, Characters, Records, Movies, Gallery, Music and
  Schedule. Use All groups, section tabs and filters to navigate. Counts
  come from the installed index and local summon list. A first visit to a
  deep link waits for indexing and returns to the original path and query.
- The Global and Japanese releases use their own master data. Installed
  English, Japanese and Korean text and art folders are resolved separately
  from the Bunker interface language. Original portraits and banners are
  used where available. An absent thumbnail leaves its text accessible.

## Using the same page on another host

Edit [the overview sources](../overlays/server/mobile/overview/) and run
`uv run --locked python scripts/prepare.py` as part of the usual build. Generated copies
under `server/` and the generated `web/` files in the Python tree can be
replaced by the build. Change Pod templates and styles in `overlays/python/web/`.
Archive views and `bunker_ui.py` live in `app/`.
Both desktop hosts and iOS also package that tree.
The launcher HTML, CSS and JavaScript are embedded in the Go module. No separate
frontend build or hosted web service is needed.

1. Store a local boolean that defaults to true. Offer it in the original
   options menu and reopen that menu on the overview's `options` action.
   When it is disabled, discard pending loads, remove the overview and skip
   rendering. For both Pod Programs and Archive, phone WebViews set `lunar_design` to
   `new` or `classic` before navigation. Desktop can instead supply
   `app.state.new_design`, a function reading the current boolean
   (`newDesign` in re[in]comp’s `data/launcher.json`).
2. When it is enabled, call `mobile.LauncherHome(data, assets, tools)` off the UI thread for a local
   installation, including the initial empty state. Supply the directory containing `game.db`,
   the server root containing `assets/`, and the Pod Programs data directory.
   Pass an empty data folder while playing on another computer: the page then
   shows no local player. Do not wait for the server first; the page can be
   read while it starts. Keep the native controls if the returned string is empty.
3. Load the returned HTML in an isolated view. On phones the shared bridge
   exports `LunarLauncherHome`. On desktop the Archive helper has a
   `launcher-home` command and the host uses a sandboxed frame.
4. Send the current availability, translated status lines, appearance and
   motion preference to `window.bunkerStatus`. A desktop frame posts
   `bunker-home` with the `ready` action and receives `bunker-status` from
   its parent. Show the page once `window.bunkerDrawn` is true, which means its
   pictures, font and first status are on screen. Update status without
   reloading the document or moving keyboard focus.
   Set `busy` during a step: the page dims and shows `notice` only if it takes
   longer than about a second, so block taps yourself. `play` replaces the label on Deploy, `remote` names the computer played on, and `update` holds
   the banner for an update or an import.
5. Dispatch only known actions. Phones intercept `bunker-home://tap/<action>`
   in the main frame. Desktop verifies the sender is the active frame.
   The host checks the corresponding native control before opening a page
   or issuing a command. Hardware Back can call `window.bunkerBack()` to
   dismiss System first.

The renderer reads the active device session in a short read-only SQLite
transaction. It releases the server lifecycle lock before decoding artwork.
It reads the installed master independently of the running server and
uses the player's game bundles for images and titles. No editor cache is
required. A missing texture or table leaves the associated shortcut usable.

The rendered HTML contains player information and game artwork. Keep it
local. Share the source changes without saves, game files or rendered pages.


## Verification

Prepare the checkout, generate the server protobuf files and sync the uv
environment (`uv sync --locked`). From the project root run

```sh
(cd server && go test ./mobile/overview ./internal/masterdata/memorydb ./mobile/unityasset ./internal/bunkertext ./mobile)
uv run python -m pytest android/tests/test_visual_bunker.py
uv run python -m pytest android/tests/test_archive_launcher.py
uv run python -m pytest android/tests/test_content_choices.py
```

For a device check, use a disposable profile. Start with Auto deploy off.

1. Start with no design preference before importing assets. Confirm that the file picker
   opens, then cancel and return. Check the guest state with resources.
2. Open System, use both help buttons and dismiss it. Check the theme,
   motion, Options and the platform back or close action.
3. Check a signed-in player's balances, party and collection counts against
   the editors. Open a record from a collection and return to the editor.
4. Change Custom banners without applying, rotate both ways, preview the
   calendar and switch back. Check that the pending picks remain. Use a
   Schedule shortcut before the Archive has built its index.
5. Repeat with a live game. Confirm the status notice stays above the
   editor and that the host still explains any required restart.
6. Disable the switch and restart. Check the original launcher and both
   sets of original tabs. Check remote mode without local player details.
