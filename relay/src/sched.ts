// Tail Slap schedules: per-story run triggers and generic push pollers, run by the */10 cron.
//   sched:<route_id> = { tracker, trigger?: {hours, days?, tz?, minute?}, pollers?: [...] }   (admin ops sched_put|sched_get|sched_del)
// - trigger: POST /v1/monitors/{id}/trigger once per listed local hour (state trig:<mid>).
//   A triggered run that never answers (no webhook within 2h) or a failed trigger rings relay.stale once.
// - pollers (cheap pre-filters, never content): feed (RSS/Atom/RDF, optional non-secret headers e.g. declared User-Agent),
//   url (page diff or regex pattern), json (JSON API list or numeric value_path/threshold_pct).
//   Optional `urgent` regex: matching new feed/json-list items bypass min_gap_min only (hours still apply;
//   overnight matches wait for the next in-window poll / morning brief).
//   On change they ring the route with {type: "source.new", source, kind, count}; when several pollers for one
//   story fire in the same tick (same-tick coalesce), one coalesced doorbell carries `sources: [{name, kind, count, ...}]`
//   (keeps `source`/`kind`/`count` for the first entry so older bots still parse it). The bot fetches items itself (`source run`).
//   No route yet: nothing rings; the count waits in KV (`pending`) and the next ring carries it.
// KV writes happen only on change (free plan: 1000 writes/day).
import { type Env, IDX_SCHED, RELAY_VERSION, delIndex, forward, pollerOnly, readIndex, setLastError, setLastErrors, target } from "./relay";

export type Kind = "feed" | "url" | "json";
export interface Trigger { hours: string; days?: string; tz?: string; minute?: number }
export interface Poller {
  name: string; kind: Kind; every_min?: number; min_gap_min?: number; hours?: string; days?: string; tz?: string;
  urgent?: string;                                                                       // optional: matching new items bypass min_gap_min (hours still apply)
  urls?: string[]; match?: string; exclude?: string; source_match?: string;            // feed
  dedup_by?: "id" | "id_or_title";                                                       // feed dedup mode (default "id_or_title")
  url?: string; pattern?: string;                                                        // url (and json url)
  items_path?: string; id_field?: string; title_field?: string;                          // json list
  value_path?: string; ref_path?: string; threshold_pct?: number;                        // json numeric threshold
  headers?: Record<string, string>;                                                      // feed/json non-secret headers (User-Agent allowed)
}
export interface Sched { tracker: string; trigger?: Trigger | null; pollers?: Poller[]; at?: string }
export interface RingPart { name: string; kind: Kind; count: number; extra?: Record<string, unknown>; key: string; st: PState; persist: boolean }
interface Trig { slot: string; at: string; ok: boolean; err?: string }
interface PState { seen?: string[]; fseen?: string[]; dedup_by?: "id" | "id_or_title"; ref?: number; last_ring?: number; pending?: number; urgent_pending?: number;
  err?: string | null; err_at?: string; err_n?: number;
  last_poll?: number; last_ok?: number }   // liveness (ms): saved with any real change, else at most once per LIVE_MIN

export const TICK_MIN = 10;
const TRIGGER_STALE_H = 2;
const LIVE_MIN = 60;   // liveness-only KV writes per poller: at most one an hour (free plan: 1000 writes/day)
const UA = `Mozilla/5.0 (compatible; tail-slap/${RELAY_VERSION})`;
const KINDS = new Set<Kind>(["feed", "url", "json"]);
const MAX_HEADERS = 10;
const BLOCKED_HDRS = new Set([
  "authorization", "proxy-authorization", "cookie", "set-cookie",
  "x-api-key", "api-key", "x-auth-token", "x-access-token",
  "x-automation-key", "private-token", "x-token", "x-secret",
  "x-api-token", "x-bearer-token",
]);
const isBlockedHeader = (k: string) => {
  const l = k.trim().toLowerCase();
  return BLOCKED_HDRS.has(l) || /^(x-auth-|x-secret-|x-token-|x-api-key|x-api-token)/.test(l);
};
const NAME = /^[a-z0-9][a-z0-9_-]{0,39}$/;
const DAYS = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"];

