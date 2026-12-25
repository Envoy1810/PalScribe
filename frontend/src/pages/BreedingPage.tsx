import { useMemo, useState } from "react";
import { Link, useOutletContext, useSearchParams } from "react-router-dom";
import { useMutation } from "@tanstack/react-query";
import { solveBreeding, useEggs, useGameData, usePals, useSupplies, type BreedPlan, type Pal, type PlanPal, type Supplies, type World } from "../api";
import { baselineFor, candidatePals, planNodes, stepStatus, surgeryDone, useChains, type StepStatus, type StoredPlan } from "../planTracking";
import { PassiveSets } from "../passiveSets";
import { locationLabel, passiveInfo, passiveLabel, relativeTime, speciesInfo, speciesLabel } from "../display";
import { Card, cx, ErrorBox, GenderIcon, PassiveChip, PassiveSearch, SectionTitle } from "../ui";

const MAX_PASSIVES = 4;

export function BreedingPage() {
  const world = useOutletContext<World>();
  const { data: gd } = useGameData();
  const { data: pals } = usePals(world.id);
  const { data: eggs } = useEggs(world.id);
  const chains = useChains(world.id);
  const stored = chains.current;
  const candidates = useMemo(() => candidatePals(pals, eggs), [pals, eggs]);
  const status = useMemo(() => (stored ? stepStatus(stored, candidates) : new Map<number, StepStatus>()), [stored, candidates]);
  const [params, setParams] = useSearchParams();

  const host = world.players.find((p) => p.name === world.host_name) ?? world.players[0];
  // Whose pals to use: one `owner` param per player; "all" (older links) means everyone, "none" no one.
  const ownerParams = params.getAll("owner");
  const owners: string[] = ownerParams.includes("all")
    ? world.players.map((p) => p.uid)
    : ownerParams.length
      ? ownerParams.filter((o) => o !== "none")
      : host
        ? [host.uid]
        : [];
  const everyone = world.players.every((p) => owners.includes(p.uid));
  const form = {
    target: params.get("target") ?? "",
    passives: params.getAll("p"),
    base: params.get("base") !== "0",
    wild: params.get("wild") === "1",
    eggs: params.get("eggs") !== "0",
    extra: Number(params.get("extra") ?? 0),
    reversers: params.get("rev") === "1",
    surgery: params.get("surgery") === "1",
    gold: params.get("gold"),
  };
  const { data: supplies } = useSupplies(world.id, everyone ? null : owners);
  const richest = Math.max(0, ...(supplies?.gold.map((g) => g.gold) ?? [0]));
  const maxGold = form.gold !== null && form.gold !== "" && Number.isFinite(Number(form.gold)) ? Math.max(0, Math.floor(Number(form.gold))) : richest;
  const update = (changes: Record<string, string | string[] | null>) => {
    const next = new URLSearchParams(params);
    for (const [k, val] of Object.entries(changes)) {
      next.delete(k);
      if (Array.isArray(val)) val.forEach((x) => next.append(k, x));
      else if (val !== null && val !== "") next.set(k, val);
    }
    setParams(next, { replace: true });
  };

  const solve = useMutation({
    mutationFn: () =>
      solveBreeding(world.id, {
        target: form.target,
        passives: form.passives,
        owners: everyone ? null : owners,
        include_base: form.base,
        allow_wild: form.wild,
        include_eggs: form.eggs,
        max_final_junk: form.extra,
        use_reversers: form.reversers,
        use_surgery: form.surgery,
        max_gold: form.surgery ? maxGold : null,
      }),
    onSuccess: (plan) =>
      chains.addResult({
        plan,
        query: params.toString(),
        savedAt: new Date().toISOString(),
        baseline: baselineFor(plan, candidates),
        manual: [],
      }),
  });

  // How many of the selected player's pals carry each passive: helps pick reachable goals.
  const passiveCounts = useMemo(() => {
    const counts = new Map<string, number>();
    pals
      ?.filter((p) => (p.location.kind === "base" ? form.base : owners.includes(p.owner_uid ?? "")))
      .forEach((p) => p.passives.forEach((x) => counts.set(x.toLowerCase(), (counts.get(x.toLowerCase()) ?? 0) + 1)));
    return counts;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pals, owners.join(","), form.base]);

  const palCount = useMemo(() => {
    const n = new Map<string, number>();
    pals?.forEach((p) => p.owner_uid && p.location.kind !== "base" && n.set(p.owner_uid, (n.get(p.owner_uid) ?? 0) + 1));
    return n;
  }, [pals]);
  const setOwners = (next: string[]) =>
    update({
      owner: world.players.every((p) => next.includes(p.uid))
        ? "all"
        : next.length
          ? next
          : "none",
    });

  const speciesOptions = useMemo(
    () => (gd ? [...gd.species].sort((a, b) => a.name.localeCompare(b.name)) : []),
    [gd],
  );
  const passiveOptions = useMemo(
    () =>
      gd
        ? gd.passives
            .filter((p) => p.standard || passiveCounts.has(p.code.toLowerCase()))
            .sort((a, b) => b.rank - a.rank || a.name.localeCompare(b.name))
        : [],
    [gd, passiveCounts],
  );

  const targetInfo = speciesInfo(form.target);
  const canSolve = !!targetInfo && !solve.isPending;

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-[340px_minmax(0,1fr)]">
      <div className="space-y-4">
        <Card>
          <SectionTitle>Goal</SectionTitle>
          <label className="block text-xs text-ink-400">Pal to breed</label>
          <SpeciesPicker
            value={form.target}
            options={speciesOptions}
            onChange={(code) => update({ target: code })}
          />
          {targetInfo && (
            <div className="mt-1 text-xs text-ink-400">
              #{targetInfo.dex}
              {targetInfo.variant ? "B" : ""} · breeding power {targetInfo.breeding_power} ·{" "}
              {Math.round(targetInfo.male_probability * 100)}% male
            </div>
          )}

          <label className="mt-4 block text-xs text-ink-400">
            Passives ({form.passives.length}/{MAX_PASSIVES})
          </label>
          <div className="mt-1 flex min-h-7 flex-wrap gap-1">
            {form.passives.map((p) => (
              <PassiveChip key={p} code={p} active onClick={() => update({ p: form.passives.filter((x) => x !== p) })} />
            ))}
            {form.passives.length === 0 && (
              <span className="self-center text-xs text-ink-600">None picked yet, so the result may have any passives.</span>
            )}
          </div>
          <PassiveSearch
            inline
            className="mt-2"
            placeholder={form.passives.length >= MAX_PASSIVES ? "Four passives picked" : "Search by name or effect, e.g. work speed"}
            options={passiveOptions.map((o) => o.code).filter((c) => !form.passives.includes(c))}
            counts={passiveCounts}
            disabled={form.passives.length >= MAX_PASSIVES}
            onPick={(code) => update({ p: [...form.passives, code] })}
          />
          <PassiveSets current={form.passives} onApply={(codes) => update({ p: codes.slice(0, MAX_PASSIVES) })} />
        </Card>

        <Card>
          <SectionTitle>Pals to use</SectionTitle>
          <div className="space-y-1.5">
            {world.players.map((p) => (
              <label key={p.uid} className="flex cursor-pointer items-center gap-2 text-sm text-ink-300">
                <input
                  type="checkbox"
                  checked={owners.includes(p.uid)}
                  onChange={(e) => setOwners(e.target.checked ? [...owners, p.uid] : owners.filter((o) => o !== p.uid))}
                  className="accent-pal-500"
                />
                <span className="text-ink-100">{p.name ?? "Unknown player"}</span>
                {p.uid === host?.uid && <span className="text-[11px] text-ink-600">host</span>}
                <span className="num ml-auto text-xs text-ink-600">{palCount.get(p.uid) ?? 0} pals</span>
              </label>
            ))}
          </div>
          {world.players.length > 1 && (
            <div className="mt-1.5 flex gap-3 text-xs">
              <button onClick={() => setOwners(world.players.map((p) => p.uid))} className="text-ink-400 hover:text-pal-400">
                Everyone
              </button>
              <button onClick={() => setOwners(host ? [host.uid] : [])} className="text-ink-400 hover:text-pal-400">
                Only {host?.name ?? "host"}
              </button>
            </div>
          )}
          {owners.some((o) => o !== host?.uid) && (
            <p className="mt-2 text-xs text-ink-400">Each step shows whose pal it uses, so you know whom to ask.</p>
          )}
          <Toggle checked={form.base} onChange={(v) => update({ base: v ? null : "0" })}>
            Include base workers
          </Toggle>
          <Toggle checked={form.eggs} onChange={(v) => update({ eggs: v ? null : "0" })}>
            Include unhatched bred eggs
          </Toggle>
          <Toggle checked={form.wild} onChange={(v) => update({ wild: v ? "1" : null })}>
            Allow catching wild pals
          </Toggle>
          {form.passives.length > 0 && (
            <Toggle checked={form.extra > 0} onChange={(v) => update({ extra: v ? "1" : null })}>
              Accept one extra passive on the result
            </Toggle>
          )}
        </Card>

        <ItemsCard
          supplies={supplies}
          wanted={form.passives}
          reversers={form.reversers}
          surgery={form.surgery}
          gold={maxGold}
          goldSet={form.gold !== null}
          richest={richest}
          update={update}
        />

        <button
          disabled={!canSolve}
          onClick={() => solve.mutate()}
          className={cx(
            "w-full rounded-lg px-4 py-2.5 font-semibold transition",
            canSolve ? "bg-pal-500 text-ink-950 hover:bg-pal-400" : "cursor-not-allowed bg-ink-800 text-ink-600",
          )}
        >
          {solve.isPending ? "Searching…" : "Find breeding path"}
        </button>
        <p className="text-xs leading-relaxed text-ink-400">
          Costs are expected eggs, using the passive inheritance odds from{" "}
          <a className="text-pal-400 hover:underline" href="https://github.com/tylercamp/palcalc" target="_blank" rel="noreferrer">
            Pal Calc
          </a>
          's research. IVs aren't considered yet.
        </p>
      </div>

      <div>
        {solve.error && <ErrorBox error={solve.error} />}
        {solve.isPending && <Searching />}
        {!solve.isPending && stored && (
          <PlanView
            stored={stored}
            status={status}
            surgeryFound={surgeryDone(stored, candidates)}
            worldId={world.id}
            onToggle={(step) => chains.toggleStep(stored.id, step)}
            header={
              <PlanHeader
                stored={stored}
                worldId={world.id}
                activeCount={chains.active.length}
                onKeep={() => chains.keep(stored.id)}
                onClose={() => (stored.active ? chains.show(null) : chains.remove(stored.id))}
                onEdit={() => setParams(new URLSearchParams(stored.query), { replace: true })}
              />
            }
          />
        )}
        {!solve.isPending && !stored && !solve.error && <Intro />}
      </div>
    </div>
  );
}

