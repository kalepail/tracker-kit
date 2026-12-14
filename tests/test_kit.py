#!/usr/bin/env python3
"""Offline tests for the tracker kit. No network, no Parallel account, no X. Stdlib only.

usage: python3 tests/test_kit.py [--quick]
  --quick = self-check only (files present, scripts compile and answer --help, VERSION matches).
Every test runs tracker.py with TRACKERS_DIR in a fresh temp dir and a fake parallel-cli, so it never
touches real trackers. Exit 0 = all passed.
"""
import json, os, time, py_compile, shutil, subprocess, sys, tempfile

KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TK = os.path.join(KIT, "tracker.py")
FILES = ["tracker.py", "xfilter.py", "sign_probe.py", "install.sh", "VERSION", "CHARTER.md", "AGENTS.md", "relay/relay.py", "relay/src/index.ts", "relay/src/relay.ts", "relay/test/run.mjs",
         "relay/package.json", "relay/wrangler.jsonc.example", "templates/child-description.md", "templates/child-brief.md", "templates/adopt-brief.md", "templates/enroll-brief.md",
         "relay/src/sched.ts", "relay/test/sched.mjs", "templates/cutover-brief.md",
         "skills/tracker-onboarding.md", "skills/tracker-intake.md", "skills/tracker-child.md", "skills/tracker-run.md", "skills/tracker-report.md",
         "skills/tracker-customize.md", "skills/tracker-manage.md", "skills/tracker-kit.md", "skills/tracker-relay.md",
         "tests/v051_tests.py", "tests/v052_tests.py", "tests/v053_tests.py", "tests/v054_tests.py", "tests/v055_tests.py",
         "tests/v060_tests.py", "tests/v060_daily_digest_parity.py", "tests/v070_tests.py", "tests/v100_tests.py",
         "tests/v103_tests.py"]
results = []
SECRET_NAMES = ["PARALLEL_WEBHOOK_SECRET", "ROUTINE_WEBHOOK_URL", "ROUTINE_SENDER_KEY"]

def check(name, cond, detail=""):
    results.append((name, bool(cond)))
    print(("ok   " if cond else "FAIL ") + name + (f"  ({detail})" if detail and not cond else ""))

FAKE_CLI = r'''#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]
scenario = os.environ.get("FAKE_SCENARIO", "paged")
mid = next((x for x in a if x.startswith("monitor_")), "monitor_fake")
ms = os.environ.get("FAKE_MON_STATE"); mstate = json.load(open(ms)) if ms and os.path.exists(ms) else {}
# Default timestamps are "old" so stale-flag tests work; pass FAKE_LAST_RUN / FAKE_COMPLETION for fresh.
_old = "2026-12-08T12:00:00Z"
if os.environ.get("FAKE_CALL_LOG"): open(os.environ["FAKE_CALL_LOG"], "a").write(json.dumps(a) + "\n")
if a[:2] == ["monitor", "create"]: print(json.dumps({"monitor_id": "monitor_created_by_mistake"})); sys.exit(0)
if a[:2] == ["monitor", "update"]: print(json.dumps({"monitor_id": mid, "frequency": a[a.index("--frequency") + 1] if "--frequency" in a else None})); sys.exit(0)
if a[:2] in (["monitor", "get"], ["monitor", "cancel"]) and mid in os.environ.get("FAKE_MON_MISSING", "").split(","):
    sys.stderr.write("Error: 404 Not Found: monitor does not exist"); sys.exit(1)
if a[:2] in (["monitor", "get"], ["monitor", "cancel"]) and os.environ.get("FAKE_MON_DOWN"):
    sys.stderr.write("Error: connection reset"); sys.exit(1)
if a[:2] == ["monitor", "get"]:
    print(json.dumps({"monitor_id": mid, "status": mstate.get(mid, os.environ.get("FAKE_MON_STATUS", "active")), "last_run_at": os.environ.get("FAKE_LAST_RUN", _old),
                      "frequency": os.environ.get("FAKE_MON_FREQ", "1h"), "processor": "lite", "settings": {"query": "the old bot's query"}})); sys.exit(0)
if a[:2] == ["monitor", "cancel"]:
    if os.environ.get("FAKE_CANCEL_FAIL"): sys.stderr.write("cancel failed: 500"); sys.exit(1)
    mstate[mid] = "cancelled"; json.dump(mstate, open(ms, "w")); print(json.dumps({"monitor_id": mid, "status": "cancelled"})); sys.exit(0)
if a[:2] == ["monitor", "list"]:
    key = "FAKE_MONITORS_PAGE2" if "--cursor" in a else "FAKE_MONITORS"
    mons = json.loads(os.environ.get(key, "[]"))
    nxt = "c2" if key == "FAKE_MONITORS" and os.environ.get("FAKE_MONITORS_PAGE2") else None
    print(json.dumps({"monitors": [m for m in mons if mstate.get(m["monitor_id"], "active") == "active"], "next_cursor": nxt})); sys.exit(0)
def det(eid, content, url):
    return {"event_type": "event_stream", "event_id": eid, "event_group_id": "mevtgrp_" + eid[-4:], "event_date": "2026-12-08",
            "output": {"content": content, "basis": [{"confidence": "high", "citations": [{"url": url, "title": "t", "excerpts": ["e"]}]}]}}
if scenario == "catchup":
    # newest-first: 5 newer events, then a handled one, then ancient history
    ids = ["mevt_n5", "mevt_n4", "mevt_n3", "mevt_n2", "mevt_n1", "mevt_handled", "mevt_ancient"]
    print(json.dumps({"events": [det(i, i, "https://example.com/" + i) for i in ids], "next_cursor": None})); sys.exit(0)
page = "2" if "--cursor" in a else "1"
if page == "1":
    print(json.dumps({"events": [det("mevt_aaaa0003", "new change C", "https://example.com/c"),
                                 det("mevt_aaaa0002", "new change B", "https://example.com/b"),
                                 {"event_type": "completion", "timestamp": os.environ.get("FAKE_COMPLETION", _old)}],
                      "next_cursor": "p2", "warnings": [{"code": "w1", "message": "test warning"}]}))
else:
    print(json.dumps({"events": [det("mevt_aaaa0001", "old change A", "https://example.com/a")], "next_cursor": None}))
'''

# Stands in for the Parallel SDK python: records the update request, echoes it back like the API would.
FAKE_PY = r'''#!/usr/bin/env python3
import json, os, sys
a = json.load(sys.stdin)
open(os.environ["FAKE_PY_LOG"], "w").write(json.dumps(a))
if os.environ.get("FAKE_PY_FAIL"): sys.stderr.write("parallel.AuthenticationError: 401\\n"); sys.exit(1)
print(json.dumps({"monitor_id": a["monitor_id"], "webhook": {"url": a["url"], "event_types": a["events"]} if a["url"] else None, "metadata": a["metadata"]}))
'''

# Stands in for wrangler: KV list/create, secret put (records name + whether a value arrived on stdin), deploy, delete.
FAKE_WRANGLER = r'''#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]; st = os.environ["FAKE_WR_STATE"]
s = json.load(open(st)) if os.path.exists(st) else {"kv": [], "secrets": {}, "calls": []}
s["calls"].append(a[:3])
def save(): json.dump(s, open(st, "w"))
if a[:1] == ["whoami"]: print("You are logged in with an API Token.\\n| Acct | 0123456789abcdef0123456789abcdef |")
elif a[:3] == ["kv", "namespace", "list"]: print(json.dumps(s["kv"]))
elif a[:3] == ["kv", "namespace", "create"]: s["kv"].append({"id": "f" * 32, "title": a[3]})
elif a[:3] == ["kv", "namespace", "delete"]:
    if os.environ.get("FAKE_KV_STUCK"): sys.stderr.write("kv delete failed: 10013"); save(); sys.exit(1)
    s["kv"] = []
elif a[:2] == ["secret", "put"]: s["secrets"][a[2]] = len(sys.stdin.read())
elif a[:1] == ["deploy"]:
    if os.environ.get("FAKE_NO_SUBDOMAIN"): sys.stderr.write("You need to register a workers.dev subdomain before publishing\\n"); save(); sys.exit(1)
    print("Uploaded tracker-relay\\n  https://tracker-relay.someone.workers.dev\\n")
elif a[:1] == ["delete"]: print("Successfully deleted")
save()
'''

X_RESULT = {"data": [
    {"id": "1001", "author_id": "u1", "created_at": "2026-12-08T14:00:00Z", "text": "Widget pricing changed to $9", "public_metrics": {"like_count": 3}},
    {"id": "1002", "author_id": "u2", "created_at": "2026-12-08T14:05:00Z", "text": "Widget update from a big account", "public_metrics": {"like_count": 500}},
    {"id": "1003", "author_id": "u3", "created_at": "2026-12-08T14:06:00Z", "text": "unrelated chatter about cats", "public_metrics": {"like_count": 900}},
], "includes": {"users": [
    {"id": "u1", "username": "widgetco", "public_metrics": {"followers_count": 10}},
    {"id": "u2", "username": "bignews", "public_metrics": {"followers_count": 100000}},
    {"id": "u3", "username": "random", "public_metrics": {"followers_count": 100000}},
]}}

class Env:
    def __init__(self):
        self.dir = tempfile.mkdtemp(prefix="tracker-kit-test-")
        self.cli = os.path.join(self.dir, "fake-parallel-cli")
        with open(self.cli, "w") as f: f.write(FAKE_CLI)
        os.chmod(self.cli, 0o755)
    def run(self, *args, page="1", extra=None):
        env = {**os.environ, "TRACKERS_DIR": os.path.join(self.dir, "trackers"), "PARALLEL_CLI": self.cli, "FAKE_PAGE": page,
               "PYTHONDONTWRITEBYTECODE": "1", **(extra or {})}
        r = subprocess.run([sys.executable, TK, *args], capture_output=True, text=True, env=env, timeout=60)
        try: data = json.loads(r.stdout)
        except json.JSONDecodeError: data = None
        return r.returncode, data, r.stdout, r.stderr
    def close(self): shutil.rmtree(self.dir, ignore_errors=True)

