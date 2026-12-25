"""Reserve a unique YYYY-MM-DD-n tag for a successful CI build."""

import os
import re
import subprocess
from datetime import datetime
from zoneinfo import ZoneInfo


def next_tag(day: str, refs: str) -> str:
    pattern = re.compile(r"refs/tags/" + re.escape(day) + r"-([1-9][0-9]*)")
    numbers = []
    for line in refs.splitlines():
        parts = line.split()
        if not parts:
            continue
        match = pattern.fullmatch(parts[-1])
        if match:
            numbers.append(int(match.group(1)))
    return f"{day}-{max(numbers, default=0) + 1}"


def remote_refs() -> str:
    return subprocess.check_output(
        ["git", "ls-remote", "--refs", "--tags", "origin"], text=True
    )


def reserve_tag(repo: str, sha: str) -> str:
    # A successful API ref creation is atomic. A concurrent build must retry
    # with the next available number, never replace another build's tag.
    for _ in range(10):
        day = datetime.now(ZoneInfo("Europe/London")).date().isoformat()
        tag = next_tag(day, remote_refs())
        ref = f"refs/tags/{tag}"
        result = subprocess.run(
            [
                "gh", "api", "--method", "POST", f"repos/{repo}/git/refs",
                "-f", f"ref={ref}", "-f", f"sha={sha}",
            ],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            return tag
        if not any(line.split()[-1:] == [ref] for line in remote_refs().splitlines()):
            raise RuntimeError(f"could not reserve {tag}: {result.stderr.strip()}")
    raise RuntimeError("too many competing release builds")


if __name__ == "__main__":
    print(reserve_tag(os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_SHA"]))
