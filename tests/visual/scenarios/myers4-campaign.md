# Myers4 in-engine scenario campaign (draft)

Real native Xenia Canary 9f27f98, CoD Xe r351, official pinned IW3 fastfiles, private prepared TU4 fixture, exact candidate commit, offline Myers4 profile. Each checkpoint uses an original F12 guest PNG and records inputs, assertions, SHA-256 and OCR where appropriate. The campaign fails closed; a skipped or unimplemented checkpoint does not count as gameplay coverage.

| ID | Scenario | Required independent evidence |
|---|---|---|
| 03 | Mods list | Myers4 entry shown |
| 04 | Select mod | Active Myers4 indication |
| 05 | Local System Link lobby | Local lobby visible, no LIVE activation |
| 06 | Backlot TDM host idle | HUD + two complete IDLE telemetry records, no bot, host spectator |
| 07 | Solo survivor joins | HUD + role, exactly one bot hunter |
| 08 | Grace/protected hunter | HUD countdown, unchanged health, bot stationary |
| 09 | Chase/knife/mantle | Actual bot movement, obstacles, melee and no firing |
| 10 | Myers wins | HUD + round_end reason and no respawn |
| 11 | Survivor wins via melee | HUD + exactly one round_end |
| 12 | Time expires | HUD + bounded timer outcome |
| 13 | Two eligible humans | Distinct roles, no bot; role rotation |
| 14 | Three humans | Survivor melee restrictions, last survivor exception |
| 15 | Mid-round join | Spectator first, eligible on next round |
| 16 | Leave/rejoin | Hunter departure restart; solo bot; empty IDLE |
| 17 | Map rotation | Actual map_loaded events and frames for fixed map sequence |
| 18 | Controller command | Real restart/set-next-map ack and resulting map/HUD |
| 19 | Old School and pickups | Movement, sprint, human-controlled ammunition and pickups, knife-only AI, HUD/telemetry |
| 20 | Recovery | Fresh boot and host_ready; no stale status used |

Stock console interoperability, private Xbox LIVE sessions, real network outages and 72-hour physical-host soak remain hardware acceptance tests. Local emulator multiplayer is not assumed supported; if it is unavailable, document the blocker instead of injecting players or simulating success. Scope is extended on this draft PR as actual guest evidence is collected.


## Parallel local-player route

The System Link and split-screen jobs are distinct standard hosted-runner matrix jobs, with separate exact-candidate artifacts. The split-screen job uses a second real Linux virtual controller dynamically added to the emulator and checks the actual local join prompt before sending A from slot 1. The four pre-signed offline profiles do not by themselves prove any connected game players. No split-screen or local System Link result proves Xbox LIVE compatibility. Both jobs remain fail-closed until their real gameplay checkpoints are implemented and pass.

The test fixture uses 60-second rounds, 8-second grace, one-second status sampling, and the fixed Backlot/Crash map pool. The production package is verified before these explicit configuration-only overrides, and the actual fixture config and its manifest checksums are archived. No player, phase, health or match state is injected. The merged lobby-preset and combat manifests are also required. The offline campaign checks the corresponding map rotation; the private-match-specific transition manifest and physical stock-client checkpoints remain separate hardware verification.
