"""Installers against a throwaway root (MYERS4_ROOT): no root rights or system changes needed."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
DEPLOY = REPO / "deploy"
SCRIPTS = sorted(DEPLOY.rglob("*.sh"))
ROLES = ("controller", "agent")

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="bash is not available")


def run(script: str, root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "MYERS4_ROOT": str(root)}
    return subprocess.run(
        ["bash", str(DEPLOY / script), *args],
        env=env,
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        timeout=60,
    )


def package_dir(app: Path, role: str) -> Path:
    if role == "controller":
        return app / "current" / "myers4_service"
    return app / "current" / "agent" / "myers4_agent"


def tree(root: Path) -> list[str]:
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*"))


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: p.relative_to(REPO).as_posix())
def test_shell_syntax(script: Path) -> None:
    shell = "sh" if script.read_text().startswith("#!/bin/sh") else "bash"
    subprocess.run([shell, "-n", str(script)], check=True)


@pytest.mark.parametrize("role", ROLES)
def test_dry_run_changes_nothing(role: str, tmp_path: Path) -> None:
    result = run(f"{role}/install.sh", tmp_path, "--dry-run")
    assert result.returncode == 0, result.stderr
    assert "would run:" in result.stdout
    assert tree(tmp_path) == []

    assert run(f"{role}/install.sh", tmp_path, "--yes").returncode == 0
    before = tree(tmp_path)
    result = run(f"{role}/uninstall.sh", tmp_path, "--dry-run", "--purge")
    assert result.returncode == 0, result.stderr
    assert tree(tmp_path) == before


@pytest.mark.parametrize("role", ROLES)
def test_install_upgrade_uninstall(role: str, tmp_path: Path) -> None:
    bystander = tmp_path / "etc" / "myers4" / "not-ours.txt"
    bystander.parent.mkdir(parents=True)
    bystander.write_text("keep")

    result = run(f"{role}/install.sh", tmp_path, "--yes")
    assert result.returncode == 0, result.stderr
    app = tmp_path / "opt" / "myers4" / role
    env_file = tmp_path / "etc" / "myers4" / f"{role}.env"
    assert env_file.stat().st_mode & 0o777 == 0o600
    assert package_dir(app, role).is_dir()
    first = os.readlink(app / "current")

    env_file.write_text("MYERS4_HOST_ID=edited\n")
    result = run(f"{role}/install.sh", tmp_path, "--yes")
    assert result.returncode == 0, result.stderr
    assert env_file.read_text() == "MYERS4_HOST_ID=edited\n"
    assert os.readlink(app / "current") != first
    assert (app / first).is_dir(), "the old release must stay for rollback"

    assert run(f"{role}/uninstall.sh", tmp_path, "--yes").returncode == 0
    assert not app.exists() and env_file.exists() and bystander.exists()

    result = run(f"{role}/uninstall.sh", tmp_path, "--yes", "--purge")
    assert result.returncode == 0, result.stderr
    assert not env_file.exists()
    assert bystander.read_text() == "keep"
    assert not list((tmp_path / "etc" / "systemd" / "system").iterdir())


@pytest.mark.parametrize("role", ROLES)
def test_installed_package_runs_outside_the_source_folder(role: str, tmp_path: Path) -> None:
    assert run(f"{role}/install.sh", tmp_path, "--yes").returncode == 0
    package = package_dir(tmp_path / "opt" / "myers4" / role, role)
    result = subprocess.run(
        [sys.executable, "-m", package.name, "--help"],
        cwd=package.parent,
        env={"PYTHONPATH": str(package.parent), "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("role", ROLES)
def test_refuses_without_confirmation(role: str, tmp_path: Path) -> None:
    result = run(f"{role}/install.sh", tmp_path)
    assert result.returncode != 0
    assert tree(tmp_path) == []


@pytest.mark.parametrize("role", ROLES)
def test_refuses_what_it_did_not_install(role: str, tmp_path: Path) -> None:
    foreign = tmp_path / "opt" / "myers4" / role / "somebody-elses-file"
    foreign.parent.mkdir(parents=True)
    foreign.write_text("x")
    assert run(f"{role}/uninstall.sh", tmp_path, "--yes").returncode != 0
    assert run(f"{role}/install.sh", tmp_path, "--yes").returncode != 0
    assert foreign.exists()


def test_env_loader_keeps_quoted_backslashes(tmp_path: Path) -> None:
    env_file = tmp_path / "x.env"
    env_file.write_text("# c\nMYERS4_MOD_PATH='Hdd:\\Games\\$(false)'\nMYERS4_HOST_ID=a-b\n")
    script = 'set -eu; . "$1"; load_env "$2"; printf "%s|%s" "$MYERS4_MOD_PATH" "$MYERS4_HOST_ID"'
    result = subprocess.run(
        ["bash", "-c", script, "sh", str(DEPLOY / "lib.sh"), str(env_file)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout == "Hdd:\\Games\\$(false)|a-b"


def test_report_leaves_out_secrets(tmp_path: Path) -> None:
    root, bin_dir = tmp_path / "root", tmp_path / "bin"
    (root / "etc/myers4").mkdir(parents=True)
    bin_dir.mkdir()
    old, new, discord = "old-token-" + "a" * 30, "new-token-" + "b" * 30, "discord-" + "c" * 40
    (root / "etc/myers4/controller.marker").write_text("user_created=0\n")
    (root / "etc/myers4/controller.env").write_text(
        f"MYERS4_AGENT_TOKENS={new},{old}\nMYERS4_DISCORD_TOKEN='{discord}'\n"
    )
    journal = bin_dir / "journalctl"
    journal.write_text(f"#!/bin/sh\necho 'log {old} {new} {discord} end'\n")
    journal.chmod(0o755)
    out = tmp_path / "report.txt"
    env = {**os.environ, "MYERS4_ROOT": str(root), "PATH": f"{bin_dir}:{os.environ['PATH']}"}
    result = subprocess.run(
        ["bash", str(DEPLOY / "report.sh"), str(out)], env=env, capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
    text = out.read_text()
    assert "log [removed] [removed] [removed] end" in text
    assert not any(secret in text for secret in (old, new, discord))
    assert out.stat().st_mode & 0o077 == 0
