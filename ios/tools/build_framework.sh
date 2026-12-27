#!/usr/bin/env bash
# Build LunarTear.framework: the Go server (static archive) plus the launcher.
# Usage: build_framework.sh <patched-master.bin.e|none> <output-dir> [original-master.bin.e]
# The original master data lets Tools' content presets start from it. Pass
# "none" to build without master data, as the web builder's bundle does; the
# player's own master data is added when the IPA is made.
# Set LUNAR_IOS_SIMULATOR=1 for an Apple-silicon simulator build (testing only).
set -euo pipefail
root_dir="$(cd "$(dirname "$0")/../.." && pwd)"
master="$1"; out="$2"; original="${3:-}"
min_ios=14.0
if [ "${LUNAR_IOS_SIMULATOR:-}" = 1 ]; then
    platform=iphonesimulator; target="arm64-apple-ios$min_ios-simulator"; work="$root_dir/.build/ios-simulator"
else
    platform=iphoneos; target="arm64-apple-ios$min_ios"; work="$root_dir/.build/ios"
fi
sdk="$(xcrun --sdk $platform --show-sdk-path)"
clang="$(xcrun --sdk $platform -f clang)"
mkdir -p "$work" "$out"
version="$(uv run --locked --project "$root_dir" python "$root_dir/scripts/version.py")"
test -f "$root_dir/server/gen/proto/user.pb.go" || { echo "Generate protobuf first: cd server && make proto" >&2; exit 1; }

# The bridge is shared with Android. Its JNI file is compiled only for Android.
(cd "$root_dir/server" && env GOOS=ios GOARCH=arm64 CGO_ENABLED=1 \
    CC="$clang -isysroot $sdk -target $target" \
    CGO_CFLAGS="-isysroot $sdk -target $target" \
    CGO_LDFLAGS="-isysroot $sdk -target $target" \
    go build -buildmode=c-archive -trimpath -ldflags="-s -w -X lunar-tear/server/internal/bunkerversion.Version=$version" -o "$work/liblunar.a" ./cmd/android-bridge)

field_target=aarch64-apple-ios
if [ "$platform" = iphonesimulator ]; then field_target=aarch64-apple-ios-sim; fi
cargo build --locked --release --manifest-path "$root_dir/field_vm/Cargo.toml" --target "$field_target" --target-dir "$root_dir/.build/field-vm"
field_lib="$root_dir/.build/field-vm/$field_target/release/libreincomp_field.a"
framework="$out/LunarTear.framework"
# MetalFX (the upscaler, LunarUpscale.m) when the SDK has it; the simulator SDK does not.
metalfx=""
[ -d "$sdk/System/Library/Frameworks/MetalFX.framework" ] && metalfx="-weak_framework MetalFX"
rm -rf "$framework"; mkdir -p "$framework"
# BUNKER_GAME_REGION: the shared C reads bunker_game_japanese (LunarDisplay.m sets it), as on Android.
# -U,_rein_game_pad: mobile_bindings.h calls it only when the host has it. This linker wants that said for a
# symbol nothing defines, even a weak one; Android's accepts it as it is.
"$clang" -isysroot "$sdk" -target "$target" -std=c++17 -O2 -Wall -DREINCOMP_MOBILE_STORIES -DREINCOMP_FIELD_VM -fexceptions -fno-rtti -fvisibility=hidden \
    -c "$root_dir/android/app/src/main/cpp/real_time.cpp" -o "$work/real_time.o"
