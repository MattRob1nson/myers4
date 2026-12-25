"""The allowlisted map pool from shared/maps.json."""

import json
import re
from dataclasses import dataclass
from pathlib import Path

MAP_ID = re.compile(r"mp_[a-z_]{1,32}")


@dataclass(frozen=True)
class MapPool:
    ids: tuple[str, ...]  # canonical order
    names: dict[str, str]
    fallback: str

    def name(self, map_id: str | None) -> str:
        if map_id is None:
            return "unknown"
        return self.names.get(map_id, "unknown")


def default_maps_path() -> Path:
    repo = Path(__file__).resolve().parents[2] / "shared" / "maps.json"
    return repo if repo.is_file() else Path(__file__).resolve().parent / "maps.json"


def load_maps(path: Path) -> MapPool:
    """Raise ValueError if the file is unreadable or malformed."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        names = {str(m["id"]): str(m["name"]) for m in data["maps"]}
        ids = tuple(str(m["id"]) for m in data["maps"])
        fallback = str(data["fallback"])
    except (OSError, KeyError, TypeError, json.JSONDecodeError) as exc:
        raise ValueError("map list is unreadable or malformed") from exc
    if not ids or len(names) != len(ids) or fallback not in names:
        raise ValueError("map list is empty, has duplicates or lacks its fallback")
    if not all(MAP_ID.fullmatch(i) for i in ids):
        raise ValueError("map list contains an invalid id")
    return MapPool(ids, names, fallback)
