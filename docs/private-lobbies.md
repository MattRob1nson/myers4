# Experimental private lobby support

The existing System Link deployment is unchanged. The mod can now recognise a
private unranked session, but only when you explicitly enable it. This is not a
networking implementation: it does not create a lobby, sign in, send invitations,
change connectivity, or establish Xbox Live compatibility with modified hardware.

## Eligibility

The console's existing engine session state is read at each map load:

| Session | Opt-in | Myers4 |
|---|---|---|
| Offline/System Link, not ranked | either | Starts |
| Online, unranked, private flag exactly 1 | off/missing | Blocked |
| Online, unranked, private flag exactly 1 | on | Starts |
| Online, public/ranked or unknown ranked state | either | Blocked |

If blocked, status stays `health=paused`, `detail=online_blocked`. No Myers4
round, client branding, bot or command loop starts. The code does not alter
the session flags or Xbox account data.

## Prerequisite and opt-in

First, in an environment explicitly supported and authorised for this use,
verify that a normal private match with Myers4 unloaded accepts a stock
client and allows them to spawn and play. If it fails, stop: changing
Myers4's match gate cannot fix an underlying connectivity or platform issue.
No authorised official Xbox Live route for the target RGH host has been
established. Keep the standard System Link setup and its network protections.

Only once that prerequisite is satisfied, enable
`allow_private_lobbies=1` in the installed mod's `config/myers4.cfg`.
It takes effect at the next map load; an absent or invalid value means off.

## Validation in the supported test environment

1. Load Myers4 and start a private Team Deathmatch on Crash. Check
   `health=ok` and `phase=IDLE` in the mod status.
2. Join from a consenting test client; confirm the host spectates, the solo
   hunter bot appears, and the first round works.
3. Join a second client and check that the bot is removed on the next round.
4. Vote for a different map; verify both clients remain connected, the new
   map loads, and the next round starts. A map command may end or replace
   a private session; this has not been verified on hardware.
5. In an offline simulator, verify public/ranked and unknown sessions remain
   blocked regardless of opt-in. Do not test modified public matchmaking.
6. Compare the clients' XP, rank and settings before and after the supported
   private-session test; unload the mod and restart the title before playing
   ordinary matches. Reset the opt-in to 0 to return to System Link-only use.

The automated tests exercise the game's existing script interpreter and stubs,
not an Xbox or real Xbox Live session. Acceptance gate A03 remains blocked.
