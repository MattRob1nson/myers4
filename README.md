# Myers4 — Xbox Live Private Match Setup

Myers4 is a Mike Myers game mode for **Call of Duty 4: Modern Warfare (Xbox 360, TU4)**, designed for invite-only Xbox Live private matches. One player is the hunter and everyone else survives. Only legal melee kills decide player-versus-player eliminations; player-controlled roles can shoot and throw grenades for non-lethal slowing hits. When there is only one human player, Bot Warfare provides the hunter. A Raspberry Pi agent and a Discord controller optionally add live round information, map voting and remote round restarts.

The host runs Myers4 through CoD Xe. Joining consoles use their ordinary copy of CoD4; the design does not require installing Myers4 on clients. Actual stock-client joining, bot behaviour and automatic map changes in private matches remain to be validated on hardware. Public and ranked matches are blocked by the mod's eligibility check.

## 1. Requirements

- An RGH Xbox 360 with DashLaunch, hosting CoD4.
- A clean, legally obtained USA/Europe copy of CoD4, extracted to a normal game folder, with title update TU4.
- An existing working Xbox Live private match setup: verify a stock console can join a standard private match on the host before installing the mod.
- One stock Xbox 360, Xbox One or Xbox Series console with compatible CoD4 multiplayer access; a second client is useful for multiplayer testing.
- Optional for source builds only: a Linux computer with Python 3.11 or later, Git and Make.
- Optional: a Raspberry Pi on the host's trusted local network, XBDM, a Debian server with HTTPS, and a Discord server for the controller.

CoD Xe `r351` and IW3 Bot Warfare Xenon `v2.5.0-xenon` are the pinned versions. The build integrates Bot Warfare automatically; do not install it separately for Myers4.

## 2. Prepare the host

1. Back up your saves, `launch.ini` and original CoD4 folder.
2. Make a separate, clean copy of your CoD4 game folder. It should contain `default_mp.xex` and the original game assets. Keep the original copy untouched.
3. Before adding CoD Xe, launch multiplayer, create a private Team Deathmatch on Crash, invite a stock console and verify the client can join, spawn and play.
4. Exit the game before installing the mod components.

## 3. Install CoD Xe on the Xbox 360

### 3.1 Install the plugin

