# Switch homebrew

Use a Switch-enabled Bunker builder. The page says which editions it supports. A builder marked for emulator testing produces a development build. Use the console builder for your SD card.

## Make your NRO

1. Choose Switch. Select your original 3.7.1 ARM64 APK and the original master file from the same edition. Keep the resource dump on your computer for now.
2. Choose **Build**, then download the NRO. The page checks your files, prepares the master data, and packages both inputs locally.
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

Use `BunkerJP/` and `BunkerJP.nro` for JP. Both `revision/0` and `revisions/0` work. If you only have the extracted `0` folder, you can put that directly beside the NRO. Keep each edition in its own directory. To update, close the game, back up the entire directory and replace the NRO. Leave the existing data and saves in place.

## Open Bunker

Tap the Bunker icon or press **+ and − together** to open Overview. A keyboard connected to the game can also use **Ctrl+B**. Select **Pod Programs** or **Archive** from Overview. The NRO serves the original Bunker pages, including their scripts, forms and help. Keep the server local. Desktop deployment, server configuration and operating-system file dialogs are unavailable in this build.

**Pod Programs → Display** uses the same form as the other players. On Switch you can set the frame rate to 30 or 60 FPS and the resolution to 540p, 640p, 720p (default) or 1080p. The overlay, reflections, bloom, shadows, shadow-map size and cast strength are available. Save and restart the game to apply changes. The 1080p mode reserves a larger drawing surface and uses more memory.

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

From a prepared Bunker checkout, provide empty Switch runtime templates and the matching regional Windows browser kits. The kits supply the existing master-data worker and its dependencies. For a single region, omit the other pair of flags. Choose an empty output directory.

```sh
python web/build_site.py --switch-only \
  --switch-runtime ../reincomp/switch/BunkerGlobal.nro --windows-kit "$GLOBAL_KIT" \
  --switch-jp-runtime ../reincomp/switch/BunkerJP.nro --windows-jp-kit "$JP_KIT" \
  --output .build/switch-site
python web/serve_switch.py .build/switch-site
```

The launcher binds only to `127.0.0.1` and opens the local address in the default browser. Keep it running while building. For headless use, pass `--no-open` and open the printed URL. Use a separate output directory with `--switch-emulator` and `BunkerGlobal-emu.nro` or `BunkerJP-emu.nro` for emulator tests.

For a full Bunker page, add the runtime options to the normal site build with the corresponding Windows kits. Only the console runtime is accepted there. Publish only the generated game-free site. The site builder rejects a runtime that already contains a mounted game image.