"$clang" -isysroot "$sdk" -target "$target" -fobjc-arc -O2 -Wall -Werror=implicit-function-declaration -DBUNKER_GAME_REGION \
    -DBUNKER_REAL_TIME "$work/real_time.o" "$field_lib" -lc++ -Wl,-U,_rein_game_pad \
    -dynamiclib -install_name @rpath/LunarTear.framework/LunarTear -I "$work" -I "$root_dir/ios/launcher" -I "$root_dir/android/app/src/main/cpp" \
    "$root_dir/ios/launcher/LunarLauncher.m" "$root_dir/ios/launcher/LunarTools.m" "$root_dir/ios/launcher/LunarDisplay.m" "$root_dir/ios/launcher/LunarUpscale.m" "$root_dir/ios/launcher/LunarScene.m" "$root_dir/ios/launcher/LunarWindow.m" "$root_dir/ios/launcher/LunarPad.m" "$root_dir/ios/launcher/LunarRemote.m" "$root_dir/ios/launcher/rebind.c" \
    "$root_dir/ios/launcher/LTText.m" "$root_dir/ios/launcher/LTTexts.m" "$root_dir/ios/launcher/LTPlurals.c" \
    "$root_dir/android/app/src/main/cpp/roulette_ads.c" "$root_dir/android/app/src/main/cpp/flying_mom.c" "$root_dir/android/app/src/main/cpp/render_pace.c" "$root_dir/android/app/src/main/cpp/frame_stats.c" "$root_dir/android/app/src/main/cpp/frame_stats_rules.c" "$root_dir/android/app/src/main/cpp/badge_pace.c" "$root_dir/android/app/src/main/cpp/story_pace.c" "$root_dir/android/app/src/main/cpp/follower_pace.c" "$root_dir/android/app/src/main/cpp/render_effects.c" "$root_dir/android/app/src/main/cpp/render_supersample.c" "$root_dir/android/app/src/main/cpp/scene_lighting.c" \
    "$root_dir/android/app/src/main/cpp/bunker_button.c" "$root_dir/android/app/src/main/cpp/free_cam.c" "$root_dir/android/app/src/main/cpp/free_cam_pose.c" "$root_dir/android/app/src/main/cpp/free_cam_ui.c" "$root_dir/android/app/src/main/cpp/controller_actions.c" "$root_dir/android/app/src/main/cpp/controller_rules.c" "$root_dir/android/app/src/main/cpp/title_now.c" "$root_dir/android/app/src/main/cpp/bunker_button_layout.c" "$root_dir/android/app/src/main/cpp/notice_dots.c" "$root_dir/android/app/src/main/cpp/notice_dots_layout.c" "$root_dir/android/app/src/main/cpp/big_hunt_season.c" "$root_dir/android/app/src/main/cpp/arena_season.c" "$root_dir/android/app/src/main/cpp/battle_mods.c" "$root_dir/android/app/src/main/cpp/battle_mods_settings.c" "$root_dir/android/app/src/main/cpp/battle_mods_ui.c" "$root_dir/android/app/src/main/cpp/voice_language.c" "$root_dir/android/app/src/main/cpp/voice_language_step.c" "$work/liblunar.a" \
    -framework UIKit -framework GameController -framework QuartzCore -framework Metal $metalfx -framework WebKit -framework AVKit -framework AVFoundation -framework CoreMedia -framework Foundation -framework SystemConfiguration -framework UniformTypeIdentifiers -framework Security -framework CoreFoundation -framework CoreGraphics -lresolv \
    -o "$framework/LunarTear"
cp "$root_dir/ios/launcher/Info.plist" "$framework/Info.plist"
# The Bunker emblem for the home-screen quick action (package_ipa.py puts it in the app, where iOS looks).
cp "$root_dir/ios/launcher/BunkerEmblem@2x.png" "$root_dir/ios/launcher/BunkerEmblem@3x.png" "$framework/"
# Bunker's version, for About, the log and updates (package_ipa.py copies it into the app's Info.plist).
game_patch="$(uv run --locked --project "$root_dir" python -c "import sys; sys.path.insert(0, '$root_dir/android/tools'); import build_info; print(build_info.GAME_PATCH)")"
printf '{"version": "%s", "gamePatch": %s}\n' "$version" "$game_patch" > "$framework/build.json"
if [ "$master" != none ]; then cp "$master" "$framework/20240404193219.bin.e"; fi
if [ -n "$original" ]; then cp "$original" "$framework/original-master.bin.e"; fi
# Lunar Tear's licence, from its own repository: the repository's LICENSE is Bunker's.
cp "$root_dir/upstream/lunar-tear/LICENSE" "$framework/LUNAR_TEAR_LICENSE.txt"
# Bunker's own words in English, for the launcher (LTTexts.m); packs translate them.
cp "$root_dir/translations/bunker/en.json" "$framework/bunker_en.json"
echo "Built $framework"
