import { useEffect, useState, type ReactNode } from "react";
import { passiveInfo, passiveLabel, passiveMatches, passiveTone, type PassiveTone } from "./display";

export function cx(...parts: (string | false | null | undefined)[]) {
  return parts.filter(Boolean).join(" ");
}

export function Card({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cx("rounded-xl border border-ink-700 bg-ink-900 p-4", className)}>{children}</div>;
}

/** A centred dialog over a dimmed page. Esc or a click outside closes it. */
export function Modal({ title, onClose, children, footer }: { title: string; onClose: () => void; children: ReactNode; footer?: ReactNode }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div role="dialog" aria-modal="true" aria-label={title} className="flex max-h-[85vh] w-full max-w-xl flex-col rounded-xl border border-ink-700 bg-ink-900 shadow-2xl">
        <div className="flex items-center justify-between border-b border-ink-800 px-4 py-3">
          <h2 className="font-semibold">{title}</h2>
          <button onClick={onClose} className="rounded px-2 text-ink-400 hover:bg-ink-800 hover:text-ink-100" aria-label="Close">
            ✕
          </button>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto px-4 py-3">{children}</div>
        {footer && <div className="flex flex-wrap items-center justify-end gap-2 border-t border-ink-800 px-4 py-3">{footer}</div>}
      </div>
    </div>
  );
}

export function SectionTitle({ children, right }: { children: ReactNode; right?: ReactNode }) {
  return (
    <div className="mb-3 flex items-baseline justify-between gap-4">
      <h2 className="text-xs font-semibold tracking-widest text-ink-400 uppercase">{children}</h2>
      {right}
    </div>
  );
}

export function Stat({ label, value, sub }: { label: string; value: ReactNode; sub?: ReactNode }) {
  return (
    <div>
      <div className="text-xs text-ink-400">{label}</div>
      <div className="num text-2xl font-semibold text-ink-100">{value}</div>
      {sub && <div className="text-xs text-ink-400">{sub}</div>}
    </div>
  );
}

const toneClass: Record<PassiveTone, string> = {
  rainbow: "chip-rainbow",
  great: "border-gold-400/50 bg-gold-400/10 text-gold-400",
  good: "border-pal-500/40 bg-pal-500/10 text-pal-400",
  bad: "border-bad-400/40 bg-bad-400/10 text-bad-400",
  neutral: "border-ink-600 bg-ink-800 text-ink-300",
};

export function PassiveChip({ code, onClick, active }: { code: string; onClick?: () => void; active?: boolean }) {
  const Tag = onClick ? "button" : "span";
  return (
    <Tag
      title={passiveInfo(code)?.description ?? code}
      onClick={onClick}
      className={cx(
        "inline-flex items-center rounded-md border px-1.5 py-0.5 text-[11px] leading-tight whitespace-nowrap",
        toneClass[passiveTone(code)],
        onClick && "cursor-pointer hover:brightness-125",
        active && "ring-1 ring-ink-100",
      )}
    >
      {passiveTone(code) === "rainbow" ? <span className="rainbow-text">{passiveLabel(code)}</span> : passiveLabel(code)}
    </Tag>
  );
}

export function Badge({ children, tone = "neutral" }: { children: ReactNode; tone?: "alpha" | "lucky" | "neutral" }) {
  const cls = {
    alpha: "bg-bad-400/15 text-bad-400",
    lucky: "bg-gold-400/15 text-gold-400",
    neutral: "bg-ink-700 text-ink-300",
  }[tone];
  return <span className={cx("rounded px-1 py-px text-[10px] font-semibold tracking-wide uppercase", cls)}>{children}</span>;
}

