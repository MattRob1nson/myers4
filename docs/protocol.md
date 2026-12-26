# Myers4 protocol, version 1

Two hops, both initiated by the Raspberry Pi agent:

```
RGH game mod  <-- files over XBDM, private LAN -->  Pi agent  -- HTTPS POST, outbound only -->  controller (Discord + SQLite)
```

The game mod is authoritative for match state. The agent relays. The controller
votes, displays and audits. Neither hop offers memory access, RPC, a shell, a
file manager or arbitrary console commands.

## 1. Identifiers

| Field | Form | Made by | Lifetime |
|---|---|---|---|
| `host_id` | `[a-z0-9-]{1,32}` | operator config | permanent |
| `boot_id` | `b` + 1-9 digits | mod, first script load after game launch | until the game process exits (kept in a non-archived dvar) |
| `match_id` | `<boot_id>-<n>` | mod, at round start | one round |
| `event_id` | `<boot_id>-e<n>` | agent, from the mod's event number | permanent |
| `command_id` | `[A-Za-z0-9_-]{1,40}` | controller | permanent |
| `sequence` | integer | mod, increases with every status write, across map changes | one boot |

`match_id` is `null` (JSON) or `-` (file) while `IDLE` before the first round.
Timestamps are ISO 8601 UTC with a trailing `Z`. The console clock is never
trusted: the agent stamps `observed_at`.

Phases: `IDLE`, `GRACE`, `HUNT`, `LAST_HUMAN`, `ENDING`.
Roles: `hunter`, `human`, `eliminated`, `spectator`.
Health: `ok`, `degraded`, `paused`.
Outcomes: `humans_win`, `hunter_win`, `draw`, `aborted`.
Maps: only the ids in `shared/maps.json`.

## 2. Hop one: mod <-> agent (files)

All files are ASCII text, LF line ends, under
`<mod folder>/io/`. The mod uses CoD Xe's `fs_*` script functions, which resolve
inside the active mod folder. The agent uses XBDM `getfile` / `sendfile`, and
is hardcoded to exactly these three names.

### 2.1 `io/status0.txt`, `io/status1.txt` (mod writes, agent reads)

The mod writes the two files alternately (sequence modulo 2) every 2 seconds
and at once after an event. The agent reads both and uses the valid one with
the higher `seq`; if the `boot` values differ it uses the file that changed
since the last poll. A file is valid only if the first line is `M4STATUS=1`
and the last non-empty line is `end=<seq>` with the same number as `seq=`. A
torn, missing or locked file is simply ignored for that poll.

```
M4STATUS=1
boot=b48213377
seq=1042
match=b48213377-7
phase=HUNT
map=mp_crash
mode=myers4
left=612
humans=3
bots=0
next=-
health=ok
detail=-
p=hunter|1|0|Player One
p=human|1|0|Second|Player
p=eliminated|0|0|Third
ev=31|player_join|b48213377-7|Third
ev=32|round_start|b48213377-7|mp_crash,3,0
ack=c_19|accepted|-|b48213377-7
end=1042
```

* `left`: whole seconds remaining, `0` when no round is running.
* `humans`: eligible human players (never the host, never bots), whatever their role.
* `p=role|alive|is_bot|name`: split on the first three `|` only. The host is never listed.
* `ev=number|type|match|payload`: split on the first three `|` only. The mod
  repeats its last 8 events in every file; the agent de-duplicates by event id.
* `ack=id|state|reason|match`: the last 4 command results, repeated.
* `-` stands for an empty value. Unknown keys are ignored.
* `detail` is a short code: `bot_unavailable`, `online_blocked`, `map_change_failed`, `-`.

`player_join` is sent again for everyone present after each map change.

Event payloads: `host_ready` `-`; `player_join` / `player_leave` name;
`round_start` `map,humans,bots`; `round_end` `outcome,reason,duration_seconds`;
`map_loaded` map; `error` code.

`round_end` reasons: `humans_eliminated`, `hunter_knifed`, `time_expired`,
`both_eliminated`, `hunter_left`, `hunter_lost`, `no_humans`, `admin_restart`,
`bot_failed`. The last five are always `aborted`.

### 2.2 `io/cmd.txt` (agent writes, mod reads)

```
M4CMD=1
id=c_19
boot=b48213377
match=b48213377-7
type=set_next_map
map=mp_strike
end=c_19
```

The mod polls once a second. It ignores a file whose first line or `end=` line
does not match, and an id it has already answered (last 8 ids are remembered
across map changes). Types: `set_next_map`, `restart_round`, and `none` (what
the agent writes to clear the slot; `id=none`, `end=none`). There is one slot:
the agent sends the next command only after the previous one is answered or
expired.

Mod decisions:

| Check | Result |
|---|---|
| `boot` differs | `rejected`, `stale_boot` |
| `match` is not the current or just-ended match | `rejected`, `stale_match` |
| map not in the mod's own pool | `rejected`, `bad_map` |
| type unknown | `rejected`, `bad_type` |
| `set_next_map` after the map change has begun | `rejected`, `too_late` |
| `set_next_map` when `map_rotation=restart` | `rejected`, `rotation_disabled` |
| `set_next_map` otherwise | `accepted` now; `applied` when that map has loaded; `rejected`, `map_change_failed` if a different map loaded |
| a second `set_next_map` for the same match | the first is `rejected`, `superseded` |
| the round is aborted after a map was accepted | `rejected`, `map_change_failed` |
| `restart_round` in `GRACE`, `HUNT`, `LAST_HUMAN` | `applied`; round ends `aborted`, `admin_restart` |
| `restart_round` in another phase | `rejected`, `not_running` |

