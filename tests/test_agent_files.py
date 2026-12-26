"""Status/command files, configuration and persisted state."""

from pathlib import Path

import pytest
from myers4_agent.config import ConfigError, load
from myers4_agent.hostfiles import (
    StatusTracker,
    clean_name,
    parse_status,
    render_command,
    snapshot_json,
)
from myers4_agent.state import State

FIXTURES = Path(__file__).resolve().parents[1] / "shared" / "fixtures"
HUNT = (FIXTURES / "status_hunt.txt").read_bytes()


def env(**overrides: str) -> dict[str, str]:
    values = {
        "HOST_ID": "home-rgh",
        "CONTROLLER_URL": "https://controller.example",
        "AGENT_TOKEN": "test-token-value",
        "CONSOLE_HOST": "192.168.1.20",
        "MOD_PATH": "Hdd:\\Games\\CoD4\\_codxe\\mods\\myers4",
        **overrides,
    }
    return {f"MYERS4_{key}": value for key, value in values.items()}


def test_parse_fixture() -> None:
    status = parse_status(HUNT)
    assert status is not None
    assert (status.boot_id, status.sequence, status.phase) == ("b48213377", 1042, "HUNT")
    assert [p.name for p in status.players] == ["Player One", "Second|Player", "Third"]
    assert status.events[1].payload == {"map_id": "mp_crash", "human_count": 3, "bot_count": 0}
    assert status.acks[0].state == "accepted"
    snapshot = snapshot_json(status, "home-rgh", "2026-12-25T10:00:00Z")
    assert snapshot["next_map"] is None and snapshot["health_detail"] == ""


@pytest.mark.parametrize(
    "data",
    [
        b"",
        HUNT[: len(HUNT) // 2],
        HUNT.replace(b"end=1042", b"end=1041"),
        HUNT.replace(b"M4STATUS=1", b"M4STATUS=2"),
        HUNT.replace(b"map=mp_crash", b"map=mp_evil"),
        HUNT.replace(b"phase=HUNT\n", b""),
    ],
)
def test_torn_or_invalid_is_ignored(data: bytes) -> None:
    assert parse_status(data) is None


def test_xbox_text_mode_crlf_status() -> None:
    # The real CoD Xe r351 TU4 engine emitted CRLF status records in
    # Xenia run 51985399536, artifact 17927481370.
    guest = HUNT.replace(b"\n", b"\r\n")
    assert parse_status(guest) == parse_status(HUNT)
    assert parse_status(guest.replace(b"end=1042", b"end=1041")) is None
    assert parse_status(guest[: len(guest) // 2]) is None


def test_unknown_keys_and_bad_event_lines_are_tolerated() -> None:
    data = HUNT.replace(b"mode=myers4", b"mode=myers4\nfuture=1\nev=x|bad")
    status = parse_status(data)
    assert status is not None and len(status.events) == 2


def test_names_are_cleaned() -> None:
    assert clean_name("^1Re^^22d\x01\x7f" + "x" * 40) == ("Red" + "x" * 40)[:32]


def test_command_matches_fixture_and_rejects_injection() -> None:
    command = {
        "command_id": "c_19",
        "boot_id": "b48213377",
        "match_id": "b48213377-7",
        "type": "set_next_map",
        "arguments": {"map_id": "mp_strike"},
    }
    assert render_command(command) == (FIXTURES / "cmd_set_next_map.txt").read_bytes()
    for bad in ({"command_id": "a\nb"}, {"match_id": "x\n"}, {"arguments": {"map_id": "q"}}):
        with pytest.raises(ValueError):
            render_command({**command, **bad})


def test_tracker_ignores_baseline_and_follows_boot_change() -> None:
    old = parse_status(HUNT)
    newer = parse_status(HUNT.replace(b"1042", b"1043"))
    reboot = parse_status(HUNT.replace(b"b48213377", b"b9").replace(b"1042", b"2"))
    assert old and newer and reboot
    tracker = StatusTracker()
    assert tracker.update({0: old, 1: old}) is None
    assert tracker.update({0: old, 1: newer}) is newer
    assert tracker.update({0: old, 1: newer}) is None
    assert tracker.update({0: reboot, 1: newer}) is reboot


def test_config_defaults() -> None:
    config = load(env())
    assert (config.console_port, config.poll_seconds, config.sync_seconds) == (730, 2, 3)
    assert not config.relaunch_enabled
    assert "test-token-value" not in repr(config)
    assert load(env(CONTROLLER_URL="http://127.0.0.1:8080")).controller_url


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("CONSOLE_HOST", "8.8.8.8"),
        ("CONSOLE_HOST", "203.0.113.7"),
        ("CONSOLE_HOST", "0.0.0.0"),
        ("CONSOLE_HOST", "xbox.local"),
        ("CONTROLLER_URL", "http://controller.example"),
        ("CONTROLLER_URL", "https://user:pw@controller.example"),
        ("MOD_PATH", 'Hdd:\\a"b'),
        ("MOD_PATH", "Hdd:\\a\\..\\b"),
        ("MOD_PATH", "Hdd:\\a\r\nmagicboot"),
        ("TITLE_PATH", "Hdd:\\other.xex"),
        ("SYNC_SECONDS", "1"),
        ("HOST_ID", "Bad Host"),
        ("RELAUNCH_ENABLED", "true"),
    ],
)
def test_config_refusals_name_the_variable_not_the_value(name: str, value: str) -> None:
    with pytest.raises(ConfigError) as error:
        load(env(**{name: value}))
    assert "MYERS4_" in str(error.value) and value not in str(error.value).split()


def test_state_persists_dedupes_and_is_bounded(tmp_path: Path) -> None:
    state = State(tmp_path)
    for number in range(205):
        state.add_event({"event_id": f"b1-e{number}"})
    state.add_event({"event_id": "b1-e204"})
    assert len(state.events) == 200 and state.dropped_events == 5
    state.accepted(["b1-e204"], [])
    state.save()
    before = state.path.stat().st_mtime_ns
    state.save()
    assert state.path.stat().st_mtime_ns == before

    restarted = State(tmp_path)
    assert len(restarted.events) == 199 and restarted.dropped_events == 5
    restarted.add_event({"event_id": "b1-e204"})  # accepted earlier: not queued again
    assert len(restarted.events) == 199


def test_damaged_state_is_set_aside(tmp_path: Path) -> None:
    (tmp_path / "state.json").write_text("{half")
    assert State(tmp_path).events == []
    assert (tmp_path / "state.json.bad").exists()
