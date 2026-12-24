import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { sharingCall, useSharing, type SharingStatus, type WorldSummary } from "../api";
import { relativeTime } from "../display";
import { cx } from "../ui";

const ago = (t: number | null) => (t ? relativeTime(new Date(t * 1000).toISOString()) : null);
const btn = "rounded-md px-3 py-1.5 text-sm transition disabled:opacity-50";

/** Share worlds with friends through a relay, and add worlds friends share with you. */
export function SharingPanel({ worlds }: { worlds: WorldSummary[] }) {
  const qc = useQueryClient();
  const { data: status } = useSharing();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // A freshly synced shared world should show up in the list right away.
  const syncs = status?.subscriptions.map((s) => s.synced_at).join(",");
  useEffect(() => {
    qc.invalidateQueries({ queryKey: ["worlds"] });
  }, [syncs, qc]);

  const run = async (method: "PUT" | "POST" | "DELETE", path: string, body?: unknown) => {
    setBusy(true);
    setError(null);
    try {
      qc.setQueryData(["sharing"], await sharingCall(method, path, body));
      qc.invalidateQueries({ queryKey: ["worlds"] });
      return true;
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      return false;
    } finally {
      setBusy(false);
    }
  };

  if (!status) return null;
  const name = (id: string | null) => worlds.find((w) => w.id === id)?.name ?? "a shared world";
  const local = worlds.filter((w) => !w.shared);

  return (
    <div className="rounded-xl border border-ink-800 p-4 text-sm">
      <div className="mb-1 text-base font-medium text-ink-100">Play together</div>
      <p className="mb-4 text-xs text-ink-400">
        A multiplayer world is saved only on the host's PC. The host shares it with a code; friends paste the code and
        their PalScribe keeps a live copy. Saves are encrypted before they leave the host's PC.
      </p>
      {error && <div className="mb-3 rounded-md border border-bad-400/40 bg-bad-400/10 px-3 py-2 text-bad-400">{error}</div>}

      <Subscriptions status={status} name={name} busy={busy} run={run} />
      <div className="my-4 border-t border-ink-800" />
      <Shares status={status} local={local} busy={busy} run={run} />
    </div>
  );
}

type Run = (method: "PUT" | "POST" | "DELETE", path: string, body?: unknown) => Promise<boolean>;

function Subscriptions({ status, name, busy, run }: { status: SharingStatus; name: (id: string | null) => string; busy: boolean; run: Run }) {
  const [code, setCode] = useState("");
  return (
    <div>
      <div className="mb-2 text-xs font-medium tracking-wide text-ink-300 uppercase">Worlds shared with you</div>
      {status.subscriptions.map((s) => (
        <div key={s.room} className="mb-2 flex items-center gap-3 rounded-md bg-ink-900 px-3 py-2">
          <div className="min-w-0 flex-1">
            <div className="font-medium text-ink-100">{s.world_id ? name(s.world_id) : "Waiting for the first upload…"}</div>
            <div className={cx("text-xs", s.error ? "text-bad-400" : "text-ink-400")}>
              {s.error ?? (s.synced_at ? `updated ${ago(s.synced_at)} · checks every 30 s` : "checking…")}
            </div>
          </div>
          <button disabled={busy} onClick={() => run("DELETE", `/subscriptions/${s.room}`)} className={cx(btn, "text-ink-400 hover:text-bad-400")}>
            Remove
          </button>
        </div>
      ))}
      <form
        className="flex gap-2"
        onSubmit={async (e) => {
          e.preventDefault();
          if (code.trim() && (await run("POST", "/subscriptions", { code }))) setCode("");
        }}
      >
        <input
          value={code}
          onChange={(e) => setCode(e.target.value)}
          placeholder="Paste a share code from the host (palscribe-share:…)"
          className="min-w-0 flex-1 rounded-md border border-ink-700 bg-ink-850 px-2 py-1.5 font-mono text-xs placeholder:font-sans placeholder:text-ink-600"
        />
        <button disabled={busy || !code.trim()} className={cx(btn, "border border-pal-600 text-pal-400 hover:bg-pal-500/10")}>
          Add
        </button>
      </form>
    </div>
  );
}

