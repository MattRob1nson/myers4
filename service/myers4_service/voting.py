"""Pure map-vote rules. `last_played` maps a map id to a larger number the later it was played."""

from collections.abc import Collection, Mapping, Sequence


def _by_age(
    maps: Sequence[str], order: Sequence[str], last_played: Mapping[str, float]
) -> list[str]:
    """Least recently played first, never played before anything, then canonical order."""
    return sorted(maps, key=lambda m: (last_played.get(m, float("-inf")), order.index(m)))


def choose_candidates(
    order: Sequence[str],
    current: str | None,
    recent: Collection[str],
    last_played: Mapping[str, float],
    count: int,
) -> list[str]:
    others = [m for m in order if m != current]
    fresh = [m for m in others if m not in recent]
    return _by_age(fresh if len(fresh) >= count else others, order, last_played)[:count]


def tally(
    candidates: Sequence[str],
    votes: Sequence[str],
    order: Sequence[str],
    last_played: Mapping[str, float],
    fallback: str,
) -> str:
    valid = [m for m in candidates if m in order]
    if not valid:
        return fallback
    counts = {m: list(votes).count(m) for m in valid}
    best = max(counts.values())
    return _by_age([m for m in valid if counts[m] == best], order, last_played)[0]
