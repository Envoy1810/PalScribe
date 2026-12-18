import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useOutletContext, useSearchParams } from "react-router-dom";
import { useEncyclopedia, useWikiPage, useWikiSearch, type World } from "../api";
import { cx } from "../ui";

const WIKI = "https://palworld.wiki.gg/wiki/";

/** Search the Palworld Wiki and read its pages inside PalScribe. Needs internet. */
export function WikiPage() {
  const [params, setParams] = useSearchParams();
  const page = params.get("page") || "Palworld_Wiki";
  const navigate = useNavigate();
  const world = useOutletContext<World>();
  const { data: dex } = useEncyclopedia();
  const { data: doc, error: pageError, isLoading: pageLoading } = useWikiPage(page);
  const [text, setText] = useState("");
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const { data: rawHits, error, isFetching } = useWikiSearch(q);
  // The wiki ranks "Jetragon's Missile Launcher" above "Jetragon"; prefer the closest title.
  const hits = useMemo(() => {
    const n = q.trim().toLowerCase();
    const rank = (t: string) => (t.toLowerCase() === n ? 0 : t.toLowerCase().startsWith(n) ? 1 : 2);
    return rawHits ? [...rawHits].sort((a, b) => rank(a.title) - rank(b.title) || a.title.length - b.title.length) : rawHits;
  }, [rawHits, q]);

  // Debounce: search 250 ms after typing stops.
  useEffect(() => {
    const t = setTimeout(() => setQ(text), 250);
    return () => clearTimeout(t);
  }, [text]);

  const go = (title: string) => {
    setParams({ page: title.replace(/ /g, "_") }); // pushes history, so Back works
    setOpen(false);
    setText(title);
  };


  return (
    <div className="flex h-[calc(100vh-9.5rem)] min-h-[480px] flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-64 flex-1">
          <input
            value={text}
            onChange={(e) => {
              setText(e.target.value);
              setOpen(true);
            }}
            onFocus={() => setOpen(true)}
            onBlur={() => setTimeout(() => setOpen(false), 150)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && text.trim()) go(hits?.[0]?.title ?? text.trim());
              if (e.key === "Escape") setOpen(false);
            }}
            placeholder="Search the Palworld Wiki: pals, items, bosses, places…"
            className="w-full rounded-md border border-ink-700 bg-ink-850 px-3 py-2 text-sm placeholder:text-ink-600"
          />
          {open && text.trim() && (
            <ul className="absolute z-30 mt-1 w-full overflow-hidden rounded-md border border-ink-700 bg-ink-900 shadow-xl">
              {error && <li className="px-3 py-2 text-xs text-bad-400">Can't reach the wiki. Are you online?</li>}
              {!error && hits?.length === 0 && !isFetching && <li className="px-3 py-2 text-xs text-ink-400">No pages match “{text}”. Press Enter to try anyway.</li>}
              {hits?.map((h, i) => (
                <li key={h.title}>
                  <button
                    onMouseDown={(e) => e.preventDefault()}
                    onClick={() => go(h.title)}
                    className={cx("w-full px-3 py-1.5 text-left text-sm hover:bg-ink-800", i === 0 && "bg-ink-850")}
                  >
                    {h.title}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
        <button onClick={() => navigate(-1)} className="rounded-md px-3 py-2 text-sm text-ink-400 hover:bg-ink-800 hover:text-ink-100">
          ← Back
        </button>
        <button onClick={() => go("Palworld_Wiki")} className="rounded-md px-3 py-2 text-sm text-ink-400 hover:bg-ink-800 hover:text-ink-100">
          Wiki home
        </button>
        <a
          href={doc?.url ?? WIKI + encodeURIComponent(page)}
          target="_blank"
          rel="noreferrer"
          className="rounded-md px-3 py-2 text-sm text-ink-400 hover:bg-ink-800 hover:text-ink-100"
          title="Opens this page in your web browser"
        >
          Open in browser ↗
        </a>
      </div>
      <div className="flex-1 overflow-y-auto rounded-lg border border-ink-800 bg-ink-900 px-6 py-5">
        {pageLoading && <div className="text-sm text-ink-400">Loading {page.replace(/_/g, " ")} from the wiki…</div>}
        {pageError && (
          <div className="text-sm text-bad-400">
            {String(pageError).includes("502") ? "Can't reach the Palworld Wiki. Are you online?" : `Couldn't open “${page.replace(/_/g, " ")}”.`}
          </div>
        )}
        {doc && (
          <>
            <h1 className="mb-4 text-2xl font-semibold">{doc.title}</h1>
            {(() => {
              const pal = dex?.find((e) => e.name.toLowerCase() === doc.title.toLowerCase() || e.wiki_page.toLowerCase() === doc.title.replace(/ /g, "_").toLowerCase());
              return pal ? (
                <Link
                  to={`/w/${world.id}/dex/${pal.code}`}
                  className="mb-4 flex items-center gap-2 rounded-md border border-pal-600/50 bg-pal-500/10 px-3 py-2 text-sm text-pal-400 hover:bg-pal-500/15"
                >
                  Basics, skills and stats for {pal.name} are in PalScribe's Paldeck →
                </Link>
              ) : null;
            })()}
            <div
              className="wiki-content"
              onClick={(e) => {
                const a = (e.target as HTMLElement).closest("a");
                if (!a) return;
                const href = a.getAttribute("href") ?? "";
                const m = href.match(/^\/wiki\/([^#?]+)/);
                e.preventDefault();
                if (m && !/^(File|Special|Category|Template|User|Module):/i.test(decodeURIComponent(m[1]))) {
                  go(decodeURIComponent(m[1]).replace(/_/g, " "));
                  e.currentTarget.parentElement?.scrollTo({ top: 0 });
                } else if (href.startsWith("#")) {
                  document.getElementById(decodeURIComponent(href.slice(1)))?.scrollIntoView();
                } else if (href) {
                  window.open(href.startsWith("/") ? `https://palworld.wiki.gg${href}` : href, "_blank", "noreferrer");
                }
              }}
              dangerouslySetInnerHTML={{ __html: doc.html }}
            />
          </>
        )}
      </div>
      <div className="text-[11px] text-ink-600">
        Content from palworld.wiki.gg, a community wiki, under CC BY-SA 4.0. Links to other wiki pages open here; other links open in your browser.
      </div>
    </div>
  );
}
