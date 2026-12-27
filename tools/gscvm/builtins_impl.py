"""Script builtins. Method builtins receive the object they were called on as `obj`.

Only names listed in builtins.json exist. A listed builtin that is not implemented here does
nothing, returns undefined and is recorded in `engine.calls`.
"""

from __future__ import annotations

import math
import random
import re
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from gscvm.vm import GArray, GscError, GStruct, Value, Vec, to_string

if TYPE_CHECKING:
    from gscvm.engine import Engine, HudElem, Player

Impl = Callable[[Any, Value, list[Value]], Value]

_NUMBER = re.compile(r"\s*[-+]?(\d+\.?\d*|\.\d+)")
_FUNCTIONS: dict[str, Impl] = {}


def builtin(*names: str) -> Callable[[Impl], Impl]:
    def register(function: Impl) -> Impl:
        for name in names:
            _FUNCTIONS[name] = function
        return function

    return register


def _number(text: str) -> float:
    match = _NUMBER.match(text)
    return float(match[0]) if match else 0.0


def _player(obj: Value) -> Player:
    from gscvm.engine import Player

    if not isinstance(obj, Player) or obj.removed:
        raise GscError("builtin needs a player")
    return obj


def _entity(obj: Value) -> GStruct:
    if not isinstance(obj, GStruct) or obj.removed:
        raise GscError("builtin needs an entity")
    return obj


class BuiltinMixin:
    known_builtins: set[str]
    calls: list[tuple[str, tuple[Value, ...]]]

    def builtin(self, name: str) -> Callable[[Value, list[Value]], Value] | None:
        if name not in self.known_builtins:
            return None
        function = _FUNCTIONS.get(name)
        if function is not None:
            return lambda obj, args: function(self, obj, args)

        def no_op(obj: Value, args: list[Value]) -> Value:
            self.calls.append((name, tuple(args)))
            return None

        return no_op


def implemented() -> set[str]:
    return set(_FUNCTIONS)


# --- dvars, time, output -----------------------------------------------------


@builtin("getdvar")
def _getdvar(e: Engine, obj: Value, a: list[Value]) -> Value:
    return e.dvars.get(a[0].lower(), "")


@builtin("getdvarint")
def _getdvarint(e: Engine, obj: Value, a: list[Value]) -> Value:
    return int(_number(e.dvars.get(a[0].lower(), "")))


@builtin("getdvarfloat")
def _getdvarfloat(e: Engine, obj: Value, a: list[Value]) -> Value:
    return _number(e.dvars.get(a[0].lower(), ""))


@builtin("setdvar")
def _setdvar(e: Engine, obj: Value, a: list[Value]) -> Value:
    e.dvars[a[0].lower()] = to_string(a[1])
    return None


@builtin("makedvarserverinfo")
def _makedvarserverinfo(e: Engine, obj: Value, a: list[Value]) -> Value:
    if len(a) > 1:
        e.dvars.setdefault(a[0].lower(), to_string(a[1]))
    return None


@builtin("gettime")
def _gettime(e: Engine, obj: Value, a: list[Value]) -> Value:
    return e.time_ms


@builtin("setgameendtime")
def _setgameendtime(e: Engine, obj: Value, a: list[Value]) -> Value:
    e.game_end_time = int(a[0])
    return None


def _message(e: Engine, obj: Value, a: list[Value]) -> Value:
    text = "".join(to_string(x) for x in a)
    e.prints.append(text)
    if obj is not None:
        _player(obj).messages.append(text)
    return None


for _name in ("iprintln", "iprintlnbold", "println", "logprint", "announcement"):
    _FUNCTIONS[_name] = _message


@builtin("exec")
def _exec(e: Engine, obj: Value, a: list[Value]) -> Value:
    e.exec(a[0])
    return None


@builtin("map")
def _map(e: Engine, obj: Value, a: list[Value]) -> Value:
    e.script_map(a[0], a[1])
    return None


@builtin("map_restart")
def _map_restart(e: Engine, obj: Value, a: list[Value]) -> Value:
    preserve = bool(a[0]) if a else False
    e.calls.append(("map_restart", tuple(a)))
    e._pending_restart = preserve
    return None


# --- types, strings, numbers -------------------------------------------------


@builtin("isdefined")
def _isdefined(e: Engine, obj: Value, a: list[Value]) -> Value:
    value = a[0] if a else None
    return int(value is not None and not (isinstance(value, GStruct) and value.removed))


