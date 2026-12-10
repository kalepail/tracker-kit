"""Offline tests for tracker-kit v0.7.0: zero-key Watchers, optional Parallel,
source-level xfilter overrides, X-only repeats, canonical digest re-alerts,
degraded orphans, winddown admin-key verification, non-mutating url dry-run,
and poller-only Tail Slap CLI flags."""
import http.server, json, os, shutil, subprocess, sys, tempfile, threading

KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RELAY = os.path.join(KIT, "relay", "relay.py")
XFILTER = os.path.join(KIT, "xfilter.py")

FAKE_WRANGLER = r'''#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]; st = os.environ["FAKE_WR_STATE"]
s = json.load(open(st)) if os.path.exists(st) else {"kv": [], "secrets": {}, "calls": []}
s["calls"].append(a[:3])
def save(): json.dump(s, open(st, "w"))
if a[:1] == ["whoami"]: print("You are logged in with an API Token.\n| Acct | 0123456789abcdef0123456789abcdef |")
elif a[:3] == ["kv", "namespace", "list"]: print(json.dumps(s["kv"]))
elif a[:3] == ["kv", "namespace", "create"]: s["kv"].append({"id": "f" * 32, "title": a[3]})
elif a[:3] == ["kv", "namespace", "delete"]: s["kv"] = []
elif a[:2] == ["secret", "put"]: s["secrets"][a[2]] = len(sys.stdin.read())
elif a[:1] == ["deploy"]:
    wname = "tail-slap"
    wcfg = os.path.join(os.getcwd(), "wrangler.jsonc")
    if os.path.exists(wcfg):
        try: wname = json.load(open(wcfg)).get("name") or wname
        except Exception: pass
    print(f"Uploaded {wname}\n  https://{wname}.someone.workers.dev\n")
elif a[:1] == ["delete"]:
    if os.environ.get("FAKE_DELETE_FAIL"): sys.stderr.write("delete failed: 500\n"); save(); sys.exit(1)
    print("Successfully deleted")
save()
'''


