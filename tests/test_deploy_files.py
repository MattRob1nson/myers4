"""Example settings match the code, units are valid, and documentation links resolve."""

import re
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest
from myers4_agent import config as agent_config
from myers4_service import config as service_config

REPO = Path(__file__).resolve().parents[1]
DEPLOY = REPO / "deploy"
EXAMPLES = {
    "controller": DEPLOY / "controller" / "myers4-controller.env.example",
    "agent": DEPLOY / "agent" / "myers4-agent.env.example",
}
SOURCES = {
    "controller": REPO / "service" / "myers4_service" / "config.py",
    "agent": REPO / "agent" / "myers4_agent" / "config.py",
}
# The first argument of each config helper is the variable name without its prefix.
READS = re.compile(r'\b(?:env\.\w+|get|number)\(\s*"([A-Z_]+)"')
SETTING = re.compile(r"^#?(MYERS4_[A-Z_]+)=(.*)$", re.MULTILINE)


def example(role: str) -> dict[str, str]:
    """Uncommented settings only, unquoted as systemd would."""
    lines = EXAMPLES[role].read_text().splitlines()
    pairs = (line.split("=", 1) for line in lines if line.startswith("MYERS4_"))
    return {name: value.strip("'") for name, value in pairs}


@pytest.mark.parametrize("role", EXAMPLES)
def test_example_lists_exactly_the_variables_read(role: str) -> None:
    listed = [name for name, _ in SETTING.findall(EXAMPLES[role].read_text())]
    read = {f"MYERS4_{name}" for name in READS.findall(SOURCES[role].read_text())}
    assert len(listed) == len(set(listed))
    assert set(listed) == read


def test_controller_example_must_be_filled_in() -> None:
    values = example("controller")
    with pytest.raises(service_config.ConfigError):
        service_config.load_config(values)
    values.update(
        MYERS4_AGENT_TOKENS="Qm7rT2vX9kLpA4sD8fGhJ3nB6cVzW1yE0uIo",
        MYERS4_DISCORD_TOKEN="Zp4nK8wQ2eRtY6uIoP1aSdF5gHjK9lZxC3vB",
        MYERS4_GUILD_ID="1",
        MYERS4_CHANNEL_ID="2",
    )
    assert service_config.load_config(values).listen_host == "127.0.0.1"


def test_agent_example_must_be_filled_in() -> None:
    load: Callable[[dict[str, str]], agent_config.Config] = agent_config.load
    values = example("agent")
    with pytest.raises(agent_config.ConfigError):
        load(values)
    values.update(
        MYERS4_CONTROLLER_URL="https://myers4.example.com",
        MYERS4_AGENT_TOKEN="Qm7rT2vX9kLpA4sD8fGhJ3nB6cVzW1yE0uIo",
        MYERS4_CONSOLE_HOST="127.0.0.1",
        MYERS4_MOD_PATH="Hdd:\\Games\\CoD4\\_codxe\\mods\\myers4",
    )
    assert load(values).relaunch_enabled is False


@pytest.mark.parametrize("path", [*EXAMPLES.values(), REPO / ".env.example"], ids=lambda p: p.name)
def test_examples_hold_no_secrets_or_addresses(path: Path) -> None:
    text = path.read_text()
    assert set(re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", text)) <= {"127.0.0.1"}
    for name, value in SETTING.findall(text):
        if "TOKEN" in name or name.endswith(("_ID", "_IDS")) and name != "MYERS4_HOST_ID":
            assert value == "", name


@pytest.mark.skipif(shutil.which("systemd-analyze") is None, reason="no systemd-analyze")
def test_units_verify(tmp_path: Path) -> None:
    units = [*DEPLOY.rglob("*.service"), *DEPLOY.rglob("*.timer")]
    assert len(units) == 4
    for unit in units:
        # Installed programs do not exist here, so point the commands at one that does.
        text = re.sub(r"^(Exec\w+)=.*$", r"\1=/bin/true", unit.read_text(), flags=re.MULTILINE)
        text = re.sub(r"^WorkingDirectory=.*$", "WorkingDirectory=/", text, flags=re.MULTILINE)
        (tmp_path / unit.name).write_text(text)
    result = subprocess.run(
        ["systemd-analyze", "verify", "--man=no", *(str(tmp_path / u.name) for u in units)],
        capture_output=True,
        text=True,
    )
    ours = [line for line in result.stderr.splitlines() if "myers4" in line]
    assert result.returncode == 0 and not ours, result.stderr


def anchors(path: Path) -> set[str]:
    headings = re.findall(r"^#{1,6} +(.+)$", path.read_text(), flags=re.MULTILINE)
    return {re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-") for h in headings}


@pytest.mark.parametrize(
    "document", [REPO / "README.md", *sorted((REPO / "docs").glob("*.md"))], ids=lambda p: p.name
)
def test_internal_links_resolve(document: Path) -> None:
    for link in re.findall(r"\[[^\]]*\]\(([^)\s]+)\)", document.read_text()):
        if "://" in link:
            continue
        target, _, anchor = link.partition("#")
        path = (document.parent / target).resolve() if target else document
        assert path.exists(), f"{document.name}: {link}"
        if anchor:
            assert anchor in anchors(path), f"{document.name}: {link}"


def test_readme_contains_release_setup_and_validation() -> None:
    readme = (REPO / "README.md").read_text()
    for section in (
        "## 3. Install CoD Xe on the Xbox 360",
        "## 4. Download the ready-to-install Myers4 package",
        "## 5. Install and configure Myers4",
        "## 7. Validate stock-console compatibility",
        "## 9. Troubleshooting",
    ):
        assert section in readme
    assert "/releases/latest" in readme
    assert "SHA256SUMS.txt" in readme
    assert "allow_private_lobbies=1" in readme
