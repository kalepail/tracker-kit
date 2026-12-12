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
const calls = []; const web = { trigger: 200, feed: {}, pages: {}, json: {}, routine: 200, down: new Set(), flakyOnce: new Set(), bodyTimeoutOnce: new Set(), rateLimited: {} };
globalThis.fetch = async (u, init = {}) => {
  u = String(u); const host = new URL(u).host; calls.push({ url: u, init });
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
assert.ok(S.validate({ tracker: "x", pollers: [{ name: "edgar", kind: "feed", urls: ["https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0001045810&output=atom"], headers: { "User-Agent": "NVDA Watch contact@example.com" }, match: "10-[KQ]|8-K", exclude: "\\bForm 4\\b" }] }));
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "f", kind: "feed", urls: ["https://a.test/x"], urgent: "(" }] }), /Invalid regular expression|urgent/);
assert.throws(() => S.validate({ tracker: "x" }), /nothing to schedule/);
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "f", kind: "feed", urls: ["http://a.test/x"] }] }), /https/);
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "u", kind: "url", url: "http://a.test/page" }] }), /https/);
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "j", kind: "json", url: "http://a.test/api" }] }), /https/);
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "j", kind: "json", url: "https://a.test/api", every_min: 5 }] }), /every_min/);
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "j", kind: "json", url: "https://a.test/api", value_path: "v" }] }), /together/);
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "j", kind: "json", url: "https://a.test/api", threshold_pct: 5 }] }), /together/);
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "j", kind: "json", url: "https://a.test/api", headers: { Authorization: "Bearer secret" } }] }), /disallowed header/);
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "j", kind: "json", url: "https://a.test/api", headers: { "X-Api-Key": "secret" } }] }), /disallowed header/);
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
  { name: "releases", kind: "json", url: "https://api.example.org/releases", items_path: "data.items", id_field: "id", title_field: "name", match: "v\\d", exclude: "alpha", headers: { "X-Custom-Client": "glimcastor" }, tz: "America/New_York" },
  { name: "metric", kind: "json", url: "https://api.example.org/metric", value_path: "stats.current", ref_path: "stats.baseline", threshold_pct: 5, hours: "4-19", days: "weekdays", tz: "America/New_York" }] };
let [s, b] = await A({ op: "sched_put", monitor_id: M, sched }, { ...env, PARALLEL_API_KEY: undefined }); assert.equal(s, 409); assert.match(b.error, /PARALLEL_API_KEY/); ok("trigger without the PARALLEL_API_KEY relay secret -> 409");
[s, b] = await A({ op: "sched_put", monitor_id: M, sched: { ...sched, trigger: { hours: "nope" } } }); assert.equal(s, 400); ok("bad schedule -> 400 with the reason");
[s, b] = await A({ op: "sched_put", monitor_id: M, sched }); assert.equal(s, 200); assert.deepEqual(b.pollers, ["news", "page", "page-rx", "releases", "metric"]); assert.equal(b.replaced, false); ok("sched_put stores trigger and feed/url/json pollers");
[s, b] = await A({ op: "sched_get", monitor_id: M }); assert.equal(b.exists, true); assert.equal(b.sched.pollers[3].headers["X-Custom-Client"], "glimcastor"); ok("sched_get returns the schedule (owner-only endpoint)");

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
assert.equal(calls[0].init.headers["X-Custom-Client"], "glimcastor");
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

// --- v1.0.1: HTTP 403/429 rate-limit diagnostic hint (without false-labeling plain 403)
web.rateLimited["https://api.github.com/repos/org/r/releases"] = {
  status: 403,
  headers: { "x-ratelimit-remaining": "0" },
  body: '{"message":"API rate limit exceeded for 1.2.3.4"}',
};
web.rateLimited["https://api.example.org/throttled"] = { status: 429, headers: { "retry-after": "60" }, body: "Too Many Requests" };
web.rateLimited["https://api.example.org/private"] = { status: 403, body: "Forbidden" };
calls.length = 0;
await assert.rejects(
  S.runPoller(env, M, { tracker: "x" }, { name: "gh", kind: "json", url: "https://api.github.com/repos/org/r/releases" }, ET("2026-12-10T14:10:00")),
  /api\.github\.com HTTP 403 \(rate-limited; shared Worker IP or auth required\)/
);
assert.equal(calls.filter((c) => c.url.includes("api.github.com")).length, 1);
await assert.rejects(
  S.runPoller(env, M, { tracker: "x" }, { name: "rl429", kind: "json", url: "https://api.example.org/throttled" }, ET("2026-12-10T14:10:00")),
  /api\.example\.org HTTP 429 \(rate-limited; shared Worker IP or auth required\)/
);
await assert.rejects(
  S.runPoller(env, M, { tracker: "x" }, { name: "priv", kind: "json", url: "https://api.example.org/private" }, ET("2026-12-10T14:10:00")),
  (err) => /api\.example\.org HTTP 403$/.test(err.message)
);
ok("getText(): HTTP 403 x-ratelimit-remaining=0 and HTTP 429 surface rate-limit hint (no 4xx retry); plain 403 stays plain");

