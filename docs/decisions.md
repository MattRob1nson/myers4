# Decisions

| # | Decision | Why |
|---|---|---|
| 1 | CoD Xe `r351` with Bot Warfare `v2.5.0-xenon` | newest tagged pair that share one folder layout |
| 2 | Bot Warfare is fetched by the build script, not stored | the repository has no licence file |
| 3 | Only `_callbacksetup.gsc` replaces a stock script | smallest footprint; removing the folder restores the game |
| 4 | Internal gametype stays `war` | an unmodified client must recognise it |
| 5 | Myers4 runs its own round clock and ending | the stock ending leaves the match and touches win/loss stats |
| 6 | Host control is by text files, not memory writes or a plugin | both ends are existing features; no addresses, SDK or arbitrary commands |
| 7 | Offline by default; explicit opt-in for engine-confirmed unranked private matches | game logic can be tested separately from joining; no public/ranked support or network restrictions bypass |
| 8 | A hunter who dies other than by the last Human's knife voids the round | the brief gives Humans a win only for a knife or time. Falls and map hazards do not hurt the hunter, so this is rare |
| 9 | Humans can die from falls and map hazards after grace | keeps Old School falling meaningful; counts as an elimination, not a hunter offence |
| 10 | Player-controlled roles retain stock weapon ammo and pickups; opposing non-lethal combat hits refresh a 750 ms, 30% slowdown without health damage | AI remains knife-only; legal melee and existing survivor environmental damage rules are unchanged; no native damage callback for protected hits |
| 11 | Solo is always human survivor against a bot hunter | no upstream survivor AI. `solo_role=hunter` is refused with a log line |
| 12 | An aborted round replays the same map; its poll is cancelled | avoids changing map for a disconnect |
| 13 | The host's fallback map is the next in pool order not played recently | deterministic and works with no network |
| 14 | Tie or no votes: least recently played, then pool order. Fallback Crash | as specified |
| 15 | Controller HTTP uses the Python standard library | one small route; testable offline; the agent then needs no packages at all |
| 16 | Native systemd on both machines | fewest parts; no container needed for one process |
| 17 | Automatic relaunch is off by default | the console command is unverified, and a relaunched game still needs a person to open the lobby |
| 18 | `/stats` and `/leaderboard` left out | no player identity could be verified without account data |
| 19 | Players are identified to the controller by display name only | no Xbox account ids or addresses leave the console |
| 20 | The real scripts are tested in a small GSC interpreter | stronger than testing a separate model, but still not a console |
| 21 | Authored code is MIT | permissive; change it before publishing if you prefer |

