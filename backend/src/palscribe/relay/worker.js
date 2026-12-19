// PalScribe relay: a private mailbox for encrypted Palworld saves.
//
// The host's PalScribe uploads an encrypted world (PUT, needs UPLOAD_KEY);
// friends' PalScribe polls the small meta record and downloads the blob when
// it changes. The relay never sees the decryption key, which lives only in the
// share code, so it stores nothing readable.
//
// Bindings: SAVES (KV namespace), UPLOAD_KEY (secret).

const MAX_BYTES = 24 * 1024 * 1024; // KV values are capped at 25 MiB
const ROOM = /^\/v1\/rooms\/([A-Za-z0-9_-]{16,64})(\/meta)?$/;

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    if (url.pathname === "/" || url.pathname === "/v1") {
      return json({ service: "palscribe-relay", version: 1 });
    }
    if (url.pathname === "/v1/auth") {
      return (await authorized(req, env)) ? json({ ok: true }) : json({ error: "bad upload key" }, 401);
    }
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
      return json({ ok: true });
    }
    return json({ error: "method not allowed" }, 405);
  },
};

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
