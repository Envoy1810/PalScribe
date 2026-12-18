// Breeding plans saved per world in localStorage, and checking their steps
// against the live save: a step is done once a pal (or bred egg) matching its
// child shows up that wasn't there when the plan was made.
import type { BreedPlan, Egg, Pal, PlanPal } from "./api";

export interface StoredPlan {
  plan: BreedPlan;
  query: string; // the planner's URL params when it was solved
  savedAt: string;
  baseline: Record<number, string[]>; // step -> instance ids that already matched
  manual: number[]; // steps ticked by hand
}

const key = (worldId: string) => `palscribe.plan.${worldId}`;

export function loadPlan(worldId: string): StoredPlan | null {
  try {
    const raw = localStorage.getItem(key(worldId));
    return raw ? (JSON.parse(raw) as StoredPlan) : null;
  } catch {
    return null;
  }
}

export function savePlan(worldId: string, plan: StoredPlan | null) {
  if (plan) localStorage.setItem(key(worldId), JSON.stringify(plan));
  else localStorage.removeItem(key(worldId));
}

/** Owned pals plus the hatchlings of bred eggs. */
export function candidatePals(pals: Pal[] | undefined, eggs: Egg[] | undefined): Pal[] {
  return [...(pals ?? []), ...(eggs ?? []).flatMap((e) => (e.hatchling ? [e.hatchling] : []))];
}

/** Does `pal` satisfy a plan node: same species, all its wanted passives, no more junk, right gender. */
export function matchesNode(pal: Pal, node: PlanPal, wanted: string[]): boolean {
  if (pal.species.toLowerCase() !== node.species.toLowerCase()) return false;
  if (node.gender && pal.gender && pal.gender !== node.gender) return false;
  const have = new Set(pal.passives.map((p) => p.toLowerCase()));
  if (!node.passives.every((p) => have.has(p.toLowerCase()))) return false;
  const wantedSet = new Set(wanted.map((w) => w.toLowerCase()));
  const extra = pal.passives.filter((p) => !wantedSet.has(p.toLowerCase())).length;
  // Holding extra wanted passives is fine; unwanted ones count against the node's junk allowance.
  return extra <= node.junk;
}

export function planNodes(plan: BreedPlan): Map<number, PlanPal> {
  const m = new Map<number, PlanPal>();
  const walk = (n: PlanPal) => {
    m.set(n.id, n);
    n.parents.forEach(walk);
  };
  if (plan.tree) walk(plan.tree);
  return m;
}

/** Per step, the matching pals that exist right now. */
export function stepMatches(plan: BreedPlan, pals: Pal[]): Map<number, Pal[]> {
  const nodes = planNodes(plan);
  const out = new Map<number, Pal[]>();
  for (const s of plan.steps) {
    const child = nodes.get(s.child_id)!;
    out.set(
      s.number,
      pals.filter((p) => matchesNode(p, child, plan.passives)),
    );
  }
  return out;
}

export interface StepStatus {
  done: boolean;
  how: "save" | "manual" | "later" | null; // found in save, ticked, or a later step already done
  found: Pal | null;
}

/** Work out which steps are done. A done step makes every step feeding into it done too. */
export function stepStatus(stored: StoredPlan, pals: Pal[]): Map<number, StepStatus> {
  const { plan } = stored;
  const nodes = planNodes(plan);
  const matches = stepMatches(plan, pals);
  const stepByChild = new Map(plan.steps.map((s) => [s.child_id, s.number]));
  const status = new Map<number, StepStatus>();
  for (const s of plan.steps) {
    const before = new Set(stored.baseline[s.number] ?? []);
    const fresh = (matches.get(s.number) ?? []).find((p) => !before.has(p.instance_id)) ?? null;
    if (fresh) status.set(s.number, { done: true, how: "save", found: fresh });
    else if (stored.manual.includes(s.number)) status.set(s.number, { done: true, how: "manual", found: null });
    else status.set(s.number, { done: false, how: null, found: null });
  }
  const markFeeders = (node: PlanPal) => {
    for (const parent of node.parents) {
      const step = stepByChild.get(parent.id);
      if (step !== undefined && !status.get(step)!.done) status.set(step, { done: true, how: "later", found: null });
      markFeeders(parent);
    }
  };
  for (const s of plan.steps) if (status.get(s.number)!.done) markFeeders(nodes.get(s.child_id)!);
  return status;
}

export function baselineFor(plan: BreedPlan, pals: Pal[]): Record<number, string[]> {
  const out: Record<number, string[]> = {};
  for (const [step, list] of stepMatches(plan, pals)) out[step] = list.map((p) => p.instance_id);
  return out;
}
