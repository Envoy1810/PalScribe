// Breeding chains saved per world (on this computer, via the backend), and checking their steps
// against the live save: a step is done once a pal (or bred egg) matching its
// child shows up that wasn't there when the plan was made.
import { useEffect, useMemo } from "react";
import { useStoredDoc, type BreedPlan, type Egg, type Pal, type PlanPal, type TeamChain } from "./api";

export interface StoredPlan {
  id: string;
  active: boolean; // kept active: listed on the Chains page and tracked until removed
  plan: BreedPlan;
  query: string; // the planner's URL params when it was solved
  savedAt: string;
  baseline: Record<number, string[]>; // step -> instance ids that already matched
  manual: number[]; // steps ticked by hand
  imported?: { world: string; sameWorld: boolean; at: string }; // came from a chains file or code
  team?: { owner: string; mine: boolean }; // a team chain (shown from the team's data, not stored here)
  tickedBy?: Record<number, string>; // team chains: who ticked each step by hand
}

/** Per world: every kept chain, plus at most one unkept latest result. */
export interface WorldChains {
  chains: StoredPlan[];
  current: string | null; // the chain shown on the Breeding page
  hiddenTeam?: string[]; // team chains this player hid
}
type ChainsDoc = Record<string, WorldChains>;

const empty: WorldChains = { chains: [], current: null };

/** Breeding chains for one world, saved on this computer by the backend. */
export function useChains(worldId: string) {
  const doc = useStoredDoc<ChainsDoc>("chains", {});
  const raw = doc.data[worldId] ?? empty;
  const mine = useMemo(
    () => ({ ...raw, chains: raw.chains.map((c) => ({ ...c, plan: repairPlan(c.plan) })) }),
    [raw],
  );

  // One-time move of a plan saved by older versions in the browser's localStorage.
  useEffect(() => {
    if (!doc.ready || doc.data[worldId]) return;
    for (const k of [`palscribe.plan.${worldId}`, `palbot.plan.${worldId}`]) {
      const raw = localStorage.getItem(k);
      if (!raw) continue;
      try {
        const old = JSON.parse(raw) as Omit<StoredPlan, "id" | "active">;
        const id = newId();
        doc.save({ ...doc.data, [worldId]: { chains: [{ ...old, id, active: true }], current: id } });
      } catch {
        /* ignore unreadable old data */
      }
      localStorage.removeItem(k);
      break;
    }
  }, [doc.ready, worldId]); // eslint-disable-line react-hooks/exhaustive-deps

  const write = (next: WorldChains) => doc.save({ ...doc.data, [worldId]: next });
  const patch = (id: string, change: Partial<StoredPlan>) =>
    write({ ...mine, chains: mine.chains.map((c) => (c.id === id ? { ...c, ...change } : c)) });

  return {
    ready: doc.ready,
    current: mine.chains.find((c) => c.id === mine.current) ?? null,
    active: mine.chains.filter((c) => c.active),
    /** A new solve result replaces any unkept one and becomes the current chain. */
    addResult: (c: Omit<StoredPlan, "id" | "active">) => {
      const id = newId();
      write({ chains: [...mine.chains.filter((x) => x.active), { ...c, id, active: false }], current: id });
    },
    keep: (id: string) => patch(id, { active: true }),
    /** Adds imported chains as active ones (ids are given here). */
    addImported: (items: Omit<StoredPlan, "id" | "active">[]) =>
      write({ ...mine, chains: [...mine.chains, ...items.map((c) => ({ ...c, id: newId(), active: true }))] }),
    toggleStep: (id: string, step: number) => {
      const c = mine.chains.find((x) => x.id === id);
      if (!c) return;
      patch(id, { manual: c.manual.includes(step) ? c.manual.filter((n) => n !== step) : [...c.manual, step] });
    },
    show: (id: string | null) => write({ ...mine, current: id }),
    hiddenTeam: mine.hiddenTeam ?? [],
    hideTeam: (id: string) => write({ ...mine, hiddenTeam: [...(mine.hiddenTeam ?? []), id] }),
    unhideTeam: () => write({ ...mine, hiddenTeam: [] }),
    remove: (id: string) =>
      write({ chains: mine.chains.filter((c) => c.id !== id), current: mine.current === id ? null : mine.current }),
  };
}

const newId = () => Math.random().toString(36).slice(2, 10) + Date.now().toString(36);

/** Owned pals plus the hatchlings of bred eggs. */
export function candidatePals(pals: Pal[] | undefined, eggs: Egg[] | undefined): Pal[] {
  return [...(pals ?? []), ...(eggs ?? []).flatMap((e) => (e.hatchling ? [e.hatchling] : []))];
}

/** Does `pal` satisfy a plan node: same species, all its wanted passives, no more junk, right gender. */
export function matchesNode(pal: Pal, node: PlanPal, wanted: string[]): boolean {
  if (pal.species.toLowerCase() !== node.species.toLowerCase()) return false;
  // A pal of the wrong gender still counts when the plan flips it with a gender reverser.
  if (node.gender && !node.gender_flexible && node.reverser !== "if_needed" && pal.gender && pal.gender !== node.gender)
    return false;
  const have = new Set(pal.passives.map((p) => p.toLowerCase()));
  if (!node.passives.every((p) => have.has(p.toLowerCase()))) return false;
  const wantedSet = new Set(wanted.map((w) => w.toLowerCase()));
  const extra = pal.passives.filter((p) => !wantedSet.has(p.toLowerCase())).length;
  // Holding extra wanted passives is fine; unwanted ones count against the node's junk allowance.
  return extra <= node.junk;
}

