import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { pickSaveFolder, setSaveFolder, useSaveFolder } from "../api";
import { cx } from "../ui";

/** Shows which folder saves are read from, with a button to choose another. */
export function SaveFolderPicker({ prominent }: { prominent?: boolean }) {
  const qc = useQueryClient();
  const { data: folder } = useSaveFolder();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [typing, setTyping] = useState(false);
  const [typed, setTyped] = useState("");

  const apply = async (path: string | null) => {
    setError(null);
    try {
      const next = await setSaveFolder(path);
      qc.setQueryData(["save-folder"], next);
      qc.invalidateQueries({ queryKey: ["worlds"] });
      setTyping(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const choose = async () => {
    setBusy(true);
    setError(null);
    try {
      const path = await pickSaveFolder();
      if (path) await apply(path);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  if (!folder) return null;
  const btn = "rounded-md px-3 py-1.5 text-sm transition disabled:opacity-50";

  return (
    <div className={cx("rounded-xl border p-4 text-sm", prominent ? "border-pal-600 bg-ink-900" : "border-ink-800")}>
      {prominent && (
        <div className="mb-2 text-base font-medium text-ink-100">
          No Palworld worlds found in this folder. If your saves are somewhere else, choose that folder.
        </div>
      )}
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <div className="min-w-0 flex-1">
          <div className="text-xs text-ink-400">
            Reading saves from{folder.custom ? " (chosen by you)" : folder.from_env ? " (set by PALSCRIBE_SAVE_ROOT)" : ""}
          </div>
          <div className="truncate font-mono text-xs text-ink-300" title={folder.save_root}>
            {folder.save_root}
          </div>
        </div>
        {!folder.from_env && (
          <span className="flex flex-wrap gap-1.5">
            <button
              onClick={choose}
              disabled={busy}
              className={cx(btn, prominent ? "bg-pal-500 font-semibold text-ink-950 hover:bg-pal-400" : "border border-ink-700 text-ink-300 hover:border-pal-500 hover:text-ink-100")}
            >
              {busy ? "Waiting for the folder window…" : "Choose save folder…"}
            </button>
            <button onClick={() => setTyping(!typing)} className={cx(btn, "text-ink-400 hover:text-ink-100")}>
              Paste a path
            </button>
            {folder.custom && (
              <button onClick={() => apply(null)} className={cx(btn, "text-ink-400 hover:text-ink-100")} title={folder.standard_root}>
                Use the standard folder
              </button>
            )}
          </span>
        )}
      </div>
      {typing && (
        <form
          className="mt-3 flex gap-1.5"
          onSubmit={(e) => {
            e.preventDefault();
            if (typed.trim()) apply(typed);
          }}
        >
          <input
            autoFocus
            value={typed}
            onChange={(e) => setTyped(e.target.value)}
            placeholder="e.g. D:\Backups\Palworld\SaveGames"
            className="min-w-0 flex-1 rounded-md border border-ink-700 bg-ink-850 px-2 py-1.5 font-mono text-xs placeholder:text-ink-600"
          />
          <button type="submit" className={cx(btn, "bg-pal-500 font-semibold text-ink-950 hover:bg-pal-400")}>
            Use this folder
          </button>
        </form>
      )}
      {error && <div className="mt-2 text-xs text-bad-400">{error}</div>}
      {prominent && (
        <div className="mt-3 text-xs leading-relaxed text-ink-400">
          Steam saves are normally in <code>%LocalAppData%\Pal\Saved\SaveGames</code>. You can pick that folder, one inside
          it, or a single world's folder (the one with <code>Level.sav</code>). Saves from the Xbox app / Game Pass version
          aren't supported yet.
        </div>
      )}
    </div>
  );
}
