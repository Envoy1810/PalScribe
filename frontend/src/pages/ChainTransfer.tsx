// Export breeding chains as a copy-paste code or a .json file, and import them back.
import { useEffect, useMemo, useRef, useState } from "react";
import { exportChains, importChains, type ChainFile, type Pal, type World } from "../api";
import { baselineFor, doneSteps, samePlan, type StoredPlan } from "../planTracking";
import { speciesLabel } from "../display";
import { cx, Modal, PassiveChip } from "../ui";

const DISCORD_LIMIT = 2000; // characters in one message without Nitro

const primary = "rounded-md bg-pal-500 px-3 py-1.5 text-sm font-medium text-ink-950 transition hover:bg-pal-400 disabled:opacity-40";
const secondary = "rounded-md border border-ink-700 px-3 py-1.5 text-sm transition hover:bg-ink-800 disabled:opacity-40";

const worldRef = (w: World) => ({ id: w.id, name: w.name ?? w.host_name ?? "World" });

function ChainLine({ plan, extra }: { plan: StoredPlan["plan"]; extra?: React.ReactNode }) {
  return (
    <div className="min-w-0 flex-1">
      <div className="flex flex-wrap items-center gap-x-2">
        <span className="font-medium">{speciesLabel(plan.target)}</span>
        <span className="text-xs text-ink-400">
          {plan.steps.length} step{plan.steps.length === 1 ? "" : "s"}
        </span>
        {extra}
      </div>
      <div className="mt-1 flex flex-wrap gap-1">
        {plan.passives.map((p) => (
          <PassiveChip key={p} code={p} />
        ))}
      </div>
    </div>
  );
}

export function ExportDialog({ world, chains, pals, onClose }: { world: World; chains: StoredPlan[]; pals: Pal[]; onClose: () => void }) {
  const [picked, setPicked] = useState<Set<string>>(() => new Set(chains.map((c) => c.id)));
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null);
  const chosen = chains.filter((c) => picked.has(c.id));

  const run = async (toFile: boolean) => {
    setBusy(true);
    setNote(null);
    try {
      const out = await exportChains(
        worldRef(world),
        chosen.map((c) => ({ plan: c.plan, query: c.query, saved_at: c.savedAt, done: doneSteps(c, pals) })),
        toFile,
      );
      const what = `${chosen.length} chain${chosen.length === 1 ? "" : "s"}`;
      if (toFile) {
        if (!out.cancelled) setNote({ ok: true, text: `Saved ${what} to ${out.file}` });
      } else {
        await copyText(out.code);
        const long = out.code.length > DISCORD_LIMIT;
        setNote({
          ok: true,
          text:
            `Copied ${what} (${out.code.length.toLocaleString()} characters). Your friend pastes it into Import on their Chains page.` +
            (long ? " That's too long for one Discord message: send the file instead, or fewer chains." : ""),
        });
      }
    } catch (e) {
      setNote({ ok: false, text: (e as Error).message });
    } finally {
      setBusy(false);
    }
  };

  const toggle = (id: string) => {
    const next = new Set(picked);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setPicked(next);
  };

  return (
    <Modal
      title="Export chains"
      onClose={onClose}
      footer={
        <>
          <button className={secondary} disabled={busy || !chosen.length} onClick={() => run(true)}>
            Save file…
          </button>
          <button className={primary} disabled={busy || !chosen.length} onClick={() => run(false)}>
            Copy code
          </button>
        </>
      }
    >
      <div className="mb-2 flex items-center justify-between text-xs text-ink-400">
        <span>Pick the chains to export.</span>
        <span className="flex gap-2">
          <button className="hover:text-ink-100" onClick={() => setPicked(new Set(chains.map((c) => c.id)))}>
            All
          </button>
          <button className="hover:text-ink-100" onClick={() => setPicked(new Set())}>
            None
          </button>
        </span>
      </div>
      <div className="space-y-1.5">
        {chains.map((c) => (
          <label key={c.id} className="flex cursor-pointer items-start gap-3 rounded-md border border-ink-800 px-3 py-2 hover:bg-ink-850">
            <input type="checkbox" className="mt-1 accent-pal-500" checked={picked.has(c.id)} onChange={() => toggle(c.id)} />
            <ChainLine plan={c.plan} />
          </label>
        ))}
      </div>
      <p className="mt-3 text-xs text-ink-400">
        The export includes the pals each step uses, with player names and nicknames, and which steps are done. Nothing else
        from your save.
      </p>
      {note && <p className={cx("mt-2 text-sm", note.ok ? "text-pal-400" : "text-bad-400")}>{note.text}</p>}
    </Modal>
  );
}

