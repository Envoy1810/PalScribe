"""Exporting breeding chains to a file or a copy-paste code, and importing them back.

A chain file is JSON (``format: "palscribe-chains"``). A chain code is the same JSON,
deflated and base64url-encoded behind ``PSCHAIN1:``, so it fits in a chat message.

Imports come from other people, so they are untrusted: size and nesting caps before
parsing, strict models after, and only known species and passive codes. Pals are
slimmed on export to what a step card shows (no owner ids, IVs or save details).
"""

from __future__ import annotations

import base64
import binascii
import json
import re
import zlib
from datetime import datetime, timezone
from typing import Any
from urllib.parse import parse_qsl, urlencode

from pydantic import BaseModel, Field, ValidationError, field_validator

from palscribe.breeding.plan import BreedPlan, PlanPal
from palscribe.gamedata import GameData
from palscribe.model.models import Location, Pal

FORMAT = "palscribe-chains"
VERSION = 1
CODE_PREFIX = "PSCHAIN1:"
MAX_TEXT = 4 * 1024 * 1024  # pasted text or file
MAX_JSON = 8 * 1024 * 1024  # after inflating a code
MAX_CHAINS = 50
MAX_NODES = 400  # pals in one chain's tree
MAX_DEPTH = 40
CODE_RE = re.compile(r"^[A-Za-z0-9_]{1,80}$")  # species, passive and move codes
QUERY_KEYS = {"target", "p", "owner", "base", "wild", "eggs", "extra", "rev", "surgery", "gold"}


class ChainIOError(ValueError):
    """An export or import that can't be done; the message is shown to the user."""


class ChainWorld(BaseModel):
    id: str = Field("", max_length=64)
    name: str = Field("", max_length=100)


class ExportChain(BaseModel):
    plan: BreedPlan
    query: str = Field("", max_length=2000)
    saved_at: str = Field("", max_length=40)
    done: list[int] = Field(default_factory=list, max_length=64, description="steps already done when exported")


class ChainFile(BaseModel):
    format: str
    version: int
    app_version: str = Field("", max_length=20)
    exported_at: str = Field("", max_length=40)
    world: ChainWorld = ChainWorld()
    chains: list[ExportChain] = Field(max_length=MAX_CHAINS)

    @field_validator("format")
    @classmethod
    def _format(cls, v: str) -> str:
        if v != FORMAT:
            raise ValueError("not a PalScribe chains file")
        return v


# --- export ---------------------------------------------------------------------


def _slim_pal(p: Pal) -> Pal:
    """What a step card needs; owner ids, IVs and save internals stay on this PC."""
    return Pal(
        instance_id=p.instance_id,
        character_id=p.species,
        species=p.species,
        is_alpha=p.is_alpha,
        is_lucky=p.is_lucky,
        gender=p.gender,
        nickname=p.nickname,
        level=p.level,
        passives=list(p.passives),
        owner_name=p.owner_name,
        location=Location(kind=p.location.kind),
    )


def _slim_node(n: PlanPal) -> PlanPal:
    return n.model_copy(
        update={"pal": _slim_pal(n.pal) if n.pal else None, "parents": [_slim_node(p) for p in n.parents]}
    )


def slim_plan(plan: BreedPlan) -> BreedPlan:
    return plan.model_copy(update={"tree": _slim_node(plan.tree) if plan.tree else None})


def clean_query(query: str) -> str:
    """Keep only the planner's own settings."""
    return urlencode([(k, v[:100]) for k, v in parse_qsl(query[:2000]) if k in QUERY_KEYS][:40])


def build_file(world: ChainWorld, chains: list[ExportChain], app_version: str) -> ChainFile:
    if not chains:
        raise ChainIOError("Pick at least one chain to export")
    if len(chains) > MAX_CHAINS:
        raise ChainIOError(f"At most {MAX_CHAINS} chains at a time")
    out = []
    for c in chains:
        plan = slim_plan(c.plan)
        out.append(ExportChain(plan=plan, query=clean_query(c.query), saved_at=c.saved_at, done=sorted(set(c.done))))
    return ChainFile(
        format=FORMAT,
        version=VERSION,
        app_version=app_version,
        exported_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        world=world,
        chains=out,
    )


def to_json(f: ChainFile) -> str:
    return f.model_dump_json(indent=1, exclude_defaults=True)


def to_code(f: ChainFile) -> str:
    raw = f.model_dump_json(exclude_defaults=True).encode("utf-8")
    packed = zlib.compress(raw, 9)
    return CODE_PREFIX + base64.urlsafe_b64encode(packed).decode("ascii").rstrip("=")


# --- import ---------------------------------------------------------------------


def _inflate(code: str) -> bytes:
    body = re.sub(r"\s+", "", code[len(CODE_PREFIX):])
    try:
        packed = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))
    except (binascii.Error, ValueError):
        raise ChainIOError("That chain code is damaged (not valid base64). Copy it again.") from None
    d = zlib.decompressobj()
    try:
        raw = d.decompress(packed, MAX_JSON)
    except zlib.error:
        raise ChainIOError("That chain code is damaged. Copy it again, all of it.") from None
    if d.unconsumed_tail or not d.eof:
        raise ChainIOError("That chain code is damaged, too big or cut short. Copy it again, all of it.")
    return raw


