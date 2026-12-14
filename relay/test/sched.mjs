// v1.0.0 schedules: run triggers, generic push pollers (feed, url, json), trigger stale, admin ops, UTC default. Offline, own fetch mock.
import { build } from "esbuild";
import assert from "node:assert/strict";
const load = async (entry) => { const o = await build({ entryPoints: [entry], bundle: true, format: "esm", write: false, platform: "neutral", target: "es2022" });
  return import("data:text/javascript;base64," + Buffer.from(o.outputFiles[0].text).toString("base64")); };
const S = await load("src/sched.ts"); const R = await load("src/relay.ts"); const worker = (await load("src/index.ts")).default;
let n = 0; const ok = (m) => console.log(`ok s${++n} ${m}`);

// --- mocks
const kv = new Map(); let puts = 0; let lists = 0;
const DEDUP = { get: async (k) => kv.get(k) ?? null, put: async (k, v) => { puts++; kv.set(k, v); }, delete: async (k) => { kv.delete(k); },
  list: async ({ prefix = "" } = {}) => { lists++; return { keys: [...kv.keys()].filter((k) => k.startsWith(prefix)).map((name) => ({ name })), list_complete: true }; } };
const calls = []; const web = { trigger: 200, feed: {}, pages: {}, json: {}, routine: 200, down: new Set(), flakyOnce: new Set(), bodyTimeoutOnce: new Set(), rateLimited: {}, delayMs: {} };
globalThis.fetch = async (u, init = {}) => {
  u = String(u); const host = new URL(u).host; calls.push({ url: u, init });
  if (web.delayMs[u]) await new Promise((r) => setTimeout(r, web.delayMs[u]));
  if (web.flakyOnce.delete(host)) throw new DOMException("The operation was aborted due to timeout", "TimeoutError");
  if (web.down.has(host)) return new Response("x", { status: 503 });
  if (web.rateLimited[u]) {
    const rl = web.rateLimited[u];
    return new Response(rl.body ?? "", { status: rl.status, headers: rl.headers ?? {} });
  }
  if (web.bodyTimeoutOnce.delete(host)) {
    return { ok: true, status: 200, text: async () => { throw new DOMException("body read timeout", "TimeoutError"); } };
  }
  if (u.includes("/v1/monitors/") && u.endsWith("/trigger")) return new Response("{}", { status: web.trigger });
  if (web.feed[u] !== undefined) return new Response(web.feed[u], { status: 200 });
  if (web.pages[u] !== undefined) return new Response(web.pages[u], { status: 200, headers: { "content-type": "text/html" } });
  if (web.json[u] !== undefined) return new Response(JSON.stringify(web.json[u]), { status: 200, headers: { "content-type": "application/json" } });
  if (host.endsWith(".test")) return new Response("{}", { status: web.routine });
  return new Response("nope", { status: 404 });
};
const ADMIN = "rk_" + "a".repeat(40);
const env = { DEDUP, PARALLEL_WEBHOOK_SECRET: "whsec_" + Buffer.from("k".repeat(24)).toString("base64"), RELAY_ADMIN_KEY: ADMIN, PARALLEL_API_KEY: "pk_test_not_real" };
const A = (body, e = env) => worker.fetch(new Request("https://relay.test/admin/routes", { method: "POST", body: JSON.stringify(body), headers: { authorization: `Bearer ${ADMIN}` } }), e).then(async (r) => [r.status, await r.json()]);
const ET = (iso) => Date.parse(iso + "-05:00"); // December: ET = UTC-5
const rings = () => calls.filter((c) => c.url.startsWith("https://bot.test/")).map((c) => JSON.parse(c.init.body));
const M = "monitor_s1";

// --- validation & UTC default
assert.throws(() => S.validate({ tracker: "x", trigger: { hours: "25" } }), /bad hours/);
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "f", kind: "rss" }] }), /kind/);
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "f", kind: "sec_edgar" }] }), /kind/);
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "f", kind: "price" }] }), /kind/);
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "f", kind: "x_profiles" }] }), /kind/);
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "f", kind: "feed", urls: ["https://a.test/x"], headers: { Authorization: "Bearer x" } }] }), /disallowed header/);
assert.ok(S.validate({ tracker: "x", pollers: [{ name: "notices", kind: "feed", urls: ["https://notices.example.org/feed.atom"], headers: { "User-Agent": "TrackerClient/1.0 contact@example.com" }, match: "Quarterly|Advisory", exclude: "\\bRoutine\\b", dedup_by: "id" }] }));
assert.ok(S.validate({ tracker: "x", pollers: [{ name: "notices2", kind: "feed", urls: ["https://notices.example.org/feed.atom"], dedup_by: "id_or_title" }] }));
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "f", kind: "feed", urls: ["https://a.test/x"], dedup_by: "title" }] }), /dedup_by/);
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "u", kind: "url", url: "https://a.test/p", dedup_by: "id" }] }), /dedup_by/);
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "j", kind: "json", url: "https://a.test/j", dedup_by: "id" }] }), /dedup_by/);
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "f", kind: "feed", urls: ["https://a.test/x"], urgent: "(" }] }), /Invalid regular expression|urgent/);
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "u", kind: "url", url: "https://a.test/p", urgent: "outage" }] }), /urgent/);
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "m", kind: "json", url: "https://a.test/m", value_path: "v", threshold_pct: 5, urgent: "spike" }] }), /urgent/);
assert.ok(S.validate({ tracker: "x", pollers: [{ name: "jl", kind: "json", url: "https://a.test/list", items_path: "items", urgent: "critical" }] }));
assert.throws(() => S.validate({ tracker: "x" }), /nothing to schedule/);
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "f", kind: "feed", urls: ["http://a.test/x"] }] }), /https/);
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "u", kind: "url", url: "http://a.test/page" }] }), /https/);
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "j", kind: "json", url: "http://a.test/api" }] }), /https/);
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "j", kind: "json", url: "https://a.test/api", every_min: 5 }] }), /every_min/);
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "j", kind: "json", url: "https://a.test/api", value_path: "v" }] }), /together/);
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "j", kind: "json", url: "https://a.test/api", threshold_pct: 5 }] }), /together/);
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "j", kind: "json", url: "https://a.test/api", headers: { Authorization: "Bearer secret" } }] }), /disallowed header/);
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "j", kind: "json", url: "https://a.test/api", headers: { "X-Api-Key": "secret" } }] }), /disallowed header/);
for (const badHdr of ["X-Automation-Key", "Private-Token", "X-Token", "X-Secret", "X-Api-Token", "X-Bearer-Token"]) {
  assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "j", kind: "json", url: "https://a.test/api", headers: { [badHdr]: "secret" } }] }), /disallowed header/);
}
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "f", kind: "feed", urls: ["https://a.test/x"], headers: { "X-Bad\r\nName": "v" } }] }), /invalid header name/);
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "f", kind: "feed", urls: ["https://a.test/x"], headers: { "X-Good": "bad\nval" } }] }), /invalid header value/);
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "f", kind: "feed", urls: ["https://a.test/x"], headers: { "": "v" } }] }), /invalid header name/);
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "f", kind: "feed", urls: ["https://a.test/x"], headers: { "X-Empty": "   " } }] }), /invalid header value/);
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "f", kind: "feed", urls: ["https://a.test/x"], headers: Object.fromEntries(Array.from({ length: 11 }, (_, i) => [`X-H-${i}`, "v"])) }] }), /at most 10 headers/);
assert.ok(S.validate({ tracker: "x", pollers: [{ name: "f", kind: "feed", urls: ["https://a.test/x"], headers: Object.fromEntries(Array.from({ length: 10 }, (_, i) => [`X-H-${i}`, "v"])) }] }));
assert.deepEqual([...S.parseHours("7,9,11-12")], [7, 9, 11, 12]); assert.deepEqual([...S.parseDays("mon-fri")], [1, 2, 3, 4, 5]); assert.deepEqual([...S.parseDays("fri-mon")].sort(), [0, 1, 5, 6]);
assert.equal(S.local(Date.parse("2026-12-10T15:30:00Z")).hour, 15);
assert.equal(S.local(Date.parse("2026-12-10T15:30:00Z"), "America/New_York").hour, 10);
assert.equal(S.local(Date.parse("2026-12-10T15:30:00Z"), "Asia/Tokyo").hour, 0);
ok("schedule validation rejects junk hours, legacy/unknown kinds, http URLs, mismatched value_path/threshold_pct, auth headers; accepts feed headers + urgent; local() defaults to UTC");

