# Changelog

What changed in Bunker, newest first. Each day lists its changes by area.
Commit ids are in brackets. A release's notes are the dated sections
under its heading, down to the previous release.

## 2.20.0 (2027-01-02)

### Story controls

- Hear a line again from the story's **LOG**. Lines with voice acting have a speaker beside them. Tap one to play its voice, and tap it again to stop. The story stays paused, and its own voice goes on from where it was when you close the log. Lines logged before this update have no speaker.
- **LOG** stays beside AUTO on the first stairs of the story. It used to drop far below, under a message box that was not there.

### Story characters

- Characters you put in someone else's place can climb ladders and jump down. Kainé in Yurie's place used to stop at the library's ladder, and the story never went on ([issue 64](https://github.com/veritr1x/reincomp/issues/64)). The game may ask for a small download the first time.
- They are also no wider than the character they replace, so they no longer get stuck beside a wall after a jump.

### Real-time battles

- Choose the camera for your battles. **Cinematic**, the new default, follows from behind your fighter with a wider view. **Tactical** is the high view from earlier versions. **Original** stays low and close, like the turn-based battles. Tap **MODS** and then **Camera Style**, or press **D-pad down** or **C**. Your choice is kept ([re[in]comp issue 65](https://github.com/veritr1x/reincomp/issues/65)).
- The list of controls at the top no longer runs under the **MODS** button.

### Controllers

- **A** ticks the checkbox you chose with the D-pad, once per press. In some dialogs it pressed OK or ticked the box twice, so nothing changed ([re[in]comp issue 66](https://github.com/veritr1x/reincomp/issues/66)).
- The D-pad responds sooner on screens with many buttons, and left and right leave a list that only runs up and down.
- In the in-battle **MODS** dialog, **A** keeps switching the row you chose, and **B** or your phone's Back only closes the dialog. A second **A** used to close it, and Back also opened the battle's menu.
- On Windows and Linux, give actions to the mouse buttons and the wheel. **Pod Programs › Controller** has a new **Mouse** column on every tab, and each tab has its own choices.
- On Windows and Linux, the mouse cursor is hidden while you use the controller, in the game and in Bunker. Move the mouse or click to bring it back ([issue 47](https://github.com/veritr1x/bunker/issues/47)).

### Mission passes

- Earn a finished mission pass again. In **Pod Programs › Mission Editor**, open **Pass · Daily** or **Pass · Special** and choose **Reset pass**. The points, claimed levels and missions of the open pass start over. Claim anything waiting first, because unclaimed rewards are lost. Bunker backs up your save, and a premium pass you bought stays.

### Web builder

- Windows builds show how much of the game runtime has downloaded.
- You can build the Windows runtime on your own PC instead of downloading it. Choose **Compile locally on first launch** under **Windows runtime**, and keep the EXE and PAK in the same folder. The first start then compiles the game, which can take hours on a slower PC. If it is interrupted, open the EXE again to continue.

Use [re[in]comp 1.19.0](https://github.com/veritr1x/reincomp/releases/tag/v1.19.0) or the [five-platform web builder](https://veritr1x.github.io/bunker/). On Switch, the player offers this version when it starts.

## 2.19.0 (2027-01-01)

### Brazilian Portuguese

- Choose **Português (Brasil)** in **Pod Programs › Language** for Bunker, the Archive and in-game text. Thanks to **HunterBr2099** for the translation. Keep Global set to English and return to the title screen if prompted. Lines without a translation keep their original text.

### Story controls

- Tap **LOG** beside SKIP or AUTO to reread up to 120 recent lines, including who said them. The story pauses while you read. The log survives a restart.
- In **Pod Programs › Mods › Interface**, you can show a pause button or hide LOG. On Windows and Linux, press **P** to pause or resume. Battles and movies keep playing.

### Switch

- Global and JP builds now include Notices and their artwork. After this update the player can check for and install new releases on the console. Choose when to check in **Options**.

Use [re[in]comp 1.18.0](https://github.com/veritr1x/reincomp/releases/tag/v1.18.0) or the [five-platform web builder](https://veritr1x.github.io/bunker/). On Switch, back up your folder and replace the NRO manually this time. Keep your saves and `revision/0` in place.

## 2.18.0 (2027-01-01)

### Battle Mods and Eco Mode

- Open **Pod Programs › Mods › Battle** to set **No Death**, **One Hit** and **Zero Cooldown** for your next battle. Turn off **Enable Battle Mods** to hide the **MODS** button and pause all three effects without losing your choices. The button starts on and the effects start off.
- Tap **MODS** during a fight to pause and change the settings immediately. Remember to turn off **No Death** for battles you need to lose.
- In Eco Mode, the battle controls adjust to the space available. The Auto Round label and lap count stay together on one line.

### Purchases and inventory

- If a reply arrives late and the game quickly retries the same request, Bunker can now return the original rewards and inventory changes. This prevents a duplicate purchase or a second change to your items when the first request already succeeded.

Use the matching [re[in]comp 1.17.0 player](https://github.com/veritr1x/reincomp/releases/tag/v1.17.0) or [rebuild from your own files](https://veritr1x.github.io/bunker/). On Switch, back up your folder and replace only the NRO. Keep your saves and `revision/0` in place.

## 2.17.3 (2026-12-30)

### Memoirs in Global and JP

- **List/Sell** clears sold memoirs and updates Held and gold even if the game has to retry a sale. You can select the next batch without restarting. A retry pays for each memoir only once.
- Large inventories take less time and memory to update. Sales, enhancements and new drops skip unchanged memoirs and substats when preparing the reply to the game.
- Quest drops and first-clear rewards now respect the memoir storage limit. Auto-sale runs first. Any remaining memoirs that do not fit go to the **Gift Box**. Free a slot before claiming them.
- If your save already has more than 999 memoirs, you keep them and their existing stats. You can sell the excess at your own pace. New overflow gifts follow the usual expiry dates.

Use the matching [re[in]comp 1.16.3 player](https://github.com/veritr1x/reincomp/releases/tag/v1.16.3) or [rebuild from your own files](https://veritr1x.github.io/bunker/). On Switch, back up your folder and replace only the NRO. Keep your saves and `revision/0` in place.

## 2.17.2 (2026-12-30)

### Summons in Global and JP

- **Pod Programs → Content** now shows character and weapon pools separately. Open a step-up banner to see which costumes or weapons are guaranteed on each step. The Archive lists the steps where a costume can appear.
- A costume released on the same day as a different banner no longer joins that banner just because the dates match. Reruns that reuse the same artwork keep their own lineups. Limited costumes stay out of the regular pool unless the banner explicitly includes them.
- The Countdown Summons are back in both editions, including the seven weekly lineups and the combined lineup.

### Story animations

- When you restore **Original** in Pod Programs, the game can still load the story animations it was using on the way back to the title screen. This also works with texture packs enabled and when you change the setting again before signing in.

Use the matching [re[in]comp 1.16.2 player](https://github.com/veritr1x/reincomp/releases/tag/v1.16.2) or [rebuild from your own files](https://veritr1x.github.io/bunker/). On Switch, back up your folder and replace only the NRO. Keep your saves and `revision/0` in place.

## 2.17.1 (2026-12-29)

### Story recovery

- Closing the game on a main-story victory screen no longer sends you back into a battle you already won. If your save is stuck in that loop, sign in again after updating to continue from the next field.

### Mama’s News

- Mama’s News now finishes the first anniversary countdown on Global. The announcement ends after its third caption, so you can continue to the login bonus. JP keeps all four pages.
- If a picture or movie is missing in Global or JP, the game can show a still image with the original caption. If no usable image is available, Bunker leaves the announcement out until its files are restored and keeps it marked as unread.

### Summons

- Daily Summons now count toward Daily Summons missions, including draws from the Premium tab. Gem roulette spins no longer count.
- Chapter and Dark Memory Summons limit each batch to the prizes left in the box. With 56 prizes left and enough tickets, for example, you can draw 50 and then take the last six together. **Summon Again** is disabled when the previous draw would exceed the remaining stock.
- Featured Items and the full prize list now agree after the monthly refill. Event summon details show the current level and its remaining prizes first.

Use the matching [re[in]comp 1.16.1 player](https://github.com/veritr1x/reincomp/releases/tag/v1.16.1) or [rebuild your game](https://veritr1x.github.io/bunker/) for the new draw buttons. On Switch, replace just the NRO and keep your saves and `revision/0` in place.

## 2.17.0 (2026-12-29)

### Choose campaigns and event runs

- In **Pod Programs → Content → Campaigns**, set half stamina, quest drops and enhancement bonuses. Preview the effects before you apply them. **Original calendar** follows the historical schedule.
- Start seven days of **Welcome Back** bonuses for the selected player. Five login stamps award 1,000 free gems in total. Restarting the campaign keeps your stamp progress.
- Enable **Mama’s Dream Summons Ticket** to earn a ticket on eligible daily Karma Stone quests. Spend it on the **2.5 Year Anniversary** box.
- Fresh builds and **Everything open** now use the latest run of each title in your edition. To play earlier runs, pick them in **Custom banners**. Content and the Archive show regional opening dates where known.
- Gift groups tickets by event run. Both **Mama’s Choice** summons are back. Choose **Happy Home** or **The Sun and the Moon** and check Details before spending a ticket. The lineups are reconstructed and the original rates are unknown.

On Switch, rebuild your NRO with the [web builder](https://veritr1x.github.io/bunker/) to use Campaigns. Your NRO keeps the original master data alongside the patched copy. Keep it private and replace only the NRO when updating.

### Library, filters and display

- Enable **Pod Programs → Mods → World → Unlock All Stories**, save and restart. Once the Library is available, read the stories in your edition, including Hidden Stories. Quest progress, rewards and ownership stay unchanged.
- Tap the heart in Summons to pin a favorite without losing your place. On a local server, Exchange follows your saved Premium Summons and Subquests filters, even when you open Exchange first after a restart. Matching tabs stay visible after purchases.
- Choose **45 FPS** in Display on any player. Under **Mods → Interface**, you can hide limited-time sale countdowns and keep mission alerts and offers available.

## 2.16.0 (2026-12-28)

### Story Rewind

- Open **Story Jump** to replay an earlier quest. From Season 3, you can choose the other character in **The Sun and the Moon** and rewind to the prologue. Review the changes before confirming.
- **Switching routes replaces your Season 2 progress.** Rewind clears main-story progress from the selected quest onward, so some content can lock again. You keep your inventory, level and completed tutorials. First-clear rewards stay claimed.
- Bunker takes a snapshot before changing your save. Restore it in **Save data** to undo a rewind. Restoring the snapshot also rolls back any progress made since.
- Remote play supports rewind when the server owner installs the [Lunar Tear extension](https://github.com/veritr1x/bunker/blob/v2.16.0/lunar-rewind/README.md).

### Filters and Deck Builder

- Search, sort and pin favorites separately in Subquests, Premium Summons, Premium Shop and Exchange. On a local server, **More** can find unfinished quests, affordable draws, missing costumes and offers you can buy with your current inventory.
- Under **Sort → Date Added**, choose **Original release** or **This run** to sort and filter by the first known release in your region or a specific rerun.
- Preview up to three ranked lineups in Deck Builder. Opening the Archive and coming back now restores your selection and search settings.

### Fixes

- Story Jump and game startup now repair missed story tutorials on completed quests. Hidden birds can be tapped again without automatically claiming their rewards.
- Each of the ten blue crows from April 2023 gives its own fixed reward once. Ordinary birds keep their random drops.
- Summons now recognize evolved weapons you own when showing the **New** label.


## 2.15.1 (2026-12-28)

The [re[in]comp 1.14.0](https://github.com/veritr1x/reincomp/releases/tag/v1.14.0) desktop release brings the five-platform web builder. Switch support is experimental. We tested it in Ryujinx. The system browser and performance on physical hardware still need verification.

### Summons

- The 19 Abyssal and 5 Divine 4★ characters are limited-time. They no longer appear in the general pool or on ★★★+ and ★★★★ Premium Summon Tickets. Their side weapons remain in the general pool. Characters you already own are unaffected.
- Starting with Abyssal Assassin, each new Abyssal summon also brings back earlier Abyssal characters. They appear alongside the featured characters at their regular rates.
- On the six paid multi-step summons from Abyssal Boor through Abyssal Songstress, earlier Abyssal characters appear only on Step 1. Its tenth draw guarantees an Abyssal character, with equal odds for each. On Steps 2 through 4, every 4★ is featured. The Rates page shows each step separately.
- Both 48-Hour Jumpstart summons keep Abyssal Girl in the guaranteed slot, as shown on their banners.

### New

- Added [Switch homebrew](https://github.com/veritr1x/bunker/blob/v2.15.1/docs/SWITCH.md) to the web builder alongside Android, iPhone/iPad/Mac, Windows and Linux. The Switch tab packages your own matching Global or Japanese APK and master file locally.
- Added **Unlimited** to Display on Switch, Android and iOS. The screen, driver and available processing power still affect the frame rate.
- The five-platform builder now includes the Python tools for Android and Apple builds. Once the site is available locally, those builds can run without a connection to the Python package server.
- Restored Japanese home cards, event posters, regional summon groups, replay strips and Anecdotes media. Content and the Archive timeline now show when cards appeared.

### Fixes

- Stopped updating destroyed notification badges during scene changes.
- Maximum Force missions now count saved parties.
- Archive Schedule keeps the selected run when the window changes size and fits the list to the available space.
- Corrected the New Year's Grab Bag titles and kept support for older Lucky Bag notices.

## 2.15.0 (2026-12-28)

The 2.15.0 tag was superseded before publication. Its changes are included in 2.15.1.

## 2.14.0 (2026-12-27)

The Windows and Linux builds come with [re[in]comp 1.13.0](https://github.com/veritr1x/reincomp/releases/tag/v1.13.0).

### New

- **Mod packs** can set every mod on the Mods page, including Story characters and the Challenges.
- **Mod packs:** a pack's control program receives the controller's sticks and triggers (thanks to reiou77).

### Faster

- Pod Programs' pages open faster, and a click right after a page arrives is no longer lost.
- The controller code searches the screen less often during play.

### Fixes

- **Archive:** the Voice menu offers English and Japanese only, since the game was never voiced in Korean. The Text menu keeps Korean.
- **Archive viewer:** hair hangs off the body, down to where a motion carries it.
- **Deck Builder:** writing a Force deck sets its karma on costumes you own, so the deck has the Force the list showed.
- **Story characters:** the Finale no longer shows two of the chosen character.
- **Library (Windows and Linux):** Event Stories and Character Stories show their own text and art after an update. The game data is now built again once after each update, as on phones.
- Pod Programs' Back button works again.
- Grammar and wording fixes in the app's English texts and the guides.

## 2.13.1 (2026-12-27)

The Windows and Linux builds come with [re[in]comp 1.12.1](https://github.com/veritr1x/reincomp/releases/tag/v1.12.1).

### Fixes

- **Android:** Update works again. Bunker 2.12.0 and 2.13.0 can't update themselves: build this version in the [web builder](https://veritr1x.github.io/bunker/) and install it over the app. Your save stays.
- **Android:** an update is built by the new version's own tools, as on iPhone and iPad.
- **Controller:** X turns auto-run on and off in the field while the AUTO button is hidden.

## 2.13.0 (2026-12-27)

The Windows and Linux builds come with [re[in]comp 1.12.0](https://github.com/veritr1x/reincomp/releases/tag/v1.12.0).

### New

- **Archive languages:** story scenes, played stories, character voice samples and movies have Voice and Text menus. Choose English, Japanese or Korean for each, wherever the game files have them. Search and the names of stories, characters and costumes follow the Text menu. The Archive prepares itself once more after the update, for under a minute.
- **Battle mods in every battle:** the MODS button now shows in quests, the story and Subjugation as it does in the Arena, and No Death, One Hit and Zero Cooldown apply there once you turn them on. The Story Battles row is gone, and a pack's `storyBattles` control no longer changes anything.
- **Lunar Tear servers (Android, iPhone and iPad):** Server can name a plain Lunar Tear server. The game plays there and the Archive opens from this device's own game files. Pod Programs can copy your save to this device, top up gems, claim the shop's paid packs, level up costumes and weapons, jump the main story, claim finished missions' rewards and show your player, items, costumes and weapons. Display and Controller work, and the launcher's home shows your player.

### Real-time battles on Android, iPhone and iPad

- Enemies mix quick and heavy attacks with plain ones, your target attacks more often and later waves leave less time to dodge.
- A switch just before an attack lands is an assist: the attack misses and the new fighter can attack at once.
- The target shows WEAK or RESIST, a counter shows your hits in a row and every fifth hit halves the wait before your next attack. Companions wait longer while you attack.
- The game's warning sound plays with the dodge prompt, and its avoid sound on an assist.

### Deck Builder

- It prepares in about half the time and its lists load about three times as fast. The first list no longer waits for the Arena ladder.
- Fights run in the game's server and count the game's own damage bonuses from weapons, companions, karma and the Mythic Slab.
- Arena fights go as recorded fights do: a ready skill goes before any normal attack, and buffs of one stat add up.
- Subjugation scores follow fights recorded hit by hit. They count each boss's bonus costumes, and companions cast one at a time instead of all together. Casting all together made scores too high.
- A companion's skill hits with its fighter's attack. It was far too weak before.
- Seven more strategies to filter by: Chain, Haste, Sustain, Element boost, Control, Heavy hitters and Speed team. "Removes buffs" joins the effects a deck must have.
- It answers in a few seconds when few decks meet the minimum stats asked for. It could take minutes.

### Fixes

- **Library › Character Stories** show each character's own stories and pictures again. Your game data is rebuilt once when this version first starts.
- A Hidden Story whose condition is complete can be read even when an earlier one in its chapter is still locked. Tap its sphere again to collect it.
- Force Bonus now applies with a Restricted Deck, as in Character Quests, and always counts the party's current force.
- Story Jump shows what a jump would clear and give at once, without pausing the game.
- Summons that had a skill preview show the game's Skills button again, and the Filter button stays clear of it.
- The Subquests Filter button has the frame of the game's own buttons (desktop and iPhone).
- **Follow camera** packs with an inertial TRAIL profile steer by the view and rest steadily over stairs (thanks to reiou77).

## 2.12.0 (2026-12-25)

The Windows and Linux builds come with [re[in]comp 1.11.0](https://github.com/veritr1x/reincomp/releases/tag/v1.11.0).

### New

- **Split downloads:** the web builder and the command line now take the game as one `.apkm`, `.xapk` or `.apks` file, Global and Japanese.
- **Archive music:** most tracks now show their official title, and you can browse them by album.

### Android and iOS above 30 fps

- Story text no longer runs too fast.
- Mama no longer falls behind when you run.

### Pod Programs and Archive

- Pages change with a short fade.
- **Mods** uses the full width of a wide window.
- **Texture packs** shows a bar while a pack is switched, moved or removed.
- **Schedule:** you can move the chart sideways with the mouse wheel or by dragging it.

### Fixes

- The web builder tells you right away if a file is damaged or is only one part of the game.
- Choosing the master data on an Android phone no longer asks for the camera.
- The download progress in the web builder stops at 100%.
- Larger shadow maps no longer make lit surfaces flicker.
- The frame rate overlay says HDR while HDR is on.

## 2.11.0 (2026-12-25)

The Windows and Linux builds come with [re[in]comp 1.10.0](https://github.com/veritr1x/reincomp/releases/tag/v1.10.0).

### New

- **Archive stories:** watch 45 Records, 21 Dark Memories and 12 Recollections of Dusk, with voices, music and sounds.
- **3D viewer:** sets have the game’s own sky, light and effects, and hair and cloth move. You can put several costumes in one scene, change the sky and go full screen. If it runs slowly, turn off **High detail**.
- **Bunker’s All in One:** tap **Select** to choose which characters, weapon types, costumes or weapons you can draw.
- **Unlimited frame rate:** a new choice under **Pod Programs › Display**.
- **Story Jump:** both routes of The Sun and the Moon now work.

### Summons

- Many summons with a guaranteed 4★ weapon now include its character 40% of the time.
- Chapter summon boxes remember what you have drawn.
- Added the Month-End Multi-Step Summons from May 2022.
- Corrected several other summons, such as Elemental Summons, JP Jumpstart and JP Mama’s Dream.
- JP New Year’s Lucky Bags now only appear in Everything Open.

### Fixes

- Stamina, BP, Arena rewards and lost items no longer get stuck after you turn the calendar off.
- Every Arena battle brings three new opponents again.
- You can ascend the five Blackhorn weapons from the Subjugation missions.
- Cutscenes in the Archive play under the right title and in your game’s language, with subtitles where the game has them.
- Power saving no longer drops the game to 10 FPS.
- Editing your save right after an update no longer fails.
- The Archive and the Bunker server no longer close at random in MuMu Player.
- Pod Programs and the Archive are easier to read on every screen.
- Smaller fixes for reward windows, lost items, event posters and sounds on older iPhones.

## 2.10.2 (2026-12-23)

- **Pod Programs › Costumes › Review karma** now explains how to edit an unlocked slot and takes you to an eligible costume. If you have no unlocked slots, it explains how to unlock them. Review the old and new effects side by side before you confirm. The button also works on phones.
- **Bunker’s All in One** has a refreshed large banner with the game’s lettering and a clearer description of the free draws. The 280 costumes and 528 weapons still have equal odds.
- **Notices** are aligned with re[in]comp 1.9.1. Both editions use the same 1,250 articles, including the three anniversary corrections.

Coming from 2.8.1? See the [2.10.0 release notes](https://github.com/veritr1x/bunker/releases/tag/v2.10.0) for the in-game filters, restored events, Archive studio, save imports and other changes included here.

## 2.10.0 (2026-12-23)

Since **Bunker 2.8.1**, both Global and JP have gained in-game filters, a 3D Archive studio, an optional free summon with **808 equally likely rewards**, and more ways to play past events. You can also bring in an old save without losing the players you already have.

### Find the banner or quest you want

- **Summons › Filter** sits between Collection and Rates. On Premium, narrow the list by cost, summon type, campaign, featured character, costume series or preferred weapon. Combine filters with search, check the match count and sort the results.
- **Chapter** offers story arc and chapter filters. **Event** offers event series, ticket tier and volume. **Subquests** has its own filters for quest type and character.
- The Subquests button stays beside the title after you apply a filter. It stays off EX Character Quests and the main Quests screen. Scrolling does less work per frame, and badges reappear as rows return to view.

### Daily Summons and Bunker’s All in One

- **Daily Summons** is back at the top of Premium. Take your five free draws there or in Mama’s Room. The renewed offer includes its three bonus materials. Both entrances share one allowance. The banner disappears once you draw and returns at the next daily reset.
- **Bunker’s All in One** is an optional mod under **Pod Programs › Mods › Summons**. Turn it on in any content mode for unlimited free singles and ten-pulls. It sits above Daily Summons and leaves the FREE badge available for other offers.
- Each of the **280 costumes and 528 eligible weapons** has the same chance on every draw, regardless of rarity. The pool excludes 25 starter and story weapons and 84 Dark weapon stages. The carousel features Emil’s Puzzling Oddity, 2B’s Shattered Battler and Zero’s Progenitor Sister.

### More to play in Global and JP

- **Everything Open** adds **95 Global and 100 JP premium shops**. Each region gains **38 Event summon boxes**, including extra volumes, ticket tiers and reruns. Earn the matching tickets in quests, draw from the corresponding box and use the event exchanges.
- Five hidden summon reruns and missing Record events return. Under Pod Programs › Content, Global players can also choose **14 additional JP quests** without changing the Global Calendar.
- **Calendar** restores missing chart entries and corrects dates, daily rotations and exchange windows. JP follows Japanese campaign windows and keeps Global-only offers out of its schedule. JP Jumpstart lasts 48 hours from the Chapter 2 Loadout tutorial.
- Fixed premium ticket costs, elemental weapon lineups, free ten-pull buttons hidden by the exchange display, missing item icons and weapons that covered rewards on other steps. Countdown Quest and all seven weekday quests have posters and door banners again.

### Explore the Archive

- Find a costume’s summons from its Archive entry, follow campaigns on the timeline, or take a closer look in the **3D studio**. Try weapons and poses, browse locations and inspect scene objects.
- Portrait layouts give more room to models and artwork. On iOS you can open Pod Programs directly from the Archive.

### Players, Friends and the Cage

- **Import adds every player** from a backup alongside your current players. Importing the same backup again creates copies. The Players page also has a Delete action.
- Fixed Friends getting stuck at 70/100 and **Take All** giving zero stamina for the remaining friends. Lost items shown on the map can appear in Mama’s Room again.
- Restored low-AP Arena matchmaking and opponent equipment. Corrected Hidden Story unlock conditions and monthly pass rewards.

### Launcher, controls and display

- The mobile overview stays in place during startup, shutdown and imports. You can follow an import’s progress or cancel it. When a restart is needed, Deploy changes to **Close game**.
- Native gamepad movement starts enabled on Android and iOS. Android packages now use the Bunker version to order updates. Imports check archive entries and give clearer errors, and a failed master data reload keeps the previous tables available.
- Turn on **Pod Programs › Display › Frame rate overlay** to see FPS, frame time, 1% lows, a ten-second graph, render and output resolutions, the active upscaler and the cap. Choose a corner on Android, iOS, Windows or Linux. The overlay starts off and lets taps pass through. The FPS selector no longer has a progress bar.

### Historical availability

Some original rates, prices, prize weights and exact campaign hours remain unconfirmed. JP **New Year’s Grab Bag Vol. 3** saves its ten bonus medals per draw. They cannot be spent yet because the original exchange inventory and prices are still unknown.

## 2.9.0 (2026-12-22)

*Local candidate. These changes first shipped publicly in 2.10.0.*

### Summons and quests

- Daily Summons now appears at the top of Premium, below All in One when enabled. It shares one free five-pull with Mama’s Room and returns at the daily reset. The renewed offer includes its three advertised materials. [46a12a9]
- Filter Summons and Subquests in the game. Choose a character, costume series or preferred weapon on Premium, with separate options on Chapter and Event. [5a0be9e, 46a12a9]
- Restored Global and Japanese summons, reruns, Record events and artwork. Additional Japanese campaigns can be enabled individually. Corrected elemental weapon lists and premium ticket payments. [6b878aa, 46a12a9]
- Enable Bunker’s All in One in Pod Programs for unlimited free singles and ten-pulls. All 280 costumes and 528 eligible weapons have equal odds. The mod leaves the FREE indicator available for limited offers. [5a0be9e]

### Players, Archive and gameplay

- Import players alongside your current saves. The Players page also has a delete action. [5a0be9e]
- Explore the Archive studio and timeline, inspect costumes and equipment, and find related summons. [5a0be9e]
- Fixed friend support, lost items in Mama’s Room, Arena matchmaking, opponent equipment, Hidden Story conditions and monthly pass rewards. [5a0be9e, 0c294d6, 73cfad4]

### Builders and storage

- Share Bunker gameplay, Archive and player tools across mobile and desktop builds. Windows can compile on first launch. [5a0be9e, e18b8cb]
- Android packages use the Bunker version to order updates. Improved archive validation, Linux storage sync and recovery after a failed master data reload. [5a0be9e, e3d45b5, e594651, 012de77]

## 2.8.1 (2026-12-21)

### Builders

- Installs made by the desktop builders on Bunker 2.8.0 are recognised again: Pod Programs' Content section shows the builder's choices and the overview its counts. Closing the replaced daily and pass windows changed the master tables those builds carry. [aa03656]

## 2.8.0 (2026-12-21)

### Mods

- **Unlimited packs** in Pod Programs › Mods › Items & shops: packs priced in money can be bought again and again, including ones you could buy only once, and packs already sold out are back in stock. **Unlimited shop stock** still keeps lifetime limits, so the Comfort preset stays the Comfort Mod's. [d2cd192]

### Updates

- The overview's update banner is half the height: the icon sits beside the title, **What's new** is a link beside the installed version, **Later** is the banner's close button and **Skip** is quiet text, so the install or build button is the one solid action. [38c9241]

### Missions and quests

- Character quest missions whose quest is already cleared count as done, for saves imported from an official account and for saves from earlier versions. [6da5358]
- The 10x summon ticket takes the ten-draw button, merging pieces keeps its pop-up record, the two listed dark materials drop one in a thousand, and a level-up adds the new maximum to stamina. [6da5358]
- An Anecdote's back arrow closes the page, Hidden Story steps keep their place, and daily and pass windows that a newer one replaced now close. [6da5358]

### Server

- Lunar Tear moves to its upstream main (0fa5112): upstream's Arena, campaigns and scene choices, with Bunker's season-start rules, its mission engine and the Anecdotes on upstream's sheets kept on top. [6da5358]

## 2.7.0 (2026-12-20)

### Updates

- The overview shows a launcher update in its own banner, with what changed, the install's progress and the launcher's buttons, instead of switching back to the classic page. After **Later**, an Update icon stays in the top row beside Display; select it to bring the offer back. Android and iOS launchers do the same, and Android offers **Cancel** in the banner while a download can still stop. [007cfdc]

### Arena

- Points per battle follow newer Lunar Tear's rule, fitted to recorded battles: 204 between equal points, 12 more or less for each 312-point gap, never under 12. A battle needs its battle points, a finish must match the battle that was started and counts once, an abandoned battle is a loss, and one that crosses the weekly reset does not count. [5dfd1ea]
- Seasons 001-013 start at 16,500 points, as the game's older Arena help said, and later seasons without starting tiers at 18,000. Seasons with tiers give 36,000 / 29,000 / 22,000 / 18,000 by best deck power only to players who join in the season's first week; later joiners start at 18,000. No season carries points over. [ccaa358] [eb47eab]
- Weekly and season rank rewards arrive in the gift box with the game's own Arena gift texts. [5dfd1ea]

### Summons

- Sixteen event summons rebuilt from their weapons and Advanced Handbooks show their rarer prizes as featured on Lv. 7, the box that refills, instead of only the art. [2b9f4d3]

### Subjugation and rewards

- The weekly Subjugation reward pays last week's scores once; only the day's first finished battle pays its score tier, and signing in pays none, as the game's daily reward dialog describes. Practice battles finish as a retire, and a skip needs a best score. [eb2359e]
- Daily Reward+ doubles the daily Subjugation reward on skips and the day's first finished battle; important items no longer boost Subjugation drops. Deck bonus drops are part of a result's counts and are paid once, and rental-deck quests get no deck bonus. [a1d1109]
- Each hidden Black Bird pays once. The beginner campaign starts when quest 1 is cleared instead of at the next launch. A real-money pack that sells out stays sold out until its stock period resets. Guerrilla free unlocks reset daily, and skip experience goes to the skip's deck. [eb2359e] [5dfd1ea]

### Memoirs and enhancing

- Memoirs drop as newer Lunar Tear makes them: a weighted main stat, starting sub-stats from the drop's rank with none repeated, and sub-stats raised as they are enhanced. Floors 8-10 of the dungeon drop them one grade lower. Enhancing at the level cap uses only the materials that reach it. [eb2359e]

### Saves and server

- Requests are checked in full before anything is spent, and a call without a session goes back to the title. A save that fails to read is refused instead of written back in part, and an account import clears every user table first. A broken master data reload keeps the old data instead of stopping the server. [eb2359e]
- The master data's version comes from the served file, so restarting the server no longer makes the game download it again. Story choices record only an exact scene match, keep the first answer and refuse unknown ones. [a1d1109]
- Lunar Tear is fetched from GitHub; the pin stays at v1.0.2. [3f89f2f]
- The Python web apps share one typed HTTP layer, with contract tests that keep their behaviour. [73cd694]

## 2.6.1 (2026-12-20)

### Loadout

- Android Global: opening a character from Loadout, entered through a field battle's **Begin battle?** panel, shows its equipment again instead of an empty room with no way out. Since 2.0.0 Bunker loaded the character screen ahead of the game's own loader; only the deck screen is loaded that way now. [133fbc7]

## 2.6.0 (2026-12-20)

### Saves

- A save made from an official account's tables carries on where the account stopped instead of going back three screens. Subjugation Battles show the account's scores: those of its last schedule count for the one open now, and its last week's for this week. A Fate Board the account had climbed stays climbed at the first visit, and starts over with the seasons after that, as for any player. The Arena starts from the points and win streak of the account's last week instead of 0. Import the tables again to get this for a save imported with an earlier version. [2a63183]

### Summons

- Premium summons take tickets. The game shows only a one-draw and a ten-draw button, so the ticket price was never offered: while you hold tickets the one-draw button takes a ticket, and its confirmation offers 1, 5 or 10 draws. [6a932db]
- Element 4★ guaranteed tickets are one stack per element. They came in four issues with ids of their own, and each ticket summon took only the first; tickets already held are put together at sign-in. [6a932db]

### Loadout

- A deck with an empty slot before a filled one no longer shows a blank party panel with 999999 HP in battle. Decks are saved with their characters in the leading slots, and saved decks are repaired at sign-in. [6a932db]

## 2.5.0 (2026-12-19)

### Mama's menu

- The dots under Mama's notice stay on the notice. With Everything open there are hundreds of notices, and their dots ran off both sides of the screen; now the dots that fit are shown around the current notice, with an arrow at each end that has more beyond it.

### Controllers

- On Android and iOS the D-pad moves a focus between the game's own buttons on menu screens, and A and B press them through the game: no tap on the screen. **Native gamepad movement** in Pod Programs › Controller (off by default) walks the field through the game's own movement.
- Screens with hundreds of buttons, such as the Recollections of Dusk loadout, stay smooth while the focus finds its way around them.
- In real-time battles D-pad left uses the rightmost character's first weapon skill again: the battle's camera button lies over the centre of it, so a press now also tries points spread over the skill's button, the way a finger would. A dialog over the whole button still blocks it (veritr1x/reincomp#35).

### Top bar

- Bunker's button in the top bar is in place from the first frame and stays there: the row keeps the width the game gives its own buttons, so the stamina and gem counters no longer slide, and the row no longer jumps back and forth on pages such as Summons and Loadout.

## 2.4.0 (2026-12-19)

### Summons

- Summons draw the regular series' general pool, built from the game data: the Abstract, Abyssal, Bloody, Bloodless, Divine, Fractured, Lacrima and Shadowbound characters, the Dissenting 3★s and weapons that belong to no character. 2B, A2, 9S, the Mechanical costumes and event characters are no longer in it. Characters join on their catalog dates, so the pool grows with the calendar, and **Everything open** draws the whole end-of-service pool: 78 4★ and 11 3★ characters and 228 weapons, on Global and Japan alike.
- A character's weapon comes with the character and is never drawn alone. Event costumes, such as Celebratory Werebeast, are no longer featured, and the anniversary free summon (199) features nothing, as its notice says.
- A repeat character pays by prize rank, as in the game: 20, 16, 14, 12 or 10 texts.
- A lone featured character is drawn at 0.5% (a quarter of the costume tier). Rates you saved yourself keep their featured share.
- Six paid multi-step summons have the bonuses and guarantees their notices list, and ten summons open and close on their notices' dates.
- Summon 199's 22 free ten-draws count over its whole run, and Global's Variation sets 322-331 cost five tickets a draw.

### Japan

- A Japanese master's Original calendar replays Japan's own history from its launch on 17 February 2021, with Japan's event runs, tower floors and summon windows. A calendar started before this moves to Japan's timeline at its next loop.
- Japan's summons from launch to spring 2021 are back: Release Commemoration, the NieR:Automata crossover, the Abstract Captive, Prisoner and Soldier, Abstract Girl with its paid-only twin (12), the 10 Million Downloads free summon and the Golden Week free summon. They have no ceiling, as at the time.

### Notices

- Notice pack 9 adds an article for each of the 26 Japan-only summons Global can opt into, with its banner, draws, featured characters and guarantees. It shows in News and from the summon's info button while that summon is open.
- The notices of Paid Only: Abstract Ruler and Paid Only: Yuletide Snowfall no longer offer the details of summons 416 and 428, which have notices of their own.

## 2.3.0 (2026-12-19)

### Saves

- **Import save backup** accepts a ZIP of an official account's user tables (the `EntityIUser…Table.json` files that save tools exported before the end of service). That player becomes this device's player, with their level, costumes, weapons, memoirs, decks, quests and missions. A dump has no gift box, summon counters or friends, so those start empty. `bunker-server saves convert` writes the `game.db` without importing it and lists what each table became.
- A save made from a dump keeps the missions and play counts the game recorded, so its first start does not recount them.
- Replay-flow rewards are paid once per group, as in the game. Older saves count a group as paid when one of its quests is already cleared.

### Content and Calendar

- Calendar events restore their quest rewards, battle bonuses, skips and regional exchanges, matched to archived runs.
- Variation boxes restore their original pickups, ticket tiers, Puppets ticket prices and prize stock, including Japan-only events and the Japanese Aurora odds. Upgrading a box credits what you already drew.
- Every ten Piece: Black Pearl, Zenith's Brilliance or Adamant combine into the whole item as they arrive; older saves combine theirs at the next start.
- Zenith's Brilliance drops only in Dark Memory quests, at the live game's rate of about 0.3%, instead of on every clear.
- Hard explores pay ten times the stamina, and a Lost Items pile pays one draw per item.
- A repeat costume pays its exchange items and awakening stone whether it comes from a summon, a gift, an exchange or a box.

### Pod Programs and Archive

- **Items** can grant two-star weapons and Variation memoir sets from your installed game data.
- The Archive filters weapons by rarity and memoirs by Variation event.
- Back and Escape return to the page a link was followed from. Pictures open in place, with a link to their Gallery page.
- Archive stories and searches follow the active language pack, and Japanese builds use the Japanese game bundles.
- The panel mission page's header stays clickable in full screen.

### Controllers

- **Gamepad input** under **Controller** turns controllers off in the game and Bunker. The keyboard, mouse and touch screen keep working.
- Android checks each stick's range, iOS follows the controller in use, and **Test inputs** shows the standard stick axes.

### Android

- The server keeps running while the game plays. Android no longer ends it first to free memory, and if it is ended anyway, the game starts it again. The notification reads "Tap to open Bunker".
- If the server fails to start, its log includes where it failed.

### Languages

- French is available under **Language**, contributed by DarekaNGR.

## 2.2.0 (2026-12-17)

### Shared servers

- A host can opt in to separate player accounts on a trusted network. Each player can pair devices and play alongside other accounts. Local play and single-save hosting remain the defaults.
- Use **My player** to share settings across devices. Use **This device** to override one setting on a particular installation. Choose **Inherit** to follow the shared setting again.
- A player can switch an active game to another paired device. The original session ends when the new game signs in.

### Portable mods

- Hosts can offer portable mod packs to paired devices. Each device approves its download and runs the pack locally.
- Portable WebAssembly programs can control the camera and field actions on supported players. Use matching versions of the player and pack manager.

## 2.1.1 (2026-12-17)

### Content and Calendar

- Fresh builds start with **Everything open**. Overview shows the same banner and counts as applying the preset manually, even before the first server start. Global shows 512 summons and 124 events. The Japanese edition shows 497 summons and 138 events.
- All 18 monthly Mama Medal exchanges are available in Everything open. Original calendar follows the dates for each currency. The Mama Point exchange stays separate.
- The picker keeps your selection through difficulty and language changes. Reapplying unchanged game data leaves your backup history alone.
- The 26 optional Japanese summons on Global count only when selected. Summon and prize details also use the correct regional titles.

### Mods

- In **Mods → Challenges**, turn on **Include Subjugation bosses** to apply your Hard enemies multiplier to those fights. The switch starts off. Subjugation still awards rewards by score, and fixed-party story fights keep their original difficulty.

### Languages

- Simplified Chinese is available under **Language**. This release also improves Chinese and Japanese punctuation and font coverage.

## 2.1.0 (2026-12-16)

### Pod Programs and Archive

- Open an entry in the Archive and go back to the editor you came from.
  The return link keeps your selection and place in the list. You can also
  switch between the Archive and Pod Programs from either screen. [f25d752f]
- Choose a story character, then pick the outfit to use for that role.
  The new layout separates the default appearance from individual swaps.
  The controller guide, inventory filters and mod presets are also easier
  to find. [f25d752f]
- Pages reuse fonts, styles and images across visits. Background effects
  pause when hidden, and the 3D viewer stops drawing when the model
  and camera are still. [f25d752f]

### Content and Calendar

- Use **Open all** or **Close all** beside the filters to change the
  matching banners together. Medal shop choices are on the Content screen.
  Calendar previews now group launch-week summons and events by type.
  [f25d752f]
- On Global, choose from **26 optional JP-only summons** on every platform.
  Open **Filters** in Summons to find them. They stay off by default,
  even with **Everything open**. The new choices include English notices
  and linked Record events. [f25d752f]

### Display

- The Scene color comparison handles line up with the preview and track
  its full width. [732a9c2c]

## 2.0.6 (2026-12-15)

### Saves

- **Import save backup** now keeps the receiving device's content calendar,
  speed and custom banner choices. This works with both a save ZIP and a
  single `game.db`. If a previous import already reset your calendar,
  choose it again in **Pod Programs → Content**. [f0ccf25f]

### Summons on Android

- Fixed a drag that could keep scrolling after you stopped moving your
  finger, leaving the banner list blank or unresponsive. The list stops at
  the first and last banners, including with Everything open. [ccdd9f70]

### Windows and Linux builder

- **Japanese 3.7.1 support** with re[in]comp 1.0.5. Choose the original
  Japanese ARM64 APK with `20240405123139.bin.e`, or the Global ARM64 APK
  with `20240404193219.bin.e`. The builder checks both files on your device,
  shows the edition and tells you if the pair doesn't match. [3fe60ffc]

## 2.0.5 (2026-12-14)

### Missions

- **Chapter completion.** Finish the last quest on the required difficulty
  to clear a chapter mission. Missions for a specific quest still count
  that quest, including Quest 4 of Chapter 12. [3cd5c687]
- **Main quest totals.** The opening scene and other story checkpoints
  no longer count as wins. If you clear three quests, quit the fourth
  and then finish it, the counter shows four. A successful replay still
  counts. [3cd5c687]
- **Existing saves.** Bunker checks unclaimed progress against your quest
  history on Global and Japanese saves. It corrects excess credit where
  the history confirms it. Rewards you already claimed are yours to
  keep. [3cd5c687]

### Windows

- The standalone server now lets the launcher replace master data,
  notice packs and asset indexes while existing readers finish. Imports
  use the computer's memory to choose how many files to unpack at once.
  [aae48ce4]

## 2.0.4 (2026-12-14)

### Pod Programs · Content

- **Choose banners.** Tap the artwork to inspect a banner. Use the
  checkbox to keep it open. All, Open and Closed only filter the list.
  Bulk edit shows how many matches will change. Undo, redo or revert
  individual changes before you apply them. [ab0c261f]
- **Summons.** See the lineup, what each draw costs, step rewards,
  guarantees and limits. The Exchange tab shows what the shards buy
  and which other banners share them. [ab0c261f]
- **Events.** Record, Variation and Bonus cards show the full cover.
  On short screens the title sits beside the art. Check quest counts,
  recommended Force, stamina and first-clear rewards by event. [ab0c261f]

### Fixes

- **Global and Japanese summons.** Fixed missing banners and labels
  shared by paid and regular summons. You can close the paid Abyssal
  Weapon and Abyssal Prisoner banners separately and leave their
  regular banner open. Changing a selection keeps unrelated banners
  open, including on first setup. [ab0c261f]
- **Archive.** Schedule refreshes its cached names and event
  difficulties without rebuilding the entire search index. [ab0c261f]

If banners disappeared after an earlier edit, use **Closed** to review
them and reopen the ones you want. Your saved choices are kept.

On Windows and Linux, use re[in]comp 1.0.3 for the matching desktop update.

## 2.0.3 (2026-12-14)

### Launcher, Pod Programs and Archive

- **Theme.** Choose Light or Dark in Pod Programs or Archive and the
  launcher remembers it too. Going back or reopening a page keeps your
  choice. You can still choose System in the launcher. [2cf2bafd]
- **Content.** On narrow screens, long banner names now wrap and the
  Close button stays within reach. [f64dd4db]
- **Controller guide.** The labels on the controller diagram stay inside
  the buttons on large displays. [f64dd4db]

### Second screen

- **Map.** Location markers are easier to tap. The map controls wrap on
  narrow screens so you can still reach Follow. [f64dd4db]
- **Readability.** The overview, map and battle panels use Bunker's
  shared text sizes and weights. [f64dd4db]

On Windows and Linux, use re[in]comp 1.0.2 for the matching launcher
and in-game mouse wheel fixes.

## 2.0.2 (2026-12-14)

### Android

- **Launcher startup.** The old launcher could briefly appear while the new
  overview loaded. Bunker now waits for the first frame in your chosen theme.
  If the overview cannot load, the original controls return. [d091ae92]
- **File pickers.** Cancelling a file selection or exporting a backup keeps
  the current page and scroll position. Imports still refresh the overview
  so you see the new save or artwork. [d091ae92]

See [Bunker 2.0](https://github.com/veritr1x/bunker/releases/tag/v2.0.0)
for the redesigned launcher, Pod Programs and Archive.

## 2.0.1 (2026-12-14)

### Android

- **Touch controls.** Tapping a battle portrait could leave the controller
  ring on screen during loading. Lifting or cancelling a touch now resumes
  controller input only when a controller is active. [89c317ed]

For the new overview, Pod Programs and Archive, see the
[2.0.0 release notes](https://github.com/veritr1x/bunker/releases/tag/v2.0.0).

## 2.0.0 (2026-12-14)

Bunker now opens on a visual overview of your game. Pick up a chapter, check
your team or change which banners are open. The overview also works before
sign-in. To keep the original layout, turn off **Options → Use new design**.
You can switch back from the original launcher’s **⋮** menu. Bunker remembers
your choice on this device.

### Launcher, Pod Programs and Archive

- **Overview.** Check gems, gold, stamina, missions and collections alongside
  your current chapter. Open a shortcut to go straight to its program.
  Portrait and landscape layouts adapt to the available space.
- **Navigation.** Esc closes the current image, dialog or menu, then steps
  back through the launcher. Full artwork has its own Close and zoom controls.
  Brief notifications appear over the page and leave your place intact.
- **Content.** Choose **Everything open**, **Custom banners** or **Follow the
  calendar**. Search, filter and sort summons and events, check the featured
  rewards and review your selections before applying them. Global and JP use
  their own catalogues.
- **Deck Builder.** Browse lineups with costume art, strategy, force and
  estimated results. Pin a team to compare it with another, or inspect each
  phase of a Subjugation team.
- **Inventory.** Filter costumes by series, character, rarity and ownership.
  Preview balance changes in the item editor. Book buttons open matching
  Archive entries from Pod Programs.
- **Archive.** Browse grouped collections and open 2D art or the 3D viewer.
  Select a scene or an image as your background when the assets are installed.

### Play and display

- **Texture packs.** Add packs from a file or link, choose their priority
  and manage unfinished imports in **Pod Programs → Texture packs**.
- **Real-time battles (experimental).** An optional Mod lets you control one
  character in regular quests. The change takes effect on the next wave.
- **Display.** Bunker keeps the selected frame rate when idle or hot unless
  you choose a lower rate. Devices can still limit performance. Supersampling
  at 1.5× or 2× is optional and can substantially increase GPU load.
- **Android Global.** Reduced stalls when opening Loadout.
- **Story.** Entering Chapter 1 through the main quest door in the Cage now continues past the opening movie to *Windblown Sand*.

- **Android startup.** Bunker waits for Unity to finish initializing and coordinates
  class lookups so display and menu features load reliably on slow starts.
- **Display.** Android and iOS add scene color, higher resolution cast shadows,
  cast strength and dark detail for 3D exploration and battles. Saturation starts at 100%.
  Servers also offer these controls to Windows and Linux clients.
- **Experimental Scene HDR.** Choose HDR10 on compatible Android screens or extended
  dynamic range on supported iPhone and iPad screens by enabling Scene HDR.
  Save and restart to apply. The game keeps SDR when HDR output is unavailable.

- **Free camera.** Set up a shot in the story or 3D Viewer and tap **TURN** to follow
  the character's turns smoothly or **FIXED** to keep the viewing direction. Tap the selected mode
  to detach in place. The controls hide after three seconds and return with a tap.
- Under **Pod Programs → Mods → Startup**, you can skip the opening screens and automatic
  movies after login. The option is off by default and takes effect on the next launch.
- **Mods → Startup** also lets you skip Mama’s daily news. Under **Mods → Interface**
  you can hide the mission and gift counts and Mama’s roulette button independently.
  Missions and Gift Box still open as usual for claiming rewards.

## 1.17.3 (2026-12-12)

This release fixes the end of chapter 7, increases weapon storage and makes file imports easier to resume.

- **Main story.** Finishing the last quest of chapter 7 now plays the scene after the results and starts the next chapter. If your save was already stuck in the loop, you may see one more white screen after the results. Restart the game then to continue.
- **Weapons.** The default inventory now holds 2,000 weapons, up from 999. Existing saves get the extra space automatically. Custom limits are unchanged.
- **Pod Programs, Weapon Editor.** In landscape, Grant All Missing now shows its result beside the button even after you scroll down the weapon list. If the batch would exceed the inventory limit, the message tells you how many slots to free.
- **Pod Programs, Gift.** Searching for “slabs” or “costumes” finds the items, and Send fits on narrow screens. For costumes with no duplicate exchange, a copy you own or have waiting in the Gift Box can no longer be sent again. The game used to accept those copies and give nothing in return.
- **iOS diagnostics.** Exported logs now include the HTTP status of Pod Programs gift checks, sends and Grant All Missing in the Weapon Editor, plus available room and weapon totals when returned.
- **Importing files on Windows and Linux.** If the final move fails, Bunker keeps the extracted files. Choose the same archive again to finish the import. On Windows, Bunker also waits for virus scanners and other programs to release files when importing game data or a save.

## 1.17.2 (2026-12-11)

With Hina or Yuzuki replaced by a story character, the tower's scenes of the second season continue again.

- **Story characters:** with the walker of The Sun and the Moon replaced (Hina or Yuzuki), "The Moon V" stopped after the platform's ride: you could walk, but the Black Scarecrow could not be reached. Sixteen of the tower's scenes switch a part that only Hina's and Yuzuki's own models have, and the scene's setup stopped there with any other model. The server now serves those scenes without that switch for a replaced walker. Seen with 9S in "The Moon V"; the other fifteen scenes are covered by a test on the game's files, not played. Reported as reincomp issue 25.

## 1.17.1 (2026-12-11)

One save for all your devices, and a free camera for the story's 3D scenes and the 3D Viewer.

- **Release:** 1.17.0 was tagged but not published, because its Android build stopped. 1.17.1 is the first release with these changes.

- **One server for several devices (new):** keep one save on a computer and play it from an Android phone, an iPhone or iPad, and reincomp on Windows and Linux. Each launcher has a new Server setting for the computer's name or IP address. Leave it empty and the device plays on itself, as before. By neverether (pull request 27).
- **Server:** a device that names a server needs no game files of its own. Pod Programs, the Archive, and the Display and Controller settings come from the server, kept apart for Android, iOS, Windows and Linux. The save has one player: the device that signed in last plays.
- **Server:** there is no password and no encryption, so use it on your own network or a VPN. `docs/REMOTE.md` says how to start the server and which ports it uses.
- **Free camera (new):** fly the camera yourself in the story's 3D scenes and the 3D Viewer. Turn it on under Pod Programs > Mods > Camera. A CAM button then sits at the top left of the scene, opposite AUTO: it comes and goes with AUTO, and is lit like AUTO while the camera is flown. Pressing both sticks of a controller together switches it too.
- **Free camera controls:** touch: drag on the left of the screen to move, on the right to look. Controller: left stick moves, right stick looks, the triggers sink and rise, A is fast, B is Back as usual.
- **Free camera on Android and iOS:** new in this release and not yet tried on a device. If it misbehaves, turn it off under Pod Programs > Mods > Camera.
- **Web builder:** a Windows build is offered as two downloads, the EXE and its data file, to keep in one folder. Chrome and Edge can also save both into a folder you choose. This starts with reincomp 0.7.0; an older kit still gives one EXE.

## 1.16.4 (2026-12-10)

Content's Choose opens only the chosen summons' medal exchanges.

- **Pod Programs:** with "Open the medal exchanges of open summons" ticked, Content's Choose opens the exchanges of the chosen summons only. The shop's Exchange used to list nearly every summon's exchange whatever was chosen. All still opens every exchange.

## 1.16.3 (2026-12-10)

A controller's Start no longer opens an empty menu over a 2D story.

- **Controller:** Start does nothing in a 2D story (a weapon story's picture book), where the game has no menu. It used to open a menu showing only the blurred scene.

## 1.16.2 (2026-12-10)

No death, One hit and Zero cooldown can be turned on for story battles.

- **Battle mods:** BATTLE MODS has a new Story Battles row, off by default (issue 26). With it on, the MODS button shows in every battle and No death, One hit and Zero cooldown work there as they do in the Arena.
- `story=on` in `battle_mods.conf` does the same without opening the dialog.

## 1.16.1 (2026-12-08)

Bunker's first built-in translation: Italiano.

- **Translations:** Italiano ships with Bunker, by TedMosly (pull request 24). Pod Programs › Language offers it for Bunker's own screens and the game's text. Names of characters, weapons, costumes, items and quests stay in English, to match wikis and guides.
- **Android and iOS:** the launcher's own screens follow a full language pack. With Italiano chosen, the Bunker screen and its buttons used to stay English.

## 1.16.0 (2026-12-08)

The Japanese game's IPA builds and plays as the Global one does, and movies play when the game files are used in place.

- **iOS:** the Japanese game's IPA (3.7.1) builds as the Global one does, in `scripts/build.py` and the web builder. Give it the Japanese master data, `20240405123139.bin.e`. It keeps its own bundle ID, so it installs beside the Global game.
- **iOS:** movies play when the game files are used in place from another folder. The screen used to stay black after story scene 7.
- **Build:** the CLI build with the Japanese master data runs through the server's tests again.

## 1.15.4 (2026-12-07)

No "Refresh" dialog reading "unknown" as the game starts.

- **Game:** a change in Pod Programs no longer brings up a "Refresh" dialog reading "unknown" on the next start. Pressing OK could leave the game stuck until the servers were restarted.

## 1.15.3 (2026-12-05)

Every summon in Pod Programs' Content has its name.

- **Pod Programs:** every summon in Content's Choose has a name again. Eleven used to show as "Summons #124" and the like.

## 1.15.2 (2026-12-05)

Content decides every summon on the Summons screen, event login bonuses give the stamps of skipped days, and Deck Builder writes the deck it shows.

- **Pod Programs:** Content's Summons choice covers all the summons the server offers, not just the 155 home banners. With None, the Summons screen used to list about 250 summons anyway.
- **Pod Programs:** Content's Choose names each summon as the Archive does, so no two tiles share a name.
- **Server:** with the Original calendar, event login bonuses also give the stamps of the days the calendar skipped. A faster speed used to end a seven-day card after one or two stamps.
- **Pod Programs:** Deck Builder's All maxed deck is written as it is shown, with the same win rate and Force on the card and in the write summary.

## 1.15.1 (2026-12-04)

A new player chooses the voice language before the name.

- Game: the first time a new player's name entry comes up on a device, the game's own Settings > Game screen opens over it with only the voice choice (English or Japanese). The choice applies at once, without the restart the game asks for when the voice is changed in its settings; Cancel keeps the voice as it was. It is asked once per device (the marker voice_language.asked beside the saves); players who are not new never see it, and the Japanese game is left as it is. Android and iOS; the C code can be built into the desktop players too. [fd70de71, 9abf04fb]

## 1.15.0 (2026-12-03)

Pod Programs' Content section chooses summons and events by family or one by one, with the game's banners and what each holds, and a saved player can be deleted.

- Pod Programs: Content replaces its presets and their unnamed "smaller splits" with Summons, Record events, Variation events and Bonus quests, each All, None or Choose…. Choose shows the game's own banners with a name filter; each banner's "i" shows what it holds (a summon's exchange lineup, an event's quests, exchange lineup and first-clear rewards), and a costume or weapon there opens its Archive page. Medal exchanges follow their summons and Record shops their events unless their box is cleared; None for summons leaves only the event summon open. There are quick picks Everything and Story only, Custom for anything else, and a count of what is open in each family. A saved preset shows as the choices that build the same game data, and the choices are rebuilt after an update as presets were. [8573077a]
- Pod Programs: a player's page has a red Delete player button that removes the player and everything it holds from the save, after a backup (Save Data, "Player Delete"). The player the game signs in as is not deleted: start a new player or use another one first. [6037869a, 1e22a0a4]
- Web builder: a game APK or IPA damaged on its way to the device (an entry that no longer matches its checksum, or a file cut short) is named as such, with what to do, instead of a zipfile traceback; the builder's own errors show their message. [055a920a]

## 1.14.1 (2026-12-03)

Lost Archives in the Cage can be claimed again, and Pod Programs' bulk buttons leave Dark Memory weapons alone unless asked.

- Cage: a Lost Archive the game offers can be claimed. The server refused the claim when its own reading of the Lost Archive's release condition (finding one of four other Lost Archives) said not yet, so the Lost Archive gave nothing. [db8ac297]
- Pod Programs: Weapon Editor's Grant all missing and Upgrade Manager's Upgrade all weapons leave Dark Memory weapons out, unless their new "Include Dark Memory weapons" box is ticked; Grant all missing's count follows the box. [ea5ae424]
- Pod Programs: rows granted on the Costume, Weapon and Item editors are marked in the theme's colours, a darker panel with an ink bar; the fixed green left their text unreadable in the dark theme. The Content tab's timeline hint no longer speaks of a phone on Windows, Linux and iPad. [421bb213, 0f039c09]

## 1.14.0 (2026-12-03)

Controller buttons that act straight on the game, a second screen for two-screen handhelds, and a check on re-packed game APKs.

- Controller: on Android and iPhone the buttons now act straight on the game: LB and RB choose a character or a menu tab, X, Y, RT and LT use skills, the D-pad switches Auto and double speed, R3 aims at the next enemy, and Menu opens the battle menu, the game's menu or the field's menu. Once the ring has faded, A presses a dialog's OK, answers Yes where the field asks, or uses the mark over something to examine; B also closes an item's pop-up, and the stick, the D-pad, the mouse wheel and the Page keys scroll lists, one entry at a time where a list settles on one (the Summons banners). The field's menu opens even with its button out of sight. Pod Programs has a Controller page: a guide with a picture of an Xbox or PlayStation controller, a table of every button, and the settings (cursor speed, dead zone, direct buttons, walking, touchpad, ring fade). The same code runs in the Windows and Linux players. [e7c8bc76, eecbf967, 0e88314a, 5dacb4b9]
- Second screen: on a two-screen handheld such as the AYN Thor, the launcher's Second screen option opens Bunker on the lower display beside the game (Auto takes only a built-in display, so a phone mirrored to a television is left alone). Its Map tab shows the chapter the save is in, with start points, scarecrows and pickups, the player's place as it walks, and what is left to find; its Battle tab shows the fight: the wave, each party member's HP and skill cooldowns, the opponents' HP, the quest's missions, enemies, drops and deck. Its Bunker tab opens the launcher, Pod Programs and the Archive there, and the game's Bunker button shows that tab instead of covering the game. Checked on an emulator with a simulated second display, not on a two-screen device. [f546c9ea, 32eba407, e049954f, 1017918d, ca4c9a26, 98325921, 71d53cf6, c0ffff41, bd4dc032, b660d8d5, b678676f, 9608feab, c8d1f7ab, 34bef399, 3be217d7]
- Builders: a re-packed game APK is refused with "Not an original game APK" and the file at fault. An APK with a dummy or missing dex file in the game's list built an app that closed as it opened. [fefd94a7]

## 1.13.0 (2026-12-01)

- Pod Programs adds a Mission Editor. You can complete or reset missions individually or by category, mark rewards as claimed, and claim eligible rewards in game. Bunker backs up the save before applying changes. [eb72348]
- Under World, you can choose which characters and costumes appear on story maps and in the Cage, including Mama, Papa and Carrier. Collaboration costumes display correctly, and the character chooser and Deck Builder can show portraits on Windows and Linux. [5f1bc9d, 567b483, 74bfec8]
- Main-story clears now count toward the Anecdote panel and other missions that ask you to clear story quests. [c9cd632]

## 1.12.31 (2026-12-01)

Photos taken at photo spots now appear in the Photo App after you leave the spot and reopen the album. The server saves the visit when the game reports it. [42b600fa]

## 1.12.30 (2026-12-01)

Two server fixes: quest skips on campaign subquests, and the force shown for Arena opponents.

- Quests: skipping a subquest costs the stamina the game shows. On a subquest with a half-stamina campaign the skip was charged the full price, and since 1.12.29 it was refused when you could not pay that, which the game reported as "Process failed" and a return to the title screen. A skip now also follows the subquest's other campaigns and drop rules, as a normal clear does; skipped event quests no longer drop the main story's Slab Fragments. This showed with calendars where a campaign covers only some subquests, such as the Original calendar. [a004f839]
- Arena: opponents are no longer listed with a Total Force of about 100. That happened when the game had never reported the force of your defense deck; the list now uses the strongest Arena deck it has a force for, or else your highest known deck force. The battles themselves were not affected. [f912f4c2]

## 1.12.29 (2026-11-30)

Android and iOS get the game-rule fixes and speed work that the Windows and Linux builds had since reincomp 0.5.0.

- Shop: restoring stamina or arena plays with gems charges the price the game shows. [01376923]
- Costume skills, costume Awakening and character Exalt check the whole purchase before anything is spent. [01376923]
- Memoirs: auto-sale follows the sub numbers you chose, a boosted sale reports its real quantity, and enhancing to a milestone strengthens the abilities a memoir already has. [01376923]
- Arena: your profile rank matches the leaderboard when points are tied, and battle history keeps the opponent's force and costumes. [01376923]
- Decks keep each character's saved force when you rearrange a deck or copy a loadout. [01376923]
- Quests: a result is refused when its save fails instead of being lost quietly. Replays from the World Map keep your selected party and map position, and the field checkpoint after a story battle is kept. [01376923]
- Events: a login stamp is saved with its gift, so the same day's reward is not paid twice. Event achievements check the difficulty you played and, for City of Discontent and A Distant Peak, the event and quest. Progress not yet paid is checked again; rewards already collected stay. [01376923]
- Mods › **Hard enemies** keeps the original enemy stats in main-story fights where the game gives you the party, such as Dimos's battle in Chapter 3-1. An install with the multiplier on rebuilds its game data once on the next start. [01376923]
- Pod Programs: the item, costume, weapon and memoir editors show the new counts after a change without reloading, Upgrade Manager counts come from one reading of the save, the Gift list loads in batches, and a backup appears in the list only once it is complete. [01376923]
- Pod Programs: fixed Calendar search and jumping with an imported original, Story Jump results that could belong to another quest, and Summon rates restoring its defaults from an incomplete form. Players you saved can be chosen before their next sign-in. [01376923]
- The Archive, the Calendar page, Deck Builder and the game's menus read less on each visit: unchanged data is reused, Records and Schedule load a tab at a time, and menu badges no longer re-read the whole save. Archive search uses an index where the device's SQLite has FTS5; Android's does not and keeps the previous search. [01376923] [3712dbb3]
- Android, Global game: the enhancement screen's EXP preview counts from the level the item will reach, the Friends list refreshes after you add a recommended player, and Hidden Stories opens a season at its first row. Not in the Japanese game or on iOS yet. [a58396b9]

## 1.12.28 (2026-11-29)

- Linux builds from the web builder now open the **Bunker** in the game with Ctrl+B, as on Windows, with Pod Programs, the Archive and Options. This needs reincomp 0.4.0, which the builder uses once it is published. [83b8f16f]
- The Linux download now includes your original master data beside the patched one (about 8 MB more), so the Content Patcher works on Linux and **Update and restart** can update a Linux install in place. Linux installs made before this release still update by building again in the web builder. [83b8f16f]

## 1.12.27 (2026-11-26)

- Original calendar: **Daily Quests** are in Subquests from a loop's first week. They were missing for the first 11 weeks (until the calendar reached 13 October 2021), because the game data of those weeks dated them in a way the calendar took for a placeholder. A calendar in use rebuilds its game data on the next start; there is no need to restart the calendar. [65406d28]

## 1.12.26 (2026-11-26)

- iPhone and iPad: fixed "Failed to connect" after the game had been in the background for a few minutes. iOS can close the server's connections while the app is suspended. The game now checks them each time it returns and restarts Lunar Tear when they no longer answer. [48ee967c]
- iPhone and iPad: fixed a crash that could happen with **Upscaling** set to MetalFX when the game changed its drawing size, for example just after logging in. [60f9f3f8]
- 1.12.25 was not released.

## 1.12.24 (2026-11-25)

- Lunar Tear's license in the app (`LUNAR_TEAR_LICENSE.txt`) again names its author, Ilya Groshev. 1.12.22 and 1.12.23 shipped Bunker's own license under that name by mistake. Android corrects it on the next update. iOS corrects it with this release's framework.

## 1.12.23 (2026-11-23)

- **Export logs** on Android and iOS now saves a ZIP with Lunar Tear, launcher, and Pod Programs diagnostics. Android includes the app’s recent logcat output when available. iOS includes logs written under Library/Logs.
- Fixed a case where an old server crash could appear again after restarting.

## 1.12.22 (2026-11-23)

- The Bunker project license now credits veritr1x. Bundled projects retain their own license notices.

## 1.12.21 (2026-11-23)

- The Windows web builder publishes the reincomp player version alongside the Bunker version so the game can identify its own updates. Windows builds display both versions in the builder.
- Spaced the calendar buttons away from the loop meter and fixed the short header rule in Pod Programs.

## 1.12.20 (2026-11-23)

- Android and iOS now use the same Xbox and PlayStation controls as reincomp. Move in 2D and 3D scenes with the left stick or D-pad. Use the right stick to move the cursor, then press A or Cross to tap, or hold it while moving the cursor to drag.
- Press B or Circle to go back, or Y or Triangle to activate a visible Skip button. Xbox View (Select/Back) and PlayStation Options open and close the Bunker launcher during play.

## 1.12.19 (2026-11-23)

- The native Windows player advances through the first two Chapter 1 weapon memories. Their opening movies, dialogue and interaction prompts now appear.
- Windows setup offers native file selection and Deploy when WebView2 is unavailable, including on Wine and Proton. First-run asset preparation also works on older Wine versions.
- In the Windows game, use **Ctrl+B → Options → Stop Lunar Tear** to close the game and server. From the reopened launcher, import an emulator's `game.db` or a Bunker backup ZIP, then deploy again.

## 1.12.18 (2026-11-22)

- The Archive keeps its Close button visible in compact and wide layouts, including in the Windows player.
- The Windows Deck Builder displays character portraits and equipment images.
- The web builder lists Apple silicon Macs alongside iPhone and iPad. All three use the IPA.

## 1.12.17 (2026-11-22)

- Pod Programs keeps **Close** visible across desktop window sizes. It takes you back to Bunker from both portrait and landscape windows.
- The native Windows game restores its previous window size and fits the game view on launch. Installation folders can contain spaces.
- Use WASD to move, the right stick to aim the cursor, and Xbox A or PlayStation Cross to tap. Space, Xbox Y, or PlayStation Triangle activates Skip when available. Ctrl+B, Xbox View (Select/Back), and PlayStation Options open and close the Bunker launcher during play.
- The Windows updater handles Edge restarting its browser process during a build. If an older updater reports that the build did not finish, use the Windows web builder to get this version.

## 1.12.16 (2026-11-21)

- Windows players can update and restart from Bunker's launcher. Enable automatic installation in Options, or choose **Check for updates**. The first build with the updater comes from the web builder. Later updates reuse the installed APK and master data and keep saves, resources and settings.
- Fixed taps and clicks after resizing the Windows game window and added spacing above **Close** in the game files dialog.

## 1.12.15 (2026-11-21)

- Android and iOS now use the Windows in-game Bunker emblem's size, colors and spacing next to Notices.
- The Windows web builder includes the fix for a summon freeze after the second reward of a ten-pull.

## 1.12.14 (2026-11-18)

Nine event summons that were missing are on the Event tab, among them the
SINoALICE crossover's (Puppets Parrah-Noya and its Vol. 2) and the Crossover
Commemoration summons, so those events' tickets can be spent.

## 2026-11-18 (after 1.12.13)

### Summons
- Nine event summons that were missing are on the Event tab, so their
  events' tickets can be spent:
  - Variation: Puppets Parrah-Noya, the SINoALICE crossover: its summon
    and Vol. 2 (from a week in) in the first run, and the rerun's summon.
  - The Crossover Commemoration and Resurrected Crossover Commemoration
    summons, open with their once-per-day quests.
  - Nelgel the Netherfiend Vol. 2 and Vol. 3, and Tempestuous Armed
    Aberration Vol. 2, each from the day it was added.
  - Blazing Resentful Witch's first-run summon; its rerun's summon now
    opens in the rerun only.
- Their main prizes are the ones the notices name; the rest of each box,
  and all of the two Commemoration boxes, follows a box from the same era.

## 1.12.13 (2026-11-18)

Deck Builder on a save nobody has played yet says so, instead of failing with
an error and then stopping and starting the server over and over.

## 2026-11-18 (after 1.12.12)

### Pod Programs
- Deck Builder on a save nobody has played yet (no costume to build from)
  says so, instead of showing "'NoneType' object is not iterable". The page
  also stops after a refused preparation: it used to ask again without end,
  and each try stopped and started the server.

## 1.12.12 (2026-11-18)

bunker-server no longer refuses a save made by another version: it takes the
snapshot before an update itself, so updating the server on a computer keeps
the save. Nothing changes on a phone.

## 2026-11-18 (after 1.12.11)

### Server on a computer
- Fixed: bunker-server refused a save made by another version ("no snapshot
  folder set"), so updating the server locked a player out of their save. It
  now takes the snapshot before an update, as a phone does, into `backups`
  inside the save folder; `-backups` names another folder. [8af368a]

## 1.12.11 (2026-11-18)

bunker-server can now set a computer up by itself: `import` puts the resource
dump and master data in place, and `saves export` and `saves import` move a
save between a phone and a computer. Pod Programs can be served on a computer
through a new loopback control endpoint; editing a save that way is untried.
Nothing changes on a phone.

## 2026-11-18 (after 1.12.10)

### Server on a computer
- New: `bunker-server import` puts the game files in place, as the launcher
  on a phone does: `-dump` takes the resource dump (`.7z` or `.zip`) and
  `-master` the master data. The dump is extracted beside the current files
  and swapped in only when it is complete, and progress is printed as JSON
  lines.
- New: `bunker-server saves export` and `saves import` write and restore a
  save backup in the app's own format, so a save moves between a phone and a
  computer either way.
- New: `-control` serves a loopback endpoint for Pod Programs beside the
  server: save edits with the server's own code, and stopping and starting
  the server around a change. It wants a token from `BUNKER_CONTROL_TOKEN`.
- New: `desktop_runtime.py` serves Pod Programs on a computer, through that
  endpoint. Its pages load; editing a save through it has not been tried yet. [9e279db]

## 1.12.10 (2026-11-17)

With the Original calendar the world map opens again instead of hanging the
game. 19 missions that could never complete now count: the Sun/Moon chapters
on Normal, Record: The Wishing Space, and the Mama's Exciting Festival summons.
The release also carries bunker-server, the server as one program for Windows,
Linux and macOS.

## 2026-11-17 (after 1.12.9)

### Missions
- 19 missions that could never complete now count: the twelve "Clear The
  Sun/Moon … on Normal" missions, the five Record: The Wishing Space event
  missions, and the two Mama's Exciting Festival summon missions (draws on
  that festival's own summon). Their rules are written by hand, since their
  names don't say enough for the generated ones.

### Server
- bunker-server: the Lunar Tear server as one program for Windows, Linux and
  macOS (x86-64 and ARM64), for a game that runs on the computer itself. It
  starts the same three loopback services from a save folder and a game files
  folder; the release builds it for all six targets. [f6e69da]

### Game fixes
- With the Original calendar the world map no longer hangs the game when it
  opens. The game keeps every map gimmick schedule that hasn't ended, in room
  for 1024; the calendar moves the game's schedules into the coming years, so
  1638 were still to come, the map's gimmick data stopped loading partway and
  the map looped forever on a chain it couldn't finish. Android and iOS now
  give each of the map's gimmick tables room for 4096.

## 1.12.9 (2026-11-17)

Quests drop more than their screen shows, as in the live game: the materials
an item's location list names for them, the rest of the memoir sets they
show, and in memory dungeons the 3★ and 4★ versions. Drop Rate+ items, quest
bonus characters' extra EXP and costume collection bonuses now work. Chapter
and event summons hold every material the game lists for them. Web builder:
an experimental Custom name builds a second copy that installs beside the
first.

## 2026-11-17 (after 1.12.8)

### Web builder
- Experimental Custom name: an App ID and a name for a second copy, which
  installs beside the one you have with its own saves and game files. The page
  checks the ID for the chosen platform as you type, and the build checks it
  again; a second copy on the first copy's ports builds with a warning that only
  one can run at a time. On Android every name tied to the package moves with
  it (providers, the push permission, the link host), the name shows under the
  icon, and in-app updates keep both. On iOS the IPA gets the bundle ID and
  name; sign it with the same ID.

### Quests
- Quests drop more than their screen shows, as in the live game. Each clear
  can also drop the materials an item's location list names for that quest:
  Supreme Adoration, Polycrystal of Thought, Light of Memory and Wish
  Fragments in Dark Memory, enhancement materials and weapon parts in daily
  and character quests, Karma Stones, and Slab Fragments where the slab drops
  didn't reach. A quest that shows one or two pieces of a memoir set can now
  drop the rest of the set at the same rarity. The live game's rates were
  never published, so these are estimates: rarer items drop less often. Drop
  campaigns raise them too.
- The memoirs an event chapter's screen shows complete as sets too: its
  quests can drop the other pieces at the same rarity.
- Memory dungeons sometimes drop the 3★ and 4★ versions of the memoir sets
  their quests show, rarer for each step up. Every memoir the game's drop
  data holds can now be had.

### Bonuses
- Drop Rate+ important items now work (the weekday quest, memory dungeon and
  Dark Memory ones the Item Editor can give). Bunker always grants the drops
  a quest shows, so a rate boost raises how many you get instead: the extra
  drops roll that much more often, and each shown drop has that chance of an
  extra copy (+100% gives one extra every clear). Drop Rate+ and ++ add up,
  as the game data has them.
- A quest's bonus characters earn their extra character EXP ("Character EXP
  +50%") when they are in the deck.
- Costume collection bonuses work on the main story, at every difficulty
  and in story replays, skips included. Owning every costume of a set
  unlocks its bonus, which grows each time all of them ascend: costume EXP
  on the chapters it names, or gold or drop rate across the story. The
  amounts are read as percentages; the game screen that lists them isn't in
  this version to check against. Like other content that was limited-time,
  the 2021 drop-rate and gold bonuses stay on; with the Original calendar
  they come and go each loop on the weeks they ran in 2021.

### Summons
- Chapter summon boxes hold every material the game lists for them, counted
  by rarity like the rest of the box, so the boxes are bigger. A box already
  drawn from this month gains the new items at once; the monthly refill
  starts it fresh.
- Each level of an event summon also draws the materials the game lists for
  it, beside the box, rarer ones less often; the box and the draws it takes
  to level up are unchanged. The details page lists them under each level.

## 1.12.8 (2026-11-17)

With the Original calendar, each earlier run of a rerun event plays its own
copies of its quests: the list of drops before a quest shows the medal that run
pays and its exchange takes, and clears carry over between runs as the live
game's reruns did. Mama's News no longer shows pink pages to returning players.
Pod Programs: Set beside Grant in the Item Editor, a tab strip that keeps its
place, and tabs that open while Deck Builder prepares.

## 2026-11-17 (after 1.12.7)

### Calendar
- Each earlier run of a rerun event plays its own copies of its quests, so the
  list of drops before a quest shows that run's medal, the one it pays and its
  exchange takes: Stronghold of Desolation's first run listed the rerun's medal
  and paid its own. Clears carry over between a quest and its copies, as the
  live game's reruns did ("Quest clear status from previous runs will be carried
  over"): clear counts, first-clear rewards, quest missions and unlocks. Clears
  in saves made before this show in every run. 33 runs, 1,048 quests.
- Each run plays the quests it had, in its own order: two quests the final game
  data dropped from their events are back (Sunset Port's 2022 run and the
  FFXIV crossover, EX Hard). scripts/check_run_quests.py checks every run's
  quests, drops, medals and unlocks against the game data. Calendars in use
  rebuild (data version 8).

## 2026-11-16 (after 1.12.7)

### Pod Programs
- Item Editor: every amount (gems, consumables, materials) has Set beside
  Grant. Grant adds the amount; Set makes it the count held, up or down (0
  empties it). The save is backed up first, as for a grant.
- The tab strip keeps its place from page to page, and the open tab is always
  in view: on a phone it started from the first tab on every page.
- Deck Builder: a tab tapped while it prepares its pieces now opens. The page's
  reload once they were ready cancelled the tap.

### Game
- Mama's News showed two pink pages to returning players in English and
  Korean: the 2021 welcome-back pages, which the Original calendar restores,
  survive only in Japanese. The first is rebuilt with the game's own English
  "Welcome Back / Campaign" lettering (scripts/recreate_promotions.py, notice
  pack 8); the second, the gifts, has no text and is the Japanese image. The
  three Japanese-only gaps (global events' pages) take the English images.

## 1.12.7 (2026-11-15)

On Android, typing in Pod Programs and the Archive works again: tapping a
field such as Item Editor's +amount or Filter no longer closes the keyboard at
once.

## 2026-11-15 (after 1.12.5)

### Pod Programs
- On Android, tapping a field (Item Editor's +amount and Filter, and the
  others) opened the keyboard and closed it at once, so nothing could be
  typed. The keyboard shortens the page, and an upright phone with its
  keyboard open is wider than tall, so the page took itself for a phone on its
  side: it moved into its side-column layout, which moved the field and closed
  the keyboard. A phone on its side now also needs a page at least 560px
  wide, which no upright phone has. The Archive's search fields had the same
  fault. [414b789]

## 1.12.5 (2026-11-14)

The sign-off is split: the Bunker's main page and the web builder close with
"End of transmission // Glory to mankind", Pod Programs and the Archive with
"Operator link // Standing by". The web builder's headline reads "Relive NieR
Re[in]carnation".

## 2026-11-14 (after 1.12.4)

### Bunker menu
- The sign-off is split: the Bunker's main page closes with "End of
  transmission // Glory to mankind", and Pod Programs and the Archive with
  "Operator link // Standing by". The web builder closes as the main page does.

### Web builder
- The headline reads "Relive NieR Re[in]carnation".

## 1.12.4 (2026-11-14)

Android updates to 1.12.3 failed with "Unexpected file in the notice pack":
notice pack 6 kept the recreated banner where Android launchers do not accept
files. Notice pack 7 moves it; releases now check the pack as Android
launchers do. iPhone and iPad updates were not affected.

## 2026-11-14 (after 1.12.3)

### Releases
- Android launchers check every file of the notice pack they update with and
  accept only `notices.json`, `img/*.webp` and `web/`. Notice pack 6 kept the
  recreated Garden of Benediction banner at `banners/`, so every Android update
  to 1.12.3 stopped with "Unexpected file in the notice pack", and the web
  builder's Android builds failed the same way. Notice pack 7 keeps it at
  `web/bunker/banners/` (the server still reads pack 6's place), which every
  Android launcher since 1.4 accepts, and a release now refuses a pack they
  would refuse. iPhone and iPad updates take the pack whole and were not
  affected.

## 1.12.3 (2026-11-14)

Each event run shows its own banner, and home-screen banners open their notice.
With the Original calendar, first runs no longer show their rerun's
"Resurrected" banner (59 runs of 34 events; Record: Garden of Benediction's
2021 banner is recreated, as no copy survives). Home-screen banners from July
2021 to August 2022 that opened "This notice isn't available." open notices
rebuilt from the game data in the official notices' layout and wording, with
the event's characters, weapons and resonant weapons. Notice pack 6 carries
them; releases now list a single notice pack.

## 2026-11-14 (after 1.12.2)

### Calendar
- With the Original calendar, each event run shows the banner it had. The game
  data keeps only the last run's banner, which for a rerun usually says
  "Resurrected", so first runs showed it too (Record: Sunset Port, Record: The
  Cage of Reincarnation and others). 59 runs of 34 events, including the Abyss
  Tower runs, now show their own, read from the weekly game data of each run
  (`scripts/event_banners.py`, `event_banners.json`). A run whose banner is
  missing from the game files in any language keeps the last one.
- Record: Garden of Benediction's first run (August 2021) shows a recreated
  banner, 900. The live game redrew its banner for the January 2022 rerun
  under the same number, and no game file or archive kept the 2021 one. The
  recreation is the redrawn banner with its "Resurrected Event Quests" line
  replaced by Record: Sunset Port's "Event Quests" line of the same time
  (`scripts/recreate_banners.py`; Japanese was never redrawn and keeps its own).
  The notice pack carries the image; Bunker's server builds the banner's files
  from the player's own game files, with the home screen's 2021 strip, which
  was never redrawn either.

### Notices
- With the Original calendar, home-screen banners from July 2021 to August
  2022 opened "This notice isn't available.": the notice pack has few
  announcements from then, and the banners' notice numbers were reused later
  (one opened Seat of Shadow's from The Cage of Reincarnation's banner). Each
  of these 83 banners now opens a notice of its own, rebuilt from the game
  data in the layout and wording of the official notices of its kind: an
  event's duration, medal and exchange, the exchange's character and weapon
  with their stats, skills and abilities at maximum level, and its resonant
  weapons with their extra medals by ascension. The facts were checked against
  the official notices that survive (`scripts/check_event_notices.py`).
  Notice pack 6 carries them
  (`scripts/build_event_notices.py`).

### Releases
- A release lists one notice pack, for launchers from 1.4 on. Launchers before
  1.4 accepted only part of it, so releases carried a second, smaller copy;
  they now update without it and keep the notices they have.

## 1.12.2 (2026-11-14)

Auto deploy on iPhone and iPad. ⋮ → Auto deploy works as on Android: when turned
off, the Bunker opens at each launch until you tap Deploy.

## 2026-11-14 (after 1.12.1)

### Bunker menu
- Auto deploy on iPhone and iPad, in the ⋮ menu under Lunar Tear: on (the
  default), the game opens with the Bunker hidden, as before; off, the Bunker
  opens over the game at each launch until you tap Deploy. Lunar Tear starts
  with the app either way, since it must be up before the game starts.

## 1.12.1 (2026-11-14)

Battle mods in the Arena, and game files from a link. Arena battles have a
**MODS** button that opens **BATTLE MODS**, the game's own dialog, with No
death, One hit and Zero cooldown: each applies at once, mid-battle too, and the
choices are kept. Pod Programs › Players sets a player's Arena points. The game
files can come straight from a link to the resource dump, downloading only what
the game uses, and game files built for the other platform are refused.
(1.12.0 was tagged, but its build stopped at the tests before anything was
published; 1.12.1 is that release.)

## 2026-11-14

### Development
- The release and web builder tests install python-multipart and httpx, which
  Pod Programs' form pages and their test client need: the Arena points page's
  tests could not run without them, and 1.12.0's build stopped there.

## 2026-11-13

### Arena
- **Battle mods**: Arena battles have a **MODS** button beside fast-forward. It
  opens **BATTLE MODS**, the game's own dialog, with **No death** (your
  characters' HP is raised out of reach, and their own comes back when it is
  switched off), **One hit** (opponents are held at 1 HP) and **Zero
  cooldown** (your active skills stay ready). Each applies at once, mid-battle
  too, and the battle pauses while the dialog is open. The choices are kept in
  `battle_mods.conf` beside the saves, for later battles and after a restart.
  Quests and every other battle are left as they are. No game code is changed:
  the mods work through the game's own battle data, on Android and iOS alike.
- **Pod Programs › Players › Arena points**: set a player's Arena points, 0 to
  999,999 (52,000 is rank 1). The save enters the current Arena season first, so the
  points stay on the next Arena visit, and a snapshot is taken before each
  change. The points earn the week's and season's rewards like any others.

## 2026-11-11

### Game files
- **Choose → Link to the archive (download)** on iPhone, iPad and Android, and
  a link at the Windows/Linux setup program's game-files prompt (or as its
  argument). Paste a link to the resource dump's `.7z` or `.zip` (a direct link
  to a server that can send part of a file, or a Google Drive or Mega file link). Bunker
  reads the archive in place over the network and downloads only the blocks
  holding revision 0. The archive is never stored.
- The free space is checked before anything is downloaded. Archive imports
  from a file get the same check.
- A link download that stops keeps its finished blocks. Choosing the same link
  again continues from them. The launcher shows how much is kept, and
  choosing any other source discards it.
- Bunker names no source for the game files; bring your own link.
- Game files built for the other platform are refused as they start to
  unpack, from a link or a file: the iOS game cannot load the Android dump's
  bundles (it hung loading at 60%), nor Android the iOS ones. The setup
  program refuses the iOS dump the same way.

## 2026-11-10 (after 1.11.0)

### Development
- The release build's iOS packaging tests install fontTools for the font
  test, and accept Austrian German numbers grouped with "." as macOS 26's
  CLDR data writes them (the first 1.11.0 build failed on both; the tag was
  moved to the fix before anything was published). [70994b2]

## 1.11.0 (2026-11-10)

Play in your own language. The game, its master data and Bunker's own screens
can be translated: menus, items, missions, the story, Mama's lines, Pod
Programs, the Archive, both launchers and the pages Bunker shows inside the
game. Choose a language in Pod Programs › Language and keep the game set to
English; the game's fonts now show Polish, Czech, Turkish, Vietnamese,
Cyrillic, Greek and Simplified Chinese. No language ships yet: translations
come from the community by pull request ([Contributing a translation](CONTRIBUTING.md)).
The calendar has a Next day button, and every Android build, local or from
the web builder, is signed with the same public key.

## 2026-11-10 (after 1.10.5)

### Translations
- Language packs: the game's own text (menus, items, missions, quests, the
  story, the Library), master data text (Mama's shop lines, cut-ins, gift
  messages, panel mission titles) and Bunker's words, in one file a player
  loads in Pod Programs › Language. The server builds the game's translated
  text and serves it in place of the English; master data texts are written
  into the game data and taken out again for English. A pack replaces English
  only: a Japanese or Korean client is unchanged. [2e311be]
- Bunker's own screens speak the chosen language: Pod Programs, the Archive,
  the Android and iOS launchers and their menus, and the pages the server
  shows inside the game (summon details, Rates, the notices' tabs and labels,
  panel mission sheets). Plural forms and numbers follow the language's
  rules; the NieR flavour lines stay in English. [2e311be]
- The game's fonts gain the letters of Latin languages (Polish, Czech,
  Turkish, Vietnamese…), Cyrillic, Greek and Simplified Chinese.
- Translations live in `translations/` and come by pull request, checked
  automatically; `CONTRIBUTING.md` guides translators through it. Two small
  examples, not shipped: Brazilian Portuguese and Simplified Chinese.

### Original calendar
- Next day, beside Jump to: moves the calendar one whole day and starts a new
  day (the daily reset) in one tap. With the calendar on, the separate New
  day panel is gone. [579f90a]
- Daily missions from a loop's first week. The first daily set (missions
  21-26) ran from launch, but the game data of those weeks dated it
  2000-01-02 to 9999, which the calendar's history took for a placeholder:
  weeks 1 to 7 had no daily missions, and from week 9 the set stayed open
  for good, beside the sets that replaced it. It now runs from launch to 24
  November 2021, when missions 31-36 take over. A calendar in use rebuilds
  its game data on the next start.

### Android
- Every build is signed with the public Bunker key, as the web builder signs:
  a command-line build installs over a web build and the other way round,
  keeps its data and can update itself. Builds no longer make a local key;
  to move from one made before (`inputs/lunar-local.keystore`), back up the
  save, uninstall, install and import it. [29ddd01]
- The launcher: Pod Programs' "i" sits beside its heading. [6cc115b]
- The build works with the latest JDK: Java is compiled with a JDK 21
  toolchain that Gradle finds or downloads. [df9f0ff]

### iPhone and iPad
- The launcher's CHOOSE keeps its whole word in every language: when it and
  the game files chip don't fit side by side, it goes under the chip.
  [95a6340]

## 1.10.5 (2026-11-09)

The game opens straight onto a TV properly, can keep its shape there with
black bars, and updates made in the game now use the new version's updater.
Opened onto an external display, the game was a small upright picture in the
middle of its window; it now fills it. Pod Programs › Display can keep the
game's shape in a resized window or on a TV. The update panel keeps its
buttons in order and hides them while an update is built, and an exported
log says how the app was used and why it last stopped.

## 2026-11-09 (after 1.10.4)

### iPhone and iPad
- Opened straight onto an external display such as a TV, the game was small
  and upright in the middle of its window, or its top-left quarter on
  screen: Unity made its window the size of the iPad's screen. The window
  now fills the display and the game draws in landscape. [0ffa133]
- Pod Programs › Display › "In a resized window or on a TV": the picture
  can keep the game's shape with black bars beside it, instead of being
  stretched (still the default). [253de67]
- An update made in the game is built by the new version's updater, from
  its download, so a fix to the updater reaches the update that brings it
  (the installed one is used when a release has none). [fb2dbb3]
- The update panel: LATER no longer shrinks to nothing while an update is
  built, and no buttons show once it has started. [fb2dbb3]
- Export Lunar Tear log has "[App]" lines: how the last run ended (closed,
  in the background, or in use: a crash or iOS stopping it), the app going
  to the background and back, memory warnings, the device getting hot,
  external displays, and each step of an update. [fb2dbb3]
- With Stage Manager or windowed apps the game turns with the iPad, upright
  included: iPadOS lets a resizable app neither keep nor ask for an
  orientation. This has been so since 1.10.3.

### Development
- `scripts/release.py` makes a release: it checks main, the version and the
  changelog, runs the unit tests, commits, tags and pushes. CI and it run one
  test list, `scripts/unit_tests.sh`, which now includes Deck Builder's page in
  a headless browser. [fb2dbb3]
- CI keeps its tools in caches and retries downloads, so GitHub's and
  Google's occasional 504s no longer fail a release; its actions run on
  Node 24. [93cb772]

## 1.10.4 (2026-11-09)

The iPad game on a TV fills its window again, and Deck Builder keeps loading
decks on a big screen. With upscaling on, a window resized or moved to an
external display could show the picture in a corner, or offset, with the rest
black; the upscaler now follows the window. The picture keeps the game's own
shape (1.10.3 gave it the window's, and in an upright window the game broke).
An exported log now shows the display settings and what the window and the
upscaler did.

## 2026-11-09 (after 1.10.3)

### iPhone and iPad
- With upscaling on (Pod Programs › Display), a window resized or moved to an
  external display could show the game's picture in its top-left corner, or
  offset, with the rest black. The upscaler now follows the window's size each
  frame. [f9914c6]
- The picture keeps the game's own shape again, stretched to the window, as
  before 1.10.3. 1.10.3 gave it the window's shape (16:9 on a TV); in an
  upright Stage Manager window that made the game's screen upright, and the
  game broke. [f9914c6]
- Export Lunar Tear log shows the display: the Display settings, the screen
  and the window's size once it settles, the display's mode, the size the
  game draws at and the size the upscaler writes, as "[Display]" lines.
  [f9914c6]

### Pod Programs
- Deck Builder: on a screen tall enough for the first six decks (an iPad, a
  TV) the list stopped there with "Scroll for more" and nothing to scroll; it
  now loads more while the end of the list is in view. In Filters, tapping a
  character no longer loads every portrait again. [28c7145]

## 1.10.3 (2026-11-09)

The iPad game on a TV, and updates in the game work again. With Stage
Manager the game's window can be resized and moved to an external display,
and its picture takes the window's shape: 16:9 on a TV instead of the iPad's
shape stretched. An update made in the game no longer stops with "ZIP does
not support timestamps before 1980", and the Bunker menu keeps its layout
while an update is offered. With the Original calendar, limited-time packs
open on what opened them, one player at a time, and an event that reran
replays each run with its own medals and exchange.

## 2026-11-09 (after 1.10.1)

### Calendar
- Limited-time packs open as they did, one player at a time. With the
  Original calendar every pack (Jumpstart, the chapter completion packs,
  The Sun and The Moon packs at each difficulty, the Overture packs) opened
  on the loop's first day for about two years, because the 1.10.1 fix sent them for their whole
  sale period. Now each opens when the player does what
  opened it, while the calendar has it on sale, for its own hours, once:
  a completion pack on clearing its chapter at its difficulty (72 hours;
  the Overtures 24), at the next login for a chapter cleared before, as the
  notices said; a Jumpstart pack on finishing the chapter 2 loadout tutorial
  (48 hours, 24 from 30 March 2023); the Ch. 6 pack from 1 November 2021
  (notice 140). The Mythic Slab Material Pack opening when Mythic Slabs
  unlock is a guess. Triggers and hours come from the packs' own texts and
  chapter names. With everything open every pack stays open. [f66af2d]
- An event that reran replays each run as it was. Its quests drop that
  run's own medal, its quest bonuses pay it, its page shows it and its
  Exchange button opens that run's exchange; a run shows only the quests it
  had (later reruns added up to six). The final game data keeps the last run
  only, so every replayed run dropped the last run's medals while the
  earlier runs' exchanges, taking medals nothing dropped, opened beside the
  last run's, which stayed open from the first run to the last: two
  Automata Medal Exchanges on a new calendar. 29 events, 33 runs,
  read from the game data published during each run
  (scripts/event_runs.py, event_runs.json). Coffin of Repose, Path of
  Longing and Rhythm's Citadel ran once, in 2021, but their quests were later
  switched to medals for reruns that never ran on Global (exchanges 6025 and
  6030 were never dated): their only run had an exchange taking a medal
  nothing dropped. They drop their 2021 medals again. Garden of Benediction's 2021 run
  had its drops and its exchange's link rewritten for the January 2022 run;
  both come from the 2021 data. Bonuses that paid a medal whose exchange had
  already closed (a reused bonus effect in four runs from late 2022) are left
  out. The result screen still names the last run's bonus medals: the game
  works them out from its own data. Calendars in use rebuild their data
  (data version 4, view copy 5). [3a420c0]

### iPhone and iPad
- On an iPad with Stage Manager the game's window can be resized, and moved
  to an external display and made full screen there; it was a fixed window
  in the iPad's own shape, even on a 16:9 TV. The game's picture takes the
  window's shape (it drew in the iPad's shape and was stretched): at 1080 on
  a 16:9 display it is 1920×1080. An app updated in place gets this too.
  Without a pointer, a window on an external display opens small. [a8671e8]
- An update made in the game no longer fails with "ZIP does not support
  timestamps before 1980". The updater dated the files it changes
  (Info.plist, the Unity settings, UnityFramework) 1980-01-01 00:00, and
  IPAs built or signed on a Mac dated every file that way; installed, they read as
  1979 in a time zone further west, and the next update refused them. The
  updater now sets their date and treats older dates as 1980, and IPAs built or
  signed on a Mac keep each file's date. An app updated in the game before
  this needs one install with the web builder (same bundle ID, so the save
  stays); the update after that works. [7753994]
- The Bunker menu no longer shrinks to a narrow column while an update the
  game can make is offered (CHANGE past its border, the status chips cut
  off). [60a6c42]

## 1.10.1 (2026-11-09)

Story Jump and stronger Force decks. Pod Programs' Story Jump brings a save
forward to the start of any main-story chapter, or a quest in one, with the
characters and rewards the story gives on the way. Deck Builder's memoirs
are built to the original game's limits, the Force list has its own memoirs
and karma, and Subjugation is simulated as the game plays it. Subjugation
scores are counted as the game counted them, and fixes from the Lunar Tear
forks bring back the limited-sale banners and the Limited shop's packs, keep
dailies running after the calendar is turned off and clear first-day login
missions. Memoir Editor has a Game-legal only toggle.

## 2026-11-08 (after 1.10.0)

### Server
- Subjugation scores are counted as the game counted them. The base score
  is the total damage / 100 (it was the damage itself, so every score was
  100 times too high). The survival bonus
  depends on how many characters died over the run (+200% with none,
  +150%, +100%, +50%, then nothing from four), and the max-combo bonus
  has nine tiers (+20% from 6 up to +180% from 46); they were a flat
  +50% and three tiers. The old guide's damage-per-grade tables match this
  exactly. From the JCalandre/lunar-tear fork. High scores already saved
  are divided by 100 once, so new runs can beat them.
- The game gets every table it asks for when it loads the save. Three of
  Bunker's tables were sent empty there. One holds the limited-time
  offers' sale dates, so the game's "on sale for a limited time" banners
  never appeared, and with the Original calendar the Limited shop's 34
  packs didn't either (with everything open the game data keeps them in
  the shop). The other two are the beginner and comeback campaigns, which
  the game forgot after a restart. From the WoefulWolf and JCalandre forks.
- Turning the calendar off after a jump or a faster speed no longer freezes
  the daily things until the real date catches up. Times saved on the
  jumped-to day (logins, daily missions, login stamps, shop stock and
  refreshes, Subjugation dailies, guerrilla opens, the roulette, daily quest
  plays) move to the day before, and the Arena week to the current week.
  The login streak carries on. Found in the lovelyzy7 fork.
- Daily "Log in" missions clear on the day a player is created, and on a
  day such a mission opens after the first login. From the lovelyzy7 fork.
- Loading a map is lighter. The game sends one request per gimmick sequence
  as a map loads, and each loaded the whole save about five times and wrote
  it twice; now each adds its one row and sends the game that row. A save
  already holding 1000 sequences takes the old way. From the JCalandre fork.
- A memoir drop gives its count: under a drop-rate campaign the reward
  showed 2 memoirs and gave 1. From the JCalandre fork.
- 25 event chapters show three memoirs that none of their quests drop (the
  second and third series, and the first at a higher rarity than its
  quests'); they were random enemy drops whose tables never shipped. One
  clear in two now adds one of them at random. The chance is an estimate.
  The gap was found in the JCalandre fork.

### Pod Programs
- Deck Builder's All maxed builds every memoir at its fullest under the
  original game's rules: a sub stat's rolls stack, and the top sub stat
  reaches the guide's limits (25% crit rate, 36% crit damage, 12.5% HP,
  ATK or DEF, 72 agility). An attacker's memoir set carries crit rate
  +70% and crit damage +73% (it gave every sub stat one roll: 7.5% crit
  rate, 14% crit damage). The Force list has its own memoirs, built for
  the stats Force counts most: flat ATK and DEF mains with HP% at its
  top and ATK% and DEF% (twice the Force of the crit set), and its own
  karma, chosen for Force (written with the deck).
- Memoir Editor has a Game-legal only toggle. Off (the default), it
  writes whatever you enter, as before. On, Build a Set and Fix Slots
  make only memoirs the original game could: HP%, ATK%, DEF%, crit and
  agility sub stats, each once, none past its top and only one at it,
  with legal values filled in; the save editor refuses anything else. Characters are
  rank 10, as fully raised characters are (they were rank 1).
- The simulator hits as the game does: the client's own damage formula
  (DEF can at most halve a hit; a hit is at most 1,500,000), in place of
  a guess calibrated on one video hit; the same hit now comes out within
  7% of the video. All maxed was built again for these changes.
- Deck Builder's Subjugation damage is simulated as the game plays it on
  Auto, and checked against fights recorded on the emulator: a whole D5
  fight comes out within half again of the game's (it predicted five
  times too much). From the game client: two-minute waves; the boss's
  own skill AI (one skill at a time, with cast times; its main attack
  never targets a character it is weak against); the boss takes half
  damage from every element but its weakness; a knock-down stops the
  clock for 35 seconds and multiplies hits after the 1.5M cap; a wave
  without one hands its gauge to the next; weapon cooldowns at the game's
  pace; on Auto only weapon skills fire (never character or companion
  skills); units act one at a time in agility rounds, the boss's turn
  holding the rest. It picks main weapons that match the boss's weakness, the hardest-hitting
  first.
- **Story Jump** (Programs › Story Jump): bring a save forward to the
  start of a main-story chapter, or to a quest in one, without playing
  through what comes before. Each skipped quest is cleared as the server
  clears a quest the story moves past: its exp, gold and first-clear
  rewards once (the characters, weapons, companions, key items and gems
  the story gives), its missions marked clear without their rewards, no
  drops. The story tutorials before it are finished (the companion choice
  gives the first companion offered). Season 2 asks which route; a save
  already on one route stays on it. Forward only: chapters behind the save
  have no Jump. A preview lists what a jump will clear and give (only what
  the save gains), and every jump is backed up first; a refused jump leaves
  no backup. The game keeps running for a preview. With the Original
  calendar in its first loop the game data is built again, so the chapter
  jumped to is open. It opens for the player in use, and works with the
  Global and Japanese game data, whose stories are laid out the same. A
  companion already chosen in the tutorial is kept.

## 1.10.0 (2026-11-08)

Deck Builder, Gift and more mods. Pod Programs has a Deck Builder that
builds Arena, Loadout and Subjugation decks from what you own or with
everything maxed, explains every piece and writes the deck into your save;
All maxed is ranked from 3.2 million decks fought ahead of time. Gift sends
you anything the game can hold, to the in-game Gift Box. The mods add
unlimited daily plays, free skips, an EXP multiplier, friends from the story
and three challenges that pay a reward bonus, and Start a new day restarts
everything daily at once. Pod Programs fits a phone on its side and reads
the same on every page. With the calendar on, auto-repeat runs every
repeat again. Summons give the shards and medals their notices and art
name, at the prices they show.

## 2026-11-08 (after 1.9.0)

### Pod Programs
- **Deck Builder**: decks for the Arena (attack or defense) and for
  Subjugation, built from what you own (with up to a set number of pieces
  added) or with everything maxed. Each deck lists its characters, their
  weapons, companion, memoirs and debris, why each was picked, the game's
  exact Force and how often it wins. Filter by element, strategy, effects
  and characters to require or leave out, build against the general meta or
  an Arena opponent, and sort by best match, Force or fewest pieces to add.
  WRITE DECK opens a deck picker with your Arena and Loadout decks, each
  showing what it holds, and lists what the write replaces before you
  confirm; Save Data keeps a snapshot first. [0741446] [bcb9152] [9143370]
- All maxed ranks the best decks in a world where you own everything: all
  3,177,096 decks of the 280 playable costumes were fought ahead of time,
  each costume in the gear and karma that serve it best, against 50
  opponents (the experts' 23 meta decks and the 27 strongest decks). The list
  shows the numbers it was ranked by, so it reads in order and pages load at
  once; Sort Force uses each costume's loadout with the most Force. A
  costume you're missing lowers its character's stats, so a deck can do a
  little worse for you than shown. [3329806] [e3cde14] [97573c6] [abb2432]
- Explanations wait behind an ⓘ in portrait as in landscape: each page's
  intro beside its title, and longer notes beside what they explain.
  [438cb09]
- Every page uses one set of text sizes, at least 12 px, with form fields
  at 16 px so iPhone no longer zooms into them; owned rows are no longer
  faded, long names wrap instead of being cut off, buttons are easier to
  tap and the light theme has enough contrast. [5c0b0a4]
- On a phone on its side Pod Programs uses the whole screen: the title,
  Close and the tabs in a column on the left, each page's controls beside
  its content. [9950d37]

### Arena
- Computer players field real lineups with full loadouts from Deck
  Builder's deck table. The top 100 ranks field the strongest decks; below
  them, opponents scale to how strong your own Arena decks are, not only
  their Force. The table is written when you open Deck Builder; until then
  computer players are as before. [2335ebe] [a66ce12]

### Bunker menu
- Auto deploy, in the ⋮ menu: on (the default), opening Bunker starts Lunar
  Tear and the game as before; off, it opens on the launcher until you tap
  Deploy. Android. [b02fe24]

### Content
- With the calendar on, auto-repeat runs every repeat again. Since the
  calendar put back events that ran more than once, every subquest's
  auto-repeat stopped after one clear with "The quest period has ended":
  the copies sat out of order in the game data, and the game, which looks
  rows up by binary search, missed their chapters. A calendar in use
  rebuilds its data when this version first starts. [b5c4e8f]

## 2026-11-07 (after 1.9.0)

### Server
- Quests drop Slab Fragments again. Story quests drop Small Slab Fragment
  x1-3 and, one clear in two, Medium Slab Fragment x1; guerrilla quests and
  the dungeons (The Dynast's Memories and the other memories) drop Small
  Slab Fragment x1. The live game rolled these as random enemy drops whose
  tables never shipped, so no story quest dropped any and Small ones
  only came from missions, login bonuses and shops. Drop-rate campaigns
  and the mods' reward multiplier apply to them. The amounts are an
  estimate from the notices and the item's Location list.

### Mods
- The Mods page is in five groups: Quests, Items & shops, Summons, World
  and Challenges. Each one folds away, and the page remembers which.
  [27beb49] [1421a6d]
- New mods: Unlimited daily plays (daily-limited quests don't count their
  clears), Free skips (no skip tickets used) and an EXP multiplier (×1–×10
  for you, your characters and their costumes). [15e7587] Friends from the
  story: 2B, 9S, A2, Fio, Lars, Akeha, Noelle and 20 more join your friends,
  cheer every day and fight in the Arena, each leading with their own
  costume. They aren't written to your save, and they fill only the free
  places in your friend list (100). [feaa1cd]
- Challenges, for harder battles that pay more: Hard enemies (enemy HP,
  attack and defense ×1.5, ×2, ×3 or ×5; subjugation bosses stay), Weakness
  only (hits that aren't super-effective do half damage; the Arena stays)
  and Slow skills (your skills take 50% longer to come back). They change the
  game data, so the game goes back to its title screen to load them, and
  turning them off gives the game data back exactly. Each pays a reward
  bonus: ×2 to ×6 for Hard enemies, ×2 for the other two, multiplied, up to
  ×10, while the Quests, Items & shops and Summons mods are off. [b52580f]
  [5a3e55d] [5aa63c4]
- Presets: Comfort is the Comfort Mod's eight mods, as before; Everything
  turns on every mod but the challenges, with rewards and EXP ×10. [5aa63c4]

### Content
- Start a new day: everything daily starts over at once (quest plays,
  missions, shop restocks, free summons, cheers and the login bonus).
  Weekly limits and the calendar don't move. The game closes so it starts
  the day fresh; tap Deploy to play. The challenge bonus pauses until the
  next day. [0d18580] [2f54d36] [8c49603]

### Bunker menu
- The Bunker's own text, on Android and iPhone, says the same thing the
  same way. "Server" and "Tools" became Lunar Tear and Pod Programs, Play
  became Deploy, and "phone" became "device" where both apply. "Could
  not", "Unable to" and "Native call failed" became plain "Couldn't" and
  "didn't respond" messages that say what to do next. The help on both
  covers the same points in the same order, and the notification says the
  game goes to its title screen to load a change instead of closing.
  Copying an extracted folder on iPhone asks for 21 GB, as Android does.
  [d8bdde1]
- On a phone on its side, the whole Bunker fits on the screen. The
  Programs panel's bottom sat under the edge until you scrolled. [a96e90d]

## 2026-11-06 (after 1.9.0)

### Summons
- Banners give the shards and medals their notices and art name. Vol. 2
  and 3 of four summons and five shard summons (59, 123, 467, 471, 531001
  and 546) got the medal another summon has; 186, 194 and 405 take paid
  gems only; 554 is one free 10x; 600-605, 609 and 610 a free 10x every
  day. [a906ed5] Ten paid-only twins whose own notices name a shard get it.
  [b81b4df]
- Every summon in the Global and Japanese masters was checked against its
  notice and art: 17 more give their shard, among them the Healer & Support
  summons and their reruns, the May 2023 weekly summons, the DQX, Tale of
  Resistance and Never-Ending Adventure multi-steps and the free
  Hallowed Winter's Night 10x. The Healer & Support reruns offer the ★4
  weapons their exchange had when each began; the August 2023 one also
  listed February 2024's. [84e8758]
- With the calendar off, All content and Gacha shops open every
  summon-medal exchange. 135 of the 289 stayed closed (the weekly summons,
  Healer & Support, Tale of Resistance, Never-Ending Adventure and others),
  so their summons gave no shard and had no Exchange. Apply the preset again
  to get them. [d0641d4]
- Summons whose prices were the usual ones by default, checked against their
  art by eye (198 summons): the element summons (43, 52, 60, 85, 9000007) are
  a 10x for 1,500 paid gems; eight bonus summons (9000021 and others) a 10x
  for 2,000 gems, 5 or 20 times; 9000082 a free 10x once a day; 9002's 10x
  gives Advanced Handbook x2, 10 times. [a9c4d27]
- The draw buttons no longer show the price struck through beside itself
  ("300 300", "3000 3000"), as if every summon were on sale. [38629bd]

### Notices
- Reconstructed notices show the summon prices the server charges. Ten
  showed old prices (Summer[in]carnation and Pre-1.5-Year Anniversary
  summons as gems instead of paid gems only, multi-steps with the wrong
  steps). The notice pack is brought in line with the summon rules as it is
  fetched, so later price fixes reach the Notices screen too. [3ede598]

### Pod Programs
- **Gift**: send yourself anything the game can hold, from gems and summon
  tickets to characters, weapons, memoirs and debris, sorted by what each is
  for: Currency, Summoning, Character growth, Weapon growth, Collection and
  Everyday. It arrives in the game's own Gift Box as "From Bunker, with
  love." and is claimed there like any other gift; the game keeps running.
  [a6c5da2] A count above what can still be claimed is refused, not cut
  down, and debris you already own or that is already waiting can't be
  sent. [b250f00] The Item, Costume and Weapon editors say how many gifts
  are waiting. [52e6392]
  Game data without the gift text (made before this version, imported or
  restored) gets it with the first gift, which sends the game to its title
  screen once; there is nothing to apply first. [3650b8f] Gift is also on
  the Programs page. [da9e0fa] Choosing the Original calendar under Content
  now hides the presets, which are off while it runs. [662745f]
- Turning the calendar off and "Show original dates" close the game without
  asking; the "Close the game?" dialog is gone. Tap Deploy to start it again.
  [0ae30da]
- After the calendar's clock goes back (turned off after a jump, "Show
  original dates" on, a new loop with it on), the login bonus, Mama's News
  and the FREE badges show again from the next start. The game kept the
  jumped-to day as the last one it showed them, and turning the calendar off
  never cleared it. [0ae30da]

## 1.9.0 (2026-11-06)

Mods and changes that reach the running game. Pod Programs has a Mods
program: free stamina, stamina items as gold, premium tickets as gems,
shop items that never run out, Lost Items that give gems, quest rewards ×2
to ×10, no duplicate ★4 and summon medals traded for gems, each off until
you turn it on, with Original and Comfort presets (most from the Lunar Tear
Comfort Mod by NavHobbyDev, MIT). A change to the save, the players, the
master data or the calendar no longer closes the game: Lunar Tear restarts
around it and the game goes straight back to its title screen to load it.
The Bunker menu and Pod Programs fit a phone or tablet on its side, and on
an iPad held upright the menu turns upright too. Busy screens such as
Quests and Summons run faster at 60 and 120 fps. Coffin of Repose and
Rhythm's Citadel medals can be spent, and an edited save no longer drops
back to level 1.

## 2026-11-06 (after 1.8.4)

### Bunker menu
- Landscape on a phone: System on the left; Play and a Programs panel on
  the right, with Pod Programs and Archive as rows that say what each
  holds. Everything fits on one screen, Deploy included. A tablet on its
  side gets the same two columns with the full top bar; portrait is
  unchanged. [b538fa4] The same on iPhone and iPad. [91fc7bf]
- iOS: the Bunker menu, Pod Programs and the Archive turn upright with
  the device; the game stays on its side. On an iPad held upright the menu
  used to open in a window on its side. [4b3450f, a00d7af]

### Game
- The in-game Bunker button no longer slows busy screens. The game has two
  headers, and with one shared state the button looked its row up again
  and searched the whole interface for the counters every frame; on an
  iPad at 120 fps that took about a third of the main thread on Quests.
  [0c72350] It now looks only under the heads-up display. [88c928f]
- Above 30 fps, campaign badges ("Left: 999d") set their remaining time
  once a second instead of every frame; each update rebuilt the label and
  its layout, and open campaigns put a badge on many Subquests rows.
  [a90b04a]
- A header or campaign badge the game makes where a destroyed one was is
  set up as new instead of taking the destroyed one's state. [160582d]

### Pod Programs
- After a change beside the running game, the game goes back to its title
  screen at once instead of on its next call: its own "Returning to title
  screen." dialog shows as you return to it. During a battle it waits for the
  battle to end. Without that, the next call does it, as before. On Android
  and iPhone/iPad. [9fea028]
- A change that was refused, sent back with an error or changed nothing
  (choosing the player already in use) no longer sends the game to its
  title screen; Lunar Tear still starts again. [ea82989]
- Two changes in a row no longer close the game: the launcher's own check
  as Lunar Tear started again was taken for the game's next call and
  failed. [1c8737f]
- Android: when the save backup before a change fails and Lunar Tear then
  cannot start again, the game is closed instead of being left without a
  server. [ea82989]

### Server
- The desktop server's master data reload builds the tables derived from
  the master data again, as a restart does. [97135ff]
- Mods: a gift that arrives as something else (a premium ticket as gems) is
  checked against the limit of what arrives, not the ticket's. [4cd5f74]
  mods.json is looked at once a second at most instead of for every item
  granted; a change in Pod Programs is in use within a second. [1cd99ff]
- Coffin of Repose and Rhythm's Citadel medals can be spent. The events
  dropped medal variants (Coffin of Repose 53 and 54, Rhythm's Citadel 63,
  64 and 65) that their exchanges do not take; drops now arrive as the
  medal the exchange takes (22 and 29), and medals already held are turned
  into it, one for one. As in the Lunar Tear Comfort Mod by NavHobbyDev
  (MIT). [bc8f5ca]

### Mods
- Each mod's description no longer ends with when it applies ("From the
  next quest." and the like). [821b8cd]

## 2026-11-05 (after 1.8.4)

### Pod Programs
- Landscape on a phone: the top bar shrinks to one short line and the tabs
  move to a column on the left, so a page shows its content instead of a
  strip under the tabs. Tablets and unfolded phones keep the tabs on top;
  portrait is unchanged. On Android and iPhone. [851da47]

### Mods
- Pod Programs has a Mods program: changes to how the game plays, for the
  whole device, each off until you turn it on. Free stamina; stamina items
  that arrive as gold and premium summon tickets that arrive as free gems
  (items received from then on; items already held stay); shop items that
  restock daily, weekly or monthly never run out; Lost Items give 100 to
  1,000 free gems; quest drops and gold ×2 to ×10 (not Dark Memory quests,
  memoirs, costumes, weapons or limit-break materials); no duplicate ★4
  from a premium summon until you own every one; every 100 summon medals
  become 1,000 paid gems and 100 Mama Points in the gift box. Presets:
  Original (every mod off) and Comfort (every mod on, ×10). Changes apply
  without a restart, even while the game runs. Most mods come from the
  Lunar Tear Comfort Mod by NavHobbyDev (MIT). [2160919] [86aa0f4]

### Server
- The player level no longer falls back when exp is added to a save whose
  level is higher than its exp (a save edited to level 100 dropped to
  level 1 on its next quest). [ac954a3]

### Pod Programs
- Changes reach the running game without restarting it. Pod Programs opened
  beside the game no longer closes the game for a change to the save, the
  players, the master data or the calendar: Lunar Tear stops for the change,
  starts again, and the game's next call shows its own "Refresh / Process
  failed. Returning to title screen." dialog. OK returns to the title screen,
  and signing in again loads the change, with fresh master data when it
  changed. A battle or exploration result still in flight is kept. On Android
  and iPhone/iPad alike; only "Show original dates" and turning the calendar
  off still close the game, because the game reads them as it launches.
  [913f155]
- The Archive's index no longer fails with "unable to open database file"
  when the launcher builds it before the Archive has ever been opened.
  [c9e3d1f]

### Server
- Tables built from the master data are built again whenever Lunar Tear
  starts in the same process, so a server restarted after a master data
  change no longer mixes old and new data. [b607091]

## 1.8.4 (2026-11-04)

Arena seasons end. With Everything open, the seasons that share the latest
season's rewards take four-week turns; a season's final rank pays its season
reward and the next starts from 0 points. The Arena's Period line shows the
turn's dates instead of 2099, and a season reward still unclaimed when the
next season ends is kept and paid with it. The Original calendar, at any
speed, keeps the game's own season dates.

## 2026-11-04 (after 1.8.3)

### Docs
- The Arena validation notes and the Windows guide no longer name other
  Android emulators. [4b7867f]
- Validation notes: the Arena's dates checked on an iPad with the Original
  calendar [6f7765d] and on an iPhone with Everything open [52abf9e].

### Arena
- The Arena's Period line shows the season's four-week turn (for example
  10/26 to 11/23) instead of 2099, on Android and on iPhone and iPad. The
  game reads season dates from its master data, so when the game starts,
  Bunker gives the seasons that take turns the dates of their turns, the
  same seasons on the same weekly resets as the server. The game's own
  season check also sees an ended turn's end date pass. With the Original
  calendar, at any speed, nothing changes: its seasons keep the game's own
  dates. [5f6f483]
- A season reward is no longer lost when a second season ends before the
  first one's reward is claimed (an Arena visit after a turn, then no Home
  visit for four weeks): both stay due and are paid together; the game's
  report shows the later season. [03c2ea4]
- Seasons end. Bunker's content patcher keeps every Arena season open, so
  one season used to last forever and its rank reward was never paid. Now the
  seasons with the latest season's grades and rewards take turns, four weeks
  each, changing at the Arena's weekly reset (Monday 00:00 GMT-8). When a
  season ends, its final rank pays the season rank reward with the week's
  rewards, and the next season starts from 0 points with its own ladder of
  computer players. Battle points, the defense deck and past weekly results
  carry over. The Original calendar keeps the game's own season dates.
  The first visit after updating ends the season in progress; its reward
  comes with that week's rewards once the week is over, as the game claims
  Arena rewards only for finished weeks. [e395b33]
- A season that ends mid-week no longer leaves two results for one week.
  [e395b33]
- A server test covers season ends with the Original calendar at 7× speed:
  when the game clock jumps a week past a season's end, the next Arena visit
  still records the final rank and the last week played, and the next login
  claims them once. [b62da3d]

## 1.8.3 (2026-11-04)

Pod Programs opens while the game keeps running. Browsing and settings the
game reads later need nothing closed; a change to the save, the master data
or the calendar asks first, backs up the save and closes the game. Summon
Rates saves with its default costume shares, and the Android launcher's
ARCHIVE row shows the index check when opened from the game.

## 2026-11-03 (after 1.8.2)

### Pod Programs
- Pod Programs opens while the game keeps running, on Android and on iPhone
  and iPad. Browsing, summon and roulette rates, Display, the timeline filter
  and new backups need nothing closed. A change to the save (editors, players,
  Restore), the master data or the calendar first asks "Close the game?";
  confirming stops the server, backs up the save and closes the game, then
  makes the change. Closing Pod Programs without such a change leaves the
  game playing. Restore is no longer disabled while the game runs. [6edb1e8]

- Summon Rates: Save works with the default costume shares. The page shows
  the ★3 costume share as 33.33, which its field refused (it allowed only one
  decimal place); both costume shares now take any decimal. [9038060]

### Archive
- On Android, the launcher's ARCHIVE row no longer says NOT CHECKED when it
  is opened from the game or reopens after Pod Programs: it shows the check
  made before the game started, or checks (and builds if needed) then. [9038060]

## 1.8.2 (2026-11-03)

Japanese APKs work with the Japanese master data (20240405123139.bin.e):
missions follow its own rules and the Yuletide multi-step summon is offered.
The Anecdotes' panel pages show in the game's language, with item names
instead of raw IDs. The Archive's index now builds by itself: on Android
before the game starts, on iPhone and iPad in the background. Master data
files are accepted by their contents, so a renamed download works.

## 2026-11-03 (after 1.8.1)

### Japanese
- The Japanese APK's in-game Bunker button is labelled "バンカー". [b04cd9a]
- Mission rules check the loaded mission definitions before using a Global or
  Japanese rule. Japanese master data no longer lets a levelled weapon complete
  a costume-ascension mission with the same ID. Shifted skill, exploration and
  mission-pass conditions and seven Japanese-only stamina missions are covered.
  Unclaimed progress recorded under a mismatched rule resets before rewards
  can be claimed; already received rewards stay received. [b04cd9a]

### Japanese master
- The Yuletide multi-step summon is offered on the Japanese master, which
  keeps it under its own ID (503001) with no medal row of its own; it gets
  the Yuletide medal it ran beside. Global's summon list is unchanged. Three
  server tests that check Global's dates skip on the Japanese master, so
  `build.py` builds with it. [1031577]

### Anecdote panel pages
- The panel sheets follow the game's language. The Archive also indexes the
  game's Japanese and Korean text, and on a Japanese or Korean page the sheet
  title, panel titles, reward names, gems and completion stories are the
  game's own words in that language. Panel titles come from the game's
  mission names (with the panel's numbers); the few with no matching text
  stay English. Completion stories no longer come out empty on the Japanese
  master. The Archive index rebuilds once and grows by about 45 MB. [c7c7736]

### Archive
- On Android, the launcher checks the Archive's index before it starts the
  game. When the index is missing or out of date (new game files, or an update
  that indexes more), it builds it first and shows the progress in a new
  ARCHIVE row under System, then starts the game; a current index starts the
  game as before. Panel pages and summon details name things from the index,
  so they no longer show raw IDs before the Archive is opened. Opening the
  Archive during the build shows the same build. Tapping Deploy starts the
  game without waiting. [f249379]
- On iPhone and iPad the game starts with the app, so the index builds in the
  background as the app starts instead, with the same ARCHIVE row in the
  Bunker. When nothing it depends on has changed, the check is skipped without
  loading the Archive's code into the game's memory. [d48ba61]

### Master data
- Import master data accepts the file by its contents, not its name: a
  browser's second download, `20240405123139.bin (1).e`, was refused with a
  message naming only the Global file. The message now names both
  `20240404193219.bin.e` (Global) and `20240405123139.bin.e` (Japanese), and a
  file over 64 MB (the resource dump picked by mistake) is refused without
  being read. [123bfe9]

### Web builder
- The master data line says which file goes with which APK:
  `20240404193219.bin.e` for Global, `20240405123139.bin.e` for Japanese. [76ec585]

## 1.8.1 (2026-11-03)

Linux builds: with Waydroid installed they install the APK and put the game
files into Waydroid for you, with no folder to mount. The Bunker button hides
in the art viewer and the 3D viewer. Early Subjugation Battles are named
instead of "unknown", and with the calendar off each summon banner is listed
once.

## 2026-11-03 (after 1.8.0)

### Subjugations
- The first five Subjugation schedules (October 2021 to February 2022) came
  before named seasons, so the Subjugations screen headed them "unknown On
  Now"; Everything open keeps the first of them open. They are now
  "Subjugation Battles On Now", and the Results dialog names them the same.
  The game's own title text is added for them on Android and iPhone/iPad; no
  game code or data changes. [812b347]

### Summons
- With the calendar off (Everything open), a summon Bunker reran showed its
  banner two or three times in the list: each run it added (506 and 507's
  2023 and 2024 reruns, 124's second chance, the weekly 10094 and 10095
  reruns) is a summon of its own with its own dates, and all were open at
  once. The list shows each banner once, its first summon; the Original
  calendar still runs each rerun on its dates. [3dd64df]

### Bunker button
- The art viewer (the magnifier on a character, weapon or companion) hides
  the game's top row, but the Bunker button stayed on the picture. It now
  shows only while one of the game's own top-row buttons does, so it hides
  and comes back with them. [5c941ca]

### Linux
- Releases include the desktop Bunker for Linux (`Bunker-<version>-linux-x86_64`
  and `-linux-arm64`). With Waydroid installed it uses Waydroid: it starts
  the session, installs `bunker.apk`, and unpacks revision 0 from the `.7z`
  straight into the Bunker's own storage in Waydroid, so no shared folder has
  to be mounted after each Waydroid start. It asks for the sudo password once
  (Waydroid's root shell needs it) and keeps the container awake while it
  works: Waydroid froze it when no app was on screen and the copy stopped.
  Without Waydroid, or with `-emulator`, it uses Google's Android Emulator as
  on Windows. Tested in an arm64 Ubuntu 24.04 VM with Waydroid 1.6.3: first
  start to the title screen in 11.5 minutes, later starts in 15 seconds.
  See docs/LINUX.md. [9244bb4]
- Game files copied in before NieR's first start (the desktop Bunker on
  Windows or Linux) left NieR's files folder owned by root, and the Bunker
  could not make its saves folder ("permission denied"). It is NieR's now.
  [9244bb4]

### Calendar
- Jump to lists what a jump skips in singular and plural without a trailing
  comma ("1 Arena season", not "1 Arena seasons,"). [812b347]

## 1.8.0 (2026-11-03)

Summons give what their banners promised: 24 summons the game data lacked
are back on their original dates, element, character and barrier summons
draw from their own lineups, step-ups have their real steps, and blank
summon panels show their characters. The i button on event and Mama's
Dream summons opens their notice. Notice pack 5 adds 13 summon notices.
Japanese 3.7.1 APKs can be built (experimental), and the companion app is
named Bunker.

## 2026-11-02 (after 1.7.0)

### Notices
- Tables fill the page on wide screens instead of stopping at the column
  widths the notices were written for, and gem and weapon icons keep their
  size in them. [1dcdfd0]
- Pages for summons whose original notice is lost: rebuilt from the game's
  own data and surviving notices, with their artwork, under the summon's own
  title. The tools that build and check them are in scripts/.
  [1dcdfd0, b28ba09]
- Notice pack 4: the 951 original notices and 203 rebuilt summon pages
  (1,154 notices, 2,701 images). Builds now fetch it; it is twice the size
  of pack 3 (135 MB). [de85587]
- Notice images show at their own size, up to the page's width: small title
  logos and banners are no longer stretched across the window. [b74ce18]
- Notice pack 5: 13 summons without a notice (Yuletide Wishes, the 220 free
  summons, the Congratulatory and Resolute Dress summons, the YoRHa Stage
  Play free summon and eight step-ups) have one written from their banner
  art and game data: their title logo, period, promotional panel, featured
  characters and weapons, and each step's cost, guarantee and bonus. Their
  i button opens it. [70d02d2]
- The notice tools' tests run in CI (Pillow and BeautifulSoup in
  scripts/requirements-notices.txt). [b772a20]

### Summons
- The i button on the Event tab's summons (31 event box summons and the
  three Mama's Dream summons) opened an empty page. It now opens the
  summon's notice: the event's own notice, Mama's Dream's announcement, or
  for 14 early events their rebuilt summon page. [3412d48]
- Their Summons Details (from the notice, and the Rates button) list every
  level's prizes with its targets, the player's level and what is left in
  it, and the shared prizes; Mama's Dream lists only its prizes. Neither
  shows the premium summons' rates any more, which they never drew from.
  An event summon's dates are its event's run. [3412d48]
- Summons Details name each event's tickets (Bronze, Silver and Gold
  where an event has three) instead of "Summon Ticket", and Mama's Dream
  summons are named after their announcement. [bf14e2d]
- 75 premium summons (the daily and campaign free 10x summons, the DQX
  crossover's, element and campaign summons) had one appeal image and no
  character cards, and the panel's arrows turned that one page onto itself,
  leaving it empty. Each now shows the characters its appeal art shows
  (matched to the costume art), with their weapons; the Debilitating Bane
  weapon summon shows its three weapons. They are not featured: the odds
  are unchanged. [8b10c49]
- The barrier weapon summons (Vol. 1-3) gave any ★4 weapon of the standard
  pool. Every ★4 weapon each gives now has its volume's rank 4 barrier
  skill (Debilitating Bane, Miasma of Indolence, Curtain of Darkness), as
  the notice says: 80, 79 and 77 weapons. Vol. 2 and 3, missing from the
  game data, are added with their art and the weapons it shows. [2a05d9e]
- 23 summons drew from the standard pool alone though their art or notice
  names a lineup. They now feature or give what it names: the element
  weapon summons their element's ★★★★ weapons; the Sun and the Moon
  countdowns their three characters at double ★★★★ rate, with 10 Skip
  Tickets; the Abyssal, Abyssal Weapon/Prisoner and NieR Lineage summons
  only those characters at ★★★★, at 1.5× rate; the New Year daily free
  summons an Abstract, Bloody or Fractured character at ★★★★, free once a
  day; the Healer & Support summons only their exchange's weapons of their
  elements, a ★★★★ weapon guaranteed, once a day. [c905c84]
- Seven step-up summons had placeholder steps (or one 50x draw): each step
  now has its art's price, ★★★★ guarantee and bonus items, and the summons
  whose art names characters feature them. The ★★★★ rates, featured weapon
  guarantee and free daily draws above also apply to the summons the game
  data lacks (they were left at placeholder prices). [e46060e]
- 24 summons the game data has art for but no summon: Yuletide Wishes,
  Abyssal Assassin, Abstract Ruler, Yuletide Snowfall, two Merry[in]carnation
  festivals, the Congratulatory and Resolute Dress summons, the YoRHa Stage
  Play free summon, Automata Vol. 2 (2023), the 220 free summons, New Year
  Countdown Vol. 2 and 3 (2022), and the Automata, Replicant, SINoALICE,
  Drakengard 3, Blessed Dress, Mechanical Hunter and Weapon, Oathbound Exile
  and Belle, and Lacrima Soldier step-ups. Each has its art's prices, steps,
  bonuses and lineup, on its run's dates from its notice or the event guide;
  none repeats a summon open at the same time. [e22a986]
- Twins and volumes as their notices give them [6f4a16b]:
  - Paid Only: Abyssal Assassin had Abyssal Festival Vol. 3's art; it shows
    its own and Abyssal Festival Vol. 2 and 3 are added (Vol. 1 gives only
    its three characters, as the notice says).
  - The regular Abstract Ruler summon ran the paid-only one's rules, and a
    November Subjugation Conquest summon ran Paid Only: Yuletide Snowfall's;
    each now has its own, and the paid-only ones run separately.
  - The Merry[in]carnation festival's three volumes give only their three
    characters each; New Year Countdown Vol. 1 has its ×1.5 rate and
    featured character and weapons.
  - Six recovered summons had another event's dates; they have their own.
  - The i button on the regular Abstract Ruler, Subjugation Conquest and
    Paid Only Automata Vol. 2 step-up summons opens their own notice. [48d07f9]
  - Summons Details and the Archive's Schedule title summons where the game
    text has another summon's title (the two Abstract Ruler summons are
    swapped, Subjugation Conquest is called Paid Only: Yuletide Snowfall,
    the Replicant and SINoALICE step-ups each carry the next one's), only a
    Japanese title, or none; festival volumes are numbered. [21d5272]

### Sources
- Summon, event box and panel mission data note their sources as an event
  guide, gameplay video, player or social post, without naming sites or
  linking to them. [b91d989]

### Android
- Japanese 3.7.1 APKs (experimental) build alongside Global (English and
  Korean) ones: the builder recognises the client from its files and patches
  each with its own addresses. [a1b9179]
- The standalone companion app is named Bunker instead of Lunar Tear.
  [4a427ba]
- An icon test compares pixels instead of PNG bytes, so it passes with any
  encoder. [dc117a4]

### Web builder
- Notice packs over GitHub Pages' 100 MB file limit (packs 4 and 5 are) are
  published in 64 MiB parts the page joins before building; web builds need
  the notice pack. [b93a10e]
- The page fetches its Python files and bundles fresh each time, so after a
  release a browser can't build with files cached from the last one. [7a6daa3]

## 1.7.0 (2026-11-02)

Below the screen's own resolution, the picture can be upscaled instead of
stretched: MetalFX on iPhone and iPad, FSR 1 or SGSR on Android. 1080p
upscaled looks close to the screen's own resolution for about half the GPU
work. The Display page is grouped into sections.

## 2026-11-02

### Display
- iPhone and iPad: Upscaling › MetalFX. Below the screen's own resolution,
  each frame is upscaled with MetalFX instead of plain stretching. Measured
  on an iPad Pro: rendering at 1080p takes 2.7 ms of GPU time per frame in
  the field against 6.6 ms at the screen's own resolution. Off by default.
  [d98ed39]
- Android: Upscaling › FSR 1 or SGSR (AMD FidelityFX FSR 1, Qualcomm
  Snapdragon Game Super Resolution). Below the screen's own resolution, each
  frame is upscaled with the chosen one instead of being stretched by the
  display hardware. Off by default. Their licences ship in the APK and are
  credited in About. [cbc1b79]
- The Display page is grouped under Frame rate, Resolution, Effects and
  Screen. [2dfa2d5]

## 1.6.4 (2026-11-01)

Above 30 fps the game draws 30 frames a second when idle and slows down when
the device is hot, and shadows, reflections and bloom can be turned off: an
iPad at 120 fps and its own resolution no longer runs hot in menus.

## 2026-11-01 (after 1.6.3)

### Display
- Above 30 fps, after 2 seconds without a touch outside battles, the game
  draws 30 frames a second; a touch brings the chosen rate back at once.
  Measured on an iPad Pro at 120 fps: 30 when idle, 120 while touching.
  Pod Programs › Display › When idle, on by default. [ae51c8c]
- While the device reports it is hot, the game draws 60 frames a second,
  and 30 when very hot, until it cools down. When hot, on by default.
  [ae51c8c]
- Shadows, reflections and bloom can each be turned off, in every graphics
  preset; each costs GPU work every frame. On by default. [0333e8f]
- Shorter notes on the Display page. [7839624]

### iPhone and iPad
- A developer-only GPU frame capture for finding what each frame costs
  (launch setting; players cannot turn it on). [5f66240]

## 1.6.3 (2026-11-01)

After an update, Content presets are applied again with the new version, so
Dark Memories and Recollections of Dusk come back without opening Pod
Programs.

## 2026-11-01

### Pod Programs
- After an update, a Content preset is applied again with the new version
  when the app starts, so preset fixes reach the game without opening Pod
  Programs: with a preset applied before 1.6.2, Dark Memories and
  Recollections of Dusk stayed empty until the preset was applied again.
  Only master data the preset made is rebuilt; imported or restored master
  data is left alone, and the old copy is kept under Previous versions. The
  Bunker menu shows "Updating your game data for this version…" meanwhile
  on iPhone and iPad. [71cfe73]

## 1.6.2 (2026-11-01)

Content presets keep Dark Memories, Recollections of Dusk and the other
permanent quests. With "Show original dates", the character lists are filled
again, and story chapters open on their release dates. Calendar fixes reach
the game when the updated app starts.

## 2026-11-01

### Pod Programs
- Content presets (Full, Story, Gacha and the rest) no longer hide Dark
  Memories, Recollections of Dusk, the cage, Abyss Towers or the Labyrinth:
  after applying any preset their menus were empty. Presets choose limited
  events only. Apply the preset again to bring them back. [bef8716]

### Calendar
- With "Show original dates" on, Enhance › Characters and the other
  character lists were empty: the game data lists the starting cast only
  from 2022. Characters are listed from launch, and so are filters,
  Character Viewer backgrounds and the like, as without the setting. The
  copy for original dates is rebuilt when the updated app starts.
  [427944d, 3c35230, 52866ff]
- Story chapters open on their release dates in the first loop, as in the
  live game, with or without "Show original dates"; from the second loop
  all are open. Chapters a player has already reached stay open. The loop's
  game data is rebuilt once when the updated app starts. [2c41097]
- After an update, the calendar's game data is brought up to the new
  version when the app starts, before the game connects; before, that
  waited until Pod Programs opened, so calendar fixes did not reach the
  game. The Bunker menu shows "Updating the calendar for this version…"
  meanwhile on iPhone and iPad. [99053f2, 2d2be46]

## 1.6.1 (2026-11-01)

With the Original calendar, Notices come out as the loop reaches them. The
Bunker emblem replaces the notification, shortcut and quick action icons.

## 2026-11-01

### Server
- With the Original calendar, Notices come out as the loop reaches their
  dates instead of all at once, and show the same dates as the rest of the
  game (this loop's, or the original ones with "Show original dates").
  [dbb4a0b]

### Android, iOS
- The Bunker emblem replaces Bunker's other marks: the notification icon
  (the crescent moon), the "Bunker menu" shortcut on the app icon, the iOS
  home-screen quick action and the web builder's tab icon. The notification
  reads "Bunker · Running". [5c4fb22]

## 1.6.0 (2026-11-01)

A **Bunker** button in the game's own top row opens the launcher. The Schedule
page shows a timeline of summons, events, shops and Arena seasons with their
banner art, and the Original calendar can show the dates the live service
had (2021–2024).

## 2026-11-01

### Calendar
- A **Timeline** on Content › Schedule replaces the "Open now" list: summons,
  events, time-limited shops and Arena seasons as bars across the weeks, from
  a week back to three months ahead, with a TODAY line. Each bar shows the
  game's banner art (summons and events), the full name, its dates and how
  long is left or until it opens; an "Ending in 7 days" strip sits on top.
  Zoom 2 weeks / 6 weeks / 3 months; rows can be hidden and stay hidden.
  Dates are in the phone's time zone and follow "Show original dates", as
  the game does. Content the game never closes shows as open, not until
  2099. [3e4ea8b, 24025d9, e567c94, df94298, 3ac9c7a, 8573cfb]
- Abyss Towers and other rerun events are listed on their runs in this loop:
  they showed as open since 2023 (the original service's dates). [b8d32e4]
- **Show original dates (2021–2024)** under Content › Schedule: with the
  Original calendar on, the game shows the dates the live service had, so
  summons, events, exchanges, missions and Arena seasons read 2021 onwards
  instead of this loop's dates. It can be switched on and off at any time
  (then Deploy); the save is not changed, only what the game is shown. The
  game data copy for it is built the first time it is switched on.
  [dc41292, c956ea5, 0726b71, dee6a13, c8769cb, cf46134, 8cbc080]

### Android, iOS
- A **Bunker** button, first in the game's top row (before Notices), opens
  the Bunker launcher from any menu screen: Archive, Pod Programs and the
  rest are a tap away. It is drawn like the game's own buttons, with the
  Bunker's floor emblem as its icon, and locks with the row while the game
  is busy. When the row would run into the counters (Summons shows Help and
  Mission Pass too), its buttons move closer together. [61f0483, 9302494,
  d45b237, 996303d]
- When "Show original dates" changes, the game's own day markers (kept on
  the phone, outside the save) are cleared before it starts. They hold the
  last day the game showed something once a day, and after the clock moved
  by years they hid the roulette's **FREE** badge, Mama's News and the other
  once-a-day reminders. The game shows them again the next time it starts.
  [cc0539a]
- Tapping a summon or an event on the Schedule timeline opens it in the
  Archive; closing the Archive returns to Pod Programs. An entry the Archive
  doesn't list opens its Schedule tab. [14592a2, e102f50]

## 1.5.0 (2026-11-01)

The update notice can be put off with **Later** or **Skip**, and a long press
on the app icon opens the Bunker menu. Players who filled weapon storage early
can finish the chapter 2 loadout tutorial again. The Dark Memory summon opens
after the first Hard chapter and its **To Quests** works. Memoirs open their
full menu on a long press, and several summon, mission and calendar links go
where they should.

## 2026-11-01

### Server
- A long press on a memoir opens its full menu (**Enhance**, **Show Story**)
  instead of a small preview. The game shows the menu only for a memoir with
  a secondary stat, and rank-1 memoirs had none: every memoir now has at
  least one, and memoirs without one get it when the game starts. [4200f58]
- A player stuck at the chapter 2 loadout tutorial whose Rion weapon gift
  has expired gets the weapon again when the game starts. [4200f58]
- The starter costume and weapons of the first story scene are no longer
  given again when the game reports that scene a second time. [6723c55]
- **To Event** on a Mama's Dream summon opens the daily quest that gives its
  tickets, instead of the first event tab. [f33e818]
- With the Original calendar, event summons are listed only while one of
  their event's runs is on, and **To Event** opens the run that is on (during
  a rerun it opened the first event tab). [f33e818]
- Six missions that unlock with the first page of an Anecdote no longer
  count before that page is complete. [d4dc1ad]
- With the Original calendar, the weekly reruns of May 2023 (10107, 10108)
  no longer show an **Exchange** for medals whose exchange is closed then.
  [63c5f17]

### Calendar
- Two home banners whose summons Bunker doesn't list at that time stay
  hidden, instead of opening the Summons screen on another summon. [eadd1cc]

## 2026-10-31 (after 1.4.4)

### Launcher (Android, iPhone and iPad)
- The update notice is two rows instead of four, and has **Later** (hide it
  until the app next starts) and **Skip** (hide that version until a newer
  one). ⋮ → **Check for updates now** checks straight away and shows a
  skipped version again. [9e383d4]
- Long-pressing the app icon offers **Open the Bunker menu** (**Bunker menu**
  on iOS), which opens the launcher without starting the game. [df27920]

### Server
- Story weapons are no longer sent to the Gift Box when weapon storage is
  full. A player who had filled it with early summons got Rion's weapon
  (quest 2) as a gift, and **Select** in the chapter 2 loadout tutorial
  did nothing. First-clear weapons and parts now always go to the
  inventory, and a story weapon already sent to the Gift Box this way is
  moved back to the inventory when the game starts. [ff95fea]
- A player already stuck there can finish the tutorial: when the game
  starts, Rion's weapon is also put back in Rion's empty main weapon slot in
  the first loadout, which the tutorial had set up while the weapon was in
  the Gift Box. [4577dc2]
- **To Quests** on the Dark Memory chapter summon opens EX Character Quests
  instead of stopping on an empty Quests screen. [229aabf]
- The Dark Memory chapter summon appears once Dark Memories are unlocked,
  after the first Hard chapter, as in the original game. Since 1.4.4 it
  appeared at the end of Season 1, which unlocks Recollections of Dusk
  instead. [756e716]

## 1.4.4 (2026-10-31)

Flying Mama plays at its normal speed above 30 fps, and the Dark Memory
chapter summon no longer leaves the game stuck before Dark Memories open.

## 2026-10-31 (after 1.4.3)

### Display (Android, iPhone and iPad)
- Flying Mama plays at its normal speed with a frame rate above 30 chosen in
  Display. The minigame counts frames, so at 60 fps the stage scrolled and
  Mama fell twice as fast against the same clock; its logic now runs 30 times
  a second, and taps still count on every frame. [7869f1e]

### Summons
- The Dark Memory chapter summon appears once Dark Memories open (clearing
  the last quest of Season 1, Chapter 14). Before that, its To Quests opened
  an empty screen that the game could not leave. [c0554ce]

### Tools
- The Android tools tests run as a folder again: the two scripts that need
  private game files are skipped there. [13d48c5]

## 1.4.3 (2026-10-30)

On iPhone and iPad the game no longer crashes now and then as it opens.

## 2026-10-30 (after 1.4.2)

### iPhone and iPad
- The game no longer crashes now and then as it opens, most often with a
  frame rate chosen in Display: the display settings wait until the game's
  engine has started. [f61537a]

## 1.4.2 (2026-10-30)

On iPhone and iPad the game starts about 8 seconds sooner, and iOS no
longer ends it while it loads.

## 2026-10-30 (after 1.4.1)

### iPhone and iPad
- The game starts about 8 seconds sooner. The launcher no longer waits for
  the server before the game starts (the server could not start until that
  wait ran out), so iOS no longer ends a slow launch. [fe40c38]

## 1.4.1 (2026-10-29)

Bunker reads better on iPads and in landscape: Pod Programs shows every
tab and full names, notices keep a readable column, and the Archive's
stories fill the screen. The guides show their pictures (notice pack 3).

## 2026-10-29 (after 1.4.0)

### Display
- On tablets and in landscape, every Pod Programs tab shows (on two rows
  when they don't fit), and long costume, weapon and upgrade names wrap
  instead of being cut off. [03e995b]
- Notices and summon details keep their text in a readable column on wide
  screens. [03e995b]
- In the Archive, weapon stories, records, companion and costume texts
  reflow to the screen instead of keeping the game's narrow line breaks;
  lists, reports and the like keep their own breaks. [a8c9870]

### Anecdotes
- The sub-quest guides and the Anecdotes' How to Play pages show their
  pictures, from notice pack 3. [f2b976b] [9af79be]
- The completed sheet's story marks every panel's word, even where the
  story uses a longer form of it ("nightmares", "wished"). [b0a3a65]

## 1.4.0 (2026-10-29)

The Anecdotes are playable again on the game's own panel mission page, the
Library lists their stories, and notice pack 2 brings more of the official
notices back. With the Original calendar, the Abyss Towers and the Anecdotes
rerun on their own schedules, and many summons run as long as their notices
say.

## 2026-10-29

### Calendar
- With the Original calendar, the Abyss Towers rerun on their own schedule:
  each tower opens for each of its runs (both Fivefold Unveilings included)
  and closes between them, with the floors that run had (20, then 30, 40
  and 50), and stays open for good from March 2023 as notice 1037 says.
  Before, a tower opened at its first run with all its floors and never
  closed. A tower's accumulation rewards are still claimed once. [ba0ccbe]
- With the Original calendar, every Anecdote run plays, not only the
  first (15 runs in all). [095eac0]
- Record: Seat of Shadow (Resurrected) ends on 2 December 2023 as its
  notices say, a day earlier than before. [9c8b65c]

### Anecdotes
- The Anecdotes are playable. Each of the eight has its two sheets of
  panels again (from guides and gameplay videos; 26 panels whose exact
  condition isn't recorded count the nearest thing). A run's panels count
  what the player does while it is open, a reached panel's reward goes to
  the gift box, and a finished sheet pays its own reward and unlocks its
  story in the Library. [c55ecc4] [cadd148]
- The sheets are the game's own page, restored from a preserved copy of the
  official web app in the notice pack: the panels over the hidden picture,
  each received panel opening onto its piece and word, and a finished sheet
  assembling its card beside its story. The words of every sheet come from
  gameplay videos. Mama's banners open the run that is on. [a32d3d7]
- Three panels paid an item that doesn't exist instead of a Premium Summon
  Ticket, a Skip Ticket or a Small Stamina Recovery. [a32d3d7]
- With the Original calendar, Library › Card Stories lists each Anecdote
  once, as the live game did. Before, it was listed once per run (Doll three
  times). [438f7a1]
- When a sub-quest type unlocks, its guide opens on the official page
  (Dark Memory and Recollections of Dusk; the other guides weren't
  preserved). Before, the page was blank. [dcaa007]

### Notices
- Notice pack 2: four notices that were missing, the later versions of
  "Known issues" (#4) and three more, no garbled characters, and 274 more
  images: banners and pictures from the Wayback Machine and gameplay videos
  (where a banner is lost, the official X account's poster for the notice),
  item icons rebuilt from the game's own art (and the event medal and
  ticket coins), and 22 thumbnails. It also carries the official web app
  the Anecdotes run on. [28608b6]
- Updates from 1.3.x get the new notices without the web app, which their
  launchers can't take; 1.4 and later updates take the whole pack.
  [e240558]

### Summons
- The Paid Only Unacquired ★★★★ Witch and Assassin summons now give a
  Witch (Saryu) or an Assassin (Akeha) the player lacks, any of them if the
  player has them all, and their details list them. Before, they could give
  any ★4 character. [9874b88]
- The Healer & Support ★★★★ Guaranteed summons have their lineup: their
  panels show its characters, their ★4s come from it, and their details
  list it, taken from the Healer & Support Summon Medal Exchange. Before,
  the panel had only the banner art. [9874b88]
- With the Original calendar, 29 summons run as long as their notices say.
  The game data dated them by their 3-day home banner, so they closed early,
  such as the Unacquired ★★★★ Assassin summon after 3 of its 13 days and
  the RoD Resonant Character summons. [05974bd]
- The Re[in]carnation Appreciation Gala's free summons (July to September
  2023) are back: seven free summons of 40 draws each, one a week, each
  giving ★4 characters of one costume series. The game data lacked them.
  [db8c595]
- The Story Completion festivals (February to April 2024) have all three
  volumes each, as their notices say; the game data had only the first.
  Each volume's ★4 characters are its own lineup (limited-time characters,
  or the series its art names), with the notices' 10% ★4 rate, as the
  Black Friday Karma Festival now has too. [5a3fe20]
- Guarantees that name a group of characters now give one of them: the
  RoD Resonant Character, Abyssal, Celebratory and Yuletide summons, the
  Season 1 summon (whose characters are now all it gives) and the
  limited-time character summons. Before, the guaranteed slot gave any ★4.
  The limited-time sets are a best guess, as no notice lists them.
  [c4cd7c6]

### Tests
- The real-save tests pass on any save and game data: the arena season
  and play history checks follow the save's own dates. [a2b6660]

## 2026-10-28

### Calendar
- With the Original calendar, a rerun event's medal exchange now opens with
  the event. The game data keeps only an event's last run, so events that
  reopen from an earlier run (26 of them, such as "Record: The Cage of
  Reincarnation" from July 2021) dropped medals for months before their
  exchange and the medal itself opened. The exchange, its offers and the
  medal now open when the event first does and stay until its last run
  ends. Reported in GitHub issue #5. [bcd55ab]
- With the Original calendar, the medals and tickets an event gives are
  valid while it runs. Like the exchanges, they kept the dates of the
  event's last run: silver and gold medals of events reopened from an
  earlier run were not valid yet, story events' summon tickets were valid
  in another year than the event, and three 2021 events dropped medals
  that were never valid. Every item an event gives is now valid from its first run
  to its last (100 medals and tickets). [3f0934d]
- With the Original calendar, a story event's summon stays open for every
  run of the event. Its 2023 reruns had no summon to spend their tickets
  in (chapters 300 and 301). [9b7624b]
- The Original calendar no longer replays 25 placeholder dates as runs:
  dates content carried in the game data before it was used, such as
  chapter 513's medal dated August 2021 for a November event, one-day
  quests and home-screen pop-ups that were parked on their own days, and
  a few tips and missions. A date range now counts only if the game data
  published during it had the content live. [db9374f]

## 1.3.5 (2026-10-27)

Chapter 4's "A Tool of the Master" can be finished on very wide Android
screens, the guerrilla quests' unlock follows the game's rules, iOS updates
bring the game fixes, and new builds start with all content open and no ads.

## 2026-10-26

### Game client
- Guerrilla quests: the "Use 100 gems" unlock now takes the 100 gems.
  The first unlock each day stays free and comes back at the daily reset.
  Before, every unlock was free and the day's count never reset. With
  fewer than 100 gems the game's Unlock button does nothing; that is the
  game's own check. [087b373]
- With the Original calendar, the guerrilla quests' Force Unlock button
  appears when the unlock did in the live service, about six weeks into
  each loop. Before, the game showed it from the start, offering an unlock
  "for 0m" that opened nothing; it is now hidden until then, on Android
  and iOS, and the server takes no gems for it either. [1319534, ccda6e3]
- Android, story rooms: on screens wider than 19.5:9 (2.4:1 phones with
  "Full screen, around the camera") the camera now goes all the way to the
  room's edge, where the invisible walls are. Before, it stopped short, the
  wall stopped the player the same distance short, and a story trigger near
  the edge could not be reached (chapter 4, "A Tool of the Master"). iOS
  screens are not that wide. [b0b1121]

### Game data
- New builds (APK, IPA and the web page) start with the game data Pod
  Programs makes when nothing is picked: content stays open until 31
  December 2099, which the server treats as never ending, and the menu's
  ad banners, the home screen's news cut-ins and the login popup are hidden.
  Before, a fresh install was open only to 2030 and showed the ads until
  Pod Programs patched it. Installed apps keep their current game data.
  [0b195b6]

### Web builder
- The Android build needs much less memory: about 1.2 GB in Chrome instead
  of 2 GB. The game library is patched where it lies, and the APK is signed
  as it is written and passed to the page in pieces. The APK is the same as
  before. [4205647]

### iOS
- In-app updates now bring Bunker's game fixes to an installed app: the
  999-day campaign badges, the guerrilla Force Unlock button, and the
  summon list and long-text fixes for installs older than those. Before,
  an update kept the game binary as it was, so those fixes needed a new
  build. Because each update runs the installed app's updater, an app gets
  this from its second update after this release. [707a6bf]
- New: `ios/tools/sign_ipa.py` signs an IPA that is already built, such as
  the web builder's, with your certificate and profile. It changes only the
  bundle ID and keeps the builder's settings. docs/IOS.md now says to keep
  one bundle ID for every install, the game's own `com.square-enix.NieRSPww`
  where your profile allows it: saves stay with the bundle ID. [814b222]

### Development
- The unit tests now run on every push to main, not only at release, plus
  the iOS packaging tests on macOS and a check that the web builder still
  goes through lunar-scripts' IPA patcher as it expects. [9588b6e]

## 1.3.1 (2026-10-25)

The web page can now build for iPhone/iPad with much less memory, and on
Android more of the game's tracking stays off.

## 2026-10-25

### Privacy
- On Android, more of the game's tracking stays off: Unity Analytics,
  Crashlytics, Facebook events, Adjust and ironSource no longer start, and
  the advertising-ID permission and Adjust's install tracker are removed
  from the app. New builds get this at once; an existing install gets it
  from its second in-app update after this one, because each update runs
  the tools already installed. See docs/PRIVACY.md. Contributed by
  nathangerday (PR #3). [962eb57, 6ba7d42]

### Web builder
- The iPhone/iPad build needs much less memory: about 1.1 GB in Chrome
  instead of 2.7 GB. It no longer unpacks the whole game; only the files
  the patches change are taken out, and the IPA is passed to the page in
  pieces as it is written. Before, iPhone and iPad browsers closed the tab
  mid-build and the page reloaded. The IPA has the same files as before.
  [dbaec6a]

## 1.3.0 (2026-10-25)

Bunker now runs on Windows, with keyboard controls. The music comes back
after you leave the game, and campaign badges no longer show a jumbled
number.

## 2026-10-25

### Windows
- New: `Bunker-<version>.exe` plays the Android build on a Windows PC, in
  Google's Android Emulator. The first time, it downloads the emulator
  from Google, sets up a phone, installs your APK and copies the game
  files in from the `.7z`. Each step shows on screen, and it asks for any
  file it can't find. See docs/WINDOWS.md. [550840e]
- Keyboard controls: WASD or the arrow keys move, and Ctrl+B opens the
  Bunker. [7cb3539]
- Release notes end with a Downloads list that says what `Bunker.exe`
  is for and which files you don't need. The Windows guide now says
  gameplay was tested: the field with the keyboard, and the music after a
  pause. [0934243]

### Web builder
- After an Android build, a separate paragraph explains how to play the
  APK on Windows with `Bunker.exe`. It's hidden for iPhone/iPad builds.
  [0764eb1]

### Game client
- Music no longer stops for good after you leave the game. Before, after
  opening the Bunker, the home screen or another app, the game stayed
  silent until it was restarted. Now the music comes back about a second
  after you return. [03f176e]
- Campaign badges (such as half stamina on EX Character Quests) no longer
  show a jumbled number: campaigns left open end in 2099, 26,000 days away,
  too long for the badge. Remaining times now stop at "999d", on Android
  and iOS. [d7b1ed6]

### Docs
- The README, guides, changelog and on-screen messages use shorter,
  plainer sentences. Facts, commands and button names are unchanged.
  [c6639f3]

## 1.2.0 (2026-10-25)

The web page can build for iPhone/iPad again, and the Display page is
tidier.

## 2026-10-25

### Web builder
- The web page can build for iPhone/iPad again. Since 1.1.3 the build
  stopped with "No module named 'bunker_ios_update'", because the page
  didn't include that file. [d69d157]

### Display
- The Display page is tidier: each setting has its own row, a full-width
  menu and a short note, instead of wrapped labels and one long
  paragraph. [dd6e3a0]

## 1.1.3 (2026-10-25)

Bunker uses less memory. Low-memory phones get lower resolutions and a
texture size setting. The game's ad and analytics libraries are off, and
a calendar bug after iOS updates is fixed.

## 2026-10-25

### Calendar
- The Original calendar now keeps the next loop's game data next to the
  master data. Before, it saved the file's full path, but iOS changes that
  path on every app install, so the move to loop 2 would not have found
  the file. For calendars started earlier, the file moves the next time
  Pod Programs opens. [e37c1ed]

### Memory
- Bunker's server uses much less memory: about 140 MB instead of 256 MB
  while you play, measured on an Android emulator. It now reads game data
  from its files only when needed, instead of keeping it all loaded. It
  also gives freed memory back. [5cbe846]
- Closing the Archive now frees its memory. On Android the Archive runs
  in its own process, which ends when you close it. On iOS its server
  stops. Before, the server kept about 450 MB after you had opened the
  Archive. [5cbe846]
- On Android, closing Pod Programs restarts the launcher, which also
  frees the memory Tools used. [5cbe846]

### Display
- For phones with little memory, there are two lower resolutions, 540p
  and 640p, below the game's own 720p. [6c9c123]
- On Android, Texture size draws characters and places with half or a
  quarter of their texture detail. Menus stay sharp. On the emulator,
  half size used about 440 MB less graphics memory and looks almost the
  same. Quarter size is visibly softer. [6c9c123]

### Privacy
- The game's ad and analytics libraries stay off. On Android, Bunker
  removes their start-up hooks. On both platforms, it sets Firebase's and
  Facebook's own off switches. [c99044c]
- Unity's own analytics, which the game sent to Unity's servers, are
  turned off. On iOS the Adjust install tracker no longer starts. While
  you play, the game now contacts only Bunker's update check (and, on
  iOS, Apple's App Store). If you update Bunker in the app, this also
  applies to the game you have installed. [c99044c]

## 1.1.2 (2026-10-25)

The game starts without Google Play services, events run on their
original dates again, and an Android 17 crash is fixed.

## 2026-10-25

### Android
- The game starts on phones without Google Play services (de-Googled
  phones, Waydroid) instead of stopping on a black screen after the
  logos. Firebase's start-up check and the Lilium attestation waited for
  Play services. Bunker now answers both. The attestation fails, just as
  it does on phones with Play services, because Google shut SafetyNet
  down. The server never read the attestation. [22b6059]
- Fixed a black screen on Android 17: Unity's frame pacer destroyed a
  fence sync twice, which stopped the game. [22b6059]

### Calendar
- The Original calendar runs events on their original dates. The final
  game data keeps only one date range per row. Reruns and parked dates
  had overwritten the earlier runs, so events such as the NieR:Automata
  crossover never opened. Bunker restores the runs from 153 weekly global
  master data files (167 rows in 13 tables). Each rerun of an event
  chapter is a copy of that chapter, with the same quests. Content that
  later stayed open for good is now open from its first run. [c61c907]
- Pod Programs' schedule names more events (254 of 274). It looks up
  titles by their text id, so Automata shows as "Record: The Cage of
  Reincarnation". [c61c907]

## 1.1.1 (2026-10-23)

Weapon stories that never unlocked.

## 2026-10-23

### Weapons
- The Arc 2 ★2 weapons' stories now unlock. Apprentice Witch's Staff,
  Sorrowful Echo, Ivory, Ebony, Ceremonial Scimitar and Ritual Pike showed
  only their first story. Their later stories unlock on either of two
  quests, and the server didn't read those quests. For weapons you
  already own, the stories for quests you've cleared unlock the next time
  the game starts. [af34a15]
- When a quest opens several of a weapon's stories, clearing it now opens
  all of them, not just the first (Scar and Sin's stories 2-4). [af34a15]

## 1.1.0 (2026-10-23)

Summons work as their official notices said. Event summons return, the
official notices appear in the game, and on Android the game fills the
screen around the camera.

## 2026-10-23

### Display
- On Android the game now fills the screen around the camera. Before, it
  left a black bar beside the camera in landscape. Its buttons stay clear
  of the camera. Pod Programs → Display → Screen area can turn this off
  ("Keep clear of the camera"). [1b42855]

## 2026-10-22

### Summons
- Event summons return. The Event tab has leveled box summons for 31
  story events. Each is open for its event's dates plus two days, and any
  of the event's tickets can draw from it. Each level shows its main
  prizes. Level Up opens once they're all drawn, and the last level has
  Prize Replenishment. The main prizes come from an event guide where it
  lists them (17 events). Otherwise they are the event's own weapons and
  Advanced Handbooks. The rest of each box is modelled on the only box on
  record (Aurora Dynast, 2021): a level prize 35% of the time (30% on the
  last level), otherwise a common material. [61673b6]
- Mama's Dream moves to the Event tab, where the game shows its box
  screen and the prizes left. The Event tab opens once the story has
  opened side quests. [25f9571]
- 76 summons that are in the game data, but that Bunker left out, now
  run. They include Monthly Bonus and Bonus Summons, Healer & Support and
  its reruns, paid step-ups and others. Where a summon has a notice, it
  uses the notice's rules and dates. The last weekly summons (04-30-2023,
  Lars and Griff) reuse their 03-19 art and lineup. [0cc86f3]
- Ticket summons' panels show the characters their banner shows.
  [25f9571, 26b1f31]
- Lacrima Girl (153) is a regular summon again, and its Paid Gems Only
  twin (152) runs beside it. Fractured Weapon (163) also gets its paid
  twin (164). [0aa9980, 919e68e]

### Server log
- The saved server log says why the server last stopped unexpectedly. If
  the server crashes, the crash is kept and added to the log the next time
  the server starts. Exported logs include it. On Android 11 and later,
  the log also gives Android's reason for ending the server (for example
  low memory). Before, the log just stopped. [6e3fcd4]

## 2026-10-21

### Summons
- Summons cost what their official notices say. This covers price,
  regular or paid gems, free draws, use limits, daily draws and step-up
  steps (158 summons; Bunker had priced 81 of them differently). For
  2021-22 summons without a notice, the details come from archived
  in-game screenshots and social posts. [af52e6e, b15c461]
- Featured characters and weapons are the ones each notice lists (145
  summons). [ccf46d7]
- Guaranteed slots give what the notice promises (the featured character,
  one of a set, a ★4 character or weapon, one of an element, a ★4
  character you don't own). Step rate-ups and step bonus items also match
  the notices. Max Awakening summons bring their ★4 characters to
  awakening level 5. [35b60d6, 0e713f7, b2386de]
- The paid-only summons return. These are 88 Paid Gems Only summons that
  ran beside a regular one, each with its own art. Every ★4 drawn from
  them is a featured one, as promised. [403f4b4, c195942, 5c6013e]
- Ticket summons return, so you can use their tickets. They are ★★★ and
  ★★★★ Guaranteed, and the element and Argo ticket summons. The New
  Year's free ★★★★ summons return for their 2022 dates. [02ccfda, b2386de]
- Mama's Dream returns as a prize box. Each draw costs one ticket. It has
  the notice's prizes and gem stock (you have your own stock). Summons
  Details lists its prizes and what's left. [16cb647, 568b6ef]
- Summons Details lists a ticket summon's guaranteed-slot rates, says "no
  end date" instead of 2099/12/31, and shows days in UTC, as its labels
  say. [568665d]
- Added summons follow the calendar, like the game's own summons.
  Always-open ticket summons are listed after the summons of the day.
  [2926631]

### Notices
- The Notices screen shows the official notices. There are 947 of them,
  recovered from archives with their images, under News, Events and
  Issues. Each notice appears when the game clock reaches its date.
  Notices open inside the game. [2c1ab59]
- A summon's "i" button opens the notice that announced it (154 summons);
  the notice links to Summons Details and back. [2c1ab59]
- Builds include the notices. Updates download them only when a release
  has new ones. [aa8b064]

### Web builder
- iPhone and iPad builds on the website work again. They stopped at
  "Writing the IPA" because two of the packager's files were missing from
  the site. [36654fa]

## 1.0.2 (2026-10-18)

Safer master data imports and a quieter Android update.

### Files
- Import master data takes only master data. The file you pick must be a
  `.bin.e` file that decrypts to the game's tables. Bunker refuses any
  other file with a message and keeps the current master data. On iPhone
  and iPad the picker offers only `.e` files. [8c73a46]

### Updates
- On Android, Bunker no longer shows a false error over the installer's
  prompt after it hands over an update. [236618d]

## 1.0.1 (2026-10-15)

Summon fixes and smoother updates.

### Summons
- Step-up summons cost what their step pages in the game say. This covers
  the amount at each step, which steps are free, and whether only paid
  gems count. The prices come from all 429 step pages. Before, 33 of the
  43 step-up summons charged a made-up 2,000 / free / 3,000 / free / 5,000
  paid gems (for example Resolute Dress, now 3,000 / 1,500 / 3,000 / 1,500
  / 3,000 gems). [579fb8d]
- The Summon buttons now respond after you swipe the banner list. Above 30
  fps, the list could stop a fraction short of a banner far down the list.
  It then still counted as moving, so taps were ignored. [5c35088]

### Updates
- Network problems show as plain messages. Cancel shows only while the
  download can still be cancelled. Lunar Tear starts again when an install
  is refused. When you publish the web builder by hand, it builds the
  latest release. [4166ae0]

## 1.0.0 (2026-10-15)

The first release. Bunker now has a version. The launcher's About, the
Lunar Tear log and the web builder show it. From this version on, Bunker
can update itself: see Updates below and "Updating" in the README.
Everything before this date is part of 1.0.0 too.

## 2026-10-15

### Updates
- Every build knows its version: `1.0.0` for a release, `1.0.0+dev.<commit>`
  for any other build. About, the exported log, the server log and the web
  builder show it. [8ad1095, 01c86e0]
- When the launcher opens and the device is online, it looks for a newer
  release and offers it (⋮ › Check for updates turns this off). On
  Android, the phone rebuilds the app from Bunker's new files and the game
  files already in the app. Then Android asks you to confirm the install.
  Only builds signed with the public Bunker key can do this. iPhone and
  iPad build `Bunker-<version>.ipa` in Files and open the share sheet for
  SideStore, AltStore or a Mac. If the download is damaged, there is too
  little space or the install is refused, the app stays as it was.
  [6e7d8d3, b431cf7, aa9ebe8, e41af44, 8a020c9]
- Before a new version updates a save for the first time, it copies the
  save to Pod Programs' snapshots as "Before update" (the newest three are
  kept). An older Bunker refuses a save that a newer Bunker has updated,
  so it does not damage it. It also won't import such a save. [1389a05,
  1ebe33d, 8a020c9]
- Releases come from version tags. A workflow checks the tag, builds
  Bunker's own bundles (no game files), creates the GitHub Release with
  these notes and `update.json`, and publishes the web builder. Pushes to
  main only build. Release notes put each item on one line, without this
  file's line wrapping. [626f533, 0929939]

### Summons
- Fixed the crash after summoning on Android and iOS (often on Summon
  Again, a few minutes after starting the game). When text doesn't fit,
  the game's text builder makes its buffer only twice as big. A long text
  (the summon confirmation's "Available for purchase until") ran past the
  end of the buffer and damaged another game text. The game then crashed
  while freeing unused assets. Long texts now always fit. [0f82f23]

### Chapter summons
- A chapter summon appears in Summons only once its chapter's quest is
  cleared, as in the original game. The game never reads the server's lock
  flag. It shows every summon it receives as open, so all of them were
  listed. Drawing a locked one was refused, and the game went back to the
  title screen. [8673c63]

### Upgrades
- Glorious Success Rate Up campaigns raise the chance of a glorious success
  when you upgrade characters and weapons, as their names say. They use the
  game's own formula (+20 to +80 per thousand on top of the usual 10%).
  Before, the server treated them as a small experience bonus (2 to 8%)
  and did not change the chance. The server log records each roll and its
  chance. [da50bb5, 120704a]

### Step-up summons
- Multi-step summons move to the next step and show every step. The game
  builds the summon screen from one summon per step and shows the one for
  your current step. The server sent only step 1, so from step 2 on the
  screen was empty. A summon not drawn yet also stayed on step 1 after the
  first draw. Only the current step can be drawn. [fcb1f1e]
- Each summon has as many steps as the game has step pages for it (3 to
  5). Before, most had 5 steps and one had 7, so some showed blank steps.
  New Year's Luck of the Draw costs what its pages say: 3,000, free,
  2,000, free, 5,000 paid gems. Bunker still chooses the other step
  prices. A save that is past a summon's last step starts again at step 1.
  [fcb1f1e]

### Fortune draws
- The New Year and anniversary fortune draws (omikuji) now open with the
  Original calendar, on their original dates (seven draws, starting
  between weeks 23 and 134). When everything is open, they stay closed, as
  before. [d7eb4dd]
- A draw shows one of its fortunes at random (5 to 22 for each draw, from
  the game files). Before, the server sent the draw's own number, which
  has no result screen. The fortunes give no items, because the game data
  doesn't say which items they give. [d7eb4dd]

## 2026-10-14

### Server: missing game rules
- Event login bonuses: with the Original calendar, every dated login bonus
  card that is open that day takes one stamp a day, next to the everyday
  card. The game data has over a hundred of these cards, for events and
  anniversaries. Their rewards go to the gift box. A new calendar loop
  starts the cards again (it had also reset the everyday card's id). This
  does not happen with everything open, where the patched data keeps every
  card open.
- Weapon Evolve keeps each ability's level; a new slot starts at 1.
- Exploration pays by the score's grade (the game data has six). Each
  grade gives 5 to 30 stamina and its reward draws (1, or 11 on hard).
  Each draw gives gold or a costume or weapon experience material, and
  higher grades give more. Bunker chose the amounts; the game data has the
  grades, draw counts and ticket costs. Playing with tickets needs enough
  tickets.
- Labyrinth seasons now change. When you open a labyrinth in a new season,
  it pays the last season's reward for the furthest stage (the game plays it
  as the reach reward). Then the climb starts again: its quests and stage
  clear rewards reset, and accumulation rewards stay. Before, a labyrinth stopped showing every
  milestone after its season changed.
- Item shop: an early restock costs the gems the game shows (10, 30, 50 ...
  500, by the day's refresh count). The count starts at 1 each day, because
  the game failed to price a refresh at 0. The 17 items are the whole lineup
  in the game data.
- Beginner and comeback campaigns: a new player who has cleared the first
  quest gets 7 days of the beginner campaigns. Logging in after 28 to 30
  days away starts the comeback campaigns (7 or 14 days). Their quest and
  enhance campaigns now apply, and the server sends the game both tables.
- Arena battle point items (4001-4005 and the recovery shop refill) restore
  battle points.
- Chapter summons are real boxes. Each chapter's box holds the materials
  its quests drop (10 of each common, 6 uncommon, 3 rare, and 1 of the
  rarest, which are its targets). Drawn items are not put back. The box
  refills on the 1st of the month (as the game says), and you can reset it
  once the targets are drawn. The Featured Items panel shows the rarest
  with their counts, and the details page lists the box. Bunker chose the
  box contents; they are not in the game data.
- Enhancing a costume or weapon can be a great success, with the game's
  animation. The chance is 10%, and it gives 50% more experience (Bunker
  chose these values).
- The Summon button shows its "free" badge while a free daily summon is
  unused.
- Limited-time offers (the Limited shop's 34 packs) open for their original
  sale periods (the cell's term, or the shop's dates). These follow the
  Original calendar. The game data doesn't say what opened them for a
  player. Each can be bought once while open (other packs still restock).
  [8d6485d]
- Tests drive handlers with the original game data (BUNKER_TEST_MASTER).
  [94343e5]

### Special Gift Roulette
The menu's roulette (Global only) gave free gems after a video ad, up to 6
spins a day. No ad can be shown any more, so the button did nothing, and the
server answered a spin with a summon item.
- A spin now pays free gems: 10 (60%), 30 (25%), 50 (10%), 100 (4.7%) or
  3,000 (0.3%). The wheel shows 15 slices, but the rates were never
  published. Players saw mostly 10s and very rarely the 3,000, so the draw
  is weighted.
- The video is skipped. When the game asks ironSource for it, the
  "rewarded" event comes at once and "closed" on the next frame, as the SDK
  sent them. On Android, Bunker replaces IronSource.showRewardedVideo. On
  iOS, Bunker can't change the game's code, so it points the ad agent's
  entry at the same function.
- Emulator: six spins showed the result dialog and added gems, and the
  counter went down to the reset countdown. [5450aee]
- iOS: the SDK on iOS keeps its listeners in underscore-named fields and
  sends "closed" with UnitySendMessage (Android's event dispatcher doesn't
  run on iOS), so the patch does the same. Pod Programs > Summon rates sets
  the roulette's chances. They are saved in roulette_rates.json next to the
  save and read on the next spin. They must add up to 100%, and Default
  brings back the rates above. Fold and iPad: spins play the wheel and pay.
  [fcd818b]

### Storage: links survive an iOS update
iOS gives an app a new data folder path when the app is updated. The
cache's symbolic links held absolute paths, so after an update they all
pointed nowhere. The game then downloaded those files again on every start
(19 MB and 170 MB on the iPad) and could not save them through the broken
links. The roulette's own art failed to load for the same reason.
- Symbolic links now use relative paths. At start, Bunker points absolute
  or broken links at the server's copy again. A broken link is removed
  before a file is served.
- iPad: the first start repaired 110,765 links (188 MB) in about 4 minutes.
  The next update moved the folder again, and all links still worked and
  nothing was downloaded. [fcd818b]

### Original calendar: opens with the launch summons
The first summons opened 20 hours into the launch week (28 July 2021, 22:00
UTC). The game hangs on a summon page when no summon is open. So a calendar
started in those first hours showed an empty summon screen and got stuck
there.
- A loop now starts only when the launch summons are open. When needed, it
  moves the clock forward by a whole day (the daily reset keeps its hour).
  A new loop does the same.
- Calendars that were already started move forward at the next Deploy or
  Pod Programs visit. [52cca2b]

### Names
- Big Hunt is called Subjugation Battles, as in the game: in the Archive's
  Schedule, Pod Programs' calendar and patcher, and this changelog. [5a02b2d]

### Storage: game files stored once
The game keeps its own copy of every file it downloads from the in-app
server, so played content took up space twice. Each cached file is now a
link to the server's copy.
- Files already in the cache are linked when the server starts. New
  downloads are linked a few seconds after the game saves them. A file is
  linked only when its bytes match the server's copy.
- Bunker uses hard links where the system allows them. Android doesn't
  allow hard links for apps. iOS doesn't allow them for game files used in
  place from another folder. In those cases, files of 4 KB or more become
  symbolic links instead (a smaller file takes no more space than its
  link).
- The game rewrites cache files in place, so the link is removed before a
  file is sent again. This way a new download can never change the
  server's copy.
- Emulator: the 9,811 files already cached (1.3 GB) were linked in 12
  seconds. A full Download Data run then cached 126,975 files (15 GB),
  while storage grew by about 1 GB (the game's own index files and the
  links).
  iPad: 5,271 cached files linked, 636 MB saved. [e774947]

### Android: Deploy starting the game
- On a Galaxy Fold, Deploy failed to start the game most times. Android
  stopped the game's process because it took over 10 seconds to start. The
  check for empty cached files followed each cached file's link to the game
  files on shared storage. It now reads the links themselves and stops
  after 3 seconds. [81b68ec]

### iOS: start-up after a full download
- After the game's data is fully downloaded, iOS no longer stops the game
  while it starts. The check for empty cached files read each of the
  100,000+ cached files one by one, which took longer than iOS's 20-second
  launch limit. It now reads them in bulk and stops after 4 seconds.
  [07e7627]
- Linking a new download no longer reads every cache folder. Each asset
  request took about 0.2 s and now takes well under a millisecond, so
  Download Data runs at full speed again. [30d4235]

### Archive: Schedule
A new section lists the live service's dated content from the original
master data, in UTC. [f6fd958]
- **Timeline:** what started each month, linked to its entry.
- **Summons:** banner art, runs, shards, pity and leftover conversion, and
  each shard exchange's items (costumes link to their pages). Summons without
  a banner, or with only placeholder rows, take their shard exchange's dates,
  as on the server.
- **Events, shops, home banners and the rest:** event quests by difficulty,
  shop items with prices and limits, every home banner, login bonuses, Arena
  seasons, Subjugation Battles, mission passes, campaigns and fortune draws.
- **No date in the game data:** about 150 rows carry a placeholder date
  (mostly 19 Aug–16 Sep 2099) instead of their real dates. They are listed
  separately, not as "never ran". Each row shows whether its art and title
  are in the English files and whether the same target ran on a dated row.
- **Names:** 62 summons whose title exists only in their banner art are named
  from the art; Pod Programs' schedule uses the same names. 13 have no English
  title or art.
- The Schedule is built along with the index, so it opens at once.

## 2026-10-13

### Pod Programs: Original calendar
Content › Schedule can replay the live service from global launch (28 July
2021) instead of keeping everything open. [36e881f, f8051fe, 921b5b3, 356d2d1]
- **Game data:** events, summons, shops, seasons, missions, login bonuses,
  campaigns and item terms move forward by whole weeks to start at the current
  week. The main story, character lists, collections and the character viewer
  count as already released.
- **Moving ahead:** Next update, Next week, or Jump to a week or an update,
  with a preview of what opens, what is still paid and what is skipped. The
  calendar only moves forward, in whole days.
- **Speed:** real time, 2×, 3.5× or 7×, one week at a time at the daily reset.
- **Loops:** a loop is 144 weeks. The next loop's game data is built ahead,
  and the server starts it when a loop ends.
- **Server:** an Arena season's final rank reward is paid after it ends. Event
  items leave the inventory when their term ends. A new loop resets event
  quests, event missions, exchange shop purchases, the mission pass, login
  bonuses, Labyrinth seasons, Subjugation Battle records and limited summon
  progress. Subjugation Battles follow the game clock while the server runs.
  [356d2d1]
- **Speed** is saved with a Save speed button, so scrolling can't change it.

### Summons
- NieR:Automata Crossover Vol. 2 (launch and rerun) is offered and gives
  Vol. 1's Shard (Automata). The server used to skip it. [8ddce67]
- Leftover shards become Medals once, at the medal's conversion date. The
  summon screen shows the conversion once. Before, ended summons added the
  shards a second time. [77c1b59, c9b4c25]
- The ticket draw takes the Premium Summon Ticket (item 1002), not Gold.
  [77c1b59]
- Each summon's pity ceiling comes from its medal (50, 100, 150 or 200).
- Summons with a placeholder 2099 row (50, 58) are listed once and can be opened.
- With the calendar, featured items match catalog terms on original dates.
- The server sends the shard conversion popup until the next game start.
  The game only shows it when you open Summons, not when you return to it.
  [c9b4c25]
- Multi-step summons are one summon each, with 7, 5 or 3 steps from the game
  text (5 when unknown).
- Summons that start together get their own featured items: those their
  exchange shop also sells (e.g. Drakengard 3 rerun, FFXIV Resurrected).
- Chapter summons moved to ids 2100000+ (saved box progress moves with
  them), so "Mama's Dream" banners no longer open chapter 1 and 2 summons.
- 19 summons without a medal row get theirs from a matching exchange shop
  (Festive Dress, YoRHa Stage Play, Fortune's Dress, Blessed Dress, DQX,
  Yuletide and more).
- FFXIV (159) and Monthly Featured (414) reruns run on their shop's dates.
- Special summons follow their titles: free summons give one free 10-pull a
  day, "★★★★ guaranteed" ones a single 10-pull with a ★4 for 3000 gems, and
  "paid only" ones take paid gems. Bonus and newcomer summons are left out.
  [c83dcc1]
- Every draw includes a medal bonus, even an empty one. Without it, free
  summons hung. A used-up draw option is switched off, so the game can't
  send a draw that the server refuses (that restarted the game). [65dfca7]
- Summons with shards but no banner row are offered from their exchange
  shop's opening to two days before the shards convert: 106 weekly
  summons, 22 paid multi-step summons, Fortune's Dress and Blessed Dress.
  Pod Programs names them after their shards (e.g. "Weekly Summons B").
  Five without art are left out. [5d37688]
- Known issue: on the Android 16 emulator the game can crash (libil2cpp
  0x257da0c) during the first few summons after starting. A 6 October
  build without Bunker's display or server changes crashes the same way.
  The Galaxy Fold doesn't crash.

### Story events
- Chapter 6-4 (Levania's memory): the player could walk past Mama's lines and
  fall off the right edge of the map. The game misses a player who walks
  through an event's zone while a speech balloon fades out. Now that zone
  still counts. The fix applies on Android and iOS at every frame rate,
  including the game's own 30 fps. Chapter 6-7's tree still falls across the
  chasm. [4b4f8f8, 2e71e34]

### Server: behaving like the original game
Checked against the game's master data and the 3.7.1 client. [2aa0757]
- **Gifts:** claiming a gift now grants it. Before, login bonus rewards
  were lost. Expired gifts are dropped and reported. A gift over its storage
  limit stays in the box. Login gifts say "Earned from login bonus". The gift
  box filters and pages work, and history shows the newest 100.
- **Login bonus:** one stamp per day.
- **Duplicates:** duplicate costumes and companions from any source give their
  exchange items. Enhanced costumes and companions arrive at their proper level.
  Companions 49–51 and 53 below level 50 are raised to 50.
- **Summons:** a failed payment cancels the draw. Each chapter summon uses its
  own chapter ticket. The summon medal limit comes from master data.
- **Costumes:** level bonus stats and karma results now apply in battle.
- **Quests:**
  - Quest missions are judged from how the battle went and the deck used. They
    clear only on a win and pay when they clear.
  - Event, extra and Subjugation Battle first clears no longer lose their
    rewards after a story replay.
  - A lost or retired quest is marked "challenged", which unlocks quests that
    need it.
  - Quest bonus drops and key-item drop effects apply.
  - Recollections of Dusk locks the costumes and weapons used in a run.
  - Hidden stories and Lost Archives wait for the quests that unlock them.
  - Skips are refused without enough tickets or stamina.
- **Subjugation Battles:** pay only the highest score tier reached. Damage
  counts across all waves, and a crashed run no longer carries into the next.
- **Missions:** bosses defeated, Subjugation Battle knockdowns, reports, Arena
  play, wins, streaks and rank, library, ability level, exploration score and
  concert taps now count. 6,284 of 6,436 missions have rules.
- **Friends:** the Arena's computer players can be added as friends and sent
  support, so "Send a friend support" and "complete all dailies" can clear.
- **Profile:** shows the last deck used and its real total force.
- **Other:** exploring keeps natural stamina recovery. Visiting a cage ornament
  no longer marks its reward received.
- **Reliability:** an error in one request no longer stops the server. Database
  settings apply to every connection, and saves can't overwrite each other.

### Server: more of the original game
- **Daily reset:** days now start at 00:00 GMT-8, all year, as the game's own
  "Resets at 00:00 (PST)" says. Weeks start Monday 00:00 GMT-8. Older saves
  switch over without losing the week's Subjugation Battle and Arena
  results, and without a second daily reward on the day of the switch.
- **Daily quests:** quests that can be cleared a set number of times a day
  start over each day.
- **Stamina:** levelling up no longer lowers stamina that is above the maximum.
- **Shop:** limited stock refills each day, week or month, as the game data
  says, and a sold-out item can't be bought.
- **Storage limits:** items past the limit (999 weapons or memoirs, 99,999
  materials) go to the gift box, labelled as the game labels them. Summons,
  quests, missions and the shop all do this, and the shop shows its "sent to
  gift box" notice.
- **Debris** rewards are granted; they were dropped before.
- **Character viewer:** a field's unlock notice shows once, not on every visit.
- **Mama's summon banner** shows the latest chapter you've unlocked.
- **Missions:** 66 more missions count (6,350 of 6,436), including:
  - the Collection missions for sets of costumes;
  - event missions for a named weapon or costume;
  - "Update your profile comment" and the New Year missions.

  Event missions on Hard and EX Hard quests now match their quests.
- **Friends:** computer players each have their own level and total force.
- **Profile:** play history shows its 29 counts. The Cage's pedometer shows the
  distance walked.

### Server: fixes
- A new player's first load stopped at 60%. Two karma tables were sent as
  null; every table is now sent as a list. [ac566d3]

### iOS device tools
- `device.py hold` keeps a finger on the walking stick. The test controller
  runs under Xcode 27. [a937c20]

## 2026-10-10

### Docs
- README: summon details, server fixes, and where missions and the Arena were
  tested. [b74def2]

## 2026-10-08

### Server
- Arena against computer players: ladder, battles, points, rewards, defense
  battles and weekly results. [cb4988d]

## 2026-10-07

### Server
- Missions:
  - Daily, challenge, special and mission pass missions progress and pay their
    rewards.
  - Mission pass points and levels.
  - Progress already in a save counts once.
  - Rules come from the missions' names. [4683eba]
- Missing handlers added: the daily quest set reward, skipping several quests
  at once, costume level bonus confirmation, story choices, labyrinth season
  rewards, unread pop-ups and Portal Cage drops. [4683eba]
- Pod Programs → Summon rates sets the summon rates, which the game's Rates page
  shows. [4683eba]
- The summon Details page shows the banner's costs, exchange and item rates.
  [926046b]
- Friend actions are answered offline instead of failing. [b1d6100]
- A daily login counts for missions. Empty cached assets are dropped at game
  start, on Android and iOS. [108ec0a, 01660dc]

### Display
- Above 30 fps, battles move in whole 30 Hz steps. This fixes a crash in the
  summon reveal. [ecf7393]

### Archive
- Every costume is named. 10H's story variant is filed with her. Placeholder
  stills and blend layers are dropped. [2c4b9ac]
- Movies open full screen. The Archive is added to the iOS launcher. [be752ba]

### Launcher and docs
- About shows Bunker, its creator and credits. [0c34541]
- README: Archive and Display screenshots. [c9bb5d8]

## 2026-10-06

### Display
- Pod Programs → Display sets the frame rate (30, 60, 90, 120 or the screen's
  maximum) and resolution (1080p, 1440p or the screen's own). Walking and
  battles keep their 30 fps speed. [f81a3e9, da80e25]
- The same on iPhone and iPad, and Game Mode on both platforms. [1af9015]

### Archive
- Main-story lines show who says them, and chapters use the game's names.
  [fafe305]
- Stories are named by character or event; Library summaries are filed as the
  game files them. [f86dc2f, cf847b5]
- Weapons with art and 3D models; companions, memoirs, cast and enemies in 3D;
  a named gallery. [9fbc19c, 70a5056, 6c0d44f]
- Movies filed by season, title screen and announcement. The soundtrack is
  filed where each track is first heard, with every place it plays. [ef48d7a,
  b006fd2, ccc0fcd]
- Viewer fixes for very large models, and story characters' textures.
  [61ba3f8, 9ec5d22, b4b9c2a, 14f08b0]

### Docs
- README features section; display validation on the Fold, the iPad and the web
  build. [9a6b667, 52842c8, 4eaaf9c, e62b91d]

## 2026-10-05

### Archive
- A read-only Archive beside the game, with the story, records, movies and
  search. [fe481a0]
- Characters, costumes and a gallery, with textures decoded on the phone.
  [c524454]
- Voice lines and music, played on the phone. [cafcb97]
- A 3D viewer with costumes and character motions. [b0cc4bc]
- A full audit of every page and conversion, with the problems it found fixed.
  [187482b, 65baa4d]

### Web builder and launcher
- Web-built APKs are signed with a public Bunker key, and the download is fixed.
  [a37b411, a399acb]
- Internal identifiers renamed to org.veritr1x.bunker; existing installs update
  normally. [ffbb2f3]
- Mac: a Bunker menu with ⌘B opens the launcher. [a2ac31a]
- Pod Programs uses the launcher's colours. [c134238]

## 2026-10-04

### Launcher
- The game starts its server when reopened directly from Recent apps. [4c03fbb]
- Server self-checks, clear errors when another app holds a port, and an
  optional port offset. [1d9e1d8]
- Launcher and Pod Programs redesigned. The server log is kept between sessions.
  You can choose or start a player. [9a6db6a]
- Renamed to Bunker; the builds are now bunker.apk and bunker.ipa. [467a5eb]

### Docs
- README screenshots and a shorter description. [f2e727b, c7bd61f]

## 2026-10-03

### Platforms
- iPhone and iPad build: the server runs inside the game, offline. [d1045c2]
- Android:
  - Import shows progress with time left. [7372bbd]
  - Save backup import. [7372bbd]
  - The APK builds without apktool. [5f45d19]
  - The game keeps its own name, NieR. [1cf9aa8]
- Android 17: picked archives import correctly. [21f59cb]
- Android: the game reaches its own server even with VPN and proxy apps.
  [ea7b7b9]
- iOS: the launcher redraws after an import at launch. [0937b41]

### Game files
- The extracted resource dump can be imported directly, copying only revision
  0. [cdb901d, f126c53]
- Its .7z or .zip can be imported directly, or a folder used in place.
  [26858a8]
- Archive progress fixed; the iOS chooser matches Android. [328a1d0, 91d45fe]

### Web builder
- An in-browser builder, published by GitHub Actions. Your files are never
  uploaded. [37d74af, 9c70834]

### Docs
- Step-by-step build from a fresh clone; renamed outputs and repository URL.
  [24cd9ab, 7cfd8f0, 8cc3745, 7cd67f4, f6e7c95]

## 2026-09-20

- Android all-in-one launcher with pinned upstream projects. [649aab4]