@builtin("isstring")
def _isstring(e: Engine, obj: Value, a: list[Value]) -> Value:
    return int(isinstance(a[0], str))


@builtin("isarray")
def _isarray(e: Engine, obj: Value, a: list[Value]) -> Value:
    return int(isinstance(a[0], GArray))


@builtin("isplayer")
def _isplayer(e: Engine, obj: Value, a: list[Value]) -> Value:
    return int(a[0] in e.players if isinstance(a[0], GStruct) else 0)


@builtin("isalive")
def _isalive(e: Engine, obj: Value, a: list[Value]) -> Value:
    target = a[0]
    alive = isinstance(target, GStruct) and not target.removed
    return int(alive and target.fields.get("health", 0) > 0)


@builtin("int")
def _int(e: Engine, obj: Value, a: list[Value]) -> Value:
    return int(_number(a[0])) if isinstance(a[0], str) else int(a[0])


@builtin("float")
def _float(e: Engine, obj: Value, a: list[Value]) -> Value:
    return _number(a[0]) if isinstance(a[0], str) else float(a[0])


@builtin("tolower")
def _tolower(e: Engine, obj: Value, a: list[Value]) -> Value:
    return to_string(a[0]).lower()


@builtin("getsubstr")
def _getsubstr(e: Engine, obj: Value, a: list[Value]) -> Value:
    text, start = a[0], a[1]
    end = a[2] if len(a) > 2 else len(text)
    if start < 0 or end < start:
        raise GscError("getsubstr: bad range")
    return str(text[start:end])


@builtin("strtok")
def _strtok(e: Engine, obj: Value, a: list[Value]) -> Value:
    pattern = "[" + re.escape(a[1]) + "]"
    parts = [p for p in re.split(pattern, a[0]) if p]
    return GArray(enumerate(parts))


@builtin("issubstr")
def _issubstr(e: Engine, obj: Value, a: list[Value]) -> Value:
    return int(a[1] in a[0])


@builtin("randomint")
def _randomint(e: Engine, obj: Value, a: list[Value]) -> Value:
    if a[0] <= 0:
        raise GscError("RandomInt parm must be positive integer")
    return e.rng.randrange(a[0])


@builtin("randomintrange")
def _randomintrange(e: Engine, obj: Value, a: list[Value]) -> Value:
    if a[1] <= a[0]:
        raise GscError("RandomIntRange range must be positive")
    return e.rng.randrange(a[0], a[1])


@builtin("randomfloat")
def _randomfloat(e: Engine, obj: Value, a: list[Value]) -> Value:
    return random.Random.random(e.rng) * a[0]


@builtin("randomfloatrange")
def _randomfloatrange(e: Engine, obj: Value, a: list[Value]) -> Value:
    return e.rng.uniform(a[0], a[1])


def _register_math(name: str, function: Callable[..., Value]) -> None:
    _FUNCTIONS[name] = lambda e, obj, a: function(*a)


_register_math("abs", abs)
_register_math("min", min)
_register_math("max", max)
_register_math("floor", math.floor)
_register_math("ceil", math.ceil)
_register_math("sqrt", math.sqrt)
_register_math("sin", lambda x: math.sin(math.radians(x)))
_register_math("cos", lambda x: math.cos(math.radians(x)))
_register_math("acos", lambda x: math.degrees(math.acos(x)))


# --- vectors -----------------------------------------------------------------


@builtin("distance")
def _distance(e: Engine, obj: Value, a: list[Value]) -> Value:
    return math.dist(a[0], a[1])


@builtin("distancesquared")
def _distancesquared(e: Engine, obj: Value, a: list[Value]) -> Value:
    return math.dist(a[0], a[1]) ** 2


@builtin("length")
def _length(e: Engine, obj: Value, a: list[Value]) -> Value:
    return math.hypot(*a[0])


@builtin("lengthsquared")
def _lengthsquared(e: Engine, obj: Value, a: list[Value]) -> Value:
    return math.hypot(*a[0]) ** 2


@builtin("closer")
def _closer(e: Engine, obj: Value, a: list[Value]) -> Value:
    return int(math.dist(a[0], a[1]) < math.dist(a[0], a[2]))


@builtin("vectordot")
def _vectordot(e: Engine, obj: Value, a: list[Value]) -> Value:
    return sum(x * y for x, y in zip(a[0], a[1], strict=True))


@builtin("vectornormalize")
def _vectornormalize(e: Engine, obj: Value, a: list[Value]) -> Value:
    size = math.hypot(*a[0])
    return Vec(*(c / size for c in a[0])) if size else Vec()