function validateHeaders(p: any, label: string) {
  if (p.headers === undefined) return;
  if (!p.headers || typeof p.headers !== "object" || Array.isArray(p.headers)) throw new Error(`poller ${label}: headers must be an object`);
  const entries = Object.entries(p.headers);
  if (entries.length > MAX_HEADERS) throw new Error(`poller ${label}: at most ${MAX_HEADERS} headers allowed`);
  for (const [hk, hv] of entries) {
    if (!hk.trim() || /[\r\n]/.test(hk)) throw new Error(`poller ${label}: invalid header name`);
    if (typeof hv !== "string" || !hv.trim() || /[\r\n]/.test(hv)) throw new Error(`poller ${label}: invalid header value for ${hk}`);
    if (isBlockedHeader(hk)) throw new Error(`poller ${label}: disallowed header ${hk}`);
  }
}

// ---------- time ----------
const fmts = new Map<string, Intl.DateTimeFormat>();
export function local(ms: number, tz = "UTC") {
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
    const t = s.trigger; parseHours(t.hours); parseDays(t.days); local(0, t.tz ?? "UTC");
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
    if (!KINDS.has(p.kind)) throw new Error(`poller ${p.name}: kind must be feed, url or json`);
    const every = Number(p.every_min ?? TICK_MIN); if (!(every >= TICK_MIN && every <= 1440)) throw new Error(`poller ${p.name}: every_min ${TICK_MIN}-1440`);
    if (p.min_gap_min !== undefined && !(Number(p.min_gap_min) >= 0)) throw new Error(`poller ${p.name}: min_gap_min >= 0`);
    if (p.hours) parseHours(p.hours); parseDays(p.days); if (p.tz) local(0, p.tz);
    if (p.dedup_by !== undefined) {
      if (p.kind !== "feed") throw new Error(`poller ${p.name}: dedup_by is only supported on feed pollers`);
      if (p.dedup_by !== "id" && p.dedup_by !== "id_or_title") throw new Error(`poller ${p.name}: dedup_by must be "id" or "id_or_title"`);
    }
    if (p.urgent !== undefined) {
      if (p.kind === "url" || (p.kind === "json" && Boolean(p.value_path))) {
        throw new Error(`poller ${p.name}: urgent is only supported on feed and json list pollers`);
      }
      if (p.urgent) new RegExp(p.urgent, "i");
    }
    if (p.kind === "feed") {
      if (!Array.isArray(p.urls) || !p.urls.length || p.urls.length > 20) throw new Error(`poller ${p.name}: urls (1-20)`);
      for (const u of p.urls) if (new URL(u).protocol !== "https:") throw new Error(`poller ${p.name}: https urls only`);
      for (const k of ["match", "exclude", "source_match"]) if (p[k]) new RegExp(p[k], "i");
      validateHeaders(p, p.name);
    }
    if (p.kind === "url") {
      if (!p.url || new URL(p.url).protocol !== "https:") throw new Error(`poller ${p.name}: https url required`);
      if (p.pattern) new RegExp(p.pattern);
    }
    if (p.kind === "json") {
      if (!p.url || new URL(p.url).protocol !== "https:") throw new Error(`poller ${p.name}: https url required`);
      if (Boolean(p.value_path) !== (p.threshold_pct !== undefined)) throw new Error(`poller ${p.name}: value_path and threshold_pct must be set together`);
      if (p.threshold_pct !== undefined && !(Number(p.threshold_pct) > 0 && Number(p.threshold_pct) <= 1000)) throw new Error(`poller ${p.name}: threshold_pct > 0 and <= 1000 required`);
      for (const k of ["match", "exclude"]) if (p[k]) new RegExp(p[k], "i");
      validateHeaders(p, p.name);
    }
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
    }
  } else {
    const page = await env.DEDUP.list({ prefix: `poll:${mid}:` });
    for (const k of page.keys) await env.DEDUP.delete(k.name);
  }
  await env.DEDUP.delete(`sched:${mid}`); await env.DEDUP.delete(`trig:${mid}`);
  await delIndex(env, IDX_SCHED, mid);
  return had;
}

