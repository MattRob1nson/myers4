# Myers4

A private "Mike Myers" game mode for Call of Duty 4 (Xbox 360, TU4) on an RGH
console you own: one knife-only hunter, everyone else survives. With one player,
a bot hunts. A Discord bot shows the round and lets players vote for the next map.

## Status

| | |
|---|---|
| Offline tests (simulated game, mock console) | run with `make check` |
| Run on a console, a Raspberry Pi or against Discord | **no** |
| Private lobby game logic | Experimental, disabled by default; see below |
| Joining over official Xbox Live | **blocked**: no authorised route is known |
| Production ready | **no** |

The default remains System Link/offline. An experimental opt-in,
`allow_private_lobbies=1` in `config/myers4.cfg`, allows the mod to start
only when the game itself identifies the online session as private and unranked.
Public/ranked matches remain blocked. This is game-script support, not a way to
connect a modified console to Xbox Live. Do not use it to bypass platform restrictions.
See [private lobby validation](docs/private-lobbies.md).

## Parts

    console: game mod  <-- files over XBDM, home network -->  Raspberry Pi agent
    Raspberry Pi agent  -- outgoing HTTPS -->  controller (Discord bot, SQLite)

## Quick start (no console needed)

Python 3.11 or newer and pytest. Linux.

    make check   # tests; also lints if ruff is installed
    make demo    # controller and agent against a mock console, about 20 seconds

`make check` should end with the number of tests passed and no failures.
`make demo` should print changing status lines and end with `demo passed`.

`make mod` builds the console mod. It needs git and internet, because Bot
Warfare has no licence file and is fetched by you for private use.

## Install

1. [Deployment](docs/deployment.md): get ready, console, then server and Pi.
1. [Test plan](docs/test-plan.md): do it stage by stage.
1. [Rollback and recovery](docs/rollback.md): also token rotation and backups.

Health check on an installed machine: `sudo bash deploy/health.sh`.

## Layout

| Folder | Contents |
|---|---|
| `mod/` | game scripts, settings and build script |
| `agent/` | Raspberry Pi agent (standard library only) |
| `service/` | controller |
| `shared/` | map list and test fixtures |
| `deploy/` | installers, systemd units, example settings |
| `tools/` | demo and the small script interpreter used by tests |
| `tests/` | offline tests |

## More

* [Protocol](docs/protocol.md)
* [Console research: what is read in source and what is unknown](docs/xbox-tu4-research.md)
* [Test plan: what to do and what to report](docs/test-plan.md)
* [Validation: results so far](docs/validation.md)
* [Decisions](docs/decisions.md)
* [Third-party components](THIRD_PARTY.md)
* [Licence](LICENSE)
