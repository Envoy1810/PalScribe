// Runs the relay Worker against an in-memory KV: `node --test relay/test`.
import { test } from "node:test";
import assert from "node:assert/strict";
import { createHash, timingSafeEqual } from "node:crypto";
import worker from "../../backend/src/palscribe/relay/worker.js";

// Cloudflare's crypto.subtle has timingSafeEqual; Node's doesn't.
if (!crypto.subtle.timingSafeEqual) crypto.subtle.timingSafeEqual = (a, b) => timingSafeEqual(a, b);

function fakeKV() {
  const m = new Map();
  return {
    m,
    async get(k) {
      const e = m.get(k);
      return e ? (typeof e.v === "string" ? e.v : new TextDecoder().decode(e.v)) : null;
    },
    async getWithMetadata(k, opts) {
      const e = m.get(k);
      if (!e) return { value: null, metadata: null };
      const value = opts?.type === "stream" ? new Blob([e.v]).stream() : e.v instanceof ArrayBuffer ? e.v : new TextEncoder().encode(e.v).buffer;
      return { value, metadata: e.meta ?? null };
    },
    async put(k, v, opts) {
      m.set(k, { v, meta: opts?.metadata });
    },
    async delete(k) {
      m.delete(k);
    },
  };
}

const ROOM = "room_ABCDEFGHIJKLMNOP";
const TEAM_KEY = "team-key-derived-from-the-share-code";
const hash = createHash("sha256").update(TEAM_KEY).digest("hex");

function setup() {
  const env = { SAVES: fakeKV(), UPLOAD_KEY: "upload-secret" };
  const call = (method, path, { body, key, json } = {}) =>
    worker.fetch(
      new Request(`https://relay.example${path}`, {
        method,
        headers: { ...(key ? { authorization: `Bearer ${key}` } : {}), ...(json ? { "content-type": "application/json" } : {}) },
        body: json ? JSON.stringify(json) : body,
      }),
      env,
    );
  return { env, call };
}

test("reports team support", async () => {
  const { call } = setup();
  const r = await (await call("GET", "/v1")).json();
  assert.equal(r.version, 2);
  assert.deepEqual(r.features, ["team"]);
});

test("only the host can set the team lock", async () => {
  const { call } = setup();
  assert.equal((await call("PUT", `/v1/rooms/${ROOM}/team/lock`, { json: { hash } })).status, 401);
  assert.equal((await call("PUT", `/v1/rooms/${ROOM}/team/lock`, { json: { hash: "nope" }, key: "upload-secret" })).status, 400);
  assert.equal((await call("PUT", `/v1/rooms/${ROOM}/team/lock`, { json: { hash }, key: "upload-secret" })).status, 200);
});

test("writes need the team key; reads return every member", async () => {
  const { call } = setup();
  assert.equal((await call("PUT", `/v1/rooms/${ROOM}/team/memberAAAA`, { body: "x", key: TEAM_KEY })).status, 403); // no lock yet
  await call("PUT", `/v1/rooms/${ROOM}/team/lock`, { json: { hash }, key: "upload-secret" });
  assert.equal((await call("PUT", `/v1/rooms/${ROOM}/team/memberAAAA`, { body: "x", key: "wrong" })).status, 401);
  assert.equal((await call("PUT", `/v1/rooms/${ROOM}/team/memberAAAA`, { body: "x" })).status, 401);
  assert.equal((await call("PUT", `/v1/rooms/${ROOM}/team/memberAAAA`, { body: "record-a", key: TEAM_KEY })).status, 200);
  assert.equal((await call("PUT", `/v1/rooms/${ROOM}/team/memberBBBB`, { body: "record-b", key: TEAM_KEY })).status, 200);
  const meta = await (await call("GET", `/v1/rooms/${ROOM}/team/meta`)).json();
  assert.ok(meta.version > 0);
  const all = await (await call("GET", `/v1/rooms/${ROOM}/team`)).json();
  assert.deepEqual(all.members.map((m) => [m.id, atob(m.data)]), [["memberAAAA", "record-a"], ["memberBBBB", "record-b"]]);
});

test("record size and team size are capped", async () => {
  const { call } = setup();
  await call("PUT", `/v1/rooms/${ROOM}/team/lock`, { json: { hash }, key: "upload-secret" });
  assert.equal((await call("PUT", `/v1/rooms/${ROOM}/team/memberAAAA`, { body: "x".repeat(300 * 1024), key: TEAM_KEY })).status, 413);
  for (let i = 0; i < 16; i++) {
    assert.equal((await call("PUT", `/v1/rooms/${ROOM}/team/member${String(i).padStart(4, "0")}`, { body: "r", key: TEAM_KEY })).status, 200);
  }
  assert.equal((await call("PUT", `/v1/rooms/${ROOM}/team/memberFULL`, { body: "r", key: TEAM_KEY })).status, 409);
  assert.equal((await call("PUT", `/v1/rooms/${ROOM}/team/member0003`, { body: "r2", key: TEAM_KEY })).status, 200); // existing member still writes
});

test("stopping sharing removes the team too", async () => {
  const { env, call } = setup();
  await call("PUT", `/v1/rooms/${ROOM}/team/lock`, { json: { hash }, key: "upload-secret" });
  await call("PUT", `/v1/rooms/${ROOM}/team/memberAAAA`, { body: "a", key: TEAM_KEY });
  await call("PUT", `/v1/rooms/${ROOM}`, { body: "save", key: "upload-secret" });
  assert.equal((await call("DELETE", `/v1/rooms/${ROOM}`, { key: "upload-secret" })).status, 200);
  assert.deepEqual([...env.SAVES.m.keys()], []);
});

test("save routes still work", async () => {
  const { call } = setup();
  assert.equal((await call("PUT", `/v1/rooms/${ROOM}`, { body: "save", key: "bad" })).status, 401);
  assert.equal((await call("PUT", `/v1/rooms/${ROOM}`, { body: "save", key: "upload-secret" })).status, 200);
  assert.equal(await (await call("GET", `/v1/rooms/${ROOM}`)).text(), "save");
  assert.ok((await (await call("GET", `/v1/rooms/${ROOM}/meta`)).json()).version > 0);
});