// ---------- doorbell ----------
async function ring(env: Env, mid: string, s: Sched, out: Record<string, unknown>, logErr: boolean | string[] = true): Promise<"rang" | "unrouted" | string> {
  const to = await target(env, mid); if (!to) return "unrouted";
  const err = await forward(to, { source: "tracker-relay", monitor_id: mid, tracker: s.tracker, at: new Date().toISOString(), ...out });
  if (err) {
    const msg = `${String(out.type)} doorbell: ${err}`;
    if (Array.isArray(logErr)) logErr.push(msg);
    else if (logErr) { try { await setLastError(env, msg); } catch { /* best-effort */ } }
    return err;
  }
  return "rang";
}

// ---------- trigger ----------
export async function runTrigger(env: Env, mid: string, s: Sched, now: number, errBag?: string[]): Promise<string> {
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
    const msg = `trigger ${mid}: ${err}`;
    if (errBag) errBag.push(msg);
    else { try { await setLastError(env, msg); } catch { /* best-effort */ } }
    if (l.minute >= 50) { // last tick of the hour: give up on this slot and tell the owner once
      await putJ(env, `trig:${mid}`, { slot, at: new Date(now).toISOString(), ok: false, err });
      await staleRing(env, mid, s, `scheduled run trigger for ${slot} failed: ${err}`, `trigerr:${slot}`, errBag);
    }
    return `error: ${err}`;
  }
  await putJ(env, `trig:${mid}`, { slot, at: new Date(now).toISOString(), ok: true });
  return "triggered";
}
async function staleRing(env: Env, mid: string, s: Sched, why: string, flag: string, errBag?: string[]) {
  if ((await env.DEDUP.get(`stale:${mid}`)) === flag) return;
  const r = await ring(env, mid, s, { type: "relay.stale", case: why, freq_h: null }, errBag ?? true);
  if (r === "rang") await env.DEDUP.put(`stale:${mid}`, flag);
}
// A triggered run must answer (any webhook) within 2h. Flag = the trigger time, so the heartbeat's "recovered" check works.
export async function triggerStale(env: Env, mid: string, s: Sched, now: number, errBag?: string[]): Promise<boolean> {
  if (pollerOnly(env)) return false;
  const t = await getJ<Trig>(env, `trig:${mid}`); if (!t?.ok || !t.at) return false;
  if (now - Date.parse(t.at) < TRIGGER_STALE_H * 3_600_000) return false;
  const seen = await getJ<{ last_at: string }>(env, `seen:${mid}`); if (!seen) return false; // not hooked yet: nothing to compare
  if (Date.parse(seen.last_at) >= Date.parse(t.at)) return false;
  await staleRing(env, mid, s, `run triggered at ${t.at} has not answered in ${TRIGGER_STALE_H}h`, t.at, errBag);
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
async function getText(url: string, extraHeaders?: Record<string, string>): Promise<string> {
  const h = new Headers({ "user-agent": UA, accept: "*/*" });
  if (extraHeaders) {
    for (const [k, v] of Object.entries(extraHeaders)) if (!isBlockedHeader(k)) h.set(k, v);
  }
  const headers = Object.fromEntries(h.entries());
  const host = new URL(url).host;
  for (let attempt = 0; ; attempt++) {
    let r: Response | undefined, err: unknown;
    try {
      r = await fetch(url, { headers, signal: AbortSignal.timeout(12000) });
      if (r.ok) return await r.text();
    } catch (e) {
      err = e;
    }
    if ((r && !r.ok && r.status < 500) || attempt === 1) {
      const tag = `(attempt ${attempt + 1}/2)`;
      if (r && !r.ok && (r.status === 403 || r.status === 429)) {
        const rem = r.headers?.get?.("x-ratelimit-remaining");
        const ra = r.headers?.get?.("retry-after");
        let body = "";
        try { body = (await r.text()).slice(0, 512); } catch {}
        if (r.status === 429 || rem === "0" || Boolean(ra) || /rate.?limit|automated|user-agent/i.test(body)) {
          throw new Error(`${host} HTTP ${r.status} (rate-limited or blocked; shared Worker IP, auth, or declared headers.User-Agent may be required) ${tag}`);
        }
      }
      if (err) {
        const msg = err instanceof Error ? (err.message || err.name) : String(err);
        throw new Error(`${host}: ${msg} ${tag}`);
      }
      throw new Error(`${host} HTTP ${r!.status} ${tag}`);
    }
    await new Promise((res) => setTimeout(res, 350));
  }
}
// returns new item count (and urgent subset) plus the state to keep
async function pollFeed(p: Poller, st: PState): Promise<{ n: number; urgent: number; seen: string[]; errs: string[] }> {
  const m = p.match ? new RegExp(p.match, "i") : null, x = p.exclude ? new RegExp(p.exclude, "i") : null, sm = p.source_match ? new RegExp(p.source_match, "i") : null;
  const urg = p.urgent ? new RegExp(p.urgent, "i") : null;
  const mode: "id" | "id_or_title" = p.dedup_by === "id" ? "id" : "id_or_title";
  const rawOld = st.fseen ?? [];
  // One-time migration from id_or_title -> id: strip legacy `t:` title keys so real IDs aren't shadowed.
  const oldList = mode === "id" && st.dedup_by !== "id" ? rawOld.filter((k) => !k.startsWith("t:")) : rawOld;
  const seen = new Set(oldList); const first = st.fseen === undefined; let n = 0; let urgent = 0; const errs: string[] = [];
  const curKeys: string[] = []; const curSet = new Set<string>();
  const addCur = (k: string) => { if (!curSet.has(k)) { curSet.add(k); curKeys.push(k); } };
  const res = await Promise.allSettled(p.urls!.map((u) => getText(u, p.headers)));
  res.forEach((r, i) => {
    if (r.status === "rejected") { errs.push(String(r.reason?.message ?? r.reason)); return; }
    const byIdOnly = p.dedup_by === "id";
    for (const it of feedItems(r.value)) {
      if ((m && !m.test(it.title)) || (x && x.test(it.title)) || (sm && it.source && !sm.test(it.source))) continue;
      if (byIdOnly) {
        addCur(it.id);
        if (!seen.has(it.id)) {
          if (!first) { n++; if (urg && urg.test(it.title)) urgent++; }
        }
        seen.add(it.id);
      } else {
        const tk = titleKey(it.title);   // the same headline behind different links across queries is one item
        addCur(it.id); addCur(tk);
        if (!seen.has(it.id) && !seen.has(tk)) {
          if (!first) { n++; if (urg && urg.test(it.title)) urgent++; }
        }
        seen.add(it.id); seen.add(tk);
      }
    }
    void i;
  });
  if (errs.length === p.urls!.length) throw new Error(errs.join("; "));
  if (!curKeys.length) return { n, urgent, seen: oldList, errs };
  const cap = Math.min(20000, Math.max(800, errs.length ? oldList.length + curKeys.length : curKeys.length + 200));
  const oldOnly = oldList.filter((k) => !curSet.has(k));
  const keepOld = Math.max(0, cap - curKeys.length);
  return { n, urgent, seen: [...(keepOld ? oldOnly.slice(-keepOld) : []), ...curKeys.slice(0, cap)], errs };
}
async function sha256Hex(s: string): Promise<string> {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(s));
  return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("").slice(0, 24);
}
function stripHtml(raw: string): string {
  return ent(raw.replace(/<(script|style|noscript)\b[^>]*>[\s\S]*?<\/\1>/gi, " ").replace(/<[^>]+>/g, " ")).replace(/\s+/g, " ").trim();
}
async function pollUrl(p: Poller, st: PState): Promise<{ n: number; seen: string[] }> {
  const text = stripHtml(await getText(p.url!));
  const oldList = st.seen ?? []; const seen = new Set(oldList); const first = st.seen === undefined;
  if (p.pattern) {
    const rx = new RegExp(p.pattern, "g"); const cur: string[] = []; const curSet = new Set<string>(); let n = 0;
    for (const m of text.matchAll(rx)) {
      const v = (m[1] ?? m[0] ?? "").trim(); if (!v) continue;
      const k = "m:" + (await sha256Hex(v));
      if (!curSet.has(k)) { curSet.add(k); cur.push(k); }
      if (!seen.has(k)) { seen.add(k); if (!first) n++; }
    }
    if (!cur.length) return { n: 0, seen: oldList };
    const cap = Math.min(20000, Math.max(800, cur.length + 200));
    const oldOnly = oldList.filter((k) => !curSet.has(k));
    const keepOld = Math.max(0, cap - cur.length);
    return { n, seen: [...(keepOld ? oldOnly.slice(-keepOld) : []), ...cur.slice(0, cap)] };
  }
  const h = "h:" + (await sha256Hex(text));
  const n = !first && !seen.has(h) ? 1 : 0;
  return { n, seen: [h] };
}
export function jsonPath(obj: any, path?: string): any {
  if (!path) return obj;
  let cur = obj;
  for (const part of path.split(".")) {
    if (cur === null || cur === undefined) return undefined;
    if (Array.isArray(cur)) {
      const idx = Number(part); if (!Number.isInteger(idx)) return undefined;
      if (idx < 0) { const nn = cur.filter((x) => x !== null && x !== undefined); cur = nn[nn.length + idx]; }
      else cur = cur[idx];
    } else if (typeof cur === "object") cur = cur[part];
    else return undefined;
  }
  return cur;
}
async function pollJson(p: Poller, st: PState): Promise<{ n: number; urgent: number; seen?: string[]; ref?: number; extra?: Record<string, unknown> }> {
  const jh = new Headers({ accept: "application/json" });
  if (p.headers) for (const [k, v] of Object.entries(p.headers)) if (!isBlockedHeader(k)) jh.set(k, v);
  const d: any = JSON.parse(await getText(p.url!, Object.fromEntries(jh.entries())));
  if (p.value_path) {
    const val = jsonPath(d, p.value_path);
    if (typeof val !== "number" || !Number.isFinite(val)) throw new Error(`json: value_path ${p.value_path} is not a number`);
    const extRef = p.ref_path ? jsonPath(d, p.ref_path) : undefined;
    const baseRef = st.ref !== undefined ? st.ref : (typeof extRef === "number" && Number.isFinite(extRef) && extRef !== 0 ? extRef : val);
    if (st.ref === undefined && (extRef === undefined || extRef === val)) return { n: 0, urgent: 0, ref: val };
    if (baseRef === 0) return { n: 0, urgent: 0, ref: val };
    const move = (val - baseRef) / baseRef;
    if (Math.abs(move) * 100 >= p.threshold_pct!) {
      return { n: 1, urgent: 0, ref: val, extra: { value: val, ref: baseRef, move_pct: Math.round(move * 10000) / 100 } };
    }
    return { n: 0, urgent: 0, ref: st.ref ?? baseRef };
  }
  const rows = p.items_path ? jsonPath(d, p.items_path) : d;
  if (!Array.isArray(rows)) throw new Error(`json: expected array at ${p.items_path ?? "root"}`);
  const m = p.match ? new RegExp(p.match, "i") : null, x = p.exclude ? new RegExp(p.exclude, "i") : null;
  const urg = p.urgent ? new RegExp(p.urgent, "i") : null;
  const oldList = st.seen ?? []; const seen = new Set(oldList); const first = st.seen === undefined;
  const cur: string[] = []; const curSet = new Set<string>(); let n = 0; let urgent = 0;
  const pick = (row: any, f: string | undefined, fbs: string[]) => {
    if (f) return jsonPath(row, f);
    for (const fb of fbs) if (row && typeof row === "object" && row[fb] !== undefined && row[fb] !== null && row[fb] !== "") return row[fb];
    return undefined;
  };
  for (const raw of rows.slice(0, 2000)) {
    const row = raw && typeof raw === "object" ? raw : { title: String(raw) };
    const title = String(pick(row, p.title_field, ["title", "name", "headline", "summary"]) ?? "");
    if ((m && !m.test(title)) || (x && x.test(title))) continue;
    const rawId = pick(row, p.id_field, ["id", "guid", "slug", "url", "html_url"]);
    const id = String(rawId ?? (title || JSON.stringify(row).slice(0, 120))).slice(0, 300);
    if (!curSet.has(id)) { curSet.add(id); cur.push(id); }
    if (!seen.has(id)) { seen.add(id); if (!first) { n++; if (urg && urg.test(title)) urgent++; } }
  }
  if (!cur.length) return { n: 0, urgent: 0, seen: oldList };
  const cap = Math.min(20000, Math.max(800, cur.length + 200));
  const oldOnly = oldList.filter((k) => !curSet.has(k));
  const keepOld = Math.max(0, cap - cur.length);
  return { n, urgent, seen: [...(keepOld ? oldOnly.slice(-keepOld) : []), ...cur.slice(0, cap)] };
}

