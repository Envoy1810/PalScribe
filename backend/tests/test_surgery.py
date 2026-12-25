"""Gender reversers, the Pal Surgery Table, and the item reader they rely on."""

import struct

import pytest
from palworld_save_tools.archive import UUID as PalUUID

from palscribe import chain_io
from palscribe.breeding.plan import to_plan
from palscribe.breeding.solver import SolveOptions, solve
from palscribe.breeding.supplies import supplies, surgery_table
from palscribe.gamedata import gamedata
from palscribe.model.items import decode_slot, extract_items
from palscribe.model.models import ItemStack, Location, Pal, Player, World

ARTISAN, SERIOUS, WORK_SLAVE, LUCKY, SWIFT = "CraftSpeed_up2", "CraftSpeed_up1", "PAL_CorporateSlave", "Rare", "MoveSpeed_up_3"


@pytest.fixture(scope="module")
def gd():
    return gamedata()


def pal(species, gender, passives, n=[0]):
    n[0] += 1
    return Pal(
        instance_id=f"pal-{n[0]}", character_id=species, species=species, gender=gender,
        passives=passives, location=Location(kind="palbox"),
    )


# ---------------------------------------------------------------- item reader


def slot(item: str, count: int) -> list[int]:
    name = item.encode() + b"\0"
    return list(struct.pack("<iii", 0, count, len(name)) + name + bytes(52))


def test_decode_slot():
    assert decode_slot(slot("Money", 712)) == ("Money", 712)
    assert decode_slot(slot("Money", 0)) is None  # empty slot
    assert decode_slot([1, 2, 3]) is None
    assert decode_slot(list(struct.pack("<iii", 0, 1, 10_000)) + [65] * 20) is None  # length past the end
    assert decode_slot(list(struct.pack("<iii", 0, 1, 3)) + [0xFF, 0xFE, 0]) is None  # not ascii
    assert decode_slot(None) is None


def guid(n: int) -> tuple[bytes, str]:
    b = bytes([n]) * 16
    return b, str(PalUUID(b))


def container(cid: str, items: list[tuple[str, int]], group: str | None = None) -> dict:
    return {
        "key": {"ID": {"value": cid}},
        "value": {
            "BelongInfo": {"value": {"GroupId": {"value": group or "00000000-0000-0000-0000-000000000000"}}},
            "Slots": {"value": [{"RawData": {"value": slot(i, c)}} for i, c in items]},
        },
    }


def map_object(kind: str, base: bytes, container_id: bytes) -> dict:
    return {
        "MapObjectId": {"value": kind},
        "Model": {"value": {"RawData": {"value": list(bytes(32) + base + bytes(40))}}},
        "ConcreteModel": {"value": {"ModuleMap": {"value": [
            {"key": "EPalMapObjectConcreteModelModuleType::ItemContainer",
             "value": {"value": {"RawData": {"value": list(container_id + bytes(8))}}}},
        ]}}},
    }


def test_extract_items_keeps_only_what_players_own():
    (_, inv), (_, key), (chest_b, chest), (_, treasure), (_, guild), (treasure_obj_b, _) = (guid(i) for i in range(1, 7))
    base_b, base = guid(9)
    wsd = {
        "ItemContainerSaveData": {"value": [
            container(inv, [("Money", 44936), ("PalGenderReverse", 2)]),
            container(key, [("PalPassiveSkillChange_CraftSpeed_up2", 1)]),
            container(chest, [("PalGenderReverse", 7), ("PalPassiveSkillChange_Consumable_MoveSpeed_up_3", 1)]),
            container(treasure, [("Money", 3752), ("PalGenderReverse", 1)]),  # an unopened chest in the world
            container(guild, [("Money", 4900)], group=guid(20)[1]),
        ]},
        "MapObjectSaveData": {"value": [
            map_object("ItemChest_02", base_b, chest_b),
            map_object("TreasureBox", bytes(16), guid(4)[0]),  # belongs to no base
        ]},
    }
    players = [Player(uid="u1", name="Envoy", inventory_container_id=inv, key_items_container_id=key)]
    got = {(s.item, s.place, s.player_uid, s.building): s.count for s in extract_items(wsd, players, [base])}
    assert got == {
        ("Money", "inventory", "u1", None): 44936,
        ("PalGenderReverse", "inventory", "u1", None): 2,
        ("PalPassiveSkillChange_CraftSpeed_up2", "key_items", "u1", None): 1,
        ("PalGenderReverse", "base", None, "ItemChest_02"): 7,
        ("PalPassiveSkillChange_Consumable_MoveSpeed_up_3", "base", None, "ItemChest_02"): 1,
        ("Money", "guild", None, None): 4900,
    }


