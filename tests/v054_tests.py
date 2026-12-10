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

    # ---------------- {kit} and {scripts} placeholders in command sources
    sc_dir = os.path.join(T, "g54", "scripts"); os.makedirs(sc_dir, exist_ok=True)
    helper = os.path.join(sc_dir, "emit_items.py")
    open(helper, "w").write(
        "import json, sys\n"
        "kit_ver = open(sys.argv[1]).read().strip()\n"
        "print(json.dumps([\n"
        "  {'id': 'it:1', 'title': f'Item 1 ({kit_ver})', 'url': 'https://example.org/1', 'date': '2026-12-03', 'content': 'first'},\n"
        "  {'id': 'it:2', 'title': 'Item 2', 'url': 'https://example.org/2', 'date': '2026-12-02', 'content': 'second'},\n"
        "  {'id': 'it:3', 'title': 'Item 3', 'url': 'https://example.org/3', 'date': '2026-12-01', 'content': 'third'},\n"
        "]))\n"
    )
    src = {"name": "items", "type": "command", "command": f"{sys.executable} {{scripts}}/emit_items.py {{kit}}/VERSION"}
    code, d, *_ = R("ext", "g54", "add", "sources", json.dumps(src))
    code2, d2, *_ = R("source", "run", "g54", "--name", "items", "--force")
    check("command source: {scripts} and {kit} resolve cleanly; first run baselines 3 items",
          code == 0 and code2 == 0 and (d2.get("baselined") or {}).get("items") == 3 and not d2.get("errors"), (d, d2))
