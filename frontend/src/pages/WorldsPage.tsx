import { Link } from "react-router-dom";
import { useWorlds } from "../api";
import { relativeTime } from "../display";
import { cx, ErrorBox, Loading } from "../ui";
import { SaveFolderPicker } from "./SaveFolderPicker";
import { SharingPanel } from "./SharingPanel";

export function WorldsPage() {
  const { data, error, isLoading } = useWorlds();

  return (
    <div className="mx-auto max-w-3xl px-6 py-16">
      <div className="mb-10">
        <div className="text-sm font-semibold tracking-widest text-pal-400 uppercase">PalScribe</div>
        <h1 className="mt-1 text-3xl font-semibold">Choose a world</h1>
        <p className="mt-2 text-ink-400">Read straight from your local Palworld saves. Nothing is ever written back.</p>
      </div>

      {isLoading && <Loading what="your save folder" />}
      {error && <ErrorBox error={error} />}

      <div className="grid gap-3">
        {data?.map((w, i) => (
          <Link
            key={w.id}
            to={`/w/${w.id}`}
            className={cx(
              "group flex items-center justify-between rounded-xl border bg-ink-900 px-5 py-4 transition",
              i === 0 ? "border-pal-600" : "border-ink-700 hover:border-ink-600",
            )}
          >
            <div>
              <div className="flex items-center gap-2">
                <span className="text-lg font-medium group-hover:text-pal-400">{w.name ?? w.id}</span>
                {i === 0 && <span className="rounded bg-pal-500/15 px-1.5 text-[11px] text-pal-400">latest</span>}
                {w.shared && (
                  <span className="rounded bg-sky-500/15 px-1.5 text-[11px] text-sky-300" title="A live copy shared by the host through a share code">
                    shared with you
                  </span>
                )}
              </div>
              <div className="mt-0.5 text-sm text-ink-400">
                Host {w.host_name ?? "?"} · Lv {w.host_level ?? "?"} · Day {w.in_game_day ?? "?"}
              </div>
            </div>
            <div className="text-right text-sm text-ink-400">
              <div>saved {relativeTime(w.last_saved)}</div>
              <div className="font-mono text-[11px] text-ink-600">{w.id.slice(0, 8)}</div>
            </div>
          </Link>
        ))}
      </div>
      {data && <div className="mt-6">{<SaveFolderPicker prominent={data.length === 0} />}</div>}
      {data && (
        <div className="mt-4">
          <SharingPanel worlds={data} />
        </div>
      )}
    </div>
  );
}
