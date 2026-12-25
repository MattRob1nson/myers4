#!/usr/bin/env bash
# One health check per machine. Usage: sudo health.sh [controller|agent] [--probe]
# Prints service state, age of the last sync and whether the configuration is accepted.
# --probe (agent only) is a read-only check of the console.
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib.sh
. "$HERE/lib.sh"

role="" probe=0
for arg in "$@"; do
    case "$arg" in
        controller | agent) role="$arg" ;;
        --probe) probe=1 ;;
        *) die "usage: health.sh [controller|agent] [--probe]" ;;
    esac
done
if [ -z "$role" ]; then
    if [ -e "$ROOT/etc/myers4/controller.marker" ]; then role=controller
    elif [ -e "$ROOT/etc/myers4/agent.marker" ]; then role=agent
    else die "nothing installed here"; fi
fi
need_root
env_file="$ROOT/etc/myers4/$role.env"
[ -r "$env_file" ] || die "cannot read $env_file"
load_env "$env_file"
app="$ROOT/opt/myers4/$role/current"
if [ "$role" = controller ]; then
    user=myers4 python="$app/venv/bin/python" module=myers4_service
else
    user=myers4-agent python=python3 module=myers4_agent
    app="$app/agent"
fi
export PYTHONPATH="$app" PYTHONDONTWRITEBYTECODE=1
cd "$app" || die "$app is missing"
as_service() { runuser -u "$user" -- "$@"; }

if [ "$probe" = 1 ]; then
    [ "$role" = agent ] || die "--probe is for the agent"
    as_service "$python" -m "$module" --probe
    exit
fi

status=0
state="$(systemctl is-active "myers4-$role.service")" || status=1
say "service: $state"
as_service "$python" -m "$module" --check-config || status=1
# The agent's line includes its sync age; the controller's is read from its database.
as_service "$python" -m "$module" --health || status=1
if [ "$role" = controller ]; then
    as_service "$python" -c '
import os, sqlite3, time
try:
    db = sqlite3.connect("file:" + os.environ["MYERS4_DB_PATH"] + "?mode=ro", uri=True)
    row = db.execute("SELECT last_contact, link_state FROM host_state WHERE host_id=?",
                     (os.environ["MYERS4_HOST_ID"],)).fetchone()
except (KeyError, sqlite3.Error):
    print("last sync: database not readable")
    raise SystemExit(1)
if row is None or row[0] is None:
    print("last sync: never")
    raise SystemExit(1)
age = time.time() - row[0]
print(f"last sync: {age:.0f}s ago, console link: {row[1]}")
raise SystemExit(age > 60)
' || status=1
fi
exit "$status"
