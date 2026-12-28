# One server for multiple devices

For independent saves, device pairing and per-player mod settings, see [optional multiplayer mode](MULTIPLAYER.md). The instructions below cover the default single-save mode.

Keep one save on a server and play it from an Android phone, an iPhone or iPad, and reincomp's
players on Windows and Linux. A device with no server set plays on itself, as before.

There is no password and no encryption: anyone who can reach the computer can play and edit the
save. Use it on your own network or a VPN.

## 1. Start the server

**With reincomp installed:** run `"Nier Reincarnation.exe" -server` on Windows or
`./Play.sh --server` on Linux. It serves that installation's save and game files and shows the
computer's name and address.

**Headless (without reincomp, from this repository):** you need
[`uv`](https://docs.astral.sh/uv/getting-started/installation/), the game's resource
dump and its master data file. For example, on Linux:

```sh
# 1. Create the environment (runtime and test dependencies)
uv sync --locked

# 2. bunker-server for this computer, from the release's downloads
chmod +x bunker-server-<version>-linux-x86_64

# 3. Import the game files, once
./bunker-server-<version>-linux-x86_64 import -assets ~/nier/files \
    -master 20240404193219.bin.e -dump resource_dump_android.7z

# 4. Start the server
uv run python scripts/serve.py --server ./bunker-server-<version>-linux-x86_64 \
    --data ~/nier/saves --assets ~/nier/files
```

If an iPhone or iPad will play, repeat step 3 with `-dump resource_dump_ios.7z` and no `-master`.
Step 4 prints the address to enter on the devices. Without `--server`, `serve.py` builds
`bunker-server` itself, which needs Go, protoc and make.

Open these ports in the computer's firewall, each plus the port offset (0 unless your builds use
another):

| Port | What |
|---|---|
| 8003 | game |
| 8080 | game files, settings for the devices |
| 3000 | accounts |
| 8090 | Pod Programs, second screen pages |
| 8091 | Archive |

A browser can open Pod Programs too, at `http://<address>:8090`. The pages answer at the computer's
IP addresses and its own name; for another name, such as a full DNS name, add `--name <host>` to
step 4 (repeatable).

## 2. Name the server on each device

- **Android:** ⋮ › Server, then the server's name or IP address. Deploy as usual.
- **iPhone and iPad:** ⋮ › Lunar Tear › Server. iOS asks once to use the local network.
- **Windows and Linux (reincomp):** ⋮ › Modify server › Another computer, then the Server host. In reincomp 0.7.1 and earlier: ⋮ › Server ports, then the Server host.

A device needs no game files of its own while a remote server is named. Clear the setting to play
on the device again; its own save is untouched.

## What comes from the server

- **The save.** It has one player: the device that signed in last plays, and any other device still in
  the game returns to the title screen.
- **Pod Programs and the Archive**, opened from each launcher as before. A change in Pod Programs
  that returns the game to its title screen does so on every device within a few seconds.
- **Display and Controller**, kept apart for Android, iOS, Windows and Linux and set in the
  server's Pod Programs from that device. These settings, the day reset and the language pack apply at
  the game's next start.

The second screen's Map, Battle and Bunker pages are served, but without live values yet.

## A Lunar Tear server

