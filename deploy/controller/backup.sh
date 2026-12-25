#!/bin/sh
# Run by myers4-controller-backup.service: one online backup, keep the newest 7.
set -eu
umask 077
dir=/var/lib/myers4/backups
app=/opt/myers4/controller/current
mkdir -p "$dir"
PYTHONPATH="$app" "$app/venv/bin/python" -m myers4_service \
    --backup "$dir/myers4-$(date -u +%Y%m%d-%H%M%S).db"
# Names sort by time.
ls -1 "$dir"/myers4-*.db | head -n -7 | while IFS= read -r old; do rm -f -- "$old"; done
