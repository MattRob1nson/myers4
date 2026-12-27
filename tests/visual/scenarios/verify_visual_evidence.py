#!/usr/bin/env python3
"""Check exact-run, passed scenario evidence against every new named scenario."""
import argparse
import fnmatch
import hashlib
import json
from pathlib import Path

from PIL import Image
from guest_observation import parse_observation
from guest_telemetry import parse_status


def demand(ok, message):
    if not ok:
        raise ValueError(message)


def json_file(path):
    return json.loads(path.read_text(encoding="utf-8"))


def guest_png(directory, screenshot, digest):
    demand(isinstance(screenshot, str) and Path(screenshot).name == screenshot
           and screenshot.endswith(".png"), f"Unsafe framebuffer name: {screenshot}")
    path = directory / screenshot
    demand(path.is_file() and not path.is_symlink(), f"Missing framebuffer: {path}")
    demand(hashlib.sha256(path.read_bytes()).hexdigest() == digest,
           f"Framebuffer hash mismatch: {path}")
    with Image.open(path) as im:
        demand(im.format == "PNG" and im.width >= 320 and im.height >= 180,
               f"Invalid guest PNG: {path}")
        im.verify()
    with Image.open(path) as im:
        im.load()


def verify_observed_spawn(directory, row):
    seq = row.get("guest_status_sequence")
    demand(isinstance(seq, int) and seq > 0, "Invalid spawn observation sequence")
    name = row.get("guest_observation")
    demand(name == f"observe-{seq:08}.txt", "Missing matching spawn observation sidecar")
    obs_path = directory / name
    status_path = directory / f"status-{seq:08}.txt"
    for path in (obs_path, status_path):
        demand(path.is_file() and not path.is_symlink(), f"Missing real guest record: {path}")
    raw = obs_path.read_bytes()
    demand(hashlib.sha256(raw).hexdigest() == row.get("guest_observation_sha256"),
           "Spawn observation hash mismatch")
    obs = parse_observation(raw)
    state = parse_status(status_path.read_bytes())
    demand(obs is not None and state is not None, "Malformed guest observation or status")
    demand(obs.sequence == state.sequence == seq and obs.boot == state.boot_id
           and obs.match == state.match_id == row.get("match_id")
           and obs.phase == state.phase == "GRACE", "Observation/status identity mismatch")
    demand(len(obs.players) == 2, "Observation does not contain both roles")
    players = {p.role: p for p in obs.players}
    demand(set(players) == {"human", "hunter"}, "Observation roles mismatch")
    human, hunter = players["human"], players["hunter"]
    demand(human.health == human.max_health == hunter.health == hunter.max_health == 1
           and not human.bot and hunter.bot and human.clip + human.stock > 0
           and hunter.clip == hunter.stock == 0, "Observation lacks actual 1 HP and ammo evidence")
    demand(state.human_count == state.bot_count == 1 and
           {(p.name, p.role, p.is_bot) for p in state.players} ==
           {(p.name, p.role, p.bot) for p in obs.players}, "Observation roster mismatch")


