"""History: a compact snapshot of each world every time the game saves.

Snapshots live in a local SQLite file per world under `PALSCRIBE_DATA_DIR`
(default `~/.palscribe/history/`). They hold save-derived personal data, so they are
never written inside the repository.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import zlib
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel

from palscribe.model.models import World


def data_dir() -> Path:
    root = os.environ.get("PALSCRIBE_DATA_DIR")
    return Path(root) if root else Path.home() / ".palscribe"


class PlayerPoint(BaseModel):
    uid: str
    name: str | None
    level: int
    pal_count: int
    paldeck_captured: int


class SnapshotSummary(BaseModel):
    id: int
    saved_at: datetime
    in_game_day: int | None
    pal_count: int
    egg_count: int
    players: list[PlayerPoint]


class PalChange(BaseModel):
    instance_id: str
    species: str
    owner_uid: str | None
    level: int
    previous_level: int | None = None


class Changes(BaseModel):
    since: SnapshotSummary
    until: SnapshotSummary
    new_pals: list[PalChange]
    gone_pals: list[PalChange]
    leveled_pals: list[PalChange]


def _compact(world: World) -> dict:
    return {
        "pals": {p.instance_id: [p.species, p.level, p.owner_uid] for p in world.pals},
    }


class History:
    def __init__(self, root: Path | None = None):
        self.root = (root or data_dir()) / "history"
        self._lock = threading.Lock()

    @contextmanager
    def _db(self, world_id: str) -> Iterator[sqlite3.Connection]:
        """Open (and create) the world's database; commit and close afterwards."""
        self.root.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(self.root / f"{world_id}.sqlite")
        con.execute(
            """create table if not exists snapshots (
                id integer primary key,
                saved_at real unique,
                in_game_day integer,
                pal_count integer,
                egg_count integer,
                players text,
                data blob
            )"""
        )
        try:
            yield con
            con.commit()
        finally:
            con.close()

    def record(self, world: World) -> None:
        """Store a snapshot of `world` unless this save version is already stored."""
        players = [
            PlayerPoint(
                uid=p.uid, name=p.name, level=p.level, pal_count=p.pal_count,
                paldeck_captured=p.paldeck.captured_species,
            ).model_dump()
            for p in world.players
        ]
        blob = zlib.compress(json.dumps(_compact(world)).encode())
        with self._lock, self._db(world.id) as con:
            con.execute(
                "insert or ignore into snapshots (saved_at, in_game_day, pal_count, egg_count, players, data)"
                " values (?, ?, ?, ?, ?, ?)",
                (world.last_saved.timestamp(), world.in_game_day, len(world.pals), len(world.eggs),
                 json.dumps(players), blob),
            )

    def snapshots(self, world_id: str) -> list[SnapshotSummary]:
        with self._lock, self._db(world_id) as con:
            rows = con.execute(
                "select id, saved_at, in_game_day, pal_count, egg_count, players from snapshots order by saved_at"
            ).fetchall()
        return [self._summary(r) for r in rows]

    @staticmethod
    def _summary(r) -> SnapshotSummary:
        return SnapshotSummary(
            id=r[0], saved_at=datetime.fromtimestamp(r[1], tz=timezone.utc), in_game_day=r[2],
            pal_count=r[3], egg_count=r[4], players=[PlayerPoint(**p) for p in json.loads(r[5])],
        )

    def changes(self, world_id: str, since_id: int | None = None, until_id: int | None = None) -> Changes | None:
        """Pals caught/bred, released and levelled between two snapshots (default: the last two)."""
        with self._lock, self._db(world_id) as con:
            rows = con.execute(
                "select id, saved_at, in_game_day, pal_count, egg_count, players, data from snapshots order by saved_at"
            ).fetchall()
        if len(rows) < 2:
            return None
        by_id = {r[0]: r for r in rows}
        until = by_id.get(until_id) if until_id else rows[-1]
        since = by_id.get(since_id) if since_id else rows[rows.index(until) - 1] if rows.index(until) > 0 else None
        if not until or not since:
            return None
        a = json.loads(zlib.decompress(since[6]))["pals"]
        b = json.loads(zlib.decompress(until[6]))["pals"]

        def change(iid: str, row: list, prev: list | None = None) -> PalChange:
            return PalChange(
                instance_id=iid, species=row[0], level=row[1], owner_uid=row[2],
                previous_level=prev[1] if prev else None,
            )

        return Changes(
            since=self._summary(since),
            until=self._summary(until),
            new_pals=[change(i, r) for i, r in b.items() if i not in a],
            gone_pals=[change(i, r) for i, r in a.items() if i not in b],
            leveled_pals=[change(i, r, a[i]) for i, r in b.items() if i in a and r[1] > a[i][1]],
        )
