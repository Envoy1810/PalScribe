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
          <span className="text-sm font-semibold tracking-widest text-pal-400 uppercase">PalScribe</span>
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
          <Link
            to="/"
            className="rounded-md border border-ink-700 px-2.5 py-1 text-xs text-ink-300 transition hover:border-pal-500 hover:text-ink-100"
            title="Pick a different world"
          >
            ⇄ Choose world
          </Link>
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
            <NavLink to={`/w/${worldId}/chains`} className={tab}>
              Chains
            </NavLink>
            <NavLink to={`/w/${worldId}/eggs`} className={tab}>
              Eggs
            </NavLink>
            <NavLink to={`/w/${worldId}/history`} className={tab}>
              History
            </NavLink>
            <NavLink to={`/w/${worldId}/players`} className={tab}>
              Players
            </NavLink>
            <NavLink to={`/w/${worldId}/dex`} className={tab}>
              Paldeck
            </NavLink>
            <NavLink to={`/w/${worldId}/wiki`} className={tab}>
              Wiki
            </NavLink>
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
