"""Turn a solver tree into API models: a nested tree plus an ordered step list."""

from __future__ import annotations

from itertools import count
from typing import Literal

from pydantic import BaseModel, Field

from palscribe.gamedata import GameData
from palscribe.model.models import Pal

from .solver import Node, SolveResult


class BreedRequest(BaseModel):
    target: str = Field(description="species code or English name")
    passives: list[str] = Field(default_factory=list, max_length=4, description="passive codes")
    owners: list[str] | None = Field(None, description="use these players' pals (plus base workers); null = everyone's")
    owner: str | None = Field(None, description="deprecated: one player; used when `owners` is null")
    include_base: bool = True
    allow_wild: bool = False
    include_eggs: bool = Field(True, description="treat unhatched bred eggs (with known passives) as owned pals")
    max_final_junk: int = Field(0, ge=0, le=3, description="extra unwanted passives allowed on the result")
    max_depth: int = Field(8, ge=1, le=12)
    use_reversers: bool = Field(False, description="allow gender reversers to flip a pal's gender")
    use_surgery: bool = Field(False, description="allow the Pal Surgery Table to add passives to the final pal")
    max_gold: int | None = Field(None, ge=0, le=10**9, description="surgery budget; null = no limit")


class PlanPal(BaseModel):
    id: int
    kind: Literal["owned", "wild", "bred"]
    species: str
    gender: str | None = Field(description="owned: actual gender; else the gender this step needs, if any")
    gender_flexible: bool = Field(
        default=False,
        description="True when this pal and its breeding partner just need opposite genders (either way round)",
    )
    gender_partner: str | None = Field(default=None, description="the partner's species when gender_flexible")
    reverser: Literal["flip", "if_needed"] | None = Field(
        default=None,
        description="flip: this owned pal has the other gender, flip it with a gender reverser; "
        "if_needed: flip it if it hatches (or is caught) with the wrong gender",
    )
    passives: list[str] = Field(description="wanted passives this pal carries")
    junk: int = Field(description="number of unwanted passives")
    pal: Pal | None = None
    probability: float | None = None
    expected_eggs: float | None = None
    total_eggs: float
    parents: list[PlanPal] = Field(default_factory=list)


class PlanStep(BaseModel):
    number: int
    child_id: int
    child_species: str
    child_passives: list[str]
    child_junk: int
    parent_ids: tuple[int, int]
    probability: float
    expected_eggs: float


class SurgeryPassive(BaseModel):
    code: str
    gold: int
    implant: str | None = Field(None, description="implant item id, or null when gold alone is enough")
    disposable: bool = Field(False, description="the implant is used up")


class SurgeryPlan(BaseModel):
    """Pal Surgery Table work on the final pal, after the last breeding step."""

    pal_id: int = Field(description="the plan pal (the tree's root) to operate on")
    add: list[SurgeryPassive] = Field(max_length=4)
    overwrite: int = Field(0, ge=0, le=4, description="unwanted passives the new ones replace")
    gold: int = Field(ge=0)


class BreedPlan(BaseModel):
    found: bool
    reason: str | None = None
    target: str
    passives: list[str]
    total_eggs: float | None = None
    steps: list[PlanStep] = Field(default_factory=list)
    tree: PlanPal | None = None
    surgery: SurgeryPlan | None = None
    reversers: int = Field(0, description="gender reversers this plan surely uses")
    reversers_if_needed: int = Field(0, description="more it may use, if bred or caught pals have the wrong gender")
    stats: dict = Field(default_factory=dict)


def to_plan(result: SolveResult, target: str, wanted: list[str], gd: GameData) -> BreedPlan:
    plan = BreedPlan(found=result.found, reason=result.reason, target=target, passives=wanted, stats=result.stats)
    if not result.tree:
        return plan
    use_reversers = result.options.use_reversers

    # Keyed by (solver node, gender it must have): a bred pal reused with the other gender
    # is a separate pal, so it gets its own entry and id.
    ids: dict[tuple[int, str | None], PlanPal] = {}
    next_id = count(1)  # not len(ids), which repeats ids once an entry is replaced
    steps: list[PlanStep] = []

    def names(mask: int) -> list[str]:
        return [w for i, w in enumerate(wanted) if mask >> i & 1]

    def walk(n: Node, need_gender: str | None) -> PlanPal:
        # A bred pal reused in two branches is shown (and counted) in both.
        if n.kind == "bred" and (id(n), need_gender) in ids:
            return ids[(id(n), need_gender)]
        parents = []
        if n.parents:
            a, b = n.parents
            ga, gb = n.parent_genders
            parents = [walk(a, ga), walk(b, gb)]
            # Neither gender is fixed (both bred or caught) and the recipe isn't gender-specific:
            # any male + female pair works, so the genders shown can be swapped.
            if (
                a.kind != "owned"
                and b.kind != "owned"
                and (a.species, b.species) not in gd.gendered_pairs
            ):
                parents[0] = parents[0].model_copy(update={"gender_flexible": True, "gender_partner": gd.species[b.species].code})
                parents[1] = parents[1].model_copy(update={"gender_flexible": True, "gender_partner": gd.species[a.species].code})
        reverser = None
        if use_reversers and need_gender:
            if n.kind == "owned" and n.gender and n.gender != need_gender:
                reverser = "flip"
            elif n.kind != "owned":
                reverser = "if_needed"
        node = PlanPal(
            id=next(next_id),
            reverser=reverser,
            kind=n.kind,  # type: ignore[arg-type]
            species=gd.species[n.species].code,
            gender=n.gender if n.kind == "owned" else need_gender,
            passives=names(n.mask),
            junk=n.junk,
            pal=n.pal,
            probability=n.probability if n.kind == "bred" else None,
            expected_eggs=n.eggs if n.kind == "bred" else None,
            total_eggs=n.cost,
            parents=parents,
        )
        ids[(id(n), need_gender)] = node
        if n.kind == "bred":
            steps.append(
                PlanStep(
                    number=len(steps) + 1,
                    child_id=node.id,
                    child_species=node.species,
                    child_passives=node.passives,
                    child_junk=node.junk,
                    parent_ids=(parents[0].id, parents[1].id),
                    probability=n.probability,
                    expected_eggs=n.eggs,
                )
            )
        return node

    plan.tree = walk(result.tree, None)
    plan.steps = steps
    plan.total_eggs = result.tree.cost

    # A pair that just needs opposite genders (either way round) never needs a flip.
    def tally(n: PlanPal, seen: set[int]) -> None:
        if n.id in seen:
            return
        seen.add(n.id)
        if n.reverser == "flip":
            plan.reversers += 1
        elif n.reverser == "if_needed" and not n.gender_flexible:
            plan.reversers_if_needed += 1
        for parent in n.parents:
            tally(parent, seen)

    tally(plan.tree, set())
    if result.surgery:
        add = []
        for code in result.surgery:
            p = gd.find_passive(code)
            add.append(
                SurgeryPassive(
                    code=code,
                    gold=(p.surgery_cost or 0) if p else 0,
                    implant=p.surgery_item if p else None,
                    disposable=p.surgery_disposable if p else False,
                )
            )
        plan.surgery = SurgeryPlan(pal_id=plan.tree.id, add=add, overwrite=result.overwrite, gold=result.gold)
    return plan
