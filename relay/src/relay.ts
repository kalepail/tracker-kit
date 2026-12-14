// Tail Slap core (verify, heartbeat, stale check, health). index.ts holds only the Worker entry, because
// workerd treats every named export of the main module as an entrypoint.
// Tail Slap (tracker-kit's real-time relay): Parallel Monitor webhook -> Standard Webhooks HMAC check -> KV dedup -> POST to a Grok Bot routine
// webhook with its sender key. One relay serves every tracker of the owner, across bots:
//   - route mode (v0.3): each monitor has its own route (routine URL + sender key) in KV, registered by the bot that owns
//     the story through POST /admin/routes with the RELAY_ADMIN_KEY bearer. No Cloudflare token needed to add a route.
//   - default mode (v0.2): ROUTINE_WEBHOOK_URL + ROUTINE_SENDER_KEY secrets, used for any monitor without a route.
// Why it exists: Parallel signs webhooks (webhook-signature) but cannot add headers; a routine webhook only accepts a
// bearer sender key. This Worker bridges the two.
// Hardening:
//   - FAIL LOUD: KV is required. Any KV or forward failure returns 5xx so Parallel retries (up to 48h).
//   - Missing secrets -> 503 naming them (never values). /health -> 503 unless every secret is set and a KV probe works.
//   - Heartbeat: every verified webhook from a tracker monitor (completions too) records seen:<monitor_id> (newest webhook time wins).
//     A 10-minute cron sends ONE relay.stale doorbell per silent episode (no webhook for max(2*freq_h, freq_h+3) hours)
//     and one relay.recovered when that monitor speaks again.
//   - relay.forget (signed with the same secret) drops a cancelled monitor from the heartbeat list.
//   - route del and relay.forget leave a tombstone (gone:<monitor_id>, 30 days): a late webhook from that monitor is
//     acknowledged and dropped, so it can't re-create a heartbeat (no relay.stale for a retired story) or 503-retry.
//   - v0.5 schedules (sched.ts): per-monitor run triggers and push pollers on the */10 cron; retire() drops them too.

import { dropSched, liveness, schedHealth, validate } from "./sched";

export const RELAY_VERSION = "1.0.2";

export interface Env {
  DEDUP: KVNamespace;
  PARALLEL_WEBHOOK_SECRET?: string; // secret (whsec_...), Parallel Settings -> Webhooks (required in full mode)
  ROUTINE_WEBHOOK_URL?: string;     // secret, the bot's tracker-push routine URL
  ROUTINE_SENDER_KEY?: string;      // secret, that routine's sender key
  RELAY_ADMIN_KEY?: string;         // secret, bearer for /admin/routes (route mode)
  ALLOWED_MONITOR_IDS?: string;     // optional var: comma list; empty = accept any monitor carrying metadata.tracker
  PARALLEL_API_KEY?: string;        // optional secret: scheduled Parallel monitor run triggers
  WEBHOOK_TOLERANCE_S?: string;     // optional var (v0.6.0): Standard Webhooks timestamp tolerance in seconds (default 300)
  RELAY_MODE?: string;              // optional var (v0.7.0): "full" (default) or "poller-only" (no Parallel webhooks)
}

export interface Route { url: string; key: string; tracker: string; agent: string; at: string }
export interface Target { url: string; key: string; via: "route" | "default" }
export const DEFAULT_TOLERANCE_S = 300;
export const DEDUP_TTL_S = 48 * 3600;
const DEFAULT_FREQ_H = 24;
export const FORWARD_TYPES = new Set(["monitor.event.detected", "monitor.execution.failed"]);
export const HEARTBEAT_TYPES = new Set([...FORWARD_TYPES, "monitor.execution.completed"]);
export const IDX_SEEN = "idx:seen";
export const IDX_ROUTES = "idx:routes";
export const IDX_SCHED = "idx:sched";
const enc = new TextEncoder();

export function toleranceS(env?: Partial<Env>): number {
  const n = Number(env?.WEBHOOK_TOLERANCE_S);
  return Number.isFinite(n) && n >= 30 && n <= 86400 ? n : DEFAULT_TOLERANCE_S;
}

