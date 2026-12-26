"""Assemble the private Myers4 mod folder and zip, or verify a folder against its manifest.

Bot Warfare has no licence file, so it is not stored in this repository: the operator fetches it
at build time, for private use. No game files are touched.

    python mod/build/build_mod.py --out dist [--botwarfare-src DIR]
    python mod/build/build_mod.py verify dist/_codxe/mods/myers4
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from pathlib import Path

BW_URL = "https://github.com/codxenon/iw3-bot-warfare-xenon.git"
BW_COMMIT = "5783de5e86d521642cb1284a207e5ec3df04a044"

REPO = Path(__file__).resolve().parents[2]
MOD_PREFIX = "_codxe/mods/myers4"
MANIFEST = "MANIFEST.sha256"

# The menu and waypoint editor are only used by their own boot scripts, which are left out.
BW_SCRIPTS = (
    "maps/mp/bots/_bot.gsc",
    "maps/mp/bots/_bot_internal.gsc",
    "maps/mp/bots/_bot_script.gsc",
    "maps/mp/bots/_bot_utility.gsc",
    "maps/mp/bots/waypoints/_custom_map.gsc",
    "scripts/mp/bots.gsc",
    "scripts/mp/bots_adapter_cod4x.gsc",
)

# Stock functions that Bot Warfare calls and that the linter's list does not carry.
BW_STOCK_CALLS = {
    "maps\\mp\\_flashgrenades": "isflashbanged",
    "maps\\mp\\gametypes\\_gameobjects": "allowcarry allowuse createuseobject disableobject "
    "getlabel isfriendlyteam set2dicon set3dicon setdropped setusehinttext setusetext setusetime "
    "setvisibleteam",
    "maps\\mp\\gametypes\\dom": "getflagteam getteamflagcount",
    "maps\\mp\\gametypes\\sd": "bombtimerwait onbeginuse onenduse onusedefuseobject "
    "playsoundinspace sd_endgame",
}

CREDITS = f"""Myers4 is a private game mode for Call of Duty 4 (Xbox 360, TU4), run with CoD Xe.

