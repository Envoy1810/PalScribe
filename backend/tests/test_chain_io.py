import base64
import json
import zlib

import pytest
from fastapi.testclient import TestClient

from palscribe import chain_io
from palscribe.api.app import app
from palscribe.breeding.plan import to_plan
from palscribe.breeding.solver import solve
from palscribe.gamedata import gamedata
from palscribe.model.models import IVs, Location, Pal

client = TestClient(app)


@pytest.fixture(scope="module")
def plan():
    gd = gamedata()
    pals = [
        Pal(instance_id="pal-a", character_id="MonochromeQueen", species="MonochromeQueen", gender="male",
            passives=["CraftSpeed_up2"], location=Location(kind="palbox", container_id="secret-box"),
            owner_uid="00000000-0000-0000-0000-000000000001", owner_name="Envoy", ivs=IVs(hp=90), nickname="Queenie"),
        Pal(instance_id="pal-b", character_id="MonochromeQueen", species="MonochromeQueen", gender="female",
            passives=["Rare"], location=Location(kind="palbox"), owner_name="Tataii"),
    ]
    r = solve(pals, "MonochromeQueen", ["CraftSpeed_up2", "Rare"], gd)
    return to_plan(r, "MonochromeQueen", ["CraftSpeed_up2", "Rare"], gd)


def export(plan, **kw):
    body = {
        "world": {"id": "W1", "name": "Lost Coast"},
        "chains": [{"plan": plan.model_dump(mode="json"), "query": "target=MonochromeQueen&p=Rare&evil=1", "saved_at": "2026-12-24T10:00:00Z", "done": [1, 99]}],
        **kw,
    }
    r = client.post("/api/chains/export", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_round_trip_code_and_json(plan):
    out = export(plan)
    assert out["code"].startswith("PSCHAIN1:") and len(out["code"]) < 3000
    for text in (out["code"], out["json_text"]):
        r = client.post("/api/chains/import", json={"text": text})
        assert r.status_code == 200, r.text
        f = r.json()
        assert f["world"] == {"id": "W1", "name": "Lost Coast"}
        c = f["chains"][0]
        assert c["plan"]["target"] == "MonochromeQueen" and len(c["plan"]["steps"]) == 1
        assert c["done"] == [1]  # step 99 doesn't exist
        assert "evil" not in c["query"] and "target=MonochromeQueen" in c["query"]


def test_export_drops_private_details(plan):
    text = export(plan)["json_text"]
    for secret in ("00000000-0000-0000-0000-000000000001", "secret-box", "owner_uid", "ivs"):
        assert secret not in text
    assert "Envoy" in text and "Queenie" in text  # what the step cards show stays


def test_save_to_file(plan, tmp_path, monkeypatch):
    target = tmp_path / "chains"
    monkeypatch.setattr("palscribe.api.app.pick_save_file", lambda name: str(target))
    out = export(plan, to_file=True)
    assert out["file"].endswith("chains.json")
    assert (tmp_path / "chains.json").read_text(encoding="utf-8") == out["json_text"]
    monkeypatch.setattr("palscribe.api.app.pick_save_file", lambda name: None)
    assert export(plan, to_file=True)["cancelled"] is True


def _code(doc) -> str:
    raw = json.dumps(doc).encode()
    return chain_io.CODE_PREFIX + base64.urlsafe_b64encode(zlib.compress(raw)).decode().rstrip("=")


def _bad(text) -> str:
    r = client.post("/api/chains/import", json={"text": text})
    assert r.status_code == 400, r.text
    return r.json()["detail"]


def test_import_rejects_junk():
    assert "isn't a chain code" in _bad("hello")
    assert "damaged" in _bad("PSCHAIN1:!!!!")
    assert "damaged" in _bad("PSCHAIN1:" + base64.urlsafe_b64encode(b"not zlib").decode())
    assert "damaged" in _bad("{not json")
    assert "isn't a PalScribe" in _bad(json.dumps({"format": "other", "version": 1, "chains": []}))
    assert "newer PalScribe" in _bad(json.dumps({"format": "palscribe-chains", "version": 9, "chains": []}))


def test_import_rejects_zip_bomb():
    bomb = chain_io.CODE_PREFIX + base64.urlsafe_b64encode(zlib.compress(b"{" + b" " * (20 * 1024 * 1024))).decode()
    assert "too big" in _bad(bomb)


def test_import_rejects_deep_nesting():
    node = {"id": 1, "kind": "owned", "species": "SheepBall", "gender": None, "passives": [], "junk": 0, "total_eggs": 0, "parents": []}
    deep = node
    for i in range(200):
        deep = {**node, "id": i + 2, "parents": [deep]}
    doc = {"format": "palscribe-chains", "version": 1, "chains": [{"plan": {"found": True, "target": "SheepBall", "passives": [], "tree": deep}}]}
    assert "too big" in _bad(_code(doc))
    assert "isn't a chain code" in _bad("[" * 100000 + "]" * 100000)  # refused before parsing
    assert "damaged" in _bad("{" + '"a":' * 1 + "[" * 50000 + "]" * 50000 + "}")


def test_import_rejects_unknown_codes_and_broken_steps(plan):
    doc = json.loads(export(plan)["json_text"])
    bad_species = json.loads(json.dumps(doc))
    bad_species["chains"][0]["plan"]["tree"]["species"] = "<script>"
    assert "Unknown pal" in _bad(json.dumps(bad_species))
    bad_step = json.loads(json.dumps(doc))
    bad_step["chains"][0]["plan"]["steps"][0]["parent_ids"] = [999, 998]
    assert "hang together" in _bad(json.dumps(bad_step))
    bad_odds = json.loads(json.dumps(doc))
    bad_odds["chains"][0]["plan"]["steps"][0]["probability"] = 0
    assert "impossible odds" in _bad(json.dumps(bad_odds))
    too_many = json.loads(json.dumps(doc))
    too_many["chains"] = too_many["chains"] * 51
    assert "Too many" in _bad(json.dumps(too_many))


def test_export_needs_a_chain():
    r = client.post("/api/chains/export", json={"world": {"id": "W", "name": "x"}, "chains": []})
    assert r.status_code == 400


def test_import_refuses_cross_site():
    r = client.post("/api/chains/import", json={"text": "x"}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403


def test_file_name_is_safe():
    n = chain_io.file_name('..\\..\\Win<dows>/"x"')
    assert n.startswith("PalScribe chains - ") and "\\" not in n and "/" not in n and "<" not in n
