"""Vendored game data: species, passives, moves and the breeding table.

The data comes from Pal Calc (https://github.com/tylercamp/palcalc, MIT); see
data/SOURCE.txt and scripts/build_gamedata.py. Codes from the save are matched
case-insensitively, since the save and the game tables don't always agree on case
(e.g. `Sheepball` vs `SheepBall`).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

DATA = Path(__file__).parent / "data"


@dataclass(frozen=True)
class Species:
    index: int
    code: str
    name: str
    dex: int
    variant: bool
    breeding_power: int
    male_probability: float
    wild: bool
    rarity: int | None = None
    min_wild_level: int | None = None
    max_wild_level: int | None = None
    work: dict = field(default_factory=dict, hash=False, compare=False)

    @property
    def dex_label(self) -> str:
        return f"{self.dex}{'B' if self.variant else ''}" if self.dex > 0 else "—"


@dataclass(frozen=True)
class Passive:
    code: str
    name: str
    rank: int
    description: str | None
    standard: bool
    random_inherit: bool
    random_weight: int
    surgery_cost: int | None = None  # gold at the Pal Surgery Table; None = can't be implanted
    surgery_item: str | None = None  # implant item id, or None when gold alone is enough

    @property
    def surgery_disposable(self) -> bool:
        """The implant is used up (Rainbow and World Tree passives); others are reusable key items."""
        return bool(self.surgery_item and "_consumable_" in self.surgery_item.lower())


class GameData:
    def __init__(self, root: Path = DATA):
        def load(name: str):
            return json.loads((root / name).read_text(encoding="utf-8"))

        raw_pals = load("pals.json")
        self.species: list[Species] = [
            Species(
                index=i,
                code=p["code"],
                name=p["name"],
                dex=p["dex"],
                variant=p["variant"],
                breeding_power=p["breeding_power"],
                male_probability=p["male_probability"],
                wild=p["wild"],
                rarity=p.get("rarity"),
                min_wild_level=p.get("min_wild_level"),
                max_wild_level=p.get("max_wild_level"),
                work=p.get("work") or {},
            )
            for i, p in enumerate(raw_pals)
        ]
        self._species_by_code = {s.code.lower(): s for s in self.species}
        # Some variants share their base pal's name (ChickenPal_Gold is also "Chikipi"):
        # a name means the base pal.
        self._species_by_name: dict[str, Species] = {}
        for s in sorted(self.species, key=lambda s: s.variant):
            self._species_by_name.setdefault(s.name.lower(), s)
        self.passives: dict[str, Passive] = {}
        for p in load("passives.json"):
            self.passives.setdefault(p["code"].lower(), Passive(**p))
        self.moves: dict[str, dict] = {m["code"].lower(): m for m in load("moves.json")}

        b = load("breeding.json")
        order = [self._species_by_code[c.lower()].index for c in b["pals"]]
        n = len(self.species)
        # child[i][j]: child species index for parents i and j (any genders).
        self.child: list[list[int]] = [[-1] * n for _ in range(n)]
        for p1, p2, c in b["pairs"]:
            i, j, k = order[p1], order[p2], order[c]
            self.child[i][j] = k
            self.child[j][i] = k
        # (i, gender_i, j, gender_j) -> child index for gender-specific recipes.
        self.gendered: dict[tuple[int, str, int, str], int] = {}
        for g in b["gendered"]:
            i = self._species_by_code[g["p1"].lower()].index
            j = self._species_by_code[g["p2"].lower()].index
            k = self._species_by_code[g["child"].lower()].index
            self.gendered[(i, g["g1"], j, g["g2"])] = k
            self.gendered[(j, g["g2"], i, g["g1"])] = k
        self.gendered_pairs = {(i, j) for (i, _, j, _) in self.gendered}
        self.passive_inherit_weights: list[int] = b["passive_inherit_weights"]
        self.passive_random_weights: list[int] = b["passive_random_weights"]

    def find_species(self, code: str | None) -> Species | None:
        return self._species_by_code.get(code.lower()) if code else None

    def lookup_species(self, text: str | None) -> Species | None:
        """Find a species by code or English name, case-insensitively."""
        if not text:
            return None
        key = text.strip().lower()
        return self._species_by_code.get(key) or self._species_by_name.get(key)

    def find_passive(self, code: str | None) -> Passive | None:
        return self.passives.get(code.lower()) if code else None

    def species_name(self, code: str) -> str:
        s = self.find_species(code)
        return s.name if s else code

    def passive_name(self, code: str) -> str:
        p = self.find_passive(code)
        return p.name if p else code

    def breed(self, i: int, gi: str | None, j: int, gj: str | None) -> int:
        """Child species index for parents i and j. Gender matters only for a few recipes."""
        if (i, j) in self.gendered_pairs and gi and gj:
            k = self.gendered.get((i, gi, j, gj))
            if k is not None:
                return k
        return self.child[i][j]

    @cache
    def steps_to(self, target: int) -> tuple[int, ...]:
        """Lower bound on breeding steps from each species to `target`, with any partner."""
        n = len(self.species)
        inf = 10**6
        dist = [inf] * n
        dist[target] = 0
        changed = True
        while changed:
            changed = False
            for i in range(n):
                row = self.child[i]
                best = dist[i]
                for j in range(n):
                    k = row[j]
                    if k >= 0 and dist[k] + 1 < best:
                        best = dist[k] + 1
                if best < dist[i]:
                    dist[i] = best
                    changed = True
        return tuple(dist)


@cache
def gamedata() -> GameData:
    return GameData()