// --- admin
const sched = { tracker: "story-s", trigger: { hours: "8,10", minute: 0, tz: "America/New_York" }, pollers: [
  { name: "news", kind: "feed", urls: ["https://feeds.test/a", "https://feeds.test/b"], match: "\\brelease\\b", exclude: "\\?$", source_match: "blog|changelog", min_gap_min: 30, tz: "America/New_York" },
  { name: "page", kind: "url", url: "https://status.example.org/incidents", tz: "America/New_York" },
  { name: "page-rx", kind: "url", url: "https://status.example.org/notes", pattern: "INC-\\d+", tz: "America/New_York" },
  { name: "releases", kind: "json", url: "https://api.example.org/releases", items_path: "data.items", id_field: "id", title_field: "name", match: "v\\d", exclude: "alpha", headers: { "X-Custom-Client": "tracker-client" }, tz: "America/New_York" },
  { name: "metric", kind: "json", url: "https://api.example.org/metric", value_path: "stats.current", ref_path: "stats.baseline", threshold_pct: 5, hours: "4-19", days: "weekdays", tz: "America/New_York" }] };
let [s, b] = await A({ op: "sched_put", monitor_id: M, sched }, { ...env, PARALLEL_API_KEY: undefined }); assert.equal(s, 409); assert.match(b.error, /PARALLEL_API_KEY/); ok("trigger without the PARALLEL_API_KEY relay secret -> 409");
[s, b] = await A({ op: "sched_put", monitor_id: M, sched: { ...sched, trigger: { hours: "nope" } } }); assert.equal(s, 400); ok("bad schedule -> 400 with the reason");
[s, b] = await A({ op: "sched_put", monitor_id: M, sched }); assert.equal(s, 200); assert.deepEqual(b.pollers, ["news", "page", "page-rx", "releases", "metric"]); assert.equal(b.replaced, false); ok("sched_put stores trigger and feed/url/json pollers");
[s, b] = await A({ op: "sched_get", monitor_id: M }); assert.equal(b.exists, true); assert.equal(b.sched.pollers[3].headers["X-Custom-Client"], "tracker-client"); ok("sched_get returns the schedule (owner-only endpoint)");

// --- trigger (pollers are driven directly below)
[s, b] = await A({ op: "sched_put", monitor_id: M, sched: { tracker: "story-s", trigger: sched.trigger } }); assert.equal(b.replaced, true);
calls.length = 0; lists = 0;
let r = await S.runSchedules(env, ET("2026-12-08T08:00:30")); assert.deepEqual(r.errors, []); assert.equal(lists, 0);
const trig = () => calls.filter((c) => c.url.endsWith("/trigger"));
assert.equal(trig().length, 1); assert.equal(trig()[0].url, `https://api.parallel.ai/v1/monitors/${M}/trigger`); assert.equal(trig()[0].init.headers["x-api-key"], "pk_test_not_real"); ok("8 ET tick triggers the monitor run once (0 KV list ops)");
await S.runSchedules(env, ET("2026-12-08T08:10:30")); await S.runSchedules(env, ET("2026-12-08T09:00:30")); assert.equal(trig().length, 1); ok("same hour and unlisted hours: no second trigger");
await S.runSchedules(env, ET("2026-12-08T10:20:30")); assert.equal(trig().length, 2); ok("next listed hour triggers again (even if the first tick of the hour was missed)");
web.trigger = 500; await S.runSchedules(env, ET("2026-12-09T08:00:30")); await S.runSchedules(env, ET("2026-12-09T08:10:30")); assert.equal(trig().length, 4); ok("failed trigger retries on the next tick");
assert.equal(rings().length, 0); // no route yet: nothing to ring
[s] = await A({ op: "put", monitor_id: M, url: "https://bot.test/hook", key: "sk_bot_xxxxxx", tracker: "story-s" }); assert.equal(s, 200);
await S.runSchedules(env, ET("2026-12-09T08:50:30")); await S.runSchedules(env, ET("2026-12-09T08:51:30"));
let st = rings().filter((x) => x.type === "relay.stale"); assert.equal(st.length, 1); assert.match(st[0].case, /trigger for 2026-12-09T08 failed: trigger HTTP 500/); ok("trigger still failing at the hour's last tick: one relay.stale with the case");
web.trigger = 200;
// triggered run never answers -> relay.stale once; a webhook after it -> heartbeat recovery path sees a parseable flag
kv.set(`seen:${M}`, JSON.stringify({ tracker: "story-s", freq_h: 24, last_at: "2026-12-10T12:00:00.000Z", last_type: "x" }));
await S.runSchedules(env, ET("2026-12-10T08:00:30")); const tAt = JSON.parse(kv.get(`trig:${M}`)).at;
await S.runSchedules(env, ET("2026-12-10T09:50:30")); assert.equal(rings().filter((x) => x.type === "relay.stale").length, 1); // < 2h: quiet
assert.equal(await S.triggerStale(env, M, sched, ET("2026-12-10T10:05:00")), true); await S.triggerStale(env, M, sched, ET("2026-12-10T10:09:00"));
st = rings().filter((x) => x.type === "relay.stale"); assert.equal(st.length, 2); assert.match(st[1].case, /has not answered in 2h/); assert.equal(kv.get(`stale:${M}`), tAt);
assert.ok(Number.isFinite(Date.parse(kv.get(`stale:${M}`)))); ok("triggered run with no webhook in 2h: one relay.stale; flag is a time so relay.recovered works");
kv.set(`seen:${M}`, JSON.stringify({ tracker: "story-s", freq_h: 24, last_at: new Date(ET("2026-12-10T10:30:00")).toISOString(), last_type: "x" }));
assert.equal(await S.triggerStale(env, M, sched, ET("2026-12-10T10:40:00")), false); ok("webhook after the trigger: not stale");

