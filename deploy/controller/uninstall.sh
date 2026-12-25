#!/usr/bin/env bash
# Remove the Myers4 controller. Usage: uninstall.sh [--dry-run] [--yes] [--purge]
# Without --purge the settings and database stay.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=../lib.sh
. "$HERE/../lib.sh"
ALLOW_PURGE=1
parse_args "$@"

APP="$ROOT/opt/myers4/controller"
ETC="$ROOT/etc/myers4"
STATE="$ROOT/var/lib/myers4"
UNITS="$ROOT/etc/systemd/system"
MARKER="$ETC/controller.marker"
UNIT_NAMES=(myers4-controller.service myers4-controller-backup.service myers4-controller-backup.timer)

need_root
[ -f "$MARKER" ] || die "no install made by this installer here ($MARKER is missing); nothing removed"
if [ "$PURGE" = 1 ]; then
    say "--purge also DELETES $ETC/controller.env and $STATE (database and backups)."
fi
confirm_target "This removes the Myers4 CONTROLLER from here."

if [ -e "$UNITS/myers4-controller.service" ]; then
    sys systemctl disable --now myers4-controller.service myers4-controller-backup.timer
fi
for unit in "${UNIT_NAMES[@]}"; do run rm -f -- "$UNITS/$unit"; done
sys systemctl daemon-reload
run rm -rf -- "$APP"
if [ "$PURGE" = 1 ]; then
    if grep -qx 'user_created=1' "$MARKER"; then sys userdel myers4; fi
    run rm -rf -- "$STATE"
    run rm -f -- "$ETC/controller.env" "$MARKER"
    run rmdir --ignore-fail-on-non-empty "$ETC"
else
    say "Kept: $ETC/controller.env and $STATE"
fi
if [ -d "$ROOT/opt/myers4" ]; then run rmdir --ignore-fail-on-non-empty "$ROOT/opt/myers4"; fi
say "Done. Remove any reverse proxy block you added by hand."
