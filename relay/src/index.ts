// Tail Slap Worker entry. Logic lives in relay.ts; see the header there.
import { DEDUP_TTL_S, FORWARD_TYPES, HEARTBEAT_TYPES, IDX_SEEN, type Env, type Seen, addIndex, admin, forward, freqH, health, isGone, json, missingSecrets,
  pollerOnly, retire, setLastError, staleAfterH, staleCheck, target, toleranceS, verifyDetail } from "./relay";
import { runSchedules } from "./sched";

export default {
  async fetch(req: Request, env: Env): Promise<Response> {
    const url = new URL(req.url); url.pathname = url.pathname.replace(/\/{2,}/g, "/");
    if (req.method === "GET" && (url.pathname === "/health" || url.pathname === "/")) return health(env);
    if (req.method !== "POST") return json(405, { error: "POST only (GET /health for status)" });
    if (url.pathname === "/admin/routes") return admin(req, env);
    if (pollerOnly(env)) return json(503, { error: "Parallel webhooks are off on this poller-only relay (redeploy with --full and set PARALLEL_WEBHOOK_SECRET)" });
    const missing = missingSecrets(env);
    if (missing.length) return json(503, { error: "relay not configured", missing });
    if (!env.PARALLEL_WEBHOOK_SECRET) return json(503, { error: "relay not configured", missing: ["PARALLEL_WEBHOOK_SECRET"] });
    const body = await req.text();
    const tol = toleranceS(env);
    const vr = await verifyDetail(req.headers, body, env.PARALLEL_WEBHOOK_SECRET!, Date.now() / 1000, tol);
    if (vr !== "ok") {
      if (typeof vr === "number") await setLastError(env, `valid signature, stale timestamp (${vr}s > ${tol}s)`);
      return json(401, { error: "bad signature" });
    }
    let p: any; try { p = JSON.parse(body); } catch { return json(400, { error: "bad json" }); }
    const type = String(p?.type ?? ""); const monitorId = String(p?.data?.monitor_id ?? "");
    const meta = p?.data?.metadata ?? {};

    if (type === "relay.forget") { // signed admin call: drop a cancelled monitor (heartbeat and route)
      if (!monitorId) return json(400, { error: "monitor_id required" });
      await retire(env, monitorId);
      return json(200, { forgot: monitorId });
    }
    // a retired monitor (route del / forget): acknowledge and drop, so Parallel stops retrying and no heartbeat comes back
    if (await isGone(env, monitorId)) return json(200, { ignored: "retired monitor", monitor_id: monitorId });

    const allowed = (env.ALLOWED_MONITOR_IDS ?? "").split(/[,\s]+/).filter(Boolean);
    if (allowed.length ? !allowed.includes(monitorId) : !meta.tracker) return json(200, { ignored: "not a tracker monitor" });
    const tracker = String(meta.tracker ?? "");
    const isProbe = tracker === "probe" || meta.probe === "1";
    const wid = req.headers.get("webhook-id")!;
    const nowIso = new Date().toISOString();

    // Heartbeat (KV failure throws -> 5xx -> Parallel retries). The stored time is the NEWEST webhook time seen, never
    // simply the last one to arrive: one run sends several webhooks that can land out of order, and a retried old
    // webhook must not move the clock backwards. Time = the payload timestamp (clamped to now), else arrival time.
    let recovered = false;
    if (HEARTBEAT_TYPES.has(type) && !isProbe && monitorId) {
      const fh = freqH(meta);
      const t = Date.parse(String(p?.timestamp ?? ""));
      const at = Number.isFinite(t) ? new Date(Math.min(t, Date.now())).toISOString() : nowIso;
      const prevRaw = await env.DEDUP.get(`seen:${monitorId}`);
      let prev: Seen | null = null; if (prevRaw !== null) { try { prev = JSON.parse(prevRaw); } catch { throw new Error(`corrupt seen:${monitorId} in KV`); } }
      const cur: Seen = prev && Date.parse(prev.last_at) >= Date.parse(at) ? { ...prev, tracker, freq_h: fh } : { tracker, freq_h: fh, last_at: at, last_type: type };
      await env.DEDUP.put(`seen:${monitorId}`, JSON.stringify(cur), { expirationTtl: Math.max(Math.ceil(staleAfterH(fh) * 2 * 3600), 7 * 86400) });
      await addIndex(env, IDX_SEEN, "seen:", monitorId);
      const flagged = await env.DEDUP.get(`stale:${monitorId}`); // holds the last_at the stale doorbell rang for
      if (flagged !== null && Date.parse(cur.last_at) > Date.parse(flagged)) recovered = true;
    }
    const to = await target(env, monitorId);
    if (recovered && to) {
      const err = await forward(to, { source: "tracker-relay", type: "relay.recovered", monitor_id: monitorId, tracker, at: nowIso });
      if (err) { await setLastError(env, `recovered doorbell: ${err}`); return json(502, { error: err }); }
      await env.DEDUP.delete(`stale:${monitorId}`);
    }

    if (!FORWARD_TYPES.has(type)) return json(200, { ignored: type, heartbeat: !isProbe }); // completions: heartbeat only
    if ((await env.DEDUP.get(`wh:${wid}`)) !== null) return json(200, { duplicate: true });
    if (!to) { // no route yet (registration races the first event) or retired: 503 so Parallel retries for up to 48h
      await setLastError(env, `no route for ${monitorId}`); return json(503, { error: "no route for this monitor" });
    }
    const ev = p?.data?.event ?? {};
    const out = { source: "parallel-monitor", type, monitor_id: monitorId, tracker: tracker || null,
      event_group_id: ev.event_group_id ?? null, error: ev.error ?? null, error_id: ev.id ?? null, at: p?.timestamp ?? null, webhook_id: wid };
    const err = await forward(to, out);
    if (err) { await setLastError(env, err); return json(502, { error: err }); } // not marked seen: Parallel retries
    await env.DEDUP.put(`wh:${wid}`, "1", { expirationTtl: DEDUP_TTL_S });
    await env.DEDUP.put("last-forward", JSON.stringify({ at: nowIso, type, probe: isProbe, via: to.via }));
    return json(200, { forwarded: true, tracker: tracker || null, via: to.via });
  },

  async scheduled(ctrl: ScheduledController, env: Env, _ctx: ExecutionContext): Promise<void> {
    const now = ctrl?.scheduledTime ?? Date.now();
    const [st, sc] = await Promise.allSettled([staleCheck(env, now), runSchedules(env, now)]);
    console.log(JSON.stringify({ staleCheck: st.status === "fulfilled" ? st.value : String(st.reason), schedules: sc.status === "fulfilled" ? sc.value : String(sc.reason) }));
    const errs: string[] = [];
    if (st.status === "rejected") errs.push(String(st.reason?.message ?? st.reason)); else if (st.value.errors.length) errs.push(`stale doorbell failed: ${st.value.errors.join("; ")}`);
    if (sc.status === "rejected") errs.push(String(sc.reason?.message ?? sc.reason)); else if (sc.value.errors.length) errs.push(`schedules: ${sc.value.errors.join("; ")}`);
    if (errs.length) throw new Error(errs.join(" | ")); // shows in Worker errors
  },
};
