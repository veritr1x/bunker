#!/usr/bin/env bash
# Exercise the real UIKit and GameController adapters without distributing game files.
set -euo pipefail
root="$(cd "$(dirname "$0")/../.." && pwd)"
work="$(mktemp -d)"
device=""
trap '
    if [ -n "$device" ]; then
        xcrun simctl shutdown "$device" >/dev/null 2>&1 || true
        xcrun simctl delete "$device" || echo "Could not delete test simulator $device" >&2
    fi
    rm -rf "$work"
' EXIT
app="$work/ControllerTest.app"
bundle=org.veritr1x.bunker.padtest
mkdir -p "$app"
sdk="$(xcrun --sdk iphonesimulator --show-sdk-path)"
xcrun --sdk iphonesimulator clang -isysroot "$sdk" -target "$(uname -m)-apple-ios14.0-simulator" \
    -fobjc-arc -I "$root/android/app/src/main/cpp" "$root/ios/devtools/ControlHost/PadInputTest.m" "$root/android/app/src/main/cpp/controller_rules.c" \
    -framework UIKit -framework Foundation -framework CoreGraphics -framework GameController -framework QuartzCore -framework WebKit -o "$app/ControllerTest"
uv run --locked --project "$root" python - "$app/Info.plist" "$bundle" <<'PY'
import plistlib,sys
with open(sys.argv[1],"wb") as f:
    plistlib.dump(dict(CFBundleExecutable="ControllerTest",CFBundleIdentifier=sys.argv[2],
        CFBundleName="ControllerTest",CFBundlePackageType="APPL",CFBundleVersion="1",CFBundleShortVersionString="1",
        MinimumOSVersion="14.0",UILaunchScreen={},UIDeviceFamily=[1,2],
        UIApplicationSceneManifest={"UIApplicationSupportsMultipleScenes":False,"UISceneConfigurations":
        {"UIWindowSceneSessionRoleApplication":[{"UISceneConfigurationName":"Default","UISceneDelegateClassName":"Scene"}]}}),f)
PY
codesign -f -s - "$app"
# Prefer general iOS runtimes, as in simulator_smoke.sh. Xcode may also
# list runtimes limited to a single model (e.g. iOS-27-2-iPhone19-4).
read -r type runtime < <(xcrun simctl list devices available -j | uv run --locked --project "$root" python -c '
import json,sys
pairs=[(d["deviceTypeIdentifier"],r) for r,ds in json.load(sys.stdin)["devices"].items()
       for d in ds if ".iOS-" in r and d["name"].startswith("iPhone")]
if not pairs:
    sys.exit("Install an iPhone simulator in Xcode to run the controller test")
general = [(t, r) for t, r in pairs if "-iPhone" not in r and "-iPad" not in r]
print(*(general or pairs)[-1])')
device="$(xcrun simctl create "Bunker controller test" "$type" "$runtime")"
xcrun simctl boot "$device"
xcrun simctl bootstatus "$device" -b
xcrun simctl install "$device" "$app"
xcrun simctl launch "$device" "$bundle"
data="$(xcrun simctl get_app_container "$device" "$bundle" data)"
for _ in $(seq 1 45); do
    if [ -f "$data/Documents/result" ]; then
        result="$(cat "$data/Documents/result")"; echo "Controller test: $result"; test "$result" = PASS; exit
    fi
    sleep 1
done
echo "Controller test did not finish" >&2; exit 1
