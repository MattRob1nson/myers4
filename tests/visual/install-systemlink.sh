#!/usr/bin/env bash
# Official CoD Xe r351 offline System Link host patch, *not* memory expansion.
set -euo pipefail
root="$RUNNER_TEMP/xenia-linux-guest"
evidence="$GITHUB_WORKSPACE/evidence-linux"
path='415607E6 - Call of Duty 4 Modern Warfare MP (TU4).patch.toml'
source="$root/upstream-systemlink.patch.toml"
curl -fsSL --retry 3 'https://raw.githubusercontent.com/michaeloliverx/codxe/fd6e9525666f5404433a782d60a4bc91cbaf4981/resources/xenia/patches/415607E6%20-%20Call%20of%20Duty%204%20Modern%20Warfare%20MP%20(TU4).patch.toml' -o "$source"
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
