"""Find Palworld worlds on disk."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def standard_save_root() -> Path:
    """Where the Steam version of Palworld keeps saves on Windows."""
    return Path(os.environ.get("LOCALAPPDATA", "")) / "Pal" / "Saved" / "SaveGames"


def default_save_root() -> Path:
    """PALSCRIBE_SAVE_ROOT, else the folder chosen in the app, else the standard Steam folder."""
    override = os.environ.get("PALSCRIBE_SAVE_ROOT")
    if override:
        return Path(override)
    from palscribe.store import Store

    chosen = (Store().get("settings") or {}).get("save_root")
    if chosen:
        return Path(chosen)
    return standard_save_root()


@dataclass(frozen=True)
class WorldPath:
    steam_id: str
    world_id: str
    path: Path
    shared: bool = False  # a copy received from a friend through the relay (see palscribe.sharing)

    @property
    def level(self) -> Path:
        return self.path / "Level.sav"

    @property
    def global_pal_storage(self) -> Path:
        return self.path.parent / "GlobalPalStorage.sav"

    def mtime(self) -> float:
        return self.level.stat().st_mtime


def find_worlds(root: Path | None = None) -> list[WorldPath]:
    """All world folders (those containing Level.sav), newest first.

    `root` may be the SaveGames folder (account/world/Level.sav), one account
    folder (world/Level.sav) or a single world folder (Level.sav), so any of
    them works when the user picks a folder by hand.
    """
    root = root or default_save_root()
    worlds: list[WorldPath] = []
    try:
        if not root.is_dir():
            return worlds
        if (root / "Level.sav").is_file():
            return [WorldPath(root.parent.name, root.name, root)]
        for child in root.iterdir():
            if not child.is_dir():
                continue
            if (child / "Level.sav").is_file():
                worlds.append(WorldPath(root.name, child.name, child))
                continue
            for world in child.iterdir():
                if world.is_dir() and (world / "Level.sav").is_file():
                    worlds.append(WorldPath(child.name, world.name, world))
    except OSError:  # unplugged drive, no permission...
        return worlds
    worlds.sort(key=lambda w: w.mtime(), reverse=True)
    return worlds


def shared_root() -> Path:
    """Where worlds received from friends are unpacked: one folder per share."""
    from palscribe.history import data_dir

    return data_dir() / "shared"


def all_worlds() -> list[WorldPath]:
    """Local worlds plus worlds friends share with this PC, newest first.

    A local world wins if the same world id is also shared (e.g. you added your
    own share code).
    """
    local = find_worlds()
    ids = {w.world_id for w in local}
    shared = [
        WorldPath(w.steam_id, w.world_id, w.path, shared=True)
        for w in find_worlds(shared_root())
        if w.world_id not in ids
    ]
    worlds = local + shared
    worlds.sort(key=lambda w: w.mtime(), reverse=True)
    return worlds
