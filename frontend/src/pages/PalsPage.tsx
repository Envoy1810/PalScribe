import { useMemo, useState } from "react";
import { useOutletContext, useSearchParams } from "react-router-dom";
import { usePals, type LocationKind, type Pal, type World } from "../api";
import { ivTotal, locationLabel, passiveLabel, speciesLabel } from "../display";
import { Badge, cx, ErrorBox, GenderIcon, IVBar, Loading, PassiveChip, PassiveSearch, Stars } from "../ui";
import { PalDetail } from "./PalDetail";

type SortKey = "level" | "iv" | "species" | "passives" | "owned";
const PAGE = 100;

const sorters: Record<SortKey, (a: Pal, b: Pal) => number> = {
  level: (a, b) => a.level - b.level,
  iv: (a, b) => ivTotal(a.ivs) - ivTotal(b.ivs),
  species: (a, b) => b.species.localeCompare(a.species),
  passives: (a, b) => a.passives.length - b.passives.length,
  owned: (a, b) => (a.owned_at ?? "").localeCompare(b.owned_at ?? ""),
};

export function PalsPage() {
  const world = useOutletContext<World>();
  const { data: pals, error, isLoading } = usePals(world.id);
  const [params, setParams] = useSearchParams();
  const [shown, setShown] = useState(PAGE);

  const f = {
    q: params.get("q") ?? "",
    species: params.get("species"),
    owner: params.get("owner") ?? "",
    location: params.get("location") ?? "",
    passives: params.getAll("passive"),
    alpha: params.get("alpha") === "1",
    lucky: params.get("lucky") === "1",
    gender: params.get("gender") ?? "",
    minLevel: Number(params.get("min") ?? 0),
    sort: (params.get("sort") as SortKey) ?? "level",
    asc: params.get("dir") === "asc",
    pal: params.get("pal"),
  };

  const update = (changes: Record<string, string | string[] | null>) => {
    const next = new URLSearchParams(params);
    for (const [k, val] of Object.entries(changes)) {
      next.delete(k);
      if (Array.isArray(val)) val.forEach((x) => next.append(k, x));
      else if (val) next.set(k, val);
    }
    setParams(next, { replace: true });
    setShown(PAGE);
  };

  const allPassives = useMemo(() => {
    const s = new Set<string>();
    pals?.forEach((p) => p.passives.forEach((x) => s.add(x)));
    return [...s].sort((a, b) => passiveLabel(a).localeCompare(passiveLabel(b)));
  }, [pals]);

  const filtered = useMemo(() => {
    if (!pals) return [];
    const q = f.q.trim().toLowerCase();
    const out = pals.filter(
      (p) =>
        (!q ||
          p.species.toLowerCase().includes(q) ||
          speciesLabel(p.species).toLowerCase().includes(q) ||
          (p.nickname ?? "").toLowerCase().includes(q)) &&
        (!f.species || p.species === f.species) &&
        (!f.owner || p.owner_uid === f.owner) &&
        (!f.location || p.location.kind === f.location) &&
        f.passives.every((x) => p.passives.includes(x)) &&
        (!f.alpha || p.is_alpha) &&
        (!f.lucky || p.is_lucky) &&
        (!f.gender || p.gender === f.gender) &&
        p.level >= f.minLevel,
    );
    const cmp = sorters[f.sort] ?? sorters.level;
    return out.sort((a, b) => (f.asc ? cmp(a, b) : cmp(b, a)));
  }, [pals, params]); // eslint-disable-line react-hooks/exhaustive-deps

  const selected = f.pal ? pals?.find((p) => p.instance_id === f.pal) : undefined;

  const togglePassive = (code: string) =>
    update({ passive: f.passives.includes(code) ? f.passives.filter((x) => x !== code) : [...f.passives, code] });

  const sortHeader = (key: SortKey, label: string, className = "") => (
    <th className={cx("px-2 py-2 font-medium", className)}>
      <button
        className={cx("hover:text-ink-100", f.sort === key && "text-pal-400")}
        onClick={() => update({ sort: key, dir: f.sort === key && !f.asc ? "asc" : null })}
      >
        {label}
        {f.sort === key && (f.asc ? " ↑" : " ↓")}
      </button>
    </th>
  );

  const select = "rounded-md border border-ink-700 bg-ink-900 px-2 py-1.5 text-sm outline-none focus:border-pal-600";
  const hasFilters = [...params.keys()].some((k) => !["sort", "dir", "pal"].includes(k));

  return (
    <div className="flex gap-6">
      <div className="min-w-0 flex-1">
        {/* Filters */}
        <div className="mb-4 flex flex-wrap items-center gap-2">
          <input
            value={f.q}
            onChange={(e) => update({ q: e.target.value, species: null })}
            placeholder="Search species or nickname…"
            className={cx(select, "w-56")}
          />
          <select value={f.owner} onChange={(e) => update({ owner: e.target.value })} className={select}>
            <option value="">All owners</option>
            {world.players.map((p) => (
              <option key={p.uid} value={p.uid}>
                {p.name}
              </option>
            ))}
          </select>
          <select value={f.location} onChange={(e) => update({ location: e.target.value })} className={select}>
            <option value="">Anywhere</option>
            {(Object.keys(locationLabel) as LocationKind[]).map((k) => (
              <option key={k} value={k}>
                {locationLabel[k]}
              </option>
            ))}
          </select>
          <select value={f.gender} onChange={(e) => update({ gender: e.target.value })} className={select}>
            <option value="">Any gender</option>
            <option value="male">♂ Male</option>
            <option value="female">♀ Female</option>
          </select>
          <PassiveSearch
            className="w-56"
            placeholder="+ Passive (name or effect)…"
            options={allPassives.filter((x) => !f.passives.includes(x))}
            onPick={togglePassive}
          />
          <label className="flex items-center gap-1.5 text-sm text-ink-300">
            Min Lv
            <input
              type="number"
              min={0}
              max={80}
              value={f.minLevel || ""}
              onChange={(e) => update({ min: e.target.value })}
              className={cx(select, "w-16")}
            />
          </label>
          <Toggle on={f.alpha} onClick={() => update({ alpha: f.alpha ? null : "1" })}>
            Alpha
          </Toggle>
          <Toggle on={f.lucky} onClick={() => update({ lucky: f.lucky ? null : "1" })}>
            Lucky
          </Toggle>
          {hasFilters && (
            <button onClick={() => setParams({}, { replace: true })} className="text-sm text-ink-400 hover:text-ink-100">
              Clear
            </button>
          )}
        </div>

        {(f.passives.length > 0 || f.species) && (
          <div className="mb-3 flex flex-wrap items-center gap-1.5 text-sm text-ink-400">
            {f.species && (
              <button onClick={() => update({ species: null })} className="rounded-md bg-ink-800 px-2 py-0.5 text-ink-100">
                {speciesLabel(f.species)} ×
              </button>
            )}
            {f.passives.length > 0 && <span>Has all of:</span>}
            {f.passives.map((x) => (
              <PassiveChip key={x} code={x} active onClick={() => togglePassive(x)} />
            ))}
          </div>
        )}

        {isLoading && <Loading what="pals" />}
        {error && <ErrorBox error={error} />}

        {pals && (
          <>
            <div className="mb-2 text-sm text-ink-400">
              <span className="num">{filtered.length}</span> of <span className="num">{pals.length}</span> pals
            </div>
            <div className="overflow-x-auto rounded-xl border border-ink-700">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-ink-700 bg-ink-900 text-xs text-ink-400">
                  <tr>
                    {sortHeader("species", "Pal", "pl-4")}
                    {sortHeader("level", "Lv")}
                    <th className="px-2 py-2 font-medium" />
                    {sortHeader("iv", "IVs (HP / Atk / Def)")}
                    {sortHeader("passives", "Passives")}
                    <th className="px-2 py-2 font-medium">★</th>
                    <th className="px-2 py-2 font-medium">Owner</th>
                    {sortHeader("owned", "Where", "pr-4")}
                  </tr>
                </thead>
                <tbody>
                  {filtered.slice(0, shown).map((p) => (
                    <tr
                      key={p.instance_id}
                      onClick={() => update({ pal: p.instance_id })}
                      className={cx(
                        "cursor-pointer border-b border-ink-800 last:border-0 hover:bg-ink-850",
                        p.instance_id === f.pal && "bg-ink-800",
                      )}
                    >
                      <td className="py-2 pr-2 pl-4">
                        <div className="flex items-center gap-1.5">
                          <span className="font-medium">{p.nickname || speciesLabel(p.species)}</span>
                          {p.is_alpha && <Badge tone="alpha">α</Badge>}
                          {p.is_lucky && <Badge tone="lucky">lucky</Badge>}
                        </div>
                        {p.nickname && <div className="text-xs text-ink-400">{speciesLabel(p.species)}</div>}
                      </td>
                      <td className="num px-2">{p.level}</td>
                      <td className="px-2">
                        <GenderIcon g={p.gender} />
                      </td>
                      <td className="px-2">
                        <div className="flex gap-2">
                          <IVBar label="H" value={p.ivs.hp} />
                          <IVBar label="A" value={p.ivs.attack} />
                          <IVBar label="D" value={p.ivs.defense} />
                        </div>
                      </td>
                      <td className="max-w-md px-2 py-1.5">
                        <div className="flex flex-wrap gap-1">
                          {p.passives.map((x) => (
                            <PassiveChip key={x} code={x} />
                          ))}
                        </div>
                      </td>
                      <td className="px-2 text-xs">
                        <Stars n={p.condenser_stars} />
                      </td>
                      <td className="px-2 text-ink-300">{p.owner_name ?? "—"}</td>
                      <td className="px-2 pr-4 text-ink-300">{locationLabel[p.location.kind]}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {filtered.length > shown && (
              <button
                onClick={() => setShown((n) => n + PAGE * 3)}
                className="mt-3 w-full rounded-lg border border-ink-700 py-2 text-sm text-ink-300 hover:border-pal-600"
              >
                Show more ({filtered.length - shown} left)
              </button>
            )}
          </>
        )}
      </div>

      {selected && <PalDetail pal={selected} onClose={() => update({ pal: null })} onPassive={togglePassive} />}
    </div>
  );
}

function Toggle({ on, onClick, children }: { on: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      onClick={onClick}
      className={cx(
        "rounded-md border px-2.5 py-1.5 text-sm",
        on ? "border-pal-600 bg-pal-500/15 text-pal-400" : "border-ink-700 text-ink-300 hover:border-ink-600",
      )}
    >
      {children}
    </button>
  );
}
