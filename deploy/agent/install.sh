#!/usr/bin/env bash
# Install or upgrade the Myers4 Pi agent. Usage: install.sh [--dry-run] [--yes]
# Needs only the system Python: no venv, no pip.
set -euo pipefail
umask 022
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
# shellcheck source=../lib.sh
. "$HERE/../lib.sh"
parse_args "$@"

APP="$ROOT/opt/myers4/agent"
ETC="$ROOT/etc/myers4"
STATE="$ROOT/var/lib/myers4-agent"
UNITS="$ROOT/etc/systemd/system"
MARKER="$ETC/agent.marker"
ENV_FILE="$ETC/agent.env"
SERVICE=myers4-agent.service

need_root
check_platform
check_ownership "$MARKER" "$APP" "$STATE" "$UNITS/$SERVICE"

version="$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' "$REPO/agent/myers4_agent/__init__.py")"
[ -n "$version" ] || die "cannot read the version from the source folder"
release="$(next_release "$APP/releases" "$version")"
DEST="$APP/releases/$release"
say "Installing agent release $release into $APP"
confirm_target "This installs the Myers4 PI AGENT here."

switched=0
cleanup() { if [ "$DRY" = 0 ] && [ "$switched" = 0 ]; then rm -rf -- "$DEST"; fi; }
trap cleanup EXIT

run mkdir -p "$APP/releases" "$ETC" "$UNITS"
write_marker "$MARKER" myers4-agent
create_user myers4-agent

# The agent reads ../../shared/maps.json from its package, so keep the source folder's layout.
run mkdir -p "$DEST/agent" "$DEST/shared"
run cp -r "$REPO/agent/myers4_agent" "$DEST/agent/"
run cp "$REPO/shared/maps.json" "$DEST/shared/maps.json"
run find "$DEST" -name __pycache__ -prune -exec rm -rf '{}' +

install_env "$HERE/myers4-agent.env.example" "$ENV_FILE"
switch_current "$APP" "$release"
switched=1
run install -m 0644 "$HERE/$SERVICE" "$UNITS/$SERVICE"
sys systemctl daemon-reload
start_if_configured "$SERVICE" "$ENV_FILE" myers4-agent "$APP/current/agent" python3 myers4_agent
say "Done. The agent only makes outgoing connections; no port was opened."
