// PalScribe relay: a private mailbox for encrypted Palworld saves.
//
// The host's PalScribe uploads an encrypted world (PUT, needs UPLOAD_KEY);
// friends' PalScribe polls the small meta record and downloads the blob when
// it changes. The relay never sees the decryption key, which lives only in the
// share code, so it stores nothing readable.
//
// Team chains (version 2): everyone with the share code can keep shared breeding
// chains here. Each player's PalScribe writes only its own encrypted record
// (team:<room>:<member>); the host registers a hash of the team key, which every
// player derives from the share code, so the relay can check writes without being
// able to read them.
//
// Bindings: SAVES (KV namespace), UPLOAD_KEY (secret).

const MAX_BYTES = 24 * 1024 * 1024; // KV values are capped at 25 MiB
const MAX_RECORD = 256 * 1024; // one player's team record
const MAX_MEMBERS = 16;
const ROOM = /^\/v1\/rooms\/([A-Za-z0-9_-]{16,64})(\/meta)?$/;
const TEAM = /^\/v1\/rooms\/([A-Za-z0-9_-]{16,64})\/team(?:\/(meta|lock|[A-Za-z0-9_-]{8,32}))?$/;

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    if (url.pathname === "/" || url.pathname === "/v1") {
      return json({ service: "palscribe-relay", version: 2, features: ["team"] });
    }
    if (url.pathname === "/v1/auth") {
      return (await authorized(req, env)) ? json({ ok: true }) : json({ error: "bad upload key" }, 401);
    }
    const t = url.pathname.match(TEAM);
    if (t) return team(req, env, t[1], t[2]);
    const m = url.pathname.match(ROOM);
    if (!m) return json({ error: "not found" }, 404);
    const [, room, isMeta] = m;

    if (req.method === "GET" && isMeta) {
      const meta = await env.SAVES.get(`meta:${room}`);
      return meta ? new Response(meta, { headers: { "content-type": "application/json", "cache-control": "no-store" } }) : json({ error: "not found" }, 404);
    }
    if (req.method === "GET") {
      const { value, metadata } = await env.SAVES.getWithMetadata(`blob:${room}`, { type: "stream" });
      if (!value) return json({ error: "not found" }, 404);
      return new Response(value, {
        headers: {
          "content-type": "application/octet-stream",
          "cache-control": "no-store",
          "x-version": String(metadata?.version ?? 0),
        },
      });
    }
    if (req.method === "PUT" && !isMeta) {
      if (!(await authorized(req, env))) return json({ error: "bad upload key" }, 401);
      const declared = Number(req.headers.get("content-length") || 0);
      if (declared > MAX_BYTES) return json({ error: "too large" }, 413);
      const body = await req.arrayBuffer();
      if (body.byteLength > MAX_BYTES) return json({ error: "too large" }, 413);
      const version = Date.now();
      // Blob first, then meta: a reader that sees the new meta but an old blob
      // compares x-version and simply tries again later.
      await env.SAVES.put(`blob:${room}`, body, { metadata: { version } });
      await env.SAVES.put(`meta:${room}`, JSON.stringify({ version, size: body.byteLength }));
      return json({ version, size: body.byteLength });
    }
    if (req.method === "DELETE" && !isMeta) {
      if (!(await authorized(req, env))) return json({ error: "bad upload key" }, 401);
      await env.SAVES.delete(`meta:${room}`);
      await env.SAVES.delete(`blob:${room}`);
      // Stopping sharing also ends the team: its records and its lock.
      for (const member of await members(env, room)) await env.SAVES.delete(`team:${room}:${member}`);
      for (const k of ["teamidx", "teamver", "teamlock"]) await env.SAVES.delete(`${k}:${room}`);
      return json({ ok: true });
    }
    return json({ error: "method not allowed" }, 405);
  },
};

// GET  .../team/meta      {version}: changes whenever any record does (cheap to poll)
// GET  .../team           {version, members: [{id, version, data (base64)}]}
// PUT  .../team/lock      host only (upload key): {"hash": sha256 hex of the team key}
// PUT  .../team/<member>  team key: replace that player's encrypted record
async function team(req, env, room, part) {
  if (req.method === "GET" && part === "meta") {
    const v = await env.SAVES.get(`teamver:${room}`);
    return json({ version: v ? Number(v) : 0 });
  }
  if (req.method === "GET" && !part) {
    const list = [];
    for (const member of await members(env, room)) {
      const { value, metadata } = await env.SAVES.getWithMetadata(`team:${room}:${member}`, { type: "arrayBuffer" });
      if (value) list.push({ id: member, version: metadata?.version ?? 0, data: b64(value) });
    }
    const v = await env.SAVES.get(`teamver:${room}`);
    return json({ version: v ? Number(v) : 0, members: list });
  }
  if (req.method === "PUT" && part === "lock") {
    if (!(await authorized(req, env))) return json({ error: "bad upload key" }, 401);
    let hash = "";
    try {
      hash = String((await req.json()).hash || "");
    } catch {
      /* not JSON */
    }
    if (!/^[0-9a-f]{64}$/.test(hash)) return json({ error: "bad hash" }, 400);
    await env.SAVES.put(`teamlock:${room}`, hash);
    return json({ ok: true });
  }
  if (req.method === "PUT" && part && part !== "meta" && part !== "lock") {
    const lock = await env.SAVES.get(`teamlock:${room}`);
    if (!lock) return json({ error: "team not set up" }, 403);
    const given = (req.headers.get("authorization") || "").replace(/^Bearer\s+/i, "");
    if (!given || !(await sameText(await sha256hex(given), lock))) return json({ error: "bad team key" }, 401);
    const declared = Number(req.headers.get("content-length") || 0);
    if (declared > MAX_RECORD) return json({ error: "too large" }, 413);
    const body = await req.arrayBuffer();
    if (body.byteLength > MAX_RECORD || body.byteLength === 0) return json({ error: "too large" }, 413);
    const list = await members(env, room);
    if (!list.includes(part)) {
      if (list.length >= MAX_MEMBERS) return json({ error: "team is full" }, 409);
      list.push(part);
      await env.SAVES.put(`teamidx:${room}`, JSON.stringify(list));
    }
    const version = Date.now();
    await env.SAVES.put(`team:${room}:${part}`, body, { metadata: { version } });
    await env.SAVES.put(`teamver:${room}`, String(version));
    return json({ version });
  }
  return json({ error: "method not allowed" }, 405);
}

async function members(env, room) {
  try {
    const list = JSON.parse((await env.SAVES.get(`teamidx:${room}`)) || "[]");
    return Array.isArray(list) ? list.filter((m) => typeof m === "string" && /^[A-Za-z0-9_-]{8,32}$/.test(m)).slice(0, MAX_MEMBERS) : [];
  } catch {
    return [];
  }
}

async function sha256hex(text) {
  const d = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(d)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

async function sameText(a, b) {
  const enc = new TextEncoder();
  const x = enc.encode(a);
  const y = enc.encode(b);
  return x.length === y.length && crypto.subtle.timingSafeEqual(x, y);
}

function b64(buf) {
  let s = "";
  const bytes = new Uint8Array(buf);
  for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(s);
}

async function authorized(req, env) {
  const given = (req.headers.get("authorization") || "").replace(/^Bearer\s+/i, "");
  const expected = env.UPLOAD_KEY || "";
  if (!expected || given.length !== expected.length) return false;
  const enc = new TextEncoder();
  return crypto.subtle.timingSafeEqual(enc.encode(given), enc.encode(expected));
}

function json(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", "cache-control": "no-store" },
  });
}
