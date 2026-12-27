# Texture packs

A texture pack replaces some of the game's files with others, most often larger textures. Players
add packs in **Pod Programs › Texture packs** and switch each one on or off. Bunker ships no pack
and names none: a pack is something a player brings, like the game files.

This page is for people who make packs.

## What a pack is

A pack is a **zip** file (zip64 is fine; entries may be stored or deflated) that holds an index and
the replacement files, and nothing else:

```
pack.json
bundles/<object id>.assetbundle
bundles/<object id>.assetbundle
…
```

Each file under `bundles/` replaces one of the game's asset bundles. It is the bundle exactly as
the server sends it to the game: a complete Unity asset bundle, masked the way the game's own
files are. Bunker does not open it, convert it or build it.

A pack only replaces files the game already has. It cannot add new ones.

## pack.json

```json
{
  "format": 1,
  "id": "ui-2x",
  "name": "UI art 2×",
  "version": "1",
  "platform": "android",
  "list_md5": "0123456789abcdef0123456789abcdef",
  "scale": 2,
  "about": "Menus, icons and card art at twice the size.",
  "bundles": {
    "<object id>": {"path": "ui)costume)ch008001)ch008001_full", "size": 5123456, "crc": 123456789, "md5": "…"}
  }
}
```

| Field | Meaning | Limits |
| --- | --- | --- |
| `format` | The format of this file. | `1` |
| `id` | Names the pack. The Android and iOS builds of one pack share an `id`. | Lower-case letters, digits and hyphens, 1 to 40 characters |
| `name` | Shown on the page. | Plain text, up to 80 characters |
| `version` | Shown on the page. | Plain text, up to 40 characters |
| `about` | One or two sentences, shown under the name. | Plain text, up to 400 characters |
| `platform` | The game files the pack was made from. | `android` or `ios` |
| `list_md5` | The md5 of the `list.bin` (in `revisions/0`) the pack was made from. | 32 lower-case hex digits |
| `scale` | How many times larger each side of the pack's textures is; `1` for a pack that keeps their size. | 1 to 8 |
| `bundles` | The replaced files, by the object id the game's list gives them. | At least one |

For each bundle:

| Field | Meaning |
| --- | --- |
| `path` | The path the game's list gives this object id (for example `ui)costume)ch008001)ch008001_full`). |
| `size` | The size of the pack's file, in bytes. |
| `crc` | The CRC-32 of the bundle's whole uncompressed block stream (every block, in order), as in the game's own list. It is not the CRC of the file, nor of its first block. |
| `md5` | The md5 of the pack's file, in lower-case hex. |

Object ids are letters, digits, `_` and `-` (1 to 64 characters). `pack.json` may be up to 64 MB. A bundle may
be up to 4 GB and a pack's bundles up to 256 GB in all.

## One pack, one platform

Android and iPhone/iPad load different files, so a pack is made for one of them. The Windows and
Linux players use Android's files and take `android` packs. To offer a pack for both, make two zips
with the same `id`.

A pack **fits** a player's game files when its `platform` is theirs, its `list_md5` equals the md5
of their `list.bin`, and every object id it names is in that list under the path the pack states.

## What Bunker checks

When a pack is added:

- `pack.json` is read first. A pack whose index is not valid, or that does not fit the game files
  on the device, is refused before its bundles are downloaded.
- The zip must hold exactly `pack.json` and one file under `bundles/` for each entry of the index,
  named by its object id. If there is anything else, or a file is missing, the pack is refused.
- Each file is checked against the index's `size` and `md5` as it is written. If a file differs,
  the pack is refused and none of it is kept.

Each time the server starts, a pack that is switched on is checked again: if it no longer fits (the
player changed game files) or one of its files is missing, none of it is served.

Bunker does not check what is inside a bundle. The game loads a pack's bundle as it loads its own
files, so a bundle the game cannot read may stop it at a loading screen; switching the pack off in
Pod Programs brings the original files back.

## Order

Several packs can be on at once. When two replace the same file, the one switched on later is
used: the whole file, so two packs cannot each change a part of one file. The page lists the packs
that are on in that order, the later ones lower, and Move up and Move down change it. A file the
language pack rebuilt is the language pack's, whatever the texture packs hold.

## Memory

A texture twice as large on each side takes about four times the memory while it is loaded, on the
device and on its graphics chip. `scale` tells Bunker how large a pack is, so the page can warn on
devices with little memory. On Windows and Linux the players keep textures uncompressed, which
takes even more memory. A player whose game closes by itself can switch packs off, or set
Display › Textures to Half.

## How a player adds a pack

In Pod Programs › Texture packs, give a link to the zip or choose a file on the device. A link must point to a
host that serves byte ranges (the same hosts a link to the game files can use). A new pack is off
until it is switched on; switching sends the game to its title screen, where it downloads the
changed files.

## Changes while the game is closed

The game asks for the files its start needs (the picture on its title screen) before it asks which
files changed, and takes only the files it was last told about. So Bunker remembers which packs the game
was last told about and goes on sending their files until the game asks again, at its title screen. A
pack removed meanwhile is gone from the page at once; its files are deleted when the game next starts.
A pack added again under the same id replaces the files at once.
