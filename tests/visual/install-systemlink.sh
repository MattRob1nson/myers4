#!/usr/bin/env bash
# Official CoD Xe r351 offline System Link host patch, *not* memory expansion.
set -euo pipefail
root="$RUNNER_TEMP/xenia-linux-guest"
evidence="$GITHUB_WORKSPACE/evidence-linux"
path='415607E6 - Call of Duty 4 Modern Warfare MP (TU4).patch.toml'
cache="$GITHUB_WORKSPACE/codxe-systemlink-cache"
mkdir -p "$cache"
source="$cache/upstream-systemlink.patch.toml"
if [[ ! -f "$source" ]]; then
  echo "Downloading pinned CoD Xe System Link patch"
  if ! curl -fsSL --retry 3 'https://raw.githubusercontent.com/michaeloliverx/codxe/fd6e9525666f5404433a782d60a4bc91cbaf4981/resources/xenia/patches/415607E6%20-%20Call%20of%20Duty%204%20Modern%20Warfare%20MP%20(TU4).patch.toml' -o "$source.tmp"; then
    test -n "${GH_TOKEN:-}"
    curl -fsSL --retry 3 -H "Authorization: Bearer $GH_TOKEN" -H 'Accept: application/vnd.github+json' \
      'https://api.github.com/repos/michaeloliverx/codxe/git/blobs/8ef02a29af80e8da30fc5a02b0680cf2d19a8bed' -o "$source.json"
    python3 - "$source.json" "$source.tmp" <<'GETBLOB'
import sys, json, base64
from pathlib import Path
blob = json.loads(Path(sys.argv[1]).read_text())
assert blob["sha"] == "8ef02a29af80e8da30fc5a02b0680cf2d19a8bed"
assert blob["encoding"] == "base64"
Path(sys.argv[2]).write_bytes(base64.b64decode(blob["content"]))
GETBLOB
    rm "$source.json"
  fi
  echo "3af9af13c329521d45073519c23fb529bf80c6753762048a400af7a8dfc903c9  $source.tmp" | sha256sum -c -
  mv "$source.tmp" "$source"
fi
test "$(git hash-object "$source")" = 8ef02a29af80e8da30fc5a02b0680cf2d19a8bed
echo "3af9af13c329521d45073519c23fb529bf80c6753762048a400af7a8dfc903c9  $source" | sha256sum -c -
python3 - "$source" "$root/patches/$path" <<'PY'
import sys,tomllib
from pathlib import Path
source, dest = map(Path, sys.argv[1:])
raw = source.read_text()
data = tomllib.loads(raw)
assert data["hash"] == "F5F903E4F326EB10"
assert data["title_id"] == "415607E6"
assert len(data["patch"]) == 2
first, second = data["patch"]
assert first["name"] == "Memory allocator expansion" and first["is_enabled"]
assert second["name"] == "Enable COD4 Systemlink" and second["is_enabled"]
# Preserve the exact upstream patch and disable only the memory expansion.
dest.write_text(raw.replace("is_enabled = true","is_enabled = false",1))
patched = tomllib.loads(dest.read_text())
assert not patched["patch"][0]["is_enabled"] and patched["patch"][1] == second
PY
sha256sum "$root/patches/$path" > "$evidence/systemlink-patch-sha256.txt"
printf '%s\n' 'Local host patch enabled, memory expansion disabled. No Xbox LIVE session is activated.' > "$evidence/systemlink-patch.txt"
