# Deployment

Nothing here has been run on a console, a Raspberry Pi or against Discord. The
"you should see" lines say what the code is written to do. Where a console step
behaves differently, write down what happened.

Three machines, set up in this order:

1. [Controller](#1-controller): a Debian 12 machine (Discord bot and database).
2. [Console](#2-console): your RGH Xbox 360.
3. [Pi agent](#3-raspberry-pi-agent): a Raspberry Pi on the same home network as the console.

Before you start, copy this project folder to the controller and to the Pi.
Run the commands from inside that folder.

## 0. Make two secrets ready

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

The Pi must reach it over HTTPS. You need either an existing reverse proxy with
a certificate, or your own certificate for the controller itself.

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

6. Add the reverse proxy block by hand, using
   [nginx.conf.example](../deploy/controller/nginx.conf.example) or
   [Caddyfile.example](../deploy/controller/Caddyfile.example) with your own name
   and certificate. The installer never edits a proxy or firewall.

   Check from another machine (use your name):

       curl -s -o /dev/null -w '%{http_code}\n' https://myers4.example.com/v1/agent/sync

   You should see `405` (the address is reached; only POST is accepted).

   Without a proxy: set `MYERS4_LISTEN_HOST`, `MYERS4_TLS_CERT` and
   `MYERS4_TLS_KEY` instead. The key must be readable by the `myers4` user.

A database backup is taken daily into `/var/lib/myers4/backups` (newest 7 kept).
It is on the same disk, so copy it elsewhere if you care about the history.

## 2. Console

You do these steps yourself. Nothing in this project changes the console's
firmware, DashLaunch or game files.

Keep the console off Xbox Live for all of this. The mod will not start in an
online match (`onlinegame`), and no authorised way to join this host over Xbox
Live is known. See [research](xbox-tu4-research.md#official-xbox-live-joining).

1. Back up first: saves, `launch.ini` and your CoD4 game folder.
2. Make a **separate clean copy** of the CoD4 game folder (USA/Europe release)
   and do everything below in the copy. Never change the original.
3. Install title update **TU4** for USA/Europe.
4. Install **CoD Xe r351** as a DashLaunch plugin, following
   [the CoD Xe Xbox 360 guide](https://codxenon.dev/guides/codxe/xbox-360/).
   Use release `r351`, not a newer one (see [decisions](decisions.md)).
5. Install the CoD Xe fastfile package for CoD4 into the game copy. The
   [Bot Warfare guide](https://codxenon.dev/guides/iw3/bot-warfare/) links to it.
   You should end up with `codxe_common_mp.ff` and `codxe_ui_mp.ff` installed
   where that package says. Do not install Bot Warfare separately: the next step
   includes the parts used.
6. On a computer with Python, git and internet, build the mod.

       make mod

   You should see `built dist/myers4-1.0.0.zip`. It fetches Bot Warfare for your
   private use; do not redistribute the result.
7. Copy the `_codxe` folder from `dist/` into the game copy. You should then
   have `<game copy>\_codxe\mods\myers4\`.
8. Start the game copy. In the main menu choose **Mods**, then **Myers4**.
9. Open a **System Link** lobby: game type **Team Deathmatch**, first map
   **Crash**. Start the match.
10. Leave the host alone. It only spectates and never becomes a player. Other
    players join over System Link.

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

   With a private certificate authority, copy its certificate to
   `/etc/myers4/controller-ca.pem` (`sudo chmod 644`) and set `MYERS4_CA_FILE`.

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

To upgrade, run the install script again from the newer project folder. Settings
and the database are kept. To undo, see [rollback](rollback.md).
