import sqlite3
from pathlib import Path

import pytest
from myers4_service import store, views
from myers4_service.__main__ import main
from myers4_service.config import ConfigError, load_config
from test_service_support import POOL, TOKEN, Rig

BASE = {
    "MYERS4_HOST_ID": "home-rgh",
    "MYERS4_AGENT_TOKENS": TOKEN,
    "MYERS4_DISCORD_ENABLED": "false",
}


def test_defaults_and_rotation_tokens() -> None:
    config = load_config(BASE | {"MYERS4_AGENT_TOKENS": f"{TOKEN},{TOKEN[::-1]}"})
    assert config.listen_host == "127.0.0.1" and len(config.agent_tokens) == 2
    assert TOKEN not in repr(config)


@pytest.mark.parametrize(
    "name,value",
    [
        ("MYERS4_AGENT_TOKENS", "short"),
        ("MYERS4_AGENT_TOKENS", "a" * 40),
        ("MYERS4_AGENT_TOKENS", "replace-me-with-a-long-random-token-value"),
        ("MYERS4_HOST_ID", "Bad Host"),
        ("MYERS4_LISTEN_HOST", "0.0.0.0"),
        ("MYERS4_LISTEN_PORT", "70000"),
        ("MYERS4_TLS_CERT", "/only/the-cert"),
        ("MYERS4_DISCORD_ENABLED", "true"),
        ("MYERS4_ADMIN_USER_IDS", "abc-secret"),
    ],
)
def test_refusals_name_variable_not_value(name: str, value: str) -> None:
    with pytest.raises(ConfigError) as caught:
        load_config(BASE | {name: value})
    message = str(caught.value)
    assert "MYERS4_" in message
    if name in ("MYERS4_AGENT_TOKENS", "MYERS4_ADMIN_USER_IDS"):
        assert value not in message


def test_check_config_and_backup_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for key, value in (BASE | {"MYERS4_DB_PATH": str(tmp_path / "live.db")}).items():
        monkeypatch.setenv(key, value)
    assert main(["--check-config"]) == 0
    assert main(["--backup", str(tmp_path / "copy.db")]) == 1  # nothing to back up yet
    rig = Rig(tmp_path / "live.db")
    rig.sync(rig.snap())
    assert main(["--backup", str(tmp_path / "copy.db")]) == 0
    copy = sqlite3.connect(tmp_path / "copy.db")
    assert copy.execute("SELECT COUNT(*) FROM polls").fetchone()[0] == 1
    copy.close()
    assert main(["--backup", str(tmp_path / "live.db")]) == 1
    monkeypatch.setenv("MYERS4_AGENT_TOKENS", "short")
    assert main(["--check-config"]) == 2
    assert "short" not in capsys.readouterr().err


def test_migration_from_empty_and_older(tmp_path: Path) -> None:
    path = tmp_path / "db"
    old = sqlite3.connect(path)
    for statement in store.MIGRATIONS[0]:
        old.execute(statement)
    old.execute("INSERT INTO meta VALUES ('kept', 'yes')")
    old.execute("PRAGMA user_version=1")
    old.commit()
    old.close()
    migrated = store.Store(path)
    assert migrated.get_meta("kept") == "yes"
    assert migrated.db.execute("PRAGMA user_version").fetchone()[0] == len(store.MIGRATIONS)
    migrated.audit(0, "a", "b", "c")
    migrated.db.execute("PRAGMA user_version=99")
    migrated.close()
    with pytest.raises(RuntimeError):
        store.Store(path)


def test_views_escape_and_label_stale(tmp_path: Path) -> None:
    hostile = "@everyone <@1> **x** `y` http://a.b"
    cleaned = views.escape(hostile)
    assert "@everyone" not in cleaned and "<@1" not in cleaned and "://" not in cleaned
    assert "**" not in cleaned

    rig = Rig(tmp_path / "db")
    rig.sync(
        rig.snap(
            player_roles=[
                {"name": "@here_*", "role": "human", "alive": True, "is_bot": False},
                {"name": "[BOT] Mike Myers", "role": "hunter", "alive": True, "is_bot": True},
            ]
        )
    )
    text = views.players_text(rig.core.players_view())
    assert text.startswith("Live") and "@here" not in text
    assert r"\[BOT\] Mike Myers: Mike Myers" in text
    rig.clock.now += 20
    status = rig.core.status_view()
    for rendered in (
        views.status_text(status, POOL),
        views.players_text(status),
        views.rotation_text(rig.core.rotation_view(), POOL),
    ):
        assert rendered.startswith("STALE") and "20 s ago" in rendered
    assert "STALE since <t:" in views.poll_text(status.poll, status, POOL)
    assert "Xbox Live is claimed" in views.HELP_TEXT


def test_pure_helpers() -> None:
    value = views.custom_id("b1-2", "mp_crash")
    assert views.parse_custom_id(value) == ("b1-2", "mp_crash")
    assert views.parse_custom_id(value + "x;") is None
    assert views.is_admin(5, set(), frozenset({5}), frozenset())
    assert views.is_admin(6, {9}, frozenset(), frozenset({9}))
    assert not views.is_admin(6, {8}, frozenset({5}), frozenset({9}))
    assert views.may_vote(set(), None) and not views.may_vote({1}, 2)
