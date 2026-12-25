"""Breeding-chain solver.

Finds the cheapest breeding tree that ends in the target species carrying the wanted
passives, starting from owned pals (and, optionally, wild pals to catch).

Each candidate pal is a node with a species, a gender (fixed for owned pals, "any"
for bred or caught ones), a set of wanted passives and a count of unwanted ones
("junk"). Its cost is the expected number of eggs to produce it, summed over its
tree; a wild catch counts as `wild_cost` eggs.

The search is cheapest-first (Knuth's generalisation of Dijkstra to AND-trees):
nodes are finalised in order of cost, and each finalised node is paired with every
earlier one (vectorised with numpy). A child always costs more than its parents, so
the first target node finalised is the cheapest one within the limits.

Pruning, which can in rare cases miss the true optimum:
- A child must make progress over each parent: more wanted passives, a species
  fewer breeding steps from the target, or fewer junk passives.
- Per species, a node is dropped if another holds a superset of its wanted passives
  with no more junk and no higher cost.

Approximations, as in Pal Calc:
- Bred and caught pals have "any" gender. When a pairing needs a specific gender,
  that pal's last step costs 1/P(gender) times as many eggs.
- Random passive additions count as junk. Junk shared by two owned parents is
  counted once; bred pals' junk is assumed distinct.
- A node with n junk means "at most n": its step succeeds on any egg with all its
  wanted passives and no more than n others, as in Pal Calc.
- Reusing one bred pal in two branches is counted twice.
- IVs are not considered.

Gender reversers (`use_reversers`): a pal of the wrong gender can be flipped, so an owned
pal of either gender fits and a bred pal never costs extra eggs for its gender. A flip
costs `reverser_cost` (a fraction of an egg), so plans without flips win ties.

Pal Surgery Table (`surgery`): passives listed there can be added to the final pal for
gold (and an implant, which the caller has already checked). Any target pal whose
missing passives can all be added within `max_gold` is a goal; the new passives fill
empty slots first, then overwrite unwanted ones. As the search is cheapest-first, the
first such goal has the fewest expected eggs. Like Pal Calc, surgery only happens on
the final pal, never between breeding steps.
"""

from __future__ import annotations

import heapq
import time
from dataclasses import dataclass, field, replace
from itertools import count

import numpy as np

from palscribe.gamedata import GameData
from palscribe.model.models import Pal

from .rules import gender_probability, passive_probability_at_most

INF = float("inf")
MAX_JUNK_POOL = 8


@dataclass(slots=True, eq=False)
class Node:
    kind: str  # owned | wild | bred
    species: int
    gender: str | None  # fixed gender, or None for "any"
    mask: int  # wanted passives held, as bits over the wanted list
    junk: int  # number of unwanted passives
    cost: float
    depth: int = 0
    eggs: float = 0.0  # expected eggs for this node's own step (bred only)
    probability: float = 1.0
    pal: Pal | None = None
    junk_set: frozenset[str] | None = None  # owned only: the actual unwanted passives
    parents: tuple[Node, Node] | None = None
    parent_genders: tuple[str | None, str | None] = (None, None)


@dataclass
class SolveOptions:
    max_depth: int = 8
    allow_wild: bool = False
    wild_cost: float = 2.0
    max_intermediate_junk: int = 1
    max_final_junk: int = 0
    time_limit: float = 30.0
    max_nodes: int = 40000
    use_reversers: bool = False
    reverser_cost: float = 0.05  # in eggs: a tie-breaker, so flips are used only when they help
    surgery: dict[str, int] | None = None  # passive code -> gold, for passives the table can add
    max_gold: int | None = None  # None: no limit


@dataclass
class SolveResult:
    found: bool
    tree: Node | None
    reason: str | None = None
    stats: dict = field(default_factory=dict)
    options: SolveOptions = field(default_factory=SolveOptions)
    surgery: list[str] = field(default_factory=list)  # passives to add at the table, in order
    overwrite: int = 0  # unwanted passives those surgeries replace
    gold: int = 0


@dataclass(frozen=True)
class _Finish:
    """Per wanted-passive mask: what surgery the final pal still needs (bit i = wanted[i])."""

    ok: np.ndarray  # bool[16]: the missing passives can all be added within the budget
    count: np.ndarray  # int[16]: how many passives surgery adds
    gold: np.ndarray  # int[16]

    @staticmethod
    def build(wanted: list[str], opt: SolveOptions) -> _Finish:
        full = (1 << len(wanted)) - 1
        table = {k.lower(): g for k, g in (opt.surgery or {}).items()}
        budget = INF if opt.max_gold is None else opt.max_gold
        ok, cnt, gold = np.zeros(16, bool), np.zeros(16, np.int32), np.zeros(16, np.int64)
        for m in range(full + 1):
            missing = [w for i, w in enumerate(wanted) if not (m >> i) & 1]
            costs = [table.get(w.lower()) for w in missing]
            if all(c is not None for c in costs) and sum(costs) <= budget:  # type: ignore[arg-type]
                ok[m], cnt[m], gold[m] = True, len(missing), sum(costs)  # type: ignore[arg-type]
        return _Finish(ok, cnt, gold)

    def junk_left(self, mask: int, junk: int) -> int:
        """Unwanted passives left after surgery: new passives take empty slots, then replace junk."""
        free = 4 - bin(mask).count("1") - junk
        return junk - max(0, int(self.count[mask]) - free)


