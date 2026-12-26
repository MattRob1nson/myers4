#!/usr/bin/env python3
"""Check exact-run, passed scenario evidence against every new named scenario."""
import argparse
import fnmatch
import hashlib
import json
from pathlib import Path

from PIL import Image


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
    assertions = [(row["assertion"], row["screenshot"]) for row in lines
                  if "assertion" in row and row.get("passed") is True
                  and row.get("screenshot") in captures]
    demand(bool(assertions), f"No assertion with a verified screenshot: {directory}")
    return assertions


def validate(root, sha, run_id, manifests):
    base = f"xenia-scenarios-{sha}"
    assertions = []
    for suffix, route in (("", "system-link"), ("-split-screen", "split-screen")):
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
