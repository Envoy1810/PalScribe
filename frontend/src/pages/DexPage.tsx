import { useMemo } from "react";
import { Link, useOutletContext, useSearchParams } from "react-router-dom";
import { useEncyclopedia, type DexEntry, type World } from "../api";
import { ElementChip, ELEMENTS, WORK_SHORT, WORK_TYPES } from "../elements";
import { Card, cx, ErrorBox, Loading } from "../ui";

/** Every pal in the game with its basics, whether or not it's been caught. */
export function DexPage() {
  const world = useOutletContext<World>();
  const { data: entries, isLoading, error } = useEncyclopedia();
  const [params, setParams] = useSearchParams();
  const host = world.players.find((p) => p.name === world.host_name) ?? world.players[0];
  const q = params.get("q") ?? "";
  const el = params.get("el") ?? "";
  const work = params.get("work") ?? "";
  const caught = params.get("caught") ?? "all";
  const who = params.get("who") ?? host?.uid ?? "";
  const set = (k: string, v: string) => {
    const next = new URLSearchParams(params);
    if (v) next.set(k, v);
    else next.delete(k);
    setParams(next, { replace: true });
  };

  const player = world.players.find((p) => p.uid === who);
  const counts = useMemo(
    () => new Map(Object.entries(player?.paldeck.capture_counts ?? {}).map(([k, n]) => [k.toLowerCase(), n])),
    [player],
  );

  const shown = useMemo(() => {
    const needle = q.trim().toLowerCase();
    const list = (entries ?? []).filter((e) => {
      if (el && !e.elements.includes(el)) return false;
      if (work && !e.work[work]) return false;
      const n = counts.get(e.code.toLowerCase()) ?? 0;
      if (caught === "no" && n > 0) return false;
      if (caught === "yes" && n === 0) return false;
      if (!needle) return true;
      return (
        e.name.toLowerCase().includes(needle) ||
        e.dex_label.toLowerCase() === needle.replace(/^#/, "") ||
        e.partner.name.toLowerCase().includes(needle) ||
        e.partner.description.toLowerCase().includes(needle) ||
        e.active.some((a) => a.name.toLowerCase().includes(needle))
      );
    });
    // Picking a work type shows only pals that can do it, best first (then by Paldeck number).
    return work ? list.sort((a, b) => (b.work[work] ?? 0) - (a.work[work] ?? 0)) : list;
  }, [entries, q, el, work, caught, counts]);

  if (isLoading) return <Loading what="the Paldeck" />;
  if (error) return <ErrorBox error={error} />;

  const select = "rounded-md border border-ink-700 bg-ink-850 px-2 py-1.5 text-sm";
  return (
    <div className="space-y-4">
      <Card>
        <div className="flex flex-wrap items-center gap-2">
          <input
            value={q}
            onChange={(e) => set("q", e.target.value)}
            placeholder="Search name, number, partner skill or move"
            className="min-w-56 flex-1 rounded-md border border-ink-700 bg-ink-850 px-2 py-1.5 text-sm placeholder:text-ink-600"
          />
          <select value={work} onChange={(e) => set("work", e.target.value)} className={select} title="Show pals that can do this work, best first">
            <option value="">Paldeck order</option>
            {WORK_TYPES.map((w) => (
              <option key={w} value={w}>
                Best at {w}
              </option>
            ))}
          </select>
          <select value={caught} onChange={(e) => set("caught", e.target.value === "all" ? "" : e.target.value)} className={select}>
            <option value="all">Caught or not</option>
            <option value="no">Never caught</option>
            <option value="yes">Caught</option>
          </select>
          <select value={who} onChange={(e) => set("who", e.target.value)} className={select} title="Whose captures to show">
            {world.players.map((p) => (
              <option key={p.uid} value={p.uid}>
                by {p.name}
              </option>
            ))}
          </select>
        </div>
        <div className="mt-3 flex flex-wrap gap-1.5">
          {ELEMENTS.map((e) => (
            <button key={e} onClick={() => set("el", el === e ? "" : e)} className={cx("rounded-md transition", el && el !== e && "opacity-40 hover:opacity-80")}>
              <ElementChip element={e} />
            </button>
          ))}
          <span className="ml-auto self-center text-xs text-ink-400">
            {shown.length} of {entries?.length} pals
          </span>
        </div>
      </Card>

      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
        {shown.map((e) => (
          <DexCard key={e.code} e={e} worldId={world.id} captures={counts.get(e.code.toLowerCase()) ?? 0} work={work} />
        ))}
      </div>
      {shown.length === 0 && <div className="text-sm text-ink-400">No pals match.</div>}
      <WikiCredit />
    </div>
  );
}

function DexCard({ e, worldId, captures, work }: { e: DexEntry; worldId: string; captures: number; work: string }) {
  // The work being sorted by always comes first, then the pal's best others.
  const topWork = Object.entries(e.work)
    .sort((a, b) => Number(b[0] === work) - Number(a[0] === work) || b[1] - a[1])
    .slice(0, 3);
  return (
    <Link to={`/w/${worldId}/dex/${e.code}`} className="group">
      <Card className="h-full p-3 transition group-hover:border-pal-600">
        <div className="flex items-baseline gap-2">
          <span className="num w-10 shrink-0 text-xs text-ink-600">#{e.dex_label}</span>
          <span className="truncate font-medium group-hover:text-pal-400">{e.name}</span>
          <span
            className={cx("num ml-auto shrink-0 text-[11px]", captures >= 5 ? "text-gold-400" : captures ? "text-ink-300" : "text-ink-600")}
            title="Captures by the selected player"
          >
            {captures ? `${Math.min(captures, 10)}/10` : "not caught"}
          </span>
        </div>
        <div className="mt-1.5 flex flex-wrap gap-1">
          {e.elements.filter(Boolean).map((x) => (
            <ElementChip key={x} element={x} small />
          ))}
        </div>
        <div className="mt-1.5 truncate text-xs text-ink-400" title={e.partner.description}>
          {e.partner.name || "—"}
        </div>
        <div className="mt-1 flex flex-wrap gap-x-2 text-[11px] text-ink-300">
          {topWork.map(([w, lv]) => (
            <span key={w} className={cx(w === work && "font-semibold text-ink-100")}>
              {WORK_SHORT[w] ?? w} <span className="text-pal-400">{lv}</span>
            </span>
          ))}
        </div>
      </Card>
    </Link>
  );
}

export function WikiCredit() {
  return (
    <div className="text-xs text-ink-600">
      Pal data from the{" "}
      <a href="https://palworld.wiki.gg/" target="_blank" rel="noreferrer" className="hover:text-ink-300 hover:underline">
        Palworld Wiki
      </a>
      , licensed{" "}
      <a href="https://creativecommons.org/licenses/by-sa/4.0/" target="_blank" rel="noreferrer" className="hover:text-ink-300 hover:underline">
        CC BY-SA 4.0
      </a>
      . Palworld is © Pocketpair.
    </div>
  );
}
