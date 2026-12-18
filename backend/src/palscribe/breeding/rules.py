"""Passive inheritance probabilities.

Model (Pal Calc's PALWORLD-BREEDING-MECHANICS.md, game 1.0):
1. The parents' passives are combined and deduplicated (pool of n).
2. The game rolls how many to inherit, r = 1..4 (weights 4/3/2/1), and the child takes
   min(r, n) of them, chosen uniformly.
3. It rolls q = 0..3 random additions (weights 4/3/2/1), limited by the free slots
   (4 minus inherited).

We treat random additions as unwanted ("junk"). The rare chance that a random
addition is a wanted passive, and the random-selection bug, are ignored, so the
estimates are slightly conservative.
"""

from __future__ import annotations

from functools import cache
from math import comb

INHERIT_WEIGHTS = (4, 3, 2, 1)  # r = 1..4
RANDOM_WEIGHTS = (4, 3, 2, 1)  # q = 0..3


@cache
def passive_probability(wanted: int, junk: int, junk_out: int) -> float:
    """P(child inherits all `wanted` passives and ends with exactly `junk_out` others).

    `wanted` and `junk` are the counts of distinct wanted and unwanted passives in
    the parents' combined pool. The child's other passives are inherited junk plus
    random additions.
    """
    n = wanted + junk
    if wanted > 4 or junk_out < 0 or wanted + junk_out > 4:
        return 0.0
    w_inh = sum(INHERIT_WEIGHTS)
    w_rand = sum(RANDOM_WEIGHTS)
    total = 0.0
    for r, wr in enumerate(INHERIT_WEIGHTS, start=1):
        m = min(r, n)
        inherited_junk = m - wanted
        if inherited_junk < 0 or inherited_junk > junk:
            continue
        p_choice = comb(junk, inherited_junk) / comb(n, m) if n else 1.0
        for q, wq in enumerate(RANDOM_WEIGHTS):
            added = min(q, 4 - m)
            if inherited_junk + added == junk_out:
                total += (wr / w_inh) * (wq / w_rand) * p_choice
    return total


def gender_probability(male_probability: float, gender: str) -> float:
    return male_probability if gender == "male" else 1.0 - male_probability


def passive_probability_at_most(wanted: int, junk: int, max_junk_out: int) -> float:
    """P(child inherits all `wanted` passives and has at most `max_junk_out` others).

    A cleaner child is at least as useful, so a step that tolerates junk succeeds on
    any of these outcomes (Pal Calc scores children the same way).
    """
    return sum(passive_probability(wanted, junk, j) for j in range(max_junk_out + 1))