@builtin("vectortoangles")
def _vectortoangles(e: Engine, obj: Value, a: list[Value]) -> Value:
    x, y, z = a[0]
    yaw = math.degrees(math.atan2(y, x)) % 360
    pitch = -math.degrees(math.atan2(z, math.hypot(x, y))) % 360
    return Vec(pitch, yaw, 0)


@builtin("anglestoforward")
def _anglestoforward(e: Engine, obj: Value, a: list[Value]) -> Value:
    pitch, yaw = math.radians(a[0][0]), math.radians(a[0][1])
    cos = math.cos(pitch)
    return Vec(cos * math.cos(yaw), cos * math.sin(yaw), -math.sin(pitch))


@builtin("anglestoup")
def _anglestoup(e: Engine, obj: Value, a: list[Value]) -> Value:
    pitch, yaw = math.radians(a[0][0]), math.radians(a[0][1])
    sin = math.sin(pitch)
    return Vec(sin * math.cos(yaw), sin * math.sin(yaw), math.cos(pitch))


# --- entities ----------------------------------------------------------------


@builtin("spawnstruct")
def _spawnstruct(e: Engine, obj: Value, a: list[Value]) -> Value:
    return GStruct()


@builtin("spawn")
def _spawn(e: Engine, obj: Value, a: list[Value]) -> Value:
    if obj is None:  # spawn(classname, origin, ...) creates an entity
        entity = GStruct()
        entity.classname = a[0]
        entity.origin = a[1] if len(a) > 1 else Vec()
        entity.angles = Vec()
        e.entities.append(entity)
        return entity
    player = _player(obj)  # self spawn(origin, angles)
    player.origin, player.angles = a[0], a[1]
    player.health = player.maxhealth
    return None


@builtin("delete")
def _delete(e: Engine, obj: Value, a: list[Value]) -> Value:
    entity = _entity(obj)
    entity.removed = True
    if entity in e.entities:
        e.entities.remove(entity)
    return None


@builtin("getentarray")
def _getentarray(e: Engine, obj: Value, a: list[Value]) -> Value:
    if not a:
        return GArray(enumerate(e.entities))
    value, key = a[0], a[1]
    if value == "player" and key == "classname":
        return GArray(enumerate(e.players))
    found = [x for x in e.entities if x.fields.get(key.lower()) == value]
    return GArray(enumerate(found))


@builtin("getent")
def _getent(e: Engine, obj: Value, a: list[Value]) -> Value:
    found = [x for x in e.entities if x.fields.get(a[1].lower()) == a[0]]
    return found[0] if found else None


@builtin("getentitynumber")
def _getentitynumber(e: Engine, obj: Value, a: list[Value]) -> Value:
    return _player(obj).entnum


@builtin("getguid", "getxuid")
def _getguid(e: Engine, obj: Value, a: list[Value]) -> Value:
    return ""


@builtin("setorigin")
def _setorigin(e: Engine, obj: Value, a: list[Value]) -> Value:
    _entity(obj).origin = a[0]
    return None


@builtin("setplayerangles")
def _setplayerangles(e: Engine, obj: Value, a: list[Value]) -> Value:
    _player(obj).angles = a[0]
    return None


@builtin("getplayerangles")
def _getplayerangles(e: Engine, obj: Value, a: list[Value]) -> Value:
    return _player(obj).angles


@builtin("getorigin")
def _getorigin(e: Engine, obj: Value, a: list[Value]) -> Value:
    return _entity(obj).origin


@builtin("freezecontrols")
def _freezecontrols(e: Engine, obj: Value, a: list[Value]) -> Value:
    _player(obj).controls_frozen = bool(a[0])
    return None


@builtin("setmovespeedscale")
def _setmovespeedscale(e: Engine, obj: Value, a: list[Value]) -> Value:
    _player(obj).move_speed_scale = float(a[0])
    return None


@builtin("setclientdvar", "setclientdvars")
def _setclientdvar(e: Engine, obj: Value, a: list[Value]) -> Value:
    player = _player(obj)
    for name, value in zip(a[::2], a[1::2], strict=True):
        player.client_dvars[name.lower()] = to_string(value)
    return None


@builtin("getstance")
def _getstance(e: Engine, obj: Value, a: list[Value]) -> Value:
    return "stand"


@builtin("isonground")
def _isonground(e: Engine, obj: Value, a: list[Value]) -> Value:
    return 1


