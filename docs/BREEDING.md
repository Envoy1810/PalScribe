# Breeding solver

`POST /api/worlds/{id}/breeding/solve` finds the cheapest breeding chain to a target species with up to four wanted passives. The planner page (`/w/:id/breeding`) calls it.

## Data
`backend/src/palscribe/gamedata/data/` is generated from Pal Calc's `db.json` and `breeding.json` (https://github.com/tylercamp/palcalc, MIT) by `backend/scripts/build_gamedata.py`.
- The breeding table lists the child for every pair of the 301 breedable species.
- Two rows are gender-specific (Katress × Wixen). Those rows live in `gendered`, and `GameData.breed()` resolves them.
- `steps_to(target)` is a lower bound on breeding steps from each species to the target, assuming any partner. It's used for pruning.

## Odds (`breeding/rules.py`)
The parents' passives are pooled and deduplicated:
1. The game picks 1–4 of them, with weights 4/3/2/1.
2. It then adds 0–3 random passives, with weights 4/3/2/1, limited by the free slots.

`passive_probability(wanted, junk, junk_out)` gives the chance that the child keeps every wanted passive and ends up with exactly `junk_out` others. Random additions count as unwanted. Two effects are ignored, so the estimates are slightly pessimistic:
- the small chance that a random addition is a wanted passive;
- the game's random-selection bug.

## Search (`breeding/solver.py`)
- **Nodes.** Each node is a pal: owned (fixed gender, cost 0), wild (any gender, cost `wild_cost`), or bred.
- **Key.** Bred and wild nodes are keyed by `(species, wanted-passive mask, junk count)`.
- **Cost.** The expected number of eggs for the node's whole tree.
- **Gender.** Bred and wild pals have "any" gender. When a pairing needs a particular gender, that pal's last step costs `1/P(gender)` times as many eggs.
- **Order.** Cheapest-first, Knuth's generalisation of Dijkstra. Each finalised node is paired with every earlier one; numpy evaluates all partners at once. The first goal node finalised is the cheapest within the limits.
- **Pruning (heuristic):**
  - A child must improve on each parent: more wanted passives, closer to the target, or less junk.
  - Per species, drop a node that another node dominates: a superset of its wanted passives, with no more junk and no higher cost.
- **Junk is "at most".** A bred node with n junk means at most n. Its step succeeds on any egg with all its wanted passives and no more than n others, because a cleaner egg is at least as good. Pal Calc scores children the same way.
- **Shared junk.** When both parents are owned, junk passives they share are pooled once. Bred pals' junk is assumed distinct.
- **Limits.** Intermediate pals may carry at most 1 junk passive. The result carries 0, or `max_final_junk`. Default depth is 8, time limit 30 s.

The test case is one player's pals from a real save (681 pals, base workers included) with Solenne plus Artisan, Work Slave, Lucky and Serious. It takes about 4.5 s and gives a 4-step plan of about 45 expected eggs.

## Eggs and tracking
- **Eggs as candidates.** Bred eggs whose hatchling is known count as owned pals (`include_eggs`, on by default). Their cards show a "Hatch" badge.
- **Wild catches.** They show a "Catch" badge.
- **Legendaries.** Species that can only be bred from themselves (e.g. Jetragon) get a clear error unless you own one.
- **Tracking.** Each search result can be kept active, and any number of chains per world can be active at once; the Chains tab lists them with their progress. They are saved by the backend in `~/.palscribe/store/chains.json` (`src/planTracking.ts`, `palscribe/store.py`). When a chain is made, it records which pals already match each step. A step is then done when a new matching pal or bred egg appears, or when you tick it. Every step that feeds a done step counts as done too.

- **Passive sets.** The planner offers preset sets (`src/passiveSets.tsx`) based on common Palworld 1.0 builds: work speed, low-upkeep worker, party attacker, boss fighter, flying and ground mount. Sets the user saves go to `~/.palscribe/store/passive_sets.json`.

- **Swappable genders.** When neither parent of a step has a fixed gender (both are bred or caught) and the recipe doesn't depend on gender, any male + female pair works. The plan marks both with `gender_flexible` and the partner's species. The planner shows ⚥, "opposite gender to X" and ⇄ instead of "must be male/female", and step tracking accepts either gender. The cost still assumes the cheaper of the two assignments.
- **Ties at the goal.** When the cheapest goal has already been pushed, the search stops at the first node that costs as much, and returns that goal even if a tied node came off the heap first. Before this fix, using everyone's pals could return "no path" where one player's pals found one.

## Not modelled yet
- IVs
- Breeding items: cakes, mutation
- Farm time estimates
- Reusing one bred pal in two branches (it is counted twice)

## Compared with Pal Calc (checked 2026-12-18 against its `main` branch)
- **Passive odds.** `PalCalc.Solver/Probabilities/Passives.cs` was ported to Python and compared with `passive_probability`. All 115 combinations (0–4 wanted, 0–8 pool junk, every final count) match exactly. A 60k-trial Monte Carlo of the game rules agrees to within 0.005.
- **Same in both:**
  - species from the same breeding table
  - "at least as good" scoring of junk-tolerant children
  - gender handled by scaling the last step by 1/P(gender)
- **Pal Calc does that PalScribe doesn't yet:**
  - It scores plans by time, not eggs: breeding time per egg, incubation by egg size, and parallel farms and incubators.
  - It models IVs, Special Cakes, surgery and gender reversers.
  - Its wild pals may carry random passives and cost catch time.
  - It searches by breeding-step iterations with many result-pruning rules, rather than cheapest-first.
- **Not done:** the full plan wasn't compared with the Pal Calc app on the same save. That needs the Windows app run by hand.