const isThreshold = (p: Poller) => p.kind === "json" && Boolean(p.value_path);

export async function runPoller(env: Env, mid: string, s: Sched, p: Poller, now: number, bag?: RingPart[]): Promise<string> {
  const windowOk = inWindow(now, p.hours, p.days, p.tz);
  // Hours always win: idle outside the window (urgent does not overnight-ring; morning in-window poll picks them up).
  if (!windowOk) return "idle";
  const every = p.every_min ?? TICK_MIN; const epochMin = Math.floor(now / 60000);
  const key = `poll:${mid}:${p.name}`; const st = (await getJ<PState>(env, key)) ?? {};
  const gapOk = () => now - (st.last_ring ?? 0) >= (p.min_gap_min ?? 0) * 60000;
  const due = epochMin % every < TICK_MIN;
  if (!due) { // not due to fetch, but a held count may now be past its gap (urgent bypasses gap only)
    const bypass = (st.urgent_pending || 0) > 0;
    const held = (st.pending ?? 0) > 0 || bypass;
    if (held && (bypass || gapOk())) return flush(env, mid, s, p, st, key, now, {}, false, bag);
    return "not-due";
  }
  const savedPoll = st.last_poll ?? 0; const core = (x: PState) => JSON.stringify({ ...x, last_poll: undefined, last_ok: undefined });
  const liveDue = () => now - savedPoll >= LIVE_MIN * 60000;
  const before = core(st);
  try {
    let n = 0; let urgentN = 0; let extra: Record<string, unknown> = {};
    if (p.kind === "feed") {
      const mode: "id" | "id_or_title" = p.dedup_by === "id" ? "id" : "id_or_title";
      const migrated = mode === "id" && st.dedup_by !== "id";
      const r = await pollFeed(p, st); n = r.n; urgentN = r.urgent;
      if (n || st.fseen === undefined || migrated) { st.fseen = r.seen; delete st.seen; }
      if (mode === "id" || st.dedup_by) st.dedup_by = mode;
      if (r.errs.length) extra.partial_errors = r.errs.length;
    } else if (p.kind === "url") {
      const r = await pollUrl(p, st); n = r.n; if (n || st.seen === undefined) st.seen = r.seen;
    } else {
      const r = await pollJson(p, st); n = r.n; urgentN = r.urgent;
      if (r.seen !== undefined && (n || st.seen === undefined)) st.seen = r.seen;
      if (r.ref !== undefined) st.ref = r.ref;
      if (r.extra) extra = r.extra;
    }
    // In-window: all matching items go to pending; urgent_pending is a min_gap bypass marker (subset), not an extra count.
    if (n) st.pending = (st.pending ?? 0) + n;
    if (urgentN) st.urgent_pending = (st.urgent_pending ?? 0) + urgentN;
    st.err = null; st.err_n = 0;
    st.last_poll = now; st.last_ok = now;
    const bypass = (st.urgent_pending || 0) > 0;
    const held = (st.pending ?? 0) > 0 ? (st.pending ?? 0) : (st.urgent_pending ?? 0);
    if (held && (bypass || gapOk())) {
      return flush(env, mid, s, p, st, key, now, extra, core(st) !== before || liveDue(), bag);
    }
    if (core(st) !== before || liveDue()) await putJ(env, key, st);
    return n || held ? `held ${held}` : "none";
  } catch (e: any) {
    const msg = String(e?.message ?? e).slice(0, 200); st.last_poll = now;
    st.err_n = (st.err_n ?? 0) + 1;
    // Threshold/price-style pollers: flag `err` only after 2 consecutive failures (transient timeouts stay quiet).
    const flag = !isThreshold(p) || st.err_n >= 2;
    if (flag && (st.err !== msg || liveDue())) { st.err = msg; st.err_at = new Date(now).toISOString(); await putJ(env, key, st); }
    else if (!flag) { await putJ(env, key, st); }
    throw new Error(`${p.name}: ${msg}`);
  }
}
// persist=false: nothing changed unless it rang (an unrouted story must not cost a KV write every tick)
// When `bag` is set (cron tick), queue the ring for coalesceFlush instead of forwarding immediately.
async function flush(env: Env, mid: string, s: Sched, p: Poller, st: PState, key: string, now: number, extra: Record<string, unknown>, persist = true, bag?: RingPart[]): Promise<string> {
  // pending holds in-window items; urgent_pending is a gap-bypass marker (subset), not an extra count.
  const ringCount = (st.pending ?? 0) > 0 ? (st.pending ?? 0) : (st.urgent_pending ?? 0);
  if (bag) {
    bag.push({ name: p.name, kind: p.kind, count: ringCount, extra, key, st, persist });
    return `queued ${p.name}`;
  }
  const r = await ring(env, mid, s, { type: "source.new", source: p.name, kind: p.kind, count: ringCount, ...extra });
  if (r === "rang") { st.pending = 0; st.urgent_pending = 0; st.last_ring = now; }
  if (persist || r === "rang") await putJ(env, key, st);
  return r === "rang" ? `rang ${p.name}` : r === "unrouted" ? `unrouted (held ${ringCount})` : `ring failed: ${r}`;
}

