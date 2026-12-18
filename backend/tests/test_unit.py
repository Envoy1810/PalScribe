import struct
import zlib

import pytest

from palscribe.model.extract import enum_suffix, pal_from_save_parameter, ticks_to_datetime, v, _uid_from_stem
from palscribe.save.sav import SaveFormatError, decompress_sav


def _plz(payload: bytes) -> bytes:
    body = zlib.compress(payload)
    return struct.pack("<II", len(payload), len(body)) + b"PlZ1" + body


def test_decompress_plz_roundtrip():
    assert decompress_sav(_plz(b"GVAS hello")) == b"GVAS hello"


def test_decompress_rejects_unknown_magic():
    with pytest.raises(SaveFormatError):
        decompress_sav(struct.pack("<II", 1, 1) + b"XXX1" + b"\x00")


def test_value_unwrapping():
    assert v({"type": "ByteProperty", "value": {"type": "None", "value": 68}}) == 68
    assert v({"type": "EnumProperty", "value": {"type": "E", "value": "EPalGenderType::Male"}}) == "EPalGenderType::Male"
    assert v({"type": "ArrayProperty", "value": {"values": ["a", "b"]}}) == ["a", "b"]
    assert v({"struct_type": "FixedPoint64", "value": {"Value": {"value": 2361000}}}) == 2361
    assert v(None, 5) == 5
    assert enum_suffix("EPalWazaID::IceWall") == "IceWall"


def test_ticks_and_uid():
    assert ticks_to_datetime(639320086604420000).year == 2026
    assert ticks_to_datetime(0) is None
    assert _uid_from_stem("89CBEAD2000000000000000000000000") == "89cbead2-0000-0000-0000-000000000000"


def _prop(t, value):
    return {"type": t, "value": value}


def test_pal_defaults_and_alpha():
    sp = {
        "CharacterID": _prop("NameProperty", "BOSS_IceHorse"),
        "Gender": _prop("EnumProperty", {"type": "E", "value": "EPalGenderType::Female"}),
        "Talent_HP": _prop("ByteProperty", {"type": "None", "value": 90}),
        "PassiveSkillList": _prop("ArrayProperty", {"values": ["Legend"]}),
        "Rank": _prop("ByteProperty", {"type": "None", "value": 5}),
    }
    pal = pal_from_save_parameter(sp, "id-1", "level", {}, {})
    assert pal.species == "IceHorse" and pal.is_alpha
    assert pal.gender == "female"
    assert pal.level == 1  # omitted -> default
    assert pal.ivs.hp == 90 and pal.ivs.attack == 0
    assert pal.condenser_stars == 4
    assert pal.passives == ["Legend"]
    assert pal.location.kind == "other"


def test_empty_slot_and_players_are_skipped():
    assert pal_from_save_parameter({"CharacterID": _prop("NameProperty", "None")}, "x", "dps", {}, {}) is None
    assert pal_from_save_parameter(
        {"CharacterID": _prop("NameProperty", "X"), "IsPlayer": _prop("BoolProperty", True)}, "x", "level", {}, {}
    ) is None