export function ImportDialog({
  world,
  existing,
  pals,
  onImport,
  onClose,
}: {
  world: World;
  existing: StoredPlan[];
  pals: Pal[];
  onImport: (items: Omit<StoredPlan, "id" | "active">[]) => void;
  onClose: () => void;
}) {
  const [text, setText] = useState("");
  const [file, setFile] = useState<ChainFile | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [picked, setPicked] = useState<Set<number>>(new Set());
  const fileInput = useRef<HTMLInputElement>(null);

  const dupes = useMemo(
    () => new Set(file?.chains.flatMap((c, i) => (existing.some((e) => samePlan(e.plan, c.plan)) ? [i] : [])) ?? []),
    [file, existing],
  );

  // Check what was pasted (or loaded) shortly after it stops changing.
  useEffect(() => {
    const t = text.trim();
    setError(null);
    setFile(null);
    if (!t) return;
    let live = true;
    const timer = setTimeout(async () => {
      setBusy(true);
      try {
        const f = await importChains(t);
        if (!live) return;
        setFile(f);
        setPicked(new Set(f.chains.map((_, i) => i).filter((i) => !existing.some((e) => samePlan(e.plan, f.chains[i].plan)))));
      } catch (e) {
        if (live) setError((e as Error).message);
      } finally {
        if (live) setBusy(false);
      }
    }, 300);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [text]); // eslint-disable-line react-hooks/exhaustive-deps

  const openFile = async (f: File | undefined) => {
    if (!f) return;
    if (f.size > 4 * 1024 * 1024) {
      setError("That file is too big to be a chains file.");
      return;
    }
    setText(await f.text());
  };

  const sameWorld = file?.world.id === world.id;
  const add = () => {
    if (!file) return;
    const now = new Date().toISOString();
    onImport(
      file.chains
        .filter((_, i) => picked.has(i))
        .map((c) => ({
          plan: c.plan,
          query: c.query,
          savedAt: c.saved_at || now,
          baseline: baselineFor(c.plan, pals),
          manual: c.done,
          imported: { world: file.world.name || "another world", sameWorld, at: now },
        })),
    );
    onClose();
  };

  const toggle = (i: number) => {
    const next = new Set(picked);
    if (next.has(i)) next.delete(i);
    else next.add(i);
    setPicked(next);
  };

  return (
    <Modal
      title="Import chains"
      onClose={onClose}
      footer={
        <button className={primary} disabled={!file || picked.size === 0} onClick={add}>
          {picked.size ? `Add ${picked.size} chain${picked.size === 1 ? "" : "s"}` : "Add chains"}
        </button>
      }
    >
      <div className="flex items-center justify-between gap-2">
        <span className="text-sm text-ink-300">Paste a chain code, or open a chains file.</span>
        <span className="flex gap-2">
          {text && (
            <button className={secondary} onClick={() => setText("")}>
              Clear
            </button>
          )}
          <button className={secondary} onClick={() => fileInput.current?.click()}>
            Open file…
          </button>
        </span>
        <input
          ref={fileInput}
          type="file"
          accept=".json,application/json"
          className="hidden"
          onChange={(e) => {
            void openFile(e.target.files?.[0]);
            e.target.value = "";
          }}
        />
      </div>
      <textarea
        value={text.length > 20000 ? `${text.slice(0, 2000)}…\n\n(file loaded: ${Math.round(text.length / 1024)} KB)` : text}
        onChange={(e) => setText(e.target.value)}
        readOnly={text.length > 20000}
        placeholder="PSCHAIN1:…"
        spellCheck={false}
        className="mt-2 h-24 w-full resize-none rounded-md border border-ink-700 bg-ink-850 px-2 py-1.5 font-mono text-xs break-all placeholder:text-ink-600"
      />
      {busy && <p className="mt-2 text-sm text-ink-400">Checking…</p>}
      {error && <p className="mt-2 text-sm text-bad-400">{error}</p>}
      {file && (
        <>
          <p className="mt-2 text-xs text-ink-400">
            {file.chains.length} chain{file.chains.length === 1 ? "" : "s"} from <b className="text-ink-200">{file.world.name || "a world"}</b>
            {file.exported_at && `, exported ${new Date(file.exported_at).toLocaleDateString()}`}.
          </p>
          {!sameWorld && (
            <p className="mt-1 rounded-md border border-gold-400/40 bg-gold-400/5 px-2 py-1.5 text-xs text-ink-300">
              These chains were made in another world, so their step cards show that world's pals. Steps still tick off when a
              matching pal turns up in yours. To plan it with your own pals, use <b>Open in planner</b> after adding it.
            </p>
          )}
          <div className="mt-2 space-y-1.5">
            {file.chains.map((c, i) => (
              <label key={i} className="flex cursor-pointer items-start gap-3 rounded-md border border-ink-800 px-3 py-2 hover:bg-ink-850">
                <input type="checkbox" className="mt-1 accent-pal-500" checked={picked.has(i)} onChange={() => toggle(i)} />
                <ChainLine
                  plan={c.plan}
                  extra={
                    <>
                      {c.done.length > 0 && <span className="text-xs text-ink-400">{c.done.length} done</span>}
                      {dupes.has(i) && <span className="text-xs text-gold-400">already in your list</span>}
                    </>
                  }
                />
              </label>
            ))}
          </div>
        </>
      )}
    </Modal>
  );
}

async function copyText(text: string) {
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    // Older WebView2 or a blocked clipboard: fall back to a hidden text box.
    const t = document.createElement("textarea");
    t.value = text;
    t.style.position = "fixed";
    t.style.opacity = "0";
    document.body.appendChild(t);
    t.select();
    const ok = document.execCommand("copy");
    t.remove();
    if (!ok) throw new Error("Couldn't copy to the clipboard. Use Save file… instead.");
  }
}
