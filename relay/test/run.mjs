// Bundles the Worker and drives it with a throwaway secret, a Map-backed KV and a stub routine endpoint. Offline.
import { build } from "esbuild";
import { createHmac, randomBytes } from "node:crypto";
import assert from "node:assert/strict";
const calls = []; let routineStatus = 200; let routineDown = false;
globalThis.fetch = async (u, init) => {
  if (routineDown) throw new TypeError("network down");
  calls.push({ url: String(u), headers: init.headers, body: JSON.parse(init.body) }); return new Response("{}", { status: routineStatus });
};
const load = async (entry) => { const o = await build({ entryPoints: [entry], bundle: true, format: "esm", write: false, platform: "neutral", target: "es2022" });
  return import("data:text/javascript;base64," + Buffer.from(o.outputFiles[0].text).toString("base64")); };
const entry = await load("src/index.ts"); const mod = await load("src/relay.ts");
const worker = entry.default;
assert.deepEqual(Object.keys(entry), ["default"]); // workerd rejects non-handler named exports from the main module
const secret = "whsec_" + randomBytes(24).toString("base64"); const key = Buffer.from(secret.slice(6), "base64");
const kv = new Map(); let kvBroken = false; let listCalls = 0;
const chk = () => { if (kvBroken) throw new Error("kv down"); };
const DEDUP = {
  get: async (k) => { chk(); return kv.get(k) ?? null; }, put: async (k, v) => { chk(); kv.set(k, v); }, delete: async (k) => { chk(); kv.delete(k); },
  list: async ({ prefix = "" } = {}) => { chk(); listCalls++; return { keys: [...kv.keys()].filter((k) => k.startsWith(prefix)).map((name) => ({ name })), list_complete: true }; },
};
const setSeen = (mid, obj) => {
  kv.set(`seen:${mid}`, JSON.stringify(obj));
  const cur = kv.has("idx:seen") ? JSON.parse(kv.get("idx:seen")) : [];
  if (!cur.includes(mid)) { cur.push(mid); cur.sort(); kv.set("idx:seen", JSON.stringify(cur)); }
};
const env = { PARALLEL_WEBHOOK_SECRET: secret, ROUTINE_WEBHOOK_URL: "https://routine.test/hook", ROUTINE_SENDER_KEY: "sk_test_not_real", ALLOWED_MONITOR_IDS: "", DEDUP };
function req({ id = "whevent_" + randomBytes(4).toString("hex"), age = 0, type = "monitor.event.detected", meta = { tracker: "cf-workers-pricing", freq_h: "1" }, mon = "monitor_a", legacy = false, bad = false } = {}) {
  const ts = String(Math.floor(Date.now() / 1000) - age);
  const b = JSON.stringify({ type, timestamp: new Date().toISOString(), data: { monitor_id: mon, event: { event_group_id: "mevtgrp_x" }, metadata: meta } });
  let sig = createHmac("sha256", legacy ? Buffer.from(secret) : key).update(`${id}.${ts}.${b}`).digest("base64");
  if (bad) sig = createHmac("sha256", randomBytes(8)).update("x").digest("base64");
  return new Request("https://relay.test/", { method: "POST", body: b, headers: { "webhook-id": id, "webhook-timestamp": ts, "webhook-signature": `v1,AAAA v1,${sig}` } });
}
let n = 0; const ok = (m) => console.log(`ok ${++n} ${m}`);
const run = async (r, e = env) => { const res = await worker.fetch(r, e); return [res.status, await res.json(), res]; };
const H = () => new Request("https://relay.test/health");

// --- config + auth
let [s, b, res] = await run(req(), { DEDUP }); assert.equal(s, 503); assert.deepEqual(b.missing, ["PARALLEL_WEBHOOK_SECRET", "ROUTINE_WEBHOOK_URL", "ROUTINE_SENDER_KEY"]); ok("no secrets -> 503 naming all three");
[s, b] = await run(req(), { ...env, ROUTINE_SENDER_KEY: "" }); assert.equal(s, 503); assert.deepEqual(b.missing, ["ROUTINE_SENDER_KEY"]); ok("one missing secret -> 503 naming it");
[s, b] = await run(H(), { ...env, PARALLEL_WEBHOOK_SECRET: undefined }); assert.equal(s, 503); assert.deepEqual(b.missing, ["PARALLEL_WEBHOOK_SECRET"]); ok("health 503 when a secret is missing");
[s, b, res] = await run(new Request("https://relay.test/", { method: "POST", body: "{}" })); assert.equal(s, 401); assert.equal(res.headers.get("x-relay-version"), mod.RELAY_VERSION); ok("unsigned -> 401, version header");
[s] = await run(req({ bad: true })); assert.equal(s, 401); ok("bad signature -> 401");
[s] = await run(req({ age: 301 })); assert.equal(s, 401); ok("timestamp > 300s default tolerance -> 401");
[s] = await run(req({ age: 4000 })); assert.equal(s, 401); ok("old timestamp -> 401");
[s] = await run(new Request("https://relay.test/x", { method: "PUT" })); assert.equal(s, 405); ok("non-POST -> 405");
assert.equal(calls.length, 0);
assert.ok(kv.has("last-error") && JSON.parse(kv.get("last-error")).what.includes("stale timestamp"));
assert.ok(kv.has("last-errors") && JSON.parse(kv.get("last-errors")).length >= 1);
assert.deepEqual([...kv.keys()].sort(), ["last-error", "last-errors"]); kv.delete("last-error"); kv.delete("last-errors");
ok("nothing forwarded or stored for rejects (valid-HMAC stale timestamp logged to last-error + last-errors ring)");
[s, b] = await run(req({ age: 350, mon: "monitor_tol", meta: { tracker: "tol" } }), { ...env, WEBHOOK_TOLERANCE_S: "600" }); assert.equal(s, 200); assert.equal(b.forwarded, true);
kv.delete("seen:monitor_tol"); kv.delete("idx:seen"); kv.delete("last-forward"); for (const k of [...kv.keys()]) if (k.startsWith("wh:")) kv.delete(k); calls.length = 0; ok("configurable WEBHOOK_TOLERANCE_S respected");

