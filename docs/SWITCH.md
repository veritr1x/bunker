# Switch homebrew

Use a Switch-enabled Bunker builder. The page says which editions it supports. A builder marked for emulator testing produces a development build. Use the console builder for your SD card.

## Make your NRO

1. Choose Switch. Select your original 3.7.1 ARM64 APK and the original master file from the same edition. Keep the resource dump on your computer for now.
2. Choose **Build**, then download the NRO. The page checks your files, prepares the master data and includes the notices pack automatically for both Global and JP.
3. Copy the NRO into its own directory under `switch` on the SD card. Put the extracted assets from that edition beside it. Allow 4 GB after copying for setup, caches and saves.
4. Run the NRO in full-memory homebrew mode. On first launch the game installs its local files, indexes the assets and prepares the shader library. This can take several minutes. Press **B** during shader preparation to start playing. The next launch resumes from disk.

| Edition | Original master file | Output |
| --- | --- | --- |
| Global | `20240404193219.bin.e` | `BunkerGlobal.nro` |
| Japanese | `20240405123139.bin.e` | `BunkerJP.nro` |

```text
switch/
  BunkerGlobal/
    BunkerGlobal.nro
    revision/
      0/
        list.bin
        assetbundle/
        resources/
```

Use `BunkerJP/` and `BunkerJP.nro` for JP. Both `revision/0` and `revisions/0` work. If you only have the extracted `0` folder, you can put that directly beside the NRO. Keep each edition in its own directory. Players newer than re[in]comp 1.17.0 offer new releases when they start and install them on the console. To update an earlier player, or to update by hand, close the game, back up the entire directory and replace the NRO. Leave the existing data and saves in place.

**Notices** and Premium announcements work offline from the NRO. You can leave any older `game/notices/notices.zip` on the SD card. The player ignores it. The console updater verifies the embedded pack and only downloads a replacement when the installed copy is missing, damaged or different from the one the new release needs.

The first launch with new artwork can spend several minutes on **Starting local Bunker** while the game prepares banners, especially on JP. Let it finish. Later launches reuse those files.

The builder keeps the original master data and the active patch inside your local NRO. The game uses the original to prepare **Content → Campaigns** and custom selections. If your earlier installation has no original file, rebuild the NRO and replace it with the game closed. The player keeps your managed content selection. Choose **Everything open** in Content to switch to the latest runs.

## Open Bunker

Tap the Bunker icon or press **+ and − together** to open Overview. A keyboard connected to the game can also use **Ctrl+B**. Select **Pod Programs** or **Archive** from Overview. The NRO serves the original Bunker pages, including their scripts, forms and help. Keep the server local. Desktop deployment, server configuration and operating-system file dialogs are unavailable in this build.

**Pod Programs → Display** uses the same form as the other players. Choose 30 FPS, 45 FPS, 60 FPS (default) or Unlimited. Unlimited removes the player's 60 FPS limit. The console or emulator can still limit presentation, and drawing more frames can increase power use. Choose 540p, 640p, 720p (default) or 1080p. The overlay, reflections, bloom, shadows, shadow-map size and cast strength are available. Save and restart the game to apply changes. The 1080p mode reserves a larger drawing surface and uses more memory.

The console version requests the system web applet. It needs permission to reach the NRO's local web server and has yet to be verified on hardware. The Ryujinx browser applet exits immediately. For emulator builds use the Windows launcher and Chromium bridge described in `switch/tools/ryujinx/README.md` in the matching reincomp checkout. The following controls apply to the emulator browser.

| In Bunker | Control |
| --- | --- |
| Select | Touch or left stick and A |
| Scroll | Right stick or D-pad up and down |
| Focus a link | L and R or D-pad left and right |
| Activate the focused link | ZR |
| Back | B |
| Overview | Y or − |
| Close | + |

