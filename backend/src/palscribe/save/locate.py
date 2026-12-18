"""Find Palworld worlds on disk."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def default_save_root() -> Path:
    override = os.environ.get("PALSCRIBE_SAVE_ROOT")
    if override:
        return Path(override)
    return Path(os.environ.get("LOCALAPPDATA", "")) / "Pal" / "Saved" / "SaveGames"


@dataclass(frozen=True)
class WorldPath:
    steam_id: str
    world_id: str
    path: Path

    @property
    def level(self) -> Path:
        return self.path / "Level.sav"

    @property
    def global_pal_storage(self) -> Path:
        return self.path.parent / "GlobalPalStorage.sav"

    def mtime(self) -> float:
        return self.level.stat().st_mtime


def find_worlds(root: Path | None = None) -> list[WorldPath]:
    """All world folders (those containing Level.sav), newest first."""
    root = root or default_save_root()
    worlds: list[WorldPath] = []
    if not root.is_dir():
        return worlds
    for account in root.iterdir():
        if not account.is_dir():
            continue
        for world in account.iterdir():
            if (world / "Level.sav").is_file():
                worlds.append(WorldPath(account.name, world.name, world))
    worlds.sort(key=lambda w: w.mtime(), reverse=True)
    return worlds
