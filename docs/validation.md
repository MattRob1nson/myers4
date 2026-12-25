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
| Test suite | unit, integration, simulated | 284 passed, on Python 3.11 and 3.13 |
| Lint (`ruff`), types (`mypy --strict` on agent, service, tools) | static | clean |
| `make demo`: real controller and agent processes, mock console | mock | passed |
| `make mod`: fetched Bot Warfare at the pinned commit, built, linted | build | 0 errors; 2 warnings, both in Bot Warfare |
| Two builds compared | build | identical zip |
| Real game scripts, agent and controller together | simulated | passed (`tests/test_end_to_end.py`) |
| Random play, 3 seeds of 3 simulated hours, 941 rounds | simulated | no script error, no broken rule |
| Discord module | type check against discord.py source | clean; never connected to Discord |
| Own-certificate HTTPS between real controller and agent | mock console | passed on 3.11 and 3.13 |
| Installers | dry run and temporary folder | passed; never run as root on Debian or Raspberry Pi OS |

"Simulated" means the shipped `.gsc` files ran in `tools/gscvm`, an interpreter
written for this project, with small stand-ins for the stock scripts and for Bot Warfare.
It finds logic and script errors. It says nothing about physics, networking, AI
quality, HUD appearance or whether the console accepts the scripts.

## Acceptance matrix

| ID | Status | Evidence so far | Still needed |
|---|---|---|---|
| A01 host loads mod | NOT RUN | build, lint, manifest | stage A |
| A02 stock Series X on System Link | NOT RUN | none | stages B, C |
| A03 Xbox Live joining | **BLOCKED** | no authorised route found; experimental private-match logic is not a connection solution | an authorised, supported route from the platform holder |
| A03 on Xbox 360 / Xbox One | **BLOCKED** | as above | as above, plus the devices |
| A04 in-game title and role | NOT RUN | simulated | stage C |
| A04 native team names | NOT RUN | dvars sent; used by another console mod | stage C |
| A04 native mode label | expected FAIL | no way found; will say Team Deathmatch | stage C to confirm |
| A05 Old School, points, 15-minute timer | NOT RUN | 900 s expiry simulated | stages D, E |
| A06 rules | NOT RUN | simulated, 26 damage and 13 result cases | stages D, E |
| A07 idle, solo bot, no bots with 2+ | NOT RUN | simulated with a stand-in bot | stages D, E |
| A08 bot hunts well | NOT RUN | waypoint files exist for all 16 maps | stage D |
| A09 joins and leaves | NOT RUN | simulated, including random play | stages D, E |
| A10 voting | NOT RUN live | simulated end to end | stage G |
| A11 status and restart | NOT RUN live | simulated; bad token, expiry and duplicates tested | stage G |
| A12 outages | NOT RUN live | simulated outage and restart | stage H |
| A13 crash recovery | NOT RUN | watchdog limits tested; the lobby needs a person | stage I |
| A14 72-hour run | NOT RUN | none; simulation does not count | stage K |
| A15 no lasting changes, least privilege | PARTIAL | code and config read: no memory access, no rank writes, only outbound from home, secrets outside the repository | stage J |
| A16 clean checkout | PASS offline | suite, demo and build from a fresh clone | real installs on Debian 12 and Raspberry Pi OS |

## Doing the remaining tests

Follow the [test plan](test-plan.md). Its stages map to the gates above.

## Experimental private-lobby branch

The private-match gate and game logic were checked in the existing simulator:
29 host-script tests passed, including rejected public/ranked/unknown cases,
private solo play and private multiplayer map voting. The complete suite had
293 passes and one failure in the unchanged `test_units_verify`: this sandbox's
`systemd-analyze` reported `Failed to setup working directory: No such file or directory`.
GSC lint reported zero errors and zero warnings. No hardware, real private lobby,
stock-client connections, upstream packaging build or live Xbox Live session was
validated for this change. A03 remains blocked.
