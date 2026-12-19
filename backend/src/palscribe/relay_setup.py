"""One-click relay setup: deploy the PalScribe relay Worker with a Cloudflare API token.

The host creates an API token in the Cloudflare dashboard (template "Edit Cloudflare
Workers", or the prefilled link in the UI) and pastes it into PalScribe. This module
then does what `relay/README.md` does with wrangler:

1. find the account the token can use,
2. create (or reuse) a KV namespace,
3. upload `relay/worker.js` with the KV binding and a fresh random UPLOAD_KEY,
4. make sure the account has a workers.dev subdomain and enable the Worker on it.

The token is used only for these calls and is never stored.
"""

from __future__ import annotations

import json
import secrets
import string
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from palscribe.sharing import _TLS, USER_AGENT, ShareError

API = "https://api.cloudflare.com/client/v4"
SCRIPT = "palscribe-relay"
NAMESPACE_TITLE = "palscribe-relay"
COMPATIBILITY_DATE = "2026-12-01"
WORKER_JS = Path(__file__).parent / "relay" / "worker.js"

# Opens the dashboard's "Create API token" page with exactly these permissions filled in.
_PERMISSIONS = [
    {"key": "workers_scripts", "type": "edit"},
    {"key": "workers_kv_storage", "type": "edit"},
    {"key": "account_settings", "type": "read"},
]
TOKEN_URL = (
    "https://dash.cloudflare.com/profile/api-tokens?permissionGroupKeys="
    + urllib.request.quote(json.dumps(_PERMISSIONS, separators=(",", ":")))
    + "&accountId=%2A&zoneId=all&name=PalScribe%20relay"  # format: developers.cloudflare.com/fundamentals/api/how-to/account-owned-token-template/
)


class _CF:
    def __init__(self, token: str):
        self.token = token.strip()

    def call(self, method: str, path: str, body: Any = None, *, raw: bytes | None = None, content_type: str | None = None) -> Any:
        headers = {"Authorization": f"Bearer {self.token}", "User-Agent": USER_AGENT}
        data = raw
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        elif content_type:
            headers["Content-Type"] = content_type
        req = urllib.request.Request(API + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=60, context=_TLS) as r:
                payload = json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                payload = json.loads(e.read() or b"{}")
            except ValueError:
                payload = {"success": False, "errors": [{"code": e.code, "message": e.reason}]}
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise ShareError(f"Couldn't reach Cloudflare ({getattr(e, 'reason', e)})") from None
        if not payload.get("success", False):
            errors = payload.get("errors") or [{}]
            raise _CFError(errors[0].get("code"), errors[0].get("message") or "unknown error", path)
        return payload.get("result")


class _CFError(ShareError):
    def __init__(self, code: Any, message: str, path: str):
        super().__init__(message)
        self.code = code
        self.path = path


def _friendly(e: _CFError, step: str) -> ShareError:
    if e.code in (9109, 10000, 9106, 6003, 1000) or "auth" in str(e).lower() or "permission" in str(e).lower():
        return ShareError(
            f"Cloudflare refused the token while {step}. Make sure it has Workers Scripts: Edit, "
            "Workers KV Storage: Edit and Account Settings: Read."
        )
    return ShareError(f"Cloudflare error while {step}: {e}")


def deploy_relay(token: str, script: str = SCRIPT, namespace_title: str = NAMESPACE_TITLE) -> dict[str, str]:
    """Deploy (or redeploy) the relay. Returns {"url", "upload_key", "account"}."""
    if not token.strip():
        raise ShareError("Paste the API token first")
    cf = _CF(token)

    try:
        accounts = cf.call("GET", "/accounts?per_page=50") or []
    except _CFError as e:
        raise _friendly(e, "looking up your account") from None
    if not accounts:
        raise ShareError("That token can't see any Cloudflare account. Create it with access to your account.")
    account = accounts[0]["id"]
    base = f"/accounts/{account}"

    try:
        namespaces = cf.call("GET", f"{base}/storage/kv/namespaces?per_page=100") or []
        ns = next((n["id"] for n in namespaces if n.get("title") == namespace_title), None)
        if ns is None:
            ns = cf.call("POST", f"{base}/storage/kv/namespaces", {"title": namespace_title})["id"]
    except _CFError as e:
        raise _friendly(e, "creating the storage") from None

    upload_key = secrets.token_urlsafe(32)
    metadata = {
        "main_module": "worker.js",
        "compatibility_date": COMPATIBILITY_DATE,
        "bindings": [
            {"type": "kv_namespace", "name": "SAVES", "namespace_id": ns},
            {"type": "secret_text", "name": "UPLOAD_KEY", "text": upload_key},
        ],
    }
    boundary = "palscribe" + secrets.token_hex(12)
    parts = [
        (b'Content-Disposition: form-data; name="metadata"\r\nContent-Type: application/json', json.dumps(metadata).encode()),
        (
            b'Content-Disposition: form-data; name="worker.js"; filename="worker.js"\r\n'
            b"Content-Type: application/javascript+module",
            WORKER_JS.read_bytes(),
        ),
    ]
    body = b"".join(b"--" + boundary.encode() + b"\r\n" + h + b"\r\n\r\n" + c + b"\r\n" for h, c in parts)
    body += b"--" + boundary.encode() + b"--\r\n"
    try:
        cf.call("PUT", f"{base}/workers/scripts/{script}", raw=body, content_type=f"multipart/form-data; boundary={boundary}")
    except _CFError as e:
        raise _friendly(e, "uploading the relay") from None

    try:
        try:
            sub = cf.call("GET", f"{base}/workers/subdomain")["subdomain"]
        except _CFError:
            sub = None
        if not sub:
            # New accounts have no workers.dev name yet; pick a random one nobody else has.
            for _ in range(5):
                name = "palscribe-" + "".join(secrets.choice(string.ascii_lowercase + string.digits) for _ in range(6))
                try:
                    sub = cf.call("PUT", f"{base}/workers/subdomain", {"subdomain": name})["subdomain"]
                    break
                except _CFError:
                    continue
            if not sub:
                raise ShareError("Couldn't register a workers.dev address for your account. Try again in a minute.")
        cf.call("POST", f"{base}/workers/scripts/{script}/subdomain", {"enabled": True, "previews_enabled": False})
    except _CFError as e:
        raise _friendly(e, "turning on the relay's address") from None

    return {"url": f"https://{script}.{sub}.workers.dev", "upload_key": upload_key, "account": account}


def delete_relay(token: str, script: str, namespace_title: str) -> None:
    """Remove a relay deployed by deploy_relay (used by tests against a real account)."""
    cf = _CF(token)
    account = cf.call("GET", "/accounts?per_page=50")[0]["id"]
    base = f"/accounts/{account}"
    cf.call("DELETE", f"{base}/workers/scripts/{script}?force=true")
    for n in cf.call("GET", f"{base}/storage/kv/namespaces?per_page=100") or []:
        if n.get("title") == namespace_title:
            cf.call("DELETE", f"{base}/storage/kv/namespaces/{n['id']}")