def verify_two_human_rotation(directory, row, captures):
    def status(key):
        seq = row.get(key)
        demand(isinstance(seq, int) and seq > 0, f"Invalid {key} in two-human assertion")
        p = directory / f"status-{seq:08}.txt"
        demand(p.is_file() and not p.is_symlink(), f"Missing real rotation status: {p}")
        parsed = parse_status(p.read_bytes())
        demand(parsed is not None and parsed.sequence == seq, f"Malformed rotation status: {p}")
        return parsed

    first, second, ack = (status(key) for key in
                          ("before_sequence", "guest_status_sequence", "ack_sequence"))
    demand(row.get("before_screenshot") in captures, "Missing first real roster framebuffer")
    demand(first.boot_id == second.boot_id == ack.boot_id and
           first.sequence < ack.sequence < second.sequence and
           first.match_id and second.match_id and first.match_id != second.match_id
           and second.match_id == row.get("match_id"), "Rotation status identity mismatch")
    for state in (first, second):
        demand(state.phase == "GRACE" and state.health == "ok" and
               state.map_id == "mp_backlot" and state.human_count == 2 and state.bot_count == 0
               and {p.name for p in state.players} == {"Myers4P2", "Myers4P3"}
               and all(p.alive and not p.is_bot for p in state.players)
               and {p.role for p in state.players} == {"human", "hunter"},
               "Missing two living actual human roles before or after restart")
    hunters = [next(p.name for p in state.players if p.role == "hunter")
               for state in (first, second)]
    demand(hunters == [row.get("previous_hunter"), row.get("hunter")] and hunters[0] != hunters[1],
           "Human hunter did not rotate")
    command_id = row.get("command_id")
    demand(any(a.command_id == command_id and a.state == "applied"
               and a.match_id == first.match_id for a in ack.acks),
           "Missing actual restart acknowledgement")
    demand(any(e.type == "map_loaded" and e.match_id == first.match_id
               and e.payload.get("map_id") == "mp_backlot" for e in second.events),
           "Missing actual same-map reload event")


def verify_independent_peer(directory, row, captures):
    def status(key):
        seq = row.get(key)
        demand(isinstance(seq, int) and seq > 0, f"Invalid peer {key}")
        path = directory / f"status-{seq:08}.txt"
        demand(path.is_file() and not path.is_symlink(), f"Missing actual peer status: {path}")
        parsed = parse_status(path.read_bytes())
        demand(parsed is not None and parsed.sequence == seq, "Malformed peer status")
        return parsed

    state = status("guest_status_sequence")
    def roster_ok(st):
        return (st.phase == "GRACE" and st.map_id == "mp_backlot" and st.health == "ok"
                and st.human_count == st.bot_count == 1
                and any(p.name == "Myers4P2" and p.alive and p.role == "human" and not p.is_bot
                        for p in st.players)
                and any(p.alive and p.role == "hunter" and p.is_bot for p in st.players))
    demand(roster_ok(state) and state.match_id and row.get("peer") == "Myers4P2",
           "Missing real peer and AI roster")
    demand(any(e.type == "player_join" and e.payload.get("name") == "Myers4P2"
               for e in state.events), "Missing actual independent peer join event")
    demand((directory/"peer-integration-log.txt").is_file(), "Missing independent emulator log")
    witness=(directory/"peer-integration-log.txt").read_text(errors="replace")
    demand("Loaded Myers4P2 (GUID: E030000000000005) to slot 0" in witness and
           "SDL OnControllerDeviceAdded: Added at index 0" in witness and
           "Enable COD4 Systemlink" in witness,
           "Missing distinct peer profile, controller or title patch")
    if row["assertion"] == "P05-independent-peer-same-map-restart":
        first, ack = status("before_sequence"), status("ack_sequence")
        demand(roster_ok(first) and first.boot_id == ack.boot_id == state.boot_id and
               first.sequence < ack.sequence < state.sequence and
               first.match_id != state.match_id and row.get("before_screenshot") in captures,
               "Peer restart lacks matching first frame and fresh same-map match")
        demand(any(a.command_id == "ci-peer-restart" and a.state == "applied"
                   and a.match_id == first.match_id for a in ack.acks), "Missing actual restart ack")
        demand(any(e.type == "map_loaded" and e.match_id == first.match_id
                   and e.payload.get("map_id") == "mp_backlot" for e in state.events),
               "Missing real peer same-map load event")


PEER_CHECKS = {"P04-independent-peer-joined", "P05-independent-peer-same-map-restart"}


ROUTES = (("", "system-link"), ("-split-screen", "split-screen"),
          ("-system-link-peer", "system-link-peer"),
          ("-split-screen-two", "split-screen-two"), ("-split-screen-three", "split-screen-three"))