function Intro() {
  return (
    <Card className="text-sm text-ink-300">
      <p>Pick the pal you want and up to four passives. PalScribe searches your pals for the breeding chain with the fewest expected eggs.</p>
      <p className="mt-2 text-ink-400">The number next to each passive is how many of the chosen pals already have it.</p>
    </Card>
  );
}

function Searching() {
  return (
    <Card className="flex items-center gap-3 text-ink-400">
      <span className="h-4 w-4 animate-spin rounded-full border-2 border-ink-600 border-t-pal-400" />
      Searching breeding combinations… this can take up to 30 seconds.
    </Card>
  );
}

function SpeciesPicker({
  value,
  options,
  onChange,
}: {
  value: string;
  options: { code: string; name: string; dex: number; variant: boolean }[];
  onChange: (code: string) => void;
}) {
  const [text, setText] = useState(value ? speciesLabel(value) : "");
  return (
    <>
      <input
        list="species-options"
        value={text}
        placeholder="e.g. Solenne"
        onChange={(e) => {
          setText(e.target.value);
          const hit = options.find((o) => o.name.toLowerCase() === e.target.value.trim().toLowerCase());
          if (hit) onChange(hit.code);
        }}
        className="mt-1 w-full rounded-md border border-ink-700 bg-ink-850 px-2 py-1.5 text-sm placeholder:text-ink-600"
      />
      <datalist id="species-options">
        {options.map((o) => (
          <option key={o.code} value={o.name}>
            #{o.dex}
            {o.variant ? "B" : ""}
          </option>
        ))}
      </datalist>
    </>
  );
}

