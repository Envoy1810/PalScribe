"""Items the players own: inventories, key items, base chests and guild chests.

`ItemContainerSaveData` holds every item container in the world, including thousands of
unopened treasure chests and fishing spots. Only these count as owned:
- a player's inventory (`CommonContainerId`) and key items (`EssentialContainerId`),
  linked from `Players/<uid>.sav` `InventoryInfo`;
- containers of buildings at a base: a map object whose `Model` RawData names a base
  camp at bytes 32..48 (`base_camp_id_belong_to`), and whose `ItemContainer` module's
  RawData starts with the container id;
- guild chests: containers whose `BelongInfo.GroupId` is set.

Each slot's RawData (1.0) is `i32 slot index, i32 count, FString item id, ...`.
Everything here is read leniently: a slot or container that doesn't parse is skipped.
"""

from __future__ import annotations

import struct
from collections import defaultdict
from typing import Any

from palworld_save_tools.archive import UUID as PalUUID

from .extract import v
from .models import ItemStack, Player

ZERO = "00000000-0000-0000-0000-000000000000"
MAX_ID = 256


def decode_slot(raw: Any) -> tuple[str, int] | None:
    """One slot's (item id, count), or None for an empty or unreadable slot."""
    try:
        b = bytes(raw)
        if len(b) < 13:
            return None
        _, count, n = struct.unpack_from("<iii", b, 0)
        if count <= 0 or not 1 < n <= MAX_ID or 12 + n > len(b):
            return None
        item = b[12 : 12 + n - 1].decode("ascii")
    except (TypeError, ValueError, struct.error):
        return None
    return (item, count) if item and item.isprintable() else None


def _bytes(prop: Any) -> bytes:
    raw = v(v(prop) or {})
    try:
        return bytes(raw) if isinstance(raw, (list, tuple, bytes)) else b""
    except (TypeError, ValueError):
        return b""


def _base_containers(wsd: dict[str, Any], base_ids: set[str]) -> dict[str, tuple[str, str]]:
    """Container id -> (base id, building id) for buildings at a base."""
    out: dict[str, tuple[str, str]] = {}
    for mo in v(wsd.get("MapObjectSaveData"), []) or []:
        try:
            model = _bytes((v(mo.get("Model")) or {}).get("RawData"))
            if len(model) < 48:
                continue
            base = str(PalUUID(model[32:48]))
            if base not in base_ids:
                continue
            building = v(mo.get("MapObjectId")) or "?"
            for module in v((v(mo.get("ConcreteModel")) or {}).get("ModuleMap"), []) or []:
                if "ItemContainer" not in str(v(module.get("key"))):
                    continue
                raw = _bytes((v(module.get("value")) or {}).get("RawData"))
                if len(raw) >= 16:
                    out[str(PalUUID(raw[:16]))] = (base, str(building))
        except (AttributeError, TypeError, ValueError):
            continue
    return out


def extract_items(wsd: dict[str, Any], players: list[Player], base_ids: list[str]) -> list[ItemStack]:
    owner: dict[str, tuple[str, str]] = {}  # container id -> (place, player uid)
    for p in players:
        if p.inventory_container_id:
            owner[p.inventory_container_id] = ("inventory", p.uid)
        if p.key_items_container_id:
            owner[p.key_items_container_id] = ("key_items", p.uid)
    at_base = _base_containers(wsd, set(base_ids))

    totals: dict[tuple, int] = defaultdict(int)
    for c in v(wsd.get("ItemContainerSaveData"), []) or []:
        try:
            cid = str(v((c.get("key") or {}).get("ID")))
            value = c.get("value") or {}
            if cid in owner:
                place, uid = owner[cid]
                where = (place, uid, None, None)
            elif cid in at_base:
                base, building = at_base[cid]
                where = ("base", None, base, building)
            else:
                group = v((v(value.get("BelongInfo")) or {}).get("GroupId"))
                if not group or str(group) == ZERO:
                    continue  # treasure chests, fishing spots, drops in the world
                where = ("guild", None, None, None)
            for slot in v(value.get("Slots"), []) or []:
                got = decode_slot(v((slot or {}).get("RawData")))
                if got:
                    totals[(got[0], *where)] += got[1]
        except (AttributeError, TypeError):
            continue
    return [
        ItemStack(item=item, count=n, place=place, player_uid=uid, base_id=base, building=building)
        for (item, place, uid, base, building), n in sorted(totals.items(), key=lambda kv: str(kv[0]))
    ]
