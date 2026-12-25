# Palworld save format: what PalScribe can read

This was verified on 2026-12-18 by decoding a real multiplayer world (4 players, about 1,200 pals, in-game day 134, host level 68). It uses `backend/src/palscribe/save/` and `backend/scripts/survey_save.py`.

## Container and parsing

- **Container:** Every `.sav` starts with `u32 uncompressed_len, u32 compressed_len, "PlM", type byte`. **PlM = Oodle/Kraken**, which we decompress with `pyooz`. The older `PlZ` = zlib is still supported. `Level.sav` is 25 MB uncompressed and parses in about 3 s.
- **Parser:** The payload is UE GVAS, parsed with `palworld-save-tools` 0.24.0 (PyPI). That release predates Palworld 1.0, so `palscribe/save/gvas.py` patches it:
  - It adds `SetProperty`, which upstream doesn't know (used by `InLockerCharacterInstanceIDArray`).
  - Character `RawData` has extra trailing bytes in 1.0. We read them leniently.
  - Every custom decoder is wrapped. If it fails, the property is kept as raw bytes instead of aborting.
  - Foliage, map-object and work decoders are skipped (not needed).

**Still broken in 1.0, so Phase 1 needs our own decoders:**

| Decoder | What it means for us |
|---|---|
| `CharacterContainerSaveData...Slots.RawData` | Which pal is in which party/box/base slot. We can work around it with each pal's own `SlotId`. |
| `GroupSaveDataMap` | Guilds and players-to-guild mapping. |
| `ItemContainerSaveData...Slots.RawData` | Inventory and chest contents. **Decoded by us** (`model/items.py`), see "Items" below. |
| `BaseCampSaveData` raw data | Base details. |
| Egg entries in `DynamicItemSaveData` | Decoded as `unknown`, with the egg in `trailer`. See "Eggs" below. |

**Convention:** default values are omitted. A missing `Talent_*` means 0, a missing `Rank` means 1 (no condenser), and a missing `PassiveSkillList` means no passives.

## Files

| File | Contents | Notes |
|---|---|---|
| `Level.sav` | `worldSaveData` (below) | Everything world-wide, including all pals in parties, palboxes and bases |
| `Players/<uid>.sav` | Per-player progression (below) | 4 players in this world |
| `Players/<uid>_dps.sav` | `SaveParameterArray`: 9,600 slots of **Dimensional Pal Storage** | 36 pals stored. Same fields as Level pals. |
| `../GlobalPalStorage.sav` | `SaveParameterArray`: 960 slots of **Global Palbox** (cross-world) | Empty for this account |
| `LevelMeta.sav` | `WorldName`, `HostPlayerName`, `HostPlayerLevel`, `InGameDay` | Good for the world picker |
| `WorldOption.sav` | `OptionWorldData.Settings`: all world rates | Here `PalEggDefaultHatchingTime = 0` (instant hatch), `ExpRate 1`, `PalSpawnNumRate 1.5`. This feeds breeding time estimates. |
| `LocalData.sav` | Local map/fog data | Not surveyed yet |

## `Level.sav` → `worldSaveData`

| Key | Size here | Use |
|---|---|---|
| `CharacterSaveParameterMap` | 1,181 (4 players + 1,177 pals) | **Core.** Pals and player characters. 1,132 pals have an owner; the rest are NPC/unowned. |
| `CharacterContainerSaveData` | 11 containers | Party, palbox and base slots (decoder broken, see above) |
| `GroupSaveDataMap` / `GuildExtraSaveDataMap` | 8 / 1 | Guilds, members, bases |
| `BaseCampSaveData` | 3 bases | Base location, level, workers |
| `ItemContainerSaveData` | 3,245 containers | Inventories and chests |
| `DynamicItemSaveData` | 560 items (471 eggs) | Weapon/armor durability and passives; **eggs with species** |
| `GameTimeSaveData` | | In-game and real time ticks |
| `EnemyCampSaveData`, `DungeonSaveData`, `DungeonPointMarkerSaveData`, `InvaderSaveData`, `OilrigSaveData`, `SupplySaveData`, `FishingSpotSaveData`, `LockGimmickSaveData` | | World progress (camps, dungeons, raids, oil rig, supply drops, fishing) |
| `MapObjectSaveData`, `FoliageGridSaveDataMap`, `WorkSaveData` | | Buildings and foliage. Skipped for now. |
| `InLockerCharacterInstanceIDArray` | Set of GUIDs | Pals in lockers (new in 1.0) |

