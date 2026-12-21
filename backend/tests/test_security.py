"""Regression tests for the security audit: the local API must refuse other sites,
and anything that arrives in a share code or from a relay is treated as hostile."""

import io
import json
import os
import zipfile

import pytest
from fastapi.testclient import TestClient

from palscribe import sharing
from palscribe.api.app import _clean_wiki_html, app
from palscribe.sharing import ShareCode, ShareError

client = TestClient(app)
ROOM = "roomroomroomroom"


def test_foreign_host_is_refused():
    """DNS rebinding: a page on evil.example resolved to 127.0.0.1 sends its own Host."""
    assert client.get("/api/sharing", headers={"Host": "evil.example:8000"}).status_code == 403
    assert client.get("/api/worlds", headers={"Host": "127.0.0.1:8000"}).status_code == 200


@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": "https://evil.example"},
        {"Origin": "null"},
        {"Sec-Fetch-Site": "cross-site"},
    ],
)
def test_cross_site_writes_are_refused(headers):
    r = client.post("/api/settings/save-folder/pick", headers={"Host": "127.0.0.1:8000", **headers})
    assert r.status_code == 403
    r = client.post("/api/sharing/subscriptions", json={"code": "x"}, headers={"Host": "127.0.0.1:8000", **headers})
    assert r.status_code == 403


def test_same_origin_writes_still_work():
    r = client.put(
        "/api/store/passive_sets", json=[], headers={"Host": "127.0.0.1:8000", "Origin": "http://127.0.0.1:8000"}
    )
    assert r.status_code == 200


def test_security_headers():
    h = client.get("/api/worlds").headers
    assert "script-src 'self'" in h["content-security-policy"]
    assert h["x-frame-options"] == "DENY"
    assert h["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize(
    "html",
    [
        "<img/src=x/onerror=alert(1)>",
        '<a href="jav&#x61;script:alert(1)">x</a>',
        '<a href="  javascript:alert(1)">x</a>',
        '<a href="data:text/html,<script>alert(1)</script>">x</a>',
        "<svg><animate onbegin=alert(1) attributeName=x>",
        "<script>alert(1)</script>",
    ],
)
def test_wiki_html_is_defanged(html):
    out = _clean_wiki_html(html).lower()
    for bad in ("onerror", "onbegin", "javascript:", "&#x61;script", "data:text", "<script"):
        assert bad not in out


@pytest.mark.parametrize(
    "url", ["http://relay.example.com", "https://127.0.0.1", "https://192.168.1.1", "https://localhost", "https://router.lan", "https://user:pw@x.workers.dev"]
)
def test_share_codes_must_point_at_public_https(url):
    code = ShareCode(url, "r" * 24, os.urandom(32)).encode()
    with pytest.raises(ShareError):
        ShareCode.decode(code)


def test_unsubscribe_never_deletes_outside_shared(tmp_path, monkeypatch):
    monkeypatch.setenv("PALSCRIBE_DATA_DIR", str(tmp_path))
    from palscribe.store import Store

    keep = tmp_path / "store"
    keep.mkdir()
    s = sharing.Sharing(Store(tmp_path))
    for room in ("..", "../..", "", "room/../../x"):
        s.unsubscribe(room)
    assert keep.exists() and tmp_path.exists()


def _zip(entries: dict, method=zipfile.ZIP_STORED) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", method) as z:
        for name, data in entries.items():
            z.writestr(name, data)
    return buf.getvalue()


@pytest.mark.parametrize(
    "entries,method",
    [
        ({"manifest.json": json.dumps({"world_id": "A", "files": {"Level.sav": 1}}), "Level.sav": b"\0" * 10**6}, zipfile.ZIP_DEFLATED),
        ({"manifest.json": json.dumps({"world_id": "A", "files": {"../../evil.sav": 1}}), "../../evil.sav": b"x"}, zipfile.ZIP_STORED),
        ({"manifest.json": json.dumps({"world_id": "A", "files": {"run.bat": 1}}), "run.bat": b"x"}, zipfile.ZIP_STORED),
        ({"manifest.json": json.dumps({"world_id": "../A", "files": {"Level.sav": 1}}), "Level.sav": b"x"}, zipfile.ZIP_STORED),
        ({"manifest.json": json.dumps({"world_id": "A", "files": {"Level.sav": "soon"}}), "Level.sav": b"x"}, zipfile.ZIP_STORED),
        ({"manifest.json": "not json"}, zipfile.ZIP_STORED),
    ],
)
def test_hostile_shares_are_rejected_cleanly(tmp_path, monkeypatch, entries, method):
    monkeypatch.setenv("PALSCRIBE_DATA_DIR", str(tmp_path))
    with pytest.raises(ShareError):
        sharing.unpack(_zip(entries, method), ROOM)
    assert not list(tmp_path.rglob("*.sav")) and not list(tmp_path.rglob("*.bat"))


def test_wrong_key_or_room_cannot_decrypt():
    key = os.urandom(32)
    blob = sharing.encrypt(b"world", key, ROOM)
    assert sharing.decrypt(blob, key, ROOM) == b"world"
    for k, r in ((os.urandom(32), ROOM), (key, "otherroomotherroom")):
        with pytest.raises(ShareError):
            sharing.decrypt(blob, k, r)
    tampered = blob[:-1] + bytes([blob[-1] ^ 1])
    with pytest.raises(ShareError):
        sharing.decrypt(tampered, key, ROOM)


def test_oversized_save_header_is_refused():
    from palscribe.save.sav import SaveFormatError, decompress_sav

    header = (4 * 1024**3 - 1).to_bytes(4, "little") + (10).to_bytes(4, "little") + b"PlM1"
    with pytest.raises(SaveFormatError):
        decompress_sav(header + b"\0" * 10)
