# Xbox 360 TU4 research

Checked 25 December 2026. "Source" means read in source code; it does **not**
mean seen working on a console. Nothing in this file was run on hardware.

## Pinned sources

| Source | Pin | Used for | Licence |
|---|---|---|---|
| [CoD Xe](https://github.com/michaeloliverx/codxe) | release `r351`, commit `fd6e9525666f5404433a782d60a4bc91cbaf4981` (30 Sep 2026) | mod loading, script functions | GPL-3.0, installed separately |
| [IW3 Bot Warfare Xenon](https://github.com/codxenon/iw3-bot-warfare-xenon) | `v2.5.0-xenon`, commit `5783de5e86d521642cb1284a207e5ec3df04a044` (11 Sep 2026) | hunter AI, waypoints | **no licence file**, so fetched by the operator, never stored here |
| [iw3-console-codjumper](https://github.com/michaeloliverx/iw3-console-codjumper) | `18999981ef10cd65783566c80c85a6f267b29985` | evidence of TU4 script behaviour | MIT for its own work; it contains modified game scripts, so read only |
| [xbdm.py](https://github.com/MobCat/xbdm.py) | `77aa541d2abb9b9bca28bb731d661ccd68193bc8` | evidence of the XBDM text protocol | none stated, so read only |
| [discord.py](https://github.com/Rapptz/discord.py) | `v2.7.1` | Discord client | MIT |

### Why not the newest versions

CoD Xe's main branch has since moved mods from `_codxe/mods` to
`_codxe/games/iw3/mods`, and Bot Warfare `v2.6.0-xenon` is packaged for that
layout. The [published guide](https://codxenon.dev/guides/iw3/bot-warfare/)
and the newest tagged CoD Xe release both use the older layout, so Myers4 pins
that matching pair. Do not mix them: a `r351` console will not find a mod
packaged for the new layout.

The guide also requires the CoD Xe fastfile package
(`codxe_common_mp.ff`, `codxe_ui_mp.ff`) on the host. It does not say whether
a stock client can join a host that has it. That is the first thing to check
in A02.

## Mod loading

* The host file `game:\_codxe\mods\<mod>\maps\mp\gametypes\_callbacksetup.gsc`
  replaces the stock script. That is the only stock script Myers4 replaces.
* The active mod is the `fs_game` dvar, set by choosing it in the **Mods**
  menu, and archived, so it should persist over restarts (source).
* `mod.cfg` runs only when the mod is chosen in the menu, not at boot, so
  Myers4 does not rely on it.

## Script functions relied on

| Function | Evidence | Note |
|---|---|---|
| `exec(string)` | CoD Xe `gsc_functions.cpp` | used for one fixed form: `map <allowlisted id>` |
| `fs_testfile/fopen/readline/writeline/fclose` | same | confined to the active mod folder. Returns `0` on failure; throws if all 8 handles are busy |
| `addtestclient(name)` | same | how the bot gets its name |
| `player.isbot` | CoD Xe `gsc_fields.cpp` | read from the connection type. Bot Warfare clears `pers["isBot"]` while a bot is alive, so that flag is unsafe |
| `botaction`, `botmoveto`, `botstop` | CoD Xe `sv_bots.cpp` | used by Bot Warfare |
| `settext` | CoD Xe `gsc_methods.cpp` | replaced to free old config strings |
| `map_restart`, `setgameendtime`, `kick`, `setclientdvars`, `setweaponammoclip` and other stock calls | used by TU4 scripts | listed in `tools/gscvm/builtins.json` |

## Stock behaviour that shaped the design

| Finding (TU4 `_globallogic`) | Consequence |
|---|---|
| `war::main` runs `_globallogic::init` (reads `scr_oldschool`), then `_callbacksetup::SetupCallbacks` | first safe hook for dvars |
| `endGame` on console finishes with `exitLevel(false)` and updates win/loss | Myers4 never calls it; it ends rounds itself |
| `level.rankedMatch` = online **and** not a private match | see the interlock below |
| `updateGameEvents` returns early if `numLives` is 0 | lives are enforced by Myers4 instead |
| `hostIdledOut` ends only ranked games | an inert host is tolerated in System Link |
| spawning a player with a team opens the team menu unless `pers["team"]` is already set | connect wrapper sets `spectator` first |

## Branding surfaces

| Surface | Lead | Status |
|---|---|---|
| Team names | `g_TeamName_Allies/Axis`. A console mod for this very title sends them with `setClientDvars` on connect | implemented; **unverified** on a stock client |
| Team menus | menus read `"@" + dvarstring("g_TeamName_...")`, a localisation lookup, so plain text may show with a leading `@` or not at all | unverified; Myers4 does not open these menus |
| Mode name on scoreboard, loading screen and lobby | comes from the stock gametype `war` and client localisation. No replicated field found | treated as **unsupported**; will say Team Deathmatch |
| Lobby/session label | the host's gamertag; no script access found | **unsupported** |
| In-game title, role, timers, result | server-authored HUD text | implemented |

The team-name dvars are not archived in the scripts read, and stock servers set them again
on each map. Check in A15 that a client's next normal match shows normal names.

## Changing map without returning to the lobby

`exec("map <id>")` is the documented purpose of CoD Xe's `exec`
(`exec("map trainer")` appears in its IW4 guide). Whether System Link clients
stay connected through it on IW3 TU4 is **not documented anywhere found**. It
is the largest technical risk in the project and is isolated in one function,
`changeMap` in `_round.gsc`. If clients drop, the only alternative found is
`exitLevel(false)`, which returns everybody to the lobby and needs someone to
press Start on the host.

## Host control channel

No documented remote way was found to run a CoD4 console command from the
network, and memory writes are out of bounds. XBDM does offer file transfer,
and CoD Xe offers file reads, so the two meet in a small text file. The mod
decides what each command may do. XBDM has no authentication: anyone on the
home LAN who can reach TCP 730 controls the console. That is a property of the
existing setup; put the console on a trusted network segment.

`magicboot title="..."` (launching a title) is used by the referenced XBDM
client. It is implemented, off by default, and unverified.

## Unattended start

Aurora/DashLaunch can start a title at boot, and `fs_game` should restore the
mod. No documented way was found to create a System Link lobby and start a
match without controller input. After a cold boot or a crash, a person must
press the menu buttons on the host (steps in `deployment.md`). Recovery is
therefore **not** unattended.

## Official Xbox Live joining

Not established. [Microsoft's Community Standards](https://www.xbox.com/en-US/legal/community-standards)
prohibit tampering and circumventing restrictions, and accounts can be
suspended. No authorised route for joining a host on modified hardware was
found. The mod blocks online sessions by default. The experimental private-match
opt-in requires both a positive `xblive_privatematch` flag and a defined false
`level.rankedMatch`, as represented in the stock-behaviour test stub. The mod
does not set either flag. Actual console/network behaviour remains unverified.
This still blocks acceptance gate A03 and therefore the production release.
