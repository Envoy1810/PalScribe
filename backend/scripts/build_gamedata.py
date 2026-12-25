"""Build PalScribe's vendored game data from Pal Calc's data files.

Pal Calc (https://github.com/tylercamp/palcalc, MIT) publishes `PalCalc.Model/db.json`
and `PalCalc.Model/breeding.json`. Download both, then run:

    uv run python scripts/build_gamedata.py <dir with db.json and breeding.json>

This writes compact English-only files to src/palscribe/gamedata/data/.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "src" / "palscribe" / "gamedata" / "data"


def main(src: Path) -> None:
    db = json.loads((src / "db.json").read_text(encoding="utf-8"))
    breeding = json.loads((src / "breeding.json").read_text(encoding="utf-8"))
    gender = db["BreedingGenderProbability"]

    pals = []
    for p in db["Pals"]:
        code = p["InternalName"]
        pals.append(
            {
                "code": code,
                "name": p["Name"],
                "dex": p["Id"]["PalDexNo"],
                "variant": p["Id"]["IsVariant"],
                "breeding_power": p["BreedingPower"],
                "rarity": p.get("Rarity"),
                "male_probability": gender.get(code, {}).get("MALE", 0.5),
                "wild": p.get("MinWildLevel") is not None,
                "min_wild_level": p.get("MinWildLevel"),
                "max_wild_level": p.get("MaxWildLevel"),
                "guaranteed_passives": p.get("GuaranteedPassivesInternalIds") or [],
                "work": {k: v for k, v in (p.get("WorkSuitability") or {}).items() if v},
                "stats": {k: p.get(k) for k in ("Hp", "Attack", "Defense", "CraftSpeed", "Stamina")},
                "nocturnal": p.get("Nocturnal", False),
            }
        )
    pals.sort(key=lambda p: (p["dex"] if p["dex"] > 0 else 9999, p["variant"], p["code"]))
    index = {p["code"]: i for i, p in enumerate(pals)}

    passives = []
    for s in db["PassiveSkills"]:
        name = s.get("Name") or s["InternalName"]
        if name == "en Text":
            continue
        passives.append(
            {
                "code": s["InternalName"],
                "name": name,
                "rank": s.get("Rank", 0),
                "description": s.get("Description"),
                "standard": s.get("IsStandardPassiveSkill", False),
                "random_inherit": s.get("RandomInheritanceAllowed", False),
                "random_weight": s.get("RandomInheritanceWeight", 0),
            }
        )
        if s.get("SupportsSurgery"):
            # Pal Surgery Table: gold per surgery, and the implant it needs (None = gold only).
            # Implant ids containing "_Consumable_" are disposable; the others are reusable key items.
            passives[-1]["surgery_cost"] = s.get("SurgeryCost", 0)
            passives[-1]["surgery_item"] = s.get("SurgeryRequiredItem")

    moves = [
        {
            "code": a["InternalName"],
            "name": a["Name"],
            "element": a.get("ElementInternalName"),
            "power": a.get("Power"),
            "can_inherit": a.get("CanInherit", True),
        }
        for a in db["ActiveSkills"]
    ]

    # Child table: [parent1, parent2, child] as pal indexes. Gender-specific rows
    # are kept separately with their genders.
    pairs: list[list[int]] = []
    gendered: list[dict] = []
    for e in breeding["Breeding"]:
        p1, p2, c = e["Parent1InternalName"], e["Parent2InternalName"], e["ChildInternalName"]
        if p1 not in index or p2 not in index or c not in index:
            continue
        if e["Parent1Gender"] == "WILDCARD" and e["Parent2Gender"] == "WILDCARD":
            pairs.append([index[p1], index[p2], index[c]])
        else:
            gendered.append(
                {"p1": p1, "g1": e["Parent1Gender"].lower(), "p2": p2, "g2": e["Parent2Gender"].lower(), "child": c}
            )

    mech = db["BreedingMechanics"]
    OUT.mkdir(parents=True, exist_ok=True)

    def dump(name: str, obj) -> None:
        (OUT / name).write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    dump("pals.json", pals)
    dump("passives.json", passives)
    dump("moves.json", moves)
    dump(
        "breeding.json",
        {
            "pals": [p["code"] for p in pals],
            "pairs": pairs,
            "gendered": gendered,
            "passive_inherit_weights": [mech["PassiveInheritanceWeights"][str(i)] for i in range(1, 5)],
            "passive_random_weights": [mech["PassiveRandomWeights"][str(i)] for i in range(0, 4)],
            "iv_inherit_weights": mech["IVInheritanceWeights"],
        },
    )
    (OUT / "SOURCE.txt").write_text(
        f"Generated from Pal Calc data version {db.get('Version')} by scripts/build_gamedata.py.\n"
        "https://github.com/tylercamp/palcalc (MIT). See PALCALC-LICENSE.txt.\n",
        encoding="utf-8",
    )
    lic = src / "LICENSE.txt"
    if lic.exists():
        (OUT / "PALCALC-LICENSE.txt").write_text(lic.read_text(encoding="utf-8"), encoding="utf-8")
    print(f"{len(pals)} pals, {len(passives)} passives, {len(moves)} moves, {len(pairs)} pairs, {len(gendered)} gendered")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