// --- feed poller
const rss = (items) => `<rss><channel>${items.map(([id, t, src]) => `<item><title><![CDATA[${t}]]></title><link>https://n.test/${id}</link><guid>${id}</guid><News:Source>${src}</News:Source></item>`).join("")}</channel></rss>`;
web.feed["https://feeds.test/a"] = rss([["a1", "Kernel release 7.0", "Blog"]]); web.feed["https://feeds.test/b"] = rss([["b1", "Runtime release notes", "Changelog"]]);
const P = (name) => sched.pollers.find((p) => p.name === name);
const t0 = ET("2026-12-10T11:00:30"); calls.length = 0;
assert.equal(await S.runPoller(env, M, sched, P("news"), t0), "none"); assert.equal(rings().length, 0); ok("feed first run seeds silently");
web.feed["https://feeds.test/a"] = rss([["a1", "Kernel release 7.0", "Blog"], ["a2", "Kernel release 7.1", "Blog"], ["a3", "Is release 7.1 ready?", "Blog"], ["a4", "Unrelated update", "Blog"], ["a5", "Release rumor", "Tabloid"], ["a6", "Release 7.2 security patch", ""]]);
assert.equal(await S.runPoller(env, M, sched, P("news"), t0 + 600_000), "rang news");
let last = rings().at(-1); assert.equal(last.type, "source.new"); assert.equal(last.source, "news"); assert.equal(last.count, 2); assert.equal(last.tracker, "story-s"); assert.ok(!JSON.stringify(last).includes("7.1"));
ok("new matching items ring source.new with a count only (exclude, match, source_match applied; no-outlet items pass; no content)");
web.feed["https://feeds.test/b"] = rss([["b1", "Runtime release notes", "Changelog"], ["b2", "Runtime release 3.4", "Changelog"]]);
assert.equal(await S.runPoller(env, M, sched, P("news"), t0 + 1_200_000), "held 1"); assert.equal(rings().length, 1); ok("inside min_gap: held, no ring");
puts = 0; assert.equal(await S.runPoller(env, M, sched, { ...P("news"), every_min: 60 }, ET("2026-12-10T11:41:00")), "rang news"); assert.equal(rings().at(-1).count, 1);
ok("held count rings on a later tick once the gap has passed (even when the feed is not due)");
// v0.5.2: a 10-minute poller (every tick due) rings a held count once the gap passes, with no new items
{ const M6 = "monitor_s6"; const p6 = { name: "news", kind: "feed", urls: ["https://feeds.test/h"], match: "release", every_min: 10, min_gap_min: 30 };
  const s6 = { tracker: "story-h", pollers: [p6] }; await A({ op: "put", monitor_id: M6, url: "https://bot.test/hook6", key: "sk_bot_xxxxxx", tracker: "story-h" });
  const h0 = ET("2026-12-10T14:00:30"); web.feed["https://feeds.test/h"] = rss([["h1", "Release one", "Blog"]]);
  assert.equal(await S.runPoller(env, M6, s6, p6, h0), "none");
  web.feed["https://feeds.test/h"] = rss([["h1", "Release one", "Blog"], ["h2", "Release two", "Blog"]]);
  assert.equal(await S.runPoller(env, M6, s6, p6, h0 + 600_000), "rang news");
  web.feed["https://feeds.test/h"] = rss([["h1", "Release one", "Blog"], ["h2", "Release two", "Blog"], ["h3", "Release three", "Blog"]]);
  assert.equal(await S.runPoller(env, M6, s6, p6, h0 + 1_200_000), "held 1");
  assert.equal(await S.runPoller(env, M6, s6, p6, h0 + 1_800_000), "held 1");   // still inside 30 min of the 14:10 ring
  const before = rings().length;
  assert.equal(await S.runPoller(env, M6, s6, p6, h0 + 2_400_000), "rang news"); assert.equal(rings().length, before + 1); assert.equal(rings().at(-1).count, 1);
  ok("10-min poller: a held count rings on the first due tick past min_gap even with no new items (v0.5.2)");
  const st6 = JSON.parse(kv.get(`poll:${M6}:news`)); assert.equal(st6.last_ok, h0 + 2_400_000); assert.equal(st6.last_ring, h0 + 2_400_000);
  puts = 0; for (let i = 5; i < 10; i++) await S.runPoller(env, M6, s6, p6, h0 + i * 600_000); assert.equal(puts, 0);
  await S.runPoller(env, M6, s6, p6, h0 + 10 * 600_000 + 1_200_000); assert.equal(puts, 1);
  ok("poller liveness (last_poll/last_ok) is saved at most hourly when nothing else changed");
  await A({ op: "sched_put", monitor_id: M6, sched: s6 }); const [gs, gb] = await A({ op: "sched_get", monitor_id: M6 });
  assert.equal(gs, 200); assert.equal(gb.poller_live.news.last_ok, new Date(h0 + 7_200_000).toISOString()); assert.equal(typeof gb.poller_state.news.fseen, "number");
  kv.set("idx:seen", JSON.stringify([])); lists = 0;
  const [hs, hh] = await A({ op: "health" });
  assert.equal(hs, 200); assert.equal(lists, 0);
  assert.equal(hh.schedules[M6].poller_live.news.last_ring, new Date(h0 + 2_400_000).toISOString());
  ok("sched_get and authenticated admin health show per-poller last_poll/last_ok/last_ring (0 KV list ops); sched_get trims fseen to a count");
  await A({ op: "sched_del", monitor_id: M6 }); }
web.down.add("feeds.test"); await assert.rejects(S.runPoller(env, M, sched, P("news"), t0 + 3_600_000), /news: .*HTTP 503/);
assert.match(JSON.parse(kv.get(`poll:${M}:news`)).err, /503/); web.down.delete("feeds.test"); ok("all feed URLs failing: loud error kept in state");

// --- url poller (v1.0.0: page text hash diff + regex pattern mode)
calls.length = 0;
web.pages["https://status.example.org/incidents"] = "<html><head><script>var n=1;</script></head><body><p>All systems operational.</p></body></html>";
assert.equal(await S.runPoller(env, M, sched, P("page"), t0), "none");
puts = 0;
web.pages["https://status.example.org/incidents"] = "<html><head><script>var n=999;</script></head><body><p>All systems operational.</p></body></html>";
assert.equal(await S.runPoller(env, M, sched, P("page"), t0 + 600_000), "none"); assert.equal(puts, 0);
web.pages["https://status.example.org/incidents"] = "<html><body><p>Degraded performance in EU-West.</p></body></html>";
assert.equal(await S.runPoller(env, M, sched, P("page"), t0 + 1_200_000), "rang page");
last = rings().at(-1); assert.equal(last.type, "source.new"); assert.equal(last.kind, "url"); assert.equal(last.source, "page"); assert.equal(last.count, 1);
ok("url poller (hash diff): seeds silently, ignores script-only changes (0 KV puts), rings source.new on visible text change");