/** Horizontal 0–100 IV bar. */
export function IVBar({ label, value }: { label: string; value: number }) {
  const color = value >= 90 ? "bg-gold-400" : value >= 60 ? "bg-pal-500" : value >= 30 ? "bg-ink-400" : "bg-bad-400";
  return (
    <div className="flex items-center gap-1.5" title={`${label} IV ${value}`}>
      <span className="w-3 text-[10px] text-ink-400">{label}</span>
      <div className="h-1.5 w-12 overflow-hidden rounded-full bg-ink-700">
        <div className={cx("h-full rounded-full", color)} style={{ width: `${value}%` }} />
      </div>
      <span className="num w-6 text-right text-[11px] text-ink-300">{value}</span>
    </div>
  );
}

export function Stars({ n }: { n: number }) {
  if (!n) return <span className="text-ink-600">—</span>;
  return (
    <span className="text-gold-400" title={`Condenser ${n}★`}>
      {"★".repeat(n)}
    </span>
  );
}

export function GenderIcon({ g }: { g: "male" | "female" | null }) {
  if (!g) return <span className="text-ink-600">·</span>;
  return g === "male" ? (
    <span className="text-sky-400" title="Male">♂</span>
  ) : (
    <span className="text-pink-400" title="Female">♀</span>
  );
}

export function Loading({ what }: { what: string }) {
  return (
    <div className="flex items-center gap-3 p-8 text-ink-400">
      <span className="h-4 w-4 animate-spin rounded-full border-2 border-ink-600 border-t-pal-400" />
      Reading {what}… the first load of a world takes about 10 seconds.
    </div>
  );
}

export function ErrorBox({ error }: { error: unknown }) {
  return (
    <div className="m-6 rounded-lg border border-bad-400/40 bg-bad-400/10 p-4 text-sm text-bad-400">
      <div className="font-semibold">Couldn’t load data</div>
      <div className="mt-1 font-mono text-xs opacity-80">{String(error)}</div>
      <div className="mt-2 text-ink-300">Is the backend running? Start it with <code>uv run palscribe</code> in <code>backend</code>.</div>
    </div>
  );
}

/**
 * Search box for passives: matches name, description ("work speed") and code.
 * `inline` keeps the result list open under the box; otherwise it pops up while focused.
 */
export function PassiveSearch({
  options,
  onPick,
  counts,
  placeholder = "Search passives…",
  disabled,
  inline,
  className,
}: {
  options: string[];
  onPick: (code: string) => void;
  counts?: Map<string, number>;
  placeholder?: string;
  disabled?: boolean;
  inline?: boolean;
  className?: string;
}) {
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const shown = options.filter((c) => passiveMatches(c, q));
  const list = (
    <ul
      className={cx(
        "max-h-64 overflow-y-auto rounded-md border border-ink-700 bg-ink-900",
        !inline && "absolute z-30 mt-1 w-72 shadow-xl",
        inline && "mt-1",
      )}
    >
      {shown.map((c) => {
        const n = counts?.get(c.toLowerCase());
        const desc = passiveInfo(c)?.description;
        return (
          <li key={c}>
            <button
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => onPick(c)}
              className="flex w-full min-w-0 items-center gap-2 px-2 py-1 text-left hover:bg-ink-800"
            >
              <PassiveChip code={c} />
              <span className="min-w-0 truncate text-xs text-ink-400">{desc}</span>
              {counts && (
                <span className={cx("num ml-auto shrink-0 text-xs", n ? "text-ink-300" : "text-ink-600")}>{n || "none"}</span>
              )}
            </button>
          </li>
        );
      })}
      {shown.length === 0 && <li className="px-2 py-1 text-xs text-ink-600">No passive matches “{q}”</li>}
    </ul>
  );
  return (
    <div className={cx("relative", className)}>
      <input
        value={q}
        disabled={disabled}
        onChange={(e) => setQ(e.target.value)}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        placeholder={placeholder}
        className="w-full rounded-md border border-ink-700 bg-ink-850 px-2 py-1.5 text-sm placeholder:text-ink-600 disabled:opacity-50"
      />
      {!disabled && (inline || open) && list}
    </div>
  );
}
