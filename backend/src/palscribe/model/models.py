"""Typed domain models exposed by the API."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

LocationKind = Literal["party", "palbox", "base", "dps", "global", "other", "egg"]
PalSource = Literal["level", "dps", "global"]


class IVs(BaseModel):
    hp: int = 0
    attack: int = 0
    defense: int = 0


class Souls(BaseModel):
    hp: int = 0
    attack: int = 0
    defense: int = 0
    craft_speed: int = 0


class Location(BaseModel):
    kind: LocationKind
    container_id: str | None = None
    slot: int | None = None
    base_id: str | None = None


class Pal(BaseModel):
    instance_id: str
    character_id: str = Field(description="Raw CharacterID, e.g. BOSS_IceHorse")
    species: str = Field(description="CharacterID without the BOSS_ prefix")
    is_alpha: bool = False
    is_lucky: bool = False
    gender: Literal["male", "female"] | None = None
    nickname: str | None = None
    level: int = 1
    exp: int = 0
    condenser_stars: int = Field(0, description="0-4; save stores Rank 1-5")
    ivs: IVs = IVs()
    souls: Souls = Souls()
    passives: list[str] = []
    equipped_moves: list[str] = []
    mastered_moves: list[str] = []
    owner_uid: str | None = None
    owner_name: str | None = None
    location: Location
    source: PalSource = "level"
    trust: int = 0
    hunger: float | None = None
    sanity: float | None = None
    sick: str | None = None
    on_expedition: bool = False
    owned_at: datetime | None = None


class StatusPoints(BaseModel):
    hp: int = 0
    stamina: int = 0
    attack: int = 0
    weight: int = 0
    capture_rate: int = 0
    work_speed: int = 0
    move_speed: int = 0
    exp_bonus: int = 0
    other: dict[str, int] = {}


class Paldeck(BaseModel):
    unlocked: int = 0
    captured_species: int = 0
    capture_counts: dict[str, int] = {}


class Progress(BaseModel):
    technology_points: int = 0
    ancient_technology_points: int = 0
    unlocked_recipes: int = 0
    effigies: int = 0
    fast_travel_unlocked: int = 0
    bosses_defeated: int = 0
    tower_bosses_defeated: int = 0
    dungeons_cleared: int = 0
    camps_conquered: int = 0
    treasures_found: int = 0
    mutations: int = 0
    completed_quests: int = 0


class Player(BaseModel):
    uid: str
    name: str | None = None
    level: int = 1
    exp: int = 0
    status_points: StatusPoints = StatusPoints()
    ex_status_points: dict[str, int] = {}
    progress: Progress = Progress()
    paldeck: Paldeck = Paldeck()
    party_container_id: str | None = None
    palbox_container_id: str | None = None
    inventory_container_id: str | None = None
    key_items_container_id: str | None = None
    pal_count: int = 0
    last_online: datetime | None = None


class Egg(BaseModel):
    item_id: str = Field(description="DynamicItem local id")
    egg_type: str = Field(description="Item code, e.g. PalEgg_Dark_05")
    species: str | None = None
    is_alpha: bool = False
    hatchling: Pal | None = Field(
        None, description="Full hatchling data, when the egg stores it (bred eggs); null for species-only eggs"
    )


class ItemStack(BaseModel):
    """How many of one item sit in one place the players own."""

    item: str = Field(description="item id, e.g. Money, PalGenderReverse, PalPassiveSkillChange_CraftSpeed_up2")
    count: int
    place: Literal["inventory", "key_items", "base", "guild"]
    player_uid: str | None = Field(None, description="inventory and key_items: whose")
    base_id: str | None = None
    building: str | None = Field(None, description="base: the building holding it, e.g. ItemChest_02")


class WorldSummary(BaseModel):
    id: str
    steam_id: str
    name: str | None = None
    host_name: str | None = None
    host_level: int | None = None
    in_game_day: int | None = None
    last_saved: datetime
    shared: bool = False  # received from a friend through a share code


class World(WorldSummary):
    settings: dict[str, float | int | bool | str] = {}
    players: list[Player] = []
    pals: list[Pal] = []
    eggs: list[Egg] = []
    base_ids: list[str] = []
    items: list[ItemStack] = []
