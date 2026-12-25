from tools.release_tag import next_tag


def test_first_build_resets_each_day() -> None:
    assert next_tag("2026-12-25", "") == "2026-12-25-1"
    assert next_tag("2026-12-26", "abc\trefs/tags/2026-12-25-9") == "2026-12-26-1"


def test_next_tag_uses_numeric_max() -> None:
    refs = "\n".join(f"abc\trefs/tags/2026-12-25-{i}" for i in (1, 9, 10, 3))
    assert next_tag("2026-12-25", refs) == "2026-12-25-11"


def test_other_tags_are_ignored() -> None:
    refs = "abc\trefs/tags/v1.0.0\nabc\trefs/tags/2026-12-25-2-test"
    assert next_tag("2026-12-25", refs) == "2026-12-25-1"
