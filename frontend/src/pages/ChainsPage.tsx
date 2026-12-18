import { useMemo, useState } from "react";
import { Link, useNavigate, useOutletContext } from "react-router-dom";
import { useEggs, usePals, type World } from "../api";
import { candidatePals, planNodes, stepStatus, useChains, type StepStatus, type StoredPlan } from "../planTracking";
import { relativeTime, speciesLabel } from "../display";
import { Card, cx, PassiveChip } from "../ui";
import { PlanView } from "./BreedingPage";

/** Every breeding chain kept active for this world, with progress against the live save. */
export function ChainsPage() {
  const world = useOutletContext<World>();
  const { data: pals } = usePals(world.id);
  const { data: eggs } = useEggs(world.id);
  const chains = useChains(world.id);
  const candidates = useMemo(() => candidatePals(pals, eggs), [pals, eggs]);
  const [open, setOpen] = useState<string | null>(null);
  const navigate = useNavigate();

  if (!chains.ready) return <div className="text-ink-400">Loading chains…</div>;

  if (chains.active.length === 0) {
    return (
      <Card className="text-sm text-ink-300">
        <p>No active breeding chains yet.</p>
        <p className="mt-2 text-ink-400">
          Find a chain on the{" "}
          <Link to={`/w/${world.id}/breeding`} className="text-pal-400 hover:underline">
            Breeding
          </Link>{" "}
          page and press <b>Keep active</b>. You can keep as many as you like; each ticks off its steps as the results show
          up in your save.
        </p>
      </Card>
    );
  }

  return (
    <div className="space-y-3">
      <div className="text-sm text-ink-400">
        {chains.active.length} active chain{chains.active.length === 1 ? "" : "s"}. Saved on this computer in{" "}
        <code>~/.palscribe/store</code>.
      </div>
      {chains.active.map((c) => (
        <ChainRow
          key={c.id}
          chain={c}
          status={stepStatus(c, candidates)}
          worldId={world.id}
          expanded={open === c.id}
          onExpand={() => setOpen(open === c.id ? null : c.id)}
          onToggle={(step) => chains.toggleStep(c.id, step)}
          onPlanner={() => {
            chains.show(c.id);
            navigate(`/w/${world.id}/breeding?${c.query}`);
          }}
          onRemove={() => {
            if (confirm(`Stop tracking the ${speciesLabel(c.plan.target)} chain? It will be removed from this list.`)) chains.remove(c.id);
          }}
        />
      ))}
    </div>
  );
}

function ChainRow({
  chain,
  status,
  worldId,
  expanded,
  onExpand,
  onToggle,
  onPlanner,
  onRemove,
}: {
  chain: StoredPlan;
  status: Map<number, StepStatus>;
  worldId: string;
  expanded: boolean;
  onExpand: () => void;
  onToggle: (step: number) => void;
  onPlanner: () => void;
  onRemove: () => void;
}) {
  const { plan } = chain;
  const steps = plan.steps;
  const done = steps.filter((s) => status.get(s.number)?.done).length;
  const finished = steps.length > 0 && done === steps.length;
  const next = steps.find((s) => !status.get(s.number)?.done);
  const nodes = useMemo(() => planNodes(plan), [plan]);
  const eggsLeft = steps.filter((s) => !status.get(s.number)?.done).reduce((t, s) => t + s.expected_eggs, 0);
  const btn = "rounded-md px-2.5 py-1 text-xs transition hover:bg-ink-800 hover:text-ink-100";

  return (
    <Card className={cx(finished && "border-pal-600/50")}>
      <div className="flex flex-wrap items-start gap-x-6 gap-y-2">
        <div className="min-w-48">
          <div className="text-lg font-semibold">{speciesLabel(plan.target)}</div>
          <div className="mt-1 flex flex-wrap gap-1">
            {plan.passives.map((p) => (
              <PassiveChip key={p} code={p} />
            ))}
          </div>
        </div>
        <div className="min-w-40 flex-1">
          <div className="flex justify-between text-xs text-ink-400">
            <span>{finished ? "All steps done" : `${done}/${steps.length} steps done`}</span>
            {!finished && <span>~{Math.round(eggsLeft * 10) / 10} eggs left</span>}
          </div>
          <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-ink-800">
            <div className="h-full bg-pal-500" style={{ width: `${steps.length ? (done / steps.length) * 100 : 100}%` }} />
          </div>
          {next && (
            <div className="mt-2 text-xs text-ink-300">
              Next: step {next.number}, breed{" "}
              {next.parent_ids.map((id) => speciesLabel(nodes.get(id)!.species)).join(" × ")} for a{" "}
              {speciesLabel(next.child_species)}
            </div>
          )}
          <div className="mt-1 text-xs text-ink-600">Made {relativeTime(chain.savedAt)}</div>
        </div>
        <div className="flex gap-1 text-ink-400">
          <button onClick={onExpand} className={btn}>
            {expanded ? "Hide steps" : "Show steps"}
          </button>
          <button onClick={onPlanner} className={btn} title="Open this chain on the Breeding page with its settings filled in">
            Open in planner
          </button>
          <button onClick={onRemove} className={cx(btn, "hover:text-bad-400")}>
            Remove
          </button>
        </div>
      </div>
      {expanded && (
        <div className="mt-4 border-t border-ink-800 pt-4">
          <PlanView stored={chain} status={status} worldId={worldId} onToggle={onToggle} />
        </div>
      )}
    </Card>
  );
}
