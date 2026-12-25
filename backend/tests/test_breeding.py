import pytest

from palscribe.breeding.plan import to_plan
from palscribe.breeding.rules import passive_probability
from palscribe.breeding.solver import SolveOptions, solve
from palscribe.gamedata import gamedata
from palscribe.model.models import Location, Pal


@pytest.fixture(scope="module")
def gd():
    return gamedata()


def pal(species, gender, passives, n=[0]):
    n[0] += 1
    return Pal(
        instance_id=f"pal-{n[0]}", character_id=species, species=species, gender=gender,
        passives=passives, location=Location(kind="palbox"),
    )


@pytest.mark.parametrize(
    "wanted,junk,out,expected",
    [
        (4, 0, 0, 0.1),  # must roll 4 inherited; no free slots for random adds
        (2, 0, 0, 0.6 * 0.4),  # roll >= 2, then no random adds
        (1, 0, 0, 0.4),  # any roll keeps the only passive; no random adds
        (1, 1, 0, 0.4 * 0.5 * 0.4),  # roll 1, pick the wanted one, no random adds
        (0, 0, 0, 0.4),
        (0, 0, 2, 0.2),
        (3, 2, 0, 0.2 / 10 * 0.4),  # roll exactly 3, pick the wanted 3 of 5 (1 in 10), no adds
    ],
)
def test_passive_probability(wanted, junk, out, expected):
    assert passive_probability(wanted, junk, out) == pytest.approx(expected)


def test_passive_probability_sums_to_one():
    # Over all outcomes for a pool with only wanted passives: P(keep all, any junk) for 1 wanted is 1.
    assert sum(passive_probability(1, 0, j) for j in range(4)) == pytest.approx(1.0)


def test_gamedata_lookup(gd):
    assert gd.lookup_species("solenne").code == "MonochromeQueen"
    assert gd.find_species("Sheepball").code == "SheepBall"
    assert gd.passive_name("CraftSpeed_up2") == "Artisan"
    assert gd.lookup_species("Chikipi").code == "ChickenPal"  # not the ChickenPal_Gold variant
    t = gd.find_species("MonochromeQueen").index
    assert gd.child[t][t] == t
    assert max(gd.steps_to(t)) < 10


def test_solve_combines_two_parents(gd):
    pals = [
        pal("MonochromeQueen", "male", ["CraftSpeed_up2", "PAL_CorporateSlave"]),
        pal("MonochromeQueen", "female", ["Rare", "CraftSpeed_up1"]),
    ]
    wanted = ["CraftSpeed_up2", "PAL_CorporateSlave", "Rare", "CraftSpeed_up1"]
    r = solve(pals, "MonochromeQueen", wanted, gd)
    assert r.found
    assert r.tree.cost == pytest.approx(10.0)
    plan = to_plan(r, "MonochromeQueen", wanted, gd)
    assert len(plan.steps) == 1
    assert sorted(plan.tree.passives) == sorted(wanted)
    assert {p.pal.instance_id for p in plan.tree.parents} == {pals[0].instance_id, pals[1].instance_id}


def test_no_passives_means_any_passives(gd):
    # Quivern x Azurmane -> Orserk (a Palworld 1.1 recipe). Parents with passives always pass on
    # at least one, so "exactly no passives" would be impossible; no passives means "just the pal".
    pals = [pal("SkyDragon", "male", ["Stamina_Up_1"]), pal("BlueThunderHorse", "female", ["CoolTimeReduction_Up_2"])]
    r = solve(pals, "ThunderDragonMan", [], gd)
    assert r.found, r.reason
    plan = to_plan(r, "ThunderDragonMan", [], gd)
    assert len(plan.steps) == 1
    assert plan.steps[0].probability == pytest.approx(1.0)
    assert {p.pal.instance_id for p in plan.tree.parents} == {pals[0].instance_id, pals[1].instance_id}