### Pal `SaveParameter` fields (count = pals that have the field, out of 1,177)

**Identity**
- `CharacterID`: species code, e.g. `IceCrocodile`; a `BOSS_` prefix means alpha (1,177)
- `Gender`: `EPalGenderType::Male/Female`
- `NickName`
- `IsRarePal`: lucky (11)
- `UniqueNPCID`
- `SkinName`
- `OwnerPlayerUId`
- `OldOwnerPlayerUIds`
- `OwnedTime`: capture/breed timestamp (1,132)

**Progress**
- `Level` (1,072; missing means 1)
- `Exp`
- `Rank`: condenser stars, missing means 1 (44)
- `RankUpExp`

**IVs**
- `Talent_HP`
- `Talent_Shot` (attack)
- `Talent_Defense`
- Range 0–100; missing means 0.

**Souls**
- `Rank_HP`, `Rank_Attack`, `Rank_Defence`, `Rank_CraftSpeed`
- Only present when non-zero. None of the Level pals have any; some dps pals do.

**Passives**
- `PassiveSkillList`: internal names such as `CraftSpeed_up2` (Artisan), `PAL_CorporateSlave` (Work Slave), `Deffence_up2_2`. There are 95 distinct passives across your pals.

**Moves**
- `EquipWaza`: `EPalWazaID::...` (1,177)
- `MasteredWaza` (77)

**Condition**
- `Hp`
- `ShieldHP`
- `FullStomach`
- `SanityValue`
- `PhysicalHealth`
- `WorkerSick`
- `HungerType`
- `PalReviveTimer`
- `FoodWithStatusEffect` / `FoodRegeneEffectInfo`

**Trust**
- `FriendshipPoint`
- `FriendshipOtomoSec`
- `FriendshipBasecampSec`
- `FriendshipActiveOtomoSec`
- `bFavoriteChangedByFriendship`
- `FavoriteIndex`

**Work**
- `CurrentWorkSuitability`
- `WorkSuitabilityOptionInfo`
- `GotWorkSuitabilityAddRankList`: work-level boosts
- `BaseCampWorkerEventType`
- `MapObjectConcreteInstanceIdAssignedToExpedition`: on an expedition (100)
- `bIsExcludedFromTeamMission`

**Location**
- `SlotId`: `PalCharacterSlotId` = container GUID + slot index
- `LastJumpedLocation`
- `ItemContainerId`

**Stat points**
- `GotStatusPointList`
- `GotExStatusPointList`
- `UnusedStatusPoint`

### Player `SaveParameter` (in Level.sav)
- `NickName`
- `Level`
- `Exp`
- `Hp`
- `ShieldHP`
- `FullStomach`
- `GotStatusPointList`
- `GotExStatusPointList`
- `ArenaRankPoint`
- `VoiceID`
- `LastJumpedLocation`

`GotStatusPointList` names are **Japanese** internal keys:

| Key | Stat |
|---|---|
| `最大HP` | Max HP |
| `最大SP` | Stamina |
| `攻撃力` | Attack |
| `所持重量` | Weight |
| `捕獲率` | Capture rate |
| `作業速度` | Work speed |
| `移動速度アップ` | Move speed |
| `経験値ボーナス` | Exp bonus |

For example, the host has HP 23 / Stamina 22 / Attack 0 / Weight 17 / Capture 5 / Work 5 / Move 25…

## `Players/<uid>.sav` → `SaveData`

**Identity**
- `PlayerUId`
- `IndividualId`
- `PlayerCharacterMakeData`: appearance
- `PlayerPlatform`
- `LastOnlineDateTime`
- `LastTransform`

**Containers**
- `OtomoCharacterContainerId`: party
- `PalStorageContainerId`: palbox
- `InventoryInfo`

**Tech**
- `TechnologyPoint`
- `bossTechnologyPoint`: ancient
- `UnlockedRecipeTechnologyNames`

**Quests**
- `OrderedQuestArray_FullRelease`
- `CompletedQuestArray_FullRelease`
- `SkinInventoryInfo`

**`RecordData`** (progression goldmine):

*Paldeck*
- `PalCaptureCount`: per species (192)
- `PaldeckUnlockFlag` (189)
- `PalCaptureBonusCount`
- `TribeCaptureCount`
- `MutationCount`

*Bosses*
- `NormalBossDefeatFlag` (59)
- `TowerBossDefeatFlag` / `TowerBossDefeatCount` (6)
- `RaidBossDefeatCount`
- `PredatorDefeatCount`