web.pages["https://status.example.org/notes"] = "<html><body><p>History: INC-100 resolved.</p></body></html>";
assert.equal(await S.runPoller(env, M, sched, P("page-rx"), t0), "none");
web.pages["https://status.example.org/notes"] = "<html><body><p>Active: INC-101 investigating. History: INC-100 resolved.</p></body></html>";
assert.equal(await S.runPoller(env, M, sched, P("page-rx"), t0 + 600_000), "rang page-rx");
last = rings().at(-1); assert.equal(last.kind, "url"); assert.equal(last.source, "page-rx"); assert.equal(last.count, 1);
ok("url poller (regex pattern): seeds silently and rings only for newly matched tokens");

// --- json poller (v1.0.0: list mode + custom headers + large array retention + numeric threshold mode)
calls.length = 0;
web.json["https://api.example.org/releases"] = { data: { items: [{ id: 1, name: "v1.0.0" }] } };
assert.equal(await S.runPoller(env, M, sched, P("releases"), t0), "none");
assert.equal(calls[0].init.headers["x-custom-client"], "tracker-client");
assert.equal(calls[0].init.headers.accept, "application/json");
web.json["https://api.example.org/releases"] = { data: { items: [{ id: 3, name: "v2.0.0-alpha" }, { id: 2, name: "v1.1.0" }, { id: 4, name: "docs-only" }, { id: 1, name: "v1.0.0" }] } };
assert.equal(await S.runPoller(env, M, sched, P("releases"), t0 + 600_000), "rang releases");
last = rings().at(-1); assert.equal(last.type, "source.new"); assert.equal(last.kind, "json"); assert.equal(last.source, "releases"); assert.equal(last.count, 1);
ok("json poller (list mode): sends safe custom headers, traverses items_path, applies match/exclude, rings count=1");

// large JSON array (1,000 items newest-first): seeds cleanly, unchanged costs 0 KV puts, 1 prepended item rings count=1
{
  const M_JB = "monitor_jbig";
  await A({ op: "put", monitor_id: M_JB, url: "https://bot.test/jbig", key: "sk_jbig_xx", tracker: "jbig" });
  const jSch = { tracker: "jbig", pollers: [{ name: "bigj", kind: "json", url: "https://api.example.org/big", every_min: 10, min_gap_min: 0 }] };
  const makeBig = (n_, extra = []) => [...extra, ...Array.from({ length: n_ }, (_, i) => ({ id: `rel-${n_ - i}`, title: `Release ${n_ - i}` }))];
  web.json["https://api.example.org/big"] = makeBig(1000);
  assert.equal(await S.runPoller(env, M_JB, jSch, jSch.pollers[0], t0), "none");
  puts = 0; const r0 = rings().length;
  assert.equal(await S.runPoller(env, M_JB, jSch, jSch.pollers[0], t0 + 600_000), "none");
  assert.equal(rings().length, r0); assert.equal(puts, 0);
  web.json["https://api.example.org/big"] = makeBig(1000, [{ id: "rel-1001", title: "Release 1001" }]);
  assert.equal(await S.runPoller(env, M_JB, jSch, jSch.pollers[0], t0 + 1_200_000), "rang bigj");
  assert.equal(rings().at(-1).count, 1);
  ok("json poller (1,000 items): seeds silently, identical poll emits 0 rings / 0 KV puts, 1 prepended item rings count=1");
}

// json numeric threshold mode (value_path + ref_path + threshold_pct + weekday hours)
const wk = ET("2026-12-10T10:00:30"); // Thursday
web.json["https://api.example.org/metric"] = { stats: { baseline: 100, current: 103 } };
assert.equal(await S.runPoller(env, M, sched, P("metric"), wk), "none"); ok("json threshold: 3% move under 5% threshold is quiet");
web.json["https://api.example.org/metric"] = { stats: { baseline: 100, current: 94.5 } };
assert.equal(await S.runPoller(env, M, sched, P("metric"), wk + 600_000), "rang metric");
last = rings().at(-1); assert.equal(last.kind, "json"); assert.equal(last.move_pct, -5.5); assert.equal(last.ref, 100); assert.equal(last.value, 94.5);
ok("json threshold: -5.5% vs ref_path rings with value, ref, and move_pct");
web.json["https://api.example.org/metric"] = { stats: { baseline: 100, current: 96 } };
assert.equal(await S.runPoller(env, M, sched, P("metric"), wk + 1_200_000), "none"); ok("json threshold: ref updates to rung value so a 1.6% bounce is quiet");
assert.equal(await S.runPoller(env, M, sched, P("metric"), ET("2026-12-12T10:00:30")), "idle"); ok("json threshold: weekday-only poller idles on Saturday");

// --- unrouted: count held, no KV write per tick
const M2 = "monitor_s2"; const sch2 = { tracker: "story-u", pollers: [{ name: "news", kind: "feed", urls: ["https://feeds.test/a"], match: "release" }] };
web.feed["https://feeds.test/a"] = rss([["u1", "Release one", "Blog"]]); await S.runPoller(env, M2, sch2, sch2.pollers[0], t0);
web.feed["https://feeds.test/a"] = rss([["u1", "Release one", "Blog"], ["u2", "Release two", "Blog"]]);
assert.match(await S.runPoller(env, M2, sch2, sch2.pollers[0], t0 + 600_000), /unrouted \(held 1\)/);
puts = 0; await S.runPoller(env, M2, sch2, { ...sch2.pollers[0], every_min: 60 }, ET("2026-12-10T11:21:00")); assert.equal(puts, 0); ok("no route: count held in KV, and held ticks cost no KV writes");

// --- Bing-style redirect links: per-fetch params change, the story does not
const bing = (items) => `<rss><channel>${items.map(([u, t, c]) => `<item><title>${t}</title><link>https://www.bing.com/news/apiclick.aspx?ref=FexRss&amp;url=${encodeURIComponent(u)}&amp;c=${c}</link></item>`).join("")}</channel></rss>`;
assert.equal(S.canonUrl("https://www.bing.com/news/apiclick.aspx?ref=FexRss&url=https%3a%2f%2fwww.reuters.com%2fx%3futm_source%3drss&c=1"), "https://www.reuters.com/x");
const M5 = "monitor_s5"; const sch5 = { tracker: "story-b", pollers: [{ name: "news", kind: "feed", urls: ["https://feeds.test/bing1", "https://feeds.test/bing2"] }] };
web.feed["https://feeds.test/bing1"] = bing([["https://r.test/1", "Browser security update", 1]]); web.feed["https://feeds.test/bing2"] = bing([["https://r.test/2", "Other", 2]]);
await S.runPoller(env, M5, sch5, sch5.pollers[0], t0);
web.feed["https://feeds.test/bing1"] = bing([["https://r.test/1", "Browser security update", 7]]); web.feed["https://feeds.test/bing2"] = bing([["https://r.test/9", "Browser  security update!", 8], ["https://r.test/2", "Other", 9]]);
assert.equal(await S.runPoller(env, M5, sch5, sch5.pollers[0], t0 + 600_000), "none");
kv.set(`poll:${M5}:news`, JSON.stringify({ seen: ["legacy"] })); assert.equal(await S.runPoller(env, M5, sch5, sch5.pollers[0], t0 + 1_200_000), "none");
ok("feed keys unwrap redirect links and match headlines, so a re-fetch or a second query is not news; a legacy seen list reseeds silently");