def test_extract_items_survives_junk():
    wsd = {"ItemContainerSaveData": {"value": [{"key": {}, "value": {"Slots": {"value": [{"RawData": {"value": [9, 9]}}]}}}, "nonsense"]},
           "MapObjectSaveData": {"value": [{"Model": {"value": {"RawData": {"value": [1, 2]}}}}, 7]}}
    assert extract_items(wsd, [], []) == []


def world_with(items: list[ItemStack]) -> World:
    from datetime import datetime, timezone

    return World(
        id="W", steam_id="S", last_saved=datetime.now(timezone.utc),
        players=[Player(uid="u1", name="Envoy"), Player(uid="u2", name="Tataii")], items=items,
    )


def test_supplies_follow_the_chosen_players(gd):
    w = world_with([
        ItemStack(item="Money", count=44936, place="inventory", player_uid="u1"),
        ItemStack(item="Money", count=180903, place="inventory", player_uid="u2"),
        ItemStack(item="PalGenderReverse", count=7, place="base", base_id="b"),
        ItemStack(item="PalGenderReverse", count=3, place="inventory", player_uid="u2"),
        ItemStack(item="PalPassiveSkillChange_CraftSpeed_up2", count=1, place="key_items", player_uid="u2"),
        ItemStack(item="PalPassiveSkillChange_Consumable_MoveSpeed_up_3", count=1, place="base", base_id="b"),
    ])
    mine = supplies(w, {"u1"}, gd)
    assert [(g.name, g.gold) for g in mine.gold] == [("Envoy", 44936)]
    assert mine.reversers == 7
    assert [(i.passive, i.disposable, i.places) for i in mine.implants] == [(SWIFT, True, ["base"])]
    everyone = supplies(w, None, gd)
    assert everyone.reversers == 10
    assert {i.passive for i in everyone.implants} == {ARTISAN, SWIFT}

    # Artisan needs its implant, Serious only gold, Lucky can't be implanted at all.
    assert surgery_table([ARTISAN, SERIOUS, LUCKY, SWIFT], mine, gd) == {SERIOUS: 10000, SWIFT: 0}
    assert surgery_table([ARTISAN, SERIOUS, LUCKY], everyone, gd) == {ARTISAN: 50000, SERIOUS: 10000}


# ---------------------------------------------------------------- reversers


def test_reverser_flips_an_owned_pal(gd):
    pals = [pal("MonochromeQueen", "male", [ARTISAN]), pal("MonochromeQueen", "male", [LUCKY])]
    assert not solve(pals, "MonochromeQueen", [ARTISAN, LUCKY], gd).found
    r = solve(pals, "MonochromeQueen", [ARTISAN, LUCKY], gd, SolveOptions(use_reversers=True))
    assert r.found, r.reason
    plan = to_plan(r, "MonochromeQueen", [ARTISAN, LUCKY], gd)
    assert plan.reversers == 1
    flipped = [p for p in plan.tree.parents if p.reverser == "flip"]
    assert len(flipped) == 1 and flipped[0].gender == "male"  # its own gender; the card says to flip it


