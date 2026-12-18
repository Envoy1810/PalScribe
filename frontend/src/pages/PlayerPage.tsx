import { useMemo } from "react";
import { Link, useOutletContext, useParams } from "react-router-dom";
import { usePals, type LocationKind, type World } from "../api";
import { locationLabel, relativeTime, statLabel, titleCase } from "../display";
import { Card, SectionTitle, Stat } from "../ui";
import { PaldeckCard } from "./PaldeckCard";
import { PlayerSwitcher } from "./PlayersPage";

export function PlayerPage() {
  const world = useOutletContext<World>();
  const { uid } = useParams();
  const player = world.players.find((p) => p.uid === uid);
  const { data: pals } = usePals(world.id);

  const owned = useMemo(() => (pals ?? []).filter((p) => p.owner_uid === uid), [pals, uid]);
  const byLocation = useMemo(() => {
    const m = new Map<LocationKind, number>();
    owned.forEach((p) => m.set(p.location.kind, (m.get(p.location.kind) ?? 0) + 1));
    return [...m.entries()].sort((a, b) => b[1] - a[1]);
  }, [owned]);

  if (!player) return <div className="text-ink-400">Player not found.</div>;

  const sp = player.status_points;
  const statRows = (Object.keys(statLabel) as (keyof typeof statLabel)[]).map((k) => [
    statLabel[k],
    (sp as unknown as Record<string, number>)[k] ?? 0,
  ]) as [string, number][];
  const maxStat = Math.max(1, ...statRows.map(([, n]) => n));
  const totalSpent = statRows.reduce((a, [, n]) => a + n, 0);


  return (
    <div className="space-y-6">
      <PlayerSwitcher world={world} />
      <Card>
        <div className="flex flex-wrap items-end justify-between gap-6">
          <div>
            <div className="text-3xl font-semibold">{player.name}</div>
            <div className="mt-1 text-sm text-ink-400">
              Last online {relativeTime(player.last_online)} · <span className="font-mono text-xs">{player.uid}</span>
            </div>
          </div>
          <div className="grid grid-cols-2 gap-8 sm:grid-cols-4">
            <Stat label="Level" value={player.level} sub={`${player.exp.toLocaleString()} exp`} />
            <Stat label="Pals owned" value={player.pal_count} />
            <Stat label="Paldeck" value={player.paldeck.unlocked} sub={`${player.paldeck.captured_species} species captured`} />
            <Stat label="Effigies" value={player.progress.effigies} />
          </div>
        </div>
      </Card>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card>
          <SectionTitle right={<span className="num text-xs text-ink-400">{totalSpent} points spent</span>}>
            Stat points
          </SectionTitle>
          <div className="space-y-2">
            {statRows.map(([label, n]) => (
              <div key={label} className="text-sm">
                <div className="flex justify-between">
                  <span className="text-ink-300">{label}</span>
                  <span className="num">{n}</span>
                </div>
                <div className="mt-1 h-1.5 rounded-full bg-ink-700">
                  <div className="h-full rounded-full bg-pal-500" style={{ width: `${(n / maxStat) * 100}%` }} />
                </div>
              </div>
            ))}
          </div>
          {Object.keys(player.ex_status_points).length > 0 && (
            <div className="mt-4 text-xs text-ink-400">
              Ancient/extra points:{" "}
              {Object.entries(player.ex_status_points)
                .map(([k, n]) => `${statLabel[k] ?? k} ${n}`)
                .join(" · ")}
            </div>
          )}
        </Card>

        <Card>
          <SectionTitle>Progress</SectionTitle>
          <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
            {Object.entries(player.progress).map(([k, n]) => (
              <div key={k} className="flex justify-between gap-2 border-b border-ink-800 pb-1">
                <dt className="text-ink-400">{titleCase(k)}</dt>
                <dd className="num">{n}</dd>
              </div>
            ))}
          </dl>
        </Card>

        <Card>
          <SectionTitle right={<Link to={`/w/${world.id}/pals?owner=${player.uid}`} className="text-xs text-pal-400">view all →</Link>}>
            Where their pals are
          </SectionTitle>
          <div className="space-y-1.5">
            {byLocation.map(([k, n]) => (
              <Link
                key={k}
                to={`/w/${world.id}/pals?owner=${player.uid}&location=${k}`}
                className="flex justify-between rounded px-2 py-1 text-sm hover:bg-ink-800"
              >
                <span>{locationLabel[k]}</span>
                <span className="num text-ink-400">{n}</span>
              </Link>
            ))}
            {!pals && <div className="text-sm text-ink-400">Loading pals…</div>}
          </div>
        </Card>
      </div>

      <PaldeckCard player={player} pals={pals ?? []} worldId={world.id} />
    </div>
  );
}
