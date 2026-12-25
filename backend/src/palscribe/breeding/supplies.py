"""What the chosen players can use for breeding: gold, gender reversers and surgery implants.

Counted from the save's owned containers (see `palscribe.model.items`): the chosen
players' inventories and key items, plus every base chest and guild chest.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from palscribe.gamedata import GameData
from palscribe.model.models import World

MONEY = "Money"
REVERSER = "PalGenderReverse"


class PlayerGold(BaseModel):
    uid: str
    name: str | None = None
    gold: int


class Implant(BaseModel):
    item: str
    passive: str = Field(description="passive code it implants")
    count: int
    disposable: bool
    places: list[str] = Field(description="where it is: player name (key items / inventory), 'base' or 'guild chest'")


class Supplies(BaseModel):
    gold: list[PlayerGold] = Field(description="gold in each chosen player's inventory")
    reversers: int
    implants: list[Implant]


def supplies(world: World, owners: set[str] | None, gd: GameData) -> Supplies:
    """`owners`: lower-case player uids whose inventories count; None = everyone's."""
    names = {p.uid: p.name for p in world.players}
    by_item = {p.surgery_item.lower(): p for p in gd.passives.values() if p.surgery_item}

    def usable(uid: str | None) -> bool:
        return owners is None or (uid or "").lower() in owners

    gold: dict[str, int] = {}
    reversers = 0
    implants: dict[str, Implant] = {}
    for s in world.items:
        personal = s.place in ("inventory", "key_items")
        if personal and not usable(s.player_uid):
            continue
        if s.item == MONEY:
            if s.place == "inventory" and s.player_uid:
                gold[s.player_uid] = gold.get(s.player_uid, 0) + s.count
            continue
        if s.item == REVERSER:
            reversers += s.count
            continue
        passive = by_item.get(s.item.lower())
        if passive is None:
            continue
        place = (names.get(s.player_uid or "") or "a player") if personal else ("base" if s.place == "base" else "guild chest")
        imp = implants.setdefault(
            s.item, Implant(item=s.item, passive=passive.code, count=0, disposable=passive.surgery_disposable, places=[])
        )
        imp.count += s.count
        if place not in imp.places:
            imp.places.append(place)
    players = [p for p in world.players if usable(p.uid)]
    return Supplies(
        gold=[PlayerGold(uid=p.uid, name=p.name, gold=gold.get(p.uid, 0)) for p in players],
        reversers=reversers,
        implants=sorted(implants.values(), key=lambda i: (i.disposable, i.item)),
    )


def surgery_table(wanted: list[str], have: Supplies, gd: GameData) -> dict[str, int]:
    """Wanted passives the table can add with what the players have: passive code -> gold."""
    items = {i.item.lower() for i in have.implants if i.count > 0}
    out: dict[str, int] = {}
    for code in wanted:
        p = gd.find_passive(code)
        if p is None or p.surgery_cost is None:
            continue  # can't be implanted (Lucky, Legend, ...)
        if p.surgery_item is None or p.surgery_item.lower() in items:
            out[p.code] = p.surgery_cost
    return out