async function coalesceFlush(env: Env, mid: string, s: Sched, parts: RingPart[], now: number): Promise<{ did: string[]; errors: string[]; logErrors: string[] }> {
  if (!parts.length) return { did: [], errors: [], logErrors: [] };
  // Same-tick coalesce: sort deterministically by configured s.pollers order before emitting.
  const order = new Map((s.pollers ?? []).map((p, i) => [p.name, i]));
  const ordered = [...parts].sort((a, b) => (order.get(a.name) ?? 999) - (order.get(b.name) ?? 999));
  const nonEmpty = (ex?: Record<string, unknown>) => (ex && Object.keys(ex).length > 0 ? ex : undefined);
  const byName = new Map<string, Record<string, unknown> & { name: string; kind: Kind; count: number }>();
  const extras: Record<string, unknown>[] = [];
  for (const p of ordered) {
    const ex = nonEmpty(p.extra);
    const cur = byName.get(p.name);
    if (cur) {
      cur.count += p.count;
      if (ex) Object.assign(cur, ex);
    } else {
      const entry: Record<string, unknown> & { name: string; kind: Kind; count: number } = { name: p.name, kind: p.kind, count: p.count };
      if (ex) Object.assign(entry, ex);
      byName.set(p.name, entry);
    }
    if (ex) extras.push(ex);
  }
  const all = [...byName.values()];
  const first = all[0];
  const body: Record<string, unknown> = {
    type: "source.new",
    source: first.name,
    kind: first.kind,
    count: first.count,
  };
  if (all.length === 1) {
    const ex = nonEmpty(ordered[0].extra);
    if (ex) Object.assign(body, ex);
  } else {
    body.sources = all;
    if (extras.length === 1) Object.assign(body, extras[0]);
  }
  const r = await ring(env, mid, s, body, false);
  const did: string[] = [];
  const errors: string[] = [];
  const logErrors: string[] = [];
  if (r === "rang") {
    for (const p of ordered) {
      p.st.pending = 0; p.st.urgent_pending = 0; p.st.last_ring = now;
      try {
        await putJ(env, p.key, p.st);
        did.push(`rang ${p.name}`);
      } catch (e: any) {
        errors.push(`${mid}: ${p.name}: ack KV put failed: ${String(e?.message ?? e)}`);
        did.push(`rang ${p.name} (ack failed)`);
      }
    }
    if (all.length > 1) did.push(`coalesced ${all.length}`);
  } else if (r === "unrouted") {
    for (const p of ordered) {
      if (p.persist) {
        try { await putJ(env, p.key, p.st); }
        catch (e: any) { errors.push(`${mid}: ${p.name}: state KV put failed: ${String(e?.message ?? e)}`); }
      }
      did.push(`unrouted (held ${p.count})`);
    }
  } else {
    logErrors.push(`${String(body.type)} doorbell: ${r}`);
    for (const p of ordered) {
      if (p.persist) {
        try { await putJ(env, p.key, p.st); }
        catch (e: any) { errors.push(`${mid}: ${p.name}: state KV put failed: ${String(e?.message ?? e)}`); }
      }
      did.push(`ring failed: ${r}`);
    }
  }
  return { did, errors, logErrors };
}

