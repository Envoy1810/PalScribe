"""Turn decoded GVAS dicts (palscribe.save) into domain models (palscribe.model.models)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

from palworld_save_tools.archive import UUID as PalUUID

from palscribe.model.models import (
    Egg,
    IVs,
    Location,
    Pal,
    Paldeck,
    Player,
    Progress,
    Souls,
    StatusPoints,
    World,
)
from palscribe.save.gvas import parse_egg_trailer
from palscribe.save.loader import RawWorld

_DOTNET_EPOCH = datetime(1, 1, 1, tzinfo=timezone.utc)

# GotStatusPointList uses Japanese internal names.
STATUS_POINT_NAMES = {
    "最大HP": "hp",
    "最大SP": "stamina",
    "攻撃力": "attack",
    "所持重量": "weight",
    "捕獲率": "capture_rate",
    "作業速度": "work_speed",
    "移動速度アップ": "move_speed",
    "経験値ボーナス": "exp_bonus",
}


# ---------------------------------------------------------------- value helpers


def v(prop: Any, default: Any = None) -> Any:
    """Unwrap a decoded GVAS property to a plain value.

    Handles Byte/Enum ({type, value}), arrays ({values}), FixedPoint64 and plain values.
    """
    if prop is None:
        return default
    if isinstance(prop, PalUUID):
        return str(prop)
    if not isinstance(prop, dict) or "value" not in prop:
        return prop
    inner = prop["value"]
    if isinstance(inner, PalUUID):
        return str(inner)
    t = prop.get("type")
    if t in ("ByteProperty", "EnumProperty") and isinstance(inner, dict):
        return inner.get("value", default)
    if t == "ArrayProperty" and isinstance(inner, dict):
        return inner.get("values", default)
    if prop.get("struct_type") == "FixedPoint64" and isinstance(inner, dict):
        return v(inner.get("Value"), 0) / 1000
    if prop.get("struct_type") in ("PalContainerId", "PalInstanceID") and isinstance(inner, dict):
        # PalContainerId -> ID guid; PalInstanceID -> InstanceId guid
        return v(inner.get("ID") or inner.get("InstanceId"))
    return inner if inner is not None else default


def enum_suffix(value: str | None) -> str | None:
    """'EPalGenderType::Male' -> 'Male'."""
    if not value:
        return None
    return value.split("::", 1)[-1]


def ticks_to_datetime(ticks: Any) -> datetime | None:
    if not isinstance(ticks, int) or ticks <= 0:
        return None
    return _DOTNET_EPOCH + timedelta(microseconds=ticks // 10)


def map_to_dict(prop: Any) -> dict[Any, Any]:
    """MapProperty -> {key: value} with plain keys/values."""
    return {v(e["key"]): v(e["value"]) for e in (v(prop) or [])}


def guid_windows(raw: Iterable[int]) -> set[str]:
    """Every 16-byte window of a byte array, formatted as a Palworld GUID string."""
    b = bytes(raw)
    return {str(PalUUID(b[i : i + 16])) for i in range(0, max(0, len(b) - 15))}


# ---------------------------------------------------------------- pals


def pal_from_save_parameter(
    sp: dict[str, Any],
    instance_id: str,
    source: str,
    location_of: dict[str, tuple[str, str | None]],
    player_names: dict[str, str],
    owner_hint: str | None = None,
) -> Pal | None:
    character_id = v(sp.get("CharacterID"))
    if not character_id or character_id == "None" or v(sp.get("IsPlayer")):
        return None

    slot = v(sp.get("SlotId")) or {}
    container_id = v(v(slot.get("ContainerId"))) if slot else None
    if isinstance(container_id, dict):  # PalContainerId nested once more
        container_id = v(container_id.get("ID"))
    slot_index = v(slot.get("SlotIndex")) if slot else None

    if source == "dps":
        location = Location(kind="dps", slot=slot_index)
    elif source == "global":
        location = Location(kind="global", slot=slot_index)
    else:
        kind, base_id = location_of.get(container_id, ("other", None))
        location = Location(kind=kind, container_id=container_id, slot=slot_index, base_id=base_id)

    owner = v(sp.get("OwnerPlayerUId")) or owner_hint
    if owner == "00000000-0000-0000-0000-000000000000":
        owner = owner_hint
    gender = (enum_suffix(v(sp.get("Gender"))) or "").lower()
    rank = v(sp.get("Rank"), 1) or 1

    return Pal(
        instance_id=instance_id,
        character_id=character_id,
        species=character_id[5:] if character_id.lower().startswith("boss_") else character_id,
        is_alpha=character_id.lower().startswith("boss_"),
        is_lucky=bool(v(sp.get("IsRarePal"), False)),
        gender=gender if gender in ("male", "female") else None,
        nickname=v(sp.get("NickName")) or None,
        level=v(sp.get("Level"), 1) or 1,
        exp=v(sp.get("Exp"), 0) or 0,
        condenser_stars=max(0, min(4, rank - 1)),
        ivs=IVs(
            hp=v(sp.get("Talent_HP"), 0) or 0,
            attack=v(sp.get("Talent_Shot"), 0) or 0,
            defense=v(sp.get("Talent_Defense"), 0) or 0,
        ),
        souls=Souls(
            hp=v(sp.get("Rank_HP"), 0) or 0,
            attack=v(sp.get("Rank_Attack"), 0) or 0,
            defense=v(sp.get("Rank_Defence"), 0) or 0,
            craft_speed=v(sp.get("Rank_CraftSpeed"), 0) or 0,
        ),
        passives=list(v(sp.get("PassiveSkillList"), []) or []),
        equipped_moves=[enum_suffix(m) for m in (v(sp.get("EquipWaza"), []) or [])],
        mastered_moves=[enum_suffix(m) for m in (v(sp.get("MasteredWaza"), []) or [])],
        owner_uid=owner,
        owner_name=player_names.get(owner) if owner else None,
        location=location,
        source=source,
        trust=v(sp.get("FriendshipPoint"), 0) or 0,
        hunger=v(sp.get("FullStomach")),
        sanity=v(sp.get("SanityValue")),
        sick=enum_suffix(v(sp.get("WorkerSick"))),
        on_expedition="MapObjectConcreteInstanceIdAssignedToExpedition" in sp,
        owned_at=ticks_to_datetime(v(sp.get("OwnedTime"))),
    )


# ---------------------------------------------------------------- players


def _status_points(items: list[dict[str, Any]] | None) -> tuple[StatusPoints, dict[str, int]]:
    known: dict[str, int] = {}
    other: dict[str, int] = {}
    for item in items or []:
        name = v(item.get("StatusName"))
        points = v(item.get("StatusPoint"), 0) or 0
        key = STATUS_POINT_NAMES.get(name)
        if key:
            known[key] = points
        else:
            other[name] = points
    return StatusPoints(**known, other=other), other


def _uid_from_stem(stem: str) -> str:
    """Player file '89CBEAD2000000000000000000000000' -> '89cbead2-0000-0000-0000-000000000000'."""
    s = stem.lower()
    return f"{s[0:8]}-{s[8:12]}-{s[12:16]}-{s[16:20]}-{s[20:32]}"


def player_from_saves(
    uid: str, level_sp: dict[str, Any] | None, player_file: dict[str, Any] | None
) -> Player:
    level_sp = level_sp or {}
    status, _ = _status_points(v(level_sp.get("GotStatusPointList")))
    ex_status, ex_other = _status_points(v(level_sp.get("GotExStatusPointList")))
    ex = {k: val for k, val in ex_status.model_dump(exclude={"other"}).items() if val} | ex_other

    player = Player(
        uid=uid,
        name=v(level_sp.get("NickName")),
        level=v(level_sp.get("Level"), 1) or 1,
        exp=v(level_sp.get("Exp"), 0) or 0,
        status_points=status,
        ex_status_points=ex,
    )
    if not player_file:
        return player

    sd = v(player_file.get("SaveData")) or {}
    rec = v(sd.get("RecordData")) or {}
    captures = {k: n for k, n in map_to_dict(rec.get("PalCaptureCount")).items() if n}
    unlocked = sum(1 for flag in map_to_dict(rec.get("PaldeckUnlockFlag")).values() if flag)
    player.paldeck = Paldeck(unlocked=unlocked, captured_species=len(captures), capture_counts=captures)
    player.progress = Progress(
        technology_points=v(sd.get("TechnologyPoint"), 0) or 0,
        ancient_technology_points=v(sd.get("bossTechnologyPoint"), 0) or 0,
        unlocked_recipes=len(v(sd.get("UnlockedRecipeTechnologyNames"), []) or []),
        effigies=v(rec.get("RelicPossessNum"), 0) or 0,
        fast_travel_unlocked=sum(1 for f in map_to_dict(rec.get("FastTravelPointUnlockFlag")).values() if f),
        bosses_defeated=sum(1 for f in map_to_dict(rec.get("NormalBossDefeatFlag")).values() if f),
        tower_bosses_defeated=sum(1 for f in map_to_dict(rec.get("TowerBossDefeatFlag")).values() if f),
        dungeons_cleared=(v(rec.get("NormalDungeonClearCount"), 0) or 0) + (v(rec.get("FixedDungeonClearCount"), 0) or 0),
        camps_conquered=v(rec.get("CampConqueredCount"), 0) or 0,
        treasures_found=v(rec.get("FoundTreasureCount"), 0) or 0,
        mutations=v(rec.get("MutationCount"), 0) or 0,
        completed_quests=len(v(sd.get("CompletedQuestArray_FullRelease"), []) or []),
    )
    player.party_container_id = v(sd.get("OtomoCharacterContainerId"))
    player.palbox_container_id = v(sd.get("PalStorageContainerId"))
    inventory = v(sd.get("InventoryInfo")) or {}
    if isinstance(inventory, dict):
        player.inventory_container_id = v(inventory.get("CommonContainerId"))
        player.key_items_container_id = v(inventory.get("EssentialContainerId"))
    player.last_online = ticks_to_datetime(v(sd.get("LastOnlineDateTime")))
    return player


# ---------------------------------------------------------------- world


def _settings(options: dict[str, Any] | None) -> dict[str, Any]:
    if not options:
        return {}
    settings = v(v(options.get("OptionWorldData")).get("Settings")) or {}
    out: dict[str, Any] = {}
    for key, prop in settings.items():
        val = v(prop)
        if isinstance(val, str):
            val = enum_suffix(val)
        if isinstance(val, (int, float, bool, str)):
            out[key] = val
    return out


def build_world(raw: RawWorld) -> World:
    wsd = v(raw.level["worldSaveData"])
    meta = v((raw.meta or {}).get("SaveData")) or {}

    # Characters in Level.sav, split into players and pals.
    character_entries = []
    level_players: dict[str, dict[str, Any]] = {}
    for entry in v(wsd.get("CharacterSaveParameterMap"), []):
        rawdata = (entry["value"].get("RawData") or {}).get("value") or {}  # custom-decoded
        obj = rawdata.get("object") if isinstance(rawdata, dict) else None
        if not obj:
            continue
        sp = v(obj["SaveParameter"])
        key = entry["key"]
        if v(sp.get("IsPlayer")):
            level_players[v(key.get("PlayerUId"))] = sp
        else:
            character_entries.append((v(key.get("InstanceId")), sp))

    # Players: merge Level.sav entry with Players/<uid>.sav.
    player_files = {_uid_from_stem(stem): props for stem, props in raw.players.items()}
    players = [
        player_from_saves(uid, level_players.get(uid), player_files.get(uid))
        for uid in sorted(set(level_players) | set(player_files))
    ]
    names = {p.uid: p.name for p in players if p.name}

    # Container id -> (location kind, base id).
    location_of: dict[str, tuple[str, str | None]] = {}
    for p in players:
        if p.party_container_id:
            location_of[p.party_container_id] = ("party", None)
        if p.palbox_container_id:
            location_of[p.palbox_container_id] = ("palbox", None)
    container_ids = {v(c["key"].get("ID")) for c in v(wsd.get("CharacterContainerSaveData"), [])}
    base_ids: list[str] = []
    for base in v(wsd.get("BaseCampSaveData"), []):
        base_id = v(base["key"])
        base_ids.append(base_id)
        director = v(base["value"].get("WorkerDirector")) or {}
        raw_bytes = v(director.get("RawData")) or []
        if isinstance(raw_bytes, (list, tuple)) and raw_bytes and isinstance(raw_bytes[0], int):
            for cid in guid_windows(raw_bytes) & container_ids:
                location_of.setdefault(cid, ("base", base_id))

    pals: list[Pal] = []
    for instance_id, sp in character_entries:
        pal = pal_from_save_parameter(sp, instance_id, "level", location_of, names)
        if pal:
            pals.append(pal)
    for stem, props in raw.dps.items():
        owner = _uid_from_stem(stem)
        for item in v(props.get("SaveParameterArray"), []):
            pal = pal_from_save_parameter(
                v(item.get("SaveParameter")) or {}, str(v(item.get("InstanceId"))), "dps", location_of, names, owner
            )
            if pal:
                pals.append(pal)
    if raw.global_storage:
        for item in v(raw.global_storage.get("SaveParameterArray"), []):
            pal = pal_from_save_parameter(
                v(item.get("SaveParameter")) or {}, str(v(item.get("InstanceId"))), "global", location_of, names
            )
            if pal:
                pals.append(pal)

    eggs = _eggs(wsd)
    from .items import extract_items  # items imports this module

    items = extract_items(wsd, players, base_ids)

    counts: dict[str, int] = {}
    for pal in pals:
        if pal.owner_uid:
            counts[pal.owner_uid] = counts.get(pal.owner_uid, 0) + 1
    for p in players:
        p.pal_count = counts.get(p.uid, 0)

    return World(
        id=raw.world.world_id,
        steam_id=raw.world.steam_id,
        name=v(meta.get("WorldName")),
        host_name=v(meta.get("HostPlayerName")),
        host_level=v(meta.get("HostPlayerLevel")),
        in_game_day=v(meta.get("InGameDay")),
        last_saved=datetime.fromtimestamp(raw.mtime, tz=timezone.utc),
        settings=_settings(raw.options),
        eggs=eggs,
        players=players,
        pals=pals,
        base_ids=base_ids,
        items=items,
    )


# ---------------------------------------------------------------- eggs


def _eggs(wsd: dict[str, Any]) -> list[Egg]:
    """Eggs from DynamicItemSaveData. Bred eggs carry the hatchling's full save parameter."""
    eggs: list[Egg] = []
    for item in v(wsd.get("DynamicItemSaveData"), []) or []:
        data = ((item.get("RawData") or {}).get("value")) or {}
        ident = data.get("id") or {}
        egg_type = str(ident.get("static_id") or "")
        if not egg_type.startswith("PalEgg") or not data.get("trailer"):
            continue
        item_id = str(ident.get("local_id_in_created_world"))
        character_id, sp = parse_egg_trailer(data["trailer"])
        hatchling = None
        if sp:
            hatchling = pal_from_save_parameter(sp, item_id, "level", {}, {})
            if hatchling:
                hatchling.location = Location(kind="egg")
        species = character_id
        alpha = bool(species and species.lower().startswith("boss_"))
        if alpha:
            species = species[5:]
        eggs.append(Egg(item_id=item_id, egg_type=egg_type, species=species, is_alpha=alpha, hatchling=hatchling))
    return eggs
