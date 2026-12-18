import { Link, NavLink, useOutletContext } from "react-router-dom";
import type { World } from "../api";
import { Card, cx } from "../ui";

/** The Players tab: one card per player in this world. */
export function PlayersPage() {
  const world = useOutletContext<World>();
  return (
    <div className="space-y-3">
      <div className="text-sm text-ink-400">Pick a player to see their stats, pals and Paldeck.</div>
      <PlayerCards world={world} />
    </div>
  );
}

export function PlayerCards({ world }: { world: World }) {
  return (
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
  );
}

/** A row of player buttons shown on a player page, to switch to another player. */
export function PlayerSwitcher({ world }: { world: World }) {
  const pill = ({ isActive }: { isActive: boolean }) =>
    cx(
      "rounded-full border px-3 py-1 text-xs transition",
      isActive ? "border-pal-500 bg-pal-500/15 text-pal-400" : "border-ink-700 text-ink-300 hover:border-pal-500 hover:text-ink-100",
    );
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <Link to={`/w/${world.id}/players`} className="mr-1 text-xs text-ink-400 hover:text-ink-100">
        ← All players
      </Link>
      {world.players.map((p) => (
        <NavLink key={p.uid} to={`/w/${world.id}/players/${p.uid}`} className={pill}>
          {p.name}
        </NavLink>
      ))}
    </div>
  );
}
