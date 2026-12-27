# Hardware map transition candidate

Private match on Xbox 360 TU4: user observed the next map loading screen, then a return to the original multiplayer menu after winning on Backlot and other maps. Exact hardware root cause is not established.

The PR6 direct-map candidate still disconnected the guest and returned the host to Multiplayer on the physical console. The owner subsequently confirmed that `map_rotation=restart` works with the guest connected. This isolates the failure to the full-map transition path, but does not identify the precise engine failure.

The first PR7 candidate used the native console `map_rotate` command. The owner observed a longer delay and the same map; consecutive status files confirmed `map_change_failed` followed by a new round on Backlot under the same boot identity. The 20-second fallback worked, but the cross-map handoff did not.

The second candidate instead calls the GSC builtin `map(next, true)` for eligible private matches, without modifying stock rotation dvars or using the raw console map command. The CoD4x PC script reference lists a native map builtin; the two-argument signature and private-session persistence on Xbox TU4 are **not yet verified**. The script VM models dispatch only. Same-map restart remains the timeout fallback if the thread survives. The old pending-dvar cleanup is kept for upgrades from the first candidate.

The default `map_rotation=rotate` tests this alternative in private matches; offline routes retain the prior raw map command unless explicitly configured `map_rotation=engine`. `map_rotation=restart` remains the hardware-confirmed workaround. No online/private/ranked flags are written.

Back up the previous mod folder and config. Install the exact candidate package into the existing game folder, keeping matching CoD Xe r351 and its fastfiles. Set `map_rotation=rotate`, select Myers4 and start Backlot in a private TDM match with the same guest. Finish a round, record the outcome, actual next-map loading, and next round with the same guest and mod, or the menu/error. Repeat at least three cross-map transitions, using the named visual checkpoints. If the command fails or loads the same map, set `map_rotation=restart` again. A same-map restart does not establish successful map rotation. Capture both host and guest frames and `io/status0.txt`, `io/status1.txt` before reselecting the mod if it fails.


## Non-lethal firearms candidate

This candidate also preserves stock/Old School weapons, ammo and pickups for human-controlled roles (including a human hunter). The AI hunter stays knife-only. Opposing positive weapon impacts in HUNT/LAST_HUMAN refresh a 750 ms slowdown at 70% of the player's normal spawn movement scale without calling the stock health-damage callback. Early survivor melee also slows, but only the final survivor's melee may kill the hunter; grenade impact is not melee. The hunter cannot be killed by gunfire, explosives or environmental damage. Existing survivor environmental deaths remain possible. Grace remains immune and frozen for the hunter.

Use the new named visual regression to capture both roles firing, pickups, impact and recovery, early melee, the final melee and the outcome. The interpreter proves script policy, not physical-engine movement, native impact/hit-marker presentation or stock client behavior. Keep the standard stock player model: the CoD Xenon homepage's custom Mike Myers model is a preview, not a verified asset present in this package. Do not enable an unverified external model on a stock-client lobby.