// --- health (minimal public vs full authenticated admin), retire
lists = 0;
const pubH = await (await worker.fetch(new Request("https://relay.test/health"), env)).json();
assert.equal(pubH.version, R.RELAY_VERSION); assert.equal(pubH.ok, true); assert.equal(pubH.schedules, undefined); assert.equal(lists, 0);
ok("public /health exposes no schedules or pollers and uses 0 KV list ops");
const [ahs, h] = await A({ op: "health" });
assert.equal(ahs, 200); assert.equal(h.version, R.RELAY_VERSION); assert.equal(h.triggers_ready, true); assert.ok(h.schedules[M]); assert.equal(lists, 0); const hj = JSON.stringify(h);
assert.ok(!hj.includes("feeds.test") && !hj.includes("example.org") && !hj.includes("pk_test")); ok("authenticated admin health lists schedules and trigger state (0 KV list ops), never URLs or keys");
[s, b] = await A({ op: "del", monitor_id: M }); assert.equal(s, 200);
assert.ok(![...kv.keys()].some((k) => k.includes(M) && !k.startsWith("gone:"))); ok("route del (story retired) drops its schedule and poller state too");
[s, b] = await A({ op: "sched_put", monitor_id: M, sched }); assert.equal(s, 409); ok("no schedule for a retired monitor until its route is put back");

// --- cron entry: both jobs run; a poller error is loud but doesn't stop the others
await A({ op: "sched_put", monitor_id: "monitor_s3", sched: { tracker: "story-3", trigger: { hours: "13", tz: "America/New_York" }, pollers: [{ name: "bad", kind: "feed", urls: ["https://down.test/x"], match: "a" }] } });
web.down.add("down.test"); calls.length = 0;
await assert.rejects(worker.scheduled({ scheduledTime: ET("2026-12-10T13:00:00") }, env, {}), /schedules: monitor_s3: bad: .*503/);
assert.equal(trig().length, 1); ok("scheduled(): poller failure throws (Worker errors) after the trigger still fired");

// --- transient HTTP timeout & body timeout recover cleanly on 1 retry; 404 is NOT retried
const M_RT = "monitor_retry";
await A({ op: "put", monitor_id: M_RT, url: "https://bot.test/rt", key: "sk_rt_xx", tracker: "rt" });
const rtPoller = { name: "jrt", kind: "json", url: "https://flaky.example.org/status.json", value_path: "v", ref_path: "base", threshold_pct: 5 };
const rtSch = { tracker: "rt", pollers: [rtPoller] };
web.json["https://flaky.example.org/status.json"] = { base: 100, v: 100 };
web.flakyOnce.add("flaky.example.org");
calls.length = 0;
assert.equal(await S.runPoller(env, M_RT, rtSch, rtPoller, t0), "none");
assert.equal(calls.filter((c) => c.url === "https://flaky.example.org/status.json").length, 2);
ok("getText(): single transient timeout retries once and succeeds");

calls.length = 0;
web.json["https://flaky.example.org/status.json"] = { base: 100, v: 110 };
web.bodyTimeoutOnce.add("flaky.example.org");
assert.equal(await S.runPoller(env, M_RT, rtSch, rtPoller, t0 + 600_000), "rang jrt");
assert.equal(calls.filter((c) => c.url === "https://flaky.example.org/status.json").length, 2);
ok("getText(): 200 response body timeout retries once and succeeds");

calls.length = 0;
await assert.rejects(S.runPoller(env, M, { tracker: "x" }, { name: "nf", kind: "feed", urls: ["https://missing.example/rss"] }, ET("2026-12-10T14:00:00")), /404/);
assert.equal(calls.filter((c) => c.url === "https://missing.example/rss").length, 1);
ok("getText(): HTTP 404 fails immediately with exactly 1 fetch (no 4xx retry)");

// --- v0.7.2 K-01: large newest-first RSS feed (>800 items) never evicts top items or re-alerts
const M_BIG = "monitor_big";
await A({ op: "put", monitor_id: M_BIG, url: "https://bot.test/big", key: "sk_big_xx", tracker: "big" });
const bigSch = { tracker: "big", pollers: [{ name: "big", kind: "feed", urls: ["https://feeds.test/big"], every_min: 10, min_gap_min: 0 }] };
const makeBigRss = (count, extra = []) => {
  const items = [...extra, ...Array.from({ length: count }, (_, i) => [`https://big.test/item-${count - i}`, `Big Release ${count - i}`, "Blog"])];
  return rss(items);
};
const tBig = ET("2026-12-10T16:00:00");
web.feed["https://feeds.test/big"] = makeBigRss(1000);
assert.equal(await S.runPoller(env, M_BIG, bigSch, bigSch.pollers[0], tBig), "none");
puts = 0; const rBig0 = rings().length;
assert.equal(await S.runPoller(env, M_BIG, bigSch, bigSch.pollers[0], tBig + 600_000), "none");
assert.equal(rings().length, rBig0); assert.equal(puts, 0);
web.feed["https://feeds.test/big"] = makeBigRss(1000, [["https://big.test/item-1001", "Big Release 1001", "Blog"]]);
assert.equal(await S.runPoller(env, M_BIG, bigSch, bigSch.pollers[0], tBig + 1_200_000), "rang big");
assert.equal(rings().at(-1).count, 1);
ok("large newest-first RSS feed (1,000 items): seeds silently, identical poll emits 0 doorbells / 0 KV puts, 1 prepended item rings count=1");

// --- v0.7.2 K-25b: Atom feed prefers rel="alternate" over rel="self"/"replies"
const atomXml = `<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Atom Release</title><link rel="self" href="https://atom.test/self"/><link rel="replies" href="https://atom.test/replies"/><link rel="alternate" type="text/html" href="https://atom.test/post-1"/></entry></feed>`;
const aItems = S.feedItems(atomXml);
assert.equal(aItems.length, 1);
assert.equal(aItems[0].id, "https://atom.test/post-1");
ok("feedItems(): Atom entry prefers rel='alternate' over earlier rel='self'/'replies' links");