*Collectibles*
- `RelicPossessNum` + `RelicPossessNumMap`: effigies by type
- `RelicObtainForInstanceFlag`
- `NoteObtainForInstanceFlag`
- `ItemPickupObtainForInstanceFlag`

*Exploration*
- `FastTravelPointUnlockFlag` (121)
- `FindAreaFlagMap` (80)
- `UnlockedWorldMapFlags`

*Activity*
- `CraftItemCount` (160 items)
- `PalRankupCount`: condenser use
- `FishingCountMap`
- `NormalDungeonClearCount` / `FixedDungeonClearCount`
- `CampConqueredCount`
- `FoundTreasureCount`
- `ArenaSoloClearCount`
- `NPCTalkCountMap`

## Items (verified 2026-12-25)
- **Slot RawData (1.0):** `i32 slot index, i32 count, FString item id`, then 52 bytes (two GUIDs for the dynamic item, and more) in almost every slot; a few are longer. All 11,387 slots of a real save decode this way. Item ids are codes like `Money`, `PalGenderReverse`, `PalPassiveSkillChange_CraftSpeed_up2` (implant) and `PalPassiveSkillChange_Consumable_MoveSpeed_up_3` (disposable implant).
- **Whose container:** `Players/<uid>.sav` `SaveData.InventoryInfo` holds `CommonContainerId` (inventory), `EssentialContainerId` (key items: permanent implants live here), `DropSlotContainerId`, `WeaponLoadOutContainerId`, `PlayerEquipArmorContainerId` and `FoodEquipContainerId`.
- **Base buildings:** each `MapObjectSaveData` entry's `Model.RawData` has the base camp id at bytes 32..48 (`base_camp_id_belong_to`, zero outside bases), and its `ConcreteModel.ModuleMap` has an `EPalMapObjectConcreteModelModuleType::ItemContainer` module whose RawData starts with the container id. Buildings seen: `ItemChest_02/03/04`, `PalFoodBox`, `FishingPond2`, `CommonDropItem3D` and work benches.
- **Guild chests:** `BelongInfo.GroupId` is set (it is zero for every other container).
- **Not owned:** most containers (about 3,000 of 4,680) are unopened `TreasureBox*` chests and fishing spots in the world, with gold and even gender reversers inside. They are linked to map objects with no base and are ignored.
- **Gold** is the `Money` item in a player's inventory.

## Gaps and open questions
- **Egg location:** We don't yet know which chest, inventory or incubator holds each egg. The item slots are decoded now (see "Items"), but eggs are dynamic items and aren't matched to slots yet.
- **Names:** Species, passive and move codes are internal names, so a display-name mapping is needed (Pal Calc `db.json`, Phase 3).
- **Locations:** Pal location (party/box/base/dps) should be resolved from `SlotId` container GUIDs matched against player container ids and base worker containers.

## Eggs (verified 2026-12-18)
Eggs are `DynamicItemSaveData` entries whose `id.static_id` starts with `PalEgg_` (e.g. `PalEgg_Dark_05` = element + size tier, `PalEgg_MutationPal_05`). The custom decoder reports them as `type: unknown` with the bytes in `trailer`:

```
u32 0
FString CharacterID        e.g. "Deer", "BOSS_Umihebi_Fire" (alpha)
then either:
  "None" + padding                     -> species only
  SaveParameter StructProperty         -> full PalIndividualCharacterSaveParameter
```

- **Species-only eggs:** eggs found in the world (442 of 471 in the test save). Their traits are rolled at hatch.
- **Full eggs:** eggs from the breeding farm, including mutation eggs (29 of 471). They hold `Gender`, `Rank`, `Talent_HP/Shot/Defense`, `PassiveSkillList`, `EquipWaza`, `MasteredWaza` and `FullStomach`. So the hatchling's IVs and passives are known before hatching.

`palscribe.save.gvas.parse_egg_trailer` decodes both forms. `extract._eggs` builds `Egg` models; for full eggs, the hatchling is a `Pal` with `location.kind == "egg"`.

## RaidBossAreaInstanceSaveDataMap (seen December 2026)

This appears in `worldSaveData` after a raid boss event at a base. Each value has `BaseCampWorkerIndividualIds` and `BaseCampWorkerSpawnedByPlayerMap`. The latter is a MapProperty with StructProperty keys and values, whose keys are PalInstanceID-like property lists (`PlayerUId`, `InstanceId`, `DebugName`). palworld-save-tools reads untyped struct map keys as a raw Guid, which breaks the parse. `gvas.py` now skips the map by its stored size. PalScribe doesn't use it.