// --- v1.0.2: feed custom User-Agent (SEC EDGAR atom), urgent bypass, coalesce, threshold 2-strike, error ring
{
  const M_ED = "monitor_edgar";
  await A({ op: "put", monitor_id: M_ED, url: "https://bot.test/edgar", key: "sk_ed_xx", tracker: "edgar" });
  const edP = { name: "sec-edgar", kind: "feed", urls: ["https://www.sec.gov/cgi-bin/browse-edgar?CIK=0001045810&output=atom"],
    headers: { "User-Agent": "NVDA Watch contact@example.com" }, match: "10-Q|8-K|10-K", exclude: "\\bForm 4\\b", every_min: 10 };
  const edSch = { tracker: "edgar", pollers: [edP] };
  const atom = (items) => `<feed xmlns="http://www.w3.org/2005/Atom">${items.map(([id, t]) =>
    `<entry><title>${t}</title><id>${id}</id><link rel="alternate" href="https://www.sec.gov/${id}"/></entry>`).join("")}</feed>`;
  web.feed[edP.urls[0]] = atom([["a1", "10-Q NVIDIA CORP"]]);
  const tEd = ET("2026-12-10T16:00:30");
  calls.length = 0;
  assert.equal(await S.runPoller(env, M_ED, edSch, edP, tEd), "none");
  assert.equal(calls[0].init.headers["user-agent"], "NVDA Watch contact@example.com");
  web.feed[edP.urls[0]] = atom([["a1", "10-Q NVIDIA CORP"], ["a2", "8-K NVIDIA CORP"], ["a3", "Form 4 NVIDIA CORP"]]);
  assert.equal(await S.runPoller(env, M_ED, edSch, edP, tEd + 600_000), "rang sec-edgar");
  assert.equal(rings().at(-1).count, 1);
  ok("v1.0.2 feed headers: SEC atom User-Agent sent; match/exclude keep 8-K and drop Form 4");
}

