"""v0.5.0 offline tests: Tail Slap schedules (monitor.trigger, push sources), rss urls/exclude/outlets, price via yahoo,
x_profiles, adopt --no-shadow/--trigger, cutover steps and brief, relay.py sched/items/old-worker. Run through tests/test_kit.py."""
import http.server, importlib.util, json, os, subprocess, sys, threading, urllib.parse

def _mod(tk):
    spec = importlib.util.spec_from_file_location("tracker_v050", tk); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m

def _w(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f: f.write(text)
    return path

ADMIN = "rk_" + "t" * 40
def _servers(state):
    """One local server: Tail Slap admin (/admin/routes), Yahoo chart (/v8/...), Cloudflare schedules API (/client/v4/...)."""
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def _send(self, code, body):
            raw = json.dumps(body).encode(); self.send_response(code); self.send_header("content-type", "application/json"); self.end_headers(); self.wfile.write(raw)
        def _body(self): return json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)) or b"null")
        def do_GET(self):
            if self.path.startswith("/v8/finance/chart/"):
                q = state["quote"]; return self._send(200, {"chart": {"result": [{"meta": {"chartPreviousClose": q[0], "regularMarketPrice": q[1]}, "indicators": {"quote": [{"close": [q[1], None]}]}}]}})
            if self.path.endswith("/schedules"):
                return self._send(200, {"success": True, "result": {"schedules": [{"cron": c} for c in state["crons"].get(self.path.split("/")[-2], [])]}})
            if self.path.startswith("/client/v4/accounts/"): return self._send(200, {"success": True, "result": {}})
            self._send(404, {})
        def do_PUT(self):
            if self.path.endswith("/schedules"):
                state["crons"][self.path.split("/")[-2]] = [x["cron"] for x in self._body()]; state["cf_puts"].append(self.path.split("/")[-2])
                return self._send(200, {"success": True, "result": {}})
            self._send(404, {})
        def do_POST(self):
            b = self._body()
            if self.headers.get("authorization") != "Bearer " + ADMIN: return self._send(401, {"error": "bad admin key"})
            state["ops"].append(b); op = b.get("op"); mid = b.get("monitor_id")
            if op == "sched_put": state["sched"][mid] = b["sched"]; return self._send(200, {"ok": True, "monitor_id": mid, "pollers": [x["name"] for x in b["sched"].get("pollers", [])]})
            if op == "sched_get": return self._send(200, {"exists": mid in state["sched"], "sched": state["sched"].get(mid)})
            if op == "sched_del": return self._send(200, {"ok": True, "deleted": state["sched"].pop(mid, None) is not None})
            if op == "items": return self._send(200, {"untrusted": True, "batches": [{"text": "1. @FarsideUK https://x.com/FarsideUK/status/1"}], "cleared": bool(b.get("clear"))})
            self._send(400, {"error": "op"})
    srv = http.server.HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"

