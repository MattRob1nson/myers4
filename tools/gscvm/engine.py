"""A simulated CoD4 server around the interpreter: players, files, HUD, maps and builtins.

It runs the real mod scripts against a model of the engine built from public evidence (CoD Xe
r351 sources and observed stock behaviour). Passing here is not proof of behaviour on a console.
"""

from __future__ import annotations

import json
import random
from collections.abc import MutableMapping
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar

from gscvm import parser as ast
from gscvm.builtins_impl import BuiltinMixin, ScriptFile
from gscvm.vm import (
    FRAME_MS,
    GArray,
    GscError,
    GStruct,
    Interpreter,
    Thread,
    Value,
    Vec,
)

BUILTINS_FILE = Path(__file__).with_name("builtins.json")
CALLBACKS = "maps\\mp\\gametypes\\_callbacksetup"
MAX_CLIENTS = 18
MAX_FILE_HANDLES = 8


@dataclass
class Weapon:
    clip: int = 30
    stock: int = 90


class Player(GStruct):
    """A client. Script fields are attributes; the names in `_own` are engine-side state."""

    _own: ClassVar[frozenset[str]] = GStruct._own | {
        "entnum",
        "weapons",
        "current_weapon",
        "client_dvars",
        "messages",
        "controls_frozen",
        "move_speed_scale",
        "engine",
    }
    readonly: ClassVar[frozenset[str]] = frozenset({"name", "isbot", "pers"})

    def __init__(self, engine: Engine, name: str, bot: bool, entnum: int) -> None:
        super().__init__()
        self.engine = engine
        self.entnum = entnum
        self.fields.update(name=name, isbot=int(bot))
        self.reset(keep_pers=False)

    def reset(self, keep_pers: bool) -> None:
        """Drop all script state, as a level load does."""
        kept = {k: self.fields[k] for k in ("name", "isbot", "pers") if k in self.fields}
        pers = kept.get("pers") if keep_pers else None
        self.fields = {
            "name": kept["name"],
            "isbot": kept["isbot"],
            "pers": GArray() if pers is None else pers,
            "health": 0,
            "maxhealth": 100,
            "score": 0,
            "deaths": 0,
            "kills": 0,
            "assists": 0,
            "sessionstate": "spectator",
            "sessionteam": "none",
            "statusicon": "",
            "headicon": "",
            "origin": Vec(),
            "angles": Vec(),
        }
        self.listeners = {}
        self.weapons: dict[str, Weapon] = {}
        self.current_weapon = "none"
        self.client_dvars: dict[str, str] = {}
        self.messages: list[str] = []
        self.controls_frozen = False
        self.move_speed_scale = 1.0

    def check_field(self, name: str, value: Value) -> None:
        super().check_field(name, value)
        allowed = {
            "sessionstate": ("playing", "dead", "spectator", "intermission"),
            "sessionteam": ("allies", "axis", "spectator", "none"),
        }.get(name)
        if allowed and value not in allowed:
            raise GscError(f"'{value}' is not a valid {name}")

    def __repr__(self) -> str:
        return f"<Player {self.entnum} {self.fields['name']!r}>"


class HudElem(GStruct):
    _own: ClassVar[frozenset[str]] = GStruct._own | {"owner", "team", "text", "value", "timer"}

    def __init__(self, owner: Player | None = None, team: str | None = None) -> None:
        super().__init__()
        self.owner, self.team = owner, team
        self.text = ""
        self.value: float | None = None
        self.timer: float | None = None


