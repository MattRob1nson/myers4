#!/usr/bin/env bash
# Collect what is needed to diagnose a problem. Usage: sudo report.sh [output-file]
# Never copies the settings files, and replaces known secrets if one appears in a log.
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib.sh
. "$HERE/lib.sh"
need_root
out="${1:-myers4-report.txt}"
umask 077

redact() {
    local text name value part
    text="$(cat)"
    for name in MYERS4_AGENT_TOKENS MYERS4_AGENT_TOKEN MYERS4_DISCORD_TOKEN; do
        value="${!name:-}"
        while [ -n "$value" ]; do
            part="${value%%,*}"
            [ -z "$part" ] || text="${text//"$part"/[removed]}"
            case "$value" in *,*) value="${value#*,}" ;; *) value="" ;; esac
        done
    done
    printf '%s\n' "$text"
}

found=0
{
    date -u '+created %Y-%m-%dT%H:%M:%SZ'
    . /etc/os-release && printf 'system: %s\n' "${PRETTY_NAME:-unknown}"
    python3 --version
} >"$out" 2>&1
for role in controller agent; do
    [ -e "$ROOT/etc/myers4/$role.marker" ] || continue
    found=1
    load_env "$ROOT/etc/myers4/$role.env"
    {
        printf '\n== %s ==\n' "$role"
        printf 'release: %s\n' "$(readlink "$ROOT/opt/myers4/$role/current")"
        bash "$HERE/health.sh" "$role"
        [ "$role" = controller ] || bash "$HERE/health.sh" agent --probe
        systemctl show "myers4-$role" -p ActiveState -p NRestarts -p MemoryCurrent
        journalctl -u "myers4-$role" -n 200 --no-pager -o short-iso
    } 2>&1 | redact >>"$out"
done
[ "$found" = 1 ] || die "nothing installed here"
say "Wrote $out. Read it before sharing it."
