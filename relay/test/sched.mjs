// v0.5 schedules: run triggers, push pollers (feed, sec_edgar, price, x_profiles), trigger stale, admin ops. Offline, own fetch mock.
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
const calls = []; const web = { trigger: 200, feed: {}, sec: null, price: null, extract: null, routine: 200, down: new Set(), flakyOnce: new Set(), bodyTimeoutOnce: new Set() };
globalThis.fetch = async (u, init = {}) => {
  u = String(u); const host = new URL(u).host; calls.push({ url: u, init });
  if (web.flakyOnce.delete(host)) throw new DOMException("The operation was aborted due to timeout", "TimeoutError");
  if (web.down.has(host)) return new Response("x", { status: 503 });
  if (web.bodyTimeoutOnce.delete(host)) {
    return { ok: true, status: 200, text: async () => { throw new DOMException("body read timeout", "TimeoutError"); } };
  }
  if (u.includes("/v1/monitors/") && u.endsWith("/trigger")) return new Response("{}", { status: web.trigger });
  if (u.startsWith("https://api.parallel.ai/v1/extract")) return new Response(JSON.stringify(web.extract(JSON.parse(init.body).urls)), { status: 200 });
  if (host === "data.sec.gov") return new Response(JSON.stringify(web.sec), { status: 200 });
  if (host === "query1.finance.yahoo.com") return new Response(JSON.stringify(web.price), { status: 200 });
  if (web.feed[u] !== undefined) return new Response(web.feed[u], { status: 200 });
  if (host.endsWith(".test")) return new Response("{}", { status: web.routine });
  return new Response("nope", { status: 404 });
};
const ADMIN = "rk_" + "a".repeat(40);
const env = { DEDUP, PARALLEL_WEBHOOK_SECRET: "whsec_" + Buffer.from("k".repeat(24)).toString("base64"), RELAY_ADMIN_KEY: ADMIN, PARALLEL_API_KEY: "pk_test_not_real" };
const A = (body, e = env) => worker.fetch(new Request("https://relay.test/admin/routes", { method: "POST", body: JSON.stringify(body), headers: { authorization: `Bearer ${ADMIN}` } }), e).then(async (r) => [r.status, await r.json()]);
const ET = (iso) => Date.parse(iso + "-05:00"); // December: ET = UTC-5
const rings = () => calls.filter((c) => c.url.startsWith("https://bot.test/")).map((c) => JSON.parse(c.init.body));
const M = "monitor_s1";

// --- validation
assert.throws(() => S.validate({ tracker: "x", trigger: { hours: "25" } }), /bad hours/);
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "f", kind: "sec_edgar", cik: "1045810" }] }), /user_agent/);
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "f", kind: "rss" }] }), /kind/);
assert.throws(() => S.validate({ tracker: "x" }), /nothing to schedule/);
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "f", kind: "feed", urls: ["http://a.test/x"] }] }), /https/);
assert.throws(() => S.validate({ tracker: "x", pollers: [{ name: "f", kind: "price", symbol: "NVDA", threshold_pct: 5, every_min: 5 }] }), /every_min/);
assert.deepEqual([...S.parseHours("7,9,11-12")], [7, 9, 11, 12]); assert.deepEqual([...S.parseDays("mon-fri")], [1, 2, 3, 4, 5]); assert.deepEqual([...S.parseDays("fri-mon")].sort(), [0, 1, 5, 6]);
ok("schedule validation rejects junk hours, missing SEC user agent, unknown kinds, empty schedules, http feeds, sub-tick polls");

// --- admin
const sched = { tracker: "story-s", trigger: { hours: "8,10", minute: 0 }, pollers: [
  { name: "news", kind: "feed", urls: ["https://feeds.test/a", "https://feeds.test/b"], match: "\\bnvidia\\b", exclude: "\\?$", source_match: "reuters|bloomberg", min_gap_min: 30 },
  { name: "edgar", kind: "sec_edgar", cik: "1045810", forms: ["8-K", "10-Q", "NT 10-Q"], user_agent: "Owner test owner@example.com" },
  { name: "px", kind: "price", symbol: "NVDA", threshold_pct: 5, hours: "4-19", days: "weekdays" }] };
