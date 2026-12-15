#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
asset='@ASSET@'
digest='@SHA256@'
version='@VERSION@'
if [[ $(uname -sm) != 'Linux x86_64' ]]; then
    echo 'This build requires x86-64 Linux.' >&2
    exit 1
fi
state=.reincomp
if [[ "$asset" == reincomp-linux-jp-x86_64-* ]]; then state=.reincomp-jp; fi
mkdir -p "$state"
exec 9>"$state/play.lock"
flock -n 9 || { echo 'This installation is already running.' >&2; exit 1; }
runtime="$PWD/$state/$digest"
if [[ ! -d "$runtime" ]]; then
    temp=$(mktemp -d "$PWD/$state/install.XXXXXXXX")
    trap 'rm -rf -- "$temp"' EXIT
    if [[ -f "$asset" ]]; then
        archive="$PWD/$asset"
    else
        archive="$temp/$asset"
        echo "Downloading the native Linux runtime $version…"
        curl --fail --location --retry 3 --proto '=https' --proto-redir '=https' \
            "https://github.com/veritr1x/reincomp/releases/download/v$version/$asset" --output "$archive"
    fi
    printf '%s  %s\n' "$digest" "$asset" | (cd -- "$(dirname -- "$archive")" && sha256sum --check --status) || {
        echo 'The Linux runtime failed its SHA-256 check.' >&2; exit 1;
    }
    mkdir "$temp/runtime"
    tar --no-same-owner -xzf "$archive" -C "$temp/runtime"
    mv -- "$temp/runtime" "$runtime"
    rm -rf -- "$temp"
    trap - EXIT
fi
# The launcher starts Lunar Tear, Bunker and the game, as on Windows.
exec "$runtime/launcher" "$@"