Bot players: IW3 Bot Warfare by INeedGames (INeedBot(s)),
Xbox 360 port from https://github.com/codxenon/iw3-bot-warfare-xenon
(commit {BW_COMMIT}).
Its files are fetched by the operator for private use and are not part of the Myers4 source.
"""


class BuildError(Exception):
    pass


def git(args: list[str], cwd: Path) -> bytes:
    result = subprocess.run(["git", *args], cwd=cwd, capture_output=True)  # noqa: S603, S607
    if result.returncode:
        raise BuildError(f"git {args[0]} failed: {result.stderr.decode(errors='replace').strip()}")
    return result.stdout


def check_commit(repo: Path, ref: str) -> None:
    found = git(["rev-parse", "--verify", f"{ref}^{{commit}}"], repo).decode().strip()
    if found != BW_COMMIT:
        raise BuildError(f"Bot Warfare commit mismatch: expected {BW_COMMIT}, got {found}")


def fetch_botwarfare(workdir: Path) -> Path:
    git(["init", "--quiet"], workdir)
    git(["fetch", "--quiet", "--depth", "1", BW_URL, BW_COMMIT], workdir)
    check_commit(workdir, "FETCH_HEAD")
    return workdir


def pool() -> list[str]:
    data = json.loads((REPO / "shared" / "maps.json").read_text(encoding="utf-8"))
    return [entry["id"] for entry in data["maps"]]


def lf(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n")


def own_files(private_lobbies: bool = False) -> dict[str, bytes]:
    source = REPO / "mod" / "myers4"
    files = {
        path.relative_to(source).as_posix(): lf(path.read_bytes())
        for path in sorted(source.rglob("*.gsc"))
    }
    # CoD Xe r351 runs the root mod.cfg on activation, before the game starts.
    files["mod.cfg"] = lf((source / "mod.cfg").read_bytes())
    cfg = lf((REPO / "mod" / "config" / "myers4.cfg").read_bytes())
    if private_lobbies:
        if cfg.count(b"allow_private_lobbies=0\n") != 1:
            raise BuildError("expected exactly one default private-lobby setting")
        cfg = cfg.replace(b"allow_private_lobbies=0\n", b"allow_private_lobbies=1\n", 1)
    files["config/myers4.cfg"] = cfg
    files["scriptdata/botnames.txt"] = b"[BOT] Mike Myers\n"
    # CoD Xe r351 shows the first line of description.txt in its mod list.
    files["description.txt"] = b"Myers4\n"
    files["CREDITS.txt"] = CREDITS.encode("ascii")
    return files


def botwarfare_files(repo: Path) -> dict[str, bytes]:
    paths = [*BW_SCRIPTS, *(f"scriptdata/waypoints/{name}_wp.csv" for name in pool())]
    return {path: git(["cat-file", "blob", f"{BW_COMMIT}:{path}"], repo) for path in paths}


def merge(ours: dict[str, bytes], theirs: dict[str, bytes]) -> dict[str, bytes]:
    taken = {name.lower() for name in ours}
    clashes = sorted(name for name in theirs if name.lower() in taken)
    if clashes:
        raise BuildError(f"Bot Warfare would overwrite our files: {', '.join(clashes)}")
    return {**ours, **theirs}


def manifest(files: dict[str, bytes]) -> bytes:
    lines = [f"{hashlib.sha256(files[name]).hexdigest()}  {name}\n" for name in sorted(files)]
    return "".join(lines).encode("ascii")


def write_folder(folder: Path, files: dict[str, bytes]) -> None:
    if folder.exists():
        shutil.rmtree(folder)
    for name, data in files.items():
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)


def write_zip(path: Path, files: dict[str, bytes]) -> None:
    with zipfile.ZipFile(path, "w") as archive:
        for name in sorted(files):
            info = zipfile.ZipInfo(f"{MOD_PREFIX}/{name}", date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, files[name])


def version() -> str:
    with (REPO / "pyproject.toml").open("rb") as handle:
        return str(tomllib.load(handle)["project"]["version"])


def lint(folder: Path) -> None:
    tools = REPO / "tools"
    if not (tools / "gscvm" / "lint.py").is_file():
        print("linter not found (tools/gscvm): skipped")
        return

    stock = json.loads((tools / "gscvm" / "builtins.json").read_text(encoding="utf-8"))
    for module, names in BW_STOCK_CALLS.items():
        known = stock["external"].get(module, [])
        stock["external"][module] = sorted({*known, *names.split()})

    env = {**os.environ, "PYTHONPATH": str(tools)}
    with tempfile.TemporaryDirectory() as temp:
        listing = Path(temp) / "stock.json"
        listing.write_text(json.dumps(stock), encoding="utf-8")
        command = [sys.executable, "-m", "gscvm.lint", str(folder), "--stock-list", str(listing)]
        if subprocess.run(command, env=env).returncode:  # noqa: S603
            raise BuildError("the linter reported errors")


def build(out: Path, source: Path | None, *, private_lobbies: bool = False) -> Path:
    with tempfile.TemporaryDirectory() as temp:
        if source is None:
            source = fetch_botwarfare(Path(temp))
        else:
            check_commit(source, BW_COMMIT)
        files = merge(own_files(private_lobbies), botwarfare_files(source))

    files[MANIFEST] = manifest(files)
    folder = out / MOD_PREFIX
    write_folder(folder, files)
    archive = out / f"myers4-{version()}.zip"
    write_zip(archive, files)
    lint(folder)
    return archive


def verify(folder: Path) -> list[str]:
    """Return the problems found; an empty list means the folder matches its manifest."""
    listing = folder / MANIFEST
    if not listing.is_file():
        return [f"missing {MANIFEST}"]

    expected: dict[str, str] = {}
    for line in listing.read_text(encoding="ascii").splitlines():
        digest, _, name = line.partition("  ")
        expected[name] = digest

    problems = []
    for name, digest in expected.items():
        path = folder / name
        if not path.is_file():
            problems.append(f"missing {name}")
        elif hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            problems.append(f"changed {name}")

    for path in sorted(folder.rglob("*")):
        name = path.relative_to(folder).as_posix()
        # io/ is written by the running game and the agent.
        skip = name == MANIFEST or name.startswith("io/")
        if path.is_file() and not skip and name not in expected:
            problems.append(f"unexpected {name}")
    return problems


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:1] == ["verify"]:
        parser = argparse.ArgumentParser(prog="build_mod.py verify")
        parser.add_argument("folder", type=Path)
        problems = verify(parser.parse_args(args[1:]).folder)
        for problem in problems:
            print(problem)
        print("verify failed" if problems else "verify ok")
        return 1 if problems else 0

    parser = argparse.ArgumentParser(description="Build the Myers4 mod.")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--botwarfare-src", type=Path, help="local Bot Warfare git clone")
    parser.add_argument("--private-lobbies", action="store_true", help="opt in for this package")
    options = parser.parse_args(args)
    try:
        archive = build(options.out, options.botwarfare_src, private_lobbies=options.private_lobbies)
    except BuildError as error:
        print(f"build failed: {error}", file=sys.stderr)
        return 1
    print(f"built {archive}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
