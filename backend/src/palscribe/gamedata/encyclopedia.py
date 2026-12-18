"""Pal reference entries for the in-app encyclopedia.

Joins the wiki data (data/wiki_pals.json, CC BY-SA 4.0, from
scripts/build_wikidata.py) with the Pal Calc species list used for breeding.
Wiki internal names have a few typos (e.g. `WingGolen`), so entries are matched
by code first and by English name second.
"""

from __future__ import annotations

import json
from functools import cache

from palscribe.gamedata import DATA, gamedata


@cache
def encyclopedia() -> list[dict]:
    gd = gamedata()
    wiki: dict[str, dict] = json.loads((DATA / "wiki_pals.json").read_text(encoding="utf-8"))
    by_name = {w["name"].lower(): w for w in wiki.values()}
    used: set[str] = set()
    out: list[dict] = []
    for s in gd.species:
        if s.dex <= 0:
            continue  # humans and test entries
        w = wiki.get(s.code.lower()) or by_name.get(s.name.lower())
        if w:
            used.add(w["code"].lower())
        out.append(_entry(w, s))
    for key, w in wiki.items():  # pals the wiki has but Pal Calc's data doesn't (yet)
        if key not in used:
            out.append(_entry(w, None))
    out.sort(key=lambda e: (e["dex"] if e["dex"] is not None else 10**6, e["variant"], e["name"]))
    return out


def _entry(w: dict | None, s) -> dict:
    w = w or {}
    dex = s.dex if s else (int(w["no"]) if str(w.get("no", "")).isdigit() else None)
    return {
        "code": s.code if s else w["code"],
        "name": s.name if s else w["name"],
        "dex": dex,
        "variant": bool(s and s.variant),
        "dex_label": s.dex_label if s else (str(dex) if dex else "—"),
        "can_breed": s is not None,
        "rarity": s.rarity if s else None,
        "breeding_power": s.breeding_power if s else None,
        "male_probability": s.male_probability if s else None,
        "wild_levels": [s.min_wild_level, s.max_wild_level] if s and s.min_wild_level else None,
        "elements": w.get("elements", []),
        "size": w.get("size", ""),
        "nocturnal": w.get("nocturnal", False),
        "hunger": w.get("hunger"),
        "sell_price": w.get("sell_price"),
        "gear": w.get("gear", ""),
        "egg": w.get("egg", ""),
        "partner": w.get("partner") or {"name": "", "description": "", "type": "", "scale": []},
        "work": w.get("work") or (s.work if s else {}),
        "passives": w.get("passives", []),
        "active": w.get("active", []),
        "stats": w.get("stats"),
        "alpha_stats": w.get("alpha_stats"),
        "wiki_page": w.get("wiki_page") or (s.name if s else "").replace(" ", "_"),
        "has_wiki_data": bool(w),
    }


def parents(code: str) -> list[dict]:
    """Every pair of species that breeds into `code` (each unordered pair once)."""
    gd = gamedata()
    s = gd.lookup_species(code)
    if not s:
        return []
    t = s.index
    n = len(gd.species)
    pairs = []
    for i in range(n):
        row = gd.child[i]
        for j in range(i, n):
            if row[j] == t and (i, j) not in gd.gendered_pairs:
                pairs.append({"a": gd.species[i].code, "b": gd.species[j].code, "genders": None})
    for (i, gi, j, gj), k in gd.gendered.items():
        if k == t and i <= j:
            pairs.append({"a": gd.species[i].code, "b": gd.species[j].code, "genders": [gi, gj]})
    return pairs