// --- HTTP 403/429 generic rate-limit/block diagnostic hint + attempt counter (without false-labeling plain 403)
web.rateLimited["https://api.github.com/repos/org/r/releases"] = {
  status: 403,
  headers: { "x-ratelimit-remaining": "0" },
  body: '{"message":"API rate limit exceeded for 1.2.3.4"}',
};
web.rateLimited["https://api.example.org/throttled"] = { status: 429, headers: { "retry-after": "60" }, body: "Too Many Requests" };
web.rateLimited["https://notices.example.org/needs-ua"] = { status: 403, body: "Blocked: please declare a valid User-Agent for automated requests" };
web.rateLimited["https://api.example.org/private"] = { status: 403, body: "Forbidden" };
calls.length = 0;
await assert.rejects(
  S.runPoller(env, M, { tracker: "x" }, { name: "gh", kind: "json", url: "https://api.github.com/repos/org/r/releases" }, ET("2026-12-10T14:10:00")),
  /api\.github\.com HTTP 403 \(rate-limited or blocked; shared Worker IP, auth, or declared headers\.User-Agent may be required\) \(attempt 1\/2\)/
);
assert.equal(calls.filter((c) => c.url.includes("api.github.com")).length, 1);
await assert.rejects(
  S.runPoller(env, M, { tracker: "x" }, { name: "rl429", kind: "json", url: "https://api.example.org/throttled" }, ET("2026-12-10T14:10:00")),
  /api\.example\.org HTTP 429 \(rate-limited or blocked; shared Worker IP, auth, or declared headers\.User-Agent may be required\) \(attempt 1\/2\)/
);
await assert.rejects(
  S.runPoller(env, M, { tracker: "x" }, { name: "ua403", kind: "feed", urls: ["https://notices.example.org/needs-ua"] }, ET("2026-12-10T14:10:00")),
  /notices\.example\.org HTTP 403 \(rate-limited or blocked; shared Worker IP, auth, or declared headers\.User-Agent may be required\) \(attempt 1\/2\)/
);
await assert.rejects(
  S.runPoller(env, M, { tracker: "x" }, { name: "priv", kind: "json", url: "https://api.example.org/private" }, ET("2026-12-10T14:10:00")),
  (err) => /api\.example\.org HTTP 403 \(attempt 1\/2\)$/.test(err.message)
);
web.down.add("err503.example.org");
await assert.rejects(
  S.runPoller(env, M, { tracker: "x" }, { name: "e503", kind: "json", url: "https://err503.example.org/s" }, ET("2026-12-10T14:10:00")),
  /err503\.example\.org HTTP 503 \(attempt 2\/2\)/
);
web.down.delete("err503.example.org");
ok("getText(): HTTP 403/429 rate-limit/automated hints + attempt numbers (1/2 on 4xx, 2/2 on 5xx); plain 403 stays plain");

// --- feed custom headers (case-insensitive Accept/User-Agent overwrite), dedup_by, urgent bypass, same-tick coalesce, threshold 2-strike, cron isolation
const atom = (items) => `<feed xmlns="http://www.w3.org/2005/Atom">${items.map(([id, t]) =>
  `<entry><title>${t}</title><id>${id}</id><link rel="alternate" href="https://notices.example.org/${id}"/></entry>`).join("")}</feed>`;

{
  const M_N = "monitor_notices";
  await A({ op: "put", monitor_id: M_N, url: "https://bot.test/notices", key: "sk_nt_xx", tracker: "notices" });
  const nP = { name: "notices", kind: "feed", urls: ["https://notices.example.org/feed.atom"],
    headers: { "User-Agent": "TrackerClient/1.0 contact@example.com", Accept: "application/atom+xml" },
    match: "Quarterly|Advisory", exclude: "\\bRoutine\\b", every_min: 10 };
  const nSch = { tracker: "notices", pollers: [nP] };
  web.feed[nP.urls[0]] = atom([["n1", "Quarterly Notice Q1"]]);
  const tN = ET("2026-12-10T16:00:30");
  calls.length = 0;
  assert.equal(await S.runPoller(env, M_N, nSch, nP, tN), "none");
  assert.equal(calls[0].init.headers["user-agent"], "TrackerClient/1.0 contact@example.com");
  assert.equal(calls[0].init.headers.accept, "application/atom+xml");
  assert.equal(calls[0].init.headers.Accept, undefined);
  web.feed[nP.urls[0]] = atom([["n1", "Quarterly Notice Q1"], ["n2", "Advisory Notice 2"], ["n3", "Routine Advisory"]]);
  assert.equal(await S.runPoller(env, M_N, nSch, nP, tN + 600_000), "rang notices");
  assert.equal(rings().at(-1).count, 1);

  // Also verify case-insensitive Accept overwrite on json poller
  const M_JA = "monitor_jaccept";
  const jaP = { name: "jacc", kind: "json", url: "https://api.example.org/custom-accept", headers: { Accept: "application/vnd.example+json" } };
  web.json[jaP.url] = [{ id: "1", title: "Alpha" }];
  calls.length = 0;
  assert.equal(await S.runPoller(env, M_JA, { tracker: "jacc", pollers: [jaP] }, jaP, tN), "none");
  assert.equal(calls[0].init.headers.accept, "application/vnd.example+json");
  assert.equal(calls[0].init.headers.Accept, undefined);
  ok("feed & json headers: custom User-Agent sent and Accept overwrites case-insensitively without duplication");
}

{
  // dedup_by: "id" keeps distinct IDs sharing the exact same title; default "id_or_title" suppresses the second
  const M_DI = "monitor_dedup_id";
  const M_DT = "monitor_dedup_title";
  await A({ op: "put", monitor_id: M_DI, url: "https://bot.test/dedup-id", key: "sk_di_xx", tracker: "dedup-id" });
  await A({ op: "put", monitor_id: M_DT, url: "https://bot.test/dedup-title", key: "sk_dt_xx", tracker: "dedup-title" });
  const uFeed = "https://notices.example.org/repeating-titles.atom";
  const pById = { name: "by-id", kind: "feed", urls: [uFeed], dedup_by: "id", every_min: 10, min_gap_min: 0 };
  const pDefault = { name: "by-title", kind: "feed", urls: [uFeed], every_min: 10, min_gap_min: 0 };
  const tD = ET("2026-12-10T16:00:30");

  web.feed[uFeed] = atom([["urn:notice:1", "Quarterly Notice"]]);
  assert.equal(await S.runPoller(env, M_DI, { tracker: "dedup-id", pollers: [pById] }, pById, tD), "none");
  assert.equal(await S.runPoller(env, M_DT, { tracker: "dedup-title", pollers: [pDefault] }, pDefault, tD), "none");

  // Two more distinct IDs with the exact same title "Quarterly Notice"
  web.feed[uFeed] = atom([["urn:notice:1", "Quarterly Notice"], ["urn:notice:2", "Quarterly Notice"], ["urn:notice:3", "Quarterly Notice"]]);
  assert.equal(await S.runPoller(env, M_DI, { tracker: "dedup-id", pollers: [pById] }, pById, tD + 600_000), "rang by-id");
  assert.equal(rings().at(-1).count, 2);
  const stDi = JSON.parse(kv.get(`poll:${M_DI}:by-id`));
  assert.ok(!stDi.fseen.some((k) => k.startsWith("t:")));

  assert.equal(await S.runPoller(env, M_DT, { tracker: "dedup-title", pollers: [pDefault] }, pDefault, tD + 600_000), "none");
  ok("dedup_by: 'id' keeps distinct entries sharing the same title (no t: keys); default 'id_or_title' suppresses them");
}

