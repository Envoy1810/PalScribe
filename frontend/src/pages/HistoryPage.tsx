import { useState } from "react";
import { Link, useOutletContext } from "react-router-dom";
import { useChanges, useHistory, type PalChange, type World } from "../api";
import { relativeTime, speciesLabel } from "../display";
import { Card, ErrorBox, Loading, SectionTitle } from "../ui";

export function HistoryPage() {
  const world = useOutletContext<World>();
  const { data: snaps, error, isLoading } = useHistory(world.id);
  const [since, setSince] = useState<number | undefined>();
  const { data: changes } = useChanges(world.id, since);

  if (isLoading) return <Loading what="history" />;
  if (error) return <ErrorBox error={error} />;
  const list = [...(snaps ?? [])].reverse();
  const names = new Map(world.players.map((p) => [p.uid, p.name ?? "?"]));

  return (
    <div className="space-y-6">
      <Card>
        <SectionTitle
          right={
            list.length > 1 && (
              <label className="flex items-center gap-2 text-xs text-ink-400">
                Compare latest with
                <select
                  value={since ?? ""}
                  onChange={(e) => setSince(e.target.value ? Number(e.target.value) : undefined)}
                  className="rounded-md border border-ink-700 bg-ink-850 px-2 py-1 text-ink-100"
                >
                  <option value="">previous save</option>
                  {list.slice(1).map((s) => (
                    <option key={s.id} value={s.id}>
                      Day {s.in_game_day} · {new Date(s.saved_at).toLocaleString()}
                    </option>
                  ))}
                </select>
              </label>
            )
          }
        >
          What changed
        </SectionTitle>
        {!changes ? (
          <p className="text-sm text-ink-400">
            PalScribe records a snapshot each time it sees the game save. Keep it running while you play, and new catches,
            hatches, releases and level-ups will show up here.
          </p>
        ) : (
          <div className="grid gap-4 md:grid-cols-3">
            <ChangeList title="New pals" items={changes.new_pals} names={names} worldId={world.id} />
            <ChangeList title="Levelled up" items={changes.leveled_pals} names={names} worldId={world.id} />
            <ChangeList title="Gone (released, condensed or traded)" items={changes.gone_pals} names={names} />
          </div>
        )}
      </Card>

      <Card>
        <SectionTitle>
          Saves seen <span className="ml-1 normal-case tracking-normal text-ink-600">({list.length})</span>
        </SectionTitle>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-xs text-ink-400">
              <tr>
                <th className="py-1 pr-4 font-normal">Saved</th>
                <th className="py-1 pr-4 font-normal">Day</th>
                <th className="py-1 pr-4 text-right font-normal">Pals</th>
                <th className="py-1 pr-4 text-right font-normal">Eggs</th>
                {world.players.map((p) => (
                  <th key={p.uid} className="py-1 pr-4 text-right font-normal">
                    {p.name} Lv
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {list.map((s, i) => {
                const prev = list[i + 1];
                return (
                  <tr key={s.id} className="border-t border-ink-800">
                    <td className="py-1 pr-4" title={new Date(s.saved_at).toLocaleString()}>
                      {relativeTime(s.saved_at)}
                    </td>
                    <td className="num py-1 pr-4">{s.in_game_day ?? "—"}</td>
                    <td className="num py-1 pr-4 text-right">
                      {s.pal_count} <Delta now={s.pal_count} before={prev?.pal_count} />
                    </td>
                    <td className="num py-1 pr-4 text-right">{s.egg_count}</td>
                    {world.players.map((p) => {
                      const cur = s.players.find((x) => x.uid === p.uid);
                      const old = prev?.players.find((x) => x.uid === p.uid);
                      return (
                        <td key={p.uid} className="num py-1 pr-4 text-right">
                          {cur?.level ?? "—"} <Delta now={cur?.level} before={old?.level} />
                        </td>
                      );
                    })}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className="mt-3 text-xs text-ink-600">
          Snapshots are stored on this computer only, in <code>~/.palscribe/history</code>.
        </p>
      </Card>
    </div>
  );
}

function Delta({ now, before }: { now?: number; before?: number }) {
  if (now === undefined || before === undefined || now === before) return null;
  const d = now - before;
  return <span className={d > 0 ? "text-pal-400" : "text-bad-400"}>{d > 0 ? `+${d}` : d}</span>;
}

function ChangeList({
  title,
  items,
  names,
  worldId,
}: {
  title: string;
  items: PalChange[];
  names: Map<string, string>;
  worldId?: string;
}) {
  return (
    <div>
      <div className="mb-1 text-xs text-ink-400">
        {title} <span className="num text-ink-100">{items.length}</span>
      </div>
      <ul className="max-h-72 space-y-0.5 overflow-y-auto text-sm">
        {items.map((c) => (
          <li key={c.instance_id} className="flex justify-between gap-2">
            {worldId ? (
              <Link to={`/w/${worldId}/pals?pal=${c.instance_id}`} className="truncate hover:text-pal-400">
                {speciesLabel(c.species)}
              </Link>
            ) : (
              <span className="truncate">{speciesLabel(c.species)}</span>
            )}
            <span className="num shrink-0 text-xs text-ink-400">
              {c.previous_level ? `Lv ${c.previous_level} → ${c.level}` : `Lv ${c.level}`}
              {c.owner_uid && ` · ${names.get(c.owner_uid) ?? ""}`}
            </span>
          </li>
        ))}
        {items.length === 0 && <li className="text-ink-600">None</li>}
      </ul>
    </div>
  );
}
