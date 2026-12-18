// Ready-made passive sets for common breeding goals, plus sets the user saves.
// Presets follow the builds most Palworld 1.0 guides recommend; all are breedable passives.
import { useState } from "react";
import { useStoredDoc } from "./api";
import { passiveInfo, passiveLabel } from "./display";
import { cx, PassiveChip } from "./ui";

export interface PassiveSet {
  name: string;
  passives: string[];
  note?: string;
}

export const PRESET_SETS: PassiveSet[] = [
  {
    name: "Max work speed",
    note: "Base worker. Work Speed +175% in total; Work Slave's attack penalty doesn't matter at the base.",
    passives: ["CraftSpeed_up3", "CraftSpeed_up2", "Rare", "PAL_CorporateSlave"],
  },
  {
    name: "Easy worker",
    note: "Base worker from common passives, no rainbow tier needed. Work Speed +100% and slower sanity loss.",
    passives: ["CraftSpeed_up2", "PAL_CorporateSlave", "CraftSpeed_up1", "PAL_Sanity_Down_2"],
  },
  {
    name: "Tireless worker",
    note: "Fast worker that barely needs food or rest.",
    passives: ["CraftSpeed_up3", "CraftSpeed_up2", "PAL_Sanity_Down_3", "PAL_FullStomach_Down_3"],
  },
  {
    name: "Party attacker",
    note: "Combat pal for your team: as much attack as possible.",
    passives: ["PAL_ALLAttack_up3", "Legend", "Rare", "Noukin"],
  },
  {
    name: "Boss fighter",
    note: "Tougher combat pal for towers and raids: can't be flinched or knocked back, and uses skills more often.",
    passives: ["PAL_ALLAttack_up3", "Legend", "Deffence_up3", "CoolTimeReduction_Up_1"],
  },
  {
    name: "Flying mount",
    note: "Fastest travel: Movement Speed +70% and more stamina.",
    passives: ["MoveSpeed_up_3", "Legend", "MoveSpeed_up_2", "Stamina_Up_1"],
  },
  {
    name: "Ground mount",
    note: "Fast ground mount with an extra jump.",
    passives: ["MoveSpeed_up_3", "Legend", "Stamina_Up_1", "RideJumpCount_Increase1"],
  },
];

/** Buttons for preset and saved passive sets; hover one to see its passives and effects, click to use it. */
export function PassiveSets({ current, onApply }: { current: string[]; onApply: (codes: string[]) => void }) {
  const saved = useStoredDoc<PassiveSet[]>("passive_sets", []);
  const [naming, setNaming] = useState(false);
  const [name, setName] = useState("");
  const same = (a: string[], b: string[]) => a.length === b.length && a.every((x) => b.includes(x));
  const alreadySaved = saved.data.some((s) => same(s.passives, current));

  const saveCurrent = () => {
    const n = name.trim();
    if (!n || current.length === 0) return;
    saved.save([...saved.data.filter((s) => s.name !== n), { name: n, passives: current }]);
    setNaming(false);
    setName("");
  };

  return (
    <div className="relative mt-4 space-y-2">
      <div className="text-xs text-ink-400">Quick sets: hover to see the passives, click to use them</div>
      <div className="flex flex-wrap gap-1.5">
        {PRESET_SETS.map((s) => (
          <SetButton key={s.name} set={s} active={same(s.passives, current)} onApply={onApply} />
        ))}
      </div>
      {saved.data.length > 0 && (
        <>
          <div className="pt-1 text-xs text-ink-400">Your saved sets</div>
          <div className="flex flex-wrap gap-1.5">
            {saved.data.map((s) => (
              <SetButton
                key={s.name}
                set={s}
                active={same(s.passives, current)}
                onApply={onApply}
                onDelete={() => saved.save(saved.data.filter((x) => x.name !== s.name))}
              />
            ))}
          </div>
        </>
      )}
      {current.length > 0 && !alreadySaved && !naming && (
        <button onClick={() => setNaming(true)} className="text-xs text-pal-400 hover:underline">
          + Save these {current.length} passives as a set
        </button>
      )}
      {naming && (
        <form
          className="flex gap-1.5"
          onSubmit={(e) => {
            e.preventDefault();
            saveCurrent();
          }}
        >
          <input
            autoFocus
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Name, e.g. My miner"
            maxLength={40}
            className="min-w-0 flex-1 rounded-md border border-ink-700 bg-ink-850 px-2 py-1 text-xs placeholder:text-ink-600"
          />
          <button type="submit" disabled={!name.trim()} className="rounded-md bg-pal-500 px-2 py-1 text-xs font-semibold text-ink-950 disabled:opacity-40">
            Save
          </button>
          <button type="button" onClick={() => setNaming(false)} className="rounded-md px-2 py-1 text-xs text-ink-400 hover:text-ink-100">
            Cancel
          </button>
        </form>
      )}
    </div>
  );
}

function SetButton({
  set,
  active,
  onApply,
  onDelete,
}: {
  set: PassiveSet;
  active: boolean;
  onApply: (codes: string[]) => void;
  onDelete?: () => void;
}) {
  return (
    <div className="group">
      <span
        className={cx(
          "flex items-center rounded-full border text-xs transition",
          active ? "border-pal-500 bg-pal-500/15 text-pal-400" : "border-ink-700 text-ink-300 hover:border-pal-500 hover:text-ink-100",
        )}
      >
        <button onClick={() => onApply(set.passives)} className="py-1 pr-2.5 pl-2.5">
          {set.name}
        </button>
        {onDelete && (
          <button onClick={onDelete} title={`Delete the set "${set.name}"`} className="-ml-1 pr-2 text-ink-600 hover:text-bad-400">
            ×
          </button>
        )}
      </span>
      {/* Hover card: the set's passives with their full effects. */}
      {/* Shown under the whole list (not the button) so it never runs off the page edge. */}
      <div className="pointer-events-none absolute top-full right-0 left-0 z-40 hidden pt-1.5 group-hover:block">
      <div className="rounded-lg border border-ink-700 bg-ink-900 p-3 shadow-xl">
        <div className="text-sm font-semibold">{set.name}</div>
        {set.note && <div className="mt-1 text-xs text-ink-400">{set.note}</div>}
        <ul className="mt-2 space-y-1.5">
          {set.passives.map((p) => (
            <li key={p}>
              <PassiveChip code={p} />
              <div className="mt-0.5 text-xs whitespace-pre-line text-ink-300">{passiveInfo(p)?.description ?? passiveLabel(p)}</div>
            </li>
          ))}
        </ul>
      </div>
      </div>
    </div>
  );
}
