# One server, every device

One player can keep the save on a computer and play it from an Android phone, an iPhone or
iPad and reincomp's players on Windows and Linux. The computer runs Lunar Tear and Pod Programs;
each device's launcher passes the game's ports on to it, so the game on the device still talks
to 127.0.0.1 and nothing in it changes. With no computer named a device plays on itself, as before.

There is no password and no encryption: the traffic is plain HTTP and gRPC, and anyone who can
reach the computer's ports can play and edit the save. Use it on your own network or a VPN.

## The computer

Both programs take the same save folder, the same game-files folder and the same port offset
(0 unless your builds use another). Import the game files once for each platform that will play;
Android and iOS files are kept side by side.

```sh
bunker-server import -assets <game files> -master 20240404193219.bin.e -dump resource_dump_android.7z
bunker-server import -assets <game files> -dump resource_dump_ios.7z        # only if an iPhone or iPad plays
```

Then start both programs with one command, from this repository:

```sh
python3.11 scripts/serve.py --data <saves> --assets <game files> [--port-offset <N>]
```

It starts `bunker-server` and Pod Programs with a control token made for this run, prints the
computer's addresses and the ports the devices use, shows both programs' output, and stops both
on Ctrl+C or when either ends. Pod Programs' own files go in `pod-programs` beside the save
folder (`--tools` for another). `--listen` takes `0.0.0.0` (every network, the default) or one
of the computer's addresses. It runs `.build/bunker-server`, built with Go after
`scripts/prepare.py` when missing (delete it to rebuild after an update), or a release's with `--server <bunker-server>`. The Python
that runs it needs `scripts/requirements-test.txt` installed; it names what is missing.

By hand, that is two programs sharing a token: `bunker-server -data <saves> -assets <game files>
-listen 0.0.0.0 -port-offset <N> -control 127.0.0.1:0` with `BUNKER_CONTROL_TOKEN` set to 16 or
more random characters prints `{"control":"<url>"}`, and `PYTHONUTF8=1 python3.11
android/app/src/main/python/desktop_runtime.py` takes the same `--data`, `--assets`,
`--listen` and `--port-offset`, that `--control <url>` and `--tools <folder>`, with the same
token in its environment.

The devices reach these ports, each plus the offset; open them in the computer's firewall:

| Port | What |
|---|---|
| 8003 | game |
| 8080 | game files, settings for the devices |
| 3000 | accounts |
| 8090 | Pod Programs, second screen pages |
| 8091 | Archive |

## The devices

- **Android:** ⋮ › Server, then the computer's name or IP address. Deploy as usual.
- **iPhone and iPad:** ⋮ › Lunar Tear › Server. iOS asks once to use the local network.
- **Windows and Linux (reincomp):** Server host under Server ports.

Each build must use the computer's port offset. A device needs no game files of its own while
a computer is named. Empty the setting to play on the device again; its own save is untouched.

## What comes from the computer

- The save. It has one player: the device that signed in last plays, and another device still
  in the game returns to the title screen on its next step.
- Pod Programs and the Archive, opened from each device's launcher as before. A change in
  Pod Programs that returns the game to its title screen, made from any device or browser,
  does so on every device that plays within a few seconds, as on a phone's own server.
- Display and Controller, kept apart for Android, iOS, Windows and Linux, and set in the
  computer's Pod Programs from that device. They, the day reset and the language pack are
  fetched before the game starts, so a change to them applies at the next start; if the computer cannot be asked, the device's last ones are used.

The second screen's Map, Battle and Bunker pages are served, without live values yet.