// KV index helpers (v0.6.0 H4): keep steady-state KV list() ops at 0 on /health and the */10 cron.
// If an index key does not exist yet (upgraded KV namespace), auto-migrate once via list() and persist it.
export async function readIndex(env: Env, idxKey: string, prefix: string, forceScan = false): Promise<string[]> {
  if (!forceScan) {
    const raw = await env.DEDUP.get(idxKey);
    if (raw !== null) {
      try {
        const parsed = JSON.parse(raw);
        if (Array.isArray(parsed)) return parsed.filter((x): x is string => typeof x === "string");
      } catch { /* rebuild below */ }
    }
  }
  const ids: string[] = [];
  let cursor: string | undefined;
  do {
    const page = await env.DEDUP.list({ prefix, cursor });
    for (const k of page.keys) ids.push(k.name.slice(prefix.length));
    cursor = page.list_complete ? undefined : page.cursor;
  } while (cursor);
  const uniq = [...new Set(ids)].sort();
  await env.DEDUP.put(idxKey, JSON.stringify(uniq));
  return uniq;
}

export async function addIndex(env: Env, idxKey: string, prefix: string, id: string): Promise<void> {
  const cur = await readIndex(env, idxKey, prefix);
  if (cur.includes(id)) return;
  cur.push(id);
  cur.sort();
  await env.DEDUP.put(idxKey, JSON.stringify(cur));
}

export async function delIndex(env: Env, idxKey: string, id: string): Promise<void> {
  const raw = await env.DEDUP.get(idxKey);
  if (raw === null) return;
  let cur: string[];
  try {
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return;
    cur = parsed.filter((x): x is string => typeof x === "string");
  } catch { return; }
  const next = cur.filter((x) => x !== id);
  if (next.length !== cur.length) await env.DEDUP.put(idxKey, JSON.stringify(next));
}

function b64ToBytes(b64: string): Uint8Array {
  const bin = atob(b64); const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}