class Engine(BuiltinMixin):
    """One game process. `frame()` advances 50 ms.

    `dvars_store`, if given, is the dict that backs the dvars (share it to model one process
    across engines); `dvars` are initial values written into it. `files` is the virtual mod
    folder used by the fs_* functions.
    """

    def __init__(
        self,
        roots: list[Path],
        *,
        mapname: str = "mp_crash",
        dvars: dict[str, str] | None = None,
        files: MutableMapping[str, str] | None = None,
        dvars_store: dict[str, str] | None = None,
    ) -> None:
        self.dvars: dict[str, str] = {} if dvars_store is None else dvars_store
        self.dvars.setdefault("g_gametype", "war")
        self.dvars["mapname"] = mapname
        self.dvars.update({k.lower(): str(v) for k, v in (dvars or {}).items()})
        self.files: MutableMapping[str, str] = {} if files is None else files
        self.paths = self._index_scripts(roots)
        self.scripts: dict[str, ast.Script] = {}
        data = json.loads(BUILTINS_FILE.read_text())
        self.known_builtins: set[str] = set(data["builtins"])
        self.vm = Interpreter(self.load, self.builtin)
        self.rng = random.Random(0)  # noqa: S311  (reproducible simulation)

        self.players: list[Player] = []
        self.hudelems: list[HudElem] = []
        self.entities: list[GStruct] = []
        self.console: list[str] = []
        self.prints: list[str] = []
        self.calls: list[tuple[str, tuple[Value, ...]]] = []
        self.levels_loaded: list[str] = []
        self.handles: dict[int, ScriptFile] = {}
        self.game_end_time = 0
        # Test switches.
        self.addtestclient_fails = False
        self.bots_survive_map = False
        self.map_change_fails = False

        self._pending_begin: list[Player] = []
        self._pending_kicks: list[Player] = []
        self._pending_map: str | None = None
        self._pending_restart: bool | None = None

    # --- scripts -----------------------------------------------------------

    @staticmethod
    def _index_scripts(roots: list[Path]) -> dict[str, Path]:
        paths: dict[str, Path] = {}
        for root in roots:
            for file in sorted(Path(root).rglob("*")):
                if file.suffix.lower() == ".gsc" and file.is_file():
                    key = "\\".join(file.relative_to(root).with_suffix("").parts).lower()
                    paths.setdefault(key, file)
        return paths

    def load(self, module: str) -> ast.Script | None:
        script = self.scripts.get(module)
        if script is None and module in self.paths:
            script = self.scripts[module] = ast.parse_file(self.paths[module])
        return script

    @staticmethod
    def _module(path: str) -> str:
        return path.replace("/", "\\").lower().removesuffix(".gsc")

    # --- state -------------------------------------------------------------

    @property
    def time_ms(self) -> int:
        return self.vm.time_ms

    @property
    def level(self) -> GStruct:
        return self.vm.level

    @property
    def game(self) -> GArray:
        return self.vm.game

    # --- running -----------------------------------------------------------

    def thread(self, path: str, func: str, *args: Value, self_: Value = None) -> Thread:
        """Start `path::func` as a thread on `self_` (default: level)."""
        ref = self.vm.resolve(self._module(path), self._module(path), func.lower())
        return self.vm.spawn(ref, self.level if self_ is None else self_, list(args))

    def call(self, path: str, func: str, *args: Value, self_: Value = None) -> Value:
        """Run `path::func` to completion or its first wait; return its value if finished."""
        return self.thread(path, func, *args, self_=self_).result

    def _callback(self, name: str, self_obj: Value, *args: Value) -> None:
        self.vm.spawn(self.vm.resolve(CALLBACKS, CALLBACKS, name.lower()), self_obj, list(args))

    def start_level(self) -> None:
        """Run the gametype's main() and CodeCallback_StartGameType."""
        self.levels_loaded.append(self.dvars["mapname"])
        gametype = "maps\\mp\\gametypes\\" + self.dvars["g_gametype"].lower()
        self.vm.spawn(self.vm.resolve(gametype, gametype, "main"), self.level, [])
        self._callback("CodeCallback_StartGameType", self.level)

    def frame(self) -> None:
        begins, self._pending_begin = self._pending_begin, []
        kicks, self._pending_kicks = self._pending_kicks, []
        for player in kicks:
            self.disconnect(player)
        if self._pending_map is not None or self._pending_restart is not None:
            self._reload()
            begins = []
        for player in begins:
            if player in self.players:
                self.vm.notify(player, "begin", [])
        self.vm.run_frame()

    def run(self, seconds: float) -> None:
        for _ in range(round(seconds * 1000 / FRAME_MS)):
            self.frame()

    def _reload(self) -> None:
        new_map, self._pending_map = self._pending_map, None
        preserve, self._pending_restart = bool(self._pending_restart), None
        if new_map is not None:
            preserve = False
            self.dvars["mapname"] = new_map
        self.vm.kill_all()
        self.handles.clear()
        self.hudelems.clear()
        self.entities.clear()
        self.vm.level = GStruct()
        self.vm.anim = GStruct()
        if not preserve:
            self.vm.game = GArray()
        self.game_end_time = 0
        if new_map is not None and not self.bots_survive_map:
            for bot in [p for p in self.players if p.isbot]:
                bot.removed = True
                self.players.remove(bot)
        for player in self.players:
            player.reset(keep_pers=preserve)
        self.start_level()
        for player in self.players:
            self._callback("CodeCallback_PlayerConnect", player)
            self._pending_begin.append(player)

    # --- players -----------------------------------------------------------

    def connect(self, name: str, *, bot: bool = False, entnum: int | None = None) -> Player:
        """Connect a client; "begin" is notified on the next frame. Entnum 0 is the host."""
        used = {p.entnum for p in self.players}
        if entnum is None:
            free = (n for n in range(1 if bot else 0, MAX_CLIENTS) if n not in used)
            entnum = next(free, None)
        if entnum is None or entnum in used:
            raise GscError("no free client slot")
        player = Player(self, name, bot, entnum)
        self.players.append(player)
        self._callback("CodeCallback_PlayerConnect", player)
        self._pending_begin.append(player)
        return player

    def disconnect(self, player: Player) -> None:
        if player not in self.players:
            return
        self.players.remove(player)
        self._callback("CodeCallback_PlayerDisconnect", player)
        player.removed = True

    def damage(
        self,
        victim: Player,
        attacker: Player | None,
        means: str,
        amount: int = 135,
        weapon: str = "beretta_mp",
    ) -> None:
        """Deal damage through CodeCallback_PlayerDamage. Only live players can be damaged."""
        if victim.removed or victim.sessionstate != "playing" or victim.health <= 0:
            return
        self._callback(
            "CodeCallback_PlayerDamage",
            victim,
            attacker,
            attacker,
            amount,
            0,
            means,
            weapon,
            victim.origin,
            Vec(),
            "none",
            0,
        )

    def kill(self, victim: Player, attacker: Player | None, means: str) -> None:
        """Kill outright through CodeCallback_PlayerKilled, skipping the damage callback."""
        self._die(victim, attacker, attacker, 100000, means, "none", Vec(), "none", 0)

    def _die(
        self,
        victim: Player,
        inflictor: Value,
        attacker: Value,
        damage: int,
        means: str,
        weapon: str,
        direction: Value,
        hitloc: str,
        offset: int,
    ) -> None:
        victim.health = 0
        self.vm.notify(victim, "death", [])
        self._callback(
            "CodeCallback_PlayerKilled",
            victim,
            inflictor,
            attacker,
            damage,
            means,
            weapon,
            direction,
            hitloc,
            offset,
            0,
        )

    def exec(self, command: str) -> None:
        self.console.append(command)
        words = command.split()
        if len(words) == 2 and words[0].lower() in ("map", "devmap") and not self.map_change_fails:
            self._pending_map = words[1].strip('"')
        # Simulate command dispatch only, not the Xbox private-session
        # implementation. Hardware acceptance is a separate required test.
        elif words == ["map_rotate"] and not self.map_change_fails:
            rotation = self.dvars.get("sv_maprotationcurrent", "").split()
            if len(rotation) == 2 and rotation[0] == "map":
                self._pending_map = rotation[1]
