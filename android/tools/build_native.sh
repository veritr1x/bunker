#!/usr/bin/env bash
set -euo pipefail
root_dir="$(cd "$(dirname "$0")/../.." && pwd)"
sdk_dir="${ANDROID_HOME:-$HOME/Library/Android/sdk}"
ndk_dir="${ANDROID_NDK_HOME:-$sdk_dir/ndk/27.2.12479018}"
case "$(uname -s)" in Darwin) host_tag=darwin-x86_64;; Linux) host_tag=linux-x86_64;; *) echo "Use macOS or Linux to build the native library" >&2; exit 1;; esac
export CC="$ndk_dir/toolchains/llvm/prebuilt/$host_tag/bin/aarch64-linux-android26-clang"
version="$(uv run --locked --project "$root_dir" python "$root_dir/scripts/version.py")"
export GOOS=android GOARCH=arm64 CGO_ENABLED=1
cd "$root_dir/server"
test -f gen/proto/user.pb.go || { echo "Generate protobuf first: cd server && make proto" >&2; exit 1; }
mkdir -p ../android/app/src/main/jniLibs/arm64-v8a
# Bunker's version for the launcher APK (build_info.py reads it into build.json).
mkdir -p ../android/app/src/main/assets/lunar
printf '%s\n' "$version" > ../android/app/src/main/assets/lunar/bunker-version.txt
uv run --locked --project "$root_dir" python "$root_dir/android/tools/build_info.py" > ../android/app/src/main/assets/lunar/game-patch.txt
# The Bunker emblem for the notification and the launcher shortcut (Look.java; drawn by bunker_icon.py).
cp ../android/summon-search.json ../android/app/src/main/assets/lunar/
cp ../android/emblem/bunker-emblem-notification.png ../android/emblem/bunker-emblem-shortcut.png ../android/app/src/main/assets/lunar/
# Licences of the upscaling shaders (render_scale_shaders.h), shipped with them.
mkdir -p ../android/app/src/main/assets/lunar/licenses
cp ../android/licenses/*.txt ../android/app/src/main/assets/lunar/licenses/
# Lunar Tear's licence, from its own repository: the repository's LICENSE is Bunker's.
cp "$root_dir/upstream/lunar-tear/LICENSE" ../android/app/src/main/assets/lunar/LUNAR_TEAR_LICENSE.txt
# The launcher rebuilds itself for an update (bunker_update.py) with the same
# tools and public signing key as the web builder.
rm -rf ../app/bunker_tools && mkdir -p ../app/bunker_tools ../android/app/src/main/assets/lunar/signing
cp ../android/tools/apk_sign.py ../android/tools/assemble_apk.py ../android/tools/axml.py ../android/tools/build_info.py ../android/tools/notice_pack.py ../android/tools/game_patch.py ../android/tools/game_fonts.py ../app/bunker_tools/
cp ../android/tools/privacy.py ../android/tools/telemetry_patches.json ../android/tools/telemetry_patches_jp.json ../app/bunker_tools/
: > ../app/bunker_tools/__init__.py
cp ../web/signing/bunker-key.pem ../web/signing/bunker-cert.der ../android/app/src/main/assets/lunar/signing/
# The game's Play services waits (Firebase start-up, Lilium attestation)
# answered without them, loaded in place of the game's (NoPlayServices.java).
# The stubs are compile-only.
noplay="$(mktemp -d)"
android_jar="$sdk_dir/platforms/android-36/android.jar"
"${JAVA_HOME:+$JAVA_HOME/bin/}javac" --release 11 -cp "$android_jar" -d "$noplay/stubs" $(find ../android/no-play-services/stubs -name '*.java')
"${JAVA_HOME:+$JAVA_HOME/bin/}javac" --release 11 -cp "$android_jar:$noplay/stubs" -d "$noplay/classes" $(find ../android/no-play-services/src -name '*.java')
mkdir -p "$noplay/dex"
"$sdk_dir/build-tools/36.0.0/d8" --min-api 26 --lib "$android_jar" --classpath "$noplay/stubs" --output "$noplay/dex" $(find "$noplay/classes" -name '*.class')
cp "$noplay/dex/classes.dex" ../android/app/src/main/assets/lunar/no-play-services.dex
rm -f ../android/app/src/main/assets/lunar/lilium.dex
rm -rf "$noplay"
# Emulators on a PC translate this ARM library, and MuMu's translator corrupts Go when a signal interrupts it
# (crashes such as "index out of range [3] with length 64" or "casfrom_Gscanstatus failed"). Go then switches
# goroutines only at function calls, as before Go 1.14. The linker ignores a name it doesn't know, so check it.
grep -q '^var godebugDefault string' "$(go env GOROOT)/src/runtime/runtime.go" || { echo "Go no longer has runtime.godebugDefault: set asyncpreemptoff=1 another way" >&2; exit 1; }
go build -buildmode=c-shared -trimpath -ldflags="-s -w -X runtime.godebugDefault=asyncpreemptoff=1 -X lunar-tear/server/internal/bunkerversion.Version=$version -extldflags=-Wl,-z,max-page-size=16384,-z,common-page-size=16384" \
  -o ../android/app/src/main/jniLibs/arm64-v8a/liblunar.so ./cmd/android-bridge
# Frame rate and resolution choices, applied in the game's process (DisplayPatch.java).
# BUNKER_PAD_TRACE=1 builds a library that logs each controller press (controller_actions.c), for checking by hand.
# Keep the battle scheduler in the existing native library. It uses no C++
# runtime services, so a second shared runtime is not needed in the APK.
field_target=aarch64-linux-android
cargo build --locked --release --manifest-path "$root_dir/field_vm/Cargo.toml" --target "$field_target" --target-dir "$root_dir/.build/field-vm"
field_lib="$root_dir/.build/field-vm/$field_target/release/libreincomp_field.a"
battle_object="$(mktemp "${TMPDIR:-/tmp}/bunker-battle.XXXXXXXX")"
trap 'rm -f "$battle_object"' EXIT
"$CC" -std=c++17 -fPIC -O2 -Wall -Wextra -Werror -DREINCOMP_MOBILE_STORIES -DREINCOMP_FIELD_VM -fexceptions -fno-rtti -fvisibility=hidden \
  -c ../native/real_time/real_time.cpp -o "$battle_object"
"$CC" -shared -fPIC -O2 -Wall -Wextra -Werror -s -DBUNKER_REAL_TIME -Wl,--no-undefined "$battle_object" -Wl,-z,max-page-size=16384,-z,common-page-size=16384 ${BUNKER_PAD_TRACE:+-DBUNKER_PAD_TRACE} \
  -o ../android/app/src/main/jniLibs/arm64-v8a/libbunkerdisplay.so ../native/display_patch.c ../native/roulette_ads.c ../native/ui/bunker_button.c ../native/input/controller_actions.c ../native/input/controller_rules.c ../native/ui/title_now.c ../native/ui/bunker_button_layout.c ../native/ui/notice_dots.c ../native/ui/notice_dots_layout.c ../native/battle/big_hunt_season.c ../native/battle/arena_season.c ../native/battle/battle_mods.c ../native/battle/battle_mods_settings.c ../native/battle/battle_mods_ui.c ../native/voice_language.c ../native/voice_language_step.c ../native/battle/battle_live.c ../native/ui/map_live.c ../native/ui/map_live_format.c ../native/battle/battle_live_format.c ../native/flying_mom.c ../native/render/render_pace.c ../native/render/frame_stats.c ../native/render/frame_stats_rules.c ../native/ui/badge_pace.c ../native/story_pace.c ../native/ui/story_touch.c ../native/ui/story_hud.c ../native/ui/story_log.c ../native/ui/story_log_format.c ../native/ui/story_pause.c ../native/ui/story_voice.c ../native/follower_pace.c ../native/render/render_effects.c ../native/render/render_scale.c ../native/render/render_supersample.c ../native/render/scene_lighting.c ../native/render/scene_output.c ../native/render/scene_gles.c ../native/ui/text_buffer.c ../native/ui/remain_days.c ../native/gimmick_capacity.c ../native/guerrilla_unlock.c ../native/camera/camera_edge.c ../native/ui/menu_fixes.c ../native/render/egl_sync.c ../native/unity_start.c ../native/play_services.c ../native/audio_resume.c ../native/camera/free_cam.c ../native/camera/free_cam_pose.c ../native/camera/free_cam_ui.c "$field_lib" -llog -lGLESv3 -lEGL -landroid -Wl,--exclude-libs,ALL -lc++_static -lc++abi -lunwind -ldl -lm