let [s, b] = await A({ op: "sched_put", monitor_id: M, sched }, { ...env, PARALLEL_API_KEY: undefined }); assert.equal(s, 409); assert.match(b.error, /PARALLEL_API_KEY/); ok("trigger without the PARALLEL_API_KEY relay secret -> 409");
[s, b] = await A({ op: "sched_put", monitor_id: M, sched: { ...sched, trigger: { hours: "nope" } } }); assert.equal(s, 400); ok("bad schedule -> 400 with the reason");
[s, b] = await A({ op: "sched_put", monitor_id: M, sched }); assert.equal(s, 200); assert.deepEqual(b.pollers, ["news", "edgar", "px"]); assert.equal(b.replaced, false); ok("sched_put stores trigger and pollers");
[s, b] = await A({ op: "sched_get", monitor_id: M }); assert.equal(b.exists, true); assert.equal(b.sched.pollers[1].user_agent, "Owner test owner@example.com"); ok("sched_get returns the schedule (owner-only endpoint)");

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
web.feed["https://feeds.test/a"] = rss([["a1", "Nvidia probe widens", "Reuters"]]); web.feed["https://feeds.test/b"] = rss([["b1", "Nvidia earnings", "Bloomberg"]]);
const P = (name) => sched.pollers.find((p) => p.name === name);
const t0 = ET("2026-12-10T11:00:30"); calls.length = 0;
assert.equal(await S.runPoller(env, M, sched, P("news"), t0), "none"); assert.equal(rings().length, 0); ok("feed first run seeds silently");
web.feed["https://feeds.test/a"] = rss([["a1", "Nvidia probe widens", "Reuters"], ["a2", "Nvidia CEO named", "Reuters"], ["a3", "Is Nvidia a buy?", "Reuters"], ["a4", "AMD news", "Reuters"], ["a5", "Nvidia blog", "Motley Fool"], ["a6", "Nvidia files 8-K", ""]]);
assert.equal(await S.runPoller(env, M, sched, P("news"), t0 + 600_000), "rang news");
let last = rings().at(-1); assert.equal(last.type, "source.new"); assert.equal(last.source, "news"); assert.equal(last.count, 2); assert.equal(last.tracker, "story-s"); assert.ok(!JSON.stringify(last).includes("CEO named"));
ok("new matching items ring source.new with a count only (exclude, match, source_match applied; no-outlet items pass; no content)");
web.feed["https://feeds.test/b"] = rss([["b1", "Nvidia earnings", "Bloomberg"], ["b2", "Nvidia export license", "Bloomberg"]]);
assert.equal(await S.runPoller(env, M, sched, P("news"), t0 + 1_200_000), "held 1"); assert.equal(rings().length, 1); ok("inside min_gap: held, no ring");
puts = 0; assert.equal(await S.runPoller(env, M, sched, { ...P("news"), every_min: 60 }, ET("2026-12-10T11:41:00")), "rang news"); assert.equal(rings().at(-1).count, 1);
ok("held count rings on a later tick once the gap has passed (even when the feed is not due)");
// v0.5.2: a 10-minute poller (every tick due) rings a held count once the gap passes, with no new items
{ const M6 = "monitor_s6"; const p6 = { name: "news", kind: "feed", urls: ["https://feeds.test/h"], match: "nvidia", every_min: 10, min_gap_min: 30 };
  const s6 = { tracker: "story-h", pollers: [p6] }; await A({ op: "put", monitor_id: M6, url: "https://bot.test/hook6", key: "sk_bot_xxxxxx", tracker: "story-h" });
  const h0 = ET("2026-12-10T14:00:30"); web.feed["https://feeds.test/h"] = rss([["h1", "Nvidia one", "Reuters"]]);
  assert.equal(await S.runPoller(env, M6, s6, p6, h0), "none");
  web.feed["https://feeds.test/h"] = rss([["h1", "Nvidia one", "Reuters"], ["h2", "Nvidia two", "Reuters"]]);
  assert.equal(await S.runPoller(env, M6, s6, p6, h0 + 600_000), "rang news");
  web.feed["https://feeds.test/h"] = rss([["h1", "Nvidia one", "Reuters"], ["h2", "Nvidia two", "Reuters"], ["h3", "Nvidia three", "Reuters"]]);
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

// --- sec_edgar
const filings = (rows) => ({ filings: { recent: { accessionNumber: rows.map((x) => x[0]), form: rows.map((x) => x[1]) } } });
web.sec = filings([["0001-1", "4"], ["0001-2", "10-Q"]]); calls.length = 0;
assert.equal(await S.runPoller(env, M, sched, P("edgar"), t0), "none"); assert.equal(calls[0].init.headers["user-agent"], "Owner test owner@example.com"); ok("EDGAR seeds and sends the configured User-Agent");
web.sec = filings([["0001-4", "4"], ["0001-3", "NT 10-Q"], ["0001-1", "4"], ["0001-2", "10-Q"]]);
assert.equal(await S.runPoller(env, M, sched, P("edgar"), t0 + 600_000), "rang edgar"); assert.equal(rings().at(-1).count, 1); ok("new NT 10-Q rings; Form 4 ignored by the forms filter");

// --- price
const chart = (prev, ...closes) => ({ chart: { result: [{ meta: { chartPreviousClose: prev, regularMarketPrice: closes.at(-1) }, indicators: { quote: [{ close: [...closes, null] }] } }] } });
const wk = ET("2026-12-10T10:00:30"); // Thursday
web.price = chart(100, 103); assert.equal(await S.runPoller(env, M, sched, P("px"), wk), "none"); ok("3% move under a 5% threshold: quiet");
web.price = chart(100, 103, 94.5); assert.equal(await S.runPoller(env, M, sched, P("px"), wk + 600_000), "rang px");
last = rings().at(-1); assert.equal(last.move_pct, -5.5); assert.equal(last.ref, 100); assert.equal(last.price, 94.5); ok("-5.5% vs prior close rings with price, ref and move");
web.price = chart(100, 96); assert.equal(await S.runPoller(env, M, sched, P("px"), wk + 1_200_000), "none"); ok("ref moves to the rung price: a 1.6% bounce is quiet");
assert.equal(await S.runPoller(env, M, sched, P("px"), ET("2026-12-12T10:00:30")), "idle"); ok("weekday-only poller idles on Saturday");

// --- unrouted: count held, no KV write per tick
const M2 = "monitor_s2"; const sch2 = { tracker: "story-u", pollers: [{ name: "news", kind: "feed", urls: ["https://feeds.test/a"], match: "nvidia" }] };
web.feed["https://feeds.test/a"] = rss([["u1", "Nvidia one", "Reuters"]]); await S.runPoller(env, M2, sch2, sch2.pollers[0], t0);
web.feed["https://feeds.test/a"] = rss([["u1", "Nvidia one", "Reuters"], ["u2", "Nvidia two", "Reuters"]]);
assert.match(await S.runPoller(env, M2, sch2, sch2.pollers[0], t0 + 600_000), /unrouted \(held 1\)/);
puts = 0; await S.runPoller(env, M2, sch2, { ...sch2.pollers[0], every_min: 60 }, ET("2026-12-10T11:21:00")); assert.equal(puts, 0); ok("no route: count held in KV, and held ticks cost no KV writes");

// --- Bing-style redirect links: per-fetch params change, the story does not
const bing = (items) => `<rss><channel>${items.map(([u, t, c]) => `<item><title>${t}</title><link>https://www.bing.com/news/apiclick.aspx?ref=FexRss&amp;url=${encodeURIComponent(u)}&amp;c=${c}</link></item>`).join("")}</channel></rss>`;
assert.equal(S.canonUrl("https://www.bing.com/news/apiclick.aspx?ref=FexRss&url=https%3a%2f%2fwww.reuters.com%2fx%3futm_source%3drss&c=1"), "https://www.reuters.com/x");
const M5 = "monitor_s5"; const sch5 = { tracker: "story-b", pollers: [{ name: "news", kind: "feed", urls: ["https://feeds.test/bing1", "https://feeds.test/bing2"] }] };
web.feed["https://feeds.test/bing1"] = bing([["https://r.test/1", "Nvidia story", 1]]); web.feed["https://feeds.test/bing2"] = bing([["https://r.test/2", "Other", 2]]);
await S.runPoller(env, M5, sch5, sch5.pollers[0], t0);
web.feed["https://feeds.test/bing1"] = bing([["https://r.test/1", "Nvidia story", 7]]); web.feed["https://feeds.test/bing2"] = bing([["https://r.test/9", "Nvidia  story!", 8], ["https://r.test/2", "Other", 9]]);
assert.equal(await S.runPoller(env, M5, sch5, sch5.pollers[0], t0 + 600_000), "none");
kv.set(`poll:${M5}:news`, JSON.stringify({ seen: ["legacy"] })); assert.equal(await S.runPoller(env, M5, sch5, sch5.pollers[0], t0 + 1_200_000), "none");
ok("feed keys unwrap redirect links and match headlines, so a re-fetch or a second query is not news; a legacy seen list reseeds silently");

// --- x_profiles (vendored xpoll)
const SNOW = 1288834974657n; const idAt = (ms) => String((BigInt(ms) - SNOW) << 22n);
const post = (h, ms, text, likes) => `\n* [](https://x.com/${h}/status/${idAt(ms)})\n  \n  [@${h}](https://x.com/${h})\n  \n  [3m](https://x.com/${h}/status/${idAt(ms)})\n  \n  ${text}\n  \n  1\n  \n  2\n  \n  ${likes}\n  \n  999\n`;
const xt = ET("2026-12-10T12:00:30"); let page = { FarsideUK: post("FarsideUK", xt - 30 * 60000, "old total", 5) };
web.extract = (urls) => ({ results: urls.map((u) => ({ url: u, full_content: page[u.split("x.com/")[1]] ?? "" })), errors: [] });
const xs = { tracker: "story-s", pollers: [{ name: "x", kind: "x_profiles", every_min: 60, min_gap_min: 0, rules: [{ h: ["FarsideUK"], kw: ["TOTAL NET FLOW"], keep: ["FarsideUK"] }] }] };
assert.match(await S.runPoller(env, M, xs, xs.pollers[0], xt), /^x none/); ok("x_profiles seeds without ringing");
page = { FarsideUK: post("FarsideUK", xt + 50 * 60000, "Bitcoin ETF TOTAL NET FLOW -420m", 80) + page.FarsideUK };
assert.match(await S.runPoller(env, M, xs, xs.pollers[0], xt + 3_600_000), /^x sent rang/); last = rings().at(-1); assert.equal(last.kind, "x_profiles"); assert.ok(!JSON.stringify(last).includes("420m"));
[s, b] = await A({ op: "items", monitor_id: M, source: "x" }); assert.equal(b.untrusted, true); assert.match(b.batches[0].text, /TOTAL NET FLOW -420m/);
[s, b] = await A({ op: "items", monitor_id: M, source: "x", clear: true }); assert.equal(b.cleared, true); [s, b] = await A({ op: "items", monitor_id: M, source: "x" }); assert.equal(b.batches.length, 0);
assert.ok([...kv.keys()].some((k) => k.startsWith(`xp:${M}:x:`)) && !kv.has("xp-state")); ok("x_profiles candidate rings (no text), items returns then clears it; xpoll state is per monitor");

// --- health (minimal public vs full authenticated admin), retire
lists = 0;
const pubH = await (await worker.fetch(new Request("https://relay.test/health"), env)).json();
assert.equal(pubH.version, R.RELAY_VERSION); assert.equal(pubH.ok, true); assert.equal(pubH.schedules, undefined); assert.equal(lists, 0);
ok("public /health exposes no schedules or pollers and uses 0 KV list ops");
const [ahs, h] = await A({ op: "health" });
assert.equal(ahs, 200); assert.equal(h.version, R.RELAY_VERSION); assert.equal(h.triggers_ready, true); assert.ok(h.schedules[M]); assert.equal(lists, 0); const hj = JSON.stringify(h);
assert.ok(!hj.includes("feeds.test") && !hj.includes("example.com") && !hj.includes("pk_test")); ok("authenticated admin health lists schedules and trigger state (0 KV list ops), never URLs, user agents or keys");
[s, b] = await A({ op: "del", monitor_id: M }); assert.equal(s, 200);
assert.ok(![...kv.keys()].some((k) => k.includes(M) && !k.startsWith("gone:"))); ok("route del (story retired) drops its schedule, poller state and items too");
[s, b] = await A({ op: "sched_put", monitor_id: M, sched }); assert.equal(s, 409); ok("no schedule for a retired monitor until its route is put back");

// --- cron entry: both jobs run; a poller error is loud but doesn't stop the others
await A({ op: "sched_put", monitor_id: "monitor_s3", sched: { tracker: "story-3", trigger: { hours: "13" }, pollers: [{ name: "bad", kind: "feed", urls: ["https://down.test/x"], match: "a" }] } });
web.down.add("down.test"); calls.length = 0;
await assert.rejects(worker.scheduled({ scheduledTime: ET("2026-12-10T13:00:00") }, env, {}), /schedules: monitor_s3: bad: .*503/);
assert.equal(trig().length, 1); ok("scheduled(): poller failure throws (Worker errors) after the trigger still fired");

// --- transient Yahoo Finance timeout recovers cleanly on 1 retry; 404 is NOT retried; 200 body timeout retries once (v0.6.1)
web.price = { chart: { result: [{ meta: { regularMarketPrice: 142.5, chartPreviousClose: 140.0 }, indicators: { quote: [{ close: [142.5] }] } }] } };
web.flakyOnce.add("query1.finance.yahoo.com");
const q = await S.quote("NVDA");
assert.equal(q.price, 142.5); assert.equal(q.prev, 140.0);
ok("quote(): single transient timeout retries once and succeeds");

calls.length = 0;
web.bodyTimeoutOnce.add("query1.finance.yahoo.com");
const q2 = await S.quote("NVDA");
assert.equal(q2.price, 142.5); assert.equal(calls.length, 2);
ok("quote(): 200 response body timeout retries once and succeeds");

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

console.log(`all ${n} schedule tests passed`);