// --- routing
[s, b] = await run(req({ meta: {} })); assert.equal(b.ignored, "not a tracker monitor"); assert.equal(calls.length, 0); ok("monitor without metadata.tracker ignored");
[s, b] = await run(req({ mon: "monitor_z" }), { ...env, ALLOWED_MONITOR_IDS: "monitor_a" }); assert.equal(b.ignored, "not a tracker monitor"); ok("allow-list enforced");
[s, b] = await run(req({ type: "monitor.execution.completed" })); assert.equal(b.ignored, "monitor.execution.completed"); assert.equal(b.heartbeat, true); assert.equal(calls.length, 0); ok("completions not forwarded");
const seen = JSON.parse(kv.get("seen:monitor_a")); assert.equal(seen.tracker, "cf-workers-pricing"); assert.equal(seen.freq_h, 1); assert.equal(seen.last_type, "monitor.execution.completed"); ok("completion records heartbeat with freq_h");
const dupId = "whevent_dup1";
[s, b] = await run(req({ id: dupId })); assert.equal(s, 200); assert.equal(b.forwarded, true); assert.equal(calls.length, 1);
assert.equal(calls[0].headers.authorization, "Bearer sk_test_not_real"); assert.equal(calls[0].body.tracker, "cf-workers-pricing"); assert.equal(calls[0].body.event_group_id, "mevtgrp_x"); assert.equal(calls[0].body.relay_version, mod.RELAY_VERSION); ok("signed event forwarded with bearer key + tracker slug + version");
[s, b] = await run(req({ id: dupId })); assert.equal(b.duplicate, true); assert.equal(calls.length, 1); ok("same webhook-id deduped");
[s, b] = await run(req({ legacy: true })); assert.equal(b.forwarded, true); ok("legacy whole-secret signature accepted");
[s, b] = await run(req({ type: "monitor.execution.failed" })); assert.equal(b.forwarded, true); assert.equal(calls.at(-1).body.type, "monitor.execution.failed"); ok("failed runs forwarded");
const before = kv.has("seen:monitor_probe"); [s, b] = await run(req({ mon: "monitor_probe", meta: { tracker: "probe", probe: "1" } }));
assert.equal(b.forwarded, true); assert.equal(b.tracker, "probe"); assert.equal(kv.has("seen:monitor_probe"), before); assert.equal(JSON.parse(kv.get("last-forward")).probe, true); ok("probe forwarded, no heartbeat recorded");

// --- forward failures
routineStatus = 401; const retryId = "whevent_retry";
[s, b] = await run(req({ id: retryId })); assert.equal(s, 502); assert.equal(kv.has(`wh:${retryId}`), false); assert.match(JSON.parse(kv.get("last-error")).what, /401/); ok("routine rejects -> 502, not marked seen, last_error set");
routineStatus = 200; [s, b] = await run(req({ id: retryId })); assert.equal(b.forwarded, true); ok("retry succeeds after routine recovers");
routineDown = true; [s, b] = await run(req()); assert.equal(s, 502); assert.match(b.error, /unreachable/); routineDown = false; ok("routine unreachable -> 502");
kvBroken = true; await assert.rejects(worker.fetch(req(), env)); kvBroken = false; ok("KV failure on webhook throws (Worker 5xx, fail loud)");
kvBroken = true; [s, b] = await run(H()); kvBroken = false; assert.equal(s, 503); assert.match(b.kv, /error/); ok("health 503 when KV probe fails");

