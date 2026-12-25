# Deployment

Nothing here has been run on a console, a Raspberry Pi or against Discord. The
"you should see" lines say what the code is written to do. Where a console step
behaves differently, write down what happened.

There are three machines. Do them in this order, because the console carries the
risks that could stop the project:

1. [Get ready](#0-get-ready), then [Console](#2-console) and stages A to D of the
   [test plan](test-plan.md). Stop and report if a stage fails.
2. [Controller](#1-controller): your Debian 12 server (Discord bot and database).
3. [Pi agent](#3-raspberry-pi-agent), then the remaining stages of the test plan.

The game works without the controller and the Pi.

## 0. Get ready

### The project folder

Use a Linux machine: the Pi is ideal, because it needs the folder anyway.
Commands below are run inside the project folder.

    sudo apt update
    sudo apt install git make unzip python3 python3-pytest
    unzip myers4-source.zip
    cd myers4
    python3 --version
    make check

You should see Python 3.11 or newer and a line ending in `passed`. To put the zip on
another machine: `scp myers4-source.zip user@machine:`.

### Shopping list for the console tests

| Needed | For |
|---|---|
| RGH console with XBDM and DashLaunch, wired network | hosting. It **only spectates**, so it never counts as a player |
| One stock console with its own copy of CoD4 | stages B to D (you against the bot) |
| A second stock console with its own copy, and a second person | stage E (two players). Without it, mark stage E "not run" |
| All consoles on the same home network, same CoD4 release and update | System Link |

### Secrets for the controller (skip until you reach section 1)

1. Token shared by the controller and the Pi. Run this, and type or paste the
   result straight into both settings files (steps 1 and 3). Do not save it
   anywhere else.

       python3 -c "import secrets; print(secrets.token_urlsafe(32))"

   You should see one line of 43 characters.

2. Discord bot, in the [Discord developer portal](https://discord.com/developers/applications):
   1. Create an application and add a bot. No privileged intents are needed.
   2. Copy the bot token (you will type it into the controller settings).
   3. Invite it to your server with the scopes `bot` and `applications.commands`
      and the permissions View Channel and Send Messages.
   4. In Discord, turn on Developer Mode, then copy the ids of your server, the
      channel, and the role or user that may restart rounds.

## 1. Controller

The Pi must reach it over HTTPS. Choose one now:

* **Way A:** you already run nginx or Caddy there and have a domain name.
* **Way B:** no domain or proxy. The controller uses a certificate you make yourself.

1. Install what the installer needs.

       sudo apt install python3 python3-venv iproute2

2. Preview. Nothing is changed.

       sudo bash deploy/controller/install.sh --dry-run

   You should see a list of `would run:` lines and no `CHECK FAILED` line.

3. Install. It downloads the Python packages, so it needs internet access.

       sudo bash deploy/controller/install.sh

   You should see the machine name and be asked to type it. At the end:
   `Not started: fill in /etc/myers4/controller.env`.

4. Fill in the settings.

       sudoedit /etc/myers4/controller.env

5. Start it and check.

       sudo systemctl enable --now myers4-controller
       sudo bash deploy/health.sh controller

   You should see `service: active`, `configuration ok`, `ok` and
   `last sync: never` (so the script ends with an error until the Pi is set up).
   In Discord, `/help` should answer.

6. Make it reachable over HTTPS.

   **Way A, existing proxy.** Add the block from
   [nginx.conf.example](../deploy/controller/nginx.conf.example) or
   [Caddyfile.example](../deploy/controller/Caddyfile.example) by hand, with your
   own name and certificate, and reload the proxy. The installer never edits a proxy.
   With nginx run `sudo nginx -t` before reloading.

   **Way B, own certificate.** Replace `SERVER_ADDRESS` with the server's public IP
   address in the first line, then run the rest as they are.

       ADDR=SERVER_ADDRESS
       sudo openssl req -x509 -newkey rsa:3072 -nodes -days 3650 \
           -keyout /etc/myers4/controller-key.pem -out /etc/myers4/controller-cert.pem \
           -subj "/CN=myers4" -addext "subjectAltName=IP:$ADDR" \
           -addext "keyUsage=critical,digitalSignature,keyCertSign"
       sudo chown root:myers4 /etc/myers4/controller-key.pem
       sudo chmod 640 /etc/myers4/controller-key.pem
       sudo chmod 644 /etc/myers4/controller-cert.pem

   In `/etc/myers4/controller.env` set these four, then restart.

       MYERS4_LISTEN_HOST=0.0.0.0
       MYERS4_LISTEN_PORT=8787
       MYERS4_TLS_CERT=/etc/myers4/controller-cert.pem
       MYERS4_TLS_KEY=/etc/myers4/controller-key.pem

       sudo systemctl restart myers4-controller

   Allow incoming TCP 8787 in the firewall you use (for example
   `sudo ufw allow 8787/tcp`, and the Hetzner firewall if you have one). If your home
   address is fixed, allow only that address.

7. Check from another machine. Way A (your name):

       curl -s -o /dev/null -w '%{http_code}\n' https://myers4.example.com/v1/agent/sync

   Way B: copy `controller-cert.pem` (not the key) there first, then

       curl -s --cacert controller-cert.pem -o /dev/null -w '%{http_code}\n' https://SERVER_ADDRESS:8787/v1/agent/sync

   You should see `405`: the address is reached, and only POST is accepted.

A database backup is taken daily into `/var/lib/myers4/backups` (newest 7 kept).
It is on the same disk, so copy it elsewhere if you care about the history.

## 2. Console

You do these steps yourself. Nothing in this project changes the console's
firmware, DashLaunch or game files.

Keep the console off Xbox Live for this System Link deployment. The default
configuration blocks online matches. Experimental unranked private-match logic
is available separately; there is no authorised Xbox Live joining route established.
See [private lobby validation](private-lobbies.md) and
[research](xbox-tu4-research.md#official-xbox-live-joining).

1. Back up first: saves, `launch.ini` and your CoD4 game folder.
2. In DashLaunch, check these and save if you change them. Note the old values.
   * `liveblock` is enabled, so the console cannot reach Xbox Live.
   * `xbdm.xex` is one of the plugins (needed only for the Pi).
   * `dumpfile` is set, for example `Hdd:\crashlog.txt`. A crash then leaves a log.
3. Make a **separate clean copy** of the CoD4 game folder (USA/Europe release) and
   do everything below in the copy. It must be a plain folder containing
   `default_mp.xex`, not an ISO or Games on Demand package
   ([guide](https://codxenon.dev/guides/prepare-game-files/)).
4. Title update **TU4**. You said this is installed. To check or repair it: the file is
   `TU_10LC1V6_0000004000000.0000000000101`, it belongs in `Hdd1:\Cache`, keep its name,
   and reboot afterwards
   ([guide](https://codxenon.dev/guides/title-updates/xbox-360/)).
5. Install **CoD Xe r351**:
   1. Download `codxe.xex` from the
      [r351 release page](https://github.com/michaeloliverx/codxe/releases/tag/r351).
      Not a newer release (see [decisions](decisions.md)).
   2. Copy it to the console, for example to `Hdd:\Plugins\codxe.xex`.
   3. In DashLaunch set it as a free plugin slot, save, and reboot
      ([guide](https://codxenon.dev/guides/codxe/xbox-360/)).
6. Install the CoD Xe fastfiles. Download
   [codxe-iw3-fastfiles-v0.1.0.zip](https://downloads.codxenon.dev/codxe-iw3-fastfiles-v0.1.0.zip),
   extract it, and copy its `_codxe` folder into the game copy, merging folders. You can
   leave out `_codxe\usermaps` (custom maps). You need:

       <game copy>\_codxe\zone\codxe_common_mp.ff
       <game copy>\_codxe\zone\codxe_ui_mp.ff

   Their guide asks for "the latest" CoD Xe. `r351` was the latest tagged release when
   this was written, but the pair was not tested here.
7. Build the mod on the machine from section 0.

       make mod

   You should see `built dist/myers4-1.0.0.zip`. Two `endless loop` warnings from Bot
   Warfare are normal. Do not install Bot Warfare separately, and do not share the result.
8. Copy the `_codxe` folder from `dist/` into the game copy, merging again. Check that
   you now have:

       <game copy>\_codxe\mods\myers4\MANIFEST.sha256
       <game copy>\_codxe\mods\myers4\maps\mp\gametypes\_callbacksetup.gsc
       <game copy>\_codxe\mods\myers4\config\myers4.cfg

9. Start the game copy (multiplayer). In the main menu choose **Mods**, then **Myers4**.
   The top left should then name the mod.
10. Choose **System Link**, create a game: type **Team Deathmatch**, first map **Crash**.
    Start the match.
11. Leave the host alone. Other consoles choose **System Link** in the CoD4 multiplayer
    menu and join from the list. No changes are made on them. They may stay signed in to
    their normal profiles.

To change a setting, edit `config/myers4.cfg` in the mod folder. It is read at each map
load. For quick tests use `round_seconds=180`.

What the screen should show (expected, not yet observed):

| Situation | Text |
|---|---|
| Always | `Myers4` at the top |
| No players yet | `Waiting for players` |
| Round starting | `Mike Myers is released in` with a countdown |
| Your role | `You are a Human` or `You are Mike Myers` |
| One Human left | `Last Human: Mike Myers can now be knifed` |
| Round over | `Humans win`, `Mike Myers wins`, `Draw` or `Round restarted` |
| Joined late | `You will join the next round` |

With one player, one bot named `[BOT] Mike Myers` should appear as the hunter.

Two things to check early, because they are unproven: that another, unmodified
console can join this host, and that players stay connected when the map changes.

**Aurora autostart** is optional. It can start the game after a cold boot, but a
person must still open the lobby and press Start.

## 3. Raspberry Pi agent

Raspberry Pi OS with Python 3.11 or newer. No extra packages. The agent only
makes outgoing connections.

The console must have XBDM running (the DashLaunch `xbdm.xex` plugin). XBDM has
no password: anyone on your network who can reach TCP port 730 can control the
console, so keep it on a network you trust.

1. Preview, then install.

       sudo bash deploy/agent/install.sh --dry-run
       sudo bash deploy/agent/install.sh

   You should see `Not started: fill in /etc/myers4/agent.env`.

2. Find `MYERS4_MOD_PATH`, the mod folder as XBDM names it. In a file browser on
   the console (for example Aurora's), note where the game copy is. XBDM usually
   calls the internal drive `Hdd:` even where a file browser says `Hdd1:`, and a
   USB drive `Usb0:`. This naming is not verified here; step 4 tells you if it is
   right. Example: `'Hdd:\Games\CoD4\_codxe\mods\myers4'`. Keep the single quotes.

3. Fill in the settings (console address, controller URL, token, mod path).

       sudoedit /etc/myers4/agent.env

   With way B, copy the controller's certificate to the Pi and point to it:

       sudo install -m 644 controller-cert.pem /etc/myers4/controller-ca.pem

       MYERS4_CONTROLLER_URL=https://SERVER_ADDRESS:8787
       MYERS4_CA_FILE=/etc/myers4/controller-ca.pem

4. With the mod running a System Link match, do the read-only console check.

       sudo bash deploy/health.sh agent --probe

   You should see `console: answers`, the running title ending in
   `default_mp.xex` `(CoD4)`, and at least one `status0.txt` or `status1.txt`
   line saying `readable, boot ..., sequence ...`. If both say
   `missing or locked`, the mod path is wrong or the mod is not running.

5. Start and check.

       sudo systemctl enable --now myers4-agent
       sudo bash deploy/health.sh agent

   You should see `service: active`, `configuration ok` and a line starting
   `healthy:` ending with `link ok, dropped events 0`.

6. In Discord, `/status` should show the map and phase.

## If something is wrong

| You see | Look at |
|---|---|
| Service not `active` | `journalctl -u myers4-controller` or `journalctl -u myers4-agent` |
| Agent log mentions 401 or 403 | token or `MYERS4_HOST_ID` differ between the two files |
| `link host_offline` | console address, XBDM plugin, network |
| `link title_not_running` | CoD4 is not the running game |
| `link mod_missing` | mod not chosen, wrong `MYERS4_MOD_PATH` |
| `link game_stalled` | the game froze; a person restarts it and opens the lobby |

To report a problem, see [the test plan](test-plan.md#reporting-a-problem).

To upgrade, run the install script again from the newer project folder. Settings
and the database are kept. To undo, see [rollback](rollback.md).
