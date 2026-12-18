import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useGameData, type Pal, type Player } from "../api";
import { Card, cx, SectionTitle } from "../ui";

type Filter = "missing" | "progress" | "all";

const filterLabel: Record<Filter, string> = {
  missing: "Never captured",
  progress: "1–9 captures",
  all: "All",
};

/** Every species with this player's capture count. 10 captures earns the capture EXP bonus. */
export function PaldeckCard({ player, pals, worldId }: { player: Player; pals: Pal[]; worldId: string }) {
  const { data: gd } = useGameData();
  const [filter, setFilter] = useState<Filter>("progress");

  const rows = useMemo(() => {
    const counts = new Map(Object.entries(player.paldeck.capture_counts).map(([k, n]) => [k.toLowerCase(), n]));
    const owned = new Set(pals.filter((p) => p.owner_uid === player.uid).map((p) => p.species.toLowerCase()));
    return (gd?.species ?? [])
      .filter((s) => s.dex > 0)
      .map((s) => ({ ...s, count: counts.get(s.code.toLowerCase()) ?? 0, owned: owned.has(s.code.toLowerCase()) }))
      .sort((a, b) => a.dex - b.dex || Number(a.variant) - Number(b.variant));
  }, [gd, player, pals]);

  const captured = rows.filter((r) => r.count > 0).length;
  const complete = rows.filter((r) => r.count >= 10).length;
  const shown = rows.filter((r) =>
    filter === "missing" ? r.count === 0 : filter === "progress" ? r.count > 0 && r.count < 10 : true,
  );

  return (
    <Card>
      <SectionTitle
        right={
          <div className="flex gap-1 text-xs">
            {(Object.keys(filterLabel) as Filter[]).map((k) => (
              <button
                key={k}
                onClick={() => setFilter(k)}
                className={cx("rounded px-2 py-1", filter === k ? "bg-ink-700 text-ink-100" : "text-ink-400 hover:text-ink-100")}
              >
                {filterLabel[k]}
              </button>
            ))}
          </div>
        }
      >
        Paldeck
      </SectionTitle>

      <div className="mb-4 grid gap-3 sm:grid-cols-2">
        <Progress label="Captured at least once" value={captured} total={rows.length} color="bg-pal-500" />
        <Progress label="Captured 10 times (capture bonus)" value={complete} total={rows.length} color="bg-gold-400" />
      </div>

      <div className="grid grid-cols-1 gap-x-6 gap-y-1 sm:grid-cols-2 lg:grid-cols-4">
        {shown.map((r) => (
          <div key={r.code} className="flex items-center gap-2 text-sm">
            <span className="num w-9 shrink-0 text-xs text-ink-600">
              {r.dex}
              {r.variant ? "B" : ""}
            </span>
            {r.owned ? (
              <Link to={`/w/${worldId}/pals?owner=${player.uid}&species=${r.code}`} className="truncate hover:text-pal-400">
                {r.name}
              </Link>
            ) : (
              <span className={cx("truncate", r.count === 0 && "text-ink-400")}>{r.name}</span>
            )}
            <span className="ml-auto flex items-center gap-1.5">
              <span className="h-1 w-10 overflow-hidden rounded-full bg-ink-700">
                <span
                  className={cx("block h-full rounded-full", r.count >= 10 ? "bg-gold-400" : "bg-pal-500")}
                  style={{ width: `${Math.min(10, r.count) * 10}%` }}
                />
              </span>
              <span className={cx("num w-9 text-right text-xs", r.count >= 10 ? "text-gold-400" : r.count ? "text-ink-300" : "text-ink-600")}>
                {r.count}/10
              </span>
            </span>
          </div>
        ))}
      </div>
      {shown.length === 0 && <div className="text-sm text-ink-400">Nothing here.</div>}
      <div className="mt-3 text-xs text-ink-600">
        Includes every breedable species in the game data. Some can't be caught in the wild and only come from breeding
        or special events.
      </div>
    </Card>
  );
}

function Progress({ label, value, total, color }: { label: string; value: number; total: number; color: string }) {
  return (
    <div>
      <div className="flex justify-between text-xs text-ink-400">
        <span>{label}</span>
        <span className="num text-ink-100">
          {value} / {total}
        </span>
      </div>
      <div className="mt-1 h-2 overflow-hidden rounded-full bg-ink-700">
        <div className={cx("h-full rounded-full", color)} style={{ width: `${(value / Math.max(1, total)) * 100}%` }} />
      </div>
    </div>
  );
}
