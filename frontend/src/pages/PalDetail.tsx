import type { Pal } from "../api";
import { ivTotal, locationLabel, moveLabel, speciesLabel, titleCase } from "../display";
import { Badge, GenderIcon, IVBar, PassiveChip, SectionTitle, Stars } from "../ui";

export function PalDetail({ pal, onClose, onPassive }: { pal: Pal; onClose: () => void; onPassive: (code: string) => void }) {
  const rows: [string, React.ReactNode][] = [
    ["Owner", pal.owner_name ?? "—"],
    ["Location", `${locationLabel[pal.location.kind]}${pal.location.slot != null ? ` · slot ${pal.location.slot + 1}` : ""}`],
    ["Obtained", pal.owned_at ? new Date(pal.owned_at).toLocaleString() : "—"],
    ["Exp", pal.exp.toLocaleString()],
    ["Trust", pal.trust.toLocaleString()],
    ["Hunger", pal.hunger != null ? Math.round(pal.hunger) : "—"],
    ["Sanity", pal.sanity != null ? Math.round(pal.sanity) : "—"],
    ["Sickness", pal.sick ?? "—"],
    ["On expedition", pal.on_expedition ? "Yes" : "No"],
  ];
  const souls = Object.entries(pal.souls).filter(([, n]) => n > 0);

  return (
    <aside className="sticky top-20 h-[calc(100vh-6.5rem)] w-80 shrink-0 overflow-y-auto rounded-xl border border-ink-700 bg-ink-900 p-5">
      <div className="flex items-start justify-between">
        <div>
          <div className="flex items-center gap-2 text-xl font-semibold">
            {pal.nickname || speciesLabel(pal.species)}
            <GenderIcon g={pal.gender} />
          </div>
          <div className="mt-1 flex items-center gap-1.5 text-sm text-ink-400">
            {pal.nickname && <span>{speciesLabel(pal.species)}</span>}
            <span className="num">Lv {pal.level}</span>
            {pal.is_alpha && <Badge tone="alpha">alpha</Badge>}
            {pal.is_lucky && <Badge tone="lucky">lucky</Badge>}
            <Stars n={pal.condenser_stars} />
          </div>
          <div className="mt-0.5 font-mono text-[11px] text-ink-600">{pal.character_id}</div>
        </div>
        <button onClick={onClose} className="text-xl leading-none text-ink-400 hover:text-ink-100" aria-label="Close">
          ×
        </button>
      </div>

      <div className="mt-5">
        <SectionTitle right={<span className="num text-xs text-ink-400">{ivTotal(pal.ivs)}/300</span>}>IVs</SectionTitle>
        <div className="space-y-1.5">
          <IVBar label="H" value={pal.ivs.hp} />
          <IVBar label="A" value={pal.ivs.attack} />
          <IVBar label="D" value={pal.ivs.defense} />
        </div>
      </div>

      <div className="mt-5">
        <SectionTitle>Passives</SectionTitle>
        {pal.passives.length ? (
          <div className="flex flex-wrap gap-1.5">
            {pal.passives.map((x) => (
              <PassiveChip key={x} code={x} onClick={() => onPassive(x)} />
            ))}
          </div>
        ) : (
          <div className="text-sm text-ink-600">None</div>
        )}
        <div className="mt-1.5 text-[11px] text-ink-600">Click a passive to filter the table by it.</div>
      </div>

      <div className="mt-5">
        <SectionTitle>Moves</SectionTitle>
        <ul className="space-y-0.5 text-sm">
          {pal.equipped_moves.map((m) => (
            <li key={m}>{moveLabel(m)}</li>
          ))}
        </ul>
        {pal.mastered_moves.length > 0 && (
          <div className="mt-1 text-xs text-ink-400">+{pal.mastered_moves.length} learned from skill fruit</div>
        )}
      </div>

      {souls.length > 0 && (
        <div className="mt-5">
          <SectionTitle>Soul upgrades</SectionTitle>
          <div className="grid grid-cols-2 gap-1 text-sm">
            {souls.map(([k, n]) => (
              <div key={k} className="flex justify-between">
                <span className="text-ink-400">{titleCase(k)}</span>
                <span className="num">+{n}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="mt-5">
        <SectionTitle>Details</SectionTitle>
        <dl className="space-y-1 text-sm">
          {rows.map(([k, val]) => (
            <div key={k} className="flex justify-between gap-3">
              <dt className="text-ink-400">{k}</dt>
              <dd className="num text-right">{val}</dd>
            </div>
          ))}
        </dl>
      </div>
    </aside>
  );
}