def need(node: Node, gender: str, gd: GameData, opt: SolveOptions | None = None) -> float:
    """Cost of `node` when it must have `gender`."""
    if node.gender == gender:
        return node.cost
    flip = opt.reverser_cost if opt and opt.use_reversers else None
    if node.gender is not None:
        return INF if flip is None else node.cost + flip
    if node.kind == "owned":  # genderless/unknown: usable either way
        return node.cost
    p = gender_probability(gd.species[node.species].male_probability, gender)
    if flip is not None:  # hatch or catch either gender; flip it if it's the wrong one
        return node.cost + flip * (1 - p)
    if p <= 0:
        return INF
    if node.kind == "wild":
        return node.cost / p
    return node.cost + node.eggs * (1 / p - 1)


def owned_nodes(pals: list[Pal], wanted: list[str], gd: GameData) -> list[Node]:
    """One node per useful owned pal: per (species, gender, wanted set), the fewest junk."""
    wanted_lower = [w.lower() for w in wanted]
    best: dict[tuple, Node] = {}
    for pal in pals:
        sp = gd.find_species(pal.species)
        if sp is None:
            continue  # humans and unknown species can't be bred
        mask = 0
        junk: set[str] = set()
        for p in set(x.lower() for x in pal.passives):
            if p in wanted_lower:
                mask |= 1 << wanted_lower.index(p)
            else:
                junk.add(p)
        node = Node(
            kind="owned", species=sp.index, gender=pal.gender, mask=mask, junk=len(junk), cost=0.0,
            pal=pal, junk_set=frozenset(junk),
        )
        key = (sp.index, pal.gender, mask)
        cur = best.get(key)
        if cur is None or (node.junk, -_iv(pal)) < (cur.junk, -_iv(cur.pal)):
            best[key] = node
    return list(best.values())


def _iv(pal: Pal | None) -> int:
    return pal.ivs.hp + pal.ivs.attack + pal.ivs.defense if pal else 0


_PT: np.ndarray | None = None


def _probability_table() -> np.ndarray:
    """P[wanted, junk_pool, junk_out]: keep all wanted, at most junk_out others."""
    global _PT
    if _PT is None:
        t = np.zeros((5, MAX_JUNK_POOL + 1, 5))
        for w in range(5):
            for j in range(MAX_JUNK_POOL + 1):
                for o in range(5):
                    t[w, j, o] = passive_probability_at_most(w, j, o)
        _PT = t
    return _PT


class _Arrays:
    """Growable column arrays describing the finalised nodes."""

    def __init__(self, cap: int):
        self.n = 0
        self.species = np.zeros(cap, np.int32)
        self.mask = np.zeros(cap, np.int32)
        self.junk = np.zeros(cap, np.int32)
        self.depth = np.zeros(cap, np.int32)
        self.cost_m = np.zeros(cap)  # cost when it must be male
        self.cost_f = np.zeros(cap)

    def add(self, n: Node, gd: GameData, opt: SolveOptions) -> None:
        i = self.n
        self.species[i] = n.species
        self.mask[i] = n.mask
        self.junk[i] = n.junk
        self.depth[i] = n.depth
        self.cost_m[i] = need(n, "male", gd, opt)
        self.cost_f[i] = need(n, "female", gd, opt)
        self.n += 1