{
  const M_U = "monitor_urgent";
  await A({ op: "put", monitor_id: M_U, url: "https://bot.test/urg", key: "sk_ug_xx", tracker: "urg" });
  const uP = { name: "news", kind: "feed", urls: ["https://feeds.test/urg"], match: "platform|runtime",
    urgent: "critical|outage|security|deprecation", every_min: 10, min_gap_min: 120, hours: "8-18", tz: "America/New_York" };
  const uSch = { tracker: "urg", pollers: [uP] };
  web.feed["https://feeds.test/urg"] = rss([["u0", "Platform weekly digest", "Blog"]]);
  const tU = ET("2026-12-10T10:00:30"); // inside hours
  assert.equal(await S.runPoller(env, M_U, uSch, uP, tU), "none");
  web.feed["https://feeds.test/urg"] = rss([["u0", "Platform weekly digest", "Blog"], ["u1", "Runtime minor update", "Blog"]]);
  assert.equal(await S.runPoller(env, M_U, uSch, uP, tU + 600_000), "rang news");
  const beforeU = rings().length;
  web.feed["https://feeds.test/urg"] = rss([["u0", "Platform weekly digest", "Blog"], ["u1", "Runtime minor update", "Blog"], ["u2", "Platform docs tweak", "Blog"]]);
  assert.equal(await S.runPoller(env, M_U, uSch, uP, tU + 1_200_000), "held 1"); // inside min_gap, non-urgent
  assert.equal(rings().length, beforeU);
  web.feed["https://feeds.test/urg"] = rss([["u0", "Platform weekly digest", "Blog"], ["u1", "Runtime minor update", "Blog"], ["u2", "Platform docs tweak", "Blog"], ["u3", "Platform critical security advisory", "Blog"]]);
  assert.equal(await S.runPoller(env, M_U, uSch, uP, tU + 1_800_000), "rang news"); // urgent bypasses gap
  assert.equal(rings().at(-1).count, 2); // held non-urgent + urgent
  // Outside hours: idle even for urgent titles (hours win; morning in-window poll picks them up)
  const night = ET("2026-12-10T23:00:30");
  const ringsBeforeNight = rings().length;
  web.feed["https://feeds.test/urg"] = rss([["u0", "Platform weekly digest", "Blog"], ["u1", "Runtime minor update", "Blog"], ["u2", "Platform docs tweak", "Blog"], ["u3", "Platform critical security advisory", "Blog"], ["u4", "Runtime night note", "Blog"], ["u5", "Platform outage notice", "Blog"]]);
  assert.equal(await S.runPoller(env, M_U, uSch, uP, night), "idle");
  assert.equal(await S.runPoller(env, M_U, uSch, uP, night + 600_000), "idle");
  assert.equal(rings().length, ringsBeforeNight);
  // Next in-window tick: overnight items are new; urgent among them bypasses min_gap so the batch rings
  const morning = ET("2026-12-11T08:00:30");
  assert.equal(await S.runPoller(env, M_U, uSch, uP, morning), "rang news");
  assert.equal(rings().at(-1).count, 2); // night note + urgent outage (seen keys not advanced overnight)
  ok("urgent: bypasses min_gap_min only; respects hours (overnight idle, morning ring)");
}

{
  // Singleton omits sources; multi-poller emits deterministic sources[] ordered by s.pollers even when HTTP resolves out of order, and preserves threshold extra
  const M_C = "monitor_coal";
  await A({ op: "put", monitor_id: M_C, url: "https://bot.test/coal", key: "sk_co_xx", tracker: "coal" });
  const newsP = { name: "news", kind: "feed", urls: ["https://feeds.test/c1"], match: "release", every_min: 10, min_gap_min: 0 };
  const pageP = { name: "page", kind: "url", url: "https://status.example.org/coal", every_min: 10 };
  const metP = { name: "metric", kind: "json", url: "https://api.example.org/coal-metric", value_path: "v", ref_path: "base", threshold_pct: 5, every_min: 10 };
  const cSch = { tracker: "coal", pollers: [newsP, pageP, metP] };
  await A({ op: "sched_put", monitor_id: M_C, sched: cSch });
  web.feed["https://feeds.test/c1"] = rss([["c0", "Release zero", "Blog"]]);
  web.pages["https://status.example.org/coal"] = "<html><body>ok</body></html>";
  web.json["https://api.example.org/coal-metric"] = { base: 100, v: 100 };
  const tC = ET("2026-12-10T12:00:30");
  await S.runSchedules(env, tC); // seed

  // Singleton firing: only news changes -> doorbell omits sources and writes no coalesce:* key
  web.feed["https://feeds.test/c1"] = rss([["c0", "Release zero", "Blog"], ["c1", "Release one", "Blog"]]);
  calls.length = 0;
  await S.runSchedules(env, tC + 600_000);
  let botRings = rings().filter((x) => x.type === "source.new" && x.tracker === "coal");
  assert.equal(botRings.length, 1);
  assert.equal(botRings[0].source, "news");
  assert.equal(botRings[0].count, 1);
  assert.equal(botRings[0].sources, undefined);
  assert.equal(botRings[0].coalesced_with_prior, undefined);
  assert.equal(kv.has(`coalesce:${M_C}`), false);

  // Multi-poller same-tick coalesce: news resolves SLOWEST (30ms), metric resolves FASTEST (0ms), page middle (10ms)
  web.feed["https://feeds.test/c1"] = rss([["c0", "Release zero", "Blog"], ["c1", "Release one", "Blog"], ["c2", "Release two", "Blog"]]);
  web.pages["https://status.example.org/coal"] = "<html><body>degraded</body></html>";
  web.json["https://api.example.org/coal-metric"] = { base: 100, v: 92 }; // -8%
  web.delayMs["https://feeds.test/c1"] = 30;
  web.delayMs["https://status.example.org/coal"] = 10;
  calls.length = 0;
  try {
    await S.runSchedules(env, tC + 1_200_000);
  } finally {
    delete web.delayMs["https://feeds.test/c1"];
    delete web.delayMs["https://status.example.org/coal"];
  }
  botRings = rings().filter((x) => x.type === "source.new" && x.tracker === "coal");
  assert.equal(botRings.length, 1);
  assert.equal(botRings[0].source, "news");
  assert.deepEqual(botRings[0].sources.map((x) => x.name), ["news", "page", "metric"]); // exact s.pollers order, NOT completion order
  assert.equal(botRings[0].sources[2].value, 92);
  assert.equal(botRings[0].sources[2].ref, 100);
  assert.equal(botRings[0].sources[2].move_pct, -8);
  // Single non-empty extra also preserved at top-level for legacy parsers
  assert.equal(botRings[0].value, 92);
  assert.equal(botRings[0].ref, 100);
  assert.equal(botRings[0].move_pct, -8);
  assert.equal(kv.has(`coalesce:${M_C}`), false);
  await A({ op: "sched_del", monitor_id: M_C });
  ok("same-tick coalesce: singleton omits sources; multi-poller orders deterministically by s.pollers, preserves threshold extra, writes no coalesce:* KV key");
}

