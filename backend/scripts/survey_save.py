"""Phase 0: summarise what a decoded save contains.

Usage: uv run python scripts/survey_save.py <decoded-dir>
(expects level.json, player1.json, dps.json, gps.json, LevelMeta.json, WorldOption.json)
"""

import json
import sys
from collections import Counter
from pathlib import Path


def load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def val(prop):
    """Unwrap a GVAS property dict down to a simple python value where possible."""
    if not isinstance(prop, dict):
        return prop
    t = prop.get("type")
    v = prop.get("value")
    if t in ("EnumProperty", "ByteProperty") and isinstance(v, dict):
        return v.get("value")
    if t == "ArrayProperty" and isinstance(v, dict) and "values" in v:
        return v["values"]
    if t == "StructProperty":
        return v
    return v


def describe(prop, depth=0):
    t = prop.get("type") if isinstance(prop, dict) else type(prop).__name__
    extra = ""
    if isinstance(prop, dict):
        if t == "ArrayProperty":
            extra = f"<{prop.get('array_type')}>"
        elif t == "StructProperty":
            extra = f"<{prop.get('struct_type')}>"
        elif t == "MapProperty":
            extra = f"<{prop.get('key_type')},{prop.get('value_type')}> n={len(prop.get('value') or [])}"
        elif t == "SetProperty":
            extra = f"<{prop.get('set_type')}> bytes={prop.get('raw_len')}"
    return f"{t}{extra}"


def main(d: str) -> None:
    root = Path(d)
    level = load(root / "level.json")
    wsd = level["properties"]["worldSaveData"]["value"]
    print("## worldSaveData top-level keys")
    for k, v in wsd.items():
        print(f"- {k}: {describe(v)}")

    chars = wsd["CharacterSaveParameterMap"]["value"]
    pal_fields: Counter = Counter()
    player_fields: Counter = Counter()
    pals, players = [], []
    for entry in chars:
        raw = entry["value"]["RawData"]["value"]
        obj = raw.get("object") if isinstance(raw, dict) else None
        if not obj:
            continue
        sp = obj["SaveParameter"]["value"]
        if val(sp.get("IsPlayer")):
            player_fields.update(sp.keys())
            players.append(sp)
        else:
            pal_fields.update(sp.keys())
            pals.append(sp)
    print(f"\n## Characters: {len(players)} players, {len(pals)} pals")
    print("\n### Pal SaveParameter fields (count of pals having it)")
    sample_types = {}
    for sp in pals:
        for k, v in sp.items():
            sample_types.setdefault(k, describe(v))
    for k, n in pal_fields.most_common():
        print(f"- {k}: {sample_types[k]} ({n})")
    print("\n### Player SaveParameter fields")
    for k in player_fields:
        print(f"- {k}: {describe(players[0].get(k, {}))}")

    print("\n### Sample pals")
    for sp in pals[:5]:
        print(json.dumps({k: val(v) for k, v in sp.items() if k in (
            "CharacterID", "Gender", "Level", "Exp", "NickName", "Rank", "PassiveSkillList",
            "Talent_HP", "Talent_Shot", "Talent_Defense", "EquipWaza", "IsRarePal",
            "Rank_HP", "Rank_Attack", "Rank_Defence", "Rank_CraftSpeed", "FriendshipPoint")}, default=str))

    species = Counter(val(sp.get("CharacterID")) for sp in pals)
    print(f"\n### {len(species)} species in Level.sav; top 15: {species.most_common(15)}")
    passives = Counter(p for sp in pals for p in (val(sp.get("PassiveSkillList")) or []))
    print(f"\n### {len(passives)} distinct passives; top 25: {passives.most_common(25)}")

    for name in ("player1", "dps", "gps", "LevelMeta", "WorldOption"):
        data = load(root / f"{name}.json")["properties"]
        print(f"\n## {name}.json top-level")
        for k, v in data.items():
            print(f"- {k}: {describe(v)}")
            if name == "player1" and k == "SaveData":
                for k2, v2 in v["value"].items():
                    print(f"  - {k2}: {describe(v2)}")
                    if k2 == "RecordData":
                        for k3, v3 in v2["value"].items():
                            print(f"    - {k3}: {describe(v3)}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1])