def solve(
    pals: list[Pal],
    target: str,
    wanted: list[str],
    gd: GameData,
    options: SolveOptions | None = None,
) -> SolveResult:
    opt = options or SolveOptions()
    started = time.perf_counter()
    target_sp = gd.lookup_species(target)
    if target_sp is None:
        return SolveResult(False, None, f"Unknown species {target!r}")
    wanted = list(dict.fromkeys(w for w in wanted if w))
    if len(wanted) > 4:
        return SolveResult(False, None, "A pal can have at most 4 passives")
    if not wanted:
        # No passives asked for means "just this pal": any passives are fine. Read literally
        # ("exactly none") it is impossible whenever the parents have passives, because a child
        # always inherits at least one of them.
        opt = replace(opt, max_final_junk=4)
    t = target_sp.index
    full = (1 << len(wanted)) - 1
    steps_list = gd.steps_to(t)
    steps = np.array([min(s, 99) for s in steps_list], np.int32)
    child = np.array(gd.child, np.int32)
    pt = _probability_table()
    popcount = np.array([bin(i).count("1") for i in range(16)], np.int32)
    n_species = len(gd.species)

    start = owned_nodes(pals, wanted, gd)
    if opt.allow_wild:
        start += [
            Node(kind="wild", species=s.index, gender=None, mask=0, junk=0, cost=opt.wild_cost)
            for s in gd.species
            if s.wild
        ]
    if all(steps_list[s.index] >= 10**6 for s in gd.species if s.index != t):
        # Legendaries like Jetragon only come from two parents of their own species.
        if not any(n.species == t for n in start):
            return SolveResult(
                False, None,
                f"{target_sp.name} can only be bred from two {target_sp.name}, and you have none to start from",
            )
        start = [n for n in start if n.species == t]
    fin = _Finish.build(wanted, opt)
    held = 0
    for n in start:
        held |= n.mask
    for i, w in enumerate(wanted):
        if w.lower() in {k.lower() for k in (opt.surgery or {})}:
            held |= 1 << i  # the table can add it, if the budget allows
    missing = [w for i, w in enumerate(wanted) if not held >> i & 1]
    if missing:
        names = ", ".join(gd.passive_name(m) for m in missing)
        only_self = all(steps_list[s.index] >= 10**6 for s in gd.species if s.index != t)
        where = f"None of your {target_sp.name}" if only_self else "None of your pals"
        hint = f" ({target_sp.name} can only be bred from {target_sp.name})" if only_self else ""
        return SolveResult(False, None, f"{where} has: {names}{hint}")

    def is_goal(n: Node) -> bool:
        return n.species == t and bool(fin.ok[n.mask]) and fin.junk_left(n.mask, n.junk) <= opt.max_final_junk

    # Best cost per "any gender" key (species, mask, junk); owned pals are kept apart.
    best_cost = np.full((n_species, 16, 5), INF)
    best: dict[tuple, Node] = {}
    by_species: dict[int, list[Node]] = {}
    heap: list[tuple[float, int, int, Node]] = []
    tie = count()

    def key_of(n: Node) -> tuple:
        if n.kind == "owned":
            return (n.species, n.gender, n.mask, n.junk, n.pal.instance_id if n.pal else None)
        return (n.species, n.mask, n.junk)

    def push(n: Node) -> bool:
        key = key_of(n)
        cur = best.get(key)
        if cur is not None and (cur.cost, cur.depth) <= (n.cost, n.depth):
            return False
        if n.kind != "owned":
            for o in by_species.get(n.species, ()):
                if o.mask | n.mask == o.mask and o.junk <= n.junk and o.cost <= n.cost:
                    return False
            by_species.setdefault(n.species, []).append(n)
            best_cost[n.species, n.mask, n.junk] = n.cost
        best[key] = n
        heapq.heappush(heap, (n.cost, n.depth, next(tie), n))
        return True

    for n in start:
        push(n)

    arrays = _Arrays(opt.max_nodes + 1)
    done: list[Node] = []
    owned_done: list[tuple[int, frozenset[str]]] = []  # (index in done, junk set)
    goal: Node | None = None
    goal_cost = INF
    goal_node: Node | None = None  # cheapest goal pushed so far (may not be popped yet)
    pairs = 0
    reason = None
    # Target pals that surgery can finish may carry as many extra passives as it overwrites.
    finish_limit = np.where(fin.ok, opt.max_final_junk + fin.count, -1)
    finish_limit[full] = opt.max_final_junk if fin.ok[full] else -1
    max_j = int(min(4, max(opt.max_intermediate_junk, finish_limit.max())))

    while heap:
        cost, _, _, x = heapq.heappop(heap)
        if best.get(key_of(x)) is not x:
            continue
        if is_goal(x):
            goal = x
            break
        if cost >= goal_cost:
            # Nothing left can beat the goal already found. Take it even if a node with
            # the same cost came off the heap first (ties are common with many owned pals).
            goal = best.get(key_of(goal_node)) or goal_node
            break
        if len(done) >= opt.max_nodes:
            reason = "Search limit reached"
            break
        if time.perf_counter() - started > opt.time_limit:
            reason = "Time limit reached"
            break
        n = arrays.n
        arrays.add(x, gd, opt)
        done.append(x)
        if x.junk_set is not None:
            owned_done.append((n, x.junk_set))
        if n == 0:
            continue
        pairs += n

        ysp = arrays.species[:n]
        ymask = arrays.mask[:n]
        yjunk = arrays.junk[:n]
        c = child[x.species, ysp]
        depth_c = np.maximum(arrays.depth[:n], x.depth) + 1
        cs = np.where(c >= 0, c, 0)
        steps_c = steps[cs]
        ok = (c >= 0) & (depth_c <= opt.max_depth) & (steps_c <= opt.max_depth - depth_c)
        # Gender assignment: x male + y female, or x female + y male.
        xm, xf = need(x, "male", gd, opt), need(x, "female", gd, opt)
        c1 = xm + arrays.cost_f[:n]
        c2 = xf + arrays.cost_m[:n]
        base = np.minimum(c1, c2)
        x_is_male = c1 <= c2
        ok &= np.isfinite(base) & (base + steps_c < goal_cost)
        m = ymask | x.mask
        wn = popcount[m]
        junk_pool = yjunk + x.junk
        if x.junk_set:
            # Owned x owned: shared unwanted passives are pooled once.
            for i, js in owned_done[:-1]:
                if js:
                    junk_pool[i] -= len(x.junk_set & js)
        jp = np.minimum(junk_pool, MAX_JUNK_POOL)
        goal_limit = np.where(cs == t, finish_limit[m], -1)
        # A full target pal must meet the final limit; a partial one can also be a parent.
        limit_all = np.where(
            goal_limit < 0,
            opt.max_intermediate_junk,
            np.where(m == full, goal_limit, np.maximum(goal_limit, opt.max_intermediate_junk)),
        )
        no_gain_y = (m == ymask) & (steps_c >= steps[ysp])
        no_gain_x = (m == x.mask) & (steps_c >= steps[x.species])
        for junk_out in range(max_j + 1):
            p = pt[wn, jp, junk_out]
            sel = ok & (junk_out <= limit_all) & (p > 0)
            sel &= ~(no_gain_y & (junk_out >= yjunk)) & ~(no_gain_x & (junk_out >= x.junk))
            with np.errstate(divide="ignore"):
                cost_c = base + 1.0 / np.where(p > 0, p, 1.0)
            sel &= cost_c < best_cost[cs, m, junk_out]
            sel &= cost_c < goal_cost
            for i in np.nonzero(sel)[0]:
                y = done[i]
                gx, gy = ("male", "female") if x_is_male[i] else ("female", "male")
                ch = Node(
                    kind="bred", species=int(cs[i]), gender=None, mask=int(m[i]), junk=junk_out,
                    cost=float(cost_c[i]), depth=int(depth_c[i]), eggs=float(1.0 / p[i]),
                    probability=float(p[i]), parents=(x, y), parent_genders=(gx, gy),
                )
                if push(ch) and is_goal(ch):
                    if ch.cost < goal_cost:
                        goal_cost, goal_node = ch.cost, ch
        # Gender-specific recipes have no entry in the child table.
        for i in np.nonzero(c < 0)[0]:
            _pair_gendered(x, done[i], gd, opt, push, steps_list)

    stats = {
        "seconds": round(time.perf_counter() - started, 3),
        "start_nodes": len(start),
        "expanded": len(done),
        "pairs": pairs,
    }
    if goal is None:
        return SolveResult(False, None, reason or "No breeding path found within the limits", stats, opt)
    add = [w for i, w in enumerate(wanted) if not (goal.mask >> i) & 1]
    return SolveResult(
        True, goal, None, stats, opt,
        surgery=add,
        overwrite=goal.junk - fin.junk_left(goal.mask, goal.junk),
        gold=int(fin.gold[goal.mask]),
    )


def _pair_gendered(x: Node, y: Node, gd: GameData, opt: SolveOptions, push, steps) -> None:
    for gx, gy in (("male", "female"), ("female", "male")):
        cx, cy = need(x, gx, gd, opt), need(y, gy, gd, opt)
        if cx == INF or cy == INF:
            continue
        c = gd.breed(x.species, gx, y.species, gy)
        depth = max(x.depth, y.depth) + 1
        if c < 0 or depth > opt.max_depth or steps[c] > opt.max_depth - depth:
            continue
        mask = x.mask | y.mask
        shared = len(x.junk_set & y.junk_set) if x.junk_set and y.junk_set else 0
        junk_pool = min(x.junk + y.junk - shared, MAX_JUNK_POOL)
        for junk_out in range(opt.max_intermediate_junk + 1):
            p = passive_probability_at_most(mask.bit_count(), junk_pool, junk_out)
            if p > 0:
                push(
                    Node(
                        kind="bred", species=c, gender=None, mask=mask, junk=junk_out,
                        cost=cx + cy + 1 / p, depth=depth, eggs=1 / p, probability=p,
                        parents=(x, y), parent_genders=(gx, gy),
                    )
                )
