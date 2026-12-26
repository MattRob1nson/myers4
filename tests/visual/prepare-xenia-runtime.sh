#!/usr/bin/env bash
# Cache only immutable public emulator/runtime inputs. Never cache game data.
set -euo pipefail
cache="$GITHUB_WORKSPACE/xenia-runtime-cache"
mkdir -p "$cache"
archive="$cache/xenia_canary_linux.AppImage"
source="$cache/xenia-account-format.cc"
archive_sha=6fe3eec2fec791de14db7889a49774b641f9ccf4979bb33b188613fcbaba8fdf
source_blob=1cd2a7aa8ef46fdfa606719f28e2bc691415cdf3
fetch() {
  local url="$1" target="$2"
  local partial="$target.partial"
  rm -f "$partial"
  curl --fail --location --retry 8 --retry-all-errors --retry-max-time 180 \
    --connect-timeout 15 --max-time 120 "$url" -o "$partial"
  mv "$partial" "$target"
}
if [[ ! -f "$archive" ]]; then
  fetch 'https://github.com/xenia-canary/xenia-canary/releases/download/9f27f98/xenia_canary_linux.AppImage' "$archive"
fi
echo "$archive_sha  $archive" | sha256sum -c -
if [[ ! -f "$source" ]]; then
  fetch 'https://raw.githubusercontent.com/xenia-canary/xenia-canary/9f27f98/src/xenia/kernel/xboxkrnl/xboxkrnl_crypt.cc' "$source"
fi
test "$(git hash-object "$source")" = "$source_blob"
chmod +x "$archive"
