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

A browser can open Pod Programs too, at `http://<address>:8090`. They answer at the computer's IP
addresses and its own name; for another name, such as a full DNS name, add `--name <host>` to
step 4 (repeatable).

## 2. Name the server on each device

- **Android:** ⋮ › Server, then the server's name or IP address. Deploy as usual.
- **iPhone and iPad:** ⋮ › Lunar Tear › Server. iOS asks once to use the local network.
- **Windows and Linux (reincomp):** ⋮ › Modify server › Another computer, then the Server host. In reincomp 0.7.1 and earlier: ⋮ › Server ports, then the Server host.

A device needs no game files of its own while a remote server is named. Empty the setting to play
on the device again; its own save is untouched.

## What comes from the server

- **The save.** It has one player: the device that signed in last plays, and another still in
  the game returns to the title screen.
- **Pod Programs and the Archive**, opened from each launcher as before. A change in Pod Programs
  that returns the game to its title screen does so on every device within a few seconds.
- **Display and Controller**, kept apart for Android, iOS, Windows and Linux and set in the
  server's Pod Programs from that device. They, the day reset and the language pack apply at
  the game's next start.

The second screen's Map, Battle and Bunker pages are served, without live values yet.