{
  const M_TH = "monitor_thr2";
  await A({ op: "put", monitor_id: M_TH, url: "https://bot.test/th2", key: "sk_th_xx", tracker: "th2" });
  const thP = { name: "metric", kind: "json", url: "https://flaky-metric.example.org/m.json", value_path: "v", ref_path: "base", threshold_pct: 5 };
  const thSch = { tracker: "th2", pollers: [thP] };
  web.json["https://flaky-metric.example.org/m.json"] = { base: 100, v: 100 };
  const tTh = ET("2026-12-10T11:00:30");
  assert.equal(await S.runPoller(env, M_TH, thSch, thP, tTh), "none");
  web.down.add("flaky-metric.example.org");
  await assert.rejects(S.runPoller(env, M_TH, thSch, thP, tTh + 600_000), /metric:/);
  let stTh = JSON.parse(kv.get(`poll:${M_TH}:metric`));
  assert.equal(stTh.err, null); // first failure: err_n=1, no err flag
  assert.equal(stTh.err_n, 1);
  assert.equal(S.liveness(stTh).err_n, 1);
  await assert.rejects(S.runPoller(env, M_TH, thSch, thP, tTh + 1_200_000), /metric:/);
  stTh = JSON.parse(kv.get(`poll:${M_TH}:metric`));
  assert.match(stTh.err, /503|HTTP/);
  assert.equal(stTh.err_n, 2);
  assert.equal(S.liveness(stTh).err_n, undefined); // once err is set, liveness omits err_n
  web.down.delete("flaky-metric.example.org");
  // Recovery poll clears err and resets err_n to 0
  assert.equal(await S.runPoller(env, M_TH, thSch, thP, tTh + 1_800_000), "none");
  stTh = JSON.parse(kv.get(`poll:${M_TH}:metric`));
  assert.equal(stTh.err, null);
  assert.equal(stTh.err_n, 0);
  assert.equal(S.liveness(stTh).err_n, undefined);
  ok("threshold 2-strike: 1st strike sets err_n=1 (visible in liveness); 2nd sets err (omits err_n); success resets err_n=0");
}

{
  // Cron & error-ring isolation:
  // 1) KV 429 on last-errors / last-error NEVER prevents healthy doorbells or later monitors in runSchedules
  // 2) Corrupt route/schedule on one monitor NEVER aborts remaining monitors
  // 3) Per-poller putJ failure in coalesceFlush does NOT abort sibling poller ack
  const ikv = new Map();
  let failPutKeys = new Set();
  const IDEDUP = {
    get: async (k) => ikv.get(k) ?? null,
    put: async (k, v) => { if (failPutKeys.has(k)) throw new Error("KV 429 rate limit"); ikv.set(k, v); },
    delete: async (k) => { ikv.delete(k); },
    list: async ({ prefix = "" } = {}) => ({ keys: [...ikv.keys()].filter((k) => k.startsWith(prefix)).map((name) => ({ name })), list_complete: true }),
  };
  const ienv = { RELAY_MODE: "poller-only", RELAY_ADMIN_KEY: ADMIN, DEDUP: IDEDUP };
  const putRoute = (mid, tracker) => ikv.set(`route:${mid}`, JSON.stringify({ url: `https://bot.test/${mid}`, key: "sk_iso_xxxx", tracker, agent: "Iso", at: new Date().toISOString() }));
  putRoute("story_iso1", "iso1");
  putRoute("story_iso2", "iso2");
  putRoute("story_iso3", "iso3");
  ikv.set("sched:story_iso1", JSON.stringify({
    tracker: "iso1",
    pollers: [
      { name: "bad", kind: "feed", urls: ["https://iso-down.test/rss"], every_min: 10 },
      { name: "good1", kind: "feed", urls: ["https://feeds.test/iso1"], every_min: 10, min_gap_min: 0 },
    ],
  }));
  ikv.set("sched:story_iso2", "{corrupt-sched-json");
  ikv.set("sched:story_iso3", JSON.stringify({
    tracker: "iso3",
    pollers: [
      { name: "p1", kind: "feed", urls: ["https://feeds.test/iso3a"], every_min: 10, min_gap_min: 0 },
      { name: "p2", kind: "feed", urls: ["https://feeds.test/iso3b"], every_min: 10, min_gap_min: 0 },
    ],
  }));
  ikv.set("idx:sched", JSON.stringify(["story_iso1", "story_iso2", "story_iso3"]));

  const tI = ET("2026-12-10T15:00:30");
  web.down.add("iso-down.test");
  web.feed["https://feeds.test/iso1"] = rss([["i1", "Seed 1", "Blog"]]);
  web.feed["https://feeds.test/iso3a"] = rss([["a1", "Seed 3a", "Blog"]]);
  web.feed["https://feeds.test/iso3b"] = rss([["b1", "Seed 3b", "Blog"]]);
  await S.runSchedules(ienv, tI); // seed

  // Trigger changes on story_iso1 (good1 + failing bad), corrupt story_iso2, and story_iso3 (p1 + p2 where p1 ack put throws!)
  // Also fail KV writes to last-error and last-errors (simulated 429)
  web.feed["https://feeds.test/iso1"] = rss([["i1", "Seed 1", "Blog"], ["i2", "New 1", "Blog"]]);
  web.feed["https://feeds.test/iso3a"] = rss([["a1", "Seed 3a", "Blog"], ["a2", "New 3a", "Blog"]]);
  web.feed["https://feeds.test/iso3b"] = rss([["b1", "Seed 3b", "Blog"], ["b2", "New 3b", "Blog"]]);
  failPutKeys = new Set(["last-error", "last-errors", "poll:story_iso3:p1"]);
  calls.length = 0;
  const res = await S.runSchedules(ienv, tI + 600_000);
  web.down.delete("iso-down.test");

  // Both healthy monitors delivered their doorbells despite bad poller, corrupt sibling monitor, and KV 429 on last-errors
  const iso1Rings = rings().filter((x) => x.tracker === "iso1");
  const iso3Rings = rings().filter((x) => x.tracker === "iso3");
  assert.equal(iso1Rings.length, 1);
  assert.equal(iso1Rings[0].source, "good1");
  assert.equal(iso1Rings[0].sources, undefined);
  assert.equal(iso3Rings.length, 1);
  assert.deepEqual(iso3Rings[0].sources.map((x) => x.name), ["p1", "p2"]);
  // Sibling poller p2 WAS acknowledged in KV even though p1's KV put threw!
  const stP2 = JSON.parse(ikv.get("poll:story_iso3:p2"));
  assert.equal(stP2.pending, 0);
  assert.equal(stP2.last_ring, tI + 600_000);
  // Errors from bad poller, corrupt story_iso2, and p1 ack failure were all recorded without throwing out of runSchedules
  assert.ok(res.errors.some((e) => e.includes("story_iso1: bad:")));
  assert.ok(res.errors.some((e) => e.includes("story_iso2:")));
  assert.ok(res.errors.some((e) => e.includes("story_iso3: p1: ack KV put failed")));
  ok("cron & error-ring isolation: KV 429 on last-errors, corrupt monitor, and per-poller KV ack error never block healthy doorbells or sibling acks");
}

{
  await R.setLastError(env, "first boom");
  await R.setLastError(env, "second boom");
  const [hs, hh] = await A({ op: "health" });
  assert.equal(hs, 200);
  assert.equal(hh.last_error.what, "second boom");
  assert.ok(Array.isArray(hh.last_errors) && hh.last_errors.length >= 2);
  assert.equal(hh.last_errors_count >= 2, true);
  ok("error ring: last-errors buffer surfaced in admin health (keeps last_error for BC)");
}

console.log(`all ${n} schedule tests passed`);
