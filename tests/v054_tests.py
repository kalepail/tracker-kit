"""v0.5.4 offline tests: gate --kind check|manual behaves like sweep; runlog writes a heartbeat for quiet runs;
the Farside BTC ETF flow helper parses the table and a `command` source can point at it with {kit}. Through tests/test_kit.py."""
import importlib.util, json, os, subprocess, sys

def run(check, Env, TK):
    e = Env(); R = e.run; T = os.path.join(e.dir, "trackers")
    R("new", "g54", "--title", "G54", "--affects", "a", "--mode", "event"); R("set", "g54", 'monitor.id="monitor_g54"')
    gs = R("gate", "g54", "--kind", "sweep")
    for k in ("check", "manual", "check-now", "tracker-check"):
        code, d, *_ = R("gate", "g54", "--kind", k)
        check(f"gate --kind {k}: exit 0 like sweep, marked manual", code == 0 and d and d["run"] is True and d.get("manual") is True and d["reason"] == gs[1]["reason"], d)
    check("gate --kind sweep: not marked manual", "manual" not in (gs[1] or {}), gs[1])
    code, d, *_ = R("gate", "g54", "--kind", "bogus"); check("gate --kind bogus: still a skip (3) that names check (manual)", code == 3 and "check (manual)" in json.dumps(d), d)
    R("status", "g54", "paused")
    check("gate --kind check: a paused story still skips (3)", R("gate", "g54", "--kind", "check")[0] == 3)
    R("status", "g54", "active")
    R("hours", "g54", "--help")

    # ---------------- runlog heartbeat
    log = os.path.join(T, "g54", "log.md"); before = open(log).read() if os.path.exists(log) else ""
    code, d, *_ = R("runlog", "g54", "--kind", "sweep", "--count", "monitor=0", "--count", "sources=0")
    after = open(log).read()
    check("runlog: quiet sweep writes one line 'run sweep: monitor 0, sources 0, quiet'",
          code == 0 and after.count("\n") == before.count("\n") + 1 and after.rstrip().endswith("run sweep: monitor 0, sources 0, quiet"), after[-200:])
    st = json.load(open(os.path.join(T, "g54", "state.json")))
    check("runlog: state.json keeps last_run and runs.sweep (result, counts, n)",
          st["last_run"]["kind"] == "sweep" and st["runs"]["sweep"]["result"] == "quiet" and st["runs"]["sweep"]["counts"] == {"monitor": 0, "sources": 0}, st.get("runs"))
    code, d, *_ = R("runlog", "g54", "--kind", "manual", "--note", "check now")
    check("runlog --kind manual: logged as check", code == 0 and d["logged"] == "run check: quiet (check now)", d)
    code, d, *_ = R("runlog", "g54", "--kind", "push", "--count", "alert=1")
    check("runlog: an alert count makes the default result 'sent'", code == 0 and d["logged"] == "run push: alert 1, sent", d)
    check("runlog: bad --count refused", R("runlog", "g54", "--kind", "sweep", "--count", "monitor=lots")[0] != 0)
    check("runlog: bad --kind refused", R("runlog", "g54", "--kind", "nope")[0] != 0)
    st = json.load(open(os.path.join(T, "g54", "state.json")))
    check("runlog: runs.<kind>.n counts runs of that kind", st["runs"]["sweep"]["n"] == 1 and st["runs"]["check"]["n"] == 1, st["runs"])

    # ---------------- Farside helper (fixture) and {kit} in command sources
    kit = os.path.dirname(TK); helper = os.path.join(kit, "sources", "farside_btc.py"); fx = os.path.join(kit, "sources", "testdata_farside_btc.html")
    r = subprocess.run([sys.executable, helper, "--url", "file://" + fx, "--days", "5"], capture_output=True, text=True)
    items = json.loads(r.stdout) if r.returncode == 0 else None
    check("farside_btc: parses the flow table; a day with unreported funds and the Total row are left out",
          items is not None and [i["id"] for i in items] == ["farside-btc:2026-12-03", "farside-btc:2026-12-02", "farside-btc:2026-12-01"], r.stdout + r.stderr)
    check("farside_btc: outflow in parentheses is negative, thousands separators parsed, previous day and largest funds shown",
          items and items[1]["title"] == "BTC ETF net flow +204.6M USD (2 Dec 2026)" and "-395.4M" in items[1]["content"]
          and items[0]["content"].startswith("US spot BTC ETF net flow +1,006.2M USD on 3 Dec 2026") and "IBIT +1,020.4M" in items[0]["content"], items)
    src = {"name": "flows", "type": "command", "command": f"{sys.executable} {{kit}}/sources/farside_btc.py --url file://{fx} --days 5"}
    code, d, *_ = R("ext", "g54", "add", "sources", json.dumps(src), extra={"TRACKER_ALLOW_FILE_URLS": "1"})
    code2, d2, *_ = R("source", "run", "g54", "--name", "flows", "--force")
    check("command source: {kit} resolves to the kit folder; first run baselines the fixture's 3 days",
          code == 0 and code2 == 0 and (d2.get("baselined") or {}).get("flows") == 3 and not d2.get("errors"), (d, d2))