/**
 * Plans saved before v0.1.1 could reuse an id for two different pals (any pal used in two
 * steps), so cards showed the wrong pal. The tree itself was right: renumber it and rebuild
 * the steps in the same order the backend makes them, so step numbers (and ticks) still match.
 */
export function repairPlan(plan: BreedPlan): BreedPlan {
  if (!plan.tree) return plan;
  // A repeated id is fine only when it is the same bred pal reused (same subtree).
  const byId = new Map<number, string>();
  let clash = false;
  const check = (n: PlanPal) => {
    const key = subtreeKey(n);
    const o = byId.get(n.id);
    if (o !== undefined && (o !== key || n.kind !== "bred")) clash = true;
    byId.set(n.id, key);
    n.parents.forEach(check);
  };
  check(plan.tree);
  if (!clash) return plan;

  let next = 1;
  const steps: BreedPlan["steps"] = [];
  const bred = new Map<string, PlanPal>(); // the same bred pal reused -> one node, one step
  const renumber = (n: PlanPal): PlanPal => {
    const key = n.kind === "bred" ? subtreeKey(n) : null;
    const reused = key !== null ? bred.get(key) : undefined;
    if (reused) return reused;
    const parents = n.parents.map(renumber);
    const node: PlanPal = { ...n, parents, id: next++ };
    if (key !== null) {
      bred.set(key, node);
      steps.push({
        number: steps.length + 1,
        child_id: node.id,
        child_species: node.species,
        child_passives: node.passives,
        child_junk: node.junk,
        parent_ids: [parents[0].id, parents[1].id],
        probability: node.probability ?? 0,
        expected_eggs: node.expected_eggs ?? 0,
      });
    }
    return node;
  };
  const tree = renumber(plan.tree);
  return { ...plan, tree, steps };
}

/** A pal's identity in a plan, ignoring ids and display-only gender hints. */
function subtreeKey(n: PlanPal): string {
  return JSON.stringify(n, (k, v) => (k === "id" || k === "gender_flexible" || k === "gender_partner" ? undefined : v));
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
  by?: string; // team chains: who ticked it
  found: Pal | null;
  wrongGender?: Pal | null; // not done: a new result with every passive, but the other gender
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
    else if (stored.manual.includes(s.number))
      status.set(s.number, { done: true, how: "manual", found: null, by: stored.tickedBy?.[s.number] });
    else {
      // The right pal with the wrong gender: say so, since a gender reverser fixes it.
      const child = nodes.get(s.child_id)!;
      const flipped =
        child.gender && !child.gender_flexible
          ? pals.find(
              (p) =>
                !before.has(p.instance_id) &&
                p.gender &&
                p.gender !== child.gender &&
                matchesNode({ ...p, gender: child.gender }, child, plan.passives),
            ) ?? null
          : null;
      status.set(s.number, { done: false, how: null, found: null, wrongGender: flipped });
    }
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

/**
 * The surgery at the end of a plan is done once a pal of the target species carries every
 * wanted passive (with no more others than the surgery leaves). A pal that already matched
 * when the plan was made (the last step's baseline) doesn't count.
 */
export function surgeryDone(stored: StoredPlan, pals: Pal[]): Pal | null {
  const { plan } = stored;
  if (!plan.surgery || !plan.tree) return null;
  const tree = plan.tree;
  const allowed = Math.max(0, tree.junk - plan.surgery.overwrite);
  const last = plan.steps.find((s) => s.child_id === tree.id);
  const before = new Set(last ? (stored.baseline[last.number] ?? []) : []);
  const wanted = new Set(plan.passives.map((w) => w.toLowerCase()));
  return (
    pals.find((p) => {
      if (p.species.toLowerCase() !== tree.species.toLowerCase()) return false;
      if (tree.kind === "owned" ? p.instance_id !== tree.pal?.instance_id : before.has(p.instance_id)) return false;
      const have = new Set(p.passives.map((x) => x.toLowerCase()));
      if (![...wanted].every((w) => have.has(w))) return false;
      return p.passives.filter((x) => !wanted.has(x.toLowerCase())).length <= allowed;
    }) ?? null
  );
}

/** A team chain as a chain this page can show and track. */
export function fromTeam(c: TeamChain): StoredPlan {
  const manual: number[] = [];
  const tickedBy: Record<number, string> = {};
  for (const [step, t] of Object.entries(c.ticks)) {
    if (t.done) {
      manual.push(Number(step));
      tickedBy[Number(step)] = t.mine ? "you" : t.by;
    }
  }
  const baseline: Record<number, string[]> = {};
  for (const [k, v] of Object.entries(c.baseline)) baseline[Number(k)] = v;
  return {
    id: c.id,
    active: true,
    plan: repairPlan(c.plan),
    query: c.query,
    savedAt: c.saved_at,
    baseline,
    manual,
    tickedBy,
    team: { owner: c.owner, mine: c.mine },
  };
}

/** Steps done right now: what an export carries over as ticks. */
export function doneSteps(stored: StoredPlan, pals: Pal[]): number[] {
  return [...stepStatus(stored, pals)].filter(([, s]) => s.done).map(([n]) => n);
}

/** Same target, passives and tree: the chain is already in the list. */
export function samePlan(a: BreedPlan, b: BreedPlan): boolean {
  const key = (p: BreedPlan) => JSON.stringify([p.target, p.passives, p.steps.map((s) => [s.child_species, s.child_passives, s.probability])]);
  return key(a) === key(b);
}

export function baselineFor(plan: BreedPlan, pals: Pal[]): Record<number, string[]> {
  const out: Record<number, string[]> = {};
  for (const [step, list] of stepMatches(plan, pals)) out[step] = list.map((p) => p.instance_id);
  return out;
}