function Shares({ status, local, busy, run }: { status: SharingStatus; local: WorldSummary[]; busy: boolean; run: Run }) {
  const [editing, setEditing] = useState(false);
  const [url, setUrl] = useState("");
  const [key, setKey] = useState("");
  const [token, setToken] = useState("");
  const [copied, setCopied] = useState<string | null>(null);

  if (!status.relay || editing) {
    return (
      <div>
        <div className="mb-1 text-xs font-medium tracking-wide text-ink-300 uppercase">Share your worlds</div>
        <p className="mb-3 text-xs text-ink-400">
          To share a world you host, PalScribe sets up a free relay in your own Cloudflare account. It passes the encrypted save
          to your friends. Friends don't need this, only the code.
        </p>
        <ol className="mb-3 space-y-2 text-xs text-ink-300">
          <li>
            <span className="text-ink-100">1.</span>{" "}
            <a href={status.token_url} target="_blank" rel="noreferrer" className="text-pal-400 hover:underline">
              Open Cloudflare's token page ↗
            </a>{" "}
            (sign up free with just an email if you have no account). The permissions are already filled in: scroll down and
            click <b>Continue to summary</b>, then <b>Create token</b>. (If the form opens empty, use the{" "}
            <b>Edit Cloudflare Workers</b> template instead.)
          </li>
          <li>
            <span className="text-ink-100">2.</span> Copy the token and paste it here. PalScribe uses it once to set up the
            relay and doesn't keep it; you can delete it on that page afterwards.
          </li>
        </ol>
        <form
          className="flex gap-2"
          onSubmit={async (e) => {
            e.preventDefault();
            if (await run("POST", "/relay/setup", { token })) {
              setEditing(false);
              setToken("");
            }
          }}
        >
          <input
            value={token}
            onChange={(e) => setToken(e.target.value)}
            type="password"
            placeholder="Cloudflare API token"
            className="min-w-0 flex-1 rounded-md border border-ink-700 bg-ink-850 px-2 py-1.5 text-xs placeholder:text-ink-600"
          />
          <button disabled={busy || !token.trim()} className={cx(btn, "border border-pal-600 text-pal-400 hover:bg-pal-500/10")}>
            {busy ? "Setting up…" : "Set up my relay"}
          </button>
          {editing && (
            <button type="button" onClick={() => setEditing(false)} className={cx(btn, "text-ink-400")}>
              Cancel
            </button>
          )}
        </form>

        <details className="mt-3 text-xs text-ink-400">
          <summary className="cursor-pointer hover:text-ink-300">I already have a relay</summary>
          <form
            className="mt-2 grid gap-2 sm:grid-cols-[1fr_1fr_auto]"
            onSubmit={async (e) => {
              e.preventDefault();
              if (await run("PUT", "/relay", { url, upload_key: key })) {
                setEditing(false);
                setKey("");
              }
            }}
          >
            <input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="Relay address (…workers.dev)" className="rounded-md border border-ink-700 bg-ink-850 px-2 py-1.5 text-xs placeholder:text-ink-600" />
            <input value={key} onChange={(e) => setKey(e.target.value)} type="password" placeholder="Upload key" className="rounded-md border border-ink-700 bg-ink-850 px-2 py-1.5 text-xs placeholder:text-ink-600" />
            <button disabled={busy || !url.trim() || !key.trim()} className={cx(btn, "border border-ink-700 text-ink-300 hover:border-pal-600")}>
              Connect
            </button>
          </form>
        </details>
      </div>
    );
  }

  return (
    <div>
      <div className="mb-2 flex items-baseline gap-2">
        <div className="text-xs font-medium tracking-wide text-ink-300 uppercase">Share your worlds</div>
        <div className="ml-auto truncate text-[11px] text-ink-600" title={status.relay.url}>
          relay {status.relay.url.replace(/^https?:\/\//, "")} ·{" "}
          <button onClick={() => setEditing(true)} className="hover:text-ink-300">
            change
          </button>
        </div>
      </div>
      {status.relay.ready && (status.relay.version ?? 2) < 2 && (
        <div className="mb-2 flex items-center gap-3 rounded-md border border-gold-400/30 bg-gold-400/5 px-3 py-2 text-xs text-gold-400">
          <span className="flex-1">
            Your relay is out of date. Update it to share breeding chains with your team: it takes a new Cloudflare token, and
            the address and share codes stay the same.
          </span>
          <button onClick={() => setEditing(true)} className={cx(btn, "border border-gold-400/50 text-gold-400 hover:bg-gold-400/10")}>
            Update relay
          </button>
        </div>
      )}
      {!status.relay.ready && (
        <div className="mb-2 rounded-md border border-gold-400/30 bg-gold-400/5 px-3 py-2 text-xs text-gold-400">
          Your relay is set up. Cloudflare is still preparing its address, which can take a few minutes for a new account.
          You can share worlds now; uploads start on their own once it's ready.
        </div>
      )}
      {local.map((w) => {
        const share = status.worlds[w.id];
        return (
          <div key={w.id} className="mb-2 rounded-md bg-ink-900 px-3 py-2">
            <div className="flex items-center gap-3">
              <div className="min-w-0 flex-1">
                <span className="font-medium text-ink-100">{w.name ?? w.id}</span>
                {share && (
                  <span className={cx("ml-2 text-xs", share.error ? "text-bad-400" : "text-ink-400")}>
                    {share.error ?? (share.uploaded_at ? `shared · uploaded ${ago(share.uploaded_at)}` : "uploading…")}
                  </span>
                )}
              </div>
              {share ? (
                <button disabled={busy} onClick={() => run("DELETE", `/worlds/${w.id}`)} className={cx(btn, "text-ink-400 hover:text-bad-400")}>
                  Stop sharing
                </button>
              ) : (
                <button disabled={busy} onClick={() => run("POST", `/worlds/${w.id}`)} className={cx(btn, "border border-ink-700 text-ink-300 hover:border-pal-600 hover:text-pal-400")}>
                  Share
                </button>
              )}
            </div>
            {share && (
              <div className="mt-2 flex items-center gap-2">
                <code className="min-w-0 flex-1 truncate rounded bg-ink-950 px-2 py-1 text-[11px] text-ink-300" title="Send this to friends who play on this world">
                  {share.code}
                </code>
                <button
                  onClick={() => {
                    navigator.clipboard.writeText(share.code);
                    setCopied(w.id);
                    setTimeout(() => setCopied(null), 1500);
                  }}
                  className={cx(btn, "border border-ink-700 text-xs text-ink-300 hover:border-pal-600")}
                >
                  {copied === w.id ? "Copied" : "Copy code"}
                </button>
              </div>
            )}
          </div>
        );
      })}
      <p className="text-[11px] text-ink-600">
        While PalScribe runs, a shared world is uploaded at most every 2 minutes after the game saves. Anyone with the code can
        read that world, so send it only to people who play on it. Stop sharing to make old codes useless.
      </p>
    </div>
  );
}
