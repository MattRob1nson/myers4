"""Read the real guest's alternating status files with the production parser.

Never synthesize status or change session flags. Only documented host commands
are written, using the current guest boot and match IDs.
"""
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "agent"))
from myers4_agent.hostfiles import parse_status
from guest_observation import parse_observation


class GuestTelemetry:
    def __init__(self, io, evidence):
        self.io = Path(io)
        self.evidence = Path(evidence)
        self.sequence = -1
        self.boot = None
        self.events = {}
        self.latest = None
        self.rejected = set()
        self.status_by_sequence = {}
        self.observations = {}
        self.observation_rejected = set()

    def poll(self):
        records = []
        for slot in (0, 1):
            try:
                raw = (self.io / f"status{slot}.txt").read_bytes()
            except (FileNotFoundError, PermissionError):
                continue
            parsed = parse_status(raw)
            if parsed is None or parsed.sequence % 2 != slot:
                # Keep a bounded sample of real rejected records for diagnosing
                # guest line endings, torn writes, and protocol mismatches.
                digest = hashlib.sha256(raw).hexdigest()
                if digest not in self.rejected and len(self.rejected) < 16:
                    self.rejected.add(digest)
                    (self.evidence / f"rejected-status-{slot}-{digest[:12]}.txt").write_bytes(raw)
                    with (self.evidence / "telemetry-rejected.jsonl").open("a") as f:
                        f.write(json.dumps({"slot": slot, "sha256": digest, "size": len(raw),
                                            "crlf_count": raw.count(b"\r\n"),
                                            "reason": "parse_failed" if parsed is None else "wrong_slot"}) + "\n")
                continue
            records.append((parsed, raw))
        if not records:
            return None
        for parsed, raw in sorted(records, key=lambda item: item[0].sequence):
            if self.boot is None:
                self.boot = parsed.boot_id
            if parsed.boot_id != self.boot:
                raise AssertionError("Guest boot changed unexpectedly")
            if parsed.sequence <= self.sequence:
                continue
            if parsed.mode != "myers4":
                raise AssertionError("Incorrect guest mode")
            if parsed.human_count != sum(not p.is_bot for p in parsed.players):
                raise AssertionError("Guest human count disagrees with roster")
            if parsed.bot_count != sum(p.is_bot for p in parsed.players):
                raise AssertionError("Guest bot count disagrees with roster")
            self.sequence = parsed.sequence
            self.latest = parsed
            self.status_by_sequence[parsed.sequence] = parsed
            self.events.update({e.number: e for e in parsed.events})
            with (self.evidence / "telemetry.jsonl").open("a") as f:
                f.write(json.dumps(asdict(parsed), sort_keys=True) + "\n")
            (self.evidence / f"status-{parsed.sequence:08}.txt").write_bytes(raw)
        self.poll_observations()
        return self.latest

    def poll_observations(self):
        """Accept only complete sidecars matching an already accepted status."""
        for slot in (0, 1):
            try:
                raw = (self.io / f"observe{slot}.txt").read_bytes()
            except (FileNotFoundError, PermissionError):
                continue
            obs = parse_observation(raw)
            if obs is None or obs.sequence % 2 != slot:
                digest = hashlib.sha256(raw).hexdigest()
                if digest not in self.observation_rejected and len(self.observation_rejected) < 16:
                    self.observation_rejected.add(digest)
                    (self.evidence / f"rejected-observe-{slot}-{digest[:12]}.txt").write_bytes(raw)
                continue
            if obs.sequence in self.observations:
                continue
            state = self.status_by_sequence.get(obs.sequence)
            if state is None:
                continue
            if (obs.boot != state.boot_id or obs.match != (state.match_id or "-")
                    or obs.phase != state.phase):
                raise AssertionError("Guest observation identity conflicts with matching status")
            roster = {p.name: p for p in state.players}
            for player in obs.players:
                related = roster.get(player.name)
                if related is None or related.role != player.role or related.is_bot != player.bot:
                    raise AssertionError("Guest observation role conflicts with matching status")
            self.observations[obs.sequence] = obs
            (self.evidence / f"observe-{obs.sequence:08}.txt").write_bytes(raw)
            with (self.evidence / "observations.jsonl").open("a") as f:
                f.write(json.dumps(asdict(obs), sort_keys=True) + "\n")

    def observation(self, state=None):
        """Return an exact-sequence observation, never one from a stale phase."""
        state = self.latest if state is None else state
        return self.observations.get(state.sequence) if state is not None else None

    def wait(self, predicate, description, seconds=120, distinct=1):
        deadline = time.monotonic() + seconds
        last = self.sequence
        count = 0
        while time.monotonic() < deadline:
            state = self.poll()
            if state and state.sequence > last:
                last = state.sequence
                count = count + 1 if predicate(state) else 0
                if count >= distinct:
                    return state
            time.sleep(.25)
        raise AssertionError(f"Timed out: {description}; last guest state={self.latest}")

    def send(self, command_id, kind, map_id=None):
        state = self.poll()
        if state is None:
            raise AssertionError("No guest status; refuse command")
        if kind not in ("set_next_map", "restart_round"):
            raise ValueError("Unsupported test command")
        lines = ["M4CMD=1", f"id={command_id}", f"boot={state.boot_id}",
                 f"match={state.match_id or '-'}", f"type={kind}"]
        if map_id:
            lines.append(f"map={map_id}")
        lines.append(f"end={command_id}")
        temp = self.io / "cmd.ci-tmp"
        raw = "\n".join(lines) + "\n"
        temp.write_text(raw, encoding="ascii")
        temp.replace(self.io / "cmd.txt")
        (self.evidence / f"command-{command_id}.txt").write_text(raw)
        return state

    def event(self, kind, match_id, **payload):
        return [e for e in self.events.values() if e.type == kind
                and e.match_id == match_id
                and all(e.payload.get(k) == v for k, v in payload.items())]

