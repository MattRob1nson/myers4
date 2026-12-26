#!/usr/bin/env python3
"""Generate a readable index from real guest campaign journal and framebuffer bytes."""
import hashlib
import json
from pathlib import Path
import sys

directory = Path(sys.argv[1])
lines = []
journal = directory / "campaign.jsonl"
if journal.exists():
    for line in journal.read_text().splitlines():
        lines.append(json.loads(line))
captures = {item["screenshot"]: item["sha256"] for item in lines if "checkpoint" in item}
verified = {}
for name, expected in captures.items():
    path = directory / name
    if path.parent != directory or not path.is_file():
        raise SystemExit(f"Missing or invalid screenshot: {name}")
    actual = hashlib.sha256(path.read_bytes()).hexdigest()
    if actual != expected:
        raise SystemExit(f"Screenshot hash mismatch: {name}")
    verified[name] = actual

def escape(text):
    return str(text).replace("|", "\\|").replace("\n", " ")

out = ["## Myers4 scenario evidence", "", "| Assertion | Result | Guest framebuffer |",
       "|---|---|---|"]
for item in lines:
    if "assertion" not in item or (item["assertion"] == "Virtual pad request succeeded"):
        continue
    name = item.get("screenshot")
    if name and name not in verified:
        raise SystemExit(f"Assertion references unverified framebuffer: {name}")
    result = "PASS" if item["passed"] else "FAIL"
    out.append(f"| {escape(item['assertion'])} | {result} | {escape(name or '—')} |")
if not any("assertion" in item for item in lines):
    out.append("| No campaign assertion executed | NOT RUN | — |")
out.extend(["", f"Verified {len(verified)} guest framebuffer SHA-256 digests.",
            "The screenshot ZIP and this index are private test evidence, not a release asset.",
            "PASS at individual checkpoints does not imply completion of the overall campaign.", ""])
(directory / "CHECKPOINTS.md").write_text("\n".join(out))
print("\n".join(out))