## 3. Hop two: agent -> controller (HTTPS)

`POST /v1/agent/sync`, `Content-Type: application/json`,
`Authorization: Bearer <token>`. One request at a time per host. Default
interval 3 s (2-5 s). Request body limit 64 KiB. HTTP status codes: `200`,
`400` malformed or schema violation, `401` bad or missing token, `403` token
belongs to another `host_id`, `404`/`405` wrong path or method, `411` no
`Content-Length`, `413` too large, `429` too fast (with `Retry-After`), `500`.
Error bodies are `{"error": "<code>"}` and never echo input.

Request:

```json
{
  "schema_version": 1,
  "host_id": "home-rgh",
  "agent_version": "1.0.0",
  "sent_at": "2026-12-25T10:18:00Z",
  "link": {"state": "ok", "detail": ""},
  "snapshot": {
    "schema_version": 1, "host_id": "home-rgh", "boot_id": "b48213377", "sequence": 1042,
    "observed_at": "2026-12-25T10:17:59Z", "match_id": "b48213377-7", "phase": "HUNT",
    "map_id": "mp_crash", "mode": "myers4", "seconds_remaining": 612,
    "human_count": 3, "bot_count": 0, "next_map": null,
    "player_roles": [{"name": "Player One", "role": "hunter", "alive": true, "is_bot": false}],
    "health": "ok", "health_detail": ""
  },
  "events": [
    {"event_id": "b48213377-e32", "boot_id": "b48213377", "sequence": 32, "match_id": "b48213377-7",
     "type": "round_start", "payload": {"map_id": "mp_crash", "human_count": 3, "bot_count": 0},
     "observed_at": "2026-12-25T10:12:00Z"}
  ],
  "acks": [
    {"command_id": "c_19", "state": "accepted", "reason": "", "applied_match_id": "b48213377-7",
     "timestamp": "2026-12-25T10:17:59Z"}
  ]
}
```

* `link.state`: `ok`, `host_offline` (no XBDM connection), `title_not_running`
  (console up, CoD4 not the running title), `game_stalled` (CoD4 running, sequence frozen),
  `mod_missing` (CoD4 running, no valid status file ever seen this boot).
* `snapshot` is `null` unless a status file with a *new* sequence was read since
  the last successful sync. A stale snapshot is never resent as if fresh.
* At most 50 events and 20 acks per request, oldest first.
* Event payload objects: `player_join`/`player_leave` `{"name"}`; `round_start`
  `{"map_id","human_count","bot_count"}`; `round_end` `{"outcome","reason","duration_seconds"}`;
  `map_loaded` `{"map_id"}`; `error` `{"code"}`; `host_ready` `{}`. The agent also creates
  `error` events of its own (`game_stalled`, `relaunch_attempt`, `relaunch_gave_up`) with
  `boot_id` `"agent"`, `match_id` `null` and event id `agent-<random hex>-e<n>`.

Response:

```json
{
  "schema_version": 1,
  "server_time": "2026-12-25T10:18:00Z",
  "accepted_event_ids": ["b48213377-e32"],
  "accepted_acks": [{"command_id": "c_19", "state": "accepted"}],
  "commands": [
    {"command_id": "c_20", "host_id": "home-rgh", "boot_id": "b48213377", "match_id": "b48213377-7",
     "type": "set_next_map", "arguments": {"map_id": "mp_strike"},
     "expires_at": "2026-12-25T10:29:00Z"}
  ]
}
```

The agent keeps an event or ack queued until it is listed as accepted
(duplicates are accepted and ignored). After a `400` it sends items one at a time and drops
the one that is refused. The controller returns a command on
every sync until it has a terminal state (`applied`, `rejected`) or expires.
Once `accepted`, a command is no longer resent.

### 3.1 Commands

| Type | Arguments | Handled by |
|---|---|---|
| `set_next_map` | `map_id` | mod |
| `restart_round` (admin) | none | mod |
| `get_status` | none | agent: syncs at once, then `applied` |
| `relaunch_game` | none | agent watchdog; `rejected`, `relaunch_disabled` unless enabled |

`match_id` and `boot_id` are `null` for the last two. The agent checks, in
order: known type, own `host_id`, allowlisted map, not expired, not already
answered (persisted, bounded to 200 ids). It re-sends the stored ack for a
repeated id and never re-executes it. An expired command is `rejected`,
`expired`. The agent's own reject reasons are `bad_type`, `wrong_host`, `bad_map`, `bad_command`,
`launch_failed`, `relaunch_disabled`, `relaunch_limit`, `relaunch_backoff` and `host_offline`. A command waiting in the file slot when it expires is cleared from
the slot and `rejected`, `expired`.

### 3.2 Freshness

The controller treats a host as **live** only if `link.state` is `ok` and a
snapshot with a new `(boot_id, sequence)` was received within 15 s. Otherwise
it is `stale`, or `offline` when `link.state` says so or nothing has arrived for 60 s. A
snapshot with the same boot and a lower or equal sequence is ignored.
