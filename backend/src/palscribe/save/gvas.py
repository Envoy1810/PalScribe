"""Parse GVAS bytes into a plain dict, tolerant of Palworld format drift.

The upstream palworld-save-tools (0.24.0) predates Palworld 1.0. Its custom raw-data
decoders sometimes fail on newer saves. We wrap each one: when it fails, we rewind
and keep the property undecoded, so one unknown structure never blocks the rest.
"""

from __future__ import annotations

import contextlib
import io
import logging
import struct
from typing import Any, Callable

from palworld_save_tools.archive import UUID as PalUUID
from palworld_save_tools.archive import FArchiveReader
from palworld_save_tools.gvas import GvasFile
from palworld_save_tools.paltypes import PALWORLD_CUSTOM_PROPERTIES, PALWORLD_TYPE_HINTS

log = logging.getLogger(__name__)

_original_property = FArchiveReader.property


def _property(self: FArchiveReader, type_name: str, size: int, path: str, nested_caller_path: str = ""):
    """Add SetProperty (new in Palworld 1.0 saves), which upstream doesn't know.

    The value is kept as raw bytes. When it looks like a set of GUIDs, it is also decoded.
    """
    if type_name != "SetProperty" or path in self.custom_properties:
        if type_name not in _SKIPPABLE or path in self.custom_properties:
            return _original_property(self, type_name, size, path, nested_caller_path)
        start = self.data.tell()
        try:
            return _original_property(self, type_name, size, path, nested_caller_path)
        except Exception as e:  # noqa: BLE001
            return _skip_property(self, type_name, size, path, start, e)
    inner_type = self.fstring()
    _id = self.optional_guid()
    raw = self.read(size)
    value: dict[str, Any] = {"set_type": inner_type, "id": _id, "type": type_name, "raw_len": len(raw)}
    if len(raw) >= 8:
        removed, count = struct.unpack_from("<II", raw, 0)
        if removed == 0 and len(raw) == 8 + 16 * count:
            value["guids"] = [str(PalUUID(raw[8 + 16 * i : 24 + 16 * i])) for i in range(count)]
    return value


# Containers whose payload size is stored up front, so one that doesn't parse can be
# skipped whole. New Palworld versions add containers the library can't read yet
# (e.g. RaidBossAreaInstanceSaveDataMap, whose map keys are PalInstanceID structs);
# skipping them keeps the rest of the save readable.
_SKIPPABLE = {"MapProperty", "ArrayProperty", "StructProperty"}
_skipped_paths: set[str] = set()


def _skip_property(self: FArchiveReader, type_name: str, size: int, path: str, start: int, error: Exception) -> dict:
    self.data.seek(start)
    value: dict[str, Any] = {"type": type_name, "unparsed": True, "path": path}
    if type_name == "MapProperty":
        value["key_type"] = self.fstring()
        value["value_type"] = self.fstring()
        value["id"] = self.optional_guid()
    elif type_name == "ArrayProperty":
        value["array_type"] = self.fstring()
        value["id"] = self.optional_guid()
    else:  # StructProperty
        value["struct_type"] = self.fstring()
        value["struct_id"] = self.guid()
        value["id"] = self.optional_guid()
    value["raw_len"] = len(self.read(size))
    if path not in _skipped_paths:
        _skipped_paths.add(path)
        log.warning("skipped unreadable %s at %s (%s)", type_name, path, str(error)[:120])
    value["value"] = [] if type_name != "StructProperty" else {}
    return value


FArchiveReader.property = _property

CHARACTER_PATH = ".worldSaveData.CharacterSaveParameterMap.Value.RawData"
SKIP_DECODE_PREFIXES = (
    ".worldSaveData.FoliageGridSaveDataMap",
    ".worldSaveData.MapObjectSaveData",
    ".worldSaveData.WorkSaveData",
)


def _decode_character(reader: FArchiveReader, type_name: str, size: int, path: str) -> dict[str, Any]:
    """Character RawData: properties, 4 unknown bytes, group GUID, then any newer trailing bytes."""
    if type_name != "ArrayProperty":
        raise ValueError(f"Expected ArrayProperty, got {type_name}")
    value = reader.property(type_name, size, path, nested_caller_path=path)
    inner = reader.internal_copy(bytes(value["value"]["values"]), debug=False)
    value["value"] = {
        "object": inner.properties_until_end(),
        "unknown_bytes": inner.byte_list(4),
        "group_id": inner.guid(),
        "trailing_bytes": list(inner.read_to_end()),
    }
    return value


def _tolerant(name: str, decode: Callable) -> Callable:
    def wrapper(reader: FArchiveReader, type_name: str, size: int, path: str) -> Any:
        start = reader.data.tell()
        try:
            return decode(reader, type_name, size, path)
        except Exception as exc:  # noqa: BLE001 - deliberately tolerant
            log.debug("custom decoder for %s failed (%s); keeping raw", name, exc)
            reader.data.seek(start)
            return reader.property(type_name, size, path, nested_caller_path=path)

    return wrapper


def _custom_properties() -> dict[str, tuple[Callable, Callable]]:
    props: dict[str, tuple[Callable, Callable]] = {}
    for path, (decode, encode) in PALWORLD_CUSTOM_PROPERTIES.items():
        if path.startswith(SKIP_DECODE_PREFIXES):
            continue  # not needed by PalScribe; keep as raw bytes
        if path == CHARACTER_PATH:
            decode = _decode_character
        props[path] = (_tolerant(path, decode), encode)
    return props


CUSTOM_PROPERTIES = _custom_properties()


def parse_gvas(raw: bytes) -> dict[str, Any]:
    # Upstream prints a warning per unknown item/module; silence that noise.
    with contextlib.redirect_stdout(io.StringIO()):
        return GvasFile.read(raw, PALWORLD_TYPE_HINTS, CUSTOM_PROPERTIES, allow_nan=True).dump()


def parse_egg_trailer(trailer: bytes | list[int]) -> tuple[str | None, dict[str, Any] | None]:
    """Decode an egg's DynamicItemSaveData trailer.

    Layout: u32 0, FString CharacterID, then either "None" (species only, as for eggs
    found in the world) or a `SaveParameter` struct holding the hatchling's full
    PalIndividualCharacterSaveParameter (gender, IVs, passives, moves, rank), as for
    bred eggs. Returns (character_id, save_parameter or None).
    """
    data = bytes(trailer)
    try:
        reader = FArchiveReader(data, PALWORLD_TYPE_HINTS, CUSTOM_PROPERTIES)
        reader.u32()
        character_id = reader.fstring() or None
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                props = reader.properties_until_end()
        except Exception:  # noqa: BLE001 - species alone is still useful
            return character_id, None
        sp = props.get("SaveParameter")
        return character_id, (sp.get("value") if isinstance(sp, dict) else None)
    except Exception:  # noqa: BLE001
        log.debug("unreadable egg trailer (%d bytes)", len(data))
        return None, None
