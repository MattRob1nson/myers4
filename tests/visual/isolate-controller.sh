#!/usr/bin/env bash
# Usage: isolate-controller.sh <broker> <slot> <empty target directory>
set -euo pipefail
details=$(/usr/bin/python3 "$GITHUB_WORKSPACE/tests/visual/scenarios/isolate_pad.py" "$1" "$2" "$3")
printf '%s\n' "$details"
read -r target major minor < <(python3 -c 'import sys,json; d=json.load(sys.stdin); print(d["target"],d["major"],d["minor"])' <<< "$details")
sudo mknod -m 0666 "$target" c "$major" "$minor"
test -c "$target"
test "$(find "$3" -maxdepth 1 -type c | wc -l)" -eq 1
