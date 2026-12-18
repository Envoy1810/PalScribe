import struct
from datetime import datetime, timezone

from palscribe.history import History
from palscribe.model.models import Location, Pal, Player, World
from palscribe.save.gvas import parse_egg_trailer


def fstring(s: str) -> bytes:
    b = s.encode() + b"\0"
    return struct.pack("<i", len(b)) + b


def test_species_only_egg_trailer():
    trailer = struct.pack("<I", 0) + fstring("Deer") + fstring("None") + b"\0" * 28
    assert parse_egg_trailer(trailer) == ("Deer", None)


def test_unreadable_egg_trailer_is_soft():
    assert parse_egg_trailer(b"\x01") == (None, None)


def world(saved: float, pals: list[tuple[str, str, int]], level: int) -> World:
    return World(
        id="w1", steam_id="s", last_saved=datetime.fromtimestamp(saved, tz=timezone.utc), in_game_day=1,
        players=[Player(uid="u1", name="Me", level=level)],
        pals=[
            Pal(instance_id=i, character_id=sp, species=sp, level=lv, owner_uid="u1", location=Location(kind="palbox"))
            for i, sp, lv in pals
        ],
    )


def test_history_records_once_per_save_and_diffs(tmp_path):
    h = History(tmp_path)
    h.record(world(100, [("a", "Lamball", 1), ("b", "Cattiva", 5)], 10))
    h.record(world(100, [("a", "Lamball", 1)], 10))  # same save version: ignored
    assert h.changes("w1") is None
    h.record(world(200, [("a", "Lamball", 3), ("c", "Foxparks", 2)], 11))
    snaps = h.snapshots("w1")
    assert [s.pal_count for s in snaps] == [2, 2]
    assert snaps[-1].players[0].level == 11
    ch = h.changes("w1")
    assert [p.instance_id for p in ch.new_pals] == ["c"]
    assert [p.instance_id for p in ch.gone_pals] == ["b"]
    assert [(p.instance_id, p.previous_level, p.level) for p in ch.leveled_pals] == [("a", 1, 3)]


def test_store_roundtrip_and_whitelist(tmp_path):
    import pytest

    from palscribe.store import Store

    s = Store(tmp_path)
    assert s.get("chains") is None
    s.put("chains", [{"id": "a", "plan": {"steps": []}}])
    assert s.get("chains") == [{"id": "a", "plan": {"steps": []}}]
    with pytest.raises(KeyError):
        s.put("../evil", 1)


def test_find_worlds_accepts_any_level_of_folder(tmp_path):
    from palscribe.save.locate import find_worlds

    world = tmp_path / "SaveGames" / "7656" / "ABCD"
    world.mkdir(parents=True)
    (world / "Level.sav").write_bytes(b"")
    for root in (tmp_path / "SaveGames", tmp_path / "SaveGames" / "7656", world):
        found = find_worlds(root)
        assert [(w.steam_id, w.world_id) for w in found] == [("7656", "ABCD")]
    assert find_worlds(tmp_path / "missing") == []


def test_save_folder_setting(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from palscribe.api import app as api
    from palscribe.store import Store

    monkeypatch.delenv("PALSCRIBE_SAVE_ROOT", raising=False)
    monkeypatch.setattr(api, "_store", Store(tmp_path))
    monkeypatch.setattr("palscribe.store.data_dir", lambda: tmp_path)
    world = tmp_path / "saves" / "1" / "W"
    world.mkdir(parents=True)
    (world / "Level.sav").write_bytes(b"")
    c = TestClient(api.app)
    assert c.put("/api/settings/save-folder", json={"path": str(tmp_path / "nope")}).status_code == 400
    assert c.put("/api/settings/save-folder", json={"path": str(tmp_path)}).status_code == 400  # 3 levels up: too far
    r = c.put("/api/settings/save-folder", json={"path": str(tmp_path / "saves")}).json()
    assert r["custom"] and r["worlds"] == 1 and r["save_root"].endswith("saves")
    assert not c.put("/api/settings/save-folder", json={"path": None}).json()["custom"]


def test_wiki_html_is_cleaned():
    from palscribe.api.app import _clean_wiki_html

    html = '<p onclick="x()">Hi<script>alert(1)</script></p><img src="/images/a.png" srcset="/images/a.png 1.5x, /images/b.png 2x"><a href="javascript:evil()">x</a><iframe src="https://e"></iframe>'
    out = _clean_wiki_html(html)
    assert "script" not in out and "onclick" not in out and "iframe" not in out and "javascript:" not in out
    assert 'src="https://palworld.wiki.gg/images/a.png"' in out and "https://palworld.wiki.gg/images/b.png" in out
