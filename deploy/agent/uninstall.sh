#!/usr/bin/env bash
# Remove the Myers4 Pi agent. Usage: uninstall.sh [--dry-run] [--yes] [--purge]
# Without --purge the settings and state stay.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=../lib.sh
. "$HERE/../lib.sh"
ALLOW_PURGE=1
parse_args "$@"

APP="$ROOT/opt/myers4/agent"
ETC="$ROOT/etc/myers4"
STATE="$ROOT/var/lib/myers4-agent"
UNITS="$ROOT/etc/systemd/system"
MARKER="$ETC/agent.marker"

need_root
[ -f "$MARKER" ] || die "no install made by this installer here ($MARKER is missing); nothing removed"
if [ "$PURGE" = 1 ]; then say "--purge also DELETES $ETC/agent.env and $STATE."; fi
confirm_target "This removes the Myers4 PI AGENT from here."

if [ -e "$UNITS/myers4-agent.service" ]; then sys systemctl disable --now myers4-agent.service; fi
run rm -f -- "$UNITS/myers4-agent.service"
sys systemctl daemon-reload
run rm -rf -- "$APP"
if [ "$PURGE" = 1 ]; then
    if grep -qx 'user_created=1' "$MARKER"; then sys userdel myers4-agent; fi
    run rm -rf -- "$STATE"
    run rm -f -- "$ETC/agent.env" "$MARKER"
    run rmdir --ignore-fail-on-non-empty "$ETC"
else
    say "Kept: $ETC/agent.env and $STATE"
fi
if [ -d "$ROOT/opt/myers4" ]; then run rmdir --ignore-fail-on-non-empty "$ROOT/opt/myers4"; fi
say "Done."
