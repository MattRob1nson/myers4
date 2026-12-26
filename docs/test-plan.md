# Test plan

Work through the stages in order. **If a stage fails, stop there, collect a
[report](#reporting-a-problem) and send it.** Later stages depend on earlier ones.
Tick each line pass, fail or not run, and note console models and the date.

| Stage | Needs | Time |
|---|---|---|
| A. The mod loads | RGH only | 20 min |
| B. A stock console can join | + 1 stock console | 15 min |
| C. Joining with the mod, labels, map change | + 1 stock console | 20 min |
| D. Alone against the bot | + 1 stock console | 1-2 h |
| E. Two players | + 2 stock consoles, 2 people | 1 h |
| F. Controller and Pi | server, Pi | 1 h |
| G. Discord | F working | 30 min |
| H. Outages | F working | 40 min |
| I. Recovery | F working | 20 min |
| J. Nothing left behind | stock console | 20 min |
| K. 72 hours | everything | 3 days |

Before stage A, finish section 2 of [deployment](deployment.md#2-console). For stages A
to C set `round_seconds=180` in `config/myers4.cfg`; from stage D use `900` unless a
line says otherwise. A change takes effect at the next map load.

## A. The mod loads

Before you start, on the stock console, photograph its CoD4 rank, XP and options for stage J.

1. Start the unchanged original game. Pass: it works as always.
2. Start the game copy, choose Mods, Myers4. Pass: the mod is named on screen, no error.
3. Open System Link without changing the rules. Verify and photograph the lobby and Game Setup
   showing Team Deathmatch, Old School, minuscule health and the shipped rules before choosing Crash and starting.
   Start with a different gametype and Old School disabled before activating the mod to prove
   the preset really applies, and verify it again after opening the lobby. Do the same for an
   authorised private lobby; System Link cannot establish the Xbox Live UI result.
   Pass: `Myers4` and `Waiting for players`
   are shown and the host stays a spectator.
4. Wait two minutes. Pass: nothing changes, no bot appears.
5. With a file browser or FTP open `_codxe\mods\myers4\io\status0.txt`. Pass: it starts with
   `M4STATUS=1` and has `phase=IDLE`, `humans=0`, `health=ok`.
   If it says `detail=online_blocked`, the session failed the offline/private
   eligibility check. For this System Link stage, report it.
   For a separately authorised private-session environment, follow
   [private lobby validation](private-lobbies.md).

## B. A stock console can join, without Myers4

This separates problems of the host set-up from problems of the mod.

1. On the host, return to the main menu, unload the mod under Mods, and host the same
   System Link game.
2. On the stock console: CoD4 multiplayer, System Link. Pass: the host is listed and you
   can join, spawn and move for two minutes.

If it fails: note the exact message. Check same network, same release and update, and that
the stock console finds a second *unmodified* host if you have one. Then report.

## C. Joining with the mod

1. Load Myers4 again and host. Join from the stock console. Pass: within about 45 seconds you
   spawn, with `You are a Human` on screen and `[BOT] Mike Myers` as the only opponent.
2. Photograph the lobby, loading screen, HUD and the scoreboard (Back button). Record what the
   scoreboard calls the two teams and the mode. Wanted: `Humans` and `Mike Myers`.
   Expected: the mode still says Team Deathmatch.
3. Survive or lose until the round ends (3 minutes at most). **Key check:** does your console
   stay connected while the next map loads? Record: stays, returns to lobby, or error text.
4. Let it change map three times. Pass: still connected, HUD and team names still right.
5. Leave and join again. Pass: works; mid-round it says `You will join the next round`.

## D. Alone against the bot

Set `round_seconds=900` for lines 1 to 8.

1. First 30 seconds: the bot stands still. Knife it. Pass: it is not hurt.
2. Jump from a height. Pass: Old School high jumps, unlimited sprint.
3. Pick up a weapon and shoot the bot. Pass: the weapon has usable ammo; the bot slows briefly, recovers speed and remains at 1 HP. Verify the survivor also spawns with 1 HP. Repeat with a grenade. Record the impact and recovery.
4. Let the bot find you. Pass: it moves around obstacles and only knifes, never shoots.
5. Get knifed. Pass: `Mike Myers wins`; you do not respawn before the next round.
6. Next round, after the 30 seconds, knife the bot. Pass: `Humans win`, only once.
7. Survive the full 15 minutes with a stopwatch. Pass: `Humans win` at 15:00, not at a score.
8. Leave mid-round. Pass: host returns to `Waiting for players` on the same map, without a
   bot. Rejoin: a new round starts.
9. Set `round_seconds=180`. Play two rounds each on Crash, Overgrown and Shipment. To
   start on a map, choose it in the System Link lobby. Note where the bot gets stuck for
   more than about 40 seconds.
10. Visit the other 13 maps once each. Remove a map that fails to load or where the bot cannot
    move from the `maps=` line, and record it.

## E. Two players

1. Both join the lobby before the start. Pass: one is Mike Myers, one is a Human, no bot.
2. In the first 30 seconds neither can hurt or slow the other, and Mike Myers cannot move.
3. After grace, both players shoot and throw grenades at one another. Pass: ammo is consumed normally; no health is lost; opposing movement is reduced briefly then returns to baseline. Repeated hits extend the slowdown, not its strength. With only one Human, that Human can kill Mike Myers by knife melee; even during this phase gunfire and grenade impacts cannot kill.
4. Next round: the roles swap.
5. Mike Myers leaves mid-round. Pass: `Round restarted`, no winner, same map again.
6. The Human leaves mid-round. Pass: the round ends and the remaining person gets a bot.
7. One plays alone, the second joins mid-round. Pass: spectates, plays next round, bot gone.
8. Both leave. Pass: `Waiting for players`, no bot.
9. With three or more Humans, if you can: a Human's knife can slow Mike Myers, but cannot hurt or kill him until one Human is left.

## F. Controller and Pi

Do [section 1](deployment.md#1-controller) and [section 3](deployment.md#3-raspberry-pi-agent).

1. `sudo bash deploy/health.sh controller` on the server. Pass: `service: active`,
   `configuration ok`, `last sync:` a few seconds ago, `console link: ok`.
2. `sudo bash deploy/health.sh agent --probe` on the Pi. Pass: `(CoD4)` and a readable status file.
3. `sudo bash deploy/health.sh agent` on the Pi. Pass: `healthy`.
4. From outside your home network, check that TCP 730 is not reachable. Your router should have
   no forwarding rule for the console or the Pi.

## G. Discord

Use `round_seconds=300`.

1. `/status`, `/players`, `/rotation`, `/help`. Pass: they match the game; the host is not listed.
2. In a round, vote with a button, then change it. Pass: one vote is counted, the current map
   is not offered.
3. Let the round run out. Pass: voting closes at 30 seconds left, and the winning map loads.
4. Vote, then end the round early by being knifed. Pass: the winning map still loads.
5. One round with no votes; one with a tie from two people. Pass: a map loads, and the message says which.
6. `/restart` as admin. Pass: `Round restarted`, same map. As a non-admin: refused.
7. Restart the controller during a vote (`sudo systemctl restart myers4-controller`).
   Pass: the same message and votes continue, no second poll.

## H. Outages

1. During a round, `sudo systemctl stop myers4-agent` on the Pi for a whole round. Pass: the
   game changes map by itself; `/status` says stale, then offline. Start it again.
   Pass: `/status` is live within 30 seconds and shows the right map.
2. The same with `sudo systemctl stop myers4-controller` on the server. After the
   controller is back, allow up to two minutes for live status.
3. Unplug the Pi's network for five minutes. Pass: it recovers by itself within two
   minutes.

## I. Recovery

1. Quit the game to the dashboard. Pass: within a minute the Pi health check says
   `title_not_running` and `/status` stops saying live.
2. Start the game and lobby again by hand. Pass: live again. Write down every button needed.
3. Optional: on the Pi set `MYERS4_TITLE_PATH='...\default_mp.xex'` and
   `MYERS4_RELAUNCH_ENABLED=true` in `/etc/myers4/agent.env`, restart the agent, wait for
   `link ok`, then quit the game. Pass: the game starts again after about 30 seconds. You still open the lobby
   yourself. If it misbehaves, set it back to `false`.
4. Cold boot the console. Write down what starts by itself.

## J. Nothing left behind

1. On the stock console compare rank, XP, unlocks and options with your photos from before
   stage A. Pass: identical.
2. Restart CoD4 there and play a normal match without the RGH. Pass: normal team names, normal
   movement.
3. On the RGH start the original game. Pass: unchanged.

## K. 72 hours

1. Record the time and these on both machines (`myers4-controller` or `myers4-agent`):

       systemctl show myers4-agent -p MemoryCurrent -p NRestarts
       sudo du -sh /var/lib/myers4*

2. Leave it running. Join and leave at least twice a day, alone and with someone else.
3. Repeat step 1 at 24, 48 and 72 hours. Pass: `NRestarts` unchanged, memory not climbing
   steadily, the game never needed a person.

## Reporting a problem

1. Stage and line number, what you expected, what happened, and the time.
2. A photo of the **whole** screen, above all any `script error` or `script compile error`
   text. The file name and line number in it are what matter.
3. From the console, by file browser or FTP: both files in `_codxe\mods\myers4\io\`, and the
   DashLaunch crash log if the game crashed. The status files hold player names.
4. If the Pi or server is involved, on that machine:

       sudo bash deploy/report.sh

   It writes `myers4-report.txt`: versions, service state, health and recent log lines. It
   leaves out the settings file, and replaces token values if one ever appears. Read it before you share it.

To get back to a working console at any time, see [rollback](rollback.md#console).

