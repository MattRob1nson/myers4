# Hardware map transition candidate

Private match on Xbox 360 TU4: user observed the next map loading screen, then a return to the original multiplayer menu after winning on Backlot and other maps. Exact hardware root cause is not established.

The original round code left game state in postgame prior to the full map command, unlike its same-map restart path. This candidate restores playing state before either handoff. It does not force session flags or reselect the mod. Default map_rotation=rotate retains map rotation. Optional map_rotation=restart in _codxe/mods/myers4/config/myers4.cfg restarts the current map after every round rather than issuing a cross-map command; it rejects next-map votes. This is a workaround to test, not a verified hardware fix.

Back up the previous mod folder and config. Install the exact candidate package into the existing game folder, keeping matching CoD Xe r351 and its fastfiles. Select Myers4, start Backlot in a private TDM match, finish a round, and record the outcome, next map loading and next round (or menu/error). Repeat at least three transitions. If rotation still fails, set map_rotation=restart, reload the mod, repeat the same test and report whether players and mod remain active. Do not treat a successful same-map restart as proof of automatic map rotation.