def selfcheck():
    for f in FILES:
        check(f"file present: {f}", os.path.isfile(os.path.join(KIT, f)))
    for f in ["tracker.py", "xfilter.py", "sign_probe.py", "relay/relay.py"]:
        try:
            py_compile.compile(os.path.join(KIT, f), cfile=os.path.join(tempfile.gettempdir(), os.path.basename(f) + "c"), doraise=True); ok = True
        except py_compile.PyCompileError: ok = False
        check(f"compiles: {f}", ok)
    r = subprocess.run([sys.executable, TK, "--help"], capture_output=True, text=True, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    check("tracker.py --help lists commands", r.returncode == 0 and "selfcheck" in r.stdout and "lint" in r.stdout)
    r = subprocess.run([sys.executable, os.path.join(KIT, "xfilter.py"), "--help"], capture_output=True, text=True)
    check("xfilter.py --help", r.returncode == 0)
    v = open(os.path.join(KIT, "VERSION")).read().strip() if os.path.isfile(os.path.join(KIT, "VERSION")) else ""
    check("VERSION looks like vX.Y.Z", v.startswith("v") and len(v.split(".")) == 3, v)
    rt = os.path.join(KIT, "relay", "src", "relay.ts")
    rv = open(rt).read().split('RELAY_VERSION = "', 1)[-1].split('"', 1)[0] if os.path.isfile(rt) else ""
    # the relay keeps its own version (bumped only when the Worker changes); it can't be newer than the kit
    num = lambda x: tuple(int(n) for n in x.lstrip("v").split(".")) if x and all(n.isdigit() for n in x.lstrip("v").split(".")) else None
    check("relay RELAY_VERSION is set and not newer than VERSION", num(rv) is not None and num(v) is not None and num(rv) <= num(v), f"{rv} vs {v}")
    ish = os.path.join(KIT, "install.sh")
    if os.path.isfile(ish):
        import re as _re_ish
        m_tag = _re_ish.search(r'(?m)^TAG="\$\{1:-(v\d+\.\d+\.\d+)\}"', open(ish).read())
        check("install.sh default TAG matches VERSION", bool(m_tag and m_tag.group(1) == v), f"{m_tag.group(1) if m_tag else 'missing'} vs {v}")
    sdir = os.path.join(KIT, "skills")
    if os.path.isdir(sdir):
        import re as _re
        bad_pins = []
        for fn in sorted(os.listdir(sdir)):
            if not fn.endswith(".md"): continue
            m = _re.search(r"(?im)^kit_version:\s*(v\d+\.\d+\.\d+)", open(os.path.join(sdir, fn)).read())
            if not m or m.group(1) != v: bad_pins.append(f"{fn}={m.group(1) if m else 'missing'}")
        check("all canonical skills/ match VERSION (no skill drift)", not bad_pins, bad_pins)
    sums_path = os.path.join(KIT, "SHA256SUMS")
    if os.path.isfile(sums_path):
        import hashlib as _hl
        bad_sums = []
        for line in open(sums_path):
            parts = line.strip().split(None, 1)
            if len(parts) != 2: continue
            want, rel = parts[0], parts[1].lstrip("*")
            fp = os.path.join(KIT, rel)
            if not os.path.isfile(fp) or _hl.sha256(open(fp, "rb").read()).hexdigest() != want:
                bad_sums.append(rel)
        check("SHA256SUMS digests match kit files on disk", not bad_sums, bad_sums)
    # Anti-overfit regression check (AGENTS.md): core shipped files must stay domain- and owner-agnostic
    import re as _re_of
    overfit_pat = _re_of.compile(
        r"(?i)\b0001045810\b|browse-edgar|sec-edgar|\bsec_edgar\b|finance\.yahoo\.com|google\.com/finance|farside|NVDA Watch|Crypto Watch|PQC Watch|World Watch|tyler@"
    )
    core_files = [
        "tracker.py", "xfilter.py", "CHARTER.md", "AGENTS.md", "README.md",
        "relay/src/index.ts", "relay/src/relay.ts", "relay/src/sched.ts",
    ]
    for sub in ("skills", "templates"):
        sd = os.path.join(KIT, sub)
        if os.path.isdir(sd):
            core_files += [os.path.join(sub, fn) for fn in sorted(os.listdir(sd)) if fn.endswith(".md")]
    leaks = []
    for rel in core_files:
        fp = os.path.join(KIT, rel)
        if not os.path.isfile(fp): continue
        txt = open(fp, encoding="utf-8", errors="replace").read()
        m_of = overfit_pat.search(txt)
        if m_of: leaks.append(f"{rel}:{m_of.group(0)}")
    check("core files stay domain-agnostic (no personal/vertical overfit leaks)", not leaks, leaks)

def full():
    e = Env()
    try:
        code, d, *_ = e.run("list"); check("list on empty dir -> []", code == 0 and d == [])
        code, d, *_ = e.run("new", "widgets", "--title", "Widget pricing", "--affects", "we buy widgets", "--mode", "event")
        check("new event tracker", code == 0 and d and d.get("ok"))
        code, *_ = e.run("new", "widgets", "--title", "x", "--affects", "y", "--mode", "event")
        check("duplicate new rejected", code != 0)
        code, *_ = e.run("new", "digest", "--title", "Weekly", "--affects", "z", "--mode", "scheduled", "--every-days", "7", "--weekday", "0")
        check("new scheduled tracker", code == 0)
        code, *_ = e.run("set", "widgets", 'monitor.id="monitor_fake1"', 'x.keep=["widgetco"]', 'x.keywords=["widget"]', "x.min_likes=50")
        check("set dotted config keys", code == 0)
        # events + paging: page 1 has 2 new + completion, page 2 has the old A; nothing seen yet -> first run, one page
        code, d, *_ = e.run("events", "widgets")
        check("events first run returns page 1 events", code == 0 and len(d["new_events"]) == 2 and d["first_run"] is True, d)
        check("events surfaces new warning", d and len(d.get("new_warnings") or []) == 1)
        code, d, *_ = e.run("events", "widgets")
        check("warning not resurfaced", d and len(d.get("new_warnings") or []) == 0)
        code, d, out, _ = e.run("mark", "widgets", "baseline", "aaaa0003")
        check("mark by unique suffix", code == 0 and d and d.get("seen") == 1, out)
        code, *_ = e.run("mark", "widgets", "baseline", "zzzz")
        check("mark unknown id fails", code != 0)
        code, d, *_ = e.run("events", "widgets")
        ids = [x["event_id"] for x in d["new_events"]]
        check("handled event not returned again", "mevt_aaaa0003" not in ids and "mevt_aaaa0002" in ids, ids)
        code, d, *_ = e.run("mark", "widgets", "alert", "all")
        check("mark all pending", code == 0)
        code, d, *_ = e.run("events", "widgets")
        check("nothing new after marking all", len(d["new_events"]) == 0, [x["event_id"] for x in d["new_events"]])
        # catch-up across pages + partial marking
        os.environ["FAKE_SCENARIO"] = "catchup"
        code, *_ = e.run("new", "catch", "--title", "c", "--affects", "c", "--mode", "event")
        e.run("set", "catch", 'monitor.id="monitor_fake2"')
        code, d, *_ = e.run("events", "catch")
        check("catch-up: first run is one page", d["first_run"] is True)
        e.run("mark", "catch", "baseline", "all")
        # simulate: the ancient/handled ids were handled; newer ones n1..n5 arrived later and none is marked yet
        stf = os.path.join(e.dir, "trackers", "catch", "state.json"); stj = json.load(open(stf))
        stj["cursor"]["boundary"] = ["mevt_handled"]
        stj["seen"] = ["mevt_handled", "mevt_ancient"]; json.dump(stj, open(stf, "w"))
        code, d, *_ = e.run("events", "catch")
        got = [x["event_id"] for x in d["new_events"]]
        check("catch-up returns the 5 newer events, not handled/ancient", got == ["mevt_n5", "mevt_n4", "mevt_n3", "mevt_n2", "mevt_n1"], got)
        e.run("mark", "catch", "alert", "n5")   # newest marked, older ones left unmarked (held by alert cap)
        code, d, *_ = e.run("events", "catch")
        got = [x["event_id"] for x in d["new_events"]]
        check("marking the newest event does not hide older unmarked ones", got == ["mevt_n4", "mevt_n3", "mevt_n2", "mevt_n1"], got)
        os.environ.pop("FAKE_SCENARIO", None)
        # budgets
        code, d, *_ = e.run("budget", "widgets", "tl", "--use", "2"); check("budget within cap ok", code == 0 and d["ok"])
        code, d, *_ = e.run("budget", "widgets", "tl", "--use", "1"); check("budget over cap -> exit 3", code == 3 and d["ok"] is False)
        # stale episodes (fresh completion/last_run so events clears the open episode instead of re-flagging)
        import datetime as _dt
        _fresh = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        code, d, *_ = e.run("stale", "widgets", "open", "test"); check("stale open notifies first time", d["notify"] is True)
        code, d, *_ = e.run("stale", "widgets", "open", "test"); check("stale open silent second time", d["notify"] is False)
        code, d, *_ = e.run("events", "widgets", extra={"FAKE_COMPLETION": _fresh, "FAKE_LAST_RUN": _fresh})
        check("events auto-closes stale episode", d["stale_closed"] is True, d)
        # lint
        e.run("opened", "widgets", "https://example.com/b/")
        good = os.path.join(e.dir, "good.md"); bad = os.path.join(e.dir, "bad.md")
        open(good, "w").write("widget pricing · alert\ntldr: price is $9.\n\nwhat changed\n- widget is now $9 ([vendor, dec 8](https://example.com/b))\n\nwhy it matters to you: your widget costs change.\n")
        open(bad, "w").write("widget pricing · alert\ntldr: a major change.\n\nwhat changed\n- something changed\n- see https://example.com/never-opened\n")
        code, d, *_ = e.run("lint", "widgets", good); check("lint passes a clean report", code == 0 and d["ok"], d)
        code, d, *_ = e.run("lint", "widgets", bad)
        probs = " ".join(d["problems"]) if d else ""
        warns = " ".join(d.get("warnings") or []) if d else ""
        check("lint fails unlinked fact, unopened link, missing why and warns on advisory slop", code == 3 and all(k in probs for k in ["without a link", "not opened", "why it matters"]) and "major" in warns, (probs, warns))
        # reports + due
        code, d, *_ = e.run("report", "digest", good); check("report archived", code == 0 and os.path.exists(d["path"]))
        code, d, *_ = e.run("due"); check("due excludes a just-reported digest", "digest" not in d["due"])
        # xfilter through tracker.py
        xf = os.path.join(e.dir, "x.json"); json.dump(X_RESULT, open(xf, "w"))
        code, _, out, err = e.run("xfilter", "widgets", xf, "--query", "t1")
        check("xfilter keeps official + keyword-matched popular, drops unrelated", code == 0 and "@widgetco" in out and "@bignews" in out and "@random" not in out, out + err)
        code, _, out, _ = e.run("xfilter", "widgets", xf, "--query", "t1")
        check("xfilter dedups across reads", "META" in out and "new=0" in out, out)
        # status
        code, d, *_ = e.run("status", "widgets", "paused"); check("status paused", code == 0 and d["status"] == "paused")
        code, d, *_ = e.run("list"); check("list shows all trackers", len(d) == 3)
        # status deleted: only suggest cancelling when the monitor is still running
        code, d, *_ = e.run("status", "widgets", "deleted"); check("status deleted on an active monitor says to cancel it", code == 0 and d["monitor_status"] == "active" and "monitor cancel monitor_fake1" in (d["next"] or ""), d)
        code, d, *_ = e.run("status", "widgets", "deleted", extra={"FAKE_MON_STATUS": "cancelled"}); check("status deleted on a cancelled monitor stays quiet", code == 0 and d["monitor_status"] == "cancelled" and d["next"] is None, d)
        code, d, *_ = e.run("status", "widgets", "deleted", extra={"PARALLEL_CLI": "/nonexistent"}); check("status deleted with unreadable monitor still hints", code == 0 and d["monitor_status"] is None and d["next"], d)
        code, _, out, _ = e.run("status", "widgets", "active"); check("status: a retired story stays retired without --reopen", code != 0 and "--reopen" in out, out)
        code, d, *_ = e.run("status", "widgets", "active", "--reopen"); check("status --reopen brings a retired story back, with warnings", code == 0 and d.get("warnings"), d)
        # hook: point a tracker at the relay with all 3 event types + metadata
        fpy = os.path.join(e.dir, "fake-py"); open(fpy, "w").write(FAKE_PY); os.chmod(fpy, 0o755)
        log = os.path.join(e.dir, "py.log"); hx = {"PARALLEL_PY": fpy, "FAKE_PY_LOG": log}
        code, d, *_ = e.run("hook", "widgets", extra=hx); check("hook without relay url refused", code != 0)
        code, d, *_ = e.run("hook", "widgets", "--url", "http://insecure.test/", extra=hx); check("hook refuses http url", code != 0)
        json.dump({"push": {"relay_url": "https://relay.test/"}}, open(os.path.join(e.dir, "trackers", "_setup.json"), "w"))
        code, d, *_ = e.run("hook", "widgets", extra=hx); sent = json.load(open(log))
        check("hook sets all 3 event types + tracker/freq_h metadata", code == 0 and sorted(sent["events"]) == sorted(["monitor.event.detected", "monitor.execution.completed", "monitor.execution.failed"])
              and sent["metadata"] == {"tracker": "widgets", "freq_h": "24"} and sent["url"] == "https://relay.test/" and sent["monitor_id"] == "monitor_fake1", sent)
        code, d, *_ = e.run("hook", "widgets", extra={**hx, "FAKE_PY_FAIL": "1"}); check("hook surfaces SDK error", code != 0)
        code, d, *_ = e.run("hook", "widgets", "--off", extra=hx); sent = json.load(open(log))
        check("hook --off removes the webhook, keeps metadata", code == 0 and sent["url"] is None and d["webhook"] is None and sent["metadata"]["tracker"] == "widgets", d)
        code, d, *_ = e.run("hook", "digest", extra=hx); check("hook on tracker without monitor refused", code != 0)
        # --- v0.3: hosts, child brief, hook --off on a cancelled monitor, winddown, orphans
        mst = os.path.join(e.dir, "mon-state.json"); mx = {**hx, "FAKE_MON_STATE": mst}
        e.run("set", "digest", 'host="child"', 'owner={"agent_id":"ag_1","agent_name":"Weekly Watch"}', 'monitor.id="monitor_fake3"', 'routines={"sweep":"r_sw","push":"r_pu"}')
        code, d, *_ = e.run("list", "--host", "child"); check("list --host child shows only story-bot trackers", code == 0 and [r["slug"] for r in d] == ["digest"] and d[0]["agent"] == "Weekly Watch", d)
        code, d, *_ = e.run("list", "--host", "parent"); check("list --host parent: trackers without host count as parent", code == 0 and [r["slug"] for r in d] == ["catch", "widgets"], d)
        code, d, *_ = e.run("due", "--host", "parent"); check("due --host parent skips story-bot trackers", code == 0 and "digest" not in d["due"], d)
        code, d, *_ = e.run("brief", "digest")
        check("brief renders name, description and brief with no leftover placeholders", code == 0 and d["name"] == "Weekly Watch" and "{{" not in d["description"] + d["brief"]
              and "monitor_fake3" in d["brief"] and "digest" in d["brief"] and d["description_chars"] < 1500, d)
        code, d, *_ = e.run("brief", "widgets"); check("brief: event tracker says 'as news lands'", code == 0 and "as news lands" in d["description"] and d["name"] == "Widget pricing Watch", d)
        json.dump({"monitor_fake1": "cancelled"}, open(mst, "w"))
        e.run("set", "widgets", 'push={"relay_url":"https://relay.test/"}')
        code, d, *_ = e.run("hook", "widgets", "--off", extra={**mx, "FAKE_PY_FAIL": "1"})
        check("hook --off on a cancelled monitor succeeds without calling the API", code == 0 and d["webhook"] is None and "cancelled" in d["note"], d)
        os.remove(mst)
        code, d, *_ = e.run("winddown", "--slug", "widgets", extra=mx); check("winddown needs --yes or --dry-run", code != 0)
        code, d, *_ = e.run("winddown", extra=mx); check("winddown needs --slug or --all", code != 0)
        code, d, *_ = e.run("winddown", "--all", "--dry-run", extra=mx)
        check("winddown --dry-run lists steps, changes nothing, reports what's left", code == 0 and d["verified_zero"] is False and any(s["do"] == "cancel monitor" for s in d["steps"])
              and not os.path.exists(mst) and json.load(open(os.path.join(e.dir, "trackers", "widgets", "tracker.json")))["status"] == "active", d)
        code, d, *_ = e.run("winddown", "--all", "--yes", extra={**mx, "FAKE_CANCEL_FAIL": "1"})
        check("winddown: a failed cancel leaves verified_zero false and exits non-zero", code != 0 and d["verified_zero"] is False and any(l["left"] == "monitor not cancelled" for l in d["left"]), d)
        code, d, *_ = e.run("winddown", "--all", "--yes", extra=mx)
        man = json.dumps(d["manual"])
        check("winddown --all --yes cancels, marks deleted, verifies zero", code == 0 and d["verified_zero"] and json.load(open(mst)) == {"monitor_fake1": "cancelled", "monitor_fake2": "cancelled", "monitor_fake3": "cancelled"}, d)
        check("winddown lists the manual steps: routines, the story bot, key revocation", "r_sw" in man and "Weekly Watch" in man and "revoke" in man, man)
        code, d, *_ = e.run("winddown", "--all", "--dry-run", extra=mx); check("winddown is idempotent: a second dry run finds nothing left and nothing to do", code == 0 and d["verified_zero"] and d["steps"] == [], d)
        mons = json.dumps([{"monitor_id": "monitor_orph", "metadata": {"tracker": "lost-story"}, "webhook": {"url": "https://relay.test/"}},
                           {"monitor_id": "monitor_other", "metadata": {"purpose": "not-ours"}}])
        e.run("status", "widgets", "active", "--reopen", extra=mx)
        code, d, *_ = e.run("orphans", extra={**mx, "FAKE_MONITORS": mons})
        check("orphans: finds a tagged monitor with no tracker and a tracker whose monitor is gone; ignores untagged monitors",
              code == 0 and [m["monitor_id"] for m in d["untracked_monitors"]] == ["monitor_orph"] and [t_["tracker"] for t_ in d["trackers_without_active_monitor"]] == ["widgets"] and not d["clean"], d)
    finally:
        e.close()
    cleanup()
    hardening()
    import v040_tests; v040_tests.run(check, Env, TK)
    import v050_tests; v050_tests.run(check, Env, TK)
    import v051_tests; v051_tests.run(check, Env, TK)
    import v052_tests; v052_tests.run(check, Env, TK)
    import v053_tests; v053_tests.run(check, Env, TK)
    import v054_tests; v054_tests.run(check, Env, TK)
    import v055_tests; v055_tests.run(check, Env, TK)
    import v060_tests; v060_tests.run(check, Env, TK)
    import v060_daily_digest_parity; v060_daily_digest_parity.run(check, Env, TK)
    import v070_tests; v070_tests.run(check, Env, TK)
    import v100_tests; v100_tests.run(check, Env, TK)
    import v103_tests; v103_tests.run(check, Env, TK)
    relay_cli()
    install_test()

def cleanup():
    """v0.3.1 cleanup paths: schedule/cron, host default, status read-only, gate, routine, retired, winddown hand-off, orphans."""
    import datetime as _dt
    e = Env()
    try:
        mst = os.path.join(e.dir, "ms.json"); mx = {"FAKE_MON_STATE": mst}
        R = lambda *a, extra=None: e.run(*a, extra={**mx, **(extra or {})})
        tj = lambda s_: json.load(open(os.path.join(e.dir, "trackers", s_, "tracker.json")))
        # --- new: host, weekday names, validation
        code, d, *_ = R("new", "wk", "--title", "Weekly thing", "--affects", "a", "--mode", "scheduled", "--every-days", "7", "--weekday", "mon", "--host", "child")
        check("new --host child + --weekday mon stores host child, weekday 0", code == 0 and tj("wk")["host"] == "child" and tj("wk")["schedule"]["weekday"] == 0, tj("wk"))
        R("new", "dflt", "--title", "Default host", "--affects", "a", "--mode", "event")
        check("new without --host defaults to parent", tj("dflt")["host"] == "parent")
        code, _, out, err = R("new", "bad1", "--title", "x", "--affects", "a", "--mode", "scheduled", "--every-days", "7", "--weekday", "funday")
        check("new rejects an unknown weekday", code != 0 and "weekday" in (out + err), out + err)
        code, _, out, _ = R("new", "bad2", "--title", "x", "--affects", "a", "--mode", "scheduled", "--every-days", "1", "--weekday", "2")
        check("new rejects a weekday on a daily digest", code != 0 and "every-days 7" in out, out)
        code, _, out, _ = R("new", "bad3", "--title", "x", "--affects", "a", "--mode", "scheduled", "--hour", "25")
        check("new rejects hour 25", code != 0 and "hour" in out, out)
        # --- brief: weekday name, cron, order
        R("set", "wk", 'monitor.id="monitor_wk"', 'monitor.frequency="1w"')
        code, d, *_ = R("brief", "wk"); b = d["brief"]
        check("brief prints the weekday name and a Monday=1 cron", d["schedule"]["cron"] == "0 8 * * 1" and "Mondays at 8:00" in d["description"] and "`0 8 * * 1`" in b and "weekday 0" not in b, d)
        check("brief order matches tracker-child: hello, prove access, routines, reply", b.index("hello") < b.index("Prove access") < b.index("routines") < b.index("Reply to me"), b)
        check("brief tells the child to gate and record routines, and that the owner can retire it", "gate" in b and "tracker.py routine wk" in b and "\"stop\"" in b, b)
        ok_all = True
        for wd in range(7):
            R("set", "wk", f'schedule={{"every_days":7,"hour":8,"weekday":{wd}}}')
            cron = R("brief", "wk")[1]["schedule"]["cron"]; cdow = int(cron.split()[-1])
            day = _dt.date(2026, 12, 7) + _dt.timedelta(days=(wd - 0) % 7)   # 2026-12-07 is a Monday
            ok_all &= day.weekday() == wd and day.isoweekday() % 7 == cdow
        check("cron weekday fires on the same day `due` accepts, for all 7 weekdays", ok_all)
        R("set", "wk", 'schedule={"every_days":14,"hour":9,"weekday":4}')
        s14 = R("brief", "wk")[1]["schedule"]; check("14-day digest: weekly cron on Friday, note says due skips weeks", s14["cron"] == "0 9 * * 5" and "skips" in s14["cron_note"], s14)
        R("set", "wk", 'schedule={"every_days":3,"hour":7,"weekday":null}')
        s3 = R("brief", "wk")[1]["schedule"]; check("3-day digest: daily cron, due gates the days", s3["cron"] == "0 7 * * *" and "every 3 days" in s3["cron_note"], s3)
        R("set", "wk", 'schedule={"every_days":7,"hour":8,"weekday":0}')
        sd = R("brief", "dflt")[1]; check("event story: no digest cron, brief names tracker-sweep", sd["schedule"]["cron"] is None and "tracker-sweep" in sd["brief"], sd)
        code, d, *_ = R("list"); check("list shows cron and routines", any(r_["slug"] == "wk" and r_["cron"] == "0 8 * * 1" and r_["routines"] == [] for r_ in d), d)
        # --- status read-only
        code, d, *_ = R("status", "wk"); check("status with no value is read-only", code == 0 and d["status"] == "active" and d["host"] == "child" and tj("wk")["status"] == "active", d)
        # --- gate
        g = lambda *a: R("gate", *a)
        check("gate: active story -> exit 0 run", g("wk")[0] == 0)
        R("status", "wk", "paused"); check("gate: paused -> exit 3 skip", g("wk")[0] == 3); R("status", "wk", "active")
        check("gate: unknown slug (folder gone) -> exit 5 delete_routine", g("nope")[0] == 5 and g("nope")[1]["action"] == "delete_routine")
        R("new", "nomon", "--title", "No monitor", "--affects", "a", "--mode", "event", "--monitor")
        check("gate: no monitor yet -> exit 3", g("nomon")[0] == 3)
        R("set", "wk", 'owner={"agent_id":"ag_wk","agent_name":"Weekly thing Watch"}')
        check("gate --agent: the owning bot runs", g("wk", "--agent", "Weekly thing Watch")[0] == 0)
        check("gate --agent: another name on a live story -> exit 3 skip (a renamed bot keeps its routine), never 5", g("wk", "--agent", "Someone Else Watch")[0] == 3)
        check("gate --agent: name match ignores case and spacing", g("wk", "--agent", "  weekly  THING watch ")[0] == 0)
        code, d, *_ = g("--host", "parent"); check("gate --host parent with an active hosted story -> 0", code == 0 and "dflt" in d["slugs"], d)
        # --- routine
        code, d, *_ = R("routine", "wk", "digest", "--id", "rt_dig"); check("routine --id records an active routine (with when)", code == 0 and [{k: v for k, v in r_.items() if k != "at"} for r_ in d["routines"]] == [{"kind": "digest", "id": "rt_dig", "state": "active"}] and d["routines"][0]["at"], d)
        R("set", "wk", 'routines.push="rt_push_legacy"')
        code, d, *_ = R("routine", "wk", "push", "--gone"); check("routine --gone removes a v0.3.0 string-form routine", code == 0 and [r_["kind"] for r_ in d["routines"]] == ["digest"], d)
        code, *_ = R("routine", "wk", "sweep", "--paused"); check("routine --paused with nothing recorded fails", code != 0)
        # --- retired before winddown
        code, d, out, _ = R("retired", "wk"); check("retired before winddown refuses and names winddown", code != 0 and "winddown --slug wk --yes" in out, out)
        # --- winddown on a child story whose bot hasn't retired yet
        code, d, *_ = R("winddown", "--slug", "wk", "--yes"); man = json.dumps(d["manual"])
        check("winddown (child not retired): Glimcastor step to message the bot + owner step naming the bot and its routine",
              code == 0 and d["verified_zero"] and "SendToAgent 'Weekly thing Watch'" in man and "delete the bot 'Weekly thing Watch'" in man and "tracker-digest (rt_dig, active)" in man and "Hide from sidebar" in man, man)
        st0 = d["stories"][0]; check("winddown reports per story: child_retired false, routines_left", st0["child_retired"] is False and st0["routines_left"] == ["tracker-digest (rt_dig, active)"], st0)
        code, d, *_ = R("gate", "wk"); check("gate after winddown -> exit 5: the child's routine deletes itself on its next run", code == 5, d)
        # child: agent turn can't delete a schedule-only routine; it leaves it running so its own next run deletes it
        R("routine", "wk", "digest", "--pending-delete")
        code, d, *_ = R("retired", "wk", "--by", "Weekly thing Watch")
        check("retired: verified_zero, reply line lists the paused routine, owner action names the bot",
              code == 0 and d["verified_zero"] and d["reply"] == "retired wk: monitor cancelled, verified_zero true, routines left: tracker-digest (rt_dig, deletes itself on its next run)"
              and "delete the bot 'Weekly thing Watch'" in d["owner_action"] and not d["already"], d)
        code, d, *_ = R("retired", "wk"); check("retired again is idempotent (already: true)", code == 0 and d["already"], d)
        code, d, *_ = R("winddown", "--slug", "wk", "--dry-run"); man = json.dumps(d["manual"])
        check("winddown re-run after the child retired: already_retired, no SendToAgent step, owner step lists the self-deleting routine",
              code == 0 and d["already_retired"] and d["steps"] == [] and "SendToAgent" not in man and "rt_dig, deletes itself on its next run" in man and d["stories"][0]["child_retired"], man)
        code, d, *_ = R("routine", "wk", "digest", "--paused"); check("routine --paused records a paused routine (fallback when a self-delete fails)", d["routines"][0]["state"] == "paused", d)
        code, d, *_ = R("orphans"); check("orphans lists the paused leftover routine with the delete-the-bot fix", any(x["tracker"] == "wk" and "delete the bot" in x["fix"] for x in d["leftover_routines"]) and not d["clean"], d)
        code, d, *_ = R("retired", "wk", "--bot-deleted"); check("retired --bot-deleted clears routines", code == 0 and tj("wk")["routines"] == {} and tj("wk")["owner"]["bot_deleted_at"], d)
        code, d, *_ = R("winddown", "--slug", "wk", "--dry-run"); check("after the bot is deleted: no bot steps left", "Weekly thing Watch" not in json.dumps(d["manual"]) and d["already_retired"], d)
        # owner-turn route: the child runs winddown itself, deletes routines, then retired
        R("new", "own", "--title", "Owner stop", "--affects", "a", "--mode", "event", "--host", "child")
        R("set", "own", 'monitor.id="monitor_own"', 'owner={"agent_id":"ag_own","agent_name":"Owner stop Watch"}'); R("routine", "own", "sweep", "--id", "rt_sw")
        R("winddown", "--slug", "own", "--yes"); R("routine", "own", "sweep", "--gone")
        code, d, *_ = R("retired", "own", "--by", "Owner stop Watch")
        check("owner-turn retire: routines deleted, reply says none left, owner only deletes the empty bot",
              code == 0 and d["reply"].endswith("routines left: none") and "no routines left" in d["owner_action"], d)
        # retired with a monitor that didn't cancel
        R("new", "stuck", "--title", "Stuck", "--affects", "a", "--mode", "event", "--host", "child"); R("set", "stuck", 'monitor.id="monitor_stuck"', 'status="deleted"')
        code, d, *_ = R("retired", "stuck"); check("retired with a monitor still active: verified_zero false, exit 1", code == 1 and d["verified_zero"] is False, d)
        # --- parent-hosted shared routines
        R("set", "dflt", 'monitor.id="monitor_dflt"'); R("routine", "dflt", "sweep", "--id", "rt_shared")
        R("new", "dflt2", "--title", "Second hosted", "--affects", "a", "--mode", "event"); R("set", "dflt2", 'monitor.id="monitor_dflt2"'); R("routine", "dflt2", "sweep", "--id", "rt_shared")
        code, d, *_ = R("winddown", "--slug", "dflt", "--yes"); man = json.dumps(d["manual"])
        check("parent story retired while another is hosted: shared routine kept (gate says run)", "delete Glimcastor's own" not in man and "gate --host parent" in man and R("gate", "--host", "parent")[0] == 0, man)
        R("status", "nomon", "deleted")
        code, d, *_ = R("winddown", "--slug", "dflt2", "--yes"); man = json.dumps(d["manual"])
        check("last parent story retired: manual says delete Glimcastor's own routines; gate --host parent exits 5", "delete Glimcastor's own" in man and R("gate", "--host", "parent")[0] == 5, man)
        # --- orphans: every category with a fix, and --cancel
        for s_ in ("dflt", "dflt2", "nomon"): R("set", s_, "routines={}")
        R("retired", "stuck", "--bot-deleted")
        R("new", "live", "--title", "Live", "--affects", "a", "--mode", "event"); R("set", "live", 'monitor.id="monitor_live"')
        R("new", "ghost", "--title", "Ghost", "--affects", "a", "--mode", "event"); R("set", "ghost", 'monitor.id="monitor_ghost"')
        json.dump({**json.load(open(mst)), "monitor_ghost": "cancelled"}, open(mst, "w"))
        R("new", "zombie", "--title", "Zombie", "--affects", "a", "--mode", "event"); R("set", "zombie", 'monitor.id="monitor_zombie"', 'status="deleted"')
        R("new", "lonely", "--title", "Lonely", "--affects", "a", "--mode", "event", "--host", "child"); R("set", "lonely", 'monitor.id="monitor_lonely"')
        R("new", "toldnot", "--title", "Told not", "--affects", "a", "--mode", "event", "--host", "child")
        R("set", "toldnot", 'monitor.id="monitor_toldnot"', 'owner={"agent_id":"ag_t","agent_name":"Told not Watch"}', 'status="deleted"')
        json.dump({**json.load(open(mst)), "monitor_toldnot": "cancelled", "monitor_stuck": "cancelled"}, open(mst, "w"))
        R("new", "kid", "--title", "Kid", "--affects", "a", "--mode", "event", "--host", "child"); R("set", "kid", 'monitor.id="monitor_kid"', 'owner={"agent_id":"ag_k","agent_name":"Kid Watch"}')
        mons = [{"monitor_id": m_, "metadata": {"tracker": t_}} for m_, t_ in
                [("monitor_live", "live"), ("monitor_lonely", "lonely"), ("monitor_kid", "kid"), ("monitor_zombie", "zombie"), ("monitor_nofolder", "gone-story"),
                 ("monitor_live_old", "live"), ("monitor_probe1", "probe")]] + [{"monitor_id": "monitor_untagged", "metadata": {}}]
        fm = {"FAKE_MONITORS": json.dumps(mons[:4]), "FAKE_MONITORS_PAGE2": json.dumps(mons[4:])}
        code, d, *_ = R("orphans", extra=fm)
        un = {m_["monitor_id"]: m_ for m_ in d["untracked_monitors"]}
        check("orphans pages the monitor list and finds a tagged monitor with no folder", "monitor_nofolder" in un and "no story folder" in un["monitor_nofolder"]["reason"], d)
        check("orphans finds a replaced monitor still running for a live story", "monitor_live_old" in un and "replaced" in un["monitor_live_old"]["reason"], un)
        check("orphans ignores untagged and probe monitors", "monitor_untagged" not in un and "monitor_probe1" not in un)
        check("orphans: retired story whose monitor still runs -> winddown fix", [x["tracker"] for x in d["retired_but_running"]] == ["zombie"] and "winddown --slug zombie" in d["retired_but_running"][0]["fix"], d["retired_but_running"])
        check("orphans: live story whose monitor is gone", [x["tracker"] for x in d["trackers_without_active_monitor"]] == ["ghost"], d["trackers_without_active_monitor"])
        check("orphans: retired child story whose bot was never told", [x["tracker"] for x in d["unretired_story_bots"]] == ["toldnot"] and "SendToAgent 'Told not Watch'" in d["unretired_story_bots"][0]["fix"], d["unretired_story_bots"])
        check("orphans: host child with no bot recorded", [x["tracker"] for x in d["child_without_owner"]] == ["lonely"], d["child_without_owner"])
        check("orphans lists live story bots to check against the bot list", [x["tracker"] for x in d["child_bots"]] == ["kid"], d["child_bots"])
        allfix = all("fix" in x for k in ("untracked_monitors", "retired_but_running", "trackers_without_active_monitor", "unretired_story_bots", "child_without_owner", "leftover_routines", "incomplete_stories") for x in d[k])
        check("every orphan finding carries a fix", allfix and not d["clean"], d)
        code, _, out, _ = R("orphans", "--cancel", "monitor_nofolder", extra=fm); check("orphans --cancel without --yes refuses", code != 0 and "--yes" in out, out)
        code, d, *_ = R("orphans", "--cancel", "monitor_live", "monitor_untagged", "--yes", extra=fm)
        check("orphans --cancel refuses a live story's monitor and an untagged one, cancels nothing", code != 0 and len(d["refused"]) == 2 and not d["cancelled"] and json.load(open(mst)).get("monitor_live") is None, d)
        code, d, *_ = R("orphans", "--cancel", "monitor_nofolder", "monitor_zombie", "monitor_live_old", "--yes", extra=fm)
        a2 = d["after"]
        check("orphans --cancel cancels the orphans, verifies, and the re-check no longer lists them",
              code == 0 and d["verified"] and all(x["status"] == "cancelled" for x in d["cancelled"]) and not a2["untracked_monitors"] and not a2["retired_but_running"], d)
    finally:
        e.close()

def hardening():
    """v0.3.2: routine kind aliases, routine idempotency, gate exits only 0/3/5, shared story bots, monitors Parallel
    no longer knows, slugs, corrupt files, parent-hosted shared routines, stuck self-deletes, file lock."""
    import datetime as _dt
    e = Env()
    try:
        mst = os.path.join(e.dir, "ms.json"); mx = {"FAKE_MON_STATE": mst}
        R = lambda *a, extra=None: e.run(*a, extra={**mx, **(extra or {})})
        T = os.path.join(e.dir, "trackers")
        tj = lambda s_: json.load(open(os.path.join(T, s_, "tracker.json")))
        def wj(s_, c): json.dump(c, open(os.path.join(T, s_, "tracker.json"), "w"))
        mk = lambda s_, *x: (R("new", s_, "--title", s_.title(), "--affects", "a", "--mode", "event", *x), R("set", s_, f'monitor.id="monitor_{s_.replace("-", "_")}"'))
        # --- routine kinds: the routine's name is accepted and normalized
        mk("al", "--host", "child"); R("set", "al", 'owner={"agent_id":"ag_al","agent_name":"Al Watch"}')
        code, d, *_ = R("routine", "al", "tracker-digest", "--id", "rt_a")
        check("routine accepts the routine name 'tracker-digest' and records kind digest", code == 0 and list(tj("al")["routines"]) == ["digest"] and d["kind"] == "digest", d)
        code, d, *_ = R("routine", "al", "Digest", "--pending-delete"); check("routine kind is case-insensitive", code == 0 and tj("al")["routines"]["digest"]["state"] == "pending-delete", d)
        code, _, out, _ = R("routine", "al", "weekly", "--id", "x"); check("routine rejects an unknown kind and names the three kinds", code != 0 and "sweep, digest or push" in out, out)
        c = tj("al"); c["routines"] = {"tracker-sweep": "rt_legacy"}; wj("al", c)
        code, d, *_ = R("status", "al"); check("a record saved under 'tracker-sweep' reads as kind sweep (label tracker-sweep, not tracker-tracker-sweep)",
                                                d["routines"] == [{"kind": "sweep", "id": "rt_legacy", "state": "active"}], d)
        code, d, *_ = R("routine", "al", "sweep", "--gone"); check("--gone on a migrated alias key removes it", code == 0 and tj("al")["routines"] == {}, tj("al"))
        # --- routine idempotency and safety
        R("routine", "al", "digest", "--id", "rt_d1")
        code, d, *_ = R("routine", "al", "digest", "--pending-delete"); at1 = tj("al")["routines"]["digest"]["at"]
        code, d, *_ = R("routine", "al", "digest", "--pending-delete"); check("pending-delete twice: second is a no-op (changed false)", code == 0 and d["changed"] is False and d["note"] == "already pending-delete", d)
        code, d, *_ = R("routine", "al", "digest", "--gone", "--id", "rt_other"); check("--gone --id X leaves a different recorded routine alone", code == 0 and d["changed"] is False and tj("al")["routines"]["digest"]["id"] == "rt_d1", d)
        code, d, *_ = R("routine", "al", "digest", "--gone"); code2, d2, *_ = R("routine", "al", "digest", "--gone")
        check("--gone twice: second says nothing to do, exit 0", code == 0 and code2 == 0 and d2["changed"] is False and "nothing to do" in d2["note"], d2)
        code, d, *_ = R("routine", "al", "push", "--pending-delete", "--id", "rt_unrecorded"); check("--pending-delete --id records a routine that was never recorded (v0.3.0 bot)", code == 0 and tj("al")["routines"]["push"] == {"id": "rt_unrecorded", "state": "pending-delete", "at": tj("al")["routines"]["push"]["at"]}, d)
        R("routine", "al", "sweep", "--id", "rt_s1"); code, d, *_ = R("routine", "al", "sweep", "--id", "rt_s2")
        check("--id over a different recorded id reports `replaced` so the old one gets deleted", code == 0 and d["replaced"] == "rt_s1", d)
        code, _, out, _ = R("routine", "al", "--gone"); check("routine without a kind explains usage", code != 0 and "KIND" in out, out)
        # --- gate: only 0, 3 or 5, and errors never delete
        G = lambda *a, extra=None: R("gate", *a, extra=extra)
        check("gate with no slug -> 3 (skip), not 2", G()[0] == 3)
        check("gate with an unknown flag -> 3 (skip), not 2", G("al", "--bogus")[0] == 3)
        check("gate with a path-like slug -> 3", G("../etc")[0] == 3)
        mk("cor"); open(os.path.join(T, "cor", "tracker.json"), "w").write("{ half written")
        code, d, *_ = G("cor"); check("gate on a corrupt tracker.json -> 3 with the error, never 5", code == 3 and "not valid JSON" in d["error"], d)
        mk("odd"); c = tj("odd"); c["status"] = "pause"; wj("odd", c)
        code, d, *_ = G("odd"); check("gate on an unknown status ('pause') -> 3, never deletes", code == 3 and "unknown status" in d["error"], d)
        code, d, *_ = R("gate", "al", extra={"TRACKERS_DIR": os.path.join(e.dir, "nowhere")}); check("gate with the trackers dir missing -> 3 (box replaced must not delete every routine)", code == 3, d)
        R("set", "al", 'routines={}'); R("status", "al", "deleted")
        check("gate on a retired story -> 5 even with another bot's name", G("al", "--agent", "Not Al Watch")[0] == 5)
        code, d, *_ = G("--host", "parent"); check("gate --host parent with an unreadable story file -> 3, never 5", code == 3 and "unreadable" in d["reason"], d)
        # --- slugs
        code, _, out, _ = R("new", "../escape", "--title", "x", "--affects", "a", "--mode", "event"); check("new refuses a path slug and creates nothing", code != 0 and not os.path.exists(os.path.join(e.dir, "escape")), out)
        code, _, out, _ = R("new", "_relay", "--title", "x", "--affects", "a", "--mode", "event"); check("new refuses a reserved '_' slug", code != 0, out)
        code, _, out, _ = R("new", "bad-hour", "--title", "x", "--affects", "a", "--mode", "scheduled", "--hour", "30"); check("a refused `new` leaves no empty folder", code != 0 and not os.path.exists(os.path.join(T, "bad-hour")), out)
        code, _, out, _ = R("log", "../../tmp", "x"); check("log refuses a path slug", code != 0, out)
        # --- list / winddown / orphans with a corrupt story
        code, d, *_ = R("list"); check("list shows an unreadable story as an error row instead of crashing", code == 0 and any(r_["slug"] == "cor" and "error" in r_ for r_ in d), d)
        code, _, out, _ = R("winddown", "--all", "--dry-run"); check("winddown --all refuses up front when a story file is unreadable", code != 0 and "not valid JSON" in out, out)
        code, d, *_ = R("orphans"); check("orphans lists unreadable story files and recent gate skips, each with a fix",
                                           [x["tracker"] for x in d["corrupt_stories"]] == ["cor"] and {x["kind"] for x in d["gate_errors"]} >= {"corrupt", "status", "usage"} and all("fix" in x for x in d["gate_errors"]) and not d["clean"], d)
        os.remove(os.path.join(T, "cor", "tracker.json")); import shutil as _sh; _sh.rmtree(os.path.join(T, "cor")); R("status", "odd", "deleted")
        os.remove(os.path.join(T, "_gate_errors.jsonl"))
        # --- one story bot running two stories: never tell the owner to delete a bot that still runs a live story
        mk("s-one", "--host", "child"); mk("s-two", "--host", "child")
        for s_ in ("s-one", "s-two"): R("set", s_, 'owner={"agent_id":"ag_shared","agent_name":"Shared Watch"}'); R("routine", s_, "digest", "--id", f"rt_{s_}")
        code, d, *_ = R("winddown", "--slug", "s-one", "--yes"); man = json.dumps(d["manual"])
        check("winddown of one of two stories on a bot: owner told to keep the bot, not delete it", code == 0 and "keep the bot 'Shared Watch'" in man and "delete the bot" not in man and "s-two" in man, man)
        R("routine", "s-one", "digest", "--pending-delete"); code, d, *_ = R("retired", "s-one")
        check("retired on a bot that still runs another story: owner_action keeps the bot", code == 0 and d["owner_action"].startswith("keep the bot 'Shared Watch'"), d)
        code, d, *_ = R("winddown", "--slug", "s-two", "--dry-run"); man = json.dumps(d["manual"])
        check("retiring the bot's last live story: now the owner deletes the bot", "delete the bot 'Shared Watch'" in man, man)
        code, d, *_ = R("winddown", "--slug", "s-one", "--slug", "s-two", "--slug", "s-two", "--dry-run")
        check("winddown dedupes a repeated --slug", d["trackers"] == ["s-one", "s-two"], d)
        mk("s-three", "--host", "child"); R("set", "s-three", 'owner={"agent_id":"ag_shared","agent_name":"Shared Watch"}')
        R("winddown", "--slug", "s-two", "--yes")
        code, d, *_ = R("retired", "s-two", "--bot-deleted")
        check("retired --bot-deleted clears the bot's other retired stories and warns about its live one",
              code == 0 and d["also_cleared"] == ["s-one"] and tj("s-one")["routines"] == {} and tj("s-one")["owner"]["bot_deleted_at"] and d["still_live"] == ["s-three"] and "s-three" in d["warning"], d)
        R("status", "s-three", "deleted")
        mk("hp"); R("status", "hp", "deleted"); code, _, out, _ = R("retired", "hp", "--bot-deleted"); check("retired --bot-deleted refuses a Glimcastor-hosted story", code != 0 and "host parent" in out, out)
        # --- a monitor Parallel no longer knows (404) counts as gone; an unreadable one does not
        mk("nf", "--host", "child"); R("set", "nf", 'owner={"agent_id":"ag_nf","agent_name":"Nf Watch"}')
        miss = {"FAKE_MON_MISSING": "monitor_nf"}
        code, d, *_ = R("winddown", "--slug", "nf", "--yes", extra=miss)
        check("winddown: a monitor Parallel says doesn't exist (404) is verified gone, no cancel attempted", code == 0 and d["verified_zero"] and not any(s_["do"] == "cancel monitor" for s_ in d["steps"]), d)
        code, d, *_ = R("retired", "nf", extra=miss); check("retired with a 404 monitor: verified_zero, reply says monitor gone", code == 0 and "monitor gone, verified_zero true" in d["reply"], d)
        mk("nd", "--host", "child"); R("status", "nd", "deleted")
        code, d, *_ = R("retired", "nd", extra={"FAKE_MON_DOWN": "1"}); check("retired with Parallel unreachable: exit 1, reply says monitor unreadable (not 'none')", code == 1 and "monitor unreadable, verified_zero false" in d["reply"], d)
        code, d, *_ = R("winddown", "--slug", "nd", "--yes", extra={"FAKE_MON_DOWN": "1"}); check("winddown with Parallel unreachable: verified_zero false, exit 1", code == 1 and d["verified_zero"] is False, d)
        R("winddown", "--slug", "nd", "--yes"); R("retired", "nd")
        # --- a monitor shared by a retired story and a live one is never cancelled
        mk("old-a"); mk("new-b"); R("set", "new-b", 'monitor.id="monitor_old_a"')
        code, d, *_ = R("winddown", "--slug", "old-a", "--yes")
        check("winddown keeps a monitor a live story also uses", code == 0 and json.load(open(mst)).get("monitor_old_a") != "cancelled" and any(s_["do"].startswith("keep monitor") for s_ in d["steps"]) and d["verified_zero"], d)
        fm = {"FAKE_MONITORS": json.dumps([{"monitor_id": "monitor_old_a", "metadata": {"tracker": "old-a"}}])}
        code, d, *_ = R("orphans", extra=fm); check("orphans: a monitor used by a live story is not 'retired_but_running'", d["retired_but_running"] == [], d["retired_but_running"])
        R("winddown", "--slug", "new-b", "--yes")
        # --- parent-hosted shared routines: recorded on every hosted story, cleared with --host parent
        mk("h1"); mk("h2")
        code, d, *_ = R("routine", "--host", "parent", "sweep", "--id", "rt_shared"); check("routine --host parent --id records the shared routine on every live hosted story",
                                                                                         code == 0 and sorted(x["tracker"] for x in d["stories"]) == ["h1", "h2"] and tj("h1")["routines"]["sweep"]["id"] == "rt_shared", d)
        R("winddown", "--slug", "h1", "--yes")
        code, d, *_ = R("orphans"); check("orphans: a retired hosted story's shared routine is not 'leftover' while another hosted story uses it", not any(x["tracker"] == "h1" for x in d["leftover_routines"]), d["leftover_routines"])
        R("winddown", "--slug", "h2", "--yes")
        code, d, *_ = R("orphans"); check("orphans: once no hosted story is left, the shared routine is leftover with the --host parent fix", any(x["tracker"] == "h2" and "routine --host parent sweep --gone" in x["fix"] for x in d["leftover_routines"]), d["leftover_routines"])
        code, d, *_ = R("routine", "--host", "parent", "sweep", "--gone"); check("routine --host parent sweep --gone clears it from every hosted story", code == 0 and tj("h1")["routines"] == {} and tj("h2")["routines"] == {}, d)
        # --- a pending-delete that never fires is reported as stuck
        mk("stk", "--host", "child"); R("set", "stk", 'owner={"agent_id":"ag_stk","agent_name":"Stk Watch"}'); R("routine", "stk", "push", "--id", "rt_p"); R("routine", "stk", "digest", "--id", "rt_d")
        R("winddown", "--slug", "stk", "--yes"); R("routine", "stk", "push", "--pending-delete"); R("routine", "stk", "digest", "--pending-delete"); R("retired", "stk")
        old = (_dt.datetime.now().astimezone() - _dt.timedelta(hours=3)).isoformat(timespec="minutes")
        c = tj("stk"); c["routines"]["push"]["at"] = old; c["routines"]["digest"]["at"] = old; wj("stk", c)
        code, d, *_ = R("orphans"); sk = [x["routine"] for x in d["stuck_pending_delete"] if x["tracker"] == "stk"]
        check("orphans: a push routine pending-delete for 3h is stuck (it only runs when rung); a digest is not yet", sk == ["tracker-push (rt_p, deletes itself on its next run)"] and "delete the bot" in d["stuck_pending_delete"][0]["fix"], d["stuck_pending_delete"])
        # --- the lock: two writers never lose an update
        mk("lk"); import threading
        errs = []
        def w(i):
            r_ = subprocess.run([sys.executable, TK, "set", "lk", f'caps.k{i}={i}'], capture_output=True, text=True,
                                env={**os.environ, "TRACKERS_DIR": T, "PARALLEL_CLI": e.cli, "PYTHONDONTWRITEBYTECODE": "1"})
            if r_.returncode: errs.append(r_.stdout)
        ths = [threading.Thread(target=w, args=(i,)) for i in range(8)]; [t_.start() for t_ in ths]; [t_.join() for t_ in ths]
        rs = [subprocess.run([sys.executable, TK, "routine", "lk", k, "--id", "rt_" + k], capture_output=True, text=True, env={**os.environ, "TRACKERS_DIR": T, "PARALLEL_CLI": e.cli})
              for k in ("sweep", "digest", "push")]
        check("concurrent writers: every command succeeds, tracker.json stays valid JSON and keeps every routine",
              not errs and all(r_.returncode == 0 for r_ in rs) and sorted(tj("lk")["routines"]) == ["digest", "push", "sweep"]
              and all(tj("lk")["caps"].get(f"k{i}") == i for i in range(8)), (errs, tj("lk")["caps"]))
        check("no temp files left behind by atomic writes", not [n for n in os.listdir(os.path.join(T, "lk")) if n.startswith(".tmp-")])
        # --- status on a retired story: read-only view still works on a v0.3.1-shaped record (no `at`)
        mk("v31", "--host", "child"); c = tj("v31"); c["status"] = "deleted"; c["routines"] = {"digest": {"id": "tracker-digest-v31", "state": "pending-delete"}}; wj("v31", c)
        code, d, *_ = R("status", "v31"); check("status reads a v0.3.1 pending-delete record (no `at`)", code == 0 and d["routines"] == [{"kind": "digest", "id": "tracker-digest-v31", "state": "pending-delete"}], d)
        code, d, *_ = R("orphans"); check("a v0.3.1 pending-delete record (no `at`) is not called stuck", not any(x["tracker"] == "v31" for x in d["stuck_pending_delete"]), d["stuck_pending_delete"])
    finally:
        e.close()

def install_test():
    """install.sh from a local tarball: verified swap with a backup; a bad tarball or failed check leaves dest as it was."""
    import tarfile
    d = tempfile.mkdtemp(prefix="kit-install-test-")
    try:
        sums = os.path.join(KIT, "SHA256SUMS")
        listed = [l.split(None, 1)[1].strip().lstrip("*") for l in open(sums) if l.strip()]
        ok_sums = subprocess.run(["sha256sum", "--quiet", "-c", "SHA256SUMS"], cwd=KIT, capture_output=True, text=True).returncode == 0
        if ok_sums and os.path.exists(os.path.join(KIT, ".git")):
            gl = subprocess.run(["git", "ls-files"], cwd=KIT, capture_output=True, text=True)
            if gl.returncode == 0:
                tracked = {x.strip() for x in gl.stdout.splitlines() if x.strip() and x.strip() != "SHA256SUMS"}
                ok_sums = tracked == set(listed)
        check("SHA256SUMS matches every file in this kit (regenerate it after edits)", ok_sums)
        if not ok_sums: return
        def tarball(name, mutate=None, extra=None):
            t = os.path.join(d, name)
            with tarfile.open(t, "w:gz") as tf:
                for rel in listed + ["SHA256SUMS"]:
                    src = os.path.join(KIT, rel)
                    if mutate and rel == mutate:
                        m = os.path.join(d, "m-" + os.path.basename(rel)); open(m, "w").write(open(src).read() + "\n# tampered\n"); src = m
                    tf.add(src, arcname="tracker-kit-x/" + rel)
                if extra:
                    x = os.path.join(d, "extra.py"); open(x, "w").write("print(1)\n"); tf.add(x, arcname="tracker-kit-x/" + extra)
            return t
        dest = os.path.join(d, "trackers", "kit"); os.makedirs(dest); open(os.path.join(dest, "OLD_MARKER"), "w").write("old")
        ver = open(os.path.join(KIT, "VERSION")).read().strip()
        I = lambda tb, tag=ver: subprocess.run(["bash", os.path.join(KIT, "install.sh"), tag, dest], capture_output=True, text=True, timeout=180,
                                               env={**os.environ, "TRACKER_KIT_TARBALL": tb, "PYTHONDONTWRITEBYTECODE": "1"})
        r = I(tarball("bad.tgz", mutate="tracker.py"))
        check("install: a tampered file fails the checksum and leaves the old kit in place", r.returncode != 0 and "checksum" in r.stdout and os.path.exists(os.path.join(dest, "OLD_MARKER")), r.stdout + r.stderr)
        r = I(tarball("extra.tgz", extra="sneaky.py"))
        check("install: a file not covered by SHA256SUMS is refused", r.returncode != 0 and "not covered" in r.stdout and os.path.exists(os.path.join(dest, "OLD_MARKER")), r.stdout + r.stderr)
        r = I(tarball("good.tgz"), tag="v9.9.9")
        check("install: a VERSION that doesn't match the tag is refused", r.returncode != 0 and "VERSION" in r.stdout and os.path.exists(os.path.join(dest, "OLD_MARKER")), r.stdout + r.stderr)
        r = I(tarball("good.tgz"))
        prev = [n for n in os.listdir(os.path.dirname(dest)) if n.startswith("kit.prev-")]
        check("install: verified kit swapped in, previous kit kept as kit.prev-*, no kit.new-* left",
              r.returncode == 0 and open(os.path.join(dest, "VERSION")).read().strip() == ver and len(prev) == 1
              and os.path.exists(os.path.join(os.path.dirname(dest), prev[0], "OLD_MARKER")) and not [n for n in os.listdir(os.path.dirname(dest)) if ".new-" in n], r.stdout + r.stderr)
        # v0.7.2 K-27: same-second back-to-back installs create distinct sibling kit.prev-* dirs with zero nesting or leftovers
        stub_bin = os.path.join(d, "stub-bin"); os.makedirs(stub_bin)
        stub_date = os.path.join(stub_bin, "date")
        open(stub_date, "w").write("#!/bin/sh\necho 20261209-120000\n"); os.chmod(stub_date, 0o755)
        def I_fixed(tb):
            return subprocess.run(["bash", os.path.join(KIT, "install.sh"), ver, dest], capture_output=True, text=True, timeout=180,
                                  env={**os.environ, "PATH": stub_bin + ":" + os.environ.get("PATH", ""), "TRACKER_KIT_TARBALL": tb, "PYTHONDONTWRITEBYTECODE": "1"})
        tb_good = tarball("good2.tgz")
        r_a = I_fixed(tb_good); r_b = I_fixed(tb_good)
        prev_all = sorted(n for n in os.listdir(os.path.dirname(dest)) if n.startswith("kit.prev-"))
        nested = [n for n in prev_all if os.path.exists(os.path.join(os.path.dirname(dest), n, "kit"))]
        leftovers = [n for n in os.listdir(os.path.dirname(dest)) if ".new-" in n or ".install.lock" in n]
        check("install: same-second back-to-back installs make distinct sibling kit.prev-* dirs with no nesting or lock/new leftovers",
              r_a.returncode == 0 and r_b.returncode == 0 and len(prev_all) == 3 and not nested and not leftovers,
              f"rc=({r_a.returncode},{r_b.returncode}) prev={prev_all} nested={nested} leftovers={leftovers}")
    finally:
        shutil.rmtree(d, ignore_errors=True)

ACCTS = [{"id": "a" * 32, "name": "Work Co"}, {"id": "b" * 32, "name": "Personal"}]
CF = {"script_exists": False}

def fake_cf_api(accounts):
    """Tiny local stand-in for the Cloudflare API: token verify, GET /accounts, /accounts/{id}, workers subdomain."""
    import http.server, threading
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_GET(self):
            path = self.path.split("?")[0]; ids = [x["id"] for x in accounts]
            if path == "/user/tokens/verify": body = {"success": True, "result": {"status": "active"}}
            elif path == "/accounts": body = {"success": True, "result": accounts}
            elif path.startswith("/accounts/") and path.endswith("/workers/subdomain"):
                body = {"success": True, "result": {"subdomain": "someone"}} if path.split("/")[2] in ids else {"success": False, "errors": [{"code": 10000, "message": "Authentication error"}]}
            elif "/workers/scripts/" in path: body = {"success": CF["script_exists"], "result": {}, "errors": [] if CF["script_exists"] else [{"code": 10007}]}
            elif path.startswith("/accounts/"): body = {"success": path.split("/")[2] in ids, "result": {}, "errors": []}
            else: body = {"success": False, "errors": [{"message": "nope"}]}
            raw = json.dumps(body).encode(); self.send_response(200); self.send_header("content-type", "application/json"); self.end_headers(); self.wfile.write(raw)
    srv = http.server.HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv

RELAY_OPS = []
PING_HOOKS = []

def fake_relay(admin_key):
    """Local stand-in for Tail Slap's /admin/routes (bearer check, put/del/list/ping)."""
    import http.server, threading
    routes, pings = {}, []
    K = fake_relay.knobs = {"get_lag": 0, "ping_fail": 0}   # v0.5.1: reads that lag behind a put, and pings that time out first
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_POST(self):
            b = json.loads(self.rfile.read(int(self.headers["content-length"])))
            if self.path == "/":   # signed webhook (relay.forget from winddown in single-route mode)
                RELAY_OPS.append((b["type"], b["data"]["monitor_id"], bool(self.headers.get("webhook-signature"))))
                raw = json.dumps({"forgot": b["data"]["monitor_id"]}).encode(); self.send_response(200); self.end_headers(); self.wfile.write(raw); return
            RELAY_OPS.append((b.get("op"), b.get("monitor_id")))
            if self.headers.get("authorization") != "Bearer " + admin_key: code, body = 401, {"error": "bad admin key"}
            elif b["op"] == "put": routes[b["monitor_id"]] = b; code, body = 200, {"ok": True, "monitor_id": b["monitor_id"]}
            elif b["op"] == "del": code, body = 200, {"ok": True, "deleted": routes.pop(b["monitor_id"], None) is not None}
            elif b["op"] == "get":
                lag = K["get_lag"] > 0 and b["monitor_id"] in routes
                if lag: K["get_lag"] -= 1
                code, body = 200, {"exists": b["monitor_id"] in routes and not lag, "monitor_id": b["monitor_id"], "tracker": (routes.get(b["monitor_id"]) or {}).get("tracker")}
            elif b["op"] == "ping":
                pings.append(b["monitor_id"]); code, body = (200, {"forwarded": True}) if b["monitor_id"] in routes else (404, {"error": "no route"})
                if K["ping_fail"] > 0 and code == 200: K["ping_fail"] -= 1; code, body = 502, {"error": "routine webhook unreachable: TimeoutError"}
                for h in PING_HOOKS: h(b["monitor_id"])
            else: code, body = 200, {"routes": [{"monitor_id": k, "tracker": v["tracker"], "agent": v["agent"]} for k, v in routes.items()]}
            raw = json.dumps(body).encode(); self.send_response(code); self.send_header("content-type", "application/json"); self.end_headers(); self.wfile.write(raw)
    srv = http.server.HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, routes, pings

def relay_cli():
    d = tempfile.mkdtemp(prefix="relay-cli-test-")
    srv = fake_cf_api(ACCTS)
    try:
        fw = os.path.join(d, "fake-wrangler"); open(fw, "w").write(FAKE_WRANGLER); os.chmod(fw, 0o755)
        st = os.path.join(d, "state.json"); dep = os.path.join(d, "relay-deploy")
        base = {k: v for k, v in os.environ.items() if k not in ("CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID", "PARALLEL_API_KEY", *SECRET_NAMES)}
        base = {k: v for k, v in base.items() if not k.startswith("ROUTINE_WEBHOOK_SECRET_") and k not in ("RELAY_ADMIN_KEY_FILE", "RELAY_NAME")}
        env = {**base, "RELAY_WRANGLER": f"{sys.executable} {fw}", "FAKE_WR_STATE": st, "RELAY_DEPLOY_DIR": dep, "PYTHONDONTWRITEBYTECODE": "1",
               "TRACKERS_DIR": os.path.join(d, "trackers")}
        R = os.path.join(KIT, "relay", "relay.py")
        def rr(*args, extra=None):
            r = subprocess.run([sys.executable, R, *args], capture_output=True, text=True, env={**env, **(extra or {})}, timeout=60)
            try: data = json.loads(r.stdout)
            except json.JSONDecodeError: data = None
            return r.returncode, data, r.stdout + r.stderr
        tok = {"CLOUDFLARE_API_TOKEN": "tok_test_not_real", "RELAY_CF_API": f"http://127.0.0.1:{srv.server_port}"}
        code, j, out = rr("doctor", extra={**tok, "CLOUDFLARE_ACCOUNT_ID": "c" * 32})
        check("relay doctor FAILS when the token cannot reach CLOUDFLARE_ACCOUNT_ID, and lists the accounts it sees",
              code != 0 and j["ok"] is False and j["account_id"] is None and "Work Co (" + "a" * 32 + ")" in j["error"] and "Personal (" + "b" * 32 + ")" in j["error"], out)
        code, j, out = rr("doctor", extra={**tok, "CLOUDFLARE_ACCOUNT_ID": "b" * 32}); check("relay doctor ok when the token reaches the account", code == 0 and j["ok"] and j["account_id"] == "b" * 32 and j["account_name"] == "Personal" and j["subdomain"] == "someone", out)
        code, j, out = rr("doctor", extra=tok); check("relay doctor: two accounts, none chosen -> fails and lists them", code != 0 and "Work Co" in j["error"] and "Personal" in j["error"], out)
        code, j, out = rr("deploy", "--skip-install", extra={**tok, "CLOUDFLARE_ACCOUNT_ID": "c" * 32}); check("relay deploy refuses an account the token cannot reach", code != 0 and "cannot reach account" in out, out)
        code, j, _ = rr("doctor"); check("relay doctor: wrangler login + single account found", code == 0 and j["auth"] == "wrangler_login" and j["account_id"] == "0123456789abcdef0123456789abcdef", j)
        code, j, out = rr("deploy", "--skip-install", extra={"FAKE_NO_SUBDOMAIN": "1"}); check("relay deploy explains a missing workers.dev subdomain", code != 0 and "subdomain" in out, out)
        check("relay deploy created the KV namespace once", [c for c in json.load(open(st))["calls"] if c[:3] == ["kv", "namespace", "create"]] == [["kv", "namespace", "create"]])
        code, j, out = rr("deploy", "--skip-install")
        cfg = json.load(open(os.path.join(dep, "wrangler.jsonc"))) if os.path.exists(os.path.join(dep, "wrangler.jsonc")) else {}
        check("relay deploy: KV created, config filled, url parsed", code == 0 and j["url"] == "https://tracker-relay.someone.workers.dev/"
              and cfg.get("account_id") == "0123456789abcdef0123456789abcdef" and cfg["kv_namespaces"][0]["id"] == "f" * 32 and cfg["triggers"]["crons"], out)
        code, j, _ = rr("deploy", "--skip-install"); check("relay deploy again reuses the KV namespace", code == 0 and j["kv_created"] is False and j["name"] == "tail-slap")
        json.dump({"push": {"worker": "tracker-relay"}}, open(os.path.join(d, "_setup.json"), "w"))
        code, j, _ = rr("deploy", "--skip-install", extra={"TRACKERS_DIR": d})
        check("relay worker name follows push.worker in _setup.json (v0.2.0 installs keep tracker-relay)", code == 0 and j["name"] == "tracker-relay", j)
        code, j, _ = rr("deploy", "--skip-install", "--name", "custom", extra={"TRACKERS_DIR": d}); check("relay --name wins", code == 0 and j["name"] == "custom", j)
        os.remove(os.path.join(d, "_setup.json"))
        s0 = json.load(open(st)); s0["kv"] = [k for k in s0["kv"] if k["title"] == "tail-slap-dedup"]; json.dump(s0, open(st, "w"))
        code, j, out = rr("secrets"); check("relay secrets refuses when env vars are missing, names them", code != 0 and all(n in out for n in SECRET_NAMES), out)
        vals = {n: "v" * (10 + i) for i, n in enumerate(SECRET_NAMES)}
        code, j, out = rr("secrets", extra=vals); s = json.load(open(st))
        check("relay secrets pipes each value on stdin, prints names only", code == 0 and s["secrets"] == {n: len(v) for n, v in vals.items()} and "vvvvvvvvvv" not in out, out)
        code, j, out = rr("secrets", "--routine-id", "abc-123", "--routine-url", "https://routine.test/h", extra={"PARALLEL_WEBHOOK_SECRET": "w" * 8})
        check("relay secrets --routine-id fails clearly when the routine env var is missing", code != 0 and "ROUTINE_WEBHOOK_SECRET_abc-123" in out and "bash -lc" in out, out)
        code, j, out = rr("secrets", "--routine-id", "abc-123", "--routine-url", "https://routine.test/h", extra={"PARALLEL_WEBHOOK_SECRET": "w" * 8, "ROUTINE_WEBHOOK_SECRET_abc_123": "k" * 12}); s = json.load(open(st))
        check("relay secrets --routine-id reads the sender key from $ROUTINE_WEBHOOK_SECRET_<id>, never prints it", code == 0 and s["secrets"]["ROUTINE_SENDER_KEY"] == 12 and s["secrets"]["ROUTINE_WEBHOOK_URL"] == len("https://routine.test/h") and "kkkk" not in out, out)
        # --- v0.3 route mode: admin key file, secrets without a default route, routes with no Cloudflare token
        kf = os.path.join(d, "trackers", "_relay", "admin.key")
        code, j, out = rr("secrets", extra={"PARALLEL_WEBHOOK_SECRET": "w" * 8}); check("secrets without a default route and no admin key: refuses, points at admin-key", code != 0 and "admin-key" in out, out)
        code, j, out = rr("admin-key"); s = json.load(open(st)); key = open(kf).read().strip()
        check("admin-key writes a 0600 key file in a 0700 dir and puts RELAY_ADMIN_KEY, never prints it",
              code == 0 and j["created"] and oct(os.stat(kf).st_mode & 0o777) == "0o600" and oct(os.stat(os.path.dirname(kf)).st_mode & 0o777) == "0o700"
              and s["secrets"]["RELAY_ADMIN_KEY"] == len(key) and len(key) >= 32 and key not in out, out)
        code, j, out = rr("admin-key"); check("admin-key again reuses the same key (idempotent)", code == 0 and not j["created"] and open(kf).read().strip() == key)
        code, j, out = rr("admin-key", "--rotate"); key2 = open(kf).read().strip(); check("admin-key --rotate makes a new key", code == 0 and key2 != key and key2 not in out)
        code, j, out = rr("secrets", extra={"PARALLEL_WEBHOOK_SECRET": "w" * 8}); check("secrets in route mode sets only the Parallel secret", code == 0 and j["set"] == ["PARALLEL_WEBHOOK_SECRET"] and j["default_route"] is False, out)
        code, j, out = rr("secrets", extra={"PARALLEL_WEBHOOK_SECRET": "w" * 8, "ROUTINE_WEBHOOK_URL": "https://r.test/h"}); check("secrets refuses half a default route", code != 0 and "ROUTINE_SENDER_KEY" in out, out)
        rsrv, routes, pings = fake_relay(key2)
        try:
            ru = f"http://127.0.0.1:{rsrv.server_port}"
            json.dump({"push": {"relay_url": ru + "/"}}, open(os.path.join(d, "trackers", "_setup.json"), "w"))
            code, j, out = rr("route", "add", "monitor_c1", "--routine-id", "R1", "--routine-url", "https://child.test/hook", "--tracker", "story-one")
            check("route add fails clearly when the bot's own routine env var is missing", code != 0 and "ROUTINE_WEBHOOK_SECRET_R1" in out, out)
            code, j, out = rr("route", "add", "monitor_c1", "--routine-id", "R1", "--routine-url", "https://child.test/hook", "--tracker", "story-one", "--agent", "Story One Watch",
                              extra={"ROUTINE_WEBHOOK_SECRET_R1": "sk_child_secret_value"})
            check("route add registers url + the routine's own sender key with the admin key; prints neither key",
                  code == 0 and routes["monitor_c1"]["key"] == "sk_child_secret_value" and routes["monitor_c1"]["url"] == "https://child.test/hook"
                  and "sk_child_secret_value" not in out and key2 not in out, out)
            # v0.5.1: the id may be the routine URL's tail, or the only ROUTINE_WEBHOOK_SECRET_* in the shell; several and no match is an error that names ids
            code, j, out = rr("route", "add", "monitor_c1", "--routine-id", "my-routine-name", "--routine-url", "https://child.test/hook", "--tracker", "story-one",
                              extra={"ROUTINE_WEBHOOK_SECRET_AB12CD34EF56": "sk_only_one_value"})
            check("route add with the routine's name as --routine-id falls back to the shell's only ROUTINE_WEBHOOK_SECRET_*, says so, never prints it",
                  code == 0 and routes["monitor_c1"]["key"] == "sk_only_one_value" and j["secret_id"] == "AB12CD34EF56" and "only" in j["key_from"] and "sk_only_one_value" not in out, out)
            code, j, out = rr("route", "add", "monitor_c1", "--routine-url", "https://api.test/automations/webhook/ab12cd34ef56", "--tracker", "story-one",
                              extra={"ROUTINE_WEBHOOK_SECRET_AB12CD34EF56": "sk_url_value_xx", "ROUTINE_WEBHOOK_SECRET_999999999999": "sk_other_value"})
            check("route add without --routine-id derives the secret id from the routine URL when several env vars exist",
                  code == 0 and routes["monitor_c1"]["key"] == "sk_url_value_xx" and j["secret_id"] == "AB12CD34EF56" and "URL" in j["key_from"], out)
            code, j, out = rr("route", "add", "monitor_c1", "--routine-id", "tracker-push", "--routine-url", "https://child.test/hook", "--tracker", "story-one",
                              extra={"ROUTINE_WEBHOOK_SECRET_AB12CD34EF56": "sk_a_value_xx", "ROUTINE_WEBHOOK_SECRET_999999999999": "sk_b_value_xx"})
            check("route add is refused when the id matches nothing and several secrets exist: names the ids, not the keys",
                  code != 0 and "AB12CD34EF56" in out and "999999999999" in out and "short id" in out and "sk_a_value_xx" not in out and "sk_b_value_xx" not in out, out)
            fake_relay.knobs["get_lag"] = 2; t0 = time.time()
            code, j, out = rr("route", "add", "monitor_c1", "--routine-id", "R1", "--routine-url", "https://child.test/hook", "--tracker", "story-one", extra={"ROUTINE_WEBHOOK_SECRET_R1": "sk_child_secret_value"})
            check("route add polls until the route is visible (KV lag) and reports it", code == 0 and j["visible"] is True and j["waited_s"] >= 2 and fake_relay.knobs["get_lag"] == 0, out)
            fake_relay.knobs["get_lag"] = 1
            code, j, out = rr("route", "get", "monitor_c1"); check("route get waits through a missing read", code == 0 and j["exists"] is True, out)
            code, j, out = rr("route", "get", "monitor_nope", "--wait", "0"); check("route get --wait 0 answers once", code == 0 and j["exists"] is False and "waited_s" not in j, out)
            pings.clear(); fake_relay.knobs["ping_fail"] = 1
            code, j, out = rr("route", "ping", "monitor_c1"); check("route ping retries a timeout with backoff and succeeds on the next try", code == 0 and j["attempts"] == 2 and len(pings) == 2, out)
            pings.clear(); fake_relay.knobs["ping_fail"] = 0
            code, j, out = rr("route", "ping", "monitor_c1"); check("route ping reaches the route", code == 0 and pings == ["monitor_c1"], out)
            code, j, out = rr("route", "ls"); check("route ls lists the route", code == 0 and [r["monitor_id"] for r in j["routes"]] == ["monitor_c1"], out)
            code, j, out = rr("route", "rm", "monitor_c1"); check("route rm removes it", code == 0 and j["deleted"] and not routes, out)
            # winddown + orphans with route mode on: the route goes too, and a stray route is reported
            fcli = os.path.join(d, "fake-cli"); open(fcli, "w").write(FAKE_CLI); os.chmod(fcli, 0o755)
            tenv = {**env, "PARALLEL_CLI": fcli, "FAKE_MON_STATE": os.path.join(d, "ms.json")}
            T = lambda *a: subprocess.run([sys.executable, TK, *a], capture_output=True, text=True, env=tenv, timeout=60)
            T("new", "story", "--title", "Story", "--affects", "x", "--mode", "event"); T("set", "story", 'monitor.id="monitor_c2"', 'host="child"', 'owner={"agent_name":"Story Watch"}')
            rr("route", "add", "monitor_c2", "--routine-id", "R2", "--routine-url", "https://child.test/h2", "--tracker", "story", extra={"ROUTINE_WEBHOOK_SECRET_R2": "sk_two_value_x"})
            rr("route", "add", "monitor_stray", "--routine-id", "R2", "--routine-url", "https://child.test/h3", "--tracker", "gone", extra={"ROUTINE_WEBHOOK_SECRET_R2": "sk_two_value_x"})
            r = T("orphans"); j = json.loads(r.stdout); check("orphans reports a relay route with no live tracker", [x["monitor_id"] for x in j["stray_routes"]] == ["monitor_stray"] and j["routes_checked"], r.stdout)
            r = T("winddown", "--slug", "story", "--yes"); j = json.loads(r.stdout)
            check("winddown removes the story's relay route and verifies it is gone", r.returncode == 0 and j["verified_zero"] and "monitor_c2" not in routes and "monitor_stray" in routes, r.stdout)
            # v0.3.1: a hooked story on the default route (no own route) still gets `route rm`, which drops its heartbeat
            T("new", "dflt-route", "--title", "D", "--affects", "x", "--mode", "event"); T("set", "dflt-route", 'monitor.id="monitor_d1"', 'push={"relay_url":"x"}')
            RELAY_OPS.clear(); r = T("winddown", "--slug", "dflt-route", "--yes"); j = json.loads(r.stdout)
            check("winddown: hooked story without its own route still sends route rm (drops the relay heartbeat)", r.returncode == 0 and ("del", "monitor_d1") in RELAY_OPS and j["verified_zero"], (RELAY_OPS, r.stdout))
            RELAY_OPS.clear(); r = T("winddown", "--slug", "dflt-route", "--dry-run"); j = json.loads(r.stdout)
            check("winddown re-run: no relay step, already_retired", j["steps"] == [] and j["already_retired"] and ("del", "monitor_d1") not in RELAY_OPS, r.stdout)
            r = T("orphans"); j = json.loads(r.stdout); check("orphans: stray route carries a route rm fix", all("route rm" in x["fix"] for x in j["stray_routes"]) and j["stray_routes"], r.stdout)
            # single-route relay (no admin key file): winddown sends a signed relay.forget, or lists it as manual without the secret
            nok = {**tenv, "RELAY_ADMIN_KEY_FILE": os.path.join(d, "absent.key")}
            N = lambda *a, extra=None: subprocess.run([sys.executable, TK, *a], capture_output=True, text=True, env={**nok, **(extra or {})}, timeout=60)
            N("new", "legacy", "--title", "L", "--affects", "x", "--mode", "event"); N("set", "legacy", 'monitor.id="monitor_l1"', 'push={"relay_url":"x"}')
            r = N("winddown", "--slug", "legacy", "--yes", extra={"PARALLEL_WEBHOOK_SECRET": ""}); j = json.loads(r.stdout)
            check("single-route winddown without the signing secret: manual forget step with the exact command", "forget" in json.dumps(j["manual"]) and "monitor_l1" in json.dumps(j["manual"]), r.stdout)
            lj = json.load(open(os.path.join(d, "trackers", "legacy", "tracker.json")))
            r = N("winddown", "--slug", "legacy", "--dry-run", extra={"PARALLEL_WEBHOOK_SECRET": ""}); j = json.loads(r.stdout)
            check("single-route: a skipped forget keeps the webhook record, so a re-run retries it (not already_retired)",
                  lj.get("push") and any(s_["do"] == "forget heartbeat on the relay" for s_ in j["steps"]) and not j["already_retired"], r.stdout)
            N("set", "legacy", 'push={"relay_url":"x"}'); RELAY_OPS.clear()
            import base64 as _b64
            r = N("winddown", "--slug", "legacy", "--yes", extra={"PARALLEL_WEBHOOK_SECRET": "whsec_" + _b64.b64encode(b"k" * 24).decode()}); j = json.loads(r.stdout)
            check("single-route winddown sends a signed relay.forget for the cancelled monitor", ("relay.forget", "monitor_l1", True) in RELAY_OPS and not any(s_.get("error") for s_ in j["steps"]), (RELAY_OPS, r.stdout))
            check("single-route: after the forget worked the webhook record is cleared", "push" not in json.load(open(os.path.join(d, "trackers", "legacy", "tracker.json"))), r.stdout)
            # v0.3.2: a webhook-triggered push routine only runs when the relay rings it. winddown marks the story deleted,
            # rings it once (its gate exits 5 and it deletes itself), then removes the route.
            T("new", "pst", "--title", "P", "--affects", "x", "--mode", "event", "--host", "child")
            T("set", "pst", 'monitor.id="monitor_p1"', 'owner={"agent_id":"ag_p","agent_name":"P Watch"}', 'push={"relay_url":"x"}'); T("routine", "pst", "push", "--id", "rt_push")
            rr("route", "add", "monitor_p1", "--routine-id", "R2", "--routine-url", "https://child.test/hp", "--tracker", "pst", extra={"ROUTINE_WEBHOOK_SECRET_R2": "sk_two_value_x"})
            seen_at_ping = []
            def push_wakes(mid):   # what the push routine's own run does: gate, then delete itself and record --gone
                if mid != "monitor_p1": return
                g_ = T("gate", "pst", "--agent", "P Watch"); seen_at_ping.append(g_.returncode)
                if g_.returncode == 5: T("routine", "pst", "push", "--gone")
            PING_HOOKS.append(push_wakes); RELAY_OPS.clear()
            try: r = T("winddown", "--slug", "pst", "--yes"); j = json.loads(r.stdout)
            finally: PING_HOOKS.clear()
            ops = [o for o in RELAY_OPS if o[1:2] == ("monitor_p1",)]
            check("winddown rings the push routine before route rm, after the story is marked deleted (its gate says 5)",
                  ("ping", "monitor_p1") in ops and ops.index(("ping", "monitor_p1")) < ops.index(("del", "monitor_p1")) and seen_at_ping == [5], (ops, seen_at_ping, r.stdout))
            pj = json.load(open(os.path.join(d, "trackers", "pst", "tracker.json")))
            check("a routine's write during winddown is not lost: push routine stays --gone, webhook record cleared, verified_zero",
                  pj["routines"] == {} and "push" not in pj and pj["status"] == "deleted" and j["verified_zero"], (pj, r.stdout))

            os.chmod(kf, 0o644); code, j, out = rr("route", "ls"); os.chmod(kf, 0o600); check("route refuses a world-readable admin key file", code != 0 and "chmod 600" in out, out)
            code, j, out = rr("route", "ls", extra={"RELAY_ADMIN_KEY_FILE": os.path.join(d, "nope.key")}); check("route without the key file explains who creates it", code != 0 and "admin-key" in out, out)
        finally:
            rsrv.shutdown()
        code, j, out = rr("teardown"); check("relay teardown needs --yes", code != 0 and "--yes" in out)
        code, j, out = rr("teardown", "--yes", extra={"FAKE_KV_STUCK": "1"})
        check("relay teardown: a KV delete that fails is reported, verified_zero false", code != 0 and j["kv_remaining"] and j["errors"] and j["verified_zero"] is False, out)
        CF["script_exists"] = True
        code, j, out = rr("teardown", "--yes", extra={**tok, "CLOUDFLARE_ACCOUNT_ID": "b" * 32}); CF["script_exists"] = False
        check("relay teardown: Worker still listed by the API -> not verified", code != 0 and j["worker_still_listed"] is True and j["verified_zero"] is False, out)
        code, j, out = rr("teardown", "--yes", extra={**tok, "CLOUDFLARE_ACCOUNT_ID": "b" * 32}); s = json.load(open(st))
        check("relay teardown deletes worker + KV + admin key, re-lists, verified_zero", code == 0 and j["verified_zero"] and j["kv_remaining"] == [] and s["kv"] == []
              and j["worker_still_listed"] is False and not os.path.exists(kf) and "API Tokens" in j["manual"], out)
        code, j, out = rr("teardown", "--yes"); check("relay teardown again is a clean no-op", code == 0 and j["verified_zero"] and j["kv_deleted"] == [], out)
    finally:
        srv.shutdown(); shutil.rmtree(d, ignore_errors=True)

if __name__ == "__main__":
    selfcheck()
    if "--quick" not in sys.argv: full()
    bad = [n for n, ok in results if not ok]
    print(f"\n{len(results) - len(bad)}/{len(results)} checks passed" + (f"; failed: {bad}" if bad else ""))
    sys.exit(1 if bad else 0)