The server named on a device can also be a plain [Lunar Tear](https://github.com/Walter-Sparrow/lunar-tear)
server, started by its own wizard, on its usual ports: 8003 (game), 8080 (game files) and 3000 (accounts,
optional). Enter its name or IP address as above; Bunker detects automatically which kind of server answers.

- **The game** plays on that server, with its save, its master data and its rules. Bunker's own changes to the
  game's content, such as the event calendar and its summons, are not there.
- The server must announce an address the device can reach (its `--public-addr` and `--octo-url`, which the
  wizard sets): the game talks to that address after its first call.
- **Pod Programs** looks as it does on a Bunker server and acts on your live save on the server, as the
  game itself does, once you have opened the game once so Bunker learns the device's player. It can:
  - **copy that save to this device**, in Bunker's own save format (nothing is sent back, and a save the
    device already has is not touched), and then **make that copy the device's own save** to play it on
    the device's server; the save it replaces is kept as the backup;
  - **top up gems** — a private server grants paid purchases for free, so Bunker buys gem packs;
  - **claim the paid packs** — the shop's limited real-money packs (gold, enhancement and skill
    materials), each as often as the server allows;
  - **level up** costumes and weapons with the materials and gold you own;
  - **jump the main story** to the end of any chapter by replaying each quest the way the game reports it;
  - **[rewind the main story](#rewind-story-on-lunar-tear)** to the start of an earlier chapter if the server owner has enabled the extension;
  - **claim the rewards of finished missions**, all at once, with the game's own call. The server decides
    what each gives and leaves out the ones that have expired.

  After a change the game returns to its title screen and loads it.
- **Players, Items, Costumes, Weapons and Missions** show what the server has for your player, read only.
  Names come from the device's game files; without them, and for missions, a number is shown instead.
- **Display and Controller** on Android, iPhone and iPad set the device's own choices (frame rate,
  resolution, effects, stick and buttons), which the game uses from its next start. The upscaler, the
  scene's colours and the button bindings stay as they were. A Windows or Linux player sets these in its
  launcher.
- The programs that need Bunker's own server (the calendar, banners, Deck Builder, the editors, Language)
  are listed but off.
- **The launcher's home** shows your player on that server (name, level, gems, gold, stamina, daily
  missions, costumes and weapons) once you have opened the game once. Bunker reads them from a copy of the
  save, which it takes again whenever the home is shown while the game is signed in. Its cards open the
  matching program where there is one (Story Jump, Missions, the player, Items, Costumes, Weapons, Display).
- **The Archive** opens from the device's own game files on Android, iPhone and iPad, once they are imported
  there. Without them, and on Windows and Linux, it shows a note.
- **With the game files on the device** (Android, iPhone and iPad), Pod Programs is the device's own, in
  its usual list. A first group, Lunar Tear, holds the programs above that act on the server (the save
  copy, gems, paid packs, levelling up, Story Jump and mission rewards). Display and Controller work as
  usual. Players, Items, Costumes, Weapons, Upgrades, Memoirs, Missions and Deck Builder show the copy of
  your save, with the game's names and pictures, and change nothing: a note on each page says so, and the
  copy is taken again when Pod Programs opens and after each Lunar Tear program. Deck Builder suggests
  decks from that copy but cannot write one into the game. The content patcher, Summon rates, Mods, Gift,
  Language, Texture packs and Save data need Bunker's own server and are listed but off. Without the game
  files, and on Windows and Linux, the simpler page described above is shown instead.
- A build with a port offset reaches the Lunar Tear server on its ports plus the same offset.

### Rewind Story on Lunar Tear

Use an updated Bunker client and a Lunar Tear server built with [the rewind extension](../lunar-rewind/README.md).
An unmodified Lunar Tear server can jump forward. It declines a rewind when you request the preview.
If your host runs Bunker's own server, use [Story Jump in Pod Programs](PLAY.md#progress-and-inventory) directly.

From Season 3, open **Pod Programs → Story Jump** and choose **S2 · A · Hina · Prologue**
or **S2 · B · Yuzuki · Prologue**. Select **Review rewind**. Check the destination and clear
counts, then **Confirm rewind**. After the game returns to the title screen, sign in and choose
**Continue**. A review expires after five minutes or when the story moves.

The selected chapter becomes the active main story. Switching routes replaces Season 2
progress and clears later main-story progress. Some content may lock again. You keep your
inventory, level, completed tutorials and previously earned first-clear rewards. The other
route cannot pay those rewards a second time. Normal battles can still give drops, EXP and gold.

The server keeps one automatic backup per player. A later rewind replaces it. To undo the
change, ask the server owner to [restore your backup](../lunar-rewind/README.md#restore-one-player).
Restoring rolls back that player's progress and inventory changes since the rewind.