function bytesToB64(bytes: Uint8Array): string { let s = ""; for (const b of bytes) s += String.fromCharCode(b); return btoa(s); }
function safeEq(a: string, b: string): boolean {
  const x = enc.encode(a), y = enc.encode(b); if (x.length !== y.length) return false;
  let d = 0; for (let i = 0; i < x.length; i++) d |= x[i] ^ y[i]; return d === 0;
}
async function hmacB64(key: Uint8Array, msg: string): Promise<string> {
  const k = await crypto.subtle.importKey("raw", key as BufferSource, { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return bytesToB64(new Uint8Array(await crypto.subtle.sign("HMAC", k, enc.encode(msg))));
}
// Standard Webhooks key (strip whsec_, base64-decode) plus Parallel's legacy scheme (whole secret as raw key).
function keys(secret: string): Uint8Array[] {
  const out: Uint8Array[] = []; const t = secret.startsWith("whsec_") ? secret.slice(6) : secret;
  try { out.push(b64ToBytes(t)); } catch { /* not base64 */ }
  out.push(enc.encode(secret)); return out;
}
export async function verifyDetail(h: Headers, body: string, secret: string, nowS = Date.now() / 1000, tolS = DEFAULT_TOLERANCE_S): Promise<"ok" | "bad" | number> {
  const id = h.get("webhook-id"), ts = h.get("webhook-timestamp"), sig = h.get("webhook-signature");
  if (!id || !ts || !sig) return "bad";
  const t = Number(ts); if (!Number.isFinite(t)) return "bad";
  const given = sig.split(" ").map((p) => p.split(",", 2)).filter(([v, s]) => v === "v1" && s).map(([, s]) => s);
  let matched = false;
  for (const k of keys(secret)) { const want = await hmacB64(k, `${id}.${ts}.${body}`); if (given.some((g) => safeEq(g, want))) { matched = true; break; } }
  if (!matched) return "bad";
  const age = Math.round(Math.abs(nowS - t));
  return age > tolS ? age : "ok";
}
export async function verify(h: Headers, body: string, secret: string, nowS = Date.now() / 1000, tolS = DEFAULT_TOLERANCE_S): Promise<boolean> {
  return (await verifyDetail(h, body, secret, nowS, tolS)) === "ok";
}

export function pollerOnly(env: Env): boolean {
  return (env.RELAY_MODE ?? "").trim().toLowerCase() === "poller-only";
}

// Needs the Parallel secret (unless RELAY_MODE=poller-only) plus a way to deliver: the default routine pair, the admin key (routes), or both.
// A half-set default pair is always reported, so a typo can't silently drop the default route.
export function missingSecrets(env: Env): string[] {
  const m: string[] = [];
  if (!pollerOnly(env) && !env.PARALLEL_WEBHOOK_SECRET) m.push("PARALLEL_WEBHOOK_SECRET");
  const u = !!env.ROUTINE_WEBHOOK_URL, k = !!env.ROUTINE_SENDER_KEY;
  if (u !== k) m.push(u ? "ROUTINE_SENDER_KEY" : "ROUTINE_WEBHOOK_URL");
  else if (!u && !env.RELAY_ADMIN_KEY) m.push("ROUTINE_WEBHOOK_URL", "ROUTINE_SENDER_KEY");
  return m;
}
export function modes(env: Env) {
  return {
    default: !!(env.ROUTINE_WEBHOOK_URL && env.ROUTINE_SENDER_KEY),
    routes: !!env.RELAY_ADMIN_KEY,
    webhooks: !pollerOnly(env) && !!env.PARALLEL_WEBHOOK_SECRET,
  };
}

export async function getRoute(env: Env, mid: string): Promise<Route | null> {
  // cacheTtl 30 is KV's minimum (default 60): a read that missed before `route add` is cached per location, so the shortest
  // window is the best a read can do. `relay.py route add|get` therefore polls for up to ~60s.
  const raw = await env.DEDUP.get(`route:${mid}`, { cacheTtl: 30 }); if (raw === null) return null;
  try { return JSON.parse(raw); } catch { throw new Error(`corrupt route:${mid} in KV`); }
}
// Where a monitor's doorbells go: its own route, else the default routine, else nowhere.
export async function target(env: Env, mid: string): Promise<Target | null> {
  const r = mid ? await getRoute(env, mid) : null;
  if (r) return { url: r.url, key: r.key, via: "route" };
  if (env.ROUTINE_WEBHOOK_URL && env.ROUTINE_SENDER_KEY) return { url: env.ROUTINE_WEBHOOK_URL, key: env.ROUTINE_SENDER_KEY, via: "default" };
  return null;
}
export const json = (status: number, obj: unknown) => new Response(JSON.stringify(obj), {
  status, headers: { "content-type": "application/json", "x-relay-version": RELAY_VERSION } });

export const GONE_TTL_S = 30 * 86400;
// Mark a retired monitor: drop its route, heartbeat and stale flag, and remember it so late webhooks are dropped.
export async function retire(env: Env, mid: string): Promise<boolean> {
  const had = (await env.DEDUP.get(`route:${mid}`)) !== null;
  await env.DEDUP.delete(`route:${mid}`); await env.DEDUP.delete(`seen:${mid}`); await env.DEDUP.delete(`stale:${mid}`);
  await delIndex(env, IDX_ROUTES, mid); await delIndex(env, IDX_SEEN, mid);
  await env.DEDUP.put(`gone:${mid}`, new Date().toISOString(), { expirationTtl: GONE_TTL_S });
  const hadSched = await dropSched(env, mid); // a retired story gets no more triggers or poller doorbells
  return had || hadSched;
}
export async function isGone(env: Env, mid: string): Promise<boolean> { return !!mid && (await env.DEDUP.get(`gone:${mid}`)) !== null; }

export interface Seen { tracker: string; freq_h: number; last_at: string; last_type: string }
export function staleAfterH(freq_h: number): number { return Math.max(2 * freq_h, freq_h + 3); }
export function freqH(meta: any): number {
  const n = Number(meta?.freq_h); return Number.isFinite(n) && n > 0 ? n : DEFAULT_FREQ_H;
}
export const ERROR_RING_N = 20;
export const ERROR_HEALTH_N = 5;
/** Keep last-error (BC) plus a ring buffer of the last N errors with timestamps for admin health. */
export async function setLastErrors(env: Env, whats: string[]): Promise<void> {
  if (!whats.length) return;
  const at = new Date().toISOString();
  const entries = whats.map((what) => ({ at, what }));
  try {
    await env.DEDUP.put("last-error", JSON.stringify(entries[entries.length - 1]));
  } catch { /* best-effort */ }
  let raw: string | null;
  try {
    raw = await env.DEDUP.get("last-errors");
  } catch {
    return; // transient KV read failure: preserve existing ring history
  }
  let ring: { at: string; what: string }[] = [];
  if (raw) {
    try {
      const parsed = JSON.parse(raw);
      if (Array.isArray(parsed)) ring = parsed.filter((x: any) => x && typeof x.at === "string" && typeof x.what === "string");
    } catch { /* corrupt JSON: rebuild cleanly */ }
  }
  ring.push(...entries);
  if (ring.length > ERROR_RING_N) ring = ring.slice(-ERROR_RING_N);
  try {
    await env.DEDUP.put("last-errors", JSON.stringify(ring));
  } catch { /* best-effort: diagnostic ring failures must never abort delivery or sibling monitors */ }
}
export async function setLastError(env: Env, what: string): Promise<void> {
  return setLastErrors(env, [what]);
}

// POST the doorbell to the routine. Returns null on success, an error string otherwise. Never throws for HTTP errors.
// Real webhooks and poller doorbells try once (8s): a failure makes Parallel (up to 48h) or the next 10-minute tick retry, and a
// second in-process try could ring a routine twice. `ping` is a test, so it may wait longer and retry (a routine that has not run for
// a while answers its first webhook slowly: the first ping of a new route timed out at 8s, the second worked).
export interface ForwardOpts { timeoutMs?: number; retries?: number; backoffMs?: number }
export async function forward(to: Target, out: Record<string, unknown>, o: ForwardOpts = {}): Promise<string | null> {
  const tries = 1 + Math.max(0, o.retries ?? 0); let err: string | null = null;
  for (let i = 0; i < tries; i++) {
    if (i) await new Promise((r) => setTimeout(r, (o.backoffMs ?? 1000) * i));
    let retry = true;
    try {
      const r = await fetch(to.url, { method: "POST", signal: AbortSignal.timeout(o.timeoutMs ?? 8000),
        headers: { "content-type": "application/json", authorization: `Bearer ${to.key}`, "x-automation-key": to.key },
        body: JSON.stringify({ ...out, relay_version: RELAY_VERSION }) });
      if (r.ok) return null;
      err = `routine webhook returned ${r.status}`; retry = r.status >= 500 || r.status === 429;   // 401/404 will not fix themselves
    } catch (e: any) { err = `routine webhook unreachable: ${e?.name ?? "error"}`; }
    if (!retry) break;
  }
  return err;
}

// Heartbeat check (runs on */10 cron). Uses idx:seen -> 0 KV list() ops in steady state.
export async function staleCheck(env: Env, now = Date.now()): Promise<{ checked: number; alerted: string[]; errors: string[]; unrouted: string[] }> {
  const res = { checked: 0, alerted: [] as string[], errors: [] as string[], unrouted: [] as string[] };
  if (missingSecrets(env).length) throw new Error(`relay not configured: missing ${missingSecrets(env).join(", ")}`);
  if (pollerOnly(env)) return res;
  const mids = await readIndex(env, IDX_SEEN, "seen:");
  for (const mid of mids) {
    res.checked++;
    if (await isGone(env, mid)) { await env.DEDUP.delete(`seen:${mid}`); await delIndex(env, IDX_SEEN, mid); continue; } // retired: never rings relay.stale
    const raw = await env.DEDUP.get(`seen:${mid}`);
    if (raw === null) continue;
    let s: Seen; try { s = JSON.parse(raw); } catch { throw new Error(`corrupt seen:${mid} in KV`); }
    const silentH = (now - Date.parse(s.last_at)) / 3_600_000;
    if (!(silentH > staleAfterH(s.freq_h))) continue;
    if ((await env.DEDUP.get(`stale:${mid}`)) === s.last_at) continue; // already rang for this episode
    const to = await target(env, mid);
    if (!to) { res.unrouted.push(mid); continue; } // nobody to tell; its owner removed the route
    const err = await forward(to, { source: "tracker-relay", type: "relay.stale", monitor_id: mid, tracker: s.tracker,
      freq_h: s.freq_h, last_seen_at: s.last_at, silent_hours: Math.round(silentH), at: new Date(now).toISOString() });
    if (err) { res.errors.push(`${mid}: ${err}`); await setLastError(env, `stale doorbell: ${err}`); continue; }
    await env.DEDUP.put(`stale:${mid}`, s.last_at); res.alerted.push(mid);
  }
  return res;
}

// Public GET /health (v0.6.0 H4): minimal liveness probe, 0 KV list() ops, leaks zero monitor/poller/schedule info.
export async function health(env: Env): Promise<Response> {
  const missing = missingSecrets(env);
  let kv = "ok";
  try { await env.DEDUP.get("health-probe"); }
  catch (e: any) { kv = `error: ${e?.message ?? "kv probe failed"}`; }
  const ok = missing.length === 0 && kv === "ok";
  return json(ok ? 200 : 503, { ok, version: RELAY_VERSION, missing, modes: modes(env), kv });
}

// Authenticated full diagnostics via POST /admin/routes {"op": "health"} (0 KV list() ops in steady state).
export async function adminHealth(env: Env, now = Date.now(), rescan = false): Promise<Response> {
  const missing = missingSecrets(env);
  let kv = "ok"; let monitors = 0; let routes = 0; const stale: string[] = []; const heartbeats: Record<string, string> = {};
  let lastForward: unknown = null; let lastError: unknown = null; let lastErrors: unknown[] = []; let lastErrorsCount = 0; let schedules: Record<string, unknown> = {};
  try {
    const seenIds = await readIndex(env, IDX_SEEN, "seen:", rescan);
    for (const mid of seenIds) {
      const raw = await env.DEDUP.get(`seen:${mid}`); if (!raw) continue;
      monitors++;
      const s: Seen = JSON.parse(raw); heartbeats[mid] = s.last_at;
      if ((now - Date.parse(s.last_at)) / 3_600_000 > staleAfterH(s.freq_h)) stale.push(mid);
    }
    const routeIds = await readIndex(env, IDX_ROUTES, "route:", rescan);
    for (const mid of routeIds) { if (await getRoute(env, mid)) routes++; }
    const lf = await env.DEDUP.get("last-forward"); lastForward = lf ? JSON.parse(lf) : null;
    const le = await env.DEDUP.get("last-error"); lastError = le ? JSON.parse(le) : null;
    try {
      const raw = await env.DEDUP.get("last-errors");
      if (raw) {
        const parsed = JSON.parse(raw);
        if (Array.isArray(parsed)) { lastErrorsCount = parsed.length; lastErrors = parsed.slice(-ERROR_HEALTH_N); }
      }
    } catch { lastErrors = []; lastErrorsCount = 0; }
    schedules = await schedHealth(env, rescan);
  } catch (e: any) { kv = `error: ${e?.message ?? "kv probe failed"}`; }
  const ok = missing.length === 0 && kv === "ok";
  return json(ok ? 200 : 503, { ok, version: RELAY_VERSION, missing, modes: modes(env), kv, monitors, routes, stale, heartbeats,
    schedules, triggers_ready: !!env.PARALLEL_API_KEY, tolerance_s: toleranceS(env), last_forward: lastForward, last_error: lastError,
    last_errors: lastErrors, last_errors_count: lastErrorsCount });
}

// POST /admin/routes, Authorization: Bearer <RELAY_ADMIN_KEY>. Body {op: health|put|get|del|list|ping|sched_put|sched_get|sched_del, ...}.
// Never returns a key or a full routine URL. Accepts monitor_* and story_* (v0.6.0 monitor-free stories).
const MID = /^(monitor|story)_[A-Za-z0-9_-]{1,80}$/;
export async function admin(req: Request, env: Env): Promise<Response> {
  if (!env.RELAY_ADMIN_KEY) return json(404, { error: "route admin is off (no RELAY_ADMIN_KEY)" });
  const auth = req.headers.get("authorization") ?? "";
  if (!safeEq(auth, `Bearer ${env.RELAY_ADMIN_KEY}`)) return json(401, { error: "bad admin key" });
  let b: any; try { b = JSON.parse(await req.text()); } catch { return json(400, { error: "bad json" }); }
  const op = String(b?.op ?? ""); const mid = String(b?.monitor_id ?? "");
  if (op === "health") return adminHealth(env, Date.now(), b?.rescan === true);
  if (op === "list") {
    const out: unknown[] = [];
    const mids = await readIndex(env, IDX_ROUTES, "route:", b?.rescan === true);
    for (const id of mids) {
      const r = await getRoute(env, id);
      if (r) out.push({ monitor_id: id, tracker: r.tracker, agent: r.agent, at: r.at, url_host: new URL(r.url).host });
    }
    const scheds = await readIndex(env, IDX_SCHED, "sched:", b?.rescan === true);
    return json(200, { routes: out, schedules: scheds });
  }
  if (!MID.test(mid)) return json(400, { error: "monitor_id must look like monitor_... or story_..." });
  if (op === "put") {
    let u: URL; try { u = new URL(String(b.url ?? "")); } catch { return json(400, { error: "url must be https" }); }
    if (u.protocol !== "https:") return json(400, { error: "url must be https" });
    const key = String(b.key ?? ""); if (key.length < 8) return json(400, { error: "key missing" });
    const r: Route = { url: u.toString(), key, tracker: String(b.tracker ?? ""), agent: String(b.agent ?? ""), at: new Date().toISOString() };
    const had = (await env.DEDUP.get(`route:${mid}`)) !== null;
    await env.DEDUP.put(`route:${mid}`, JSON.stringify(r)); await addIndex(env, IDX_ROUTES, "route:", mid); await env.DEDUP.delete(`gone:${mid}`); // re-adopted
    return json(200, { ok: true, monitor_id: mid, tracker: r.tracker, replaced: had });
  }
  if (op === "get") {
    const r = await getRoute(env, mid);
    return json(200, r ? { exists: true, monitor_id: mid, tracker: r.tracker, agent: r.agent, at: r.at, url_host: new URL(r.url).host } : { exists: false, monitor_id: mid });
  }
  if (op === "del") { // the story is retired: no route, no heartbeat expectations, late webhooks dropped
    const had = await retire(env, mid);
    return json(200, { ok: true, monitor_id: mid, deleted: had });
  }
  if (op === "ping") { // doorbell to this monitor's route, so its owner can test the path without the Parallel secret
    const to = await target(env, mid); if (!to) return json(404, { error: "no route for this monitor" });
    const r = await getRoute(env, mid);
    const err = await forward(to, { source: "tracker-relay", type: "relay.ping", monitor_id: mid, tracker: r?.tracker ?? "probe", at: new Date().toISOString() },
      { timeoutMs: 20000, retries: 2, backoffMs: 1500 });
    return err ? json(502, { error: err }) : json(200, { forwarded: true, via: to.via, tracker: r?.tracker ?? null });
  }
  if (op === "sched_put") { // v0.5/v0.6: run trigger and push pollers for this monitor/story (independent of its route)
    if (await isGone(env, mid)) return json(409, { error: "monitor is retired; put its route first to re-adopt it" });
    let sc; try { sc = validate(b.sched); } catch (e: any) { return json(400, { error: String(e?.message ?? e) }); }
    if (sc.trigger && mid.startsWith("story_")) return json(400, { error: "run triggers require a Parallel monitor_... id (pollers work on story_...)" });
    if (sc.trigger && pollerOnly(env)) return json(409, { error: "run triggers require full mode (redeploy with --full and set PARALLEL_WEBHOOK_SECRET + PARALLEL_API_KEY)" });
    if (sc.trigger && !env.PARALLEL_API_KEY) return json(409, { error: "triggers need the PARALLEL_API_KEY relay secret (relay.py secrets)" });
    const had = (await env.DEDUP.get(`sched:${mid}`)) !== null;
    await env.DEDUP.put(`sched:${mid}`, JSON.stringify(sc)); await addIndex(env, IDX_SCHED, "sched:", mid);
    return json(200, { ok: true, monitor_id: mid, tracker: sc.tracker, replaced: had, trigger: sc.trigger, pollers: (sc.pollers ?? []).map((p) => p.name) });
  }
  if (op === "sched_get") { // full schedule (owner-only endpoint) plus trigger and poller state, minus seen-id lists
    const raw = await env.DEDUP.get(`sched:${mid}`); if (raw === null) return json(200, { exists: false, monitor_id: mid });
    const sc = JSON.parse(raw); const trig = await env.DEDUP.get(`trig:${mid}`); const state: Record<string, unknown> = {};
    const live: Record<string, unknown> = {};
    for (const p of sc.pollers ?? []) {
      const r = await env.DEDUP.get(`poll:${mid}:${p.name}`); const o = r ? JSON.parse(r) : null; live[p.name] = liveness(o);
      if (o) { if (o.seen) o.seen = o.seen.length; if (o.fseen) o.fseen = o.fseen.length; state[p.name] = o; }
    }
    return json(200, { exists: true, monitor_id: mid, sched: sc, trigger_state: trig ? JSON.parse(trig) : null, poller_state: state, poller_live: live });
  }
  if (op === "sched_del") { const had = await dropSched(env, mid); return json(200, { ok: true, monitor_id: mid, deleted: had }); }
  return json(400, { error: "op must be health, put, get, del, list, ping, sched_put, sched_get or sched_del" });
}

