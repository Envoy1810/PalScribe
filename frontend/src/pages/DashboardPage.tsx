import { useMemo } from "react";
import { Link, useOutletContext } from "react-router-dom";
import { usePals, type LocationKind, type World } from "../api";
import { ivTotal, locationLabel, speciesLabel } from "../display";
import { Badge, Card, ErrorBox, Loading, PassiveChip, SectionTitle, Stat } from "../ui";

function countBy<T>(items: T[], key: (t: T) => string): [string, number][] {
  const m = new Map<string, number>();
  for (const it of items) m.set(key(it), (m.get(key(it)) ?? 0) + 1);
  return [...m.entries()].sort((a, b) => b[1] - a[1]);
}

function BarList({ rows, label, href }: { rows: [string, number][]; label: (k: string) => React.ReactNode; href?: (k: string) => string }) {
  const max = rows[0]?.[1] ?? 1;
  return (
    <div className="space-y-1.5">
      {rows.map(([k, n]) => {
        const inner = (
          <div className="relative flex items-center justify-between gap-2 rounded px-2 py-1 text-sm">
            <div className="absolute inset-y-0 left-0 rounded bg-pal-500/15" style={{ width: `${(n / max) * 100}%` }} />
            <span className="relative truncate">{label(k)}</span>
            <span className="num relative text-ink-400">{n}</span>
          </div>
        );
        return href ? (
          <Link key={k} to={href(k)} className="block hover:bg-ink-800 rounded">
            {inner}
          </Link>
        ) : (
          <div key={k}>{inner}</div>
        );
      })}
    </div>
  );
}

export function DashboardPage() {
  const world = useOutletContext<World>();
  const { data: pals, error, isLoading } = usePals(world.id);

  const stats = useMemo(() => {
    if (!pals) return null;
    // Base workers carry no owner uid in the save (they belong to the guild), so count them too.
    const owned = pals.filter((p) => p.owner_uid || p.location.kind === "base");
    return {
      total: owned.length,
      species: new Set(owned.map((p) => p.species)).size,
      alphas: owned.filter((p) => p.is_alpha).length,
      lucky: owned.filter((p) => p.is_lucky).length,
      byLocation: countBy(owned, (p) => p.location.kind),
      bySpecies: countBy(owned, (p) => p.species).slice(0, 10),
      byPassive: countBy(
        owned.flatMap((p) => p.passives.map((x) => ({ x }))),
        (o) => o.x,
      ).slice(0, 12),
      bestIVs: [...owned].sort((a, b) => ivTotal(b.ivs) - ivTotal(a.ivs)).slice(0, 6),
      fourPassives: owned.filter((p) => p.passives.length === 4).length,
      recent: [...owned]
        .filter((p) => p.owned_at)
        .sort((a, b) => (b.owned_at! > a.owned_at! ? 1 : -1))
        .slice(0, 6),
    };
  }, [pals]);

  const palsLink = (q: Record<string, string>) => `/w/${world.id}/pals?${new URLSearchParams(q)}`;

  return (
    <div className="space-y-6">
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        {world.players.map((p) => (
          <Link key={p.uid} to={`/w/${world.id}/players/${p.uid}`}>
            <Card className="transition hover:border-pal-600">
              <div className="flex items-baseline justify-between">
                <div className="text-lg font-medium">{p.name}</div>
                <div className="num text-sm text-pal-400">Lv {p.level}</div>
              </div>
              <div className="mt-3 grid grid-cols-3 gap-2 text-sm">
                <div>
                  <div className="num font-semibold">{p.pal_count}</div>
                  <div className="text-xs text-ink-400">pals</div>
                </div>
                <div>
                  <div className="num font-semibold">{p.paldeck.unlocked}</div>
                  <div className="text-xs text-ink-400">paldeck</div>
                </div>
                <div>
                  <div className="num font-semibold">{p.progress.bosses_defeated}</div>
                  <div className="text-xs text-ink-400">bosses</div>
                </div>
              </div>
            </Card>
          </Link>
        ))}
      </div>

      {isLoading && <Loading what="pals" />}
      {error && <ErrorBox error={error} />}
      {stats && (
        <>
          <Card>
            <div className="grid grid-cols-2 gap-6 md:grid-cols-6">
              <Stat label="Owned pals" value={stats.total} />
              <Stat label="Species" value={stats.species} />
              <Stat label="Alphas" value={stats.alphas} />
              <Stat label="Lucky" value={stats.lucky} />
              <Stat label="With 4 passives" value={stats.fourPassives} />
              <Stat label="Bases" value={world.base_ids.length} />
            </div>
            <div className="mt-5 flex flex-wrap gap-2">
              {stats.byLocation.map(([k, n]) => (
                <Link
                  key={k}
                  to={palsLink({ location: k })}
                  className="rounded-lg border border-ink-700 px-3 py-1.5 text-sm hover:border-pal-600"
                >
                  {locationLabel[k as LocationKind]} <span className="num ml-1 text-ink-400">{n}</span>
                </Link>
              ))}
            </div>
          </Card>

          <div className="grid gap-6 lg:grid-cols-3">
            <Card>
              <SectionTitle>Most common species</SectionTitle>
              <BarList rows={stats.bySpecies} label={speciesLabel} href={(k) => palsLink({ species: k })} />
            </Card>
            <Card>
              <SectionTitle>Most common passives</SectionTitle>
              <BarList rows={stats.byPassive} label={(k) => <PassiveChip code={k} />} href={(k) => palsLink({ passive: k })} />
            </Card>
            <Card>
              <SectionTitle right={<Link to={palsLink({ sort: "iv" })} className="text-xs text-pal-400">all →</Link>}>
                Best IVs
              </SectionTitle>
              <PalMiniList pals={stats.bestIVs} worldId={world.id} metric={(p) => `${ivTotal(p.ivs)}/300`} />
              <div className="mt-5">
                <SectionTitle>Recently obtained</SectionTitle>
                <PalMiniList
                  pals={stats.recent}
                  worldId={world.id}
                  metric={(p) => new Date(p.owned_at!).toLocaleDateString()}
                />
              </div>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}

function PalMiniList({
  pals,
  worldId,
  metric,
}: {
  pals: import("../api").Pal[];
  worldId: string;
  metric: (p: import("../api").Pal) => string;
}) {
  return (
    <div className="space-y-1">
      {pals.map((p) => (
        <Link
          key={p.instance_id}
          to={`/w/${worldId}/pals?pal=${p.instance_id}`}
          className="flex items-center justify-between gap-2 rounded px-2 py-1 text-sm hover:bg-ink-800"
        >
          <span className="flex items-center gap-1.5 truncate">
            {speciesLabel(p.species)}
            {p.is_alpha && <Badge tone="alpha">α</Badge>}
            {p.is_lucky && <Badge tone="lucky">lucky</Badge>}
            <span className="text-xs text-ink-400">Lv {p.level}</span>
          </span>
          <span className="num text-xs text-ink-400">{metric(p)}</span>
        </Link>
      ))}
    </div>
  );
}
