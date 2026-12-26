# Hardware map transition candidate

Private match on Xbox 360 TU4: user observed the next map loading screen, then a return to the original multiplayer menu after winning on Backlot and other maps. Exact hardware root cause is not established.

The PR6 direct-map candidate still disconnected the guest and returned the host to Multiplayer on the physical console. The owner subsequently confirmed that `map_rotation=restart` works with the guest connected. This isolates the failure to the full-map transition path, but does not identify the precise engine failure.

This separate candidate uses the native `map_rotate` command with a single validated next map in `sv_mapRotation` and `sv_mapRotationCurrent` for eligible private matches, restores those values on the next level or if the handoff times out, and uses the already supported same-map restart on timeout. It avoids issuing the raw `map <map>` command in private matches. This command is documented for CoD4 PC servers, **not verified for Xbox 360 private sessions**. The script VM models the dispatch only; it does not replicate network/session persistence. If the command destroys the session, the in-level timeout cannot recover the disconnected guest.

The default `map_rotation=rotate` tests this alternative in private matches; offline routes still use the prior raw map command unless explicitly configured `map_rotation=engine`. `map_rotation=restart` remains the hardware-confirmed workaround. No online/private/ranked flags are written.

Back up the previous mod folder and config. Install the exact candidate package into the existing game folder, keeping matching CoD Xe r351 and its fastfiles. Set `map_rotation=rotate`, select Myers4 and start Backlot in a private TDM match with the same guest. Finish a round, record the outcome, actual next-map loading, and next round with the same guest and mod, or the menu/error. Repeat at least three cross-map transitions, using the named visual checkpoints. If the command fails or loads the same map, set `map_rotation=restart` again. A same-map restart does not establish successful map rotation. Capture both host and guest frames and `io/status0.txt`, `io/status1.txt` before reselecting the mod if it fails.


## Non-lethal firearms candidate

This candidate also preserves stock/Old School weapons, ammo and pickups for human-controlled roles (including a human hunter). The AI hunter stays knife-only. Opposing positive weapon impacts in HUNT/LAST_HUMAN refresh a 750 ms slowdown at 70% of the player's normal spawn movement scale without calling the stock health-damage callback. Early survivor melee also slows, but only the final survivor's melee may kill the hunter; grenade impact is not melee. The hunter cannot be killed by gunfire, explosives or environmental damage. Existing survivor environmental deaths remain possible. Grace remains immune and frozen for the hunter.

Use the new named visual regression to capture both roles firing, pickups, impact and recovery, early melee, the final melee and the outcome. The interpreter proves script policy, not physical-engine movement, native impact/hit-marker presentation or stock client behavior. Keep the standard stock player model: the CoD Xenon homepage's custom Mike Myers model is a preview, not a verified asset present in this package. Do not enable an unverified external model on a stock-client lobby.
