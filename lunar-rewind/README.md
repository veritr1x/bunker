# Rewind Story for Lunar Tear

This optional server build adds Rewind Story to plain Lunar Tear v1.0.5
(`9e88aeb`). Use it with a Bunker client built with the same feature.
Bunker's own server already supports rewinding in Story Jump.

## Enable on an existing Lunar Tear host

1. Stop the game server. Make a separate backup of the database and keep the previous server binary.
   Use a database compatible with the pinned version. This build does not migrate databases from other versions.
2. Run the supplied `lunar-tear` binary in place of the usual Lunar Tear **game service**, from the
   same working directory, with the same database, game files, ports and launch arguments. On Windows
   the binaries end in `.exe`. Keep the existing `octo-cdn` and `auth-server`. The game service retains
   the upstream master path `assets/release/20240404193219.bin.e`.
3. Connect from the updated Bunker client and open the game once. In **Pod Programs → Story Jump**,
   choose an earlier chapter, then **Review rewind → Confirm rewind**. To switch at the beginning of
   Season 2, choose **S2 · A · Hina · Prologue** or **S2 · B · Yuzuki · Prologue**. Sign in again
   from the title screen and choose **Continue**.

The extension runs over the existing game port and uses the player's game session. Only the signed-in
player can be rewound. The server checks the current checkpoint against the preview, which is valid for
one use within five minutes. It stores the player's backup and applies the edit in a single SQLite
transaction. The backup table is created on first use. New rewinds replace that player's last backup.

## Restore one player

The server log records the numeric user ID for each successful rewind. Stop the server, make a separate
database backup, and run the matching offline tool with the database path and that user ID. For example,
to restore player 7 on Linux, run

```sh
./restore-rewind -db db/game.db -user 7 -confirm
```

On Windows use `.\restore-rewind.exe` with the same arguments. Restart the server after the command
succeeds. This restores that player's saved state, including inventory, to the moment before their last
rewind. It consumes the backup and discards progress earned since. Other players are unchanged.
The restore command is only available to the host with access to the database.

## Build from source

From the Bunker checkout with its submodules initialized, use the project's Python environment, Git,
Go, protoc, protoc-gen-go and protoc-gen-go-grpc. The build stages the pinned server in a temporary
directory and leaves the submodule and normal Bunker server unchanged.

```sh
uv run python scripts/build_lunar_rewind.py --out .build/lunar-rewind --test
```

The optional integration tests use `BUNKER_TEST_MASTER` and `BUNKER_TEST_MASTER_JP` for the paths to
the Global and Japanese master files. Each edition without a path is skipped. The other tests include
rollback after a failed backup and hiding paid quests until the new playthrough starts.

For a Bunker client built from source, run `scripts/prepare.py` and regenerate the Go protobuf
bindings with `make -C server proto` before building your target as usual. The client includes
the remote controls and the updated forwarder. A stock Lunar Tear host will decline a rewind.
