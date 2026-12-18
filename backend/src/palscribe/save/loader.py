"""Load a whole world (Level, players, storage, meta, options) into raw dicts.

Files are copied to a temp folder first, so a game that is writing an autosave
never sees us holding its files. Results are cached by Level.sav mtime.
"""

from __future__ import annotations

import shutil
import tempfile
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from palscribe.save.gvas import parse_gvas
from palscribe.save.locate import WorldPath
from palscribe.save.sav import read_sav


@dataclass
class RawWorld:
    world: WorldPath
    mtime: float
    level: dict[str, Any]
    meta: dict[str, Any] | None
    options: dict[str, Any] | None
    players: dict[str, dict[str, Any]] = field(default_factory=dict)  # file stem -> props
    dps: dict[str, dict[str, Any]] = field(default_factory=dict)  # file stem (player) -> props
    global_storage: dict[str, Any] | None = None


def _parse(path: Path) -> dict[str, Any]:
    return parse_gvas(read_sav(path))["properties"]


def _parse_optional(path: Path) -> dict[str, Any] | None:
    return _parse(path) if path.is_file() else None


def load_world(world: WorldPath) -> RawWorld:
    mtime = world.mtime()
    with tempfile.TemporaryDirectory(prefix="palscribe-") as tmp:
        snap = Path(tmp) / world.world_id
        shutil.copytree(world.path, snap, ignore=shutil.ignore_patterns("backup"))
        gps_copy = None
        if world.global_pal_storage.is_file():
            gps_copy = Path(tmp) / "GlobalPalStorage.sav"
            shutil.copy2(world.global_pal_storage, gps_copy)

        raw = RawWorld(
            world=world,
            mtime=mtime,
            level=_parse(snap / "Level.sav"),
            meta=_parse_optional(snap / "LevelMeta.sav"),
            options=_parse_optional(snap / "WorldOption.sav"),
            global_storage=_parse(gps_copy) if gps_copy else None,
        )
        players_dir = snap / "Players"
        if players_dir.is_dir():
            for f in sorted(players_dir.glob("*.sav")):
                if f.stem.endswith("_dps"):
                    raw.dps[f.stem.removesuffix("_dps")] = _parse(f)
                else:
                    raw.players[f.stem] = _parse(f)
    return raw


class WorldCache:
    """Keeps the last parsed copy of each world; reparses when Level.sav changes."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cache: dict[str, Any] = {}

    def get(self, world: WorldPath, build) -> Any:
        """Return build(load_world(world)), cached until the save's mtime changes."""
        key = str(world.path)
        with self._lock:
            mtime = world.mtime()
            hit = self._cache.get(key)
            if hit and hit[0] == mtime:
                return hit[1]
            raw = load_world(world)
            value = build(raw)
            self._cache[key] = (raw.mtime, value)
            return value

    def is_loaded(self, world: WorldPath) -> bool:
        """Whether this world has been parsed before (so it's worth re-parsing on change)."""
        return str(world.path) in self._cache
