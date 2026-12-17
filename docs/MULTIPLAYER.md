# Separate players on one Bunker server

This is an opt-in development feature. The existing [single-save server](REMOTE.md) and on-device play remain the defaults. Different accounts can play at the same time. Each account has one active game. Use a trusted LAN or private VPN and one server process per multiplayer directory.

## Set up the host

Use the updated Bunker checkout and binaries on both ends. Older launchers do not understand a pinned server address. The Apple silicon Mac uses the iOS app and iOS game assets. A Mac can also run the standalone server.

1. Follow [the import steps](REMOTE.md#1-start-the-server) with a separate copy of the game assets. Use the correct game edition and include the iOS dump if an Apple device will play. Publishing a pack can rebuild this copy of the master data.
2. Create a new, private save directory through the account command below. Use a separate account for each player. An existing single-save game.db cannot be converted by these commands.
3. Start the host directly. Use the address of the computer's LAN or VPN interface. Replace 192.168.1.20 in this example. Run these commands from the same directory. On Windows use .\bunker-server.exe in place of ./bunker-server.

```sh
./bunker-server -data ./players -create-account alice
./bunker-server -data ./players -create-account bob
./bunker-server -multiplayer -listen 192.168.1.20 -data ./players -assets ./files -self-test
```

Each account command prints a random password once. Keep it private and pass it to the intended player separately. A first login starts a new game profile. Give players the server address with the public key printed at startup, replacing the literal word `host` with the address, for example `192.168.1.20~<64 hex digits>`. Verify this key with the host owner. The password and device pairing travel over a TLS connection to that pinned key. Do not copy a device's pairing key to another installation.

Allow TCP ports 8003, 8080, 3000 and 8090 only from trusted devices. Add the same port offset on both ends if applicable. For play on the host computer, bind the server to its LAN address so the forwarder can bind loopback. Keep the normal hosted management service and Archive closed. The multiplayer server provides its own restricted Pod Programs page. Do not run scripts/serve.py against this directory.

## Connect and switch devices

- In **Server** on phones or **Modify server → Another computer** on Windows and Linux, enter the full address including the public key. On iPhone, iPad and Mac the Server option is under Lunar Tear.
- Open **Pod Programs**, enter your account and password and give the installation a name. Wait a few seconds for sync, then choose **Deploy**. Sign-in is remembered for this installation and host.
- To move a game, finish the current battle first. On the new device choose **Switch to this device** and start the game within five minutes. Opening the launcher or pairing by itself leaves the old game running. Successful game authentication replaces the old session. Its next request will be rejected. Other accounts stay online.
- Use **Remove** to revoke a paired device or **Sign out** to unpair this installation. To return to local play clear the server field. A server restart clears active games and pending switches. Paired devices remain registered.

## Mod settings

For the ten built-in player switches, each device reads the first explicit choice in this order.

1. **This device** for the paired account
2. **My player**, shared across that account's installations
3. The published pack's player effects, then host defaults in `players/player-defaults.json`
4. The installation's original settings

Choose **Inherit** to remove an override. The page shows the effective source. For example, set **Real-time battles** to **On** under **My player** on Windows, then choose **Off** under **This device** on Android. Relaunch after changing startup or camera options. Hosts can set a baseline by writing `{"realTimeBattles":false}` to the defaults file. Table edits, rewards, shop rules and other authoritative game changes are server-wide.

## Publish portable ZIPs

With the server stopped, run the following from the prepared Bunker checkout using Python 3.11. Supply all selected ZIPs in dependency order every time. Keep a copy of the originals. The optional options file maps pack IDs to option values.

```sh
python -m pip install -r scripts/requirements-test.txt
python scripts/shared_mods.py --data ./players --assets ./files --pack ./first.zip --pack ./second.zip
python scripts/shared_mods.py --data ./players --assets ./files --clear
```

The last command removes the selection. Restart the server after publishing. Publication compares server edits and gameplay settings across Windows, Linux, Android and iOS. It supports table edits, typed effects, follow cameras and portable stories. The player sees pack names, versions and ZIP hash prefixes. Optional story data, sandboxed camera programs and field controls require device approval for each new media revision. The forwarder checks file hashes before activation. It keeps shared downloads apart from the local mod library.

Native libraries, bundle replacements, field stages, encounters, campaigns, battle AI and techniques cannot be published in this mode. Local players can use the updated **Mods → External mods** manager. The `cameraProgram` field runs in the follow camera.

## Scripted field controls

An external ZIP may declare one `gameProgram` with a `file` such as `controls.wasm`. It can read logical buttons and combinations, request movement, draw up to eight text or touch controls, and temporarily change loaded animations or compatible costume parts on a specified field actor. The re[in]comp creator kit includes `docs/game-hooks.md`, `sdk/field/game.h` and a sample builder. Run `python build/native_player/tests/run_game_hooks.py --sample field-controls.zip` from that kit to build a two-button movement demo.

Use the same publishing command as for stories. Only one selected pack may provide a field program. Each device must approve the new revision and have an updated game player. The server distributes a hash-checked `game-v1.bin` containing the program and its allowed resources. Devices run the guest locally in the import-free interpreter. The shared server never runs it or synchronizes movement between players. The host restores the actor on exit or a failed frame. Missing clip names and incompatible renderers leave the corresponding selection unavailable. Revoking the download removes the shared program on the next sync.

## Backups and limits

Stop the host and back up the entire private data directory and matching asset tree together. Include players.db, game.db, multiplayer.key, the enabled marker and published pack state. The usual single-save ZIP does not preserve account mappings. Keep backups private. Protect access to the machine and the local forwarder.

This version provides no public registration, password recovery, live pack replacement or migration of existing single saves. The general save editor, Archive, legacy transfers and player-specific panel web rewards are unavailable through the shared player portal. Test on spare data before deploying it for other players.