1. Download [codxe.xex (r351)](https://github.com/michaeloliverx/codxe/releases/download/r351/codxe.xex) from the [CoD Xe release](https://github.com/michaeloliverx/codxe/releases/tag/r351).
2. Copy it to your console, for example `Hdd1:\Plugins\codxe.xex`, using Aurora's file manager, USB or your trusted local FTP connection.
3. Launch DashLaunch and open **Plugins**.
4. Choose an unused plugin slot and select `codxe.xex`. Do not overwrite an existing plugin.
5. Save your DashLaunch configuration and reboot.
6. If you intend to use the Pi agent later, ensure your existing XBDM plugin is configured. Set a crash-log path if desired and record your existing settings for rollback.

Official reference: [Install CoD Xe on Xbox 360](https://codxenon.dev/guides/codxe/xbox-360/).

### 3.2 Verify TU4

CoD Xe requires the correct title update. For the supported CoD4 USA/Europe release, the TU4 file belongs at:

```text
Hdd1:\Cache\TU_10LC1V6_0000004000000.0000000000101
```

If the correct update is already active, leave it alone. Do not rename the file. Reboot after installing it.

References: [CoD Xe supported title updates](https://github.com/michaeloliverx/codxe/blob/main/docs/title-updates.md) and [Xbox 360 title update installation](https://codxenon.dev/guides/title-updates/xbox-360/).

### 3.3 Install the required fastfiles

1. Open the [CoD4 Fastfiles guide](https://codxenon.dev/guides/iw3/fastfiles/) and obtain the IW3 fastfiles package.
2. Extract the package and merge its `_codxe` directory into your copied CoD4 game directory.
3. Retain both required fastfiles. Custom usermaps are optional and are not used by Myers4.

The expected game directory is:

```text
CoD4/
├── default_mp.xex
├── _codxe/
│   └── zone/
│       ├── codxe_common_mp.ff
│       └── codxe_ui_mp.ff
└── (original game files)
```

Myers4 loads loose GSC scripts using CoD Xe rather than requiring a custom `patch_mp.ff`. The current fastfiles guide targets the latest CoD Xe; the project pins r351 for dependency compatibility, and that combination still needs hardware verification.

### 3.4 Verify the installation before adding Myers4

1. Launch `default_mp.xex` and check that the multiplayer main menu contains **Mods**.
2. Ensure no mod is selected.
3. Create another private Team Deathmatch on Crash and invite the same stock console.
4. Verify it joins and plays normally. This checks CoD Xe and the fastfiles independently of Myers4. If it fails, record the exact error before proceeding.

## 4. Download the ready-to-install Myers4 package

Open [GitHub Releases](https://github.com/MattRob1nson/myers4/releases/latest) while signed into your authorized GitHub account. Download the `myers4-YYYY-MM-DD-n.zip` asset (not the automatic source-code ZIP) and `SHA256SUMS.txt`. Release dates use Europe/London time; the final number increments for each build tag that day.

The package includes Myers4, its pinned Bot Warfare scripts and waypoints, and a verified configuration with private-match support enabled. No local build is needed. CoD Xe and its official fastfiles are still installed separately as described in section 3. The private release assets are for personal private use; do not redistribute them without permission.

Optional checksum verification on Linux: save both assets in the same folder and run `sha256sum -c SHA256SUMS.txt`.

### Optional: build from source

On a Linux computer, install the build dependencies:

```bash
sudo apt update
sudo apt install -y git make unzip python3 python3-pytest
python3 --version
```

Clone the repository using your existing authorized GitHub credentials, or download its source ZIP from GitHub and extract it:

```bash
git clone https://github.com/MattRob1nson/myers4.git
cd myers4
make check
make demo
make mod
```

The build script fetches the pinned Bot Warfare source, assembles the GSC scripts, and produces `dist/myers4-1.0.0.zip` and an extracted mod directory. The third-party Bot Warfare project has no stated licence, so build for your own private use and do not redistribute the packaged result without permission.

If the tests or build fail, resolve the error before installing. Tests run in a simulation and do not prove console compatibility.

## 5. Install and configure Myers4

1. Unzip the downloaded `myers4-YYYY-MM-DD-n.zip` (or `dist/myers4-1.0.0.zip` if you built from source). Copy its `_codxe` folder into your CoD4 game copy, merging it with the existing CoD Xe folder.
2. Check the resulting structure:

```text
CoD4/
└── _codxe/
    ├── zone/
    │   ├── codxe_common_mp.ff
    │   └── codxe_ui_mp.ff
    └── mods/
        └── myers4/
            ├── MANIFEST.sha256
            ├── mod.cfg
            ├── config/
            │   └── myers4.cfg
            ├── maps/
            │   └── mp/
            │       ├── gametypes/
            │       │   └── _callbacksetup.gsc
            │       └── myers4/
            └── (integrated Bot Warfare files)
```

3. Edit the installed `_codxe/mods/myers4/config/myers4.cfg` and set the following for initial testing. Leave other settings and the map pool unchanged.

```ini
allow_private_lobbies=1
round_seconds=180
grace_seconds=10
intermission_seconds=10
max_humans=12
solo_role=survivor
bot_skill=3
bot_awareness=2
oldschool=1
brand_client_dvars=1
status_interval=2
hud=1
```

Once testing is successful, restore `round_seconds=900` and `grace_seconds=30` for full-length rounds.

CoD Xe executes the root `mod.cfg` when Myers4 is activated. This preset is separate from `config/myers4.cfg`, which controls the custom game and is read on map load. The shipped preset enables Old School; to intentionally disable it, also change `scr_oldschool` in `mod.cfg` and check the lobby setting before starting. Unloading Myers4 does not automatically restore the previous lobby settings; reset them before hosting a different game.

The private-match setting is read each map load. Myers4 allows an online session only when the game identifies it as private and unranked. It does not change the session flags.

**Map transition:** a physical test of the previous direct cross-map load returned the host to Multiplayer and disconnected the guest; the explicit same-map restart worked. The subsequent `map_rotate` candidate timed out and restarted the same map. This candidate tries the script-level `map(next,true)` handoff for private matches with default `map_rotation=rotate`. This alternative is **not yet confirmed on hardware**. If cross-map loading still disconnects, set `map_rotation=restart`, reload Myers4 and play consecutive rounds on the same map. That fallback disables next-map voting. Offline tests can use `map_rotation=engine` to exercise the script map handoff without changing session flags.

## 6. Host an Xbox Live private match

1. Launch the copied CoD4 game's `default_mp.xex`.
2. Select **Mods → Myers4**. Verify Myers4 is named as the selected mod when you return to the menu.
3. Enter the Xbox Live multiplayer menu and choose **Private Match**.
4. The shipped lobby preset requests **Team Deathmatch**, **Old School**, minuscule health (1 HP), unlimited stock score/time/lives, one stock round, no killcam or killstreaks, no team balancing and no friendly fire. Verify those settings in Game Setup before starting (the stock lobby may reset settings when it opens; correct any discrepancies manually until the pre-match regression is verified). Choose your starting map and set the lobby to invite-only using the available privacy options.
5. Start the match with the host alone and verify the idle HUD. The host is a spectator and does not count as a player.
6. Check the in-game HUD and, if available via Aurora or local FTP, open the newer of `_codxe/mods/myers4/io/status0.txt` and `status1.txt`.

Before players join, an eligible running match should show:

```ini
M4STATUS=1
phase=IDLE
humans=0
health=ok
detail=-
```

After confirming the idle status, invite your stock test client through the ordinary Xbox Live invitation workflow and verify the first round begins.

If `health=paused` and `detail=online_blocked`, the current match did not meet the private/unranked eligibility check. Confirm the mod's configuration and the session type; do not bypass the check.

Expected gameplay:

- The host spectates and the first human plays against `[BOT] Mike Myers`.
- With two or more humans, a human becomes the hunter and the solo bot is removed at the next round.
- Hunters are held during the grace period; no player combat damage or impact slowdown is applied.
- Player-controlled hunters and survivors keep normal stock/Old School weapons, ammunition and pickups. Opposing gunfire, explosive hits and early survivor melee do not reduce health, but refresh a brief 30% movement slowdown (750 ms). The AI hunter remains knife-only. Native hit markers and actual physical-console slowdown still require verification.
- Both playing roles spawn with 1 HP, overriding the stock Old School health increase. The damage gate still rejects disallowed attacks; legal knife hits are lethal. Allowed environmental damage to survivors can therefore be fatal with even a small hit.
- The hunter can eliminate survivors only with melee. With only one human surviving, that player may kill the hunter only by knife melee; bullets, explosives and grenade impacts remain non-lethal. Environmental damage to survivors retains the existing rules.
- The round ends on the last elimination, timer expiration or applicable rule outcome.
- Players joining mid-round spectate until the next round.
- The next map is selected automatically, or by a Discord vote if the controller is configured.

The game remains internally Team Deathmatch so clients can use the stock gametype. Myers4 is designed around stock maps and player assets. In-game branding and team labels may differ on stock clients.

## 7. Validate stock-console compatibility

Run these tests in order using consenting players in the private lobby. Record console models, exact error text and pass/fail results.

| Stage | Test | Expected |
|---|---|---|
| 1 | Standard private match without CoD Xe | Stock client joins, spawns, moves |
| 2 | CoD Xe without a selected mod | Stock client still joins and plays |
| 3 | Myers4, one stock client | HUD, human role and bot hunter appear |
| 4 | Grace, loaded weapons, impact slowdown, knife rules, timer | Both player roles can fire and use pickups; opposing impacts briefly slow without damage; only legal knife eliminations; correct winner |
| 5 | Second client and mid-round joins | Human hunter, no solo bot after next round |
| 6 | Map change and rejoin | Both clients remain connected through three map changes; reconnect works |
| 7 | Rank, XP, unlocks and options | Compare with pre-test records; no lasting changes |
| 8 | Host restart and leave/rejoin | Reopen the lobby manually and verify recovery |

A failure in stage 1 or 2 must be diagnosed separately from the Myers4 scripts. Automatic map rotation is especially important: the simulator does not model Xbox Live session persistence.

If a match fails or the client reports a script or asset error, stop and record the exact message, the failing stage, both status files and any crash log. Unload the mod and restart the title before returning to ordinary multiplayer.

## 8. Optional Discord and Raspberry Pi integration

The game can run without this subsystem. Enable it if you want live round status, player listings, map voting and administrator restarts.

```text
Xbox 360 (Myers4)
    ← local XBDM file access → Raspberry Pi
                                → outbound HTTPS → Controller + SQLite + Discord
```

### 8.1 Create the Discord application

1. Open the [Discord Developer Portal](https://discord.com/developers/applications).
2. Create an application and a bot. No privileged intents are needed.
3. Copy the bot token securely.
4. Install the bot to your test server with the `bot` and `applications.commands` scopes, granting View Channel and Send Messages.
5. Enable Developer Mode in Discord and copy your server ID, channel ID and the administrator role or user IDs.
6. Generate a separate controller/agent shared token:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
```

Do not commit either token or share your environment files.

### 8.2 Install the controller (Debian 12)

Clone or copy the project onto the server, then from the project root:

```bash
sudo apt update
sudo apt install -y python3 python3-venv iproute2
sudo bash deploy/controller/install.sh --dry-run
sudo bash deploy/controller/install.sh
sudoedit /etc/myers4/controller.env
```

Complete the settings using [the controller environment example](deploy/controller/myers4-controller.env.example). Replace the placeholders with your own values.

```dotenv
MYERS4_HOST_ID=home-rgh
MYERS4_AGENT_TOKENS=YOUR_SHARED_TOKEN
MYERS4_DISCORD_ENABLED=true
MYERS4_DISCORD_TOKEN=YOUR_BOT_TOKEN
MYERS4_GUILD_ID=YOUR_SERVER_ID
MYERS4_CHANNEL_ID=YOUR_CHANNEL_ID
MYERS4_ADMIN_ROLE_IDS=YOUR_ADMIN_ROLE_ID
MYERS4_LISTEN_HOST=127.0.0.1
MYERS4_LISTEN_PORT=8787
MYERS4_DB_PATH=/var/lib/myers4/myers4.db
```

Use an existing HTTPS reverse proxy and a valid certificate for your controller domain. Adapt the project's [Caddy example](deploy/controller/Caddyfile.example) or [nginx example](deploy/controller/nginx.conf.example). The installer does not change your proxy. Verify the proxy configuration before reloading it.

```bash
sudo systemctl enable --now myers4-controller
sudo bash deploy/health.sh controller
curl -s -o /dev/null -w '%{http_code}\n' https://myers4.example.com/v1/agent/sync
```

Replace the example domain. The HTTPS endpoint should return 405 for this GET request; the agent uses authenticated POST requests. The health check reports that no agent has synced until the Pi is configured.

### 8.3 Install the Raspberry Pi agent

Use Raspberry Pi OS with Python 3.11 or later. The Pi must reach the console over its trusted local network and the controller over HTTPS.

XBDM has no authentication. Keep its TCP port 730 confined to the trusted local network; never forward it to the Internet.

On the Pi, from the project directory:

```bash
sudo bash deploy/agent/install.sh --dry-run
sudo bash deploy/agent/install.sh
sudoedit /etc/myers4/agent.env
```

Complete [the agent environment settings](deploy/agent/myers4-agent.env.example). Use the same host ID and shared token as on the controller.

```dotenv
MYERS4_HOST_ID=home-rgh
MYERS4_CONTROLLER_URL=https://myers4.example.com
MYERS4_AGENT_TOKEN=YOUR_SHARED_TOKEN
MYERS4_CONSOLE_HOST=192.168.1.50
MYERS4_CONSOLE_PORT=730
MYERS4_MOD_PATH='Hdd:\Games\CoD4\_codxe\mods\myers4'
MYERS4_RELAUNCH_ENABLED=false
MYERS4_STATE_DIR=/var/lib/myers4-agent
```

Replace the example IP and path with your console's actual values. XBDM path naming may differ from Aurora. Keep the single quotes around console paths.

With Myers4 running a private match:

```bash
sudo bash deploy/health.sh agent --probe
sudo systemctl enable --now myers4-agent
sudo bash deploy/health.sh agent
```

The probe should detect `default_mp.xex` and a readable status file. The agent should report an active service and healthy console link.

### 8.4 Check Discord commands

| Command | Purpose |
|---|---|
| `/help` | Command overview |
| `/status` | Current map, phase and time |
| `/players` | Active players and roles |
| `/rotation` | Eligible maps and recent rotation |
| `/vote` | Vote for the next map |
| `/restart` | Restart the current round (administrator only) |

Test one vote, a tie, changing a vote, a map transition and a round restart in the private lobby. Verify that the winning map actually loads and the host stays connected. The bot does not create Xbox Live lobbies or invite players itself.

## 9. Troubleshooting

| Symptom | Check |
|---|---|
| Mods menu missing | CoD Xe plugin loaded, correct TU4, correct game region, reboot completed |
| Myers4 absent from Mods list | Installed directory path and build output |
| Stock client cannot join | Repeat the unmodified and CoD Xe-only baseline tests |
| `detail=online_blocked` | Exact opt-in value `allow_private_lobbies=1`; private, unranked session |
| No bot in solo match | Bot Warfare build output, player count and GSC error log |
| Client disconnects on rotation | Record selected map and exact disconnect error; test another stock map manually |
| `link mod_missing` | Correct `MYERS4_MOD_PATH` and active mod |
| Controller/agent returns 401 or 403 | Matching host ID and shared token |
| Discord status stale | Controller and agent services, HTTPS route, console status sequence |

Inspect Linux services with `journalctl -u myers4-controller` or `journalctl -u myers4-agent`. A diagnostic report can be collected with `sudo bash deploy/report.sh`; inspect it before sharing because it may contain operational information.

To revert, unload Myers4, restart the game, restore your original console configuration if needed, and see [Rollback and recovery](docs/rollback.md).

## Project information

- [Protocol](docs/protocol.md)
- [Technical research](docs/xbox-tu4-research.md)
- [Validation status](docs/validation.md)
- [Third-party components](THIRD_PARTY.md)
- [Licence](LICENSE)

Myers4 is an independent community project. The private-match script logic has passed automated simulation tests; physical-console, stock-client, map-transition and live Discord acceptance tests are not established. Treat this guide as a staged setup and validation procedure, not a certification of production readiness.

