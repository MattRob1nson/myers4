#!/usr/bin/env bash
# Install or upgrade the Myers4 controller. Usage: install.sh [--dry-run] [--yes]
set -euo pipefail
umask 022
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
# shellcheck source=../lib.sh
. "$HERE/../lib.sh"
parse_args "$@"

APP="$ROOT/opt/myers4/controller"
ETC="$ROOT/etc/myers4"
STATE="$ROOT/var/lib/myers4"
UNITS="$ROOT/etc/systemd/system"
MARKER="$ETC/controller.marker"
ENV_FILE="$ETC/controller.env"
SERVICE=myers4-controller.service

need_root
check_platform
if [ -z "$ROOT" ]; then
    python3 -c 'import venv, ensurepip' 2>/dev/null \
        || problem "python3-venv is missing: sudo apt install python3-venv"
    if ! command -v ss >/dev/null; then
        problem "ss is missing: sudo apt install iproute2"
    elif ! systemctl is-active --quiet "$SERVICE"; then
        port=8787
        if [ -r "$ENV_FILE" ]; then
            port="$(load_env "$ENV_FILE"; printf '%s' "${MYERS4_LISTEN_PORT:-8787}")"
        fi
        [ -z "$(ss -Hltn "sport = :$port")" ] || problem "TCP port $port is already in use"
    fi
fi
check_ownership "$MARKER" "$APP" "$STATE" "$UNITS/$SERVICE" \
    "$UNITS/myers4-controller-backup.service" "$UNITS/myers4-controller-backup.timer"

version="$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' "$REPO/service/myers4_service/__init__.py")"
[ -n "$version" ] || die "cannot read the version from the source folder"
release="$(next_release "$APP/releases" "$version")"
DEST="$APP/releases/$release"
say "Installing controller release $release into $APP"
confirm_target "This installs the Myers4 CONTROLLER here."

switched=0
cleanup() { if [ "$DRY" = 0 ] && [ "$switched" = 0 ]; then rm -rf -- "$DEST"; fi; }
trap cleanup EXIT

run mkdir -p "$APP/releases" "$ETC" "$UNITS"
write_marker "$MARKER" myers4
create_user myers4

run mkdir -p "$DEST"
run cp -r "$REPO/service/myers4_service" "$DEST/"
run find "$DEST" -name __pycache__ -prune -exec rm -rf '{}' +
run cp "$REPO/shared/maps.json" "$DEST/myers4_service/maps.json"
run cp "$REPO/service/requirements.txt" "$DEST/requirements.txt"
run install -m 0755 "$HERE/backup.sh" "$DEST/backup.sh"
sys python3 -m venv "$DEST/venv"
sys "$DEST/venv/bin/pip" install --disable-pip-version-check -r "$DEST/requirements.txt"
if [ "$DRY" = 0 ] && [ -z "$ROOT" ]; then
    "$DEST/venv/bin/pip" freeze >"$DEST/requirements.lock"
else
    sys "pip freeze >$DEST/requirements.lock"
fi

install_env "$HERE/myers4-controller.env.example" "$ENV_FILE"
switch_current "$APP" "$release"
switched=1
for unit in "$SERVICE" myers4-controller-backup.service myers4-controller-backup.timer; do
    run install -m 0644 "$HERE/$unit" "$UNITS/$unit"
done
sys systemctl daemon-reload
sys systemctl enable --now myers4-controller-backup.timer
start_if_configured "$SERVICE" "$ENV_FILE" myers4 "$APP/current" \
    "$APP/current/venv/bin/python" myers4_service
say "Done. The reverse proxy and firewall were not touched; see the *.example files in $HERE."