// ---------- cron entry (v0.6.0 H4: reads idx:sched -> 0 KV list() ops per 10-min tick) ----------
export async function runSchedules(env: Env, now = Date.now()): Promise<{ scheds: number; did: Record<string, string[]>; errors: string[] }> {
  const out = { scheds: 0, did: {} as Record<string, string[]>, errors: [] as string[] };
  const tickErrors: string[] = [];
  const mids = await readIndex(env, IDX_SCHED, "sched:");
  for (const mid of mids) {
    const did: string[] = [];
    try {
      const s = await getJ<Sched>(env, `sched:${mid}`);
      if (!s) continue;
      out.scheds++;
      const bag: RingPart[] = [];
      const jobs: Promise<string>[] = [];
      if (s.trigger && !pollerOnly(env)) jobs.push(runTrigger(env, mid, s, now, tickErrors).then((r) => `trigger ${r}`), triggerStale(env, mid, s, now, tickErrors).then((r) => (r ? "stale rang" : "")));
      for (const p of s.pollers ?? []) jobs.push(runPoller(env, mid, s, p, now, bag));
      for (const r of await Promise.allSettled(jobs)) {
        if (r.status === "fulfilled") {
          const v = r.value;
          if (v && !/^(idle|not-due|none|done|trigger idle|trigger done)$/.test(v) && !/^queued /.test(v)) did.push(v);
        } else {
          const m = `${mid}: ${String(r.reason?.message ?? r.reason)}`;
          out.errors.push(m);
          tickErrors.push(m);
        }
      }
      // Flush healthy bag items BEFORE (and independent of) writing diagnostic errors to last-errors.
      if (bag.length) {
        const fl = await coalesceFlush(env, mid, s, bag, now);
        for (const x of fl.did) if (x && !/^queued /.test(x)) did.push(x);
        for (const e of fl.errors) { out.errors.push(e); tickErrors.push(e); }
        for (const e of fl.logErrors) tickErrors.push(e);
      }
    } catch (e: any) {
      const m = `${mid}: ${String(e?.message ?? e)}`;
      out.errors.push(m);
      tickErrors.push(m);
    } finally {
      if (did.length) out.did[mid] = did;
    }
  }
  if (tickErrors.length) {
    try { await setLastErrors(env, tickErrors); } catch { /* best-effort */ }
  }
  return out;
}

const isoOr = (ms?: number) => (ms ? new Date(ms).toISOString() : null);
// Times only (no URLs, items or rules). last_poll/last_ok are saved at most hourly when nothing else changed.
export function liveness(st: PState | null) {
  const out: Record<string, unknown> = { last_poll: isoOr(st?.last_poll), last_ok: isoOr(st?.last_ok), last_ring: isoOr(st?.last_ring),
    pending: st?.pending ?? 0, err: st?.err ?? null };
  if (st?.err_n && !st?.err) out.err_n = st.err_n;
  return out;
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
