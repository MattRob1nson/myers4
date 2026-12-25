# Rollback and recovery

## Controller

Back up before any upgrade:

    sudo systemctl start myers4-controller-backup.service
    sudo ls -l /var/lib/myers4/backups

You should see a new `myers4-<date>-<time>.db`.

### Go back one release

1. List releases and see which is current.

       ls /opt/myers4/controller/releases
       readlink /opt/myers4/controller/current

2. Point `current` at the older one (here `1.0.0`) and restart.

       sudo ln -sfn releases/1.0.0 /opt/myers4/controller/current.new
       sudo mv -T /opt/myers4/controller/current.new /opt/myers4/controller/current
       sudo systemctl restart myers4-controller
       sudo bash deploy/health.sh controller

   You should see `service: active`. If the log says the database was written by
   a newer version, restore the backup made before the upgrade.

Settings files are not versioned. If a newer release needed new settings, older
code ignores them.

### Restore a database backup

Anything recorded after the backup is lost.

    sudo systemctl stop myers4-controller
    sudo rm -f /var/lib/myers4/myers4.db-wal /var/lib/myers4/myers4.db-shm
    sudo install -o myers4 -g myers4 -m 0600 \
        /var/lib/myers4/backups/myers4-YYYYMMDD-HHMMSS.db /var/lib/myers4/myers4.db
    sudo systemctl start myers4-controller

You should see `service: active` from the health check.

### Remove

    sudo bash deploy/controller/uninstall.sh --dry-run
    sudo bash deploy/controller/uninstall.sh

Settings and database stay. Add `--purge` to delete them too. Remove your
reverse proxy block by hand.

## Pi agent

Same release switch as the controller, under `/opt/myers4/agent`:

    ls /opt/myers4/agent/releases
    sudo ln -sfn releases/1.0.0 /opt/myers4/agent/current.new
    sudo mv -T /opt/myers4/agent/current.new /opt/myers4/agent/current
    sudo systemctl restart myers4-agent

Stopping the agent (`sudo systemctl disable --now myers4-agent`) does not stop
the game; the mod keeps running rounds without it.

Remove with `sudo bash deploy/agent/uninstall.sh` (`--purge` for settings and state).

## Console

1. In the game, open **Mods** and unload `Myers4`. The game remembers the chosen
   mod, so do this before deleting files.
2. Delete `_codxe\mods\myers4` from the game copy. To go back to an earlier
   build instead, copy that build's `_codxe` folder in again.
3. To remove everything: delete the game copy and remove the CoD Xe plugin in
   DashLaunch. Your original game folder was never changed.

## Rotate the agent token (no downtime)

1. Make a new token:
   `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`
2. Controller: set `MYERS4_AGENT_TOKENS=<new>,<old>` in
   `/etc/myers4/controller.env`, then `sudo systemctl restart myers4-controller`.
3. Pi: set `MYERS4_AGENT_TOKEN=<new>` in `/etc/myers4/agent.env`, then
   `sudo systemctl restart myers4-agent`. The health check should say `healthy`.
4. Controller: remove the old token and restart again.

If a token has leaked, skip the overlap: replace it on both machines at once.

## Replace the Discord bot token

Reset it in the Discord developer portal, put it in
`/etc/myers4/controller.env`, and restart the controller.
