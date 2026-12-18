import { Link, NavLink, Outlet, useParams } from "react-router-dom";
import { useLiveReload, useWorld } from "../api";
import { relativeTime } from "../display";
import { cx, ErrorBox, Loading } from "../ui";

export function WorldLayout() {
  const { worldId = "" } = useParams();
  const { data: world, error, isLoading, isFetching } = useWorld(worldId);
  const liveAt = useLiveReload(worldId);

  const tab = ({ isActive }: { isActive: boolean }) =>
    cx("rounded-md px-3 py-1.5 text-sm transition", isActive ? "bg-ink-800 text-ink-100" : "text-ink-400 hover:text-ink-100");

  return (
    <div className="flex min-h-full flex-col">
      <header className="sticky top-0 z-20 border-b border-ink-800 bg-ink-950/90 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-6 gap-y-2 px-6 py-3">
          <Link to="/" className="text-sm font-semibold tracking-widest text-pal-400 uppercase">
            PalScribe
          </Link>
          <div className="min-w-40 shrink-0">
            <div className="truncate font-medium">{world?.name ?? "Loading world…"}</div>
            {world && (
              <div className="text-xs text-ink-400">
                Day {world.in_game_day} · saved {relativeTime(world.last_saved)}
                {isFetching ? (
                  <span className="ml-2 text-pal-400">refreshing…</span>
                ) : (
                  <span className="ml-2 inline-flex items-center gap-1 text-ink-600" title="Updates automatically when the game saves">
                    <span className={cx("h-1.5 w-1.5 rounded-full", liveAt ? "bg-pal-400" : "bg-ink-600")} />
                    live
                  </span>
                )}
              </div>
            )}
          </div>
          <nav className="ml-auto flex flex-wrap items-center gap-1">
            <NavLink end to={`/w/${worldId}`} className={tab}>
              Overview
            </NavLink>
            <NavLink to={`/w/${worldId}/pals`} className={tab}>
              Pals
            </NavLink>
            <NavLink to={`/w/${worldId}/breeding`} className={tab}>
              Breeding
            </NavLink>
            <NavLink to={`/w/${worldId}/eggs`} className={tab}>
              Eggs
            </NavLink>
            <NavLink to={`/w/${worldId}/history`} className={tab}>
              History
            </NavLink>
            {world?.players.map((p) => (
              <NavLink key={p.uid} to={`/w/${worldId}/players/${p.uid}`} className={tab}>
                {p.name}
              </NavLink>
            ))}
          </nav>
        </div>
      </header>
      <main className="mx-auto w-full max-w-7xl flex-1 px-6 py-6">
        {isLoading && <Loading what="this world" />}
        {error && <ErrorBox error={error} />}
        {world && <Outlet context={world} />}
      </main>
    </div>
  );
}
