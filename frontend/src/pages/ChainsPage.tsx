import { useMemo, useState } from "react";
import { Link, useNavigate, useOutletContext } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { teamCall, useEggs, usePals, useTeam, type Pal, type TeamState, type World } from "../api";
import { candidatePals, fromTeam, planNodes, stepStatus, surgeryDone, useChains, type StepStatus, type StoredPlan } from "../planTracking";
import { passiveLabel, relativeTime, speciesLabel } from "../display";
import { Card, cx, PassiveChip } from "../ui";
import { PlanView } from "./BreedingPage";
import { ExportDialog, ImportDialog } from "./ChainTransfer";

/** Every breeding chain kept active for this world, plus the team's shared chains, with progress against the live save. */
export function ChainsPage() {
  const world = useOutletContext<World>();
  const { data: pals } = usePals(world.id);
  const { data: eggs } = useEggs(world.id);
  const chains = useChains(world.id);
  const { data: team } = useTeam(world.id);
  const qc = useQueryClient();
  const candidates = useMemo(() => candidatePals(pals, eggs), [pals, eggs]);
  const [open, setOpen] = useState<string | null>(null);
  const [dialog, setDialog] = useState<"export" | "import" | null>(null);
  const [teamError, setTeamError] = useState<string | null>(null);
  const navigate = useNavigate();

  const teamOn = !!team && team.status !== "off";
  const canShare = team?.status === "ready" && !!team.me;
  const teamChains = useMemo(() => (team?.chains ?? []).map(fromTeam), [team]);

  // My shared chains show the team's copy (with everyone's ticks); others' show unless hidden.
  const rows: StoredPlan[] = useMemo(() => {
    const teamIds = new Set(teamChains.map((c) => c.id));
    const hidden = new Set(chains.hiddenTeam);
    return [
      ...chains.active.map((c) => (teamIds.has(c.id) ? teamChains.find((t) => t.id === c.id)! : c)),
      ...teamChains.filter((t) => !t.team!.mine && !hidden.has(t.id)),
      ...teamChains.filter((t) => t.team!.mine && !chains.active.some((c) => c.id === t.id)),
    ];
  }, [chains.active, chains.hiddenTeam, teamChains]);

  if (!chains.ready) return <div className="text-ink-400">Loading chains…</div>;

  const call = async (method: "PUT" | "POST" | "DELETE", path: string, body?: unknown) => {
    setTeamError(null);
    try {
      qc.setQueryData(["team", world.id], await teamCall(world.id, method, path, body));
    } catch (e) {
      setTeamError((e as Error).message);
    }
  };
  const share = (c: StoredPlan) =>
    call("POST", "/chains", { id: c.id, plan: c.plan, query: c.query, saved_at: c.savedAt, baseline: c.baseline });
  const unshare = (id: string) => call("DELETE", `/chains/${encodeURIComponent(id)}`);

  const dialogs = (
    <>
      {dialog === "export" && <ExportDialog world={world} chains={rows} pals={candidates} onClose={() => setDialog(null)} />}
      {dialog === "import" && (
        <ImportDialog world={world} existing={rows} pals={candidates} onImport={chains.addImported} onClose={() => setDialog(null)} />
      )}
    </>
  );
  const tools = "rounded-md border border-ink-700 px-3 py-1 text-xs text-ink-300 transition hover:bg-ink-800 hover:text-ink-100";
  const teamBar = teamOn && (
    <TeamBar world={world} team={team!} error={teamError} onPick={(uid, name) => call("PUT", "/me", { uid, name })} />
  );

  if (rows.length === 0) {
    return (
      <div className="space-y-3">
        {teamBar}
        <Card className="text-sm text-ink-300">
          {dialogs}
          <p>No active breeding chains yet.</p>
          <p className="mt-2 text-ink-400">
            Find a chain on the{" "}
            <Link to={`/w/${world.id}/breeding`} className="text-pal-400 hover:underline">
              Breeding
            </Link>{" "}
            page and press <b>Keep active</b>. You can keep as many as you like; each ticks off its steps as the results show
            up in your save.
          </p>
          <p className="mt-2 text-ink-400">
            Got a chain from a friend?{" "}
            <button onClick={() => setDialog("import")} className="text-pal-400 hover:underline">
              Import it
            </button>
            .
            {chains.hiddenTeam.length > 0 && (
              <>
                {" "}
                <button onClick={chains.unhideTeam} className="text-pal-400 hover:underline">
                  Show hidden team chains
                </button>
                .
              </>
            )}
          </p>
        </Card>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {dialogs}
      {teamBar}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="text-sm text-ink-400">
          {rows.length} active chain{rows.length === 1 ? "" : "s"}. Saved on this computer in <code>~/.palscribe/store</code>
          {teamChains.length > 0 && ", shared ones through your team's relay"}.
          {chains.hiddenTeam.length > 0 && (
            <>
              {" "}
              <button onClick={chains.unhideTeam} className="text-pal-400 hover:underline">
                Show {chains.hiddenTeam.length} hidden
              </button>
            </>
          )}
        </div>
        <div className="flex gap-2">
          <button className={tools} onClick={() => setDialog("import")} title="Add chains from a code or file">
            Import
          </button>
          <button className={tools} onClick={() => setDialog("export")} title="Copy chains as a code, or save them to a file">
            Export
          </button>
        </div>
      </div>
      {rows.map((c) => {
        const theirs = c.team && !c.team.mine;
        const shared = !!c.team;
        const status = stepStatus(c, candidates);
        return (
          <ChainRow
            key={c.id}
            chain={c}
            status={status}
            surgeryFound={surgeryDone(c, candidates)}
            worldId={world.id}
            expanded={open === c.id}
            onExpand={() => setOpen(open === c.id ? null : c.id)}
            onToggle={(step) =>
              shared
                ? call("PUT", `/chains/${encodeURIComponent(c.id)}/ticks`, { step, done: !c.manual.includes(step) })
                : chains.toggleStep(c.id, step)
            }
            onPlanner={() => {
              chains.show(c.id);
              navigate(`/w/${world.id}/breeding?${c.query}`);
            }}
            share={
              (team?.status === "ready" || shared) && !theirs
                ? { shared, enabled: canShare || shared, onChange: () => (shared ? unshare(c.id) : share(c)) }
                : undefined
            }
            removeLabel={theirs ? "Hide" : "Remove"}
            onRemove={() => {
              if (theirs) return chains.hideTeam(c.id);
              const msg = shared
                ? `Stop tracking the ${speciesLabel(c.plan.target)} chain? It will also stop being shared with your team.`
                : `Stop tracking the ${speciesLabel(c.plan.target)} chain? It will be removed from this list.`;
              if (!confirm(msg)) return;
              if (shared) void unshare(c.id);
              chains.remove(c.id);
            }}
          />
        );
      })}
    </div>
  );
}

function TeamBar({
  world,
  team,
  error,
  onPick,
}: {
  world: World;
  team: TeamState;
  error: string | null;
  onPick: (uid: string, name: string) => void;
}) {
  const [picking, setPicking] = useState(false);
  const [uid, setUid] = useState(team.me?.uid ?? "");
  const player = world.players.find((p) => p.uid === uid);
  const others = (team.members ?? []).filter((m) => !m.me).map((m) => m.name);

  const message = {
    connecting: "Connecting to your team…",
    ready: others.length
      ? `Team: you and ${others.join(", ")}. Tick "Share with team" on a chain to share it with everyone in this world.`
      : `Tick "Share with team" on a chain to share it with everyone who has this world's share code.`,
    waiting_host: "Waiting for the host's PalScribe to switch on team chains. They need the latest version open.",
    relay_outdated: team.host
      ? "Your relay needs an update for team chains: on the world list, open Play together and click Update relay. It takes a new Cloudflare token; share codes stay the same."
      : "The host's relay needs an update for team chains. Ask them to update PalScribe and run Set up my relay again.",
    error: team.error ?? "Team chains aren't working right now.",
    off: "",
  }[team.status];

  return (
    <Card className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3 text-sm">
      <span className={cx("font-medium", team.status === "ready" ? "text-pal-400" : "text-ink-300")}>Team chains</span>
      <span className="min-w-60 flex-1 text-xs text-ink-300">
        {message}
        {team.status !== "error" && team.error && <span className="text-bad-400"> ({team.error})</span>}
        {error && <span className="block text-bad-400">{error}</span>}
      </span>
      {team.status === "ready" &&
        (!team.me || picking ? (
          <span className="flex items-center gap-2 text-xs">
            <span className="text-ink-300">Which player are you?</span>
            <select
              value={uid}
              onChange={(e) => setUid(e.target.value)}
              className="rounded-md border border-ink-700 bg-ink-850 px-2 py-1 text-xs"
            >
              <option value="">Pick…</option>
              {world.players.map((p) => (
                <option key={p.uid} value={p.uid}>
                  {p.name}
                </option>
              ))}
            </select>
            <button
              disabled={!player}
              onClick={() => {
                onPick(player!.uid, player!.name ?? "Player");
                setPicking(false);
              }}
              className="rounded-md bg-pal-500 px-2.5 py-1 font-medium text-ink-950 disabled:opacity-40"
            >
              Save
            </button>
          </span>
        ) : (
          <span className="text-xs text-ink-400">
            You're <b className="text-ink-200">{team.me.name}</b>{" "}
            <button onClick={() => setPicking(true)} className="text-pal-400 hover:underline">
              change
            </button>
          </span>
        ))}
    </Card>
  );
}

function ChainRow({
  chain,
  status,
  surgeryFound,
  worldId,
  expanded,
  onExpand,
  onToggle,
  onPlanner,
  onRemove,
  removeLabel,
  share,
}: {
  chain: StoredPlan;
  status: Map<number, StepStatus>;
  surgeryFound: Pal | null;
  worldId: string;
  expanded: boolean;
  onExpand: () => void;
  onToggle: (step: number) => void;
  onPlanner: () => void;
  onRemove: () => void;
  removeLabel: string;
  share?: { shared: boolean; enabled: boolean; onChange: () => void };
}) {
  const { plan } = chain;
  const steps = plan.steps;
  // The surgery counts as one more step at the end.
  const surgery = plan.surgery ? 1 : 0;
  const total = steps.length + surgery;
  const done = steps.filter((s) => status.get(s.number)?.done).length + (surgeryFound ? 1 : 0);
  const finished = total > 0 && done === total;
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
            <span>{finished ? "All steps done" : `${done}/${total} steps done`}</span>
            {!finished && <span>~{Math.round(eggsLeft * 10) / 10} eggs left</span>}
          </div>
          <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-ink-800">
            <div className="h-full bg-pal-500" style={{ width: `${total ? (done / total) * 100 : 100}%` }} />
          </div>
          {next && (
            <div className="mt-2 text-xs text-ink-300">
              Next: step {next.number}, breed{" "}
              {next.parent_ids.map((id) => speciesLabel(nodes.get(id)!.species)).join(" × ")} for a{" "}
              {speciesLabel(next.child_species)}
            </div>
          )}
          {!next && plan.surgery && !surgeryFound && (
            <div className="mt-2 text-xs text-ink-300">
              Next: surgery, add {plan.surgery.add.map((a) => passiveLabel(a.code)).join(", ")} ({plan.surgery.gold.toLocaleString()} gold)
            </div>
          )}
          <div className="mt-1 text-xs text-ink-600">
            {chain.team && !chain.team.mine ? (
              <span className="text-pal-400/80">Shared by {chain.team.owner}</span>
            ) : (
              <>Made {relativeTime(chain.savedAt)}</>
            )}
            {chain.imported && (chain.imported.sameWorld ? " · imported" : ` · imported from ${chain.imported.world}`)}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-1 text-ink-400">
          {share && (
            <label
              className={cx("mr-1 flex items-center gap-1.5 text-xs", share.enabled ? "cursor-pointer text-ink-300" : "opacity-50")}
              title={share.enabled ? "Everyone with this world's share code sees it and can tick its steps" : "Pick which player you are first"}
            >
              <input type="checkbox" className="accent-pal-500" checked={share.shared} disabled={!share.enabled} onChange={share.onChange} />
              Share with team
            </label>
          )}
          <button onClick={onExpand} className={btn}>
            {expanded ? "Hide steps" : "Show steps"}
          </button>
          <button onClick={onPlanner} className={btn} title="Open this chain on the Breeding page with its settings filled in">
            Open in planner
          </button>
          <button onClick={onRemove} className={cx(btn, "hover:text-bad-400")}>
            {removeLabel}
          </button>
        </div>
      </div>
      {expanded && (
        <div className="mt-4 border-t border-ink-800 pt-4">
          <PlanView stored={chain} status={status} surgeryFound={surgeryFound} worldId={worldId} onToggle={onToggle} />
        </div>
      )}
    </Card>
  );
}