// --- heartbeat / stale + minimal public /health (0 KV list ops)
listCalls = 0;
[s, b] = await run(H()); assert.equal(s, 200); assert.equal(b.ok, true); assert.equal(b.version, mod.RELAY_VERSION); assert.equal(b.kv, "ok");
assert.equal(listCalls, 0); assert.equal(b.monitors, undefined); assert.equal(b.heartbeats, undefined); assert.equal(b.schedules, undefined);
assert.ok(!JSON.stringify(b).includes("monitor_a") && !JSON.stringify(b).includes("sk_test") && !JSON.stringify(b).includes(secret) && !JSON.stringify(b).includes("cf-workers-pricing"));
ok("public /health is minimal (0 KV list ops, leaks zero monitors/pollers/secrets/trackers)");
listCalls = 0;
let r = await mod.staleCheck(env, Date.now() + 2 * 3600_000); assert.deepEqual(r.alerted, []); assert.equal(listCalls, 0); ok("hourly monitor silent 2h: not stale yet (threshold 4h, 0 KV list ops)");
const n0 = calls.length; r = await mod.staleCheck(env, Date.now() + 5 * 3600_000); assert.deepEqual(r.alerted, ["monitor_a"]);
assert.equal(calls.length, n0 + 1); assert.equal(calls.at(-1).body.type, "relay.stale"); assert.equal(calls.at(-1).body.tracker, "cf-workers-pricing"); ok("silent 5h -> one relay.stale doorbell");
r = await mod.staleCheck(env, Date.now() + 6 * 3600_000); assert.deepEqual(r.alerted, []); assert.equal(calls.length, n0 + 1); ok("same episode: no second doorbell");
await new Promise((res_) => setTimeout(res_, 5));
[s, b] = await run(req({ type: "monitor.execution.completed" })); assert.equal(calls.at(-1).body.type, "relay.recovered"); assert.equal(kv.has("stale:monitor_a"), false); ok("monitor speaks again -> relay.recovered, flag cleared");
// legacy KV auto-migration: missing idx:seen scans once then uses 0 list ops
kv.delete("idx:seen"); listCalls = 0;
await mod.staleCheck(env, Date.now()); assert.equal(listCalls, 1); assert.ok(kv.has("idx:seen"));
listCalls = 0; await mod.staleCheck(env, Date.now()); assert.equal(listCalls, 0); ok("missing idx:seen auto-migrates once then uses 0 KV list ops");
// heartbeat keeps the NEWEST webhook time, not the last to arrive
{
  const iso = (ms) => new Date(Date.now() - ms).toISOString();
  const reqAt = (type, at, mon) => { const id = "whevent_" + randomBytes(4).toString("hex"), ts = String(Math.floor(Date.now() / 1000));
    const b = JSON.stringify({ type, timestamp: at, data: { monitor_id: mon, event: { event_group_id: "g" }, metadata: { tracker: "ooo", freq_h: "1" } } });
    return new Request("https://relay.test/", { method: "POST", body: b, headers: { "webhook-id": id, "webhook-timestamp": ts, "webhook-signature": "v1," + createHmac("sha256", key).update(`${id}.${ts}.${b}`).digest("base64") } }); };
  await run(reqAt("monitor.execution.completed", iso(60_000), "monitor_ooo"));      // completion 1 min ago arrives first
  await run(reqAt("monitor.event.detected", iso(300_000), "monitor_ooo"));           // detection from 5 min ago arrives second
  let seen = JSON.parse(kv.get("seen:monitor_ooo")); assert.ok(Math.abs(Date.parse(seen.last_at) - (Date.now() - 60_000)) < 2000); assert.equal(seen.last_type, "monitor.execution.completed"); ok("out-of-order webhook does not move the heartbeat back");
  await run(reqAt("monitor.execution.completed", iso(-3_600_000), "monitor_ooo"));  // timestamp 1h in the future: clamped to now
  seen = JSON.parse(kv.get("seen:monitor_ooo")); assert.ok(Date.parse(seen.last_at) <= Date.now() + 10); ok("future timestamp clamped to now");
  // a retried OLD webhook after a stale episode must not count as recovery
  setSeen("monitor_old", { tracker: "ooo", freq_h: 1, last_at: iso(10 * 3600_000), last_type: "x" });
  await mod.staleCheck(env, Date.now()); assert.ok(kv.has("stale:monitor_old"));
  const nr = calls.length; await run(reqAt("monitor.execution.completed", iso(20 * 3600_000), "monitor_old"));
  assert.equal(calls.length, nr); assert.ok(kv.has("stale:monitor_old")); ok("old retried webhook is not a recovery");
  await run(reqAt("monitor.execution.completed", iso(1000), "monitor_old")); assert.equal(calls.at(-1).body.type, "relay.recovered"); assert.ok(!kv.has("stale:monitor_old")); ok("fresh webhook after stale -> recovered");
}
setSeen("monitor_d", { tracker: "weekly", freq_h: 168, last_at: new Date().toISOString(), last_type: "x" });
r = await mod.staleCheck(env, Date.now() + 200 * 3600_000); assert.ok(!r.alerted.includes("monitor_d")); r = await mod.staleCheck(env, Date.now() + 340 * 3600_000); assert.ok(r.alerted.includes("monitor_d")); ok("weekly monitor: stale only after 336h");
routineStatus = 500; setSeen("monitor_e", { tracker: "e", freq_h: 1, last_at: new Date(Date.now() - 10 * 3600_000).toISOString(), last_type: "x" });
await assert.rejects(worker.scheduled({ scheduledTime: Date.now() }, env, {})); assert.equal(kv.has("stale:monitor_e"), false); routineStatus = 200; ok("doorbell fails -> cron throws, flag not set (retries next hour)");
await worker.scheduled({ scheduledTime: Date.now() }, env, {}); assert.equal(kv.has("stale:monitor_e"), true); ok("next cron delivers the doorbell");
await assert.rejects(mod.staleCheck({ DEDUP }, Date.now()), /missing/); ok("cron without secrets fails loud");
// forget
[s, b] = await run(req({ type: "relay.forget", mon: "monitor_e", meta: {} })); assert.equal(b.forgot, "monitor_e"); assert.equal(kv.has("seen:monitor_e"), false); assert.equal(kv.has("stale:monitor_e"), false); ok("signed relay.forget drops a monitor");
[s] = await run(req({ type: "relay.forget", mon: "monitor_a", bad: true })); assert.equal(s, 401); assert.equal(kv.has("seen:monitor_a"), true); ok("unsigned relay.forget rejected");