def _check_shape(doc: Any) -> None:
    """Caps on tree size and nesting before the models see it (deep nesting would crash them)."""
    if not isinstance(doc, dict) or not isinstance(doc.get("chains"), list):
        raise ChainIOError("That isn't a PalScribe chains file.")
    if len(doc["chains"]) > MAX_CHAINS:
        raise ChainIOError(f"Too many chains (at most {MAX_CHAINS}).")
    for c in doc["chains"]:
        tree = c.get("plan", {}).get("tree") if isinstance(c, dict) and isinstance(c.get("plan"), dict) else None
        stack = [(tree, 1)] if tree is not None else []
        count = 0
        while stack:
            node, depth = stack.pop()
            count += 1
            if depth > MAX_DEPTH or count > MAX_NODES:
                raise ChainIOError("A chain in there is far too big to be real.")
            if not isinstance(node, dict):
                raise ChainIOError("That isn't a PalScribe chains file.")
            parents = node.get("parents", [])
            if not isinstance(parents, list) or len(parents) > 2:
                raise ChainIOError("That isn't a PalScribe chains file.")
            stack.extend((p, depth + 1) for p in parents)


def check_plan(plan: BreedPlan, gd: GameData) -> None:
    """A plan from someone else: known codes only, sane sizes, steps that point into the tree."""

    def species(code: str) -> None:
        if not CODE_RE.match(code) or gd.find_species(code) is None:
            raise ChainIOError(f"Unknown pal in the import: {code[:40]!r}")

    def passive(code: str, strict: bool) -> None:
        if not CODE_RE.match(code) or (strict and gd.find_passive(code) is None):
            raise ChainIOError(f"Unknown passive in the import: {code[:40]!r}")

    if not plan.found or plan.tree is None:
        raise ChainIOError("The import has a chain without a breeding path.")
    species(plan.target)
    if len(plan.passives) > 4:
        raise ChainIOError("A chain in the import wants more than 4 passives.")
    for p in plan.passives:
        passive(p, True)
    if len(plan.stats) > 20 or not all(isinstance(v, (int, float)) for v in plan.stats.values()):
        raise ChainIOError("That isn't a PalScribe chains file.")
    if plan.reason and len(plan.reason) > 300:
        raise ChainIOError("That isn't a PalScribe chains file.")
    ids: set[int] = set()
    stack = [plan.tree]
    while stack:
        n = stack.pop()
        if len(ids) > MAX_NODES:
            raise ChainIOError("A chain in there is far too big to be real.")
        ids.add(n.id)
        species(n.species)
        if n.gender_partner:
            species(n.gender_partner)
        for p in n.passives:
            passive(p, True)
        if n.pal:
            species(n.pal.species)
            for p in n.pal.passives[:8]:
                passive(p, False)
            if len(n.pal.passives) > 8 or len(n.pal.instance_id) > 64:
                raise ChainIOError("That isn't a PalScribe chains file.")
            if (n.pal.nickname and len(n.pal.nickname) > 64) or (n.pal.owner_name and len(n.pal.owner_name) > 64):
                raise ChainIOError("That isn't a PalScribe chains file.")
        stack.extend(n.parents)
    if len(plan.steps) > 64:
        raise ChainIOError("A chain in the import has too many steps.")
    for s in plan.steps:
        species(s.child_species)
        if s.child_id not in ids or any(i not in ids for i in s.parent_ids):
            raise ChainIOError("A chain in the import doesn't hang together.")
        if not 0 < s.probability <= 1:
            raise ChainIOError("A chain in the import has impossible odds.")
    if not 0 <= plan.reversers <= 64 or not 0 <= plan.reversers_if_needed <= 64:
        raise ChainIOError("That isn't a PalScribe chains file.")
    if plan.surgery:
        if plan.surgery.pal_id not in ids:
            raise ChainIOError("A chain in the import doesn't hang together.")
        # Costs and implants come from our game data, not from the file.
        fixed = []
        for a in plan.surgery.add:
            passive(a.code, True)
            p = gd.find_passive(a.code)
            if p is None or p.surgery_cost is None:
                raise ChainIOError("A chain in the import uses surgery the table can't do.")
            fixed.append(a.model_copy(update={
                "gold": p.surgery_cost, "implant": p.surgery_item, "disposable": p.surgery_disposable,
            }))
        plan.surgery.add = fixed
        plan.surgery.gold = sum(a.gold for a in fixed)


def _check_codes(f: ChainFile, gd: GameData) -> None:
    for c in f.chains:
        check_plan(c.plan, gd)
        numbers = {s.number for s in c.plan.steps}
        c.done = sorted(n for n in set(c.done) if n in numbers)
        c.query = clean_query(c.query)


def parse(text: str, gd: GameData) -> ChainFile:
    """Read a pasted code or a file's JSON. Raises ChainIOError with a friendly message."""
    text = (text or "").strip().lstrip("\ufeff")
    if not text:
        raise ChainIOError("Paste a chain code, or open a chains file.")
    if len(text) > MAX_TEXT:
        raise ChainIOError("That's too big to be a chains file.")
    if text.startswith(CODE_PREFIX):
        raw = _inflate(text)
    elif text.startswith("{"):
        raw = text.encode("utf-8")
    else:
        raise ChainIOError("That isn't a chain code. Codes start with PSCHAIN1:")
    try:
        doc = json.loads(raw)
    except (ValueError, RecursionError):
        raise ChainIOError("That chains file is damaged (not valid JSON).") from None
    _check_shape(doc)
    if doc.get("format") != FORMAT:
        raise ChainIOError("That isn't a PalScribe chains file.")
    if doc.get("version") != VERSION:
        raise ChainIOError("That chains file comes from a newer PalScribe. Update the app to import it.")
    try:
        f = ChainFile.model_validate(doc)
    except (ValidationError, RecursionError):
        raise ChainIOError("That chains file is damaged or from an unknown version.") from None
    _check_codes(f, gd)
    return f


def file_name(world_name: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9 _-]+", "", world_name).strip()[:40] or "world"
    return f"PalScribe chains - {safe} - {datetime.now().strftime('%Y-%m-%d')}.json"
