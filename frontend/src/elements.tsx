// Element and work-suitability labels shared by the Paldeck pages.
import { cx } from "./ui";

const ELEMENT_COLORS: Record<string, string> = {
  Neutral: "#b9a594",
  Fire: "#e8663d",
  Water: "#3d8fe8",
  Grass: "#5cb85c",
  Electric: "#e8c53d",
  Ice: "#7fd3e8",
  Ground: "#b07a3d",
  Dark: "#9b4dca",
  Dragon: "#c94d8f",
};

export const ELEMENTS = Object.keys(ELEMENT_COLORS);

export function ElementChip({ element, small }: { element: string; small?: boolean }) {
  const c = ELEMENT_COLORS[element] ?? "#8a96a3";
  return (
    <span
      className={cx("inline-flex items-center gap-1 rounded-md border font-medium", small ? "px-1.5 py-0 text-[11px]" : "px-2 py-0.5 text-xs")}
      style={{ color: c, borderColor: `${c}80`, background: `${c}1a` }}
    >
      <span className="h-1.5 w-1.5 rounded-full" style={{ background: c }} />
      {element}
    </span>
  );
}

export const WORK_TYPES = [
  "Kindling",
  "Watering",
  "Planting",
  "Generating Electricity",
  "Handiwork",
  "Gathering",
  "Lumbering",
  "Mining",
  "Medicine Production",
  "Cooling",
  "Transporting",
  "Farming",
];

/** Short labels, also used to match the old Pal Calc names (e.g. GenerateElectricity). */
export const WORK_SHORT: Record<string, string> = {
  Kindling: "Kindling",
  Watering: "Watering",
  Planting: "Planting",
  "Generating Electricity": "Electricity",
  Handiwork: "Handiwork",
  Gathering: "Gathering",
  Lumbering: "Lumbering",
  Mining: "Mining",
  "Medicine Production": "Medicine",
  Cooling: "Cooling",
  Transporting: "Transport",
  Farming: "Farming",
};