for _name in (
    "ismantling",
    "isonladder",
    "usebuttonpressed",
    "attackbuttonpressed",
    "adsbuttonpressed",
    "meleebuttonpressed",
    "fragbuttonpressed",
    "secondaryoffhandbuttonpressed",
):
    _FUNCTIONS[_name] = lambda e, obj, a: 0


@builtin("suicide")
def _suicide(e: Engine, obj: Value, a: list[Value]) -> Value:
    player = _player(obj)
    if player.health > 0:
        e._die(player, player, player, 100000, "MOD_SUICIDE", "none", Vec(), "none", 0)
    return None


@builtin("finishplayerdamage")
def _finishplayerdamage(e: Engine, obj: Value, a: list[Value]) -> Value:
    player = _player(obj)
    inflictor, attacker, damage, _flags, means, weapon, _point, direction, hitloc, offset = a
    if player.health <= 0:
        return None
    player.health = max(0, player.health - int(damage))
    if player.health <= 0:
        e._die(player, inflictor, attacker, damage, means, weapon, direction, hitloc, offset)
    return None


@builtin("addtestclient")
def _addtestclient(e: Engine, obj: Value, a: list[Value]) -> Value:
    if e.addtestclient_fails or len(e.players) >= 18:
        return None
    if a:
        name = a[0]
    else:
        lines = e.files.get("scriptdata/botnames.txt", "").split("\n")
        name = lines[0] or f"bot{len(e.players)}"
    return e.connect(name, bot=True)


@builtin("kick")
def _kick(e: Engine, obj: Value, a: list[Value]) -> Value:
    e._pending_kicks.extend(p for p in e.players if p.entnum == a[0])
    return None


# --- weapons -----------------------------------------------------------------


@builtin("giveweapon")
def _giveweapon(e: Engine, obj: Value, a: list[Value]) -> Value:
    from gscvm.engine import Weapon

    _player(obj).weapons.setdefault(a[0], Weapon())
    return None


@builtin("takeweapon")
def _takeweapon(e: Engine, obj: Value, a: list[Value]) -> Value:
    player = _player(obj)
    player.weapons.pop(a[0], None)
    if player.current_weapon == a[0]:
        player.current_weapon = "none"
    return None


@builtin("takeallweapons")
def _takeallweapons(e: Engine, obj: Value, a: list[Value]) -> Value:
    player = _player(obj)
    player.weapons.clear()
    player.current_weapon = "none"
    return None


def _set_ammo(attribute: str) -> Impl:
    def set_ammo(e: Engine, obj: Value, a: list[Value]) -> Value:
        weapon = _player(obj).weapons.get(a[0])
        if weapon:
            setattr(weapon, attribute, int(a[1]))
        return None

    return set_ammo


def _get_ammo(attribute: str) -> Impl:
    def get_ammo(e: Engine, obj: Value, a: list[Value]) -> Value:
        weapon = _player(obj).weapons.get(a[0])
        return getattr(weapon, attribute) if weapon else 0

    return get_ammo


_FUNCTIONS["setweaponammoclip"] = _set_ammo("clip")
_FUNCTIONS["setweaponammostock"] = _set_ammo("stock")
_FUNCTIONS["getweaponammoclip"] = _get_ammo("clip")
_FUNCTIONS["getweaponammostock"] = _get_ammo("stock")


@builtin("getweaponslist", "getweaponslistprimaries")
def _getweaponslist(e: Engine, obj: Value, a: list[Value]) -> Value:
    return GArray(enumerate(_player(obj).weapons))


@builtin("weaponclass")
def _weaponclass(e: Engine, obj: Value, a: list[Value]) -> Value:
    # Stock weapon types used by the simulation fixtures, not an engine asset database.
    classes = {"skorpion_mp": "smg", "m16_mp": "rifle", "m249saw_mp": "mg",
               "beretta_mp": "pistol", "frag_grenade_mp": "grenade"}
    return classes.get(a[0], "")


@builtin("getcurrentweapon")
def _getcurrentweapon(e: Engine, obj: Value, a: list[Value]) -> Value:
    return _player(obj).current_weapon


@builtin("hasweapon")
def _hasweapon(e: Engine, obj: Value, a: list[Value]) -> Value:
    return int(a[0] in _player(obj).weapons)


@builtin("switchtoweapon", "setspawnweapon")
def _switchtoweapon(e: Engine, obj: Value, a: list[Value]) -> Value:
    player = _player(obj)
    if a[0] in player.weapons:
        player.current_weapon = a[0]
    return None


