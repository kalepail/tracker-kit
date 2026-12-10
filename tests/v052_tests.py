"""v0.5.2 offline tests: stale uses the newer of the events feed's newest completion and the monitor's last_run_at.
Run through tests/test_kit.py."""
import datetime as dt, json, os

def iso(hours_ago):
    return (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")

def run(check, Env, TK):
    e = Env(); R = e.run
    R("new", "v52", "--title", "V52", "--affects", "a", "--mode", "event")
    R("set", "v52", 'monitor.id="monitor_v52"', 'monitor.frequency="1h"')   # stale after 2.5*1+1 = 3.5h
    log = os.path.join(e.dir, "calls.jsonl")
    fresh_run, old_done = iso(1), iso(96)
    code, d, *_ = R("events", "v52", extra={"FAKE_COMPLETION": old_done, "FAKE_LAST_RUN": fresh_run, "FAKE_CALL_LOG": log})
    gets = [l for l in open(log) if '"get"' in l]
    check("events: an old newest completion but a recent last_run_at is not stale (the newer one wins)",
          code == 0 and d["stale"] is False and d["last_completion_utc"] == fresh_run and len(gets) == 1, (d, gets))
    st = json.load(open(os.path.join(e.dir, "trackers", "v52", "state.json")))
    check("events: the newer time is kept as the cursor's last_completion", st["cursor"]["last_completion"] == fresh_run, st["cursor"])
    open(log, "w").close()
    code, d, *_ = R("events", "v52", extra={"FAKE_COMPLETION": iso(0.5), "FAKE_LAST_RUN": iso(48), "FAKE_CALL_LOG": log})
    check("events: a fresh completion needs no monitor get (one call saved) and is not stale",
          code == 0 and d["stale"] is False and not [l for l in open(log) if '"get"' in l], d)
    S = os.path.join(e.dir, "trackers", "v52", "state.json"); st = json.load(open(S)); st["cursor"].pop("last_completion", None); json.dump(st, open(S, "w"))
    code, d, *_ = R("events", "v52", extra={"FAKE_COMPLETION": iso(96), "FAKE_LAST_RUN": iso(90)})
    check("events: both old -> stale (the monitor really stopped)", code == 0 and d["stale"] is True, d)
    code, d, *_ = R("events", "v52", extra={"FAKE_COMPLETION": iso(96), "FAKE_MON_DOWN": "1"})
    check("events: monitor get failing keeps the feed's answer (stale, no crash, one JSON object)", code == 0 and d is not None and d["stale"] is True, d)
    # ---------------- ext caps (per-story daily caps over the base)
    code, d, *_ = R("ext", "v52", "set", "caps.alerts_per_day=6", "caps.tl_checks_per_day=4")
    code2, b, *_ = R("budget", "v52", "alert"); code3, b3, *_ = R("budget", "v52", "tl")
    check("ext caps: alerts_per_day and tl_checks_per_day override the base caps", code == 0 and b["cap"] == 6 and b3["cap"] == 4 and "tl" in b3["counter"], (d, b, b3))
    code, d, *_ = R("ext", "v52", "set", "caps.alerts_per_day=99")
    check("ext caps: out-of-range values are refused", code != 0, d)
    code, d, *_ = R("ext", "v52", "show"); check("ext show summarizes the caps", "caps: alerts_per_day 6" in json.dumps(d), d)
    R("ext", "v52", "set", 'calls=[{"name":"tlcheck","do":"check the X timeline","limits":{"per_day":4}}]')
    code, b, *_ = R("budget", "v52", "call:tlcheck"); check("budget call:<name> says it is a separate counter from base tl", code == 0 and b["cap"] == 4 and "separate" in b["counter"], b)

    # ---------------- lint: a labeled signal line plus explicit companion_section satisfies the why-check
    R("ext", "v52", "set", 'report.signal={"kind":"lean","labels":["bullish","bearish","neutral"],"companion_section":"what would flip it"}')
    dr = os.path.join(e.dir, "d.md")
    open(dr, "w").write("BTC breaks 100k on ETF flows\n\nLean: bullish. Spot ETF inflows hit a record ([source](https://example.com/a)).\n\n**What would flip it**\nOutflows for two days.\n")
    code, d, *_ = R("lint", "v52", dr, "--kind", "alert")
    check("lint: lean line + 'what would flip it' passes without a 'why it matters' line", d is not None and not [x for x in d["problems"] if "why it matters" in x], d)
    open(dr, "w").write("BTC breaks 100k on ETF flows\n\nLean: bullish. Spot ETF inflows hit a record ([source](https://example.com/a)).\n")
    code, d, *_ = R("lint", "v52", dr, "--kind", "alert")
    check("lint: lean line alone still needs a why (and the problem names the flip option)", [x for x in d["problems"] if "what would flip it" in x], d)

    # ---------------- pushlog: normalized line with source for source.new
    body = json.dumps({"source": "nvda-price", "type": "source.new", "kind": "count", "count": 2, "tracker": "nvda", "monitor_id": "monitor_n", "secret": "nope", "items": ["x"]})
    code, d, *_ = R("pushlog", "--body", body, "--webhook-id", "wh_1")
    row = json.loads(open(os.path.join(e.dir, "trackers", "_push_log.jsonl")).read().splitlines()[-1])
    check("pushlog: source.new logs source, kind, count, webhook_id and local time with offset; never other body fields",
          code == 0 and row["source"] == "nvda-price" and row["count"] == 2 and row["webhook_id"] == "wh_1" and "secret" not in row and "items" not in row
          and ("+" in row["at"][10:] or "-" in row["at"][10:]), row)
    code, d, *_ = R("pushlog", "--body", json.dumps({"source": "tracker-relay", "type": "monitor.trigger", "tracker": "nvda", "monitor_id": "m"}))
    check("pushlog: other types carry no source field", code == 0 and "source" not in d["logged"], d)
    code, d, *_ = R("pushlog", "--body", "not json"); check("pushlog: a non-JSON body is refused", code != 0, d)

    # ---------------- adopted story: old routines that can only be paused
    R("adopt", "o52", "--monitor", "monitor_o52", "--agent-id", "ag_o", "--agent-name", "O Watch", "--title", "O", "--affects", "a",
      "--old-routine", "o-push", "--old-routine", "o-digest", "--no-shadow", "--trigger", "8")
    code, d, *_ = R("cutover", "o52", "--yes")
    j = json.dumps(d)
    check("cutover: steps give the pause fallback and how to record it; output lists old routines left", "routine o52 old" in j and "--paused" in j and {x["name"] for x in d.get("old_routines_left") or []} >= {"o-push", "o-digest"}, d)
    code, d, *_ = R("routine", "o52", "old", "--id", "o-push", "--gone")
    code2, d2, *_ = R("routine", "o52", "old", "--id", "o-digest", "--paused")
    check("routine old: --paused leaves an owner_action naming the routine", code == 0 and code2 == 0 and "o-digest" in (d2.get("owner_action") or "") and [x["name"] for x in d2["left"]] == ["o-digest"], (d, d2))
    code, d, *_ = R("routine", "o52", "old", "--id", "o-digest"); check("routine old needs --gone or --paused", code != 0, d)
    code, d, *_ = R("orphans"); left = [x for x in d.get("old_routines_left") or [] if x.get("tracker") == "o52"]
    check("orphans: reports paused old routines with the owner's fix", left and "o-digest" in json.dumps(left) and "o-push" not in json.dumps(left), d.get("old_routines_left"))
    R("routine", "o52", "old", "--id", "o-digest", "--gone")
    code, d, *_ = R("orphans"); check("orphans: nothing left once every old routine is gone", not [x for x in d.get("old_routines_left") or [] if x.get("tracker") == "o52"], d)

    # ---------------- relay show: live state is best effort
    code, d, *_ = R("relay", "o52", "show"); check("relay show: live state is skipped (not an error) without a relay URL or admin key", code == 0 and "skipped" in (d.get("live") or {}), d)

    # ---------------- relay.py read_backup accepts the kit and Cloudflare API formats
    import importlib.util
    spec = importlib.util.spec_from_file_location("relay_cli", os.path.join(os.path.dirname(TK), "relay", "relay.py")); rl = importlib.util.module_from_spec(spec); spec.loader.exec_module(rl)
    kf = os.path.join(e.dir, "k.json"); json.dump({"worker": "w", "crons": ["0 * * * *"]}, open(kf, "w"))
    cf = os.path.join(e.dir, "c.json"); json.dump({"result": {"schedules": [{"cron": "*/10 * * * *", "created_on": "x"}]}, "success": True}, open(cf, "w"))
    check("old-worker backups: kit format and Cloudflare API format both read", rl.read_backup(kf) == ["0 * * * *"] and rl.read_backup(cf) == ["*/10 * * * *"], (rl.read_backup(kf), rl.read_backup(cf)))
    e.close()