def test_plan_ids_unique_when_bred_pal_reused_with_other_gender(gd):
    from palscribe.breeding.solver import Node, SolveResult

    def owned(code, gender):
        return Node(kind="owned", species=gd.find_species(code).index, gender=gender, mask=0, junk=0,
                    cost=0, pal=pal(code, gender, []))

    def bred(code, a, b, genders):
        return Node(kind="bred", species=gd.find_species(code).index, gender=None, mask=0, junk=0,
                    cost=1, eggs=1, parents=(a, b), parent_genders=genders)

    # `reused` is needed male in one branch and female in the other: two different pals.
    # An owned pal used in several steps (like a Mau Lv 7 in four of them) also broke the ids.
    mau = owned("SheepBall", "female")
    reused = bred("SheepBall", owned("SheepBall", "male"), mau, ("male", "female"))
    left = bred("SheepBall", reused, mau, ("male", "female"))
    root = bred("SheepBall", left, reused, ("male", "female"))
    plan = to_plan(SolveResult(True, root), "SheepBall", [], gd)

    seen: list[int] = []
    def walk(n):
        seen.append(n.id)
        for p in n.parents:
            walk(p)
    walk(plan.tree)
    assert len(seen) == len(set(seen))  # each card is its own pal
    assert len(plan.steps) == 4 and plan.steps[-1].child_id == plan.tree.id


def test_solve_already_owned(gd):
    pals = [pal("MonochromeQueen", "female", ["Rare"])]
    r = solve(pals, "Solenne", ["Rare"], gd)
    assert r.found and r.tree.kind == "owned" and r.tree.cost == 0


def test_solve_same_gender_cannot_breed(gd):
    pals = [
        pal("MonochromeQueen", "male", ["CraftSpeed_up2"]),
        pal("MonochromeQueen", "male", ["Rare"]),
    ]
    r = solve(pals, "MonochromeQueen", ["CraftSpeed_up2", "Rare"], gd, SolveOptions(time_limit=5))
    assert not r.found


def test_solve_reports_missing_passive(gd):
    r = solve([pal("MonochromeQueen", "male", [])], "MonochromeQueen", ["Rare"], gd)
    assert not r.found and "Lucky" in r.reason


def test_at_most_counts_cleaner_outcomes():
    from palscribe.breeding.rules import passive_probability_at_most

    # Pal Calc's README example: 2 wanted + 2 junk in the pool, at most 1 junk -> 2% + 5.5%
    assert passive_probability(2, 2, 0) == pytest.approx(0.02)
    assert passive_probability(2, 2, 1) == pytest.approx(0.055)
    assert passive_probability_at_most(2, 2, 1) == pytest.approx(0.075)


def test_shared_junk_counted_once(gd):
    pals = [
        pal("MonochromeQueen", "male", ["Rare", "MoveSpeed_up_2"]),
        pal("MonochromeQueen", "female", ["CraftSpeed_up2", "MoveSpeed_up_2"]),
    ]
    r = solve(pals, "MonochromeQueen", ["Rare", "CraftSpeed_up2"], gd)
    # Pool is Lucky, Artisan, Runner (3, not 4): roll 2 (30%) x pick both (1/3) x no random (40%) = 4%
    assert r.found and r.tree.cost == pytest.approx(25.0)


def test_self_only_species_explains_itself(gd):
    r = solve([pal("MonochromeQueen", "male", ["Rare"])], "Jetragon", ["Rare"], gd, SolveOptions(allow_wild=True))
    assert not r.found and "only be bred from" in r.reason


def test_encyclopedia_joins_wiki_and_breeding_data():
    from palscribe.gamedata.encyclopedia import encyclopedia, parents

    e = {x["code"].lower(): x for x in encyclopedia()}
    sol = e["monochromequeen"]
    assert sol["name"] == "Solenne" and sol["elements"] == ["Dark", "Neutral"] and sol["can_breed"]
    assert sol["partner"]["scale"] and len(sol["partner"]["scale"][0]["values"]) == 5
    assert e["winggolem"]["has_wiki_data"]  # wiki typo "WingGolen" matched by name
    assert all(x["code"] for x in e.values())
    anubis = parents("Anubis")
    assert anubis and all({"a", "b"} <= p.keys() for p in anubis)
