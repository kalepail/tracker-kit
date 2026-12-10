// Tail Slap schedules (v0.5): per-monitor run triggers and push pollers, run by the */10 cron.
//   sched:<monitor_id> = { tracker, trigger?: {hours, days?, tz?, minute?}, pollers?: [...] }   (admin ops sched_put|sched_get|sched_del)
// - trigger: POST /v1/monitors/{id}/trigger once per listed local hour (state trig:<mid>). This is how a 30d-frequency monitor gets
//   hourly-style runs at per-run cost only in the hours that matter (the old per-story Workers did the same).
//   A triggered run that never answers (no webhook within 2h) or a failed trigger rings relay.stale once.
// - pollers (cheap pre-filters, never content): feed (RSS/Atom title match), sec_edgar (new filings), price (Yahoo chart move vs the
//   last ring), x_profiles (vendored xpoll: X profile pages via Parallel Extract). On news they ring the route with
//   {type: "source.new", source: <poller name>, count}; the bot fetches and verifies the items itself (kit `source run`, or
//   `relay.py items` for x_profiles). No route yet: nothing rings, the count waits in KV (`pending`) and the next ring carries it.
// KV writes happen only on change (free plan: 1000 writes/day).
import { type Env, IDX_SCHED, RELAY_VERSION, delIndex, forward, pollerOnly, readIndex, setLastError, target } from "./relay";
import { runXPoll, type Rule } from "./xpoll";

export type Kind = "feed" | "sec_edgar" | "price" | "x_profiles";
export interface Trigger { hours: string; days?: string; tz?: string; minute?: number }
export interface Poller {
  name: string; kind: Kind; every_min?: number; min_gap_min?: number; hours?: string; days?: string; tz?: string;
  urls?: string[]; match?: string; exclude?: string; source_match?: string;            // feed (source_match: outlet allowlist; items with no outlet pass)
  cik?: string; forms?: string[]; user_agent?: string;                                   // sec_edgar
  symbol?: string; threshold_pct?: number;                                               // price
  rules?: Rule[]; max_age_min?: number; max_cands?: number; urgent_likes?: number; stale_min?: number; // x_profiles
}
export interface Sched { tracker: string; trigger?: Trigger | null; pollers?: Poller[]; at?: string }
interface Trig { slot: string; at: string; ok: boolean; err?: string }
interface PState { seen?: string[]; fseen?: string[]; ref?: number; last_ring?: number; pending?: number; err?: string | null; err_at?: string; last_price?: number;
  last_poll?: number; last_ok?: number }   // v0.5.2 liveness (ms): saved with any real change, else at most once per LIVE_MIN

export const TICK_MIN = 10;
const TRIGGER_STALE_H = 2;
const LIVE_MIN = 60;   // liveness-only KV writes per poller: at most one an hour (free plan: 1000 writes/day)
const UA = `Mozilla/5.0 (compatible; tail-slap/${RELAY_VERSION})`;
const KINDS = new Set<Kind>(["feed", "sec_edgar", "price", "x_profiles"]);
const NAME = /^[a-z0-9][a-z0-9_-]{0,39}$/;
const DAYS = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"];