// --- route mode (v0.3): one relay, a route per monitor, registered with the admin key
{
  const ADMIN = "adm_" + randomBytes(16).toString("hex");
  const renv = { PARALLEL_WEBHOOK_SECRET: secret, RELAY_ADMIN_KEY: ADMIN, ALLOWED_MONITOR_IDS: "", DEDUP };
  const A = (body, key = ADMIN) => new Request("https://relay.test/admin/routes", { method: "POST", body: JSON.stringify(body), headers: key ? { authorization: `Bearer ${key}` } : {} });
  let [s, b] = await run(H(), renv); assert.equal(s, 200); assert.deepEqual(b.missing, []); assert.deepEqual(b.modes, { default: false, routes: true, webhooks: true }); ok("admin key alone is a valid config (route mode)");
  [s, b] = await run(H(), { ...renv, ROUTINE_SENDER_KEY: "sk_half" }); assert.equal(s, 503); assert.deepEqual(b.missing, ["ROUTINE_WEBHOOK_URL"]); ok("half-set default pair is reported even with an admin key");
  [s, b] = await run(A({ op: "list" }), env); assert.equal(s, 404); ok("admin endpoint off without RELAY_ADMIN_KEY");
  [s] = await run(A({ op: "list" }, "Bearer nope"), renv); assert.equal(s, 401); [s] = await run(A({ op: "list" }, ""), renv); assert.equal(s, 401); ok("wrong or missing admin key -> 401");
  [s, b] = await run(A({ op: "put", monitor_id: "monitor_r1", url: "http://x.test/h", key: "k".repeat(12) }), renv); assert.equal(s, 400); ok("route url must be https");
  [s, b] = await run(A({ op: "put", monitor_id: "nope", url: "https://x.test/h", key: "k".repeat(12) }), renv); assert.equal(s, 400); ok("route monitor_id validated");
  [s, b] = await run(A({ op: "put", monitor_id: "monitor_r1", url: "https://child1.test/hook", key: "sk_child_one_xx", tracker: "story-one", agent: "Story One Watch" }), renv);
  assert.equal(s, 200); assert.equal(b.replaced, false); ok("child registers its route");
  [s, b] = await run(A({ op: "put", monitor_id: "monitor_r2", url: "https://child2.test/hook", key: "sk_child_two_xx", tracker: "story-two" }), renv); assert.equal(b.ok, true);
  [s, b] = await run(A({ op: "list" }), renv); assert.equal(b.routes.length, 2); const lj = JSON.stringify(b);
  assert.ok(!lj.includes("sk_child") && !lj.includes("/hook") && lj.includes("child1.test")); ok("route list shows hosts and trackers, never keys or full URLs");
  let n0 = calls.length;
  [s, b] = await run(req({ mon: "monitor_r1", meta: { tracker: "story-one", freq_h: "24" } }), renv); assert.equal(b.forwarded, true); assert.equal(b.via, "route");
  assert.equal(calls.at(-1).url, "https://child1.test/hook"); assert.equal(calls.at(-1).headers.authorization, "Bearer sk_child_one_xx"); ok("event goes to its own child's routine");
  [s, b] = await run(req({ mon: "monitor_r2", meta: { tracker: "story-two", freq_h: "24" } }), renv); assert.equal(calls.at(-1).url, "https://child2.test/hook"); ok("second monitor goes to the second child");
  [s, b] = await run(req({ mon: "monitor_r3", meta: { tracker: "story-three" } }), renv); assert.equal(s, 503); assert.match(JSON.parse(kv.get("last-error")).what, /no route/); ok("unrouted monitor -> 503 (Parallel retries until the route exists)");
  [s, b] = await run(req({ mon: "monitor_r3", meta: { tracker: "story-three" } }), { ...renv, ROUTINE_WEBHOOK_URL: "https://parent.test/hook", ROUTINE_SENDER_KEY: "sk_parent_xx" });
  assert.equal(b.via, "default"); assert.equal(calls.at(-1).url, "https://parent.test/hook"); ok("both modes: unrouted monitor falls back to the default routine");
  [s, b] = await run(A({ op: "ping", monitor_id: "monitor_r2" }), renv); assert.equal(b.forwarded, true); assert.equal(calls.at(-1).body.type, "relay.ping"); assert.equal(calls.at(-1).url, "https://child2.test/hook"); ok("admin ping reaches the child's routine");
  [s, b] = await run(A({ op: "ping", monitor_id: "monitor_r9" }), renv); assert.equal(s, 404); ok("ping without a route -> 404");
  { // v0.5.1: a slow or cold routine does not fail the test ping; a wrong key does not retry
    const to = { url: "https://child2.test/hook", key: "sk_child_two_xx" }; const real = globalThis.fetch; let seq = [];
    globalThis.fetch = async (u, init) => { const x = seq.shift(); calls.push({ url: String(u), headers: init.headers, body: JSON.parse(init.body) }); if (x === "timeout") { const e = new Error("t"); e.name = "TimeoutError"; throw e; } return new Response("{}", { status: x }); };
    let c0 = calls.length; seq = ["timeout", 503, 200]; assert.equal(await mod.forward(to, { type: "relay.ping" }, { retries: 2, backoffMs: 5 }), null); assert.equal(calls.length - c0, 3);
    c0 = calls.length; seq = [401, 200]; assert.match(await mod.forward(to, { type: "relay.ping" }, { retries: 2, backoffMs: 5 }), /returned 401/); assert.equal(calls.length - c0, 1);
    c0 = calls.length; seq = ["timeout", 200]; assert.match(await mod.forward(to, { type: "x" }), /unreachable: TimeoutError/); assert.equal(calls.length - c0, 1);
    c0 = calls.length; seq = [502, 502, 502]; assert.match(await mod.forward(to, { type: "x" }, { retries: 2, backoffMs: 5 }), /returned 502/); assert.equal(calls.length - c0, 3);
    globalThis.fetch = real; ok("forward: webhooks and rings try once; ping retries timeouts and 5xx with backoff, never a 401");
    routineStatus = 401; [s, b] = await run(A({ op: "ping", monitor_id: "monitor_r2" }), renv); assert.equal(s, 502); assert.match(b.error, /401/); routineStatus = 200; ok("admin ping reports a rejected key at once (502, no retry)");
  }
  [s, b] = await run(A({ op: "put", monitor_id: "story_daily-digest", url: "https://digest.test/hook", key: "sk_digest_xxxx", tracker: "daily-digest", agent: "Daily Digest" }), renv);
  assert.equal(s, 200); assert.equal(b.monitor_id, "story_daily-digest");
  [s, b] = await run(A({ op: "sched_put", monitor_id: "story_daily-digest", sched: { tracker: "daily-digest", trigger: { hours: "8" } } }), { ...renv, PARALLEL_API_KEY: "pk_x" });
  assert.equal(s, 400); assert.match(b.error, /monitor_/);
  [s, b] = await run(A({ op: "del", monitor_id: "story_daily-digest" }), renv); assert.equal(s, 200); ok("story_* route IDs supported (pollers ok, monitor trigger refused)");
  setSeen("monitor_r1", { tracker: "story-one", freq_h: 1, last_at: new Date(Date.now() - 10 * 3600_000).toISOString(), last_type: "x" });
  setSeen("monitor_gone", { tracker: "gone", freq_h: 1, last_at: new Date(Date.now() - 10 * 3600_000).toISOString(), last_type: "x" });
  for (const k of [...kv.keys()]) if (k.startsWith("seen:") && !["seen:monitor_r1", "seen:monitor_gone"].includes(k)) kv.delete(k);
  kv.set("idx:seen", JSON.stringify(["monitor_gone", "monitor_r1"]));
  n0 = calls.length; const r2 = await mod.staleCheck(renv, Date.now());
  assert.deepEqual(r2.alerted, ["monitor_r1"]); assert.deepEqual(r2.unrouted, ["monitor_gone"]); assert.equal(calls.at(-1).url, "https://child1.test/hook"); ok("stale doorbell goes to the owning child; unrouted monitors skipped, no throw");
  [s, b] = await run(A({ op: "get", monitor_id: "monitor_r1" }), renv); assert.equal(b.exists, true); assert.equal(b.tracker, "story-one"); assert.ok(!JSON.stringify(b).includes("sk_child")); ok("route get shows one route without its key");
  [s, b] = await run(new Request("https://relay.test//admin/routes", { method: "POST", body: JSON.stringify({ op: "list" }), headers: { authorization: `Bearer ${ADMIN}` } }), renv); assert.equal(s, 200); assert.ok(b.routes); ok("double slash in the path still reaches the admin endpoint");
  [s, b] = await run(A({ op: "del", monitor_id: "monitor_r1" }), renv); assert.equal(b.deleted, true);
  [s, b] = await run(A({ op: "get", monitor_id: "monitor_r1" }), renv); assert.equal(b.exists, false);
  assert.ok(!kv.has("route:monitor_r1") && !kv.has("seen:monitor_r1") && !kv.has("stale:monitor_r1")); ok("route delete clears route, heartbeat and stale flag");
  [s, b] = await run(A({ op: "del", monitor_id: "monitor_r1" }), renv); assert.equal(s, 200); assert.equal(b.deleted, false); ok("route delete is idempotent");
  [s, b] = await run(req({ type: "relay.forget", mon: "monitor_r2", meta: {} }), renv); assert.ok(!kv.has("route:monitor_r2")); ok("signed relay.forget also drops the route");
  kv.set("idx:sched", JSON.stringify([]));
  listCalls = 0;
  [s, b] = await run(A({ op: "health" }), renv); assert.equal(s, 200); assert.equal(b.routes, 0); assert.equal(b.tolerance_s, 300); assert.equal(listCalls, 0); assert.ok(!JSON.stringify(b).includes(ADMIN)); ok("authenticated admin health counts routes (0 KV list ops), never shows the admin key");
  // v0.3.2 tombstones: a retired monitor's late webhooks are dropped and never re-create a heartbeat
  assert.ok(kv.has("gone:monitor_r1") && kv.has("gone:monitor_r2")); ok("route del and relay.forget leave a tombstone");
  n0 = calls.length;
  [s, b] = await run(req({ mon: "monitor_r1", type: "monitor.execution.completed", meta: { tracker: "story-one", freq_h: "1" } }), renv);
  assert.equal(s, 200); assert.equal(b.ignored, "retired monitor"); assert.ok(!kv.has("seen:monitor_r1")); ok("late completion from a retired monitor: 200, no heartbeat re-created");
  [s, b] = await run(req({ mon: "monitor_r1", meta: { tracker: "story-one", freq_h: "1" } }), { ...renv, ROUTINE_WEBHOOK_URL: "https://parent.test/hook", ROUTINE_SENDER_KEY: "sk_parent_xx" });
  assert.equal(s, 200); assert.equal(calls.length, n0); ok("late event from a retired monitor: not forwarded to the default route, no 503 retry loop");
  setSeen("monitor_r2", { tracker: "story-two", freq_h: 1, last_at: new Date(Date.now() - 10 * 3600_000).toISOString(), last_type: "x" });
  const r3 = await mod.staleCheck(renv, Date.now());
  assert.ok(!r3.alerted.includes("monitor_r2") && !r3.unrouted.includes("monitor_r2")); assert.ok(!kv.has("seen:monitor_r2")); assert.equal(calls.length, n0); ok("stale check skips (and drops) a tombstoned monitor's heartbeat");
  [s, b] = await run(A({ op: "put", monitor_id: "monitor_r1", url: "https://child1.test/hook", key: "sk_child_one_xx", tracker: "story-one" }), renv);
  assert.ok(!kv.has("gone:monitor_r1")); [s, b] = await run(req({ mon: "monitor_r1", meta: { tracker: "story-one", freq_h: "24" } }), renv); assert.equal(b.forwarded, true); ok("route put clears the tombstone (monitor re-adopted)");

  // --- v0.7.0 explicit RELAY_MODE: full (Fail-Loud default) vs poller-only (zero Parallel secrets)
  const fullNoSecret = { RELAY_ADMIN_KEY: ADMIN, ALLOWED_MONITOR_IDS: "", DEDUP };
  [s, b] = await run(H(), fullNoSecret); assert.equal(s, 503); assert.deepEqual(b.missing, ["PARALLEL_WEBHOOK_SECRET"]);
  [s, b] = await run(A({ op: "health" }), fullNoSecret); assert.equal(s, 503); assert.deepEqual(b.missing, ["PARALLEL_WEBHOOK_SECRET"]);
  await assert.rejects(mod.staleCheck(fullNoSecret, Date.now()), /missing.*PARALLEL_WEBHOOK_SECRET/);
  ok("full mode (default): route mode without PARALLEL_WEBHOOK_SECRET fails loud on health and cron");

  const pkv = new Map();
  const PDEDUP = {
    get: async (k) => pkv.get(k) ?? null, put: async (k, v) => { pkv.set(k, v); }, delete: async (k) => { pkv.delete(k); },
    list: async ({ prefix = "" } = {}) => ({ keys: [...pkv.keys()].filter((k) => k.startsWith(prefix)).map((name) => ({ name })), list_complete: true }),
  };
  const penv = { RELAY_MODE: "poller-only", RELAY_ADMIN_KEY: ADMIN, DEDUP: PDEDUP };
  [s, b] = await run(H(), penv); assert.equal(s, 200); assert.equal(b.ok, true); assert.deepEqual(b.missing, []); assert.deepEqual(b.modes, { default: false, routes: true, webhooks: false });
  [s, b] = await run(A({ op: "health" }), penv); assert.equal(s, 200); assert.equal(b.ok, true); assert.equal(b.modes.webhooks, false);
  ok("poller-only mode: public and admin health 200 with zero Parallel secrets (webhooks: false)");

  [s, b] = await run(req({ mon: "monitor_r1" }), penv); assert.equal(s, 503); assert.match(b.error, /poller-only/);
  [s, b] = await run(req({ type: "relay.forget", mon: "monitor_r1", meta: {} }), penv); assert.equal(s, 503); assert.match(b.error, /poller-only/);
  ok("poller-only mode: POST / webhooks and signed relay.forget fail closed with 503");

  const pMissing = { RELAY_MODE: "poller-only", DEDUP: PDEDUP };
  [s, b] = await run(H(), pMissing); assert.equal(s, 503); assert.deepEqual(b.missing, ["ROUTINE_WEBHOOK_URL", "ROUTINE_SENDER_KEY"]);
  await assert.rejects(mod.staleCheck(pMissing, Date.now()), /missing/);
  ok("poller-only mode: still fails loud when delivery credentials are missing");

  // sched_put guards: trigger refused in poller-only; unknown legacy poller kinds rejected
  [s, b] = await run(A({ op: "sched_put", monitor_id: "monitor_t1", sched: { tracker: "t1", trigger: { hours: "8" } } }), { ...penv, PARALLEL_API_KEY: "pk_x" });
  assert.equal(s, 409); assert.match(b.error, /full mode/);
  for (const badKind of ["x_profiles", "sec_edgar", "price"]) {
    [s, b] = await run(A({ op: "sched_put", monitor_id: "story_x1", sched: { tracker: "x1", pollers: [{ name: "bad", kind: badKind }] } }), penv);
    assert.equal(s, 400); assert.match(b.error, /feed, url or json/);
  }
  ok("sched_put refuses monitor triggers in poller-only and rejects removed vertical kinds (x_profiles, sec_edgar, price)");

  // End-to-end poller-only scheduled(): RSS poller on story_feed delivers source.new with zero Parallel secrets and zero cron errors
  [s, b] = await run(A({ op: "put", monitor_id: "story_feed", url: "https://feedchild.test/hook", key: "sk_feed_child_xx", tracker: "feed", agent: "Feed Watch" }), penv);
  assert.equal(s, 200);
  [s, b] = await run(A({ op: "sched_put", monitor_id: "story_feed", sched: { tracker: "feed", pollers: [{ name: "news", kind: "feed", urls: ["https://feed.test/rss"], every_min: 10, min_gap_min: 0 }] } }), penv);
  assert.equal(s, 200);
  {
    const realFetch = globalThis.fetch;
    let rssXml = `<rss><channel><item><title>Initial item</title><link>https://feed.test/1</link></item></channel></rss>`;
    const pcalls = [];
    globalThis.fetch = async (u, init) => {
      if (String(u) === "https://feed.test/rss") return new Response(rssXml, { status: 200 });
      pcalls.push({ url: String(u), body: JSON.parse(init.body) });
      return new Response("{}", { status: 200 });
    };
    try {
      const t0 = Date.parse("2026-12-10T15:00:00Z");
      await worker.scheduled({ scheduledTime: t0 }, penv, {});
      assert.equal(pcalls.length, 0);
      rssXml = `<rss><channel><item><title>New release</title><link>https://feed.test/2</link></item><item><title>Initial item</title><link>https://feed.test/1</link></item></channel></rss>`;
      await worker.scheduled({ scheduledTime: t0 + 15 * 60_000 }, penv, {});
      assert.equal(pcalls.length, 1);
      assert.equal(pcalls[0].url, "https://feedchild.test/hook");
      assert.equal(pcalls[0].body.type, "source.new");
      assert.equal(pcalls[0].body.monitor_id, "story_feed");
    } finally { globalThis.fetch = realFetch; }
    ok("poller-only scheduled(): RSS poller on story_feed rings source.new with zero Parallel secrets and zero cron errors");
  }

  // --- v0.7.2 K-06: full-to-poller-only downgrade skips leftover monitor triggers & triggerStale while running feed pollers
  {
    const dkv = new Map();
    const DDEDUP = {
      get: async (k) => dkv.get(k) ?? null, put: async (k, v) => { dkv.set(k, v); }, delete: async (k) => { dkv.delete(k); },
      list: async ({ prefix = "" } = {}) => ({ keys: [...dkv.keys()].filter((k) => k.startsWith(prefix)).map((name) => ({ name })), list_complete: true }),
    };
    const denv = { RELAY_MODE: "poller-only", RELAY_ADMIN_KEY: ADMIN, PARALLEL_API_KEY: "pk_leftover", DEDUP: DDEDUP };
    await run(A({ op: "put", monitor_id: "monitor_t1", url: "https://downgrade.test/hook", key: "sk_down_xx", tracker: "down", agent: "Down Watch" }), denv);
    dkv.set("sched:monitor_t1", JSON.stringify({
      tracker: "down",
      trigger: { hours: "10", tz: "America/New_York", minute: 0 },
      pollers: [{ name: "news", kind: "feed", urls: ["https://downfeed.test/rss"], every_min: 10, min_gap_min: 0 }],
    }));
    dkv.set("idx:sched", JSON.stringify(["monitor_t1"]));
    dkv.set("trig:monitor_t1", JSON.stringify({ last_ok_at: Date.parse("2026-12-10T10:00:00Z"), last_slot: "2026-12-10 05" }));
    const realFetch = globalThis.fetch;
    let xml = `<rss><channel><item><title>Seed</title><link>https://downfeed.test/1</link></item></channel></rss>`;
    const dcalls = [];
    globalThis.fetch = async (u, init) => {
      const url = String(u);
      if (url === "https://downfeed.test/rss") return new Response(xml, { status: 200 });
      dcalls.push({ url, body: init?.body ? JSON.parse(init.body) : null });
      return new Response("{}", { status: 200 });
    };
    try {
      const tDue = Date.parse("2026-12-10T15:05:00Z"); // 10:05 ET (trigger hour 10 due + >2h after last_ok_at)
      await worker.scheduled({ scheduledTime: tDue }, denv, {});
      assert.equal(dcalls.filter((c) => c.url.includes("/v1/monitors/")).length, 0);
      assert.equal(dcalls.filter((c) => c.body?.type === "relay.stale").length, 0);
      xml = `<rss><channel><item><title>Fresh</title><link>https://downfeed.test/2</link></item><item><title>Seed</title><link>https://downfeed.test/1</link></item></channel></rss>`;
      await worker.scheduled({ scheduledTime: tDue + 15 * 60_000 }, denv, {});
      assert.equal(dcalls.filter((c) => c.url.includes("/v1/monitors/")).length, 0);
      assert.equal(dcalls.filter((c) => c.body?.type === "relay.stale").length, 0);
      assert.equal(dcalls.length, 1);
      assert.equal(dcalls[0].body.type, "source.new");
    } finally { globalThis.fetch = realFetch; }
    ok("poller-only downgrade: leftover monitor triggers and triggerStale are skipped even with PARALLEL_API_KEY, while feed pollers still run");
  }

  // --- error ring: setLastErrors batching, cap=20, health last=5, transient KV get preserves ring, corrupt JSON rebuilds
  {
    const ekv = new Map();
    let failGetRing = false;
    let eputs = 0;
    const EDEDUP = {
      get: async (k) => { if (failGetRing && k === "last-errors") throw new Error("transient kv get"); return ekv.get(k) ?? null; },
      put: async (k, v) => { eputs++; ekv.set(k, v); },
      delete: async (k) => { ekv.delete(k); },
      list: async ({ prefix = "" } = {}) => ({ keys: [...ekv.keys()].filter((k) => k.startsWith(prefix)).map((name) => ({ name })), list_complete: true }),
    };
    const eenv = { RELAY_MODE: "poller-only", RELAY_ADMIN_KEY: ADMIN, DEDUP: EDEDUP };
    ekv.set("idx:seen", "[]"); ekv.set("idx:routes", "[]"); ekv.set("idx:sched", "[]");

    // empty list is a no-op
    eputs = 0;
    await mod.setLastErrors(eenv, []);
    assert.equal(eputs, 0);

    // 25 errors in one batch -> ring capped at ERROR_RING_N (20), health returns last ERROR_HEALTH_N (5)
    await mod.setLastErrors(eenv, Array.from({ length: 25 }, (_, i) => `err-${i + 1}`));
    const storedRing = JSON.parse(ekv.get("last-errors"));
    assert.equal(storedRing.length, mod.ERROR_RING_N);
    assert.equal(storedRing[0].what, "err-6");
    assert.equal(storedRing.at(-1).what, "err-25");
    assert.equal(JSON.parse(ekv.get("last-error")).what, "err-25");
    const [hs, hh] = await run(A({ op: "health" }), eenv);
    assert.equal(hs, 200);
    assert.equal(hh.last_errors_count, mod.ERROR_RING_N);
    assert.equal(hh.last_errors.length, mod.ERROR_HEALTH_N);
    assert.deepEqual(hh.last_errors.map((x) => x.what), ["err-21", "err-22", "err-23", "err-24", "err-25"]);

    // transient get("last-errors") failure: updates last-error best-effort, preserves existing ring untouched
    failGetRing = true;
    await mod.setLastErrors(eenv, ["err-during-read-blip"]);
    failGetRing = false;
    assert.equal(JSON.parse(ekv.get("last-error")).what, "err-during-read-blip");
    const preservedRing = JSON.parse(ekv.get("last-errors"));
    assert.equal(preservedRing.length, mod.ERROR_RING_N);
    assert.equal(preservedRing.at(-1).what, "err-25");

    // corrupt JSON in last-errors rebuilds cleanly
    ekv.set("last-errors", "{corrupt");
    await mod.setLastErrors(eenv, ["err-rebuilt"]);
    const rebuiltRing = JSON.parse(ekv.get("last-errors"));
    assert.equal(rebuiltRing.length, 1);
    assert.equal(rebuiltRing[0].what, "err-rebuilt");
    ok("setLastErrors: no-op on empty, caps ring at 20 (health shows last 5), preserves ring on transient KV read failure, rebuilds on corrupt JSON");
  }
}
console.log(`all ${n} relay tests passed`);
await import("./sched.mjs");