def _start_page_server(pages):
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = pages.get(self.path, "<html><body>missing</body></html>")
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(body.encode())
        def log_message(self, *a): pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def run(check, Env, TK):
    e = Env()
    T = os.path.join(e.dir, "trackers")
    no_cli = {"PARALLEL_CLI": "/usr/bin/false"}
    R = lambda *a, extra=None: e.run(*a, extra={**no_cli, **(extra or {})})

    try:
        # 1. new default flip & flag guards (zero Parallel CLI)
        c1, d1, *_ = R("new", "xw", "--title", "X Releases", "--affects", "We track API launches", "--mode", "event", "--host", "child")
        c2, d2, *_ = R("new", "xw-nm", "--title", "NoMon Compat", "--affects", "compat", "--mode", "event", "--no-monitor")
        c3, d3, *_ = R("new", "mw", "--title", "Mon Watch", "--affects", "web watch", "--mode", "event", "--monitor")
        c4, _, o4, _ = R("new", "bad1", "--title", "B", "--affects", "a", "--mode", "event", "--monitor", "--no-monitor")
        c5, _, o5, _ = R("new", "bad2", "--title", "B", "--affects", "a", "--mode", "scheduled", "--profile", "reading-list", "--monitor")
        check("v0.7.0 new: monitor-free by default; --no-monitor no-op; --monitor opt-in; invalid combos refused",
              c1 == 0 and d1.get("profile") == "watch" and d1.get("monitor_enabled") is False
              and c2 == 0 and d2.get("monitor_enabled") is False
              and c3 == 0 and d3.get("monitor_enabled") is True
              and c4 != 0 and "cannot pass both" in o4
              and c5 != 0 and "not allowed" in o5,
              f"{d1} | {d2} | {d3} | {o4} | {o5}")

        # Clean up mw for pure monitor-free checks first
        R("winddown", "--slug", "mw", "--yes")
        R("winddown", "--slug", "xw-nm", "--yes")

        # 2. set monitor guards & auto-init
        s_noop1 = R("set", "xw", "monitor.id=null")[0]
        s_noop2 = R("set", "xw", "monitor.enabled=false")[0]
        cfg_noop = json.load(open(os.path.join(T, "xw", "tracker.json")))
        s_up = R("set", "xw", 'monitor.id="monitor_up1"', 'monitor.frequency="4h"')[0]
        cfg_up = json.load(open(os.path.join(T, "xw", "tracker.json")))
        s_ref1, _, o_ref1, _ = R("set", "xw", "monitor=null")
        s_ref2, _, o_ref2, _ = R("set", "xw", "monitor.enabled=false")
        s_clr = R("set", "xw", "monitor.id=null", "monitor=null")[0]
        cfg_clr = json.load(open(os.path.join(T, "xw", "tracker.json")))
        check("v0.7.0 set: null/disabled no-op, auto-init monitor dict, refuse dropping live monitor, allow 2-step clear",
              s_noop1 == 0 and s_noop2 == 0 and cfg_noop["monitor"] is None
              and s_up == 0 and isinstance(cfg_up["monitor"], dict) and cfg_up["monitor"]["id"] == "monitor_up1"
              and s_ref1 != 0 and "monitor cancel monitor_up1" in o_ref1
              and s_ref2 != 0 and "monitor cancel monitor_up1" in o_ref2
              and s_clr == 0 and cfg_clr["monitor"] is None,
              f"{cfg_noop.get('monitor')} | {cfg_up.get('monitor')} | {o_ref1} | {o_ref2} | {cfg_clr.get('monitor')}")

        # 3. Monitor-free Watch brief, name, routines, quiet hours, custom-kind lock, enroll-brief wording
        R("ext", "xw", "add", "sources", json.dumps({"name": "ann", "type": "x_search", "query": "from:agency", "keep": ["@agency"], "min_likes": 0, "every": "4h"}))
        _, br_xw, *_ = R("brief", "xw")
        R("new", "rssw", "--title", "RSS Feed", "--affects", "Track releases", "--mode", "both", "--every-days", "1", "--hour", "8", "--host", "child")
        R("ext", "rssw", "add", "sources", json.dumps({"name": "rel", "type": "rss", "url": "https://example.org/rss.xml"}))
        _, br_rss, *_ = R("brief", "rssw")
        R("new", "rssp", "--title", "Pushed Feed", "--affects", "Fast releases", "--mode", "event", "--host", "child")
        R("ext", "rssp", "add", "sources", json.dumps({"name": "rel", "type": "rss", "url": "https://example.org/rss.xml", "push": {"every_min": 10}}))
        _, br_rssp, *_ = R("brief", "rssp")
        check("v0.7.0 brief (monitor-free watch): Watch name, child-description, child-brief, dynamic access & push steps",
              br_xw["name"] == "X Releases Watch"
              and "monitor-free" in br_xw["description"] and "Parallel monitor" not in br_xw["description"]
              and "no Parallel monitor" in br_xw["brief"] and "Parallel auth" not in br_xw["brief"]
              and "one built-in X search" in br_xw["brief"]
              and "sources without `push` only run on a sweep" in br_xw["brief"]
              and "No Tail Slap route needed" in br_xw["brief"]
              and br_rss["name"] == "RSS Feed Watch"
              and "Parallel auth" not in br_rss["brief"] and "built-in X search" not in br_rss["brief"]
              and "tracker-digest" in br_rss["brief"] and "tracker-sweep" in br_rss["brief"]
              and "story_rssp" in br_rssp["brief"] and "relay rssp apply" in br_rssp["brief"],
              f"xw={br_xw['brief'][:240]} | rss={br_rss['brief'][:240]} | rssp={br_rssp['brief'][:240]}")

        # Monitor-enabled Watch brief preserves exact v0.6.2 clauses
        R("new", "monb", "--title", "Classic Mon", "--affects", "Classic web", "--mode", "event", "--host", "child", "--monitor")
        R("set", "monb", 'monitor.id="monitor_classic"', 'monitor.frequency="4h"')
        _, br_mon, *_ = R("brief", "monb")
        check("v0.7.0 brief (monitor watch): preserves monitor clauses, Parallel auth, and push_on/push_off",
              br_mon["name"] == "Classic Mon Watch"
              and "and its Parallel monitor (monitor_classic). I read the web and X," in br_mon["description"]
              and "the monitor monitor_classic (4h)" in br_mon["brief"]
              and "kit selfcheck, Parallel auth, one built-in X search" in br_mon["brief"]
              and "If Tail Slap is on, register your route and ping it." in br_mon["brief"],
              br_mon["brief"])
        R("winddown", "--slug", "monb", "--yes", extra={"PARALLEL_CLI": e.cli})

        # Monitor-free Watch rejects --kind run and enforces active_hours hold on --kind sweep
        rk_bad_rt = R("routine", "xw", "run", "--id", "rt_x")[0]
        rk_bad_gt, d_gt_bad, *_ = R("gate", "xw", "--kind", "run")
        # Set active hours guaranteed to be quiet right now (1-minute window 2h ago)
        import datetime as _dt
        now_utc = _dt.datetime.now(_dt.timezone.utc)
        s_min = ((now_utc.hour - 2) % 24) * 60
        e_min = (s_min + 1) % 1440
        win = f"{s_min // 60:02d}:{s_min % 60:02d}-{e_min // 60:02d}:{e_min % 60:02d}"
        h_ok, h_d, *_ = R("hours", "xw", "set", "--window", win, "--tz", "UTC", "--quiet", "hold")
        g_hold, d_hold, *_ = R("gate", "xw", "--kind", "sweep")
        _, br_xw_h, *_ = R("brief", "xw")
        check("v0.7.0 monitor-free watch: rejects --kind run, enforces quiet-hours hold on sweep, preserves hold note in brief",
              rk_bad_rt != 0 and rk_bad_gt == 3 and h_ok == 0 and g_hold == 3 and "quiet hours" in d_hold["reason"]
              and "held alerts go out then" in br_xw_h["brief"],
              f"rt={rk_bad_rt} gt={rk_bad_gt} hold={g_hold}:{d_hold} brief={br_xw_h['brief']}")

        # enroll-brief wording check
        R("new", "rl1", "--title", "Morning Reads", "--affects", "Daily links", "--mode", "scheduled", "--profile", "reading-list", "--every-days", "1", "--hour", "8", "--host", "child")
        _, br_rl, *_ = R("brief", "rl1")
        check("v0.7.0 enroll-brief omits false 'or Tail Slap route' claim",
              "No Parallel monitor is created." in br_rl["brief"] and "or Tail Slap route" not in br_rl["brief"],
              br_rl["brief"][:200])

        # 4. x_search source-level keep & min_likes + @ normalization
        xf_in = os.path.join(e.dir, "x_res.json")
        json.dump({
            "data": [
                {"id": "9001", "author_id": "ua", "created_at": "2026-12-09T14:00:00Z", "text": "Agency v2 release shipped", "public_metrics": {"like_count": 0}},
                {"id": "9002", "author_id": "ub", "created_at": "2026-12-09T14:01:00Z", "text": "Random noise", "public_metrics": {"like_count": 0}},
            ],
            "includes": {"users": [
                {"id": "ua", "username": "agency", "public_metrics": {"followers_count": 100}},
                {"id": "ub", "username": "nobody", "public_metrics": {"followers_count": 5}},
            ]}
        }, open(xf_in, "w"))
        xa_c, _, xa_out, _ = R("xargs", "xw", "--query", "src-ann")
        xf_c, _, xf_out, _ = R("xfilter", "xw", xf_in, "--query", "src-ann")
        # Also verify source keep passes a 0-like post when min_likes falls back to 50 while dropping @nobody
        xf_in2 = os.path.join(e.dir, "x_res2.json")
        json.dump({
            "data": [
                {"id": "9003", "author_id": "ua", "created_at": "2026-12-09T14:02:00Z", "text": "Agency zero-like note", "public_metrics": {"like_count": 0}},
                {"id": "9004", "author_id": "ub", "created_at": "2026-12-09T14:03:00Z", "text": "Low-like noise", "public_metrics": {"like_count": 0}},
            ],
            "includes": {"users": [
                {"id": "ua", "username": "agency", "public_metrics": {"followers_count": 100}},
                {"id": "ub", "username": "nobody", "public_metrics": {"followers_count": 5}},
            ]}
        }, open(xf_in2, "w"))
        R("ext", "xw", "add", "sources", json.dumps({"name": "ann2", "type": "x_search", "query": "from:agency", "keep": ["@agency"], "every": "4h"}))
        xf2_c, _, xf2_out, _ = R("xfilter", "xw", xf_in2, "--query", "src-ann2")
        # Direct xfilter.py --keep @Agency
        dx = subprocess.run([sys.executable, XFILTER, xf_in, "--keep", "@Agency", "--min-likes", "999", "--no-commit"], capture_output=True, text=True)
        check("v0.7.0 x_search: honors source keep/min_likes with @ stripped; direct xfilter strips @",
              xa_c == 0 and "--keep agency" in xa_out and "--min-likes 0" in xa_out
              and xf_c == 0 and "@agency" in xf_out and "shown=2" in xf_out
              and xf2_c == 0 and "@agency" in xf2_out and "@nobody" not in xf2_out and "shown=1" in xf2_out
              and dx.returncode == 0 and "@agency" in dx.stdout and "shown=1" in dx.stdout,
              f"xargs={xa_out!r} xfilter={xf_out!r} xf2={xf2_out!r} direct={dx.stdout!r}")

        # 5. X-only Watch repeats() + mode: both canonical re-alert
        R("hours", "xw", "off")
        d_xalert = os.path.join(e.dir, "xalert.md")
        open(d_xalert, "w").write(
            "X Releases · alert\n"
            "tldr: agency released v2 today.\n\n"
            "what changed\n"
            "- v2 shipped today per @agency ([post, Dec 9](https://x.com/agency/status/1002?s=20))\n\n"
            "why it matters to you: we track API launches.\n"
        )
        lc1, ld1, *_ = R("lint", "xw", d_xalert, "--kind", "alert")
        rc1, rd1, *_ = R("report", "xw", d_xalert, "--kind", "alert", "--strict")
        lc2, ld2, *_ = R("lint", "xw", d_xalert, "--kind", "alert")
        # Cross-watch check with twitter.com variant
        R("new", "xw2", "--title", "X Peer", "--affects", "Track peer", "--mode", "event")
        R("ext", "xw2", "add", "sources", json.dumps({"name": "p", "type": "x_search", "query": "from:agency"}))
        d_xpeer = os.path.join(e.dir, "xpeer.md")
        open(d_xpeer, "w").write(
            "X Peer · alert\n"
            "tldr: agency released v2 today.\n\n"
            "what changed\n"
            "- v2 shipped today per @agency ([post, Dec 9](https://twitter.com/agency/status/1002))\n\n"
            "why it matters to you: track peer launches.\n"
        )
        lc3, ld3, *_ = R("lint", "xw2", d_xpeer, "--kind", "alert")
        check("v0.7.0 X-only Watch repeats: catches 72h self-repeat and 48h cross-Watch repeat via x:<status_id>",
              lc1 == 0 and not ld1.get("repeats") and rc1 == 0
              and lc2 == 0 and bool(ld2.get("repeats")) and ld2["repeats"][0]["story"] == "this story"
              and lc3 == 0 and bool(ld3.get("repeats")) and ld3["repeats"][0]["story"] == "X Releases",
              f"self={ld2} | cross={ld3}")

        # mode: both canonical re-alert (X ?s=20 -> twitter.com, web ?utm_source=rss -> bare)
        R("opened", "rssw", "https://example.org/p?utm_source=rss")
        d_ba = os.path.join(e.dir, "both_alert.md")
        open(d_ba, "w").write(
            "RSS Feed · alert\n"
            "tldr: v2 and post shipped.\n\n"
            "what changed\n"
            "- release post published ([blog, Dec 9](https://example.org/p?utm_source=rss))\n"
            "- confirmed per @agency ([post, Dec 9](https://x.com/agency/status/77777?s=20))\n\n"
            "why it matters to you: track releases.\n"
        )
        rba, _, _, _ = R("report", "rssw", d_ba, "--kind", "alert", "--strict")
        d_bd_bad = os.path.join(e.dir, "both_dig_bad.md")
        open(d_bd_bad, "w").write(
            "RSS Feed · digest Dec 9\n"
            "tldr: recap of releases.\n\n"
            "what changed\n"
            "- release post published ([blog, Dec 9](https://example.org/p))\n"
            "- confirmed per @agency ([post, Dec 9](https://twitter.com/agency/status/77777))\n\n"
            "why it matters to you: track releases.\n"
        )
        lbd_bad, jbd_bad, *_ = R("lint", "rssw", d_bd_bad, "--kind", "digest")
        d_bd_ok = os.path.join(e.dir, "both_dig_ok.md")
        open(d_bd_ok, "w").write(
            "RSS Feed · digest Dec 9\n"
            "tldr: recap of releases.\n\n"
            "already sent\n"
            "- release post published ([blog, Dec 9](https://example.org/p))\n"
            "- confirmed per @agency ([post, Dec 9](https://twitter.com/agency/status/77777))\n\n"
            "why it matters to you: track releases.\n"
        )
        lbd_ok, jbd_ok, *_ = R("lint", "rssw", d_bd_ok, "--kind", "digest")
        check("v0.7.0 mode:both digest: canonical link_keys catches re-alerts (?utm / twitter.com) and exempts recap from re-opening",
              rba == 0 and lbd_bad == 3
              and sum("re-alert:" in p_ for p_ in jbd_bad["problems"]) == 2
              and lbd_ok == 0,
              f"bad={jbd_bad} | ok={jbd_ok}")

        # 6. bot_fetch scheduled web search (built-in vs Parallel)
        R("new", "webf", "--title", "Web Builtin", "--affects", "Track bulletins", "--mode", "scheduled", "--every-days", "1", "--hour", "8", "--host", "child")
        R("ext", "webf", "add", "sources", json.dumps({"name": "web", "type": "bot_fetch", "how": "run built-in web search for bulletins"}))
        _, br_wb, *_ = R("brief", "webf")
        _, sr_wb, *_ = R("source", "run", "webf")
        R("source", "record", "webf", "web", json.dumps([{"id": "b1", "title": "Init", "url": "https://example.org/b1", "date": "2026-12-08", "content": "init"}]))
        _, rec2, *_ = R("source", "record", "webf", "web", json.dumps([{"id": "b2", "title": "New", "url": "https://example.org/b2", "date": "2026-12-09", "content": "new"}]))
        R("new", "webp", "--title", "Web Parallel", "--affects", "Track bulletins", "--mode", "scheduled", "--every-days", "1", "--hour", "8", "--host", "child")
        R("ext", "webp", "add", "sources", json.dumps({"name": "web", "type": "bot_fetch", "plugin": "Parallel", "how": "run parallel-cli search for bulletins"}))
        _, br_wp, *_ = R("brief", "webp")
        check("v0.7.0 bot_fetch web search: built-in omits Parallel auth, Parallel plugin includes it, zero CLI calls",
              "Parallel auth" not in br_wb["brief"]
              and len(sr_wb.get("bot_sources_due") or []) == 1
              and len(rec2.get("new_events") or []) == 1
              and "Parallel auth" in br_wp["brief"],
              f"wb={br_wb['brief'][:200]} | wp={br_wp['brief'][:200]}")

        # 7. hours on monitor-free Watch
        hs_c, hs_d, *_ = R("hours", "xw", "show")
        hn_c, _, hn_o, _ = R("hours", "xw", "set", "--window", "07:00-22:00", "--tz", "UTC", "--night-frequency", "12h")
        check("v0.7.0 hours on monitor-free: stale_after_h is null, $0 billing note, --night-frequency refused",
              hs_c == 0 and hs_d["stale_after_h"] is None and "$0 monitor billing" in hs_d["monitor_billing"]
              and hn_c != 0 and "monitor-free" in hn_o,
              f"show={hs_d} | night={hn_o}")

        # 8. source run --dry-run on url does not create/mutate sources/<name>.txt
        pages = {"/p": "<html><body>Version one released today on the platform.</body></html>"}
        srv = _start_page_server(pages)
        try:
            R("new", "urlw", "--title", "URL Diff", "--affects", "Track page", "--mode", "event")
            R("ext", "urlw", "add", "sources", json.dumps({"name": "pg", "type": "url", "url": f"http://127.0.0.1:{srv.server_port}/p"}))
            snap = os.path.join(T, "urlw", "sources", "pg.txt")
            dc, dj, *_ = R("source", "run", "urlw", "--name", "pg", "--dry-run")
            exists_after_dry = os.path.exists(snap)
            rc, rj, *_ = R("source", "run", "urlw", "--name", "pg")
            exists_after_real = os.path.exists(snap)
            check("v0.7.0 url source --dry-run does not mutate sources/<name>.txt",
                  dc == 0 and not exists_after_dry and rc == 0 and exists_after_real,
                  f"dry={dc} exists_dry={exists_after_dry} real={rc} exists_real={exists_after_real}")
        finally:
            srv.shutdown()

        # 9. x_profiles story_<slug>, cutover concrete kinds, status --reopen wording
        R("new", "xpw", "--title", "XP Story", "--affects", "Track handles", "--mode", "event")
        R("ext", "xpw", "add", "sources", json.dumps({
            "name": "xp", "type": "x_profiles",
            "rules": [{"h": ["agency"], "kw": ["launch"]}],
            "push": {"every_min": 60}
        }))
        _, ex_xp, *_ = R("ext", "xpw", "show")
        _, sr_xp, *_ = R("source", "run", "xpw", "--force")
        ad_c, ad_d, *_ = R("adopt", "ad-ev", "--no-monitor", "--profile", "watch", "--mode", "event", "--no-shadow",
                           "--agent-id", "ag_ad1", "--agent-name", "Ad Ev Watch", "--title", "Ad Ev", "--affects", "test")
        ad2_c, ad2_d, *_ = R("adopt", "ad-both", "--no-monitor", "--profile", "watch", "--mode", "both", "--every-days", "1", "--hour", "8", "--no-shadow",
                             "--agent-id", "ag_ad2", "--agent-name", "Ad Both Watch", "--title", "Ad Both", "--affects", "test")
        R("winddown", "--slug", "xpw", "--yes")
        ro_c, ro_d, *_ = R("status", "xpw", "active", "--reopen")
        check("v0.7.0 x_profiles story_<slug>, cutover concrete kinds (no <kind>), reopen monitor-free wording",
              "story_xpw" in ex_xp["instructions"] and "<monitor_id>" not in ex_xp["instructions"]
              and "story_xpw" in sr_xp["bot_sources_due"][0]["how"] and "<monitor_id>" not in sr_xp["bot_sources_due"][0]["how"]
              and ad_c == 0 and "<kind>" not in json.dumps(ad_d["cutover_steps"]) and "--kind sweep" in json.dumps(ad_d["cutover_steps"])
              and ad2_c == 0 and "<kind>" not in json.dumps(ad2_d["cutover_steps"])
              and "--kind sweep" in json.dumps(ad2_d["cutover_steps"]) and "--kind digest" in json.dumps(ad2_d["cutover_steps"])
              and ro_c == 0 and "old monitor is cancelled" not in json.dumps(ro_d.get("warnings", [])),
              f"xp={ex_xp['instructions']} | ad={ad_d.get('cutover_steps')} | ad2={ad2_d.get('cutover_steps')} | ro={ro_d}")

        # 10. orphans: source-less monitor-free watch in incomplete_stories; mixed-fleet soft degradation
        e2 = Env()
        try:
            R2 = lambda *a, extra=None: e2.run(*a, extra={**no_cli, **(extra or {})})
            R2("new", "emptyw", "--title", "Empty Watch", "--affects", "test", "--mode", "event")
            oc1, od1, *_ = R2("orphans")
            R2("ext", "emptyw", "add", "sources", json.dumps({"name": "r", "type": "rss", "url": "https://example.org/r.xml"}))
            oc2, od2, *_ = R2("orphans")
            # Add a monitor-enabled story and run orphans with nonexistent PARALLEL_CLI -> exits 0, local findings intact, checks_complete false
            R2("new", "mixmon", "--title", "Mix Mon", "--affects", "test", "--mode", "event", "--monitor")
            R2("set", "mixmon", 'monitor.id="monitor_mix1"')
            oc3, od3, *_ = R2("orphans", extra={"PARALLEL_CLI": "/nonexistent/parallel-cli"})
            oc4, _, o4_out, _ = R2("orphans", "--cancel", "monitor_mix1", "--yes", extra={"PARALLEL_CLI": "/nonexistent/parallel-cli"})
            check("v0.7.0 orphans: source-less monitor-free watch flagged; mixed-fleet missing CLI degrades cleanly & refuses --cancel",
                  oc1 == 0 and [x["tracker"] for x in od1["incomplete_stories"]] == ["emptyw"] and od1["clean"] is False
                  and oc2 == 0 and od2["incomplete_stories"] == [] and od2["clean"] is True and od2["checks_complete"] is True and od2["monitors_checked"] is False
                  and oc3 == 0 and od3["monitors_checked"] is False and od3["checks_complete"] is False
                  and "parallel-cli monitor list failed" in (od3.get("monitors_skipped_reason") or "")
                  and oc4 == 4 and "monitors were not checked" in o4_out,
                  f"od1={od1.get('incomplete_stories')} | od2={od2.get('clean')} | od3={od3.get('monitors_skipped_reason')} | oc4={oc4}:{o4_out}")
        finally:
            e2.close()

        # 11. winddown missing-admin-key verification & Parallel revoke hint
        e3 = Env()
        try:
            T3 = os.path.join(e3.dir, "trackers")
            R3 = lambda *a, extra=None: e3.run(*a, extra={**no_cli, "RELAY_ADMIN_KEY_FILE": os.path.join(e3.dir, "absent.key"), **(extra or {})})
            R3("new", "plainw", "--title", "Plain Watch", "--affects", "test", "--mode", "event")
            wc1, wd1, *_ = R3("winddown", "--slug", "plainw", "--yes")
            # Story with relay_sched + relay_url set but missing admin key -> verified_zero: false, exit 1
            R3("new", "pushw", "--title", "Push Watch", "--affects", "test", "--mode", "event")
            R3("ext", "pushw", "add", "sources", json.dumps({"name": "r", "type": "rss", "url": "https://example.org/r.xml", "push": {"every_min": 10}}))
            R3("set", "pushw", 'relay_sched={"applied_at":"2026-12-09T10:00:00","pollers":["r"]}')
            os.makedirs(T3, exist_ok=True)
            json.dump({"install_id": "inst_test3", "push": {"relay_url": "https://tail-slap.test/"}}, open(os.path.join(T3, "_setup.json"), "w"))
            wc2, wd2, *_ = R3("winddown", "--slug", "pushw", "--yes")
            cfg_pw = json.load(open(os.path.join(T3, "pushw", "tracker.json")))
            check("v0.7.0 winddown: plain monitor-free omits Parallel revoke; missing admin key on story_* schedule fails verification",
                  wc1 == 0 and wd1["verified_zero"] is True and "platform.parallel.ai" not in json.dumps(wd1["manual"])
                  and wc2 == 1 and wd2["verified_zero"] is False
                  and any("admin key missing" in x.get("left", "") for x in wd2["left"])
                  and bool(cfg_pw.get("relay_sched")),
                  f"wd1={wd1.get('manual')} | wd2={wd2}")
        finally:
            e3.close()

        # 12. relay.py --poller-only / --full deploy & secrets
        rd = tempfile.mkdtemp(prefix="v070-relay-cli-")
        try:
            fw = os.path.join(rd, "fake-wrangler"); open(fw, "w").write(FAKE_WRANGLER); os.chmod(fw, 0o755)
            st = os.path.join(rd, "wr-state.json"); dep = os.path.join(rd, "relay-deploy"); td = os.path.join(rd, "trackers")
            base = {k: v for k, v in os.environ.items() if k not in ("CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID", "PARALLEL_API_KEY", "PARALLEL_WEBHOOK_SECRET", "ROUTINE_WEBHOOK_URL", "ROUTINE_SENDER_KEY", "RELAY_ADMIN_KEY_FILE", "RELAY_NAME")}
            renv = {**base, "RELAY_WRANGLER": f"{sys.executable} {fw}", "FAKE_WR_STATE": st, "RELAY_DEPLOY_DIR": dep, "TRACKERS_DIR": td, "PYTHONDONTWRITEBYTECODE": "1"}
            def rr(*args, extra=None):
                r = subprocess.run([sys.executable, RELAY, *args], capture_output=True, text=True, env={**renv, **(extra or {})}, timeout=60)
                try: data = json.loads(r.stdout)
                except json.JSONDecodeError: data = None
                return r.returncode, data, r.stdout + r.stderr
            rc1, rj1, ro1 = rr("deploy", "--poller-only", "--skip-install")
            wcfg1 = json.load(open(os.path.join(dep, "wrangler.jsonc")))
            setup1 = json.load(open(os.path.join(td, "_setup.json")))
            # Plain redeploy preserves poller-only
            rc2, rj2, ro2 = rr("deploy", "--skip-install")
            wcfg2 = json.load(open(os.path.join(dep, "wrangler.jsonc")))
            # admin-key + secrets in poller-only with ambient PARALLEL_API_KEY does NOT upload PARALLEL_API_KEY
            rr("admin-key")
            rc3, rj3, ro3 = rr("secrets", extra={"PARALLEL_API_KEY": "pk_ambient_should_not_upload"})
            wr_st = json.load(open(st))
            # Switch back to --full restores mandatory PARALLEL_WEBHOOK_SECRET
            rc4, rj4, ro4 = rr("deploy", "--full", "--skip-install")
            wcfg4 = json.load(open(os.path.join(dep, "wrangler.jsonc")))
            rc5, _, ro5 = rr("secrets")
            check("v0.7.0 relay.py: --poller-only persists across redeploy, skips Parallel secrets & ambient API key, --full restores strict secrets",
                  rc1 == 0 and rj1.get("mode") == "poller-only" and wcfg1["vars"]["RELAY_MODE"] == "poller-only"
                  and setup1["push"]["mode"] == "poller-only"
                  and rc2 == 0 and rj2.get("mode") == "poller-only" and wcfg2["vars"]["RELAY_MODE"] == "poller-only"
                  and rc3 == 0 and rj3.get("mode") == "poller-only" and rj3.get("set") == []
                  and "PARALLEL_API_KEY" not in wr_st.get("secrets", {})
                  and rc4 == 0 and rj4.get("mode") == "full" and wcfg4["vars"]["RELAY_MODE"] == "full"
                  and rc5 != 0 and "PARALLEL_WEBHOOK_SECRET" in ro5,
                  f"1={rj1} 2={rj2} 3={rj3} wr={wr_st.get('secrets')} 4={rj4} 5={ro5}")
        finally:
            shutil.rmtree(rd, ignore_errors=True)

        # 13. v0.7.1 Watch alert lint without a 'what changed' header
        d_nohead_bad = os.path.join(e.dir, "nohead_bad.md")
        open(d_nohead_bad, "w").write(
            "X Watch · alert\n"
            "tldr: Wrangler change rumored.\n\n"
            "- Wrangler is being shut down next month.\n\n"
            "why it matters to you: affects deploys.\n"
        )
        nhb_c, nhb_d, *_ = R("lint", "xw", d_nohead_bad, "--kind", "alert")
        d_nohead_xbad = os.path.join(e.dir, "nohead_xbad.md")
        open(d_nohead_xbad, "w").write(
            "X Watch · alert\n"
            "tldr: Wrangler post seen.\n\n"
            "- Wrangler update ([post, Dec 9](https://x.com/random/status/99901))\n\n"
            "why it matters to you: affects deploys.\n"
        )
        nhxb_c, nhxb_d, *_ = R("lint", "xw", d_nohead_xbad, "--kind", "alert")
        d_nohead_bare = os.path.join(e.dir, "nohead_bare.md")
        open(d_nohead_bare, "w").write(
            "X Watch · alert\n"
            "tldr: Official X update.\n\n"
            "- cf 1.0 GA shipped per @agency.\n\n"
            "why it matters to you: affects deploys.\n"
        )
        nhbare_c, nhbare_d, *_ = R("lint", "xw", d_nohead_bare, "--kind", "alert")
        d_nohead_ok = os.path.join(e.dir, "nohead_ok.md")
        open(d_nohead_ok, "w").write(
            "X Watch · alert\n"
            "tldr: Official X update.\n\n"
            "- cf 1.0 GA shipped per @agency ([@agency, Dec 9](https://x.com/agency/status/99902))\n\n"
            "why it matters to you: affects deploys.\n"
        )
        nhok_c, nhok_d, *_ = R("lint", "xw", d_nohead_ok, "--kind", "alert")
        check("v0.7.1 Watch alert lint enforces link & X attribution even without a 'what changed' header",
              nhb_c == 3 and any("without a link" in p_ for p_ in nhb_d["problems"])
              and nhxb_c == 3 and any("X-only fact in 'alert'" in p_ for p_ in nhxb_d["problems"])
              and nhbare_c == 3 and any("without a link" in p_ for p_ in nhbare_d["problems"])
              and nhok_c == 0 and nhok_d["ok"] is True,
              f"bad={nhb_d} xbad={nhxb_d} bare={nhbare_d} ok={nhok_d}")

        # 14. v0.7.1 RSS >2 MB feed, gzip transfer, and strict max_bytes error
        import gzip as _gzip
        pad_desc = "x" * 2500
        big_items = "".join(
            f"<item><title>Workers release #{i}</title><link>https://example.org/r/{i}</link><description>{pad_desc}</description></item>"
            for i in range(950)
        )
        big_xml = f'<?xml version="1.0"?><rss version="2.0"><channel><title>Big</title>{big_items}</channel></rss>'
        assert len(big_xml.encode()) > 2_200_000
        big_gz = _gzip.compress(big_xml.encode())
        class _GzFeedHandler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/gz.xml":
                    self.send_response(200)
                    self.send_header("Content-Type", "application/rss+xml")
                    self.send_header("Content-Encoding", "gzip")
                    self.end_headers()
                    self.wfile.write(big_gz)
                elif self.path == "/plain.xml":
                    self.send_response(200)
                    self.send_header("Content-Type", "application/rss+xml")
                    self.end_headers()
                    try:
                        self.wfile.write(big_xml.encode())
                    except (BrokenPipeError, ConnectionResetError):
                        pass
                else:
                    self.send_response(404); self.end_headers()
            def log_message(self, *a): pass
        fsrv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _GzFeedHandler)
        threading.Thread(target=fsrv.serve_forever, daemon=True).start()
        try:
            R("new", "bigrss", "--title", "Big RSS", "--affects", "Track huge feeds", "--mode", "event")
            R("ext", "bigrss", "add", "sources", json.dumps({"name": "gz", "type": "rss", "url": f"http://127.0.0.1:{fsrv.server_port}/gz.xml", "match": r"\bWorkers\b"}))
            R("ext", "bigrss", "add", "sources", json.dumps({"name": "smallcap", "type": "rss", "url": f"http://127.0.0.1:{fsrv.server_port}/plain.xml", "max_bytes": 100000}))
            gc, gd, *_ = R("source", "run", "bigrss", "--name", "gz", "--dry-run")
            sc, sd, *_ = R("source", "run", "bigrss", "--name", "smallcap", "--dry-run")
            check("v0.7.1 RSS handles >2 MB gzipped feeds cleanly and reports clear max_bytes error on overflow",
                  gc == 0 and gd["sources"][0]["count"] == 950 and not gd["errors"]
                  and sc == 1 and sd["errors"]
                  and "exceeds 100000 byte limit" in (sd["errors"][0].get("error") or ""),
                  f"gz={gd} | cap={sd}")
        finally:
            fsrv.shutdown()

        # 15. v0.7.1 Monitor-free Watch child-description & child-brief wording vs monitor-enabled compat
        _, br_bigrss, *_ = R("brief", "bigrss")
        _, br_xw2, *_ = R("brief", "xw")
        _, br_mw2, *_ = R("brief", "mw")
        check("v0.7.1 child-description & child-brief drop phantom push/Tail Slap/X wording on monitor-free watches while keeping monitor-enabled unchanged",
              "my push routine" not in br_bigrss["description"]
              and "Tail Slap route" not in br_bigrss["description"]
              and "shared kit." in br_bigrss["description"]
              and "(bar, sources, schedule, extensions)" in br_bigrss["brief"]
              and "(bar, X sources, schedule, extensions)" in br_xw2["brief"]
              and "my push routine" not in br_xw2["description"]
              and "my push routine, my Tail Slap route" in br_mw2["description"]
              and "shared kit and relay." in br_mw2["description"],
              f"rss_desc={br_bigrss['description']} | mw_desc={br_mw2['description']}")

        # --- v0.7.2 regression suite (K-01..K-30) ---
        if KIT not in sys.path: sys.path.insert(0, KIT)
        import datetime as _dt
        import tracker as tk

        # 16. K-01: Large newest-first RSS feed (>1,000 items) idempotency, prepend, and transient empty feed preservation
        large_state = {"items": [(i, f"Release #{i}", f"https://large.test/r/{i}") for i in range(1200, 0, -1)], "empty": False}
        class _LargeRssHandler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/feed.xml":
                    body = '<?xml version="1.0"?><rss version="2.0"><channel><title>Large</title>'
                    if not large_state["empty"]:
                        body += "".join(f"<item><title>{t}</title><link>{u}</link></item>" for _, t, u in large_state["items"])
                    body += "</channel></rss>"
                    self.send_response(200); self.send_header("Content-Type", "application/rss+xml"); self.end_headers()
                    self.wfile.write(body.encode())
                else:
                    self.send_response(404); self.end_headers()
            def log_message(self, *a): pass
        lsrv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _LargeRssHandler)
        threading.Thread(target=lsrv.serve_forever, daemon=True).start()
        try:
            R("new", "largefeed", "--title", "Large Feed", "--affects", "Track huge changelog", "--mode", "event")
            R("ext", "largefeed", "add", "sources", json.dumps({"name": "cl", "type": "rss", "url": f"http://127.0.0.1:{lsrv.server_port}/feed.xml"}))
            c_r1, d_r1, *_ = R("source", "run", "largefeed", "--name", "cl", "--force")
            c_r2, d_r2, *_ = R("source", "run", "largefeed", "--name", "cl", "--force")
            large_state["items"].insert(0, (1201, "Release #1201", "https://large.test/r/1201"))
            c_r3, d_r3, *_ = R("source", "run", "largefeed", "--name", "cl", "--force")
            large_state["empty"] = True
            c_r4a, d_r4a, *_ = R("source", "run", "largefeed", "--name", "cl", "--force")
            large_state["empty"] = False
            c_r4b, d_r4b, *_ = R("source", "run", "largefeed", "--name", "cl", "--force")
            check("v0.7.2 K-01 large newest-first RSS (1,200 items): baselines silently, 0 on identical poll, 1 on prepend, empty feed preserves seen",
                  c_r1 == 0 and d_r1["new_events"] == [] and d_r1["baselined"].get("cl") == 1200
                  and c_r2 == 0 and d_r2["new_events"] == []
                  and c_r3 == 0 and len(d_r3["new_events"]) == 1 and "1201" in d_r3["new_events"][0]["content"]
                  and c_r4a == 0 and d_r4a["new_events"] == []
                  and c_r4b == 0 and d_r4b["new_events"] == [],
                  f"r1={d_r1.get('baselined')} r2={len(d_r2.get('new_events', []))} r3={d_r3.get('new_events')} r4b={len(d_r4b.get('new_events', []))}")
        finally:
            lsrv.shutdown()

        # 17. K-02, K-03, K-04, K-05: Watch alert prose/numbered/• lint, headerless repeats & mode:both re-alert, what would flip it, OFFICIAL_X_RE handle matching
        d_prose = os.path.join(e.dir, "prose.md")
        open(d_prose, "w").write("X Watch · alert\ntldr: Change rumored.\n\nWrangler is being shut down next month.\n\nwhy it matters to you: affects deploys.\n")
        p_c, p_d, *_ = R("lint", "xw", d_prose, "--kind", "alert")
        pr_c, *_ = R("report", "xw", d_prose, "--kind", "alert", "--strict")
        d_num = os.path.join(e.dir, "num.md")
        open(d_num, "w").write("X Watch · alert\ntldr: Change rumored.\n\n1. Wrangler is being shut down next month.\n\nwhy it matters to you: affects deploys.\n")
        n_c, n_d, *_ = R("lint", "xw", d_num, "--kind", "alert")
        d_num2 = os.path.join(e.dir, "num2.md")
        open(d_num2, "w").write("X Watch · alert\ntldr: Change rumored.\n\n1) Wrangler is being shut down next month.\n\nwhy it matters to you: affects deploys.\n")
        n2_c, n2_d, *_ = R("lint", "xw", d_num2, "--kind", "alert")
        d_bul = os.path.join(e.dir, "bul.md")
        open(d_bul, "w").write("X Watch · alert\ntldr: Change rumored.\n\n• Wrangler is being shut down next month.\n\nwhy it matters to you: affects deploys.\n")
        b_c, b_d, *_ = R("lint", "xw", d_bul, "--kind", "alert")
        check("v0.7.2 K-02 Watch alert lint & report --strict reject unsourced prose, numbered (1. / 1)), and • bullets",
              p_c == 3 and pr_c == 3 and any("no sourced fact" in x for x in p_d["problems"])
              and n_c == 3 and any("without a link" in x for x in n_d["problems"])
              and n2_c == 3 and any("without a link" in x for x in n2_d["problems"])
              and b_c == 3 and any("without a link" in x for x in b_d["problems"]),
              f"prose={p_d} num={n_d} num2={n2_d} bul={b_d}")

        # Numbered sourced alert passes lint AND triggers repeats; headerless alert triggers repeats; headerless mode:both digest triggers re-alert
        R("opened", "rssw", "https://example.org/rel-v1", "https://example.org/rel-v2")
        d_numok = os.path.join(e.dir, "numok.md")
        open(d_numok, "w").write("RSS Feed · alert\ntldr: v1 shipped.\n\n1. Release v1 is live ([notes, Dec 9](https://example.org/rel-v1))\n\nwhy it matters to you: impacts upgrades.\n")
        no1_c, no1_d, *_ = R("lint", "rssw", d_numok, "--kind", "alert")
        nr1_c, *_ = R("report", "rssw", d_numok, "--kind", "alert", "--strict")
        no2_c, no2_d, *_ = R("lint", "rssw", d_numok, "--kind", "alert")
        d_dig_realert = os.path.join(e.dir, "dig_realert.md")
        open(d_dig_realert, "w").write("RSS Feed · digest Dec 9\ntldr: Daily recap.\n\n- Release v1 is live ([notes, Dec 9](https://example.org/rel-v1))\n\nwhy it matters to you: impacts upgrades.\n")
        dr_c, dr_d, *_ = R("lint", "rssw", d_dig_realert, "--kind", "digest")
        check("v0.7.2 K-03 numbered & headerless alerts trigger repeats; headerless mode:both digest triggers re-alert",
              no1_c == 0 and nr1_c == 0 and no2_c == 0 and len(no2_d.get("repeats") or []) == 1
              and dr_c == 3 and any("re-alert" in x for x in dr_d["problems"]),
              f"no1={no1_d} no2={no2_d} dr={dr_d}")

        # K-04: what would flip it bullets on labeled-signal Watch pass lint and do not trigger repeats
        R("new", "sigw", "--title", "Crypto Signal", "--affects", "Track BTC", "--mode", "event")
        R("ext", "sigw", "set", 'report={"signal":{"kind":"lean","labels":["bullish","bearish","neutral"],"require_sources":true,"confidence":true,"disclaimer":"opinion, not advice"}}')
        R("opened", "sigw", "https://example.org/flows")
        d_sig = os.path.join(e.dir, "sig.md")
        open(d_sig, "w").write(
            "Crypto Signal · alert\n"
            "tldr: ETF inflows turned positive.\n\n"
            "what changed\n"
            "- Spot BTC ETF net inflows hit $420m ([farside, Dec 9](https://example.org/flows))\n\n"
            "lean (opinion, not advice): bullish, medium (~60%), per [farside](https://example.org/flows)\n\n"
            "what would flip it\n"
            "- Two straight days of net outflows above $200m\n"
            "- Spot price closing back below $90k\n"
        )
        sg1_c, sg1_d, *_ = R("lint", "sigw", d_sig, "--kind", "alert")
        R("report", "sigw", d_sig, "--kind", "alert", "--strict")
        sg2_c, sg2_d, *_ = R("lint", "sigw", d_sig, "--kind", "alert")
        check("v0.7.2 K-04 what would flip it bullets pass lint cleanly on labeled-signal Watch and are excluded from repeats",
              sg1_c == 0 and sg1_d["ok"] is True
              and all("outflows" not in r_.get("line", "") for r_ in (sg2_d.get("repeats") or [])),
              f"sg1={sg1_d} sg2={sg2_d}")

        # K-05: OFFICIAL_X_RE rejects non-official / mismatched handle, accepts matching handle and /i/status/
        def _x_draft(line):
            fp = os.path.join(e.dir, "xattr.md")
            open(fp, "w").write(f"X Watch · alert\ntldr: Update.\n\nwhat changed\n- {line}\n\nwhy it matters to you: matters.\n")
            return R("lint", "xw", fp, "--kind", "alert")
        xa1_c, xa1_d, *_ = _x_draft("Unverified, non-official chatter (https://x.com/someguy/status/1)")
        xa2_c, xa2_d, *_ = _x_draft("Policy shift per @agency (https://x.com/random/status/1)")
        xa3_c, xa3_d, *_ = _x_draft("Policy shift per @agency (https://x.com/agency/status/1)")
        xa4_c, xa4_d, *_ = _x_draft("Policy shift per @agency (https://x.com/i/status/2)")
        check("v0.7.2 K-05 OFFICIAL_X_RE rejects non-official & mismatched handle, accepts matching handle and /i/status/",
              xa1_c == 3 and xa2_c == 3 and xa3_c == 0 and xa4_c == 0,
              f"non={xa1_d} mismatch={xa2_d} ok={xa3_d} istatus={xa4_d}")

        # 18. K-12, K-13, K-14, K-15, K-16: winddown, orphans, and set safety
        e_safe = Env()
        try:
            T_s = os.path.join(e_safe.dir, "trackers")
            Rs = lambda *a, extra=None: e_safe.run(*a, extra=extra)
            # Empty TRACKERS_DIR -> orphans clean=True, checks_complete=True, monitors_checked=False; --cancel still fails
            oe_c, oe_d, *_ = Rs("orphans", extra=no_cli)
            oec_c, _, oec_o, _ = Rs("orphans", "--cancel", "monitor_nope", "--yes", extra=no_cli)
            # K-12a: missing push.relay_url on story with push/relay_sched -> winddown exits 1, verified_zero False, retains push/relay_sched
            Rs("new", "norelay", "--title", "No Relay", "--affects", "test", "--mode", "event", extra=no_cli)
            Rs("set", "norelay", 'push={"relay_url":"https://old.test/"}', 'relay_sched={"applied_at":"2026-12-09T10:00:00"}', extra=no_cli)
            w_nr_c, w_nr_d, *_ = Rs("winddown", "--slug", "norelay", "--yes", extra=no_cli)
            cfg_nr = json.load(open(os.path.join(T_s, "norelay", "tracker.json")))
            # K-12b: single-route relay.forget failure (no admin key, no secret) -> exit 1, verified_zero False, left non-empty
            os.makedirs(T_s, exist_ok=True)
            json.dump({"install_id": "inst_s", "push": {"relay_url": "https://relay.test/"}}, open(os.path.join(T_s, "_setup.json"), "w"))
            Rs("new", "sroute", "--title", "Single Route", "--affects", "test", "--mode", "event", "--monitor")
            Rs("set", "sroute", 'monitor.id="monitor_sr1"', 'push={"relay_url":"https://relay.test/"}')
            w_sr_c, w_sr_d, *_ = Rs("winddown", "--slug", "sroute", "--yes",
                                    extra={"RELAY_ADMIN_KEY_FILE": os.path.join(e_safe.dir, "absent.key"), "PARALLEL_WEBHOOK_SECRET": ""})
            # K-13: missing PARALLEL_CLI on monitored story -> exit 1, valid JSON, verified_zero False, no traceback
            Rs("new", "miscli", "--title", "Miss CLI", "--affects", "test", "--mode", "event", "--monitor")
            Rs("set", "miscli", 'monitor.id="monitor_mc1"')
            w_mc_c, w_mc_d, w_mc_out, w_mc_err = Rs("winddown", "--slug", "miscli", "--yes", extra={"PARALLEL_CLI": "/nonexistent/parallel-cli"})
            # K-15: set monitor.id=null refused while FAKE_CLI says active, allowed when cancelled
            Rs("new", "actmon", "--title", "Act Mon", "--affects", "test", "--mode", "event", "--monitor")
            Rs("set", "actmon", 'monitor.id="monitor_act1"')
            sa_fail_c, _, sa_fail_o, _ = Rs("set", "actmon", "monitor.id=null", "monitor=null", extra={"FAKE_MON_STATUS": "active"})
            sa_ok_c, *_ = Rs("set", "actmon", "monitor.id=null", "monitor=null", extra={"FAKE_MON_STATUS": "cancelled"})
            # K-14: monitor upgrade stranding story_<slug> route/schedule -> orphans flags stray_routes & stray_schedules
            ak_f = os.path.join(e_safe.dir, "admin.key"); open(ak_f, "w").write("k" * 32); os.chmod(ak_f, 0o600)
            class _StrayRelay(http.server.BaseHTTPRequestHandler):
                def do_POST(self):
                    _ = json.loads(self.rfile.read(int(self.headers["content-length"])))
                    body = {"routes": [{"monitor_id": "monitor_upg1", "tracker": "upgst", "agent": "U"},
                                       {"monitor_id": "story_upgst", "tracker": "upgst", "agent": "U"}],
                            "schedules": {"monitor_upg1": {"tracker": "upgst"}, "story_upgst": {"tracker": "upgst"}, "story_sched_only": {"tracker": "gone"}}}
                    raw = json.dumps(body).encode()
                    self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(raw)
                def log_message(self, *a): pass
            ssrv = http.server.HTTPServer(("127.0.0.1", 0), _StrayRelay)
            threading.Thread(target=ssrv.serve_forever, daemon=True).start()
            try:
                json.dump({"install_id": "inst_s", "push": {"relay_url": f"http://127.0.0.1:{ssrv.server_port}/"}}, open(os.path.join(T_s, "_setup.json"), "w"))
                Rs("new", "upgst", "--title", "Upgraded", "--affects", "test", "--mode", "event", "--monitor")
                Rs("set", "upgst", 'monitor.id="monitor_upg1"')
                ou_c, ou_d, *_ = Rs("orphans", extra={"RELAY_ADMIN_KEY_FILE": ak_f, "FAKE_MONITORS": json.dumps([{"monitor_id": "monitor_upg1", "status": "active", "metadata": {"tracker": "upgst", "install_id": "inst_s"}}])})
            finally:
                ssrv.shutdown()
            check("v0.7.2 K-12..K-16 winddown, orphans, and set safety invariants",
                  oe_c == 0 and oe_d["clean"] is True and oe_d["checks_complete"] is True and oe_d["monitors_checked"] is False and oec_c != 0
                  and w_nr_c == 1 and w_nr_d["verified_zero"] is False and bool(cfg_nr.get("push")) and bool(cfg_nr.get("relay_sched"))
                  and w_sr_c == 1 and w_sr_d["verified_zero"] is False and bool(w_sr_d.get("left"))
                  and w_mc_c == 1 and isinstance(w_mc_d, dict) and w_mc_d["verified_zero"] is False and "Traceback" not in (w_mc_out + w_mc_err)
                  and sa_fail_c != 0 and "active" in sa_fail_o and sa_ok_c == 0
                  and ou_c == 0 and ou_d["clean"] is False
                  and any(x["monitor_id"] == "story_upgst" for x in ou_d["stray_routes"])
                  and any(x["monitor_id"] == "story_sched_only" for x in (ou_d.get("stray_schedules") or [])),
                  f"oe={oe_d.get('checks_complete')} nr={w_nr_d} sr={w_sr_d} mc={w_mc_d} sa=({sa_fail_c},{sa_ok_c}) ou=({ou_d.get('stray_routes')},{ou_d.get('stray_schedules')})")
        finally:
            e_safe.close()

        # 19. K-17, K-18, K-19, K-20: Timezone, active hours, sweep_crons close_h, weekend health, and "on scheduled sweeps"
        e_tz = Env()
        try:
            Rtz = lambda *a, extra=None: e_tz.run(*a, extra={**no_cli, **(extra or {})})
            bad_tz_c, _, bad_tz_o, _ = Rtz("setup", "--tz", "Mars/Olympus")
            ok_tz_c, *_ = Rtz("setup", "--tz", "Asia/Tokyo")
            Rtz("new", "jpw", "--title", "Tokyo Watch", "--affects", "test", "--mode", "event", "--host", "child")
            Rtz("ext", "jpw", "add", "sources", json.dumps({"name": "r", "type": "rss", "url": "https://example.org/jp.xml"}))
            _, br_jp, *_ = Rtz("brief", "jpw")
            # Weekly Friday 08:00 Tokyo digest: Thursday 23:00 UTC == Friday 08:00+09:00
            prev_root = tk.ROOT
            tk.ROOT = os.path.join(e_tz.dir, "trackers")
            try:
                c_wk = {"mode": "scheduled", "schedule": {"every_days": 7, "weekday": 4, "hour": 8, "minute": 0}}
                due_utc = tk.is_due(c_wk, {}, _dt.datetime(2026, 12, 10, 23, 0, tzinfo=_dt.timezone.utc))
                due_jst = tk.is_due(c_wk, {}, _dt.datetime(2026, 12, 11, 8, 0, tzinfo=_dt.timezone(_dt.timedelta(hours=9))))
                # Held mode:scheduled 08:30 daily digest with 09:00-17:00 hold window -> opening wake 0 9 * * *
                Rtz("new", "heldd", "--title", "Held Digest", "--affects", "test", "--mode", "scheduled", "--every-days", "1", "--hour", "8", "--minute", "30")
                Rtz("hours", "heldd", "set", "--window", "09:00-17:00", "--tz", "America/New_York", "--quiet", "hold")
                _, br_held, *_ = Rtz("brief", "heldd")
                # Minute-aware hours set + mode:scheduled omits sweep warning
                Rtz("new", "minh", "--title", "Min Check", "--affects", "test", "--mode", "scheduled", "--every-days", "1", "--hour", "8", "--minute", "30")
                _, h_in, *_ = Rtz("hours", "minh", "set", "--window", "08:15-17:45", "--tz", "America/New_York", "--quiet", "hold")
                Rtz("set", "minh", "schedule.hour=22", "schedule.minute=30")
                _, h_out, *_ = Rtz("hours", "minh", "set", "--window", "07:00-22:15", "--tz", "America/New_York", "--quiet", "hold")
                # Monitor night_frequency with 07:15-22:45 -> close run is 15 23, not 15 22
                c_nf = {"mode": "event", "monitor": {"id": "monitor_nf1", "frequency": "1h"},
                        "active_hours": {"start": "07:15", "end": "22:45", "tz": "America/New_York", "quiet": "hold", "night_frequency": "12h"}}
                nf_crons = tk.sweep_crons(c_nf)
                # Weekday-only mon-fri hold story: Fri 21:00 -> ok Sat 23:30 & Mon 06:59; Wed 21:00 -> overdue Sat
                tz_ny = tk.zone("America/New_York")
                c_wd = {"status": "active", "mode": "event", "monitor": None,
                        "active_hours": {"start": "07:00", "end": "22:00", "days": "mon-fri", "tz": "America/New_York", "quiet": "hold"}}
                fri_run = _dt.datetime(2026, 12, 11, 21, 0, tzinfo=tz_ny).isoformat()
                wed_run = _dt.datetime(2026, 12, 9, 21, 0, tzinfo=tz_ny).isoformat()
                h_sat = tk.story_health("wd", c_wd, {"last_run": {"at": fri_run, "result": "quiet"}}, _dt.datetime(2026, 12, 12, 23, 30, tzinfo=tz_ny))
                h_mon = tk.story_health("wd", c_wd, {"last_run": {"at": fri_run, "result": "quiet"}}, _dt.datetime(2026, 12, 14, 6, 59, tzinfo=tz_ny))
                h_wed_sat = tk.story_health("wd", c_wd, {"last_run": {"at": wed_run, "result": "quiet"}}, _dt.datetime(2026, 12, 12, 12, 0, tzinfo=tz_ny))
            finally:
                tk.ROOT = prev_root
            check("v0.7.2 K-17..K-20 timezone setup/is_due, held scheduled wake, minute-aware hours, night close_h, weekend health, and sweep phrasing",
                  bad_tz_c != 0 and "unknown time zone" in bad_tz_o and ok_tz_c == 0
                  and br_jp["schedule"]["zone"] == "Asia/Tokyo"
                  and "on scheduled sweeps" in br_jp["description"] and "on scheduled sweeps" in br_jp["brief"]
                  and "as news lands" in br_rssp["description"] and "as news lands" in br_mw2["description"]
                  and due_utc is True and due_jst is True
                  and br_held["schedule"]["digest_cron"] == "0 9 * * *"
                  and not (h_in.get("warnings") or [])
                  and any("outside the window" in w_ for w_ in (h_out.get("warnings") or [])) and not any("sweep" in w_.lower() for w_ in (h_out.get("warnings") or []))
                  and "15 7,23 * * *" == nf_crons["push_on"] and "15 22" not in nf_crons["push_on"]
                  and h_sat["state"] == "ok" and h_mon["state"] == "ok" and h_wed_sat["state"] == "overdue",
                  f"jp_zone={br_jp['schedule'].get('zone')} held={br_held['schedule']} h_in={h_in.get('warnings')} h_out={h_out.get('warnings')} nf={nf_crons} wd=({h_sat},{h_mon},{h_wed_sat})")
        finally:
            e_tz.close()

        # 20. K-21, K-23, K-24, K-25, K-26: brief capabilities, profiles, host-scoped canon_url, RSS/Atom/ISO-8859/RDF/partial_errors, xfilter, redaction
        # Non-X monitor-free Watch omits "what's on X"; X Watch & monitor Watch retain it; sole RSS with push:{} offers push_on; monitor+plain RSS forces push_off
        R("new", "rsspu", "--title", "RSS Push Empty", "--affects", "test", "--mode", "event", "--host", "child")
        R("ext", "rsspu", "add", "sources", json.dumps({"name": "f", "type": "rss", "url": "https://example.org/f.xml", "push": {}}))
        _, br_rsspu, *_ = R("brief", "rsspu")
        R("new", "monrss", "--title", "Mon Plain RSS", "--affects", "test", "--mode", "event", "--host", "child", "--monitor")
        R("ext", "monrss", "add", "sources", json.dumps({"name": "f", "type": "rss", "url": "https://example.org/f.xml"}))
        _, br_monrss, *_ = R("brief", "monrss")
        # K-23: adopt/set reading-list monitor refused; custom --monitor keeps custom name + enroll-brief without monitor-free wording
        ad_rl_c, _, ad_rl_o, _ = R("adopt", "badrl", "--profile", "reading-list", "--monitor", "monitor_1", "--agent-id", "a", "--agent-name", "B", "--title", "B", "--affects", "t")
        R("new", "rl1", "--title", "RL One", "--affects", "test", "--mode", "scheduled", "--profile", "reading-list")
        set_rl_c, _, set_rl_o, _ = R("set", "rl1", 'monitor.id="monitor_1"')
        R("new", "custm", "--title", "Custom Mon", "--affects", "test", "--mode", "event", "--profile", "custom", "--monitor", "--host", "child")
        _, br_custm, *_ = R("brief", "custm")
        check("v0.7.2 K-21 & K-23 brief X/push_on/push_off accuracy, reading-list monitor blocks, and custom --monitor enroll-brief wording",
              "what's on X" not in br_bigrss["description"] and "what's on X" in br_xw2["description"] and "what's on X" in br_mw2["description"]
              and "with Tail Slap on (one backstop sweep)" in br_rsspu["brief"]
              and "with Tail Slap on (one backstop sweep)" not in br_monrss["brief"] and "sources without `push` only run on a sweep" in br_monrss["brief"]
              and ad_rl_c != 0 and set_rl_c != 0
              and br_custm["name"] == "Custom Mon" and "monitor-free" not in br_custm["brief"] and "No Parallel monitor is created" not in br_custm["brief"],
              f"big={br_bigrss['description']} rsspu={br_rsspu['brief']} monrss={br_monrss['brief']} custm={br_custm}")

        # K-24: host-scoped tracking param stripping
        check("v0.7.2 K-24 norm_link preserves ?s= on generic sites while stripping ?s= and ?t= on x.com",
              tk.norm_link("https://example.org/?s=nvda") != tk.norm_link("https://example.org/?s=crypto")
              and tk.norm_link("https://x.com/u/status/1?s=20&t=abc") == "https://x.com/u/status/1",
              f"gen1={tk.norm_link('https://example.org/?s=nvda')} x={tk.norm_link('https://x.com/u/status/1?s=20&t=abc')}")

        # K-25 & K-26: ISO-8859-1 RSS, Atom rel="alternate", RSS 1.0/RDF, title-only match, partial_errors, xfilter pretty/error, secret scrubbing
        iso_xml = ('<?xml version="1.0" encoding="ISO-8859-1"?><rss version="2.0"><channel>'
                   '<item><title>Caf\xe9 M\xfcnchen Release</title><link>https://iso.test/1</link><description>body mentions secretword</description></item>'
                   '<item><title>Unrelated Post</title><link>https://iso.test/2</link><description>body mentions Caf\xe9</description></item>'
                   '</channel></rss>').encode("latin-1")
        atom_xml = (b'<?xml version="1.0" encoding="utf-8"?><feed xmlns="http://www.w3.org/2005/Atom">'
                    b'<entry><title>Atom Entry</title>'
                    b'<link rel="self" href="https://atom.test/self"/>'
                    b'<link rel="replies" href="https://atom.test/replies"/>'
                    b'<link rel="alternate" type="text/html" href="https://atom.test/post"/></entry></feed>')
        rdf_xml = (b'<?xml version="1.0" encoding="utf-8"?><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns="http://purl.org/rss/1.0/">'
                   b'<item><title>RDF Item</title><link>https://rdf.test/1</link></item></rdf:RDF>')
        class _FeedVarHandler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/iso":
                    self.send_response(200); self.send_header("Content-Type", "application/rss+xml; charset=ISO-8859-1"); self.end_headers(); self.wfile.write(iso_xml)
                elif self.path == "/atom":
                    self.send_response(200); self.send_header("Content-Type", "application/atom+xml"); self.end_headers(); self.wfile.write(atom_xml)
                elif self.path == "/rdf":
                    self.send_response(200); self.send_header("Content-Type", "application/rdf+xml"); self.end_headers(); self.wfile.write(rdf_xml)
                elif self.path.startswith("/dead"):
                    self.send_response(500); self.end_headers()
                else:
                    self.send_response(404); self.end_headers()
            def log_message(self, *a): pass
        vsrv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _FeedVarHandler)
        threading.Thread(target=vsrv.serve_forever, daemon=True).start()
        try:
            base_u = f"http://127.0.0.1:{vsrv.server_port}"
            R("new", "feedvar", "--title", "Feed Vars", "--affects", "test", "--mode", "event")
            R("ext", "feedvar", "add", "sources", json.dumps({"name": "iso", "type": "rss", "url": f"{base_u}/iso", "match": r"Caf\xe9"}))
            R("ext", "feedvar", "add", "sources", json.dumps({"name": "atom", "type": "rss", "url": f"{base_u}/atom"}))
            R("ext", "feedvar", "add", "sources", json.dumps({"name": "rdf", "type": "rss", "url": f"{base_u}/rdf"}))
            R("ext", "feedvar", "add", "sources", json.dumps({"name": "multi", "type": "rss", "urls": [f"{base_u}/rdf", f"{base_u}/dead?token=supersecret999"]}))
            R("ext", "feedvar", "add", "sources", json.dumps({"name": "secretfail", "type": "rss", "url": f"http://user:pass123@127.0.0.1:{vsrv.server_port}/dead?api_key=tok_hidden_456"}))
            _, d_iso, *_ = R("source", "run", "feedvar", "--name", "iso", "--dry-run")
            _, d_atom, *_ = R("source", "run", "feedvar", "--name", "atom", "--dry-run")
            _, d_rdf, *_ = R("source", "run", "feedvar", "--name", "rdf", "--dry-run")
            c_m, d_m, out_m, _ = R("source", "run", "feedvar", "--name", "multi", "--dry-run")
            c_sf, d_sf, out_sf, _ = R("source", "run", "feedvar", "--name", "secretfail", "--dry-run")
            # xfilter pretty JSON & error-only JSON
            xf_pretty = os.path.join(e.dir, "xf_pretty.json"); open(xf_pretty, "w").write('{\n  "data": []\n}\n')
            xf_err = os.path.join(e.dir, "xf_err.json"); open(xf_err, "w").write('{"errors": [{"message": "Unauthorized"}]}')
            r_xfp = subprocess.run([sys.executable, XFILTER, xf_pretty, "--state", os.path.join(e.dir, "xfs1.json")], capture_output=True, text=True)
            r_xfe = subprocess.run([sys.executable, XFILTER, xf_err, "--state", os.path.join(e.dir, "xfs2.json")], capture_output=True, text=True)
            # scrub redacts Bearer & whsec_
            scrubbed = tk.scrub("auth Bearer abc.def.ghi and whsec_secretvalue123456")
            check("v0.7.2 K-25 & K-26 ISO-8859-1, Atom rel=alternate, RSS 1.0/RDF, title-only match, partial_errors, xfilter, and secret scrubbing",
                  d_iso["sources"][0]["count"] == 1 and "Café München" in d_iso["sources"][0]["sample"][0]["title"]
                  and d_atom["sources"][0]["count"] == 1 and d_atom["sources"][0]["sample"][0]["url"] == "https://atom.test/post"
                  and d_rdf["sources"][0]["count"] == 1 and d_rdf["sources"][0]["sample"][0]["url"] == "https://rdf.test/1"
                  and c_m == 0 and d_m["errors"] == [] and len(d_m.get("partial_errors") or []) == 1
                  and "supersecret999" not in out_m
                  and c_sf == 1 and "pass123" not in out_sf and "tok_hidden_456" not in out_sf
                  and r_xfp.returncode == 0 and r_xfe.returncode == 4
                  and "abc.def.ghi" not in scrubbed and "whsec_secretvalue123456" not in scrubbed,
                  f"iso={d_iso} atom={d_atom} rdf={d_rdf} multi={d_m} sf={out_sf} xf=({r_xfp.returncode},{r_xfe.returncode}) sc={scrubbed}")
        finally:
            vsrv.shutdown()

        # 21. K-07, K-08, K-09: relay.py teardown gating + setup cleanup, skip->deploy custom --name, and origin pinning
        rd2 = tempfile.mkdtemp(prefix="v072-relay-cli-")
        try:
            fw2 = os.path.join(rd2, "fake-wrangler"); open(fw2, "w").write(FAKE_WRANGLER); os.chmod(fw2, 0o755)
            st2 = os.path.join(rd2, "wr-state.json"); dep2 = os.path.join(rd2, "relay-deploy"); td2 = os.path.join(rd2, "trackers")
            base2 = {k: v for k, v in os.environ.items() if k not in ("CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID", "PARALLEL_API_KEY", "PARALLEL_WEBHOOK_SECRET", "ROUTINE_WEBHOOK_URL", "ROUTINE_SENDER_KEY", "RELAY_ADMIN_KEY_FILE", "RELAY_NAME")}
            renv2 = {**base2, "RELAY_WRANGLER": f"{sys.executable} {fw2}", "FAKE_WR_STATE": st2, "RELAY_DEPLOY_DIR": dep2, "TRACKERS_DIR": td2, "PYTHONDONTWRITEBYTECODE": "1"}
            def rr2(*args, extra=None):
                r = subprocess.run([sys.executable, RELAY, *args], capture_output=True, text=True, env={**renv2, **(extra or {})}, timeout=60)
                try: data = json.loads(r.stdout)
                except json.JSONDecodeError: data = None
                return r.returncode, data, r.stdout + r.stderr
            # K-08: setup --step relay --status skip -> deploy --name custom-relay --poller-only
            subprocess.run([sys.executable, TK, "setup", "--step", "relay", "--status", "skip", "--note", "skipped"], capture_output=True, text=True, env={**renv2, **no_cli}, check=True)
            dc_c, dc_j, dc_o = rr2("deploy", "--name", "custom-relay", "--poller-only", "--skip-install")
            s_after_dep = json.load(open(os.path.join(td2, "_setup.json")))
            rr2("admin-key")
            kf2 = os.path.join(td2, "_relay", "admin.key")
            # K-09: evil --relay origin fails before reading admin.key or hitting server
            evil_hits = []
            class _EvilH(http.server.BaseHTTPRequestHandler):
                def do_POST(self): evil_hits.append(self.path); self.send_response(200); self.end_headers(); self.wfile.write(b"{}")
                def do_GET(self): evil_hits.append(self.path); self.send_response(200); self.end_headers(); self.wfile.write(b"{}")
                def log_message(self, *a): pass
            esrv = http.server.HTTPServer(("127.0.0.1", 0), _EvilH)
            threading.Thread(target=esrv.serve_forever, daemon=True).start()
            try:
                evil_url = f"http://127.0.0.1:{esrv.server_port}/"
                ev1_c, _, ev1_o = rr2("route", "ls", "--relay", evil_url)
                ev2_c, _, ev2_o = rr2("route", "add", "story_x", "--relay", evil_url, "--routine-id", "R1", "--routine-url", "https://r.test/h", "--tracker", "x", extra={"ROUTINE_WEBHOOK_SECRET_R1": "sk_never_sent"})
                ev3_c, _, ev3_o = rr2("sched", "get", "story_x", "--relay", evil_url)
                ev4_c, _, ev4_o = rr2("items", "story_x", "--source", "xp", "--relay", evil_url)
            finally:
                esrv.shutdown()
            # K-07a: failed Worker delete preserves KV, admin.key, and push.relay_url
            tf_c, tf_j, tf_o = rr2("teardown", "--yes", extra={"FAKE_DELETE_FAIL": "1"})
            wr_after_fail = json.load(open(st2))
            s_after_fail = json.load(open(os.path.join(td2, "_setup.json")))
            kf_after_fail = os.path.exists(kf2)
            # K-07b: successful teardown clears relay_url/mode/version/worker while keeping account_id, and orphans returns checks_complete: True
            ts_c, ts_j, ts_o = rr2("teardown", "--yes")
            s_after_ok = json.load(open(os.path.join(td2, "_setup.json")))
            o_after = subprocess.run([sys.executable, TK, "orphans"], capture_output=True, text=True, env={**renv2, **no_cli})
            o_after_j = json.loads(o_after.stdout)
            check("v0.7.2 K-07..K-09 relay.py skip->deploy custom name, origin pinning, and teardown gating/setup cleanup",
                  dc_c == 0 and s_after_dep["push"]["worker"] == "custom-relay" and s_after_dep["push"]["ok"] is True
                  and s_after_dep["push"]["status"] == "ok" and "skipped" not in str(s_after_dep["push"].get("note", ""))
                  and all(c_ != 0 for c_ in (ev1_c, ev2_c, ev3_c, ev4_c)) and evil_hits == []
                  and tf_c == 1 and tf_j["verified_zero"] is False and len(wr_after_fail["kv"]) == 1
                  and kf_after_fail and bool(s_after_fail["push"].get("relay_url"))
                  and ts_c == 0 and ts_j["verified_zero"] is True and not os.path.exists(kf2)
                  and "relay_url" not in s_after_ok["push"] and "mode" not in s_after_ok["push"]
                  and "version" not in s_after_ok["push"] and "worker" not in s_after_ok["push"]
                  and bool(s_after_ok["push"].get("account_id"))
                  and o_after.returncode == 0 and o_after_j["checks_complete"] is True,
                  f"dep={s_after_dep.get('push')} evil=({ev1_c},{ev2_c},{ev3_c},{ev4_c},hits={evil_hits}) fail=({tf_j},kv={wr_after_fail['kv']}) ok=({ts_j},setup={s_after_ok.get('push')},orph={o_after_j})")
        finally:
            shutil.rmtree(rd2, ignore_errors=True)
    finally:
        e.close()