@builtin("givemaxammo")
def _givemaxammo(e: Engine, obj: Value, a: list[Value]) -> Value:
    weapon = _player(obj).weapons.get(a[0])
    if weapon:
        weapon.clip, weapon.stock = 30, 90
    return None


# --- HUD ---------------------------------------------------------------------


def _new_elem(e: Engine, owner: Player | None, team: str | None) -> HudElem:
    from gscvm.engine import HudElem

    elem = HudElem(owner, team)
    elem.fields.update(x=0, y=0, alpha=1, sort=0, fontscale=1)
    e.hudelems.append(elem)
    return elem


@builtin("newhudelem")
def _newhudelem(e: Engine, obj: Value, a: list[Value]) -> Value:
    return _new_elem(e, None, None)


@builtin("newclienthudelem")
def _newclienthudelem(e: Engine, obj: Value, a: list[Value]) -> Value:
    return _new_elem(e, _player(a[0]), None)


@builtin("newteamhudelem")
def _newteamhudelem(e: Engine, obj: Value, a: list[Value]) -> Value:
    return _new_elem(e, None, a[0])


def _elem(obj: Value) -> HudElem:
    from gscvm.engine import HudElem

    if not isinstance(obj, HudElem) or obj.removed:
        raise GscError("not a hud element")
    return obj


@builtin("settext")
def _settext(e: Engine, obj: Value, a: list[Value]) -> Value:
    _elem(obj).text = "".join(to_string(x) for x in a)
    return None


@builtin("setvalue")
def _setvalue(e: Engine, obj: Value, a: list[Value]) -> Value:
    _elem(obj).value = a[0]
    return None


@builtin("settimer", "settenthstimer")
def _settimer(e: Engine, obj: Value, a: list[Value]) -> Value:
    _elem(obj).timer = a[0]
    return None


@builtin("destroy")
def _destroy(e: Engine, obj: Value, a: list[Value]) -> Value:
    elem = _elem(obj)
    elem.removed = True
    e.hudelems.remove(elem)
    return None


# --- script files (CoD Xe) ---------------------------------------------------


class ScriptFile:
    """An open fs_* handle."""

    def __init__(self, key: str, mode: str, content: str) -> None:
        self.key, self.mode = key, mode
        self.lines = content.split("\n")
        if self.lines[-1] == "":
            self.lines.pop()
        self.position = 0


def _file_key(e: Engine, name: str) -> str:
    """The mod folder is case-insensitive; keep the spelling that is already there."""
    wanted = name.replace("\\", "/")
    return next((k for k in e.files if k.lower() == wanted.lower()), wanted)


def _handle(e: Engine, number: int) -> ScriptFile:
    if not 1 <= number <= 8 or number not in e.handles:
        raise GscError("invalid filehandle")
    return e.handles[number]


@builtin("fs_testfile")
def _fs_testfile(e: Engine, obj: Value, a: list[Value]) -> Value:
    return int(_file_key(e, a[0]) in e.files)


@builtin("fs_fopen")
def _fs_fopen(e: Engine, obj: Value, a: list[Value]) -> Value:
    name, mode = a[0], a[1].lower()
    if mode not in ("read", "write", "append"):
        raise GscError("fs_fopen: invalid mode")
    free = next((n for n in range(1, 9) if n not in e.handles), None)
    if free is None:
        raise GscError("fs_fopen: exceeded maximum open file handles")
    key = _file_key(e, name)
    if mode == "read" and key not in e.files:
        return 0
    if mode == "write":
        e.files[key] = ""
    elif mode == "append":
        e.files.setdefault(key, "")
    e.handles[free] = ScriptFile(key, mode, e.files[key])
    return free


@builtin("fs_fclose")
def _fs_fclose(e: Engine, obj: Value, a: list[Value]) -> Value:
    if not 1 <= a[0] <= 8:
        raise GscError("fs_fclose: invalid filehandle")
    e.handles.pop(a[0], None)
    return None


@builtin("fs_readline")
def _fs_readline(e: Engine, obj: Value, a: list[Value]) -> Value:
    file = _handle(e, a[0])
    if file.mode != "read" or file.position >= len(file.lines):
        return None
    file.position += 1
    return file.lines[file.position - 1]


@builtin("fs_writeline")
def _fs_writeline(e: Engine, obj: Value, a: list[Value]) -> Value:
    file = _handle(e, a[0])
    if file.mode == "read":
        return 0
    e.files[file.key] = e.files.get(file.key, "") + to_string(a[1]) + "\n"
    return 1
