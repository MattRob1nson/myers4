import hashlib
import importlib.util
import json
import re
import subprocess
import zipfile
from pathlib import Path
from types import ModuleType

import pytest

REPO = Path(__file__).resolve().parents[1]
MAPS = [m["id"] for m in json.loads((REPO / "shared" / "maps.json").read_text())["maps"]]


def load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "build_mod", REPO / "mod" / "build" / "build_mod.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fake_botwarfare(build: ModuleType, root: Path, extra: tuple[str, ...] = ()) -> str:
    """A local git repository with placeholder files where Bot Warfare has its own."""
    names = [*build.BW_SCRIPTS, *(f"scriptdata/waypoints/{m}_wp.csv" for m in MAPS), *extra]
    for name in names:
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("init()\n{\n}\n" if name.endswith(".gsc") else "0\n")
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    for args in (["init", "-q"], ["add", "."], [*identity, "commit", "-qm", "x"]):
        subprocess.run(["git", *args], cwd=root, check=True)
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=root, check=True, capture_output=True, text=True
    )
    return head.stdout.strip()


@pytest.fixture
def built(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[ModuleType, Path, Path]:
    build = load()
    source = tmp_path / "bw"
    source.mkdir()
    monkeypatch.setattr(build, "BW_COMMIT", fake_botwarfare(build, source))
    monkeypatch.setattr(build, "lint", lambda folder: None)
    out = tmp_path / "dist"
    assert build.main(["--out", str(out), "--botwarfare-src", str(source)]) == 0
    return build, out, source


def test_folder_layout_and_manifest(built: tuple[ModuleType, Path, Path]) -> None:
    build, out, _ = built
    folder = out / "_codxe" / "mods" / "myers4"
    assert (folder / "scriptdata" / "botnames.txt").read_bytes() == b"[BOT] Mike Myers\n"
    assert "allow_private_lobbies=0\n" in (folder / "config" / "myers4.cfg").read_text()
    assert (folder / "description.txt").read_text() == "Myers4\n"
    assert (folder / "mod.cfg").read_bytes() == (REPO / "mod/myers4/mod.cfg").read_bytes()
    assert len(list((folder / "scriptdata" / "waypoints").iterdir())) == 16
    assert not (folder / "maps" / "mp" / "bots" / "_menu.gsc").exists()
    lines = (folder / "MANIFEST.sha256").read_text().splitlines()
    names = [line.split("  ")[1] for line in lines]
    assert names == sorted(names)
    on_disk = [p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()]
    assert sorted(on_disk) == sorted([*names, "MANIFEST.sha256"])
    digest, name = lines[0].split("  ")
    assert hashlib.sha256((folder / name).read_bytes()).hexdigest() == digest
    assert build.verify(folder) == []


def test_zip_is_deterministic(built: tuple[ModuleType, Path, Path]) -> None:
    build, out, source = built
    (archive,) = out.glob("myers4-*.zip")
    first = archive.read_bytes()
    build.build(out, source)
    assert archive.read_bytes() == first
    with zipfile.ZipFile(archive) as handle:
        names = handle.namelist()
    assert names == sorted(names)
    assert all(n.startswith("_codxe/mods/myers4/") for n in names)


def test_verify_reports_changes(built: tuple[ModuleType, Path, Path]) -> None:
    build, out, _ = built
    folder = out / "_codxe" / "mods" / "myers4"
    (folder / "io").mkdir()
    (folder / "io" / "status0.txt").write_text("x")
    assert build.main(["verify", str(folder)]) == 0
    (folder / "description.txt").write_text("changed")
    (folder / "CREDITS.txt").unlink()
    (folder / "extra.gsc").write_text("x")
    assert sorted(build.verify(folder)) == [
        "changed description.txt",
        "missing CREDITS.txt",
        "unexpected extra.gsc",
    ]
    assert build.main(["verify", str(folder)]) == 1


def test_wrong_commit_is_refused(tmp_path: Path) -> None:
    build = load()
    fake_botwarfare(build, tmp_path)
    with pytest.raises(build.BuildError):
        build.build(tmp_path / "out", tmp_path)


def test_collision_with_our_files_is_refused() -> None:
    build = load()
    with pytest.raises(build.BuildError, match="overwrite"):
        build.merge({"maps/mp/a.gsc": b"1"}, {"maps/mp/A.gsc": b"2"})

def test_private_lobby_package_has_verified_opt_in(
    built: tuple[ModuleType, Path, Path],
) -> None:
    build, out, source = built
    assert build.main(["--out", str(out), "--botwarfare-src", str(source), "--private-lobbies"]) == 0
    folder = out / "_codxe" / "mods" / "myers4"
    assert "allow_private_lobbies=1\n" in (folder / "config" / "myers4.cfg").read_text()
    assert build.verify(folder) == []
    (archive,) = out.glob("myers4-*.zip")
    with zipfile.ZipFile(archive) as handle:
        assert b"allow_private_lobbies=1\n" in handle.read("_codxe/mods/myers4/config/myers4.cfg")
    assert "allow_private_lobbies=0\n" in (REPO / "mod" / "config" / "myers4.cfg").read_text()


def test_lobby_preset_is_shipped_and_only_sets_gameplay_dvars(
    built: tuple[ModuleType, Path, Path],
) -> None:
    build, out, _ = built
    folder = out / "_codxe" / "mods" / "myers4"
    lines = [
        line.split()
        for line in (folder / "mod.cfg").read_text().splitlines()
        if line.strip() and not line.startswith("//")
    ]
    # Exact allowlist: no map selection, automatic start, archived settings or session flags.
    expected = {
        "ui_gametype": "war",
        "g_gametype": "war",
        "scr_oldschool": "1",
        "scr_player_maxhealth": "1",
        "scr_war_scorelimit": "0",
        "scr_war_timelimit": "0",
        "scr_war_roundlimit": "1",
        "scr_war_numlives": "0",
        "scr_game_allowkillcam": "0",
        "scr_game_hardpoints": "0",
        "scr_teambalance": "0",
        "scr_team_fftype": "0",
    }
    assert all(len(line) == 3 and line[0] == "set" for line in lines)
    assert len(lines) == len(expected)
    assert {line[1]: line[2] for line in lines} == expected

    # Keep pre-map defaults and in-game enforcement in sync.
    main = (REPO / "mod/myers4/maps/mp/myers4/_main.gsc").read_text()
    rules = main.split("setRuleDvars()\n{", 1)[1].split("}", 1)[0]
    runtime = dict(re.findall(r'setdvar\( "([^"]+)", (\d+) \);', rules))
    assert runtime == {
        name: value
        for name, value in expected.items()
        if name not in ("ui_gametype", "g_gametype", "scr_oldschool")
    }
    assert 'setdvar( "scr_oldschool", 1 );' in main
    assert "oldschool=1\n" in (folder / "config/myers4.cfg").read_text()
    assert "mod.cfg" in (folder / "MANIFEST.sha256").read_text()
    (archive,) = out.glob("myers4-*.zip")
    with zipfile.ZipFile(archive) as handle:
        assert handle.read("_codxe/mods/myers4/mod.cfg") == (folder / "mod.cfg").read_bytes()
    assert build.verify(folder) == []
