"""Assertions for genuine guest Myers4 protocol state and HUD.

These checkpoints require real in-engine status from GuestTelemetry; they
are not a replacement for opening the local match or for controller input.
"""
from pathlib import Path

def roster(state, humans, bots, live_hunters=1, live_humans=None):
    if state.human_count != humans or state.bot_count != bots:
        return False
    if state.health != "ok" or state.mode != "myers4":
        return False
    if len([p for p in state.players if p.role == "hunter" and p.alive]) != live_hunters:
        return False
    if live_humans is not None and len([p for p in state.players if p.role == "human" and p.alive and not p.is_bot]) != live_humans:
        return False
    return True

def idle(state, map_id="mp_crash"):
    return (state.phase == "IDLE" and state.map_id == map_id and
            state.health == "ok" and state.mode == "myers4" and
            state.seconds_remaining == 0 and state.human_count == 0 and
            state.bot_count == 0 and not state.players)

def grace(state, humans, map_id="mp_crash"):
    if state.phase != "GRACE" or state.map_id != map_id or not state.match_id:
        return False
    if not roster(state, humans, int(humans==1), live_humans=max(1,humans-1)):
        return False
    hunter, = [p for p in state.players if p.role=="hunter" and p.alive]
    return hunter.is_bot == (humans==1) and state.seconds_remaining > 0

def released(state, prior):
    return (state.match_id == prior.match_id and state.map_id == prior.map_id
            and state.phase == ("LAST_HUMAN" if prior.human_count <= 2 else "HUNT")
            and state.health == "ok" and
            state.seconds_remaining < prior.seconds_remaining and
            state.human_count == prior.human_count and state.bot_count == prior.bot_count)

def round_outcome(telemetry, match_id, outcome, reason, minimum_seconds=0, maximum_seconds=3600):
    matches=telemetry.event("round_end",match_id,outcome=outcome,reason=reason)
    if len(matches)!=1:
        return False
    seconds=matches[0].payload["duration_seconds"]
    return minimum_seconds <= seconds <= maximum_seconds

def rotated(state, boot_id, previous_match, map_id, telemetry):
    return (state.boot_id==boot_id and state.map_id==map_id
            and state.health=="ok" and len(telemetry.event("map_loaded",previous_match,map_id=map_id))==1)

def active_hunter(state):
    hunters=[p for p in state.players if p.role=="hunter" and p.alive]
    if len(hunters)!=1:
        raise AssertionError("Expected exactly one living hunter")
    return hunters[0].name

def mid_round_join(state, prior_state, join_name):
    return (state.match_id==prior_state.match_id and
            state.human_count==prior_state.human_count+1 and
            state.bot_count==prior_state.bot_count and
            len([p for p in state.players if p.name==join_name and p.role=="spectator" and not p.alive and not p.is_bot])==1)

def command_ack(state, command_id, wanted, reason=""):
    return any(a.command_id==command_id and a.state==wanted and a.reason==reason
               for a in state.acks)