def test_reversers_never_cost_more_eggs(gd):
    pals = [pal("MonochromeQueen", "male", [ARTISAN]), pal("MonochromeQueen", "female", [LUCKY]), pal("SheepBall", "female", [SERIOUS])]
    wanted = [ARTISAN, LUCKY, SERIOUS]
    plain = solve(pals, "MonochromeQueen", wanted, gd)
    flip = solve(pals, "MonochromeQueen", wanted, gd, SolveOptions(use_reversers=True))
    assert flip.found and (not plain.found or flip.tree.cost <= plain.tree.cost + 0.5)


# ---------------------------------------------------------------- surgery


def test_surgery_finishes_an_owned_pal(gd):
    pals = [pal("MonochromeQueen", "female", [LUCKY])]
    wanted = [LUCKY, SERIOUS, WORK_SLAVE]
    table = {SERIOUS: 10000, WORK_SLAVE: 10000}
    r = solve(pals, "MonochromeQueen", wanted, gd, SolveOptions(surgery=table, max_gold=20000))
    assert r.found and r.tree.kind == "owned" and r.tree.cost == 0
    plan = to_plan(r, "MonochromeQueen", wanted, gd)
    assert plan.steps == [] and plan.surgery is not None
    assert [a.code for a in plan.surgery.add] == [SERIOUS, WORK_SLAVE]
    assert plan.surgery.gold == 20000 and plan.surgery.pal_id == plan.tree.id
    # Over budget: one surgery is not enough, and there is nothing to breed with.
    assert not solve(pals, "MonochromeQueen", wanted, gd, SolveOptions(surgery=table, max_gold=19999)).found


def test_surgery_cannot_add_what_the_table_lacks(gd):
    pals = [pal("MonochromeQueen", "female", [SERIOUS])]
    r = solve(pals, "MonochromeQueen", [SERIOUS, LUCKY], gd, SolveOptions(surgery={}))
    assert not r.found and "Lucky" in (r.reason or "")


def test_surgery_overwrites_unwanted_passives(gd):
    # Lucky plus three unwanted passives: adding Serious replaces one, so two unwanted remain.
    pals = [pal("MonochromeQueen", "female", [LUCKY, "Nocturnal", "PAL_rude", "Stamina_Down_1"])]
    wanted = [LUCKY, SERIOUS]
    table = {SERIOUS: 10000}
    assert not solve(pals, "MonochromeQueen", wanted, gd, SolveOptions(surgery=table)).found
    r = solve(pals, "MonochromeQueen", wanted, gd, SolveOptions(surgery=table, max_final_junk=2))
    assert r.found and r.overwrite == 1 and r.gold == 10000


def test_surgery_after_breeding(gd):
    # Breed for Lucky + Artisan, then add Serious at the table.
    pals = [pal("MonochromeQueen", "male", [ARTISAN]), pal("MonochromeQueen", "female", [LUCKY])]
    wanted = [ARTISAN, LUCKY, SERIOUS]
    r = solve(pals, "MonochromeQueen", wanted, gd, SolveOptions(surgery={SERIOUS: 10000}))
    assert r.found and r.surgery == [SERIOUS]
    plan = to_plan(r, "MonochromeQueen", wanted, gd)
    assert len(plan.steps) == 1 and plan.surgery.add[0].implant is None and plan.surgery.gold == 10000


def test_imported_surgery_costs_come_from_game_data(gd):
    pals = [pal("MonochromeQueen", "female", [LUCKY])]
    wanted = [LUCKY, ARTISAN]
    r = solve(pals, "MonochromeQueen", wanted, gd, SolveOptions(surgery={ARTISAN: 50000}))
    plan = to_plan(r, "MonochromeQueen", wanted, gd)
    plan.surgery.add[0].gold = 1
    plan.surgery.add[0].implant = "SomethingElse"
    plan.surgery.gold = 1
    chain_io.check_plan(plan, gd)
    assert plan.surgery.add[0].gold == 50000 and plan.surgery.gold == 50000
    assert plan.surgery.add[0].implant == "PalPassiveSkillChange_CraftSpeed_up2"

    plan.surgery.add[0].code = LUCKY  # can't be implanted
    with pytest.raises(chain_io.ChainIOError):
        chain_io.check_plan(plan, gd)