def run(check, Env, TK):
    tk = _mod(TK); e = Env(); T = os.path.join(e.dir, "trackers"); RP = os.path.join(os.path.dirname(TK), "relay", "relay.py")
    state = {"ops": [], "sched": {}, "quote": (100.0, 100.0), "crons": {"nvda-hook": ["*/10 * * * *"], "tail-slap": ["17 * * * *"]}, "cf_puts": []}
    srv, base = _servers(state)
    os.makedirs(os.path.join(T, "_relay"), mode=0o700, exist_ok=True)
    kf = _w(os.path.join(T, "_relay", "admin.key"), ADMIN); os.chmod(kf, 0o600)
    json.dump({"push": {"relay_url": base, "worker": "tail-slap", "routes": True}}, open(os.path.join(T, "_setup.json"), "w"))
    X = {"TRACKER_ALLOW_FILE_URLS": "1", "TRACKER_YAHOO_BASE": base}
    R = lambda *a, extra=None: e.run(*a, extra={**X, **(extra or {})})
    def RR(*a, extra=None):
        env = {k: v for k, v in os.environ.items() if k not in ("CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID")}
        r = subprocess.run([sys.executable, RP, *a], capture_output=True, text=True, timeout=60,
                           env={**env, "TRACKERS_DIR": T, "RELAY_CF_API": base + "/client/v4", **(extra or {})})
        try: d = json.loads(r.stdout)
        except ValueError: d = None
        return r.returncode, d, r.stdout + r.stderr
    try:
        # ---------------- trigger gaps -> stale freq_h
        g = tk.trigger_gap_h
        check("trigger gap: '8' daily = 24h, '8-20' = 12h, odd hours 7-23 = 8h, weekdays '8' = 72h",
              g({"hours": "8"}) == 24 and g({"hours": "8-20"}) == 12 and g({"hours": "7,9,11,13,15,17,19,21,23"}) == 8 and g({"hours": "8", "days": "weekdays"}) == 72)

        # ---------------- extensions: v0.5 fields validate
        R("new", "v5", "--title", "V5", "--affects", "a", "--mode", "event", "--host", "child"); R("set", "v5", 'monitor.id="monitor_v5"', 'monitor.frequency="30d"', 'owner={"agent_id":"ag5","agent_name":"V5 Watch"}')
        bad = [({"name": "u", "type": "url", "url": "https://a.test", "push": {}}, "can push"), ({"name": "p", "type": "price", "symbol": "NVDA", "threshold_pct": 5, "via": "robinhood", "push": {}}, "via \"yahoo\""),
               ({"name": "x", "type": "x_profiles", "rules": [{"h": ["a"]}]}, "runs only in Tail Slap"), ({"name": "s", "type": "sec_edgar", "cik": "1045810", "push": {}}, "own user_agent"),
               ({"name": "r", "type": "rss", "urls": ["https://a.test"], "exclude": "("}, "exclude: bad regex"), ({"name": "r", "type": "rss", "url": "https://a.test", "push": {"every_min": 5}}, "push.every_min")]
        res = []
        for src, want in bad:
            code, d, *_ = R("ext", "v5", "add", "sources", json.dumps(src)); res.append(code == 3 and any(want in x for x in d["errors"]))
        check("ext: push only on rss/sec/price(yahoo)/x_profiles, x_profiles needs push, pushed EDGAR needs its UA, regexes and every_min checked", all(res), res)

        # ---------------- rss: urls, News:Source outlet, exclude, source_match, one failing url tolerated, cross-feed dedup
        f1 = _w(os.path.join(e.dir, "f1.xml"), '<rss xmlns:News="https://www.bing.com/news/search?q=x"><channel>'
                '<item><title>Nvidia probe widens</title><link>https://n.test/1</link><News:Source>Reuters</News:Source></item>'
                '<item><title>Is Nvidia a buy?</title><link>https://n.test/2</link><News:Source>Reuters</News:Source></item>'
                '<item><title>Nvidia stock to buy now</title><link>https://n.test/3</link><News:Source>Motley Fool</News:Source></item></channel></rss>')
        f2 = _w(os.path.join(e.dir, "f2.xml"), '<rss><channel><item><title>Nvidia probe widens</title><link>https://n.test/1</link><source url="https://reuters.com">Reuters</source></item>'
                '<item><title>Nvidia names new CFO</title><link>https://n.test/4</link><source url="https://bloomberg.com">Bloomberg</source></item>'
                '<item><title>Nvidia delays 10-Q</title><link>https://n.test/5</link></item></channel></rss>')
        news = {"name": "news", "type": "rss", "urls": ["file://" + f1, "file://" + f2, "file:///nonexistent.xml"], "match": "nvidia", "exclude": "\\?\\s*$",
                "source_match": "reuters|bloomberg", "first_run": "emit", "push": {"every_min": 10, "min_gap_min": 30, "hours": "6-22"}}
        code, d, *_ = R("ext", "v5", "add", "sources", json.dumps(news)); check("ext add: rss with urls + push", code == 0, d)
        code, d, *_ = R("source", "run", "v5", "--name", "news", "--force")
        titles = sorted(x["citations"][0]["title"] for x in d["new_events"])
        check("rss urls: outlets from News:Source/<source>, exclude + source_match applied (no outlet passes), same URL across feeds once, a dead feed doesn't fail the run",
              code == 0 and titles == ["Nvidia delays 10-Q", "Nvidia names new CFO", "Nvidia probe widens"] and d["errors"] == [] and d["new_events"][0]["citations"][0].get("outlet") in ("Reuters", "Bloomberg"), d)

        # ---------------- Bing redirect links: a re-fetch with new per-fetch params, or the same headline from a 2nd query, is not new
        bg = lambda rows: _w(os.path.join(e.dir, "bing.xml"), "<rss><channel>" + "".join(f'<item><title>{t}</title><link>https://www.bing.com/news/apiclick.aspx?ref=FexRss&amp;url={urllib.parse.quote(u, safe="")}&amp;c={c}</link></item>' for u, t, c in rows) + "</channel></rss>")
        bf = bg([("https://r.test/a?utm_source=x", "Nvidia indicted smuggling case", 1)])
        R("ext", "v5", "add", "sources", json.dumps({"name": "bing", "type": "rss", "urls": ["file://" + bf], "match": "nvidia"}))
        c1, d1, *_ = R("source", "run", "v5", "--name", "bing", "--force")
        bg([("https://r.test/a", "Nvidia indicted smuggling case", 2), ("https://r.test/z", "Nvidia indicted: smuggling case!", 3), ("https://r.test/b", "Nvidia names new chief scientist", 4)])
        c2, d2, *_ = R("source", "run", "v5", "--name", "bing", "--force")
        check("rss: redirect links unwrap to the real URL (utm dropped) and headlines dedup across runs, so only the genuinely new story queues",
              c1 == 0 and d1["new_events"] == [] and c2 == 0 and [x["citations"][0]["url"] for x in d2["new_events"]] == ["https://r.test/b"], (d1, d2))

        # ---------------- price via yahoo (kit-run), reference last_alert + prev_close
        px = {"name": "px", "type": "price", "symbol": "NVDA", "threshold_pct": 5, "via": "yahoo", "reference": ["last_alert", "prev_close"], "push": {"every_min": 10, "hours": "4-19", "days": "weekdays"}}
        R("ext", "v5", "add", "sources", json.dumps(px))
        state["quote"] = (100.0, 98.0); code, d, *_ = R("source", "run", "v5", "--name", "px", "--force")
        check("price via yahoo: the kit reads the quote; first read sets the reference, no event", code == 0 and d["new_events"] == [] and d["baselined"] == {"px": 1}, d)
        state["quote"] = (100.0, 94.5); code, d, *_ = R("source", "run", "v5", "--name", "px", "--force")
        check("price via yahoo: -3.6% vs the reference is quiet, but -5.5% vs prev close (no alert today) -> one price event citing the quote page", code == 0 and len(d["new_events"]) == 1 and "-5.50% vs the previous close" in d["new_events"][0]["content"]
              and d["new_events"][0]["citations"][0]["url"] == "https://finance.yahoo.com/quote/NVDA", d)
        code, d, *_ = R("source", "list", "v5"); rows = {x["name"]: x for x in d["sources"]}
        check("source list: price via yahoo runs in the kit, push shown", rows["px"]["runs"] == "kit" and rows["news"]["push"]["min_gap_min"] == 30, rows)

        # ---------------- EDGAR + x_profiles + trigger -> relay schedule payload
        R("ext", "v5", "add", "sources", json.dumps({"name": "edgar", "type": "sec_edgar", "cik": "0001045810", "forms": ["8-K", "NT 10-Q"], "user_agent": "Owner Example owner@example.com", "push": {"every_min": 10}}))
        R("ext", "v5", "add", "sources", json.dumps({"name": "x", "type": "x_profiles", "rules": [{"h": ["FarsideUK"], "kw": ["TOTAL NET FLOW"], "keep": ["FarsideUK"], "every": 60}], "max_age_min": 240, "push": {"every_min": 60, "min_gap_min": 180, "hours": "8-20"}}))
        R("set", "v5", 'monitor.trigger={"hours":"8-20","minute":0,"tz":"America/New_York"}')
        code, d, *_ = R("relay", "v5", "show"); sc = d["schedule"]; P = {x["name"]: x for x in sc["pollers"]}
        check("relay show: trigger plus feed/price/sec_edgar/x_profiles pollers mapped from push sources",
              sc["trigger"]["hours"] == "8-20" and P["news"]["kind"] == "feed" and len(P["news"]["urls"]) == 3 and P["news"]["min_gap_min"] == 30 and P["news"]["exclude"]
              and P["px"]["kind"] == "price" and P["px"]["days"] == "weekdays" and P["edgar"]["cik"] == "0001045810" and P["edgar"]["user_agent"].startswith("Owner")
              and P["x"]["kind"] == "x_profiles" and P["x"]["every_min"] == 60 and P["x"]["max_age_min"] == 240, sc)
        code, d, *_ = R("relay", "v5", "apply"); tj = json.load(open(os.path.join(T, "v5", "tracker.json")))
        check("relay apply: sched_put with the admin key, recorded in tracker.json and the log", code == 0 and state["sched"]["monitor_v5"]["tracker"] == "v5"
              and tj["relay_sched"]["trigger"] == "8-20" and sorted(tj["relay_sched"]["pollers"]) == ["edgar", "news", "px", "x"], d)
        code, d, *_ = R("status", "v5"); code2, d2, out2, _ = e.run("brief", "v5")
        check("brief: tells the bot what Tail Slap triggers and polls, and how to handle source.new and x_profiles items",
              "starts a monitor run in each of these hours" in d2["brief"] and "source.new" in d2["brief"] and "relay.py items" in d2["brief"], d2["brief"][-1500:])
        code, d, *_ = R("source", "run", "v5", "--name", "x", "--force")
        check("source run: x_profiles is pulled from Tail Slap by the bot (items + record + clear), never fetched by the kit",
              code == 0 and d["bot_sources_due"][0]["type"] == "x_profiles" and "items monitor_v5 --source x" in d["bot_sources_due"][0]["how"] and "--clear" in d["bot_sources_due"][0]["how"], d)
        code, d, *_ = R("relay", "v5", "off"); tj = json.load(open(os.path.join(T, "v5", "tracker.json")))
        check("relay off: sched_del, record removed", code == 0 and "monitor_v5" not in state["sched"] and "relay_sched" not in tj, d)
        code, d, out, _ = R("relay", "nope", "show"); check("relay on an unknown story fails clearly", code != 0)

        # ---------------- hook freq_h follows the trigger gap, not the 30d frequency
        fpl = os.path.join(e.dir, "py.json"); fpy = os.path.join(e.dir, "fake-py")
        open(fpy, "w").write("#!/usr/bin/env python3\nimport json,os,sys\na=json.load(sys.stdin)\nopen(os.environ['FAKE_PY_LOG'],'w').write(json.dumps(a))\n"
                             "print(json.dumps({'monitor_id':a['monitor_id'],'webhook':{'url':a['url'],'event_types':a['events']},'metadata':a['metadata']}))\n"); os.chmod(fpy, 0o755)
        code, d, *_ = R("hook", "v5", "--url", "https://relay.test", extra={"PARALLEL_PY": fpy, "FAKE_PY_LOG": fpl})
        meta = json.load(open(fpl))["metadata"] if os.path.exists(fpl) else {}
        check("hook: a triggered 30d monitor reports freq_h = longest trigger gap (12), so relay stale checks stay tight", code == 0 and meta.get("freq_h") == "12", (d, meta))

        # ---------------- adopt --no-shadow --trigger
        code, d, *_ = R("adopt", "w5", "--monitor", "monitor_w5", "--agent-id", "ag_w5", "--agent-name", "World Watch", "--title", "World", "--affects", "markets",
                        "--mode", "both", "--hour", "7", "--old-routine", "world-push-alerts", "--old-routine", "world-daily-digest", "--old-worker", "world-hook",
                        "--no-shadow", "--trigger", "7,9,11,13,15,17,19,21,23")
        tj = json.load(open(os.path.join(T, "w5", "tracker.json"))); br = d.get("adopt_brief") or ""
        code2, g2, *_ = R("gate", "w5", "--agent", "World Watch", "--kind", "sweep")
        check("adopt --no-shadow: cut over at adoption, gate not in shadow, trigger stored", code == 0 and tj["adopted"]["cutover_at"] and tj["adopted"]["shadow_until"] is None
              and tj["monitor"]["trigger"]["hours"].startswith("7,9") and not g2.get("shadow"), (d, g2))
        check("adopt --no-shadow brief: route + hook before deleting old routines, names them, no shadow wording, no placeholders",
              "adopted from your existing setup with no shadow run" in br and br.index("tracker.py hook w5") < br.index("delete your old routines") and "world-daily-digest" in br
              and "world-hook" in br and "{{" not in br and "shadow: true" not in br, br)
        st_ = d["cutover_steps"]; j = json.dumps(st_)
        check("adopt --no-shadow: exact steps: relay apply, old-worker pause, route add, hook, ping, routine record, owner deletes the Worker later; old routines go only after the hook",
              "relay w5 apply" in j and "old-worker pause world-hook --yes" in j and "route add monitor_w5" in j and "hook w5" in j and "route ping monitor_w5" in j and "dashboard" in j
              and j.index("hook w5") < j.index("delete its old routines"), st_)
        code, d, *_ = R("adopt", "bad5", "--monitor", "monitor_b5", "--agent-id", "x", "--agent-name", "X", "--title", "t", "--affects", "a", "--trigger", "25")
        check("adopt --trigger with a bad hour is refused before anything is written", code != 0 and not os.path.exists(os.path.join(T, "bad5")), d)

        # ---------------- cutover of a shadow-adopted story: brief + steps
        R("adopt", "p5", "--monitor", "monitor_p5", "--agent-id", "ag_p5", "--agent-name", "PQC Watch", "--title", "PQC", "--affects", "a", "--old-routine", "pqc-push-alerts", "--old-worker", "pqc-hook")
        R("set", "p5", 'monitor.trigger={"hours":"8"}')
        code, d, *_ = R("cutover", "p5", "--yes"); br = d.get("cutover_brief") or ""
        check("cutover --yes: brief says the shadow run ended, route/hook then delete pqc-push-alerts; steps pause pqc-hook",
              code == 0 and "end the shadow run" in br and "pqc-push-alerts" in br and "old-worker pause pqc-hook" in json.dumps(d["steps"]) and "{{" not in br, d)

        # ---------------- relay.py sched/items/old-worker
        sf = _w(os.path.join(e.dir, "s.json"), json.dumps({"tracker": "p5", "trigger": {"hours": "8"}}))
        code, d, out = RR("sched", "put", "monitor_p5", "--file", sf); code2, d2, _ = RR("sched", "get", "monitor_p5")
        check("relay.py sched put/get with the admin key file", code == 0 and code2 == 0 and d2["sched"]["trigger"]["hours"] == "8" and ADMIN not in out, out)
        code, d, out = RR("items", "monitor_p5", "--source", "x", "--clear"); check("relay.py items --clear", code == 0 and d["cleared"] and d["untrusted"], out)
        tok = {"CLOUDFLARE_API_TOKEN": "cf_test_token_not_real", "CLOUDFLARE_ACCOUNT_ID": "a" * 32}
        code, d, out = RR("old-worker", "pause", "nvda-hook", extra=tok); check("old-worker pause without --yes changes nothing", code != 0 and state["crons"]["nvda-hook"] == ["*/10 * * * *"], out)
        bk = os.path.join(e.dir, "bk", "nvda-hook.json")
        code, d, out = RR("old-worker", "pause", "nvda-hook", "--yes", "--backup", bk, extra=tok)
        check("old-worker pause: backup written, crons emptied, Worker kept", code == 0 and state["crons"]["nvda-hook"] == [] and json.load(open(bk))["crons"] == ["*/10 * * * *"]
              and d["after"] == [] and "cf_test_token" not in out, out)
        code, d, out = RR("old-worker", "pause", "nvda-hook", "--yes", "--backup", bk, extra=tok)
        check("old-worker pause again: no-op, backup untouched", code == 0 and d.get("note") == "already paused" and json.load(open(bk))["crons"] == ["*/10 * * * *"], out)
        code, d, out = RR("old-worker", "resume", "nvda-hook", "--yes", "--backup", bk, extra=tok)
        check("old-worker resume restores the saved crons", code == 0 and state["crons"]["nvda-hook"] == ["*/10 * * * *"], out)
        n0 = len(state["cf_puts"]); code, d, out = RR("old-worker", "pause", "tail-slap", "--yes", extra=tok)
        check("old-worker refuses to pause Tail Slap itself", code != 0 and len(state["cf_puts"]) == n0 and state["crons"]["tail-slap"] == ["17 * * * *"], out)
    finally:
        srv.shutdown(); e.close()