{
  const M_U = "monitor_urgent";
  await A({ op: "put", monitor_id: M_U, url: "https://bot.test/urg", key: "sk_ug_xx", tracker: "urg" });
  const uP = { name: "news", kind: "feed", urls: ["https://feeds.test/urg"], match: "nvidia|nvda",
    urgent: "10-Q|8-K|guidance|resign|CEO", every_min: 10, min_gap_min: 120, hours: "8-18", tz: "America/New_York" };
  const uSch = { tracker: "urg", pollers: [uP] };
  web.feed["https://feeds.test/urg"] = rss([["u0", "Nvidia chip rumor", "Blog"]]);
  const tU = ET("2026-12-10T10:00:30"); // inside hours
  assert.equal(await S.runPoller(env, M_U, uSch, uP, tU), "none");
  web.feed["https://feeds.test/urg"] = rss([["u0", "Nvidia chip rumor", "Blog"], ["u1", "Nvidia analyst upgrade", "Blog"]]);
  assert.equal(await S.runPoller(env, M_U, uSch, uP, tU + 600_000), "rang news");
  const beforeU = rings().length;
  web.feed["https://feeds.test/urg"] = rss([["u0", "Nvidia chip rumor", "Blog"], ["u1", "Nvidia analyst upgrade", "Blog"], ["u2", "Nvidia price target raised", "Blog"]]);
  assert.equal(await S.runPoller(env, M_U, uSch, uP, tU + 1_200_000), "held 1"); // inside min_gap, non-urgent
  assert.equal(rings().length, beforeU);
  web.feed["https://feeds.test/urg"] = rss([["u0", "Nvidia chip rumor", "Blog"], ["u1", "Nvidia analyst upgrade", "Blog"], ["u2", "Nvidia price target raised", "Blog"], ["u3", "NVIDIA files 10-Q", "Blog"]]);
  assert.equal(await S.runPoller(env, M_U, uSch, uP, tU + 1_800_000), "rang news"); // urgent bypasses gap
  assert.equal(rings().at(-1).count, 2); // held non-urgent + urgent
  // Outside hours: idle even for urgent titles (hours win; morning in-window poll picks them up)
  const night = ET("2026-12-10T23:00:30");
  const ringsBeforeNight = rings().length;
  web.feed["https://feeds.test/urg"] = rss([["u0", "Nvidia chip rumor", "Blog"], ["u1", "Nvidia analyst upgrade", "Blog"], ["u2", "Nvidia price target raised", "Blog"], ["u3", "NVIDIA files 10-Q", "Blog"], ["u4", "Nvidia night rumor", "Blog"], ["u5", "NVIDIA 8-K accepted", "Blog"]]);
  assert.equal(await S.runPoller(env, M_U, uSch, uP, night), "idle");
  assert.equal(await S.runPoller(env, M_U, uSch, uP, night + 600_000), "idle");
  assert.equal(rings().length, ringsBeforeNight);
  // Next in-window tick: overnight items are new; urgent among them bypasses min_gap so the batch rings
  const morning = ET("2026-12-11T08:00:30");
  assert.equal(await S.runPoller(env, M_U, uSch, uP, morning), "rang news");
  assert.equal(rings().at(-1).count, 2); // night rumor + urgent 8-K (seen keys not advanced overnight)
  ok("v1.0.2 urgent: bypasses min_gap_min only; respects hours (overnight idle, morning ring)");
}

{
  const M_C = "monitor_coal";
  await A({ op: "put", monitor_id: M_C, url: "https://bot.test/coal", key: "sk_co_xx", tracker: "coal" });
  const newsP = { name: "news", kind: "feed", urls: ["https://feeds.test/c1"], match: "release", every_min: 10, min_gap_min: 0 };
  const pageP = { name: "page", kind: "url", url: "https://status.example.org/coal", every_min: 10 };
  const cSch = { tracker: "coal", pollers: [newsP, pageP] };
  await A({ op: "sched_put", monitor_id: M_C, sched: cSch });
  web.feed["https://feeds.test/c1"] = rss([["c0", "Release zero", "Blog"]]);
  web.pages["https://status.example.org/coal"] = "<html><body>ok</body></html>";
  const tC = ET("2026-12-10T12:00:30");
  await S.runSchedules(env, tC); // seed
  web.feed["https://feeds.test/c1"] = rss([["c0", "Release zero", "Blog"], ["c1", "Release one", "Blog"]]);
  web.pages["https://status.example.org/coal"] = "<html><body>outage</body></html>";
  calls.length = 0;
  await S.runSchedules(env, tC + 600_000);
  const botRings = rings().filter((x) => x.type === "source.new" && x.tracker === "coal");
  assert.equal(botRings.length, 1);
  assert.ok(Array.isArray(botRings[0].sources) && botRings[0].sources.length === 2);
  assert.equal(botRings[0].source, "news");
  assert.deepEqual(botRings[0].sources.map((x) => x.name).sort(), ["news", "page"]);
  ok("v1.0.2 coalesce: two pollers in one tick produce one source.new with sources[]");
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
  await assert.rejects(S.runPoller(env, M_TH, thSch, thP, tTh + 1_200_000), /metric:/);
  stTh = JSON.parse(kv.get(`poll:${M_TH}:metric`));
  assert.match(stTh.err, /503|HTTP/);
  assert.equal(stTh.err_n, 2);
  web.down.delete("flaky-metric.example.org");
  ok("v1.0.2 threshold 2-strike: first failure keeps err null; second sets err");
}

{
  await R.setLastError(env, "first boom");
  await R.setLastError(env, "second boom");
  const [hs, hh] = await A({ op: "health" });
  assert.equal(hs, 200);
  assert.equal(hh.last_error.what, "second boom");
  assert.ok(Array.isArray(hh.last_errors) && hh.last_errors.length >= 2);
  assert.equal(hh.last_errors_count >= 2, true);
  ok("v1.0.2 error ring: last-errors buffer surfaced in admin health (keeps last_error for BC)");
}

console.log(`all ${n} schedule tests passed`);