// ---------- time ----------
const fmts = new Map<string, Intl.DateTimeFormat>();
export function local(ms: number, tz = "America/New_York") {
  let f = fmts.get(tz);
  if (!f) { f = new Intl.DateTimeFormat("en-US", { timeZone: tz, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", weekday: "short" }); fmts.set(tz, f); }
  const p: Record<string, string> = {}; for (const x of f.formatToParts(new Date(ms))) p[x.type] = x.value;
  return { date: `${p.year}-${p.month}-${p.day}`, hour: Number(p.hour) % 24, minute: Number(p.minute), dow: DAYS.indexOf(p.weekday.toLowerCase().slice(0, 3)) };
}
// "8" | "8-20" | "7,9,11" | "6-9,12" -> hours. Throws on junk (no silent defaults).
export function parseHours(raw: string): Set<number> {
  const out = new Set<number>();
  for (const part of String(raw).split(",").map((s) => s.trim()).filter(Boolean)) {
    const m = /^(\d{1,2})(?::00)?(?:-(\d{1,2})(?::00)?)?$/.exec(part); if (!m) throw new Error(`bad hours: ${raw}`);
    const a = Number(m[1]), b = m[2] === undefined ? a : Number(m[2]);
    if (a > 23 || b > 23 || a > b) throw new Error(`bad hours: ${raw}`);
    for (let h = a; h <= b; h++) out.add(h);
  }
  if (!out.size) throw new Error(`bad hours: ${raw}`);
  return out;
}
// "daily" | "weekdays" | "weekends" | "mon-fri" | "mon,wed,fri" (same words as the kit's active_hours.days)
export function parseDays(raw?: string): Set<number> {
  const r = String(raw ?? "daily").trim().toLowerCase();
  if (r === "daily" || r === "") return new Set([0, 1, 2, 3, 4, 5, 6]);
  if (r === "weekdays") return new Set([1, 2, 3, 4, 5]);
  if (r === "weekends") return new Set([0, 6]);
  const out = new Set<number>();
  for (const part of r.split(",").map((s) => s.trim())) {
    const [a, b] = part.split("-").map((d) => DAYS.indexOf(d.slice(0, 3)));
    if (a < 0 || (b !== undefined && b < 0) || (part.includes("-") && b === undefined)) throw new Error(`bad days: ${raw}`);
    if (b === undefined) out.add(a); else for (let d = a; ; d = (d + 1) % 7) { out.add(d); if (d === b) break; }
  }
  return out;
}
const inWindow = (now: number, hours?: string, days?: string, tz?: string) => {
  const l = local(now, tz); return (!hours || parseHours(hours).has(l.hour)) && parseDays(days).has(l.dow);
};

// ---------- validation (admin sched_put) ----------
export function validate(s: any): Sched {
  if (!s || typeof s !== "object") throw new Error("sched must be an object");
  const tracker = String(s.tracker ?? ""); if (!/^[a-z0-9][a-z0-9-]{0,63}$/.test(tracker)) throw new Error("tracker (slug) required");
  let trigger: Trigger | null = null;
  if (s.trigger) {
    const t = s.trigger; parseHours(t.hours); parseDays(t.days); local(0, t.tz ?? "America/New_York");
    const minute = t.minute === undefined ? 0 : Number(t.minute);
    if (!Number.isInteger(minute) || minute < 0 || minute > 59) throw new Error("trigger.minute 0-59");
    trigger = { hours: String(t.hours), days: t.days ? String(t.days) : undefined, tz: t.tz ? String(t.tz) : undefined, minute };
  }
  const pollers: Poller[] = [];
  const raw = s.pollers ?? []; if (!Array.isArray(raw) || raw.length > 8) throw new Error("pollers: list of at most 8");
  const names = new Set<string>();
  for (const p of raw) {
    if (!NAME.test(String(p?.name ?? ""))) throw new Error("poller name: lowercase a-z0-9_-");
    if (names.has(p.name)) throw new Error(`duplicate poller ${p.name}`); names.add(p.name);
    if (!KINDS.has(p.kind)) throw new Error(`poller ${p.name}: kind must be feed, sec_edgar, price or x_profiles`);
    const every = Number(p.every_min ?? TICK_MIN); if (!(every >= TICK_MIN && every <= 1440)) throw new Error(`poller ${p.name}: every_min ${TICK_MIN}-1440`);
    if (p.min_gap_min !== undefined && !(Number(p.min_gap_min) >= 0)) throw new Error(`poller ${p.name}: min_gap_min >= 0`);
    if (p.hours) parseHours(p.hours); parseDays(p.days); if (p.tz) local(0, p.tz);
    if (p.kind === "feed") {
      if (!Array.isArray(p.urls) || !p.urls.length || p.urls.length > 20) throw new Error(`poller ${p.name}: urls (1-20)`);
      for (const u of p.urls) if (new URL(u).protocol !== "https:") throw new Error(`poller ${p.name}: https urls only`);
      for (const k of ["match", "exclude", "source_match"]) if (p[k]) new RegExp(p[k], "i");
    }
    if (p.kind === "sec_edgar" && (!/^\d{1,10}$/.test(String(p.cik ?? "")) || !/\S+@\S+/.test(String(p.user_agent ?? ""))))
      throw new Error(`poller ${p.name}: cik and user_agent ("Name email@x") required (SEC fair-access rule)`);
    if (p.kind === "price" && (!/^[A-Z0-9.^=-]{1,15}$/.test(String(p.symbol ?? "")) || !(Number(p.threshold_pct) > 0)))
      throw new Error(`poller ${p.name}: symbol and threshold_pct > 0 required`);
    if (p.kind === "x_profiles" && (!Array.isArray(p.rules) || !p.rules.length || p.rules.some((r: any) => !Array.isArray(r?.h) || !r.h.length)))
      throw new Error(`poller ${p.name}: rules [{h:[handles], kw, keep, always, urgent, minLikes, every}] required`);
    pollers.push({ ...p, every_min: every });
  }
  if (!trigger && !pollers.length) throw new Error("nothing to schedule: give a trigger or pollers");
  return { tracker, trigger, pollers, at: new Date().toISOString() };
}

// ---------- KV helpers ----------
async function getJ<T>(env: Env, k: string): Promise<T | null> {
  const raw = await env.DEDUP.get(k); if (raw === null) return null;
  try { return JSON.parse(raw) as T; } catch { throw new Error(`corrupt ${k} in KV`); }
}
const putJ = (env: Env, k: string, v: unknown) => env.DEDUP.put(k, JSON.stringify(v));
export async function dropSched(env: Env, mid: string): Promise<boolean> {
  const raw = await env.DEDUP.get(`sched:${mid}`);
  const had = raw !== null;
  let sc: Sched | null = null;
  if (raw) { try { sc = JSON.parse(raw); } catch { sc = null; } }
  if (sc?.pollers?.length) {
    for (const p of sc.pollers) {
      await env.DEDUP.delete(`poll:${mid}:${p.name}`);
      await env.DEDUP.delete(`items:${mid}:${p.name}`);
      if (p.kind === "x_profiles") {
        const page = await env.DEDUP.list({ prefix: `xp:${mid}:${p.name}:` });
        for (const k of page.keys) await env.DEDUP.delete(k.name);
      }
    }
  } else {
    for (const pre of [`poll:${mid}:`, `items:${mid}:`, `xp:${mid}:`]) {
      const page = await env.DEDUP.list({ prefix: pre }); for (const k of page.keys) await env.DEDUP.delete(k.name);
    }
  }
  await env.DEDUP.delete(`sched:${mid}`); await env.DEDUP.delete(`trig:${mid}`);
  await delIndex(env, IDX_SCHED, mid);
  return had;
}

// ---------- doorbell ----------
async function ring(env: Env, mid: string, s: Sched, out: Record<string, unknown>): Promise<"rang" | "unrouted" | string> {
  const to = await target(env, mid); if (!to) return "unrouted";
  const err = await forward(to, { source: "tracker-relay", monitor_id: mid, tracker: s.tracker, at: new Date().toISOString(), ...out });
  if (err) { await setLastError(env, `${String(out.type)} doorbell: ${err}`); return err; }
  return "rang";
}

// ---------- trigger ----------
export async function runTrigger(env: Env, mid: string, s: Sched, now: number): Promise<string> {
  if (pollerOnly(env)) return "idle";
  const t = s.trigger!; const l = local(now, t.tz);
  if (!parseDays(t.days).has(l.dow) || !parseHours(t.hours).has(l.hour) || l.minute < (t.minute ?? 0)) return "idle";
  const slot = `${l.date}T${String(l.hour).padStart(2, "0")}`;
  const prev = await getJ<Trig>(env, `trig:${mid}`);
  if (prev?.slot === slot) return "done";
  let ok = false, err: string | undefined;
  if (!env.PARALLEL_API_KEY) err = "PARALLEL_API_KEY not set (relay.py secrets)";
  else {
    try {
      const r = await fetch(`https://api.parallel.ai/v1/monitors/${mid}/trigger`, { method: "POST", signal: AbortSignal.timeout(15000),
        headers: { "x-api-key": env.PARALLEL_API_KEY, "content-type": "application/json" }, body: "{}" });
      ok = r.ok; if (!r.ok) err = `trigger HTTP ${r.status}`;
    } catch (e: any) { err = `trigger unreachable: ${e?.name ?? "error"}`; }
  }
  // a failed slot is retried on the next tick (slot not recorded as done) for up to the end of the hour
  if (!ok && prev?.slot !== slot) {
    await putJ(env, `trig:${mid}`, { slot: prev?.slot ?? "", at: prev?.at ?? "", ok: prev?.ok ?? false, err, err_slot: slot, err_at: new Date(now).toISOString() });
    await setLastError(env, `trigger ${mid}: ${err}`);
    if (l.minute >= 50) { // last tick of the hour: give up on this slot and tell the owner once
      await putJ(env, `trig:${mid}`, { slot, at: new Date(now).toISOString(), ok: false, err });
      await staleRing(env, mid, s, `scheduled run trigger for ${slot} failed: ${err}`, `trigerr:${slot}`);
    }
    return `error: ${err}`;
  }
  await putJ(env, `trig:${mid}`, { slot, at: new Date(now).toISOString(), ok: true });
  return "triggered";
}
async function staleRing(env: Env, mid: string, s: Sched, why: string, flag: string) {
  if ((await env.DEDUP.get(`stale:${mid}`)) === flag) return;
  const r = await ring(env, mid, s, { type: "relay.stale", case: why, freq_h: null });
  if (r === "rang") await env.DEDUP.put(`stale:${mid}`, flag);
}
// A triggered run must answer (any webhook) within 2h. Flag = the trigger time, so the heartbeat's "recovered" check works.
export async function triggerStale(env: Env, mid: string, s: Sched, now: number): Promise<boolean> {
  if (pollerOnly(env)) return false;
  const t = await getJ<Trig>(env, `trig:${mid}`); if (!t?.ok || !t.at) return false;
  if (now - Date.parse(t.at) < TRIGGER_STALE_H * 3_600_000) return false;
  const seen = await getJ<{ last_at: string }>(env, `seen:${mid}`); if (!seen) return false; // not hooked yet: nothing to compare
  if (Date.parse(seen.last_at) >= Date.parse(t.at)) return false;
  await staleRing(env, mid, s, `run triggered at ${t.at} has not answered in ${TRIGGER_STALE_H}h`, t.at);
  return true;
}

// ---------- pollers ----------
const ent = (s: string) => s.replace(/<!\[CDATA\[([\s\S]*?)\]\]>/g, "$1").replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">")
  .replace(/&quot;/g, '"').replace(/&#39;|&apos;/g, "'").replace(/&#(\d+);/g, (_, n) => String.fromCharCode(Number(n))).trim();
// one story = one key: aggregator redirect links (Bing apiclick ...&url=<real>&c=<per-fetch>) unwrap to the real URL, utm_* dropped
export function canonUrl(id: string): string {
  try {
    const u = new URL(id); const inner = u.searchParams.get("url") || u.searchParams.get("u");
    if (inner && /^https?:\/\//i.test(inner)) return canonUrl(inner);
    for (const k of [...u.searchParams.keys()]) if (/^utm_/i.test(k)) u.searchParams.delete(k);
    u.hash = ""; return u.toString();
  } catch { return id; }
}
export const titleKey = (t: string) => "t:" + t.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();
export function feedItems(xml: string): { id: string; title: string; source: string }[] {
  const out: { id: string; title: string; source: string }[] = [];
  for (const m of xml.matchAll(/<(item|entry)\b[\s\S]*?<\/\1>/gi)) {
    const b = m[0]; const tag = (t: string) => ent(b.match(new RegExp(`<${t}\\b[^>]*>([\\s\\S]*?)</${t}>`, "i"))?.[1] ?? "");
    let link = tag("link");
    if (!link) {
      const links = [...b.matchAll(/<link\b([^>]*)>/gi)].map((x) => {
        const a = x[1];
        return {
          href: a.match(/\bhref=["']([^"']+)["']/i)?.[1] ?? "",
          rel: (a.match(/\brel=["']([^"']+)["']/i)?.[1] ?? "alternate").toLowerCase(),
          type: (a.match(/\btype=["']([^"']+)["']/i)?.[1] ?? "").toLowerCase(),
        };
      }).filter((l) => l.href);
      link = (links.find((l) => l.rel === "alternate" && (!l.type || l.type.includes("html")))
        ?? links.find((l) => l.rel === "alternate")
        ?? links[0])?.href ?? "";
    }
    const id = tag("guid") || tag("id") || link; const title = tag("title");
    if (id && title) out.push({ id: canonUrl(ent(id)).slice(0, 300), title, source: tag("source") || tag("News:Source") });
  }
  return out;
}
async function getText(url: string, ua = UA): Promise<string> {
  for (let attempt = 0; ; attempt++) {
    let r: Response | undefined, err: unknown;
    try {
      r = await fetch(url, { headers: { "user-agent": ua, accept: "*/*" }, signal: AbortSignal.timeout(12000) });
      if (r.ok) return await r.text();
    } catch (e) {
      err = e;
    }
    if ((r && !r.ok && r.status < 500) || attempt === 1) throw err ?? new Error(`${new URL(url).host} HTTP ${r!.status}`);
    await new Promise((res) => setTimeout(res, 350));
  }
}
// returns new item count (0 on the seeding run) and the state to keep
async function pollFeed(p: Poller, st: PState): Promise<{ n: number; seen: string[]; errs: string[] }> {
  const m = p.match ? new RegExp(p.match, "i") : null, x = p.exclude ? new RegExp(p.exclude, "i") : null, sm = p.source_match ? new RegExp(p.source_match, "i") : null;
  const oldList = st.fseen ?? [];
  const seen = new Set(oldList); const first = st.fseen === undefined; let n = 0; const errs: string[] = [];   // fseen (v0.5 keys); a legacy seen list reseeds once
  const curKeys: string[] = []; const curSet = new Set<string>();
  const addCur = (k: string) => { if (!curSet.has(k)) { curSet.add(k); curKeys.push(k); } };
  const res = await Promise.allSettled(p.urls!.map((u) => getText(u)));
  res.forEach((r, i) => {
    if (r.status === "rejected") { errs.push(String(r.reason?.message ?? r.reason)); return; }
    for (const it of feedItems(r.value)) {
      if ((m && !m.test(it.title)) || (x && x.test(it.title)) || (sm && it.source && !sm.test(it.source))) continue;
      const tk = titleKey(it.title);   // the same headline behind different links across queries is one item
      addCur(it.id); addCur(tk);
      if (!seen.has(it.id) && !seen.has(tk)) { if (!first) n++; }
      seen.add(it.id); seen.add(tk);
    }
    void i;
  });
  if (errs.length === p.urls!.length) throw new Error(errs.join("; "));
  if (!curKeys.length) return { n, seen: oldList, errs };
  const cap = Math.min(20000, Math.max(800, errs.length ? oldList.length + curKeys.length : curKeys.length + 200));
  const oldOnly = oldList.filter((k) => !curSet.has(k));
  const keepOld = Math.max(0, cap - curKeys.length);
  return { n, seen: [...(keepOld ? oldOnly.slice(-keepOld) : []), ...curKeys.slice(0, cap)], errs };
}
async function pollSec(p: Poller, st: PState): Promise<{ n: number; seen: string[] }> {
  const cik = String(p.cik).padStart(10, "0");
  const d: any = JSON.parse(await getText(`https://data.sec.gov/submissions/CIK${cik}.json`, p.user_agent));
  const r = d?.filings?.recent; if (!r?.accessionNumber) throw new Error("sec: unexpected response");
  const forms = (p.forms ?? []).map((f) => f.toUpperCase());
  const seen = new Set(st.seen ?? []); const first = st.seen === undefined; let n = 0;
  for (let i = 0; i < Math.min(r.accessionNumber.length, 40); i++) {
    const f = String(r.form[i]).toUpperCase();
    if (forms.length && !forms.some((w) => f === w || f.startsWith(w + "/") || (w.endsWith("*") && f.startsWith(w.slice(0, -1))))) continue;
    if (!seen.has(r.accessionNumber[i])) { seen.add(r.accessionNumber[i]); if (!first) n++; }
  }
  return { n, seen: [...seen].slice(-200) };
}
export async function quote(symbol: string): Promise<{ price: number; prev: number }> {
  const d: any = JSON.parse(await getText(`https://query1.finance.yahoo.com/v8/finance/chart/${encodeURIComponent(symbol)}?interval=5m&range=1d&includePrePost=true`));
  const res = d?.chart?.result?.[0]; const meta = res?.meta;
  const closes: number[] = (res?.indicators?.quote?.[0]?.close ?? []).filter((v: any) => typeof v === "number");
  const price = closes.length ? closes[closes.length - 1] : Number(meta?.regularMarketPrice);
  const prev = Number(meta?.chartPreviousClose ?? meta?.previousClose);
  if (!(price > 0) || !(prev > 0)) throw new Error("yahoo: no price");
  return { price, prev };
}

export async function runPoller(env: Env, mid: string, s: Sched, p: Poller, now: number): Promise<string> {
  if (!inWindow(now, p.hours, p.days, p.tz)) return "idle";
  const every = p.every_min ?? TICK_MIN; const epochMin = Math.floor(now / 60000);
  const key = `poll:${mid}:${p.name}`; const st = (await getJ<PState>(env, key)) ?? {};
  const gapOk = () => now - (st.last_ring ?? 0) >= (p.min_gap_min ?? 0) * 60000;
  const due = epochMin % every < TICK_MIN;
  if (!due) { // not due to fetch, but a held count may now be past its gap
    if (st.pending && gapOk()) return flush(env, mid, s, p, st, key, now, {}, false);
    return "not-due";
  }
  const savedPoll = st.last_poll ?? 0; const core = (x: PState) => JSON.stringify({ ...x, last_poll: undefined, last_ok: undefined });
  const liveDue = () => now - savedPoll >= LIVE_MIN * 60000;
  if (p.kind === "x_profiles") {
    let r: string;
    try { r = await runX(env, mid, s, p, now); }
    catch (e: any) {
      const msg = String(e?.message ?? e).slice(0, 200);
      if (st.err !== msg || liveDue()) { st.err = msg; st.err_at = new Date(now).toISOString(); st.last_poll = now; await putJ(env, key, st); }
      throw new Error(`${p.name}: ${msg}`);
    }
    const cur = (await getJ<PState>(env, key)) ?? {}; cur.last_poll = now; cur.last_ok = now; cur.err = null;
    if (/rang/.test(r)) { cur.last_ring = now; cur.pending = 0; }
    else if (/unrouted/.test(r)) { cur.pending = 1; }
    if (/rang|unrouted/.test(r) || now - (st.last_poll ?? 0) >= LIVE_MIN * 60000) await putJ(env, key, cur);
    return r;
  }
  const before = core(st);
  try {
    let n = 0; let extra: Record<string, unknown> = {};
    if (p.kind === "feed") { const r = await pollFeed(p, st); n = r.n; if (n || st.fseen === undefined) { st.fseen = r.seen; delete st.seen; } if (r.errs.length) extra.partial_errors = r.errs.length; }
    else if (p.kind === "sec_edgar") { const r = await pollSec(p, st); n = r.n; if (n || st.seen === undefined) st.seen = r.seen; }
    else {
      const q = await quote(p.symbol!); if (st.ref === undefined) st.ref = q.prev;
      const move = q.price / st.ref - 1;
      if (Math.abs(move) * 100 >= p.threshold_pct!) { n = 1; extra = { symbol: p.symbol, price: q.price, ref: st.ref, move_pct: Math.round(move * 10000) / 100, prev_close: q.prev }; st.ref = q.price; }
    }
    if (st.err) { st.err = null; }
    st.last_poll = now; st.last_ok = now;
    if (n) st.pending = (st.pending ?? 0) + n;
    // v0.5.2: a count held by min_gap rings on the first due tick past the gap too, not only when new items arrive
    if (st.pending && gapOk()) return flush(env, mid, s, p, st, key, now, extra, core(st) !== before || liveDue());   // unrouted + nothing new: no write
    if (core(st) !== before || liveDue()) await putJ(env, key, st);
    return n ? `held ${st.pending}` : st.pending ? `held ${st.pending}` : "none";
  } catch (e: any) {
    const msg = String(e?.message ?? e).slice(0, 200); st.last_poll = now;
    if (st.err !== msg || liveDue()) { st.err = msg; st.err_at = new Date(now).toISOString(); await putJ(env, key, st); }
    throw new Error(`${p.name}: ${msg}`);
  }
}
// persist=false: nothing changed unless it rang (an unrouted story must not cost a KV write every tick)
async function flush(env: Env, mid: string, s: Sched, p: Poller, st: PState, key: string, now: number, extra: Record<string, unknown>, persist = true): Promise<string> {
  const r = await ring(env, mid, s, { type: "source.new", source: p.name, kind: p.kind, count: st.pending, ...extra });
  if (r === "rang") { st.pending = 0; st.last_ring = now; }
  if (persist || r === "rang") await putJ(env, key, st);
  return r === "rang" ? `rang ${p.name}` : r === "unrouted" ? `unrouted (held ${st.pending})` : `ring failed: ${r}`;
}
// x_profiles: the vendored xpoll with its keys under xp:<mid>:<name>: and a send() that stores the candidate list for `items`.
async function runX(env: Env, mid: string, s: Sched, p: Poller, now: number): Promise<string> {
  const pre = `xp:${mid}:${p.name}:`;
  const kv = { get: (k: string) => env.DEDUP.get(pre + k), put: async (k: string, v: string, o?: any) => { if (k !== "lastXSweep") await env.DEDUP.put(pre + k, v, o); } } as unknown as KVNamespace;
  let rang = "none";
  const r = await runXPoll({ kv, apiKey: env.PARALLEL_API_KEY, now, rules: p.rules!, hoursOk: true, dry: false,
    minGapMin: p.min_gap_min ?? 120, maxAgeMin: p.max_age_min ?? 240, maxCands: p.max_cands ?? 10, urgentLikes: p.urgent_likes ?? 1500,
    staleMin: p.stale_min ?? 360, defaultEveryMin: p.every_min ?? 60,
    send: async (subject, text) => {
      const ik = `items:${mid}:${p.name}`; const prev = (await getJ<{ batches: { text?: string }[] }>(env, ik)) ?? { batches: [] };
      if (prev.batches[prev.batches.length - 1]?.text !== text) {
        prev.batches = [...prev.batches, { at: new Date(now).toISOString(), subject, text }].slice(-6); await putJ(env, ik, prev);
      }
      const res = await ring(env, mid, s, { type: "source.new", source: p.name, kind: "x_profiles", count: prev.batches.length });
      if (res !== "rang" && res !== "unrouted") throw new Error(res); // xpoll keeps the candidates and retries
      rang = res;
    } });
  return `x ${String(r.action)}${rang !== "none" ? " " + rang : ""}`;
}

// ---------- cron entry (v0.6.0 H4: reads idx:sched -> 0 KV list() ops per 10-min tick) ----------
export async function runSchedules(env: Env, now = Date.now()): Promise<{ scheds: number; did: Record<string, string[]>; errors: string[] }> {
  const out = { scheds: 0, did: {} as Record<string, string[]>, errors: [] as string[] };
  const mids = await readIndex(env, IDX_SCHED, "sched:");
  for (const mid of mids) {
    let s: Sched | null;
    try { s = await getJ<Sched>(env, `sched:${mid}`); }
    catch (e: any) { out.errors.push(String(e.message)); continue; }
    if (!s) continue;
    out.scheds++; const did: string[] = (out.did[mid] = []);
    const jobs: Promise<string>[] = [];
    if (s.trigger && !pollerOnly(env)) jobs.push(runTrigger(env, mid, s, now).then((r) => `trigger ${r}`), triggerStale(env, mid, s, now).then((r) => (r ? "stale rang" : "")));
    for (const p of s.pollers ?? []) jobs.push(runPoller(env, mid, s, p, now));
    for (const r of await Promise.allSettled(jobs)) {
      if (r.status === "fulfilled") { if (r.value && !/^(idle|not-due|none|done|trigger idle|trigger done)$/.test(r.value)) did.push(r.value); }
      else { const m = `${mid}: ${String(r.reason?.message ?? r.reason)}`; out.errors.push(m); await setLastError(env, m); }
    }
    if (!did.length) delete out.did[mid];
  }
  return out;
}

const isoOr = (ms?: number) => (ms ? new Date(ms).toISOString() : null);
// Times only (no URLs, items or rules). last_poll/last_ok are saved at most hourly when nothing else changed.
export function liveness(st: PState | null) {
  return { last_poll: isoOr(st?.last_poll), last_ok: isoOr(st?.last_ok), last_ring: isoOr(st?.last_ring), pending: st?.pending ?? 0, err: st?.err ?? null };
}
// For authenticated admin health (v0.6.0): uses idx:sched -> 0 KV list() ops in steady state.
export async function schedHealth(env: Env, rescan = false): Promise<Record<string, unknown>> {
  const res: Record<string, unknown> = {};
  const mids = await readIndex(env, IDX_SCHED, "sched:", rescan);
  for (const mid of mids) {
    const s = await getJ<Sched>(env, `sched:${mid}`); if (!s) continue;
    const t = await getJ<Trig & { err_slot?: string }>(env, `trig:${mid}`);
    const errs: Record<string, string> = {};
    const live: Record<string, unknown> = {};
    for (const p of s.pollers ?? []) { const st = await getJ<PState>(env, `poll:${mid}:${p.name}`); if (st?.err) errs[p.name] = st.err; live[p.name] = liveness(st); }
    res[mid] = { trigger: s.trigger ? { hours: s.trigger.hours, last_slot: t?.slot ?? null, ok: t?.ok ?? null, err: t?.err ?? null } : null,
      pollers: (s.pollers ?? []).map((p) => `${p.name}:${p.kind}`), poller_errors: errs, poller_live: live };
  }
  return res;
}
