# Hardware map transition candidate

Private match on Xbox 360 TU4: user observed the next map loading screen, then a return to the original multiplayer menu after winning on Backlot and other maps. Exact hardware root cause is not established.

The original round code left game state in postgame prior to the full map command, unlike its same-map restart path. This candidate restores playing state before either handoff. It does not force session flags or reselect the mod. Default map_rotation=rotate retains map rotation. Optional map_rotation=restart in _codxe/mods/myers4/config/myers4.cfg restarts the current map after every round rather than issuing a cross-map command; it rejects next-map votes. This is a workaround to test, not a verified hardware fix.

Back up the previous mod folder and config. Install the exact candidate package into the existing game folder, keeping matching CoD Xe r351 and its fastfiles. Select Myers4, start Backlot in a private TDM match, finish a round, and record the outcome, next map loading and next round (or menu/error). Repeat at least three transitions. If rotation still fails, set map_rotation=restart, reload the mod, repeat the same test and report whether players and mod remain active. Do not treat a successful same-map restart as proof of automatic map rotation.


## Non-lethal firearms candidate

This candidate also preserves stock/Old School weapons, ammo and pickups for human-controlled roles (including a human hunter). The AI hunter stays knife-only. Opposing positive weapon impacts in HUNT/LAST_HUMAN refresh a 750 ms slowdown at 70% of the player's normal spawn movement scale without calling the stock health-damage callback. Early survivor melee also slows, but only the final survivor's melee may kill the hunter; grenade impact is not melee. The hunter cannot be killed by gunfire, explosives or environmental damage. Existing survivor environmental deaths remain possible. Grace remains immune and frozen for the hunter.

Use the new named visual regression to capture both roles firing, pickups, impact and recovery, early melee, the final melee and the outcome. The interpreter proves script policy, not physical-engine movement, native impact/hit-marker presentation or stock client behavior. Keep the standard stock player model: the CoD Xenon homepage's custom Mike Myers model is a preview, not a verified asset present in this package. Do not enable an unverified external model on a stock-client lobby.
