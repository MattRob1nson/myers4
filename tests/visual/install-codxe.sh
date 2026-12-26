#!/usr/bin/env bash
# Only the official r351 plugin and its matching Xenia configuration; game/TU
# come exclusively from the private fixture. Never save this mutated fixture.
set -euo pipefail
root="$RUNNER_TEMP/xenia-linux-guest"
evidence="$GITHUB_WORKSPACE/evidence-linux"
game="$GITHUB_WORKSPACE/fixture/game"
pin=fd6e9525666f5404433a782d60a4bc91cbaf4981
raw="https://raw.githubusercontent.com/michaeloliverx/codxe/$pin/resources/xenia"
plugin="$root/plugins/415607E6"
mkdir -p "$plugin" "$root/patches" "$evidence"
curl -fsSL --retry 3 'https://api.github.com/repos/michaeloliverx/codxe/releases/tags/r351' -o "$root/codxe-release.json"
curl -fsSL --retry 3 'https://github.com/michaeloliverx/codxe/releases/download/r351/codxe.xex' -o "$plugin/codxe.xex"
curl -fsSL --retry 3 "$raw/plugins/415607E6/plugins.toml" -o "$root/upstream-plugins.toml"
python3 - "$root" "$evidence" "$pin" <<'PY'
import hashlib
import json
import sys
import tomllib
from pathlib import Path

root, evidence = map(Path, sys.argv[1:3])
pin = sys.argv[3]
plugin = root / "plugins/415607E6"
release = json.loads((root / "codxe-release.json").read_text())
assert release["tag_name"] == "r351"
asset, = [a for a in release["assets"] if a["name"] == "codxe.xex"]
binary = (plugin / "codxe.xex").read_bytes()
assert binary[:4] == b"XEX2", "Not a XEX2 executable"
assert len(binary) == asset["size"], "Release asset size mismatch"
digest = hashlib.sha256(binary).hexdigest()
assert digest == "c06148c3a6ec47f6836e1ca668df42d4dcabd4d1400783753747bc10dc44342f", "Pinned r351 plugin digest mismatch"
if asset.get("digest"):
    assert asset["digest"] == "sha256:" + digest, "Release asset digest mismatch"

upstream = tomllib.loads((root / "upstream-plugins.toml").read_text())
assert upstream["title_id"] == "415607E6"
entry, = [p for p in upstream["plugin"] if p["hash"] == "F5F903E4F326EB10"]
assert entry["file"] == "codxe.xex" and entry["is_enabled"]
# Add a stable log label; keep the upstream multiplayer hash and binary.
(plugin / "plugins.toml").write_text(
    'title_name = "Call of Duty 4: Modern Warfare"\ntitle_id = "415607E6"\n'
    '[[plugin]]\nname = "CoD Xe r351"\nfile = "codxe.xex"\n'
    'hash = "F5F903E4F326EB10"\nis_enabled = true\n'
)
# Stock-menu test: no optional engine-memory or networking patch.
# Run 51946746240 nearly exhausted the guest's 512 MiB physical heap
# with memory expansion enabled (11 of 131072 pages free).
# The patched title update (TU4) is still applied by Xenia separately.
assert not any((root / "patches").glob("*.patch.toml")), "Unexpected game patches"
(evidence / "codxe-provenance.json").write_text(json.dumps({
    "release": release["tag_name"], "source_commit": pin, "asset_id": asset["id"],
    "asset_sha256": digest, "upstream_digest": asset.get("digest"),
    "module_hash": entry["hash"], "patch": "none (stock guest memory allocation; TU4 still applied)"
}, indent=2))
PY
# Same build path and private-lobby setting as the release workflow.
python3 mod/build/build_mod.py --out "$RUNNER_TEMP/myers4-package" --private-lobbies
mod="$RUNNER_TEMP/myers4-package/_codxe/mods/myers4"
python3 mod/build/build_mod.py verify "$mod"
install -d "$game/_codxe/mods"
test ! -e "$game/_codxe/mods/myers4"
cp -a "$mod" "$game/_codxe/mods/"
python3 mod/build/build_mod.py verify "$game/_codxe/mods/myers4"
sha256sum "$mod/MANIFEST.sha256" | awk '{print $1}' > "$evidence/myers4-manifest-sha256.txt"
# This test deliberately does not claim mod selection or gameplay. Report
# whether the independently required fastfiles are present in the fixture.
for file in codxe_common_mp.ff codxe_ui_mp.ff; do
  if [[ -f "$game/_codxe/zone/$file" ]]; then
    printf '%s present\n' "$file"
  else
    printf '%s absent\n' "$file"
  fi
done | tee "$evidence/fastfiles-status.txt"