If the player reports missing assets, verify that `list.bin`, `assetbundle` and `resources` are in the same extracted folder. Leave the APK and master file on the computer. The NRO already contains the files it needs from them. Keep the completed NRO private.

## Build and serve a local page

Use a prepared Bunker checkout and the empty NRO templates built from the matching reincomp source. Run `uv run --locked python scripts/notices.py` to prepare `inputs/bunker-notices.zip` before building the templates. The site builder checks the same pack against each template and serves one shared copy. Use `--notices` if you keep that file elsewhere.

Choose an empty output directory. For a single edition, omit the other runtime. To use the patcher from your current checkout, point `--switch-source` at reincomp and `--switch-pyodide` at a local Pyodide mirror.

```sh
python web/build_site.py --switch-only \
  --switch-source ../reincomp --switch-pyodide "$PYODIDE" \
  --switch-runtime ../reincomp/switch/BunkerGlobal.nro \
  --switch-jp-runtime ../reincomp/switch/BunkerJP.nro \
  --output .build/switch-site
python web/serve_switch.py .build/switch-site
```

The mirror needs `pyodide.js`, `pyodide.asm.js`, `pyodide.asm.wasm`, `python_stdlib.zip`, `pyodide-lock.json` and the locked wheels for lz4, msgpack and pycryptodome. The `pyodide/` directory from a compatible Windows browser kit also works. Both editions share this one offline copy. The worker checks each patched master against the edition's fingerprints in `game/regions.json`. After updating the source, prepare Bunker again and rebuild the runtime templates and the page together.

If you already have both Windows browser kits from the matching release, you can use their bundled patchers instead. Omit the other pair of flags for a single edition.

```sh
python web/build_site.py --switch-only \
  --switch-runtime ../reincomp/switch/BunkerGlobal.nro --windows-kit "$GLOBAL_KIT" \
  --switch-jp-runtime ../reincomp/switch/BunkerJP.nro --windows-jp-kit "$JP_KIT" \
  --output .build/switch-site
python web/serve_switch.py .build/switch-site
```

The launcher binds only to `127.0.0.1` and opens the local address in the default browser. Keep it running while building. For headless use, pass `--no-open` and open the printed URL. Use a separate output directory with `--switch-emulator` and `BunkerGlobal-emu.nro` or `BunkerJP-emu.nro` for emulator tests.

## Full platform page

The published builder offers Android, iPhone/iPad/Mac, Windows, Linux and Switch. To rehearse it locally,
add these flags to the normal site build with both mobile bundles, the regional Windows kits and prepared
runtimes, the Linux release pins and the notice bundle. In the Global Windows kit, place
the [FontTools wheel for Pyodide 0.28.3](https://cdn.jsdelivr.net/pyodide/v0.28.3/full/fonttools-4.56.0-py3-none-any.whl)
next to `pyodide/pyodide-lock.json`. The Pages workflow downloads this wheel automatically.
The builder checks its name and SHA-256 against the lock before including it. This lets Android
and Apple builds use the same local Python runtime as the other platforms.

```sh
--pages --switch-source ../reincomp \
  --switch-runtime ../reincomp/switch/BunkerGlobal.nro \
  --switch-jp-runtime ../reincomp/switch/BunkerJP.nro \
  --output preview/bunker --jp-output preview/reincomp
```

When using a staged JP companion, replace the JP kit, runtime, Linux pin and output flags with
`--jp-companion preview/reincomp/desktop-jp.json`. Serve both directories from the same origin.
To preview them together, run `python web/serve_switch.py --full preview` and keep the window open.
The local launcher only serves the two generated directories on loopback.
Use the matching re[in]comp source so the worker checks the current master-data profiles for each region.
The two editions can reuse the Windows worker files when the contents match.

Pages accepts only empty console templates built for the same release. Each site stores its template
compressed. The browser verifies the expanded size and SHA-256 before adding the player's local inputs.
Keep the downloaded NRO, APK, master file and extracted resources off the public site.