function Toggle({ checked, onChange, children }: { checked: boolean; onChange: (v: boolean) => void; children: React.ReactNode }) {
  return (
    <label className="mt-3 flex cursor-pointer items-center gap-2 text-sm text-ink-300">
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} className="accent-pal-500" />
      {children}
    </label>
  );
}

const fmtGold = (n: number) => n.toLocaleString();
/** "PalPassiveSkillChange_Consumable_MoveSpeed_up_3" -> "Disposable Implant: Swift" */
const implantLabel = (passive: string, disposable: boolean) => `${disposable ? "Disposable Implant" : "Implant"}: ${passiveLabel(passive)}`;

/** Gender reversers and the Pal Surgery Table, with what the chosen players have in the save. */
function ItemsCard({
  supplies,
  wanted,
  reversers,
  surgery,
  gold,
  goldSet,
  richest,
  update,
}: {
  supplies: Supplies | undefined;
  wanted: string[];
  reversers: boolean;
  surgery: boolean;
  gold: number;
  goldSet: boolean;
  richest: number;
  update: (changes: Record<string, string | string[] | null>) => void;
}) {
  const owned = new Set((supplies?.implants ?? []).filter((i) => i.count > 0).map((i) => i.passive.toLowerCase()));
  const rows = wanted.map((code) => {
    const info = passiveInfo(code);
    if (info?.surgery_cost == null) return { code, text: "can't be implanted, so it has to be bred", ok: false };
    if (!info.surgery_item) return { code, text: `${fmtGold(info.surgery_cost)} gold`, ok: true };
    const disposable = info.surgery_item.toLowerCase().includes("_consumable_");
    if (!owned.has(code.toLowerCase())) return { code, text: `needs ${implantLabel(code, disposable)}, which you don't have`, ok: false };
    return {
      code,
      text: disposable ? `uses up your ${implantLabel(code, true)}` : `${fmtGold(info.surgery_cost)} gold with your implant`,
      ok: true,
    };
  });
  const goldOwners = (supplies?.gold ?? []).filter((g) => g.gold > 0);
  return (
    <Card>
      <SectionTitle>Items</SectionTitle>
      <Toggle checked={reversers} onChange={(v) => update({ rev: v ? "1" : null })}>
        <span>
          Use gender reversers
          {supplies && <span className="ml-1.5 text-xs text-ink-400">you have {supplies.reversers}</span>}
        </span>
      </Toggle>
      <Toggle checked={surgery} onChange={(v) => update({ surgery: v ? "1" : null, gold: null })}>
        Use the Pal Surgery Table
      </Toggle>
      {surgery && (
        <div className="mt-2 space-y-2 border-l border-ink-800 pl-3 text-xs">
          <label className="flex items-center gap-2 text-ink-300">
            Spend at most
            <input
              type="number"
              min={0}
              step={10000}
              value={gold}
              onChange={(e) => update({ gold: e.target.value === "" ? "0" : e.target.value })}
              className="num w-28 rounded-md border border-ink-700 bg-ink-850 px-2 py-1 text-right"
            />
            gold
          </label>
          <p className="text-ink-400">
            {goldOwners.length
              ? goldOwners.map((g) => `${g.name ?? "A player"} has ${fmtGold(g.gold)}`).join(", ")
              : "No gold in the chosen players' inventories"}
            {goldSet && gold !== richest && (
              <>
                {" · "}
                <button onClick={() => update({ gold: null })} className="text-pal-400 hover:underline">
                  use {fmtGold(richest)}
                </button>
              </>
            )}
          </p>
          {rows.length > 0 ? (
            <ul className="space-y-0.5">
              {rows.map((r) => (
                <li key={r.code} className={r.ok ? "text-ink-300" : "text-ink-600"}>
                  <span className={r.ok ? "text-ink-100" : ""}>{passiveLabel(r.code)}</span>: {r.text}
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-ink-600">Pick passives to see which the table can add.</p>
          )}
          {supplies && supplies.implants.length > 0 && (
            <p className="text-ink-600">
              Implants found:{" "}
              {supplies.implants
                .map((i) => `${passiveLabel(i.passive)}${i.disposable ? " (disposable)" : ""}${i.count > 1 ? ` ×${i.count}` : ""}`)
                .join(", ")}
            </p>
          )}
        </div>
      )}
    </Card>
  );
}

const fmtEggs = (n: number) => (n < 10 ? n.toFixed(1) : Math.round(n).toString());
const fmtPct = (p: number) => `${p >= 0.1 ? Math.round(p * 100) : (p * 100).toFixed(1)}%`;

function PlanHeader({
  stored,
  worldId,
  activeCount,
  onKeep,
  onClose,
  onEdit,
}: {
  stored: StoredPlan;
  worldId: string;
  activeCount: number;
  onKeep: () => void;
  onClose: () => void;
  onEdit: () => void;
}) {
  const btn = "rounded-md px-2.5 py-1 transition";
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs text-ink-400">
      {stored.active ? (
        <span>
          <span className="mr-1.5 rounded bg-pal-500/15 px-1.5 py-0.5 font-semibold text-pal-400">Active</span>
          Made {relativeTime(stored.savedAt)}. Steps tick off by themselves when the result shows up in your save.{" "}
          <Link to={`/w/${worldId}/chains`} className="text-pal-400 hover:underline">
            All active chains ({activeCount})
          </Link>
        </span>
      ) : (
        <span>Latest result. Keep it active to track its steps alongside your other chains.</span>
      )}
      <span className="ml-auto flex flex-wrap gap-1.5">
        {!stored.active && planFound(stored) && (
          <button onClick={onKeep} className={cx(btn, "bg-pal-500 font-semibold text-ink-950 hover:bg-pal-400")}>
            Keep active
          </button>
        )}
        <button
          onClick={onEdit}
          className={cx(btn, "hover:bg-ink-800 hover:text-ink-100")}
          title="Put this chain's pal, passives and options back into the form on the left, to tweak them and search again"
        >
          Reuse its settings
        </button>
        <button onClick={onClose} className={cx(btn, "hover:bg-ink-800 hover:text-ink-100")} title={stored.active ? "Hide it here; it stays on the Chains page" : "Throw this result away"}>
          {stored.active ? "Close" : "Discard"}
        </button>
      </span>
    </div>
  );
}

const planFound = (s: StoredPlan) => s.plan.found && !!s.plan.tree;

export function PlanView({
  stored,
  status,
  surgeryFound,
  worldId,
  onToggle,
  header,
}: {
  stored: StoredPlan;
  status: Map<number, StepStatus>;
  surgeryFound?: Pal | null; // the finished pal, once the surgery is done
  worldId: string;
  onToggle: (step: number) => void;
  header?: React.ReactNode;
}) {
  const plan: BreedPlan = stored.plan;
  const byId = useMemo(() => planNodes(plan), [plan]);
  const doneCount = [...status.values()].filter((s) => s.done).length;

  if (!plan.found || !plan.tree) {
    return (
      <div className="space-y-4">
      {header}
      <Card className="border-bad-400/40">
        <div className="font-semibold text-bad-400">No breeding path found</div>
        <div className="mt-1 text-sm text-ink-300">{plan.reason}</div>
        <div className="mt-2 text-xs text-ink-400">
          Try allowing wild catches, including everyone's pals, accepting an extra passive, or using gender reversers
          or the Pal Surgery Table.
        </div>
      </Card>
      </div>
    );
  }

  // An owned pal used in several steps is gathered once.
  const starters = [
    ...new Map(
      [...byId.values()].filter((n) => n.kind !== "bred").map((n) => [n.pal?.instance_id ?? `id:${n.id}`, n]),
    ).values(),
  ];
  const stepOf = new Map(plan.steps.map((s) => [s.child_id, s.number]));

  return (
    <div className="space-y-4">
      {header}
      <Card>
        <div className="flex flex-wrap items-end gap-x-8 gap-y-3">
          <div>
            <div className="text-xs text-ink-400">Goal</div>
            <div className="text-xl font-semibold">{speciesLabel(plan.target)}</div>
            <div className="mt-1 flex flex-wrap gap-1">
              {plan.passives.map((p) => (
                <PassiveChip key={p} code={p} />
              ))}
            </div>
          </div>
          <Metric label="Breeding steps" value={plan.steps.length} />
          <Metric label="Expected eggs" value={fmtEggs(plan.total_eggs ?? 0)} />
          <Metric label="Pals needed" value={starters.length} />
          {plan.surgery && <Metric label="Surgery gold" value={fmtGold(plan.surgery.gold)} />}
          <div className="ml-auto text-right text-xs text-ink-600">
            searched {plan.stats.expanded?.toLocaleString()} candidates in {plan.stats.seconds}s
          </div>
        </div>
        {plan.steps.length === 0 && (
          <div className="mt-3 text-sm text-pal-400">
            {plan.surgery ? "You already own this pal: just the surgery below, no breeding." : "You already own this pal. No breeding needed."}
          </div>
        )}
        {(plan.reversers ?? 0) + (plan.reversers_if_needed ?? 0) > 0 && (
          <div className="mt-3 text-xs text-ink-300">
            Uses{" "}
            {plan.reversers ? `${plan.reversers} gender reverser${plan.reversers === 1 ? "" : "s"}` : ""}
            {plan.reversers && plan.reversers_if_needed ? ", plus " : ""}
            {plan.reversers_if_needed
              ? `up to ${plan.reversers_if_needed} more if pals hatch with the wrong gender`
              : ""}
            .
          </div>
        )}
      </Card>

      {plan.steps.length > 0 && (
        <Card>
          <SectionTitle right={<span className="text-xs text-ink-400">{doneCount}/{plan.steps.length} done</span>}>
            Steps
          </SectionTitle>
          <ol className="space-y-3">
            {plan.steps.map((s) => {
              const child = byId.get(s.child_id)!;
              const [a, b] = s.parent_ids.map((id) => byId.get(id)!);
              const st = status.get(s.number);
              const isDone = !!st?.done;
              return (
                <li key={s.number} className={cx("rounded-lg border border-ink-800 bg-ink-850 p-3", isDone && "opacity-50")}>
                  <div className="flex items-center gap-3">
                    <input
                      type="checkbox"
                      checked={isDone}
                      disabled={st?.how === "save" || st?.how === "later"}
                      onChange={() => onToggle(s.number)}
                      className="accent-pal-500"
                      title="Mark step done"
                    />
                    <span className="text-xs font-semibold tracking-widest text-ink-400 uppercase">Step {s.number}</span>
                    {st?.how === "save" && st.found && (
                      <Link
                        to={`/w/${worldId}/${st.found.location.kind === "egg" ? "eggs" : `pals?pal=${st.found.instance_id}`}`}
                        className="rounded bg-pal-500/15 px-1.5 py-0.5 text-[11px] text-pal-400 hover:underline"
                      >
                        {st.found.location.kind === "egg" ? "Found as an egg" : "Found in your save"}
                      </Link>
                    )}
                    {st?.how === "later" && <span className="text-[11px] text-ink-400">covered by a later step</span>}
                    {st?.how === "manual" && st.by && <span className="text-[11px] text-ink-400">ticked by {st.by}</span>}
                    {!isDone && st?.wrongGender && (
                      <Link
                        to={`/w/${worldId}/pals?pal=${st.wrongGender.instance_id}`}
                        className="rounded bg-gold-400/15 px-1.5 py-0.5 text-[11px] text-gold-400 hover:underline"
                        title="It has every passive this step needs. Flip its gender with a gender reverser and the step ticks off."
                      >
                        Found as {st.wrongGender.gender}: flip it with a gender reverser
                      </Link>
                    )}
                    <span className="ml-auto text-xs text-ink-400">
                      {fmtPct(s.probability)} per egg · ~{fmtEggs(s.expected_eggs)} eggs
                    </span>
                  </div>
                  <div className="mt-2 grid items-center gap-2 md:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)_auto_minmax(0,1fr)]">
                    <PalCard node={a} worldId={worldId} stepOf={stepOf} wanted={plan.passives} />
                    {a.gender_flexible ? (
                      <span className="text-center text-pal-400" title="Genders can be swapped: any male + female pair works">
                        ⇄
                      </span>
                    ) : (
                      <span className="text-center text-ink-600">×</span>
                    )}
                    <PalCard node={b} worldId={worldId} stepOf={stepOf} wanted={plan.passives} />
                    <span className="text-center text-ink-600">→</span>
                    <PalCard node={child} worldId={worldId} stepOf={stepOf} wanted={plan.passives} result />
                  </div>
                </li>
              );
            })}
          </ol>
        </Card>
      )}

      {plan.surgery && (
        <Card className={cx(surgeryFound && "opacity-60")}>
          <SectionTitle
            right={
              surgeryFound ? (
                <Link to={`/w/${worldId}/pals?pal=${surgeryFound.instance_id}`} className="text-xs text-pal-400 hover:underline">
                  Done: found in your save
                </Link>
              ) : (
                <span className="text-xs text-ink-400">{fmtGold(plan.surgery.gold)} gold</span>
              )
            }
          >
            Surgery
          </SectionTitle>
          <p className="mb-2 text-xs text-ink-400">
            {plan.steps.length ? `After the last step, take the ${speciesLabel(plan.target)}` : `Take your ${speciesLabel(plan.target)}`} to
            a Pal Surgery Table and add:
          </p>
          <ul className="space-y-1.5 text-sm">
            {plan.surgery.add.map((a) => (
              <li key={a.code} className="flex flex-wrap items-center gap-2">
                <PassiveChip code={a.code} />
                <span className="text-xs text-ink-400">
                  {a.gold ? `${fmtGold(a.gold)} gold` : "no gold"}
                  {a.implant && ` · ${a.disposable ? "uses up" : "needs"} ${implantLabel(a.code, a.disposable)}`}
                </span>
              </li>
            ))}
          </ul>
          {plan.surgery.overwrite > 0 && (
            <p className="mt-2 text-xs text-ink-400">
              Put {plan.surgery.overwrite === 1 ? "it" : "them"} over {plan.surgery.overwrite} unwanted passive
              {plan.surgery.overwrite === 1 ? "" : "s"}, so the result ends up with exactly the passives you asked for.
            </p>
          )}
        </Card>
      )}

      <Card>
        <SectionTitle>Pals to gather</SectionTitle>
        <ul className="grid gap-2 md:grid-cols-2">
          {starters.map((n) => (
            <li key={n.id}>
              <PalCard node={n} worldId={worldId} stepOf={stepOf} wanted={plan.passives} />
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

function Metric({ label, value }: { label: string; value: string | number }) {
  return (
    <div>
      <div className="text-xs text-ink-400">{label}</div>
      <div className="num text-2xl font-semibold">{value}</div>
    </div>
  );
}

function PalCard({
  node,
  worldId,
  stepOf,
  wanted,
  result,
}: {
  node: PlanPal;
  worldId: string;
  stepOf: Map<number, number>;
  wanted: string[];
  result?: boolean;
}) {
  const pal = node.pal;
  const extra = pal ? pal.passives.filter((p) => !wanted.some((w) => w.toLowerCase() === p.toLowerCase())) : [];
  const title = pal?.nickname || speciesLabel(node.species);
  return (
    <div
      className={cx(
        "relative rounded-md border px-2.5 py-2",
        result
          ? "border-pal-600/60 bg-pal-500/5"
          : node.kind === "wild"
            ? "border-gold-400/50 bg-gold-400/5"
            : "border-ink-700 bg-ink-900",
      )}
    >
      {node.kind === "wild" && (
        <CornerBadge className="bg-gold-400 text-ink-950" title="Not owned: catch one in the wild">
          <SphereIcon /> Catch
        </CornerBadge>
      )}
      {node.reverser === "flip" && (
        <CornerBadge className="bg-gold-400 text-ink-950" title="Flip its gender with a gender reverser before breeding">
          Flip
        </CornerBadge>
      )}
      {pal?.location.kind === "egg" && (
        <CornerBadge className="bg-pal-500 text-ink-950" title="Still in an egg: hatch it first">
          Hatch
        </CornerBadge>
      )}
      <div className="flex items-center gap-1.5">
        {node.gender_flexible ? (
          <span className="text-xs text-ink-400" title={`Either gender, as long as it's the opposite of ${speciesLabel(node.gender_partner ?? "")}`}>
            ⚥
          </span>
        ) : (
          <GenderIcon g={node.gender} />
        )}
        {pal ? (
          <Link to={`/w/${worldId}/pals?pal=${pal.instance_id}`} className="truncate font-medium hover:text-pal-400">
            {title}
          </Link>
        ) : (
          <span className="truncate font-medium">{title}</span>
        )}
        {pal && <span className="text-xs text-ink-400">Lv {pal.level}</span>}
      </div>
      <div className="mt-0.5 text-xs text-ink-400">
        {node.kind === "owned" && pal && (
          <>
            {pal.nickname && `${speciesLabel(pal.species)} · `}
            {locationLabel[pal.location.kind]}
            {pal.owner_name && ` · ${pal.owner_name}`}
          </>
        )}
        {node.kind === "wild" && (
          <span className="text-gold-400">Catch one in the wild, ideally with no passives</span>
        )}
        {node.kind === "bred" && !result && `From step ${stepOf.get(node.id)}`}
        {node.kind === "bred" && result && (node.junk ? `Keep a child with these passives and ${node.junk} other` : "Keep a child with exactly these passives")}
        {node.gender && node.kind !== "owned" &&
          (node.gender_flexible
            ? ` · opposite gender to ${speciesLabel(node.gender_partner ?? "")}`
            : node.reverser === "if_needed"
              ? ` · ${node.gender}, or flip it with a reverser`
              : ` · must be ${node.gender}`)}
        {node.reverser === "flip" && node.gender && (
          <span className="text-gold-400"> · flip to {node.gender === "male" ? "female" : "male"} with a gender reverser</span>
        )}
      </div>
      <div className="mt-1 flex flex-wrap gap-1">
        {node.passives.map((p) => (
          <PassiveChip key={p} code={p} />
        ))}
        {pal
          ? extra.map((p) => (
              <span key={p} className="rounded-md border border-dashed border-ink-700 px-1.5 py-0.5 text-[11px] text-ink-400" title={passiveInfo(p)?.description ?? p}>
                {passiveLabel(p)}
              </span>
            ))
          : node.junk > 0 && (
              <span className="rounded-md border border-dashed border-ink-700 px-1.5 py-0.5 text-[11px] text-ink-400">
                +{node.junk} other
              </span>
            )}
      </div>
    </div>
  );
}

function CornerBadge({ children, className, title }: { children: React.ReactNode; className: string; title: string }) {
  return (
    <span
      title={title}
      className={cx(
        "absolute -top-2 right-2 flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-bold tracking-wide uppercase shadow",
        className,
      )}
    >
      {children}
    </span>
  );
}

/** A capture sphere: a circle split by a band with a centre button. */
function SphereIcon() {
  return (
    <svg viewBox="0 0 16 16" className="h-3 w-3" aria-hidden="true">
      <circle cx="8" cy="8" r="6.5" fill="none" stroke="currentColor" strokeWidth="1.6" />
      <path d="M1.5 8h4.3M10.2 8h4.3" stroke="currentColor" strokeWidth="1.6" />
      <circle cx="8" cy="8" r="2" fill="none" stroke="currentColor" strokeWidth="1.6" />
    </svg>
  );
}
