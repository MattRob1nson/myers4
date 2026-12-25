# Validation

Last updated 25 December 2026, version 1.0.0.

**Release decision: not production ready.** The offline deliverable is complete.
Every gate that needs a console, a stock client, Discord or official Xbox Live is
not run or blocked.

## What was run

Linux sandbox, Python 3.13. No console, Raspberry Pi, Discord account or server
was available. To repeat: `make check`, `make demo`, `make mod`, and
`PYTHONPATH=tools:tests python3 tools/soak.py 3 1`.

| Check | Kind | Result |
|---|---|---|
| Test suite | unit, integration, simulated | 281 passed on Python 3.13; the demo also passed on 3.11 |
| Lint (`ruff`), types (`mypy --strict` on agent, service, tools) | static | clean |
| `make demo`: real controller and agent processes, mock console | mock | passed |
| `make mod`: fetched Bot Warfare at the pinned commit, built, linted | build | 0 errors; 2 warnings, both in Bot Warfare |
| Two builds compared | build | identical zip |
| Real game scripts, agent and controller together | simulated | passed (`tests/test_end_to_end.py`) |
| Random play, 3 seeds of 3 simulated hours, 941 rounds | simulated | no script error, no broken rule |
| Discord module | type check against discord.py source | clean; never connected to Discord |
| Installers | dry run and temporary folder | passed; never run as root on Debian or Raspberry Pi OS |

"Simulated" means the shipped `.gsc` files ran in `tools/gscvm`, an interpreter
written for this project, with small stand-ins for the stock scripts and for Bot Warfare.
It finds logic and script errors. It says nothing about physics, networking, AI
quality, HUD appearance or whether the console accepts the scripts.

## Acceptance matrix

| ID | Status | Evidence so far | Still needed |
|---|---|---|---|
| A01 host loads mod | NOT RUN | build, lint, manifest | test 1 |
| A02 stock Series X on System Link | NOT RUN | none | tests 2, 3 |
| A03 Xbox Live joining | **BLOCKED** | no authorised route found; mod refuses online matches | an authorised, supported route from the platform holder |
| A03 on Xbox 360 / Xbox One | **BLOCKED** | as above | as above, plus the devices |
| A04 in-game title and role | NOT RUN | simulated | test 3 |
| A04 native team names | NOT RUN | dvars sent; used by another console mod | test 3 |
| A04 native mode label | expected FAIL | no way found; will say Team Deathmatch | test 3 to confirm |
| A05 Old School, points, 15-minute timer | NOT RUN | 900 s expiry simulated | test 4 |
| A06 rules | NOT RUN | simulated, 26 damage and 13 result cases | test 4 |
| A07 idle, solo bot, no bots with 2+ | NOT RUN | simulated with a stand-in bot | tests 4, 5 |
| A08 bot hunts well | NOT RUN | waypoint files exist for all 16 maps | test 5 |
| A09 joins and leaves | NOT RUN | simulated, including random play | test 6 |
| A10 voting | NOT RUN live | simulated end to end | test 7 |
| A11 status and restart | NOT RUN live | simulated; bad token, expiry and duplicates tested | test 7 |
| A12 outages | NOT RUN live | simulated outage and restart | test 8 |
| A13 crash recovery | NOT RUN | watchdog limits tested; the lobby needs a person | test 9 |
| A14 72-hour run | NOT RUN | none; simulation does not count | test 10 |
| A15 no lasting changes, least privilege | PARTIAL | code and config read: no memory access, no rank writes, only outbound from home, secrets outside the repository | test 11 |
| A16 clean checkout | PASS offline | suite, demo and build from a fresh clone | real installs on Debian 12 and Raspberry Pi OS |

## Console test plan

Do these in order; stop at the first failure and keep the log. Record console
model, date and what you saw. Keep every console signed out of Xbox Live.

1. **Load.** Follow `deployment.md` section 2. Select Myers4, start System Link,
   Team Deathmatch, Crash. Expect "Myers4" and "Waiting for players", and
   `io/status0.txt` appearing in the mod folder. If it says online blocked, note the
   lobby type used. Then unload the mod and confirm the normal game starts.
2. **Stock join, without the mod.** Host with CoD Xe and its fastfiles only. Join
   from the Series X. This shows whether the host set-up alone keeps stock clients out.
3. **Stock join, with the mod.** Join from the Series X. Photograph the lobby, loading
   screen, HUD and scoreboard. Let the map change: **does the client stay
   connected?** Rejoin and photograph again.
4. **Rules, two people.** During grace, neither can hurt the other. Pick up a gun: it must be
   empty. Hunter knifes: kill. Human knifes: only works as last Human. No respawn.
   Let one round run the full 15 minutes with a stopwatch. Next round, the other person hunts.
5. **Solo.** One player: exactly one bot, frozen 30 seconds, then hunting with the knife only.
   Play Crash, Overgrown and Shipment, then load each other map once. Remove any map
   where the bot gets stuck from `maps=` in `config/myers4.cfg`.
6. **Coming and going.** Join mid-round; hunter leaves; Human leaves; everybody leaves;
   a second person joins a solo round (the bot must go after that round).
7. **Discord.** Vote, change the vote, check the winner loads. Tie. No votes. `/restart` as
   admin and as a non-admin.
8. **Outages.** Unplug the Pi for a whole round; stop the controller for a whole round. The
   game must carry on and `/status` must say stale or offline, then recover.
9. **Recovery.** Quit the game: agent should report `title_not_running`. Only then try
   `MYERS4_RELAUNCH_ENABLED=true`. Cold boot and note which buttons are needed.
10. **72 hours.** Record start and end time, `systemctl status` memory for both
    services at start, middle and end, size of `io/` and the database, and any restart.
11. **No residue.** On the Series X, before and after: rank, XP, unlocks, options. Then play a
    normal match and check that team names are normal.
