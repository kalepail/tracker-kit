"""v0.4.0 offline tests: modes, active hours, extensions (+ hard floor), sources, adopt + shadow, v0.3.2 migration.
Run through tests/test_kit.py (it passes its check/Env helpers in)."""
import datetime as dt, http.server, importlib.util, json, os, shutil, threading

def _mod(tk):
    spec = importlib.util.spec_from_file_location("tracker_under_test", tk); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m

def _w(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f: f.write(text)
    return path

CRYPTO_EXT = {
    "skills": ["coinbase-price"],
    "plugins": [{"name": "X", "id": 49086599, "why": "read-only X search for the poll source"}],
    "sources": [{"name": "x-poll", "type": "x_search", "query": "(from:adam3us OR from:lopp) bitcoin -is:retweet", "every": "3h", "min_likes": 20}],
    "report": {"signal": {"kind": "lean", "labels": ["bullish", "bearish", "neutral"], "require_sources": True, "confidence": True,
                          "disclaimer": "opinion, not advice"}, "lint": {"allow": ["buy"]}},
    "calls": [{"name": "confirmations", "when": "every", "do": "update the 4-row confirmation table in baseline.md; never place orders"}]}

def run(check, Env, TK):
    tk = _mod(TK); e = Env(); R = e.run; T = os.path.join(e.dir, "trackers")
    calls = os.path.join(e.dir, "calls.jsonl"); CX = {"FAKE_CALL_LOG": calls}
    def cli_calls(): return [json.loads(l) for l in open(calls)] if os.path.exists(calls) else []
    try:
        # ---------------- migration: a v0.3.2 story file reads fine everywhere
        os.makedirs(os.path.join(T, "old", "reports"))
        json.dump({"slug": "old", "title": "Old story", "status": "active", "created": "2026-12-01T08:00-05:00", "intake": {"text": "t", "url": None},
                   "mode": "scheduled", "schedule": {"every_days": 7, "hour": 8, "weekday": 0},
                   "monitor": {"id": "monitor_old", "query": "q", "frequency": "1w", "processor": "lite"}, "bar": {"material": [], "noise": []},
                   "x": {"keep": [], "watch": [], "keywords": [], "min_likes": 50}, "affects_you": "a", "caps": {}, "host": "child",
                   "owner": {"agent_id": "ag_old", "agent_name": "Old story Watch"}, "routines": {"digest": {"id": "r_d", "state": "active", "at": "2026-12-01T08:00-05:00"}}},
                  open(os.path.join(T, "old", "tracker.json"), "w"))
        json.dump({"seen": ["mevt_x"], "cursor": {}, "budget": {}, "stale": None, "warnings_surfaced": [], "last_report_at": "2026-12-07T08:00-05:00"},
                  open(os.path.join(T, "old", "state.json"), "w"))
        ok = True
        for args in (("list",), ("status", "old"), ("brief", "old"), ("ext", "old", "show"), ("hours", "old", "show"), ("digest", "old"), ("due",), ("source", "list", "old")):
            code, d, out, err = R(*args)
            ok = ok and code == 0 and d is not None
            if not ok: check(f"v0.3.2 story reads fine: {args}", False, out + err); break
        check("migration: a v0.3.2 tracker.json reads fine in list/status/brief/ext/hours/digest/due/source", ok)
        code, d, *_ = R("gate", "old", "--agent", "Old story Watch"); check("migration: old gate line (no --kind) still runs", code == 0 and d["action"] == "run", d)
        code, d, *_ = R("status", "old"); check("migration: status shows mode, schedule cron and 'base only'", d["mode"] == "scheduled" and d["schedule"]["cron"] == "0 8 * * 1" and d["extensions"]["sources"] == [], d)
        code, d, *_ = R("list"); check("list shows mode, active hours and extension summary", d[0]["extensions"] == "base only" and d[0]["active_hours"] is None and d[0]["mode"] == "scheduled", d)

        # ---------------- mode both: two crons, alerts don't reset the digest, digest recap + no re-alert
        code, d, *_ = R("new", "world", "--title", "World", "--affects", "markets", "--mode", "both", "--hour", "7", "--host", "child")
        check("new --mode both", code == 0, d)
        R("set", "world", 'monitor.id="monitor_world"', 'monitor.frequency="1h"', 'owner={"agent_id":"ag_w","agent_name":"World Watch"}')
        code, d, *_ = R("brief", "world")
        sch = d["schedule"]
        check("brief (both): digest cron + sweep crons, both routines in the brief", sch["digest_cron"] == "0 7 * * *" and sch["sweep_cron"]["push_off"] == "0 9,12,21 * * *" and sch["sweep_cron"]["push_on"] == "0 9 * * *"
              and "tracker-digest" in d["brief"] and "tracker-sweep" in d["brief"] and "alerts as news lands, plus a daily digest" in d["brief"] and "{{" not in d["brief"] + d["description"], d)
        code, d, *_ = R("events", "world"); R("mark", "world", "baseline", "all")
        stf = os.path.join(T, "world", "state.json"); s = json.load(open(stf)); s["seen"] = ["mevt_aaaa0001"]; s["cursor"]["boundary"] = ["mevt_aaaa0001"]; json.dump(s, open(stf, "w"))
        code, d, *_ = R("events", "world"); ids = [x["event_id"] for x in d["new_events"]]
        R("opened", "world", "https://example.com/c")
        alert = _w(os.path.join(e.dir, "w-alert.md"), "world · alert\ntldr: c.\n\nwhat changed\n- change c ([src, dec 8](https://example.com/c))\n\nwhy it matters to you: markets.\n")
        code, d, *_ = R("lint", "world", alert); check("both: the alert lints", code == 0, d)
        R("report", "world", alert); R("mark", "world", "alert", "aaaa0003"); R("mark", "world", "hold", "aaaa0002")
        code, d, *_ = R("digest", "world")
        check("digest recap lists what alerts already sent and what was held", [x["id"] for x in d["already_alerted"]] == ["mevt_aaaa0003"]
              and [x["id"] for x in d["held_for_digest"]] == ["mevt_aaaa0002"] and "https://example.com/c" in d["alerted_links"], d)
        s = json.load(open(stf)); s["opened"] = {}; json.dump(s, open(stf, "w"))   # a new run: nothing opened yet
        bad = _w(os.path.join(e.dir, "w-dig-bad.md"), "world · digest dec 8\ntldr: c.\n\nwhat changed\n- change c ([src](https://example.com/c))\n\nwhy it matters to you: markets.\n")
        code, d, *_ = R("lint", "world", bad); check("digest lint: an alerted link under 'what changed' is a re-alert", code == 3 and any("re-alert" in x for x in d["problems"]), d)
        good = _w(os.path.join(e.dir, "w-dig.md"), "world · digest dec 8\ntldr: one alert went out.\n\nalready sent\n- change c, sent 9:10 am et ([src](https://example.com/c))\n\nwhy it matters to you: markets.\n")
        code, d, *_ = R("lint", "world", good); check("digest lint: the same link under 'already sent' passes, no re-open needed", code == 0 and d["kind"] == "digest", d)
        s = json.load(open(stf)); check("both: an alert report stamps last_report_at, not last_digest_at", s.get("last_report_at") and not s.get("last_digest_at"), s)
        R("report", "world", good); s = json.load(open(stf)); check("both: a digest report stamps last_digest_at", bool(s.get("last_digest_at")))

        # ---------------- pure functions: windows, overnight, next flip, due carry-over, sweep crons
        NY = tk.zone("America/New_York")
        def at(d_, h, m=0): return dt.datetime(2026, 12, d_, h, m, tzinfo=NY)
        ah = {"start": "07:00", "end": "23:00", "tz": "America/New_York"}
        check("window: 07:00 in, 06:59 out, 23:00 out", tk.in_window(ah, at(8, 7)) and not tk.in_window(ah, at(8, 6, 59)) and not tk.in_window(ah, at(8, 23)))
        on = {"start": "22:00", "end": "06:00", "tz": "America/New_York", "days": ["mon"]}   # Dec 7 2026 is a Monday
        check("overnight window: Monday 23:00 and Tuesday 05:00 in, Tuesday 23:00 out", tk.in_window(on, at(7, 23)) and tk.in_window(on, at(8, 5)) and not tk.in_window(on, at(8, 23)))
        check("next_flip: opens 07:00 next morning", tk.next_flip(ah, at(8, 23, 30)) == at(9, 7))
        check("parse_days: mon-fri, weekdays, fri-mon wraps", tk.parse_days("mon-fri") == tk.DAY_KEYS[:5] and tk.parse_days("weekdays") == tk.DAY_KEYS[:5] and tk.parse_days("fri-mon") == ["mon", "fri", "sat", "sun"])
        c6 = {"mode": "both", "schedule": {"every_days": 1, "hour": 6}, "active_hours": {**ah, "quiet_alerts": "hold"}}
        check("due (hold): a 6:00 digest waits for the 7:00 window", not tk.is_due(c6, {}, at(8, 6, 30)) and tk.is_due(c6, {}, at(8, 7, 5)))
        c23 = {"mode": "both", "schedule": {"every_days": 1, "hour": 23}, "active_hours": {**ah, "quiet_alerts": "hold"}}
        check("due (hold): a 23:00 slot (quiet) is due at 07:00 next day, once", tk.is_due(c23, {}, at(9, 7, 5)) and not tk.is_due(c23, {"last_digest_at": at(9, 7, 5).isoformat()}, at(9, 9))
              and tk.is_due(c23, {"last_digest_at": at(9, 7, 5).isoformat()}, at(10, 7, 5)))
        c8 = {"mode": "both", "schedule": {"every_days": 1, "hour": 8}}
        check("due (both): an alert report doesn't count as the digest", tk.is_due(c8, {"last_report_at": at(8, 7).isoformat()}, at(8, 9)) and not tk.is_due(c8, {"last_digest_at": at(8, 8).isoformat()}, at(8, 9)))
        sc = tk.sweep_crons({"active_hours": {**ah, "quiet_alerts": "hold", "night_frequency": "12h", "days": ["mon", "tue", "wed", "thu", "fri"]}})
        check("sweep cron (hold + night cadence): opens at 7, midday, a 23:00 close run, weekdays", sc["push_off"] == "0 7,15,23 * * 1,2,3,4,5" and sc["push_on"] == "0 7,23 * * 1,2,3,4,5", sc)

        # ---------------- active hours through the CLI: gate, stale, night cadence, hook freq_h
        NOWNY = dt.datetime.now(NY); qs = (NOWNY + dt.timedelta(hours=2)).strftime("%H:00"); qe = (NOWNY + dt.timedelta(hours=4)).strftime("%H:00")
        ins = (NOWNY - dt.timedelta(hours=1)).strftime("%H:00"); ine = (NOWNY + dt.timedelta(hours=2)).strftime("%H:00")
        R("new", "hrs", "--title", "Hours", "--affects", "a", "--mode", "event", "--host", "child")
        R("set", "hrs", 'monitor.id="monitor_hrs"', 'monitor.frequency="1h"', 'owner={"agent_id":"ag_h","agent_name":"Hours Watch"}')
        code, d, *_ = R("hours", "hrs", "set", "--window", "25:00-07:00"); check("hours set rejects a bad window", code != 0)
        code, d, *_ = R("hours", "hrs", "set", "--window", f"{qs}-{qe}", "--tz", "America/New_York")
        check("hours set (quiet now): billing note says Parallel can't pause by the hour", code == 0 and d["quiet"] and d["hold"] and "can't pause" in d["monitor_billing"], d)
        code, d, *_ = R("gate", "hrs", "--agent", "Hours Watch", "--kind", "sweep"); check("gate: sweep skips (3) in quiet hours when alerts are held", code == 3 and "quiet hours" in d["reason"], d)
        code, d, *_ = R("gate", "hrs", "--agent", "Hours Watch", "--kind", "push"); check("gate: push skips (3) in quiet hours when held", code == 3, d)
        code, d, *_ = R("gate", "hrs", "--agent", "Hours Watch", "--kind", "digest"); check("gate: a digest still runs in quiet hours (due decides)", code == 0, d)
        code, d, *_ = R("gate", "hrs", "--agent", "Hours Watch", "--kind", "bogus"); check("gate: a bad --kind is a quiet skip, never a delete", code == 3, d)
        code, d, *_ = R("events", "hrs"); check("events: a stale monitor in quiet hours raises no stale flag", code == 0 and d["stale"] is False and d.get("quiet_stale_suppressed"), d)
        code, d, *_ = R("stale", "hrs", "open", "x"); check("stale open in quiet hours: no notice, no episode", d["notify"] is False and d.get("deferred") and d["episode"] is None, d)
        R("hours", "hrs", "set", "--quiet", "send")
        code, d, *_ = R("gate", "hrs", "--agent", "Hours Watch", "--kind", "sweep"); check("gate: quiet_alerts send runs the sweep in quiet hours", code == 0 and d["active_hours"]["quiet"], d)
        R("hours", "hrs", "set", "--quiet", "hold", "--night-frequency", "12h")
        code, d, *_ = R("gate", "hrs", "--agent", "Hours Watch", "--kind", "sweep", extra=CX)
        upd = [x for x in cli_calls() if x[:2] == ["monitor", "update"]]
        check("gate (sweep, quiet, night cadence): switches the monitor to 12h once, still skips", code == 3 and upd and upd[-1][upd[-1].index("--frequency") + 1] == "12h" and d["night_cadence"]["changed"], d)
        n0 = len(upd); R("gate", "hrs", "--agent", "Hours Watch", "--kind", "sweep", extra=CX)
        check("gate: night cadence already set: no second update", len([x for x in cli_calls() if x[:2] == ["monitor", "update"]]) == n0)
        code, d, *_ = R("hours", "hrs", "show"); check("hours show: stale threshold uses the night cadence", d["stale_after_h"] == 31.0 and "runs a day" in d["monitor_billing"], d)
        fpy = os.path.join(e.dir, "fake-py2"); shutil.copy(os.path.join(e.dir, "fake-py"), fpy) if os.path.exists(os.path.join(e.dir, "fake-py")) else None
        R("hours", "hrs", "set", "--window", f"{ins}-{ine}")
        code, d, *_ = R("gate", "hrs", "--agent", "Hours Watch", "--kind", "sweep", extra=CX)
        upd = [x for x in cli_calls() if x[:2] == ["monitor", "update"]]
        check("gate (sweep, window open): back to the day cadence, runs", code == 0 and upd[-1][upd[-1].index("--frequency") + 1] == "1h", d)
        R("hours", "hrs", "set", "--night-frequency", "none")
        code, d, *_ = R("events", "hrs"); check("events: in the window, a stale monitor is flagged", d["stale"] is True, d)
        R("hours", "hrs", "off"); code, d, *_ = R("hours", "hrs", "show"); check("hours off", d["set"] is False)

        # ---------------- extensions: validation, hard floor, rendering
        R("new", "cry", "--title", "Crypto", "--affects", "btc exposure", "--mode", "event", "--host", "child")
        R("set", "cry", 'monitor.id="monitor_cry"', 'owner={"agent_id":"ag_c","agent_name":"Crypto Watch"}')
        code, d, *_ = R("ext", "cry", "show"); check("ext show: base only, valid, hard floor listed", code == 0 and d["valid"] and d["extensions"] == {} and len(d["hard_floor"]) == 3, d)
        code, d, *_ = R("ext", "cry", "set", 'report.max_words="lots"'); check("ext set: schema error is clear and nothing is saved", code == 3 and "report.max_words: must be integer" in " ".join(d["errors"]) and "extensions" not in json.load(open(os.path.join(T, "cry", "tracker.json"))), d)
        code, d, *_ = R("ext", "cry", "add", "sources", '{"name":"s1","type":"ftp","url":"x"}'); check("ext add: unknown source type rejected", code == 3 and any("sources[0].type" in x for x in d["errors"]), d)
        code, d, *_ = R("ext", "cry", "add", "sources", '{"name":"s1","type":"rss"}'); check("ext add: missing required field named", code == 3 and any("sources[0]: rss needs url or urls" in x for x in d["errors"]), d)
        code, d, *_ = R("ext", "cry", "add", "calls", '{"name":"dip","do":"buy BTC when it dips 10%"}'); check("hard floor: a call that trades is rejected", code == 3 and any("hard floor (trading)" in x for x in d["errors"]), d)
        code, d, *_ = R("ext", "cry", "add", "calls", '{"name":"x","do":"reply to @lopp on X with the lean"}'); check("hard floor: a call that writes to X is rejected", code == 3 and any("X is read-only" in x for x in d["errors"]), d)
        code, d, *_ = R("ext", "cry", "add", "calls", '{"name":"mm","do":"then transfer funds to cold storage"}'); check("hard floor: a call that moves money is rejected", code == 3 and any("moving money" in x for x in d["errors"]), d)
        code, d, *_ = R("ext", "cry", "set", "report.allow_unsourced=true"); check("hard floor: a key that drops sourcing is rejected", code == 3 and any("hard floor" in x for x in d["errors"]), d)
        code, d, *_ = R("ext", "cry", "add", "allow", '"buy now"'); check("hard floor: lint.allow can't allow 'buy now'", code == 3 and any("hard-floor phrase" in x for x in d["errors"]), d)
        extf = _w(os.path.join(e.dir, "crypto-ext.json"), json.dumps(CRYPTO_EXT))
        code, d, *_ = R("ext", "cry", "set", "--file", extf); check("ext set --file: the Crypto block validates and saves", code == 0 and d["ok"], d)
        code, d, *_ = R("ext", "cry", "show")
        ins_ = d["instructions"]
        check("ext show renders skills, plugin check, the source, the lean rule and the hard floor", all(x in ins_ for x in ("coinbase-price", "49086599", "x-poll", "Lean (opinion, not advice)", "Hard floor", "source record cry x-poll")), ins_)
        code, d, *_ = R("brief", "cry"); check("brief carries the extensions and the custom profile line", "ext cry show" in d["brief"] and "x-poll" in d["brief"] and "labeled lean signal" in d["description"] and "{{" not in d["brief"] + d["description"], d["description"])
        code, d, *_ = R("gate", "cry", "--agent", "Crypto Watch", "--kind", "sweep"); check("gate reminds the bot to read its extensions", code == 0 and "ext cry show" in d.get("extensions", ""), d)
        code, d, *_ = R("status", "cry"); check("status shows calls and the extension summary", d["calls"] and d["calls"][0].startswith("confirmations") and d["extensions"]["report"] == ["signal: lean"], d)
        code, d, *_ = R("ext", "cry", "rm", "calls", "confirmations"); check("ext rm", code == 0 and "calls" not in d["extensions"], d)
        code, d, *_ = R("ext", "cry", "add", "calls", '{"name":"confirmations","when":"every","do":"update the confirmation table; never place orders"}'); check("negated trading words ('never place orders') are fine", code == 0, d)
        code, d, *_ = R("ext", "cry", "schema"); check("ext schema prints a JSON schema", d.get("type") == "object" and "sources" in d["properties"])

        # ---------------- lint: the lean opt-in and the hard floor
        R("opened", "cry", "https://example.com/flows")
        def lint(slug, body, *x):
            f = _w(os.path.join(e.dir, "draft.md"), body); return R("lint", slug, f, *x)
        base = "crypto · alert\ntldr: etf outflows hit $1b.\n\nwhat changed\n- etf outflows hit $1b ([farside, dec 8](https://example.com/flows))\n\n"
        code, d, *_ = lint("cry", base + "lean (opinion, not advice): bearish, medium (~55%), per [farside](https://example.com/flows)\n\nwhy it matters to you: btc exposure.\n")
        check("lint: a story with the lean opt-in passes with a labeled, sourced lean line", code == 0, d)
        code, d, *_ = lint("cry", base + "lean: bearish, medium (~55%), per [farside](https://example.com/flows)\n\nwhy it matters to you: btc exposure.\n")
        check("lint: a lean without 'not advice' fails", code == 3 and any("opinion, not advice" in x for x in d["problems"]), d)
        code, d, *_ = lint("cry", base + "lean (opinion, not advice): bearish or bullish, medium\n\nwhy it matters to you: btc exposure.\n")
        check("lint: a lean must name exactly one label and cite a source", code == 3 and any("exactly one" in x for x in d["problems"]) and any("needs a source" in x for x in d["problems"]), d)
        code, d, *_ = lint("cry", base + "lean (opinion, not advice): bearish, high, per [farside](https://example.com/flows). you should sell now.\n\nwhy it matters to you: btc exposure.\n")
        check("lint: hard floor holds inside the lean line ('you should sell')", code == 3 and any("hard floor" in x for x in d["problems"]), d)
        code, d, *_ = lint("cry", base + "why it matters to you: btc exposure. i posted the lean on x for you.\n")
        check("lint: hard floor: no X writes in a report", code == 3 and any("X is read-only" in x for x in d["problems"]), d)
        code, d, *_ = lint("cry", base + "why it matters to you: we bought more btc.\n")
        check("lint: hard floor: no trades claimed", code == 3 and any("never trades" in x for x in d["problems"]), d)
        code, d, *_ = lint("cry", base.replace("etf outflows hit $1b ([", "strategy's btc buy ([") + "why it matters to you: btc exposure.\n")
        check("lint: lint.allow lets a news 'buy' through for this story", code == 0, d)
        R("opened", "hrs", "https://example.com/flows")
        R("ext", "hrs", "set", 'report.lint={"packs":["trading"]}')
        code, d, *_ = lint("hrs", base.replace("crypto", "hours") + "lean (opinion, not advice): bearish, per [farside](https://example.com/flows)\n\nwhy it matters to you: a.\n")
        check("lint: a story with trading pack fails on bearish (buy/sell words)", code == 3 and any("trading word 'bearish'" in x for x in d["problems"]), d)
        code, d, *_ = lint("hrs", base.replace("crypto", "hours") + "why it matters to you: time to sell.\n")
        check("lint: a story fails on hard-floor 'time to sell'", code == 3 and any("sell" in x or "trading" in x for x in d["problems"]), d)
        code, d, *_ = lint("hrs", base.replace("crypto", "hours") + "why it matters to you: the sell-off and buyback hit $1b.\n")
        check("lint: 'sell-off' and 'buyback' aren't trading words", code == 0, d)
        R("ext", "hrs", "set", 'report.sections=[{"name":"by theater","required":true}]', "report.max_words=60", 'report.lint={"ban":["escalation"]}')
        code, d, *_ = lint("hrs", base.replace("crypto", "hours") + "why it matters to you: a.\n")
        check("lint: a required custom section is enforced", code == 3 and any("'by theater'" in x for x in d["problems"]), d)
        code, d, *_ = lint("hrs", "hours · alert\ntldr: x.\n\nby theater\n**middle east**\n- a ceasefire draft went to mediators\n\nwhy it matters to you: a. escalation risk.\n")
        check("lint: bullets under a custom fact section need links; extra banned words apply", code == 3 and any("fact without a link" in x for x in d["problems"]) and any("escalation" in x for x in d["problems"]), d)
        code, d, *_ = lint("hrs", "hours · alert\ntldr: x.\n\nby theater\n- a ceasefire draft went to mediators ([src](https://example.com/flows))\n\nwhy it matters to you: a. " + "word " * 60)
        check("lint: report.max_words overrides the alert limit", code == 3 and any("limit 60" in x for x in d["problems"]), d)

        # ---------------- sources
        os.environ["TRACKER_ALLOW_FILE_URLS"] = "1"
        page = _w(os.path.join(e.dir, "page.html"), "<html><body><p>Free plan: 100,000 requests per day.</p></body></html>")
        feed = _w(os.path.join(e.dir, "feed.xml"), '<?xml version="1.0"?><rss><channel><item><guid>g1</guid><title>PQC draft 1</title><link>https://ex.com/1</link></item></channel></rss>')
        cmdf = _w(os.path.join(e.dir, "cmd.py"), "import json\nprint(json.dumps([{'id': 'c1', 'title': 'cmd item', 'url': 'https://ex.com/c1'}]))\n")
        R("new", "src", "--title", "Src", "--affects", "a", "--mode", "event"); R("set", "src", 'monitor.id="monitor_src"')
        ext = {"sources": [{"name": "limits", "type": "url", "url": "file://" + page, "every": "1h"}, {"name": "pqc-feed", "type": "rss", "url": "file://" + feed},
                           {"name": "cmd", "type": "command", "command": f"python3 {cmdf}"}, {"name": "x-poll", "type": "x_search", "query": "pqc -is:retweet"},
                           {"name": "web-chk", "type": "bot_fetch", "how": "check vendor status page"}]}
        code, d, *_ = R("ext", "src", "set", "--file", _w(os.path.join(e.dir, "src-ext.json"), json.dumps(ext))); check("sources ext validates", code == 0, d)
        code, d, *_ = R("source", "run", "src")
        check("source run: first run baselines every kit source, lists bot sources due", code == 0 and d["new_events"] == [] and set(d["baselined"]) == {"limits", "pqc-feed", "cmd"}
              and {x["name"] for x in d["bot_sources_due"]} == {"x-poll", "web-chk"}, d)
        _w(page, "<html><body><p>Free plan: 100,000 requests per day.</p><p>Paid plan now includes 20 million requests per month.</p></body></html>")
        _w(feed, '<?xml version="1.0"?><rss><channel><item><guid>g2</guid><title>PQC draft 2</title><link>https://ex.com/2</link></item><item><guid>g1</guid><title>PQC draft 1</title><link>https://ex.com/1</link></item></channel></rss>')
        code, d, *_ = R("source", "run", "src")
        check("source run: url cadence respected (ran under 1h ago); the feed (no cadence) runs", any(x["name"] == "limits" for x in d["skipped"]) and [x["source"] for x in d["new_events"]] == ["pqc-feed"], d)
        evs = {x["source"]: x for x in d["new_events"]}
        code, d, *_ = R("source", "run", "src", "--force"); evs.update({x["source"]: x for x in d["new_events"]})
        check("source run --force: page diff and new feed item become events with a source field", set(evs) == {"limits", "pqc-feed"} and "20 million" in evs["limits"]["content"]
              and evs["pqc-feed"]["citations"][0]["url"] == "https://ex.com/2" and evs["pqc-feed"]["event_id"].startswith("src:pqc-feed:"), d)
        code, d, *_ = R("events", "src")
        check("monitor events keep pending source events", d["source_events_pending"] == 2, d)
        code, d, *_ = R("mark", "src", "noise", evs["limits"]["event_id"][-8:]); check("mark a source event by suffix", code == 0 and d.get("sources_seen") == 1, d)
        code, d, *_ = R("source", "record", "src", "x-poll", '[{"id":"1871","url":"https://x.com/a/status/1871","text":"pqc news","author":"a"}]')
        code2, d2, *_ = R("source", "record", "src", "x-poll", '[{"id":"1871","url":"https://x.com/a/status/1871","text":"pqc news","author":"a"},{"id":"1872","text":"more"}]')
        check("source record (x_search): first record baselines, dedup on the next", code == 0 and d["baselined"] == 1 and len(d2["new_events"]) == 1 and d2["new_events"][0]["content"] == "more", (d, d2))
        # generic json source (list mode + numeric threshold mode against local HTTP server)
        got = {"metric": {"stats": {"current": 100.0, "prev": 100.0}}}
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                got["hdr"] = self.headers.get("X-Client-Name"); got["path"] = self.path
                if self.path == "/releases.json":
                    body = json.dumps({"data": {"items": [
                        {"id": "rel-2", "name": "v2.0.0", "html_url": "https://example.org/rel/2", "published_at": "2026-12-08"},
                        {"id": "rel-1", "name": "v1.0.0", "html_url": "https://example.org/rel/1", "published_at": "2026-12-01"},
                    ]}}).encode()
                else:
                    body = json.dumps(got["metric"]).encode()
                self.send_response(200); self.send_header("content-type", "application/json"); self.end_headers(); self.wfile.write(body)
            def log_message(self, *a): pass
        srv = http.server.HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
        base_u = f"http://127.0.0.1:{srv.server_port}"
        R("ext", "src", "add", "sources", json.dumps({"name": "releases", "type": "json", "url": base_u + "/releases.json", "items_path": "data.items", "headers": {"X-Client-Name": "glimcastor"}, "first_run": "emit"}))
        R("ext", "src", "add", "sources", json.dumps({"name": "latency", "type": "json", "url": base_u + "/metric.json", "value_path": "stats.current", "ref_path": "stats.prev", "threshold_pct": 5, "label": "p95 ms", "link_url": "https://status.example.org/metrics"}))
        code, d, *_ = R("source", "run", "src", "--name", "releases", "--force")
        ne = d["new_events"]
        check("json list source: fetches items_path with custom header and emits links", code == 0 and len(ne) == 2 and got.get("hdr") == "glimcastor" and ne[0]["citations"][0]["url"] == "https://example.org/rel/2", d)
        code, d, *_ = R("source", "run", "src", "--name", "latency", "--force"); check("json threshold: first read baselines reference", code == 0 and d["new_events"] == [] and d["baselined"].get("latency") == 1, d)
        got["metric"] = {"stats": {"current": 103.0, "prev": 101.0}}
        code, d, *_ = R("source", "run", "src", "--name", "latency", "--force"); check("json threshold: 3% move is quiet", code == 0 and d["new_events"] == [], d)
        got["metric"] = {"stats": {"current": 94.5, "prev": 101.0}}
        code, d, *_ = R("source", "run", "src", "--name", "latency", "--force")
        pe = d["new_events"]; check("json threshold: -5.5% drop vs reference emits event", code == 0 and len(pe) == 1 and "-5.50%" in pe[0]["content"], d)
        R("mark", "src", "alert", pe[0]["event_id"][-8:])
        got["metric"] = {"stats": {"current": 96.0, "prev": 101.0}}
        code, d, *_ = R("source", "run", "src", "--name", "latency", "--force"); check("json threshold: after alert, 94.5 is new reference (96 is quiet)", code == 0 and d["new_events"] == [], d)
        code, d, *_ = R("source", "list", "src"); pr = {x["name"]: x for x in d["sources"]}
        check("source list shows state, runs kit|bot, ref_value", pr["latency"]["ref_value"] == 94.5 and pr["x-poll"]["runs"] == "bot" and pr["limits"]["runs"] == "kit", d)
        srv.shutdown()
        os.environ.pop("TRACKER_ALLOW_FILE_URLS", None)
        code, d, *_ = R("source", "run", "src", "--name", "limits", "--force"); check("file:// urls are refused outside tests", code != 0 and "only for tests" in json.dumps(d["errors"]), d)

        # ---------------- adopt: never a second monitor, cursor seeded, notes imported, shadow run, cutover
        notes = _w(os.path.join(e.dir, "state.md"), "# NVDA state\n- last alert price $134.26 (Citi PT cut, Dec 7)\n")
        open(calls, "w").close()
        code, d, *_ = R("adopt", "nvda", "--monitor", "monitor_nvda", "--agent-id", "ag_nvda", "--agent-name", "NVDA Watch", "--title", "NVDA", "--affects", "owner tracks semiconductor supply",
                        "--baseline-from", notes, "--old-routine", "nvda-push-alerts", "--old-routine", "nvda-price-moves", "--old-worker", "nvda-hook", "--ext", json.dumps({"skills": ["robinhood-price"]}), extra=CX)
        cl = cli_calls()
        check("adopt: makes the story, never calls monitor create, seeds every existing event", code == 0 and d["monitor_created"] is False and not any(x[:2] == ["monitor", "create"] for x in cl)
              and d["seeded_events"] == 3, d)
        tj = json.load(open(os.path.join(T, "nvda", "tracker.json")))
        check("adopt: host child, the existing bot owns it, frequency/query from Parallel", tj["host"] == "child" and tj["owner"]["agent_name"] == "NVDA Watch" and tj["monitor"]["frequency"] == "1h" and tj["monitor"]["query"] == "the old bot's query", tj)
        check("adopt: old notes imported into baseline.md", "last alert price $134.26" in open(os.path.join(T, "nvda", "baseline.md")).read())
        check("adopt brief: shadow run, keep the old Worker, no hook yet, no placeholders", all(x in d["adopt_brief"] for x in ("shadow", "nvda-hook", "nvda-push-alerts", "Don't run `tracker.py hook`", "cutover nvda --yes", "robinhood-price")) and "{{" not in d["adopt_brief"], d["adopt_brief"])
        code, d, *_ = R("events", "nvda"); check("adopt: old events don't come back as news", code == 0 and d["new_events"] == [] and d["first_run"] is False, d)
        code, d, *_ = R("adopt", "nvda2", "--monitor", "monitor_nvda", "--agent-id", "x", "--agent-name", "X", "--title", "t", "--affects", "a", extra=CX)
        check("adopt: a monitor a live story uses is refused (no sharing, no second monitor)", code != 0 and "never" in d["error"] and not os.path.exists(os.path.join(T, "nvda2")), d)
        code, d, *_ = R("adopt", "gone", "--monitor", "monitor_gone", "--agent-id", "x", "--agent-name", "X", "--title", "t", "--affects", "a", extra={**CX, "FAKE_MON_STATUS": "cancelled"})
        check("adopt: a cancelled monitor is refused", code != 0 and not os.path.exists(os.path.join(T, "gone")), d)
        check("adopt never called monitor create in any case", not any(x[:2] == ["monitor", "create"] for x in cli_calls()))
        code, d, *_ = R("adopt", "pqc", "--monitor", "monitor_pqc", "--agent-id", "d4e0", "--agent-name", "PQC Watch", "--title", "PQC", "--affects", "a", "--baseline", "none", "--dry-run")
        check("adopt --dry-run writes nothing", code == 0 and d["dry_run"] and not os.path.exists(os.path.join(T, "pqc")), d)
        code, d, *_ = R("gate", "nvda", "--agent", "NVDA Watch", "--kind", "sweep"); check("gate (adopted): runs in shadow", code == 0 and d.get("shadow") is True and "send the owner nothing" in d["shadow_note"], d)
        dr = _w(os.path.join(e.dir, "nv.md"), "nvda · alert\ntldr: x.\n\nwhy it matters to you: a.\n")
        code, d, *_ = R("report", "nvda", dr, "--shadow"); s = json.load(open(os.path.join(T, "nvda", "state.json")))
        check("report --shadow archives under reports/shadow and stamps nothing", code == 0 and "/shadow/" in d["path"] and not s.get("last_report_at"), d)
        code, d, *_ = R("cutover", "nvda"); check("cutover without --yes is a dry run naming the old routines and Worker", d.get("dry_run") and "nvda-price-moves" in json.dumps(d) and "nvda-hook" in json.dumps(d), d)
        tjp = os.path.join(T, "nvda", "tracker.json"); tj = json.load(open(tjp)); tj["adopted"]["shadow_until"] = "2026-11-01"; json.dump(tj, open(tjp, "w"))
        code, d, *_ = R("orphans", extra={"FAKE_MONITORS": json.dumps([{"monitor_id": "monitor_nvda"}])})
        check("orphans: shadow_overdue when the parallel run ended long ago", [x["tracker"] for x in d["shadow_overdue"]] == ["nvda"] and d["attention"], d["shadow_overdue"])
        code, d, *_ = R("cutover", "nvda", "--yes"); code2, d2, *_ = R("gate", "nvda", "--agent", "NVDA Watch")
        check("cutover --yes ends the shadow run", code == 0 and d["cutover_at"] and not d2.get("shadow"), (d, d2))
        mst = os.path.join(e.dir, "mon-v040.json")
        code, d, *_ = R("winddown", "--slug", "nvda", "--yes", extra={"FAKE_MON_STATE": mst})
        check("winddown (adopted): verified_zero and names the old Worker for the owner", code == 0 and d["verified_zero"] and "nvda-hook" in json.dumps(d["manual"]) and d["stories"][0]["extensions"].startswith("1 skills"), d)
        # source errors surface in orphans
        sp = os.path.join(T, "src", "state.json"); s = json.load(open(sp)); s["sources"]["pqc-feed"]["errors"] = 4; s["sources"]["pqc-feed"]["last_error"] = "URLError"; json.dump(s, open(sp, "w"))
        code, d, *_ = R("orphans", extra={"FAKE_MONITORS": "[]"}); check("orphans: a failing source is listed with a fix", any(x["source"] == "pqc-feed" for x in d["source_errors"]), d["source_errors"])
    finally:
        os.environ.pop("TRACKER_ALLOW_FILE_URLS", None); e.close()
