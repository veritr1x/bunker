# Bunker

Play **NieR Re[in]carnation** offline. Bunker runs the game and its Lunar Tear server on your device. Once setup is complete, even in-game downloads come from your local files.

**[Open the builder](https://veritr1x.github.io/bunker/)** · [Installation guide](docs/SETUP.md) · [What's new](CHANGELOG.md)

## What you need

Use your own **version 3.7.1** game files. The builder processes the game and master data locally in your browser.

| Where you play | Original game file | Resource pack for first launch |
| --- | --- | --- |
| Android, Windows or Linux | ARM64 APK, also split (`.apkm`, `.xapk` or `.apks`) | `resource_dump_android.7z` |
| [Switch homebrew](docs/SWITCH.md) (experimental) | ARM64 APK | Extracted Android `revision/0` directory |
| iPhone, iPad or Apple silicon Mac | Decrypted IPA | `resource_dump_ios.7z` |

Match the master data to your edition.

- **Global** — `20240404193219.bin.e`
- **Japanese** — `20240405123139.bin.e`

<a name="build-in-your-browser"></a>

## Start playing

1. [Choose your platform](https://veritr1x.github.io/bunker/), select the game file and matching master data, then choose **Build**.
2. Install or open your build as shown below.
3. For Switch, follow the [SD card setup](docs/SWITCH.md#make-your-nro). On other platforms, select **Game files → Choose** in Bunker, pick the resource pack and wait for the import. Select **Deploy** if the game doesn't open automatically.

<a name="5-get-the-game-files-onto-the-device-about-21-gb"></a>

Allow about **25 GB free** in addition to the archive for a local import. You can also [use an extracted folder](docs/SETUP.md#game-files).

| Platform | First launch |
| --- | --- |
| <a name="play-on-android"></a>[Android 9+](docs/SETUP.md#play-on-android) | Install the APK. The builder uses a [public signing key](docs/SETUP.md#android-signing). |
| <a name="play-on-iphone-or-ipad"></a>[iPhone or iPad](docs/SETUP.md#play-on-iphone-or-ipad) | Sign and sideload the IPA. |
| <a name="play-on-a-mac"></a>[Apple silicon Mac](docs/SETUP.md#play-on-a-mac) | Sign the iPad app with a profile that includes your Mac. |
| <a name="play-on-windows"></a>[Windows x64](docs/SETUP.md#play-on-windows) | Keep the EXE and PAK together. Open the EXE. |
| <a name="play-on-linux"></a>[Linux x64](docs/SETUP.md#play-on-linux) | Extract the TAR and run `./Play.sh`. The first launch downloads the runtime. |
| [Switch homebrew](docs/SWITCH.md) | Use a Switch-enabled builder. Copy the NRO and `revision/0` together, then start in full-memory homebrew mode. |

Windows and Linux use [re[in]comp](https://github.com/veritr1x/reincomp). Keep Global and Japanese installs in separate folders.

<a name="features"></a>

## Inside Bunker

- **[Pod Programs](docs/PLAY.md)** lets you follow the event calendar, pick banners, build a deck, manage saves or try real-time battles.
- **[Archive](docs/LAUNCHER.md#what-opens-where)** lets you revisit stories, browse artwork, listen to music and view 3D models.
- **[One save across devices](docs/REMOTE.md)** works on a trusted network or VPN. The server has no password or encryption.

## Troubleshooting

[Fix setup issues](docs/SETUP.md#troubleshooting) · [Back up or update](docs/SETUP.md#updating) · [Controller guide](docs/PLAY.md#controllers) · [Switch launcher designs](docs/LAUNCHER.md#switching-designs)

[Build from source](docs/SETUP.md#build-from-source) · [Contribute a translation](CONTRIBUTING.md) · [Credits](android/THIRD-PARTY.md) · [Privacy](docs/PRIVACY.md) · [License](LICENSE)

Bunker is an unofficial, experimental hobby project built with extensive AI assistance from OpenAI Codex and Anthropic Claude. NieR Re[in]carnation is by SQUARE ENIX and Applibot.