def read_passed_artifact(directory, sha, run_id, route):
    demand(directory.is_dir(), f"Missing scenario artifact: {directory}")
    result = json_file(directory / "result.json")
    scenario = json_file(directory / "scenario.json")
    demand(result.get("commit") == sha and scenario.get("commit") == sha,
           f"Wrong candidate SHA: {directory}")
    demand(str(scenario.get("run_id")) == str(run_id),
           f"Wrong scenario workflow run: {directory}")
    demand(result.get("route") == route, f"Wrong scenario route: {directory}")
    demand(result.get("status") == "passed" and result.get("gameplay_tested") is True,
           f"Scenario did not finish with real gameplay: {directory}")
    for field in ("title_update_logged", "local_profile_logged", "software_adapter_logged",
                  "plugin_loaded", "mods_menu_visible"):
        demand(result.get(field) is True, f"Missing integration checkpoint {field}: {directory}")
    lines = [json.loads(line) for line in (directory / "campaign.jsonl").read_text().splitlines()]
    demand(not any("error" in row or row.get("passed") is False for row in lines),
           f"Failed checkpoint in supposedly passed campaign: {directory}")
    captures = {}
    for row in lines:
        if "checkpoint" not in row:
            continue
        name, digest = row["screenshot"], row["sha256"]
        demand(name not in captures, f"Duplicate capture name: {name}")
        guest_png(directory, name, digest)
        captures[name] = digest
    demand(bool(captures), f"No genuine framebuffer records: {directory}")
    for row in lines:
        if row.get("assertion") == "guest-observation-spawn" and row.get("passed") is True:
            verify_observed_spawn(directory, row)
        if row.get("assertion") == "13-two-eligible-humans" and row.get("passed") is True and "before_sequence" in row:
            verify_two_human_rotation(directory, row, captures)
        if row.get("assertion") in PEER_CHECKS and row.get("passed") is True and "guest_status_sequence" in row:
            verify_independent_peer(directory, row, captures)
    assertions = [(row["assertion"], row["screenshot"]) for row in lines
                  if "assertion" in row and row.get("passed") is True
                  and row.get("screenshot") in captures
                  and (row["assertion"] != "13-two-eligible-humans" or "before_sequence" in row)
                  and (row["assertion"] not in PEER_CHECKS or "guest_status_sequence" in row)]
    demand(bool(assertions), f"No assertion with a verified screenshot: {directory}")
    return assertions


def validate(root, sha, run_id, manifests):
    base = f"xenia-scenarios-{sha}"
    assertions = []
    for suffix, route in ROUTES:
        assertions.extend(read_passed_artifact(root / (base + suffix), sha, run_id, route))
    demand(bool(manifests), "No new named scenario manifests")
    seen = set()
    for path in manifests:
        manifest = json_file(path)
        demand(manifest.get("id") == path.stem, f"Manifest ID does not match filename: {path}")
        checkpoints = manifest.get("checkpoints")
        demand(isinstance(checkpoints, list) and bool(checkpoints), f"No checkpoints: {path}")
        for checkpoint in checkpoints:
            ident = checkpoint["id"]
            demand(ident not in seen, f"Duplicate required checkpoint: {ident}")
            seen.add(ident)
            patterns = checkpoint.get("screenshots")
            demand(isinstance(patterns, list) and bool(patterns)
                   and all(isinstance(p, str) and Path(p).name == p and p.endswith(".png")
                           for p in patterns), f"Missing/unsafe screenshot pattern: {ident}")
            matches = [name for check, name in assertions if check == ident
                       and any(fnmatch.fnmatchcase(name, pattern) for pattern in patterns)]
            demand(bool(matches), f"Required checkpoint has no verified actual screenshot: {ident}")
            print(f"PASS {ident}: {', '.join(sorted(set(matches)))}")
    print(f"Verified {len(seen)} required checkpoints for {sha} in run {run_id}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts", type=Path, required=True)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--manifests-json", required=True)
    args = parser.parse_args()
    manifests = [Path(path) for path in json.loads(args.manifests_json)]
    validate(args.artifacts, args.sha, args.run_id, manifests)


if __name__ == "__main__":
    main()
