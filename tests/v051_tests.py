"""v0.5.1 offline tests: per-call limits (calls[].limits, budget call:<name> --event, budget_left in gate and status).
Route-id resolution, route polling and ping retries are in test_kit.relay_cli; the ping retry in relay/test/run.mjs. Run through tests/test_kit.py."""
import json

def run(check, Env, TK):
    e = Env(); R = e.run
    R("new", "v51", "--title", "V51", "--affects", "a", "--mode", "event"); R("set", "v51", 'monitor.id="monitor_v51"')
    call = {"name": "x-check", "when": "push", "do": "one shared from: search for the event, filter it with xfilter, cite only what survives", "limits": {"per_event": 3, "per_day": 4}}
    code, d, *_ = R("ext", "v51", "add", "calls", json.dumps(call)); check("ext add: a call with limits (per_event, per_day) validates", code == 0, d)
    bad = []
    for lim in ({"per_event": 0}, {"per_day": 501}, {}, {"per_hour": 2}, {"per_event": "3"}):
        c2, d2, *_ = R("ext", "v51", "add", "calls", json.dumps({**call, "name": "bad-call", "limits": lim})); bad.append(c2 == 3)
    check("ext add: limits must be positive integers within range, per_event/per_day only, not empty", all(bad), bad)
    code, d, out = R("ext", "v51", "show")[:3]
    check("ext show: names the limits and the budget command to run before each use", "max 3 per event and max 4 per day" in out and "budget v51 call:x-check --use 1 --event <event id>" in out, out)
    codes = [R("budget", "v51", "call:x-check", "--use", "1", "--event", "ev1")[0] for _ in range(4)]
    c, d, *_ = R("budget", "v51", "call:x-check", "--event", "ev1")
    check("budget call: per-event cap enforced (3 uses ok, the 4th exits 3), used/left/event_used printed", codes == [0, 0, 0, 3] and d["event_used"] == 3 and d["event_cap"] == 3 and d["used"] == 3 and d["left"] == 1, (codes, d))
    c1, d1, *_ = R("budget", "v51", "call:x-check", "--use", "1", "--event", "ev2"); c2, d2, *_ = R("budget", "v51", "call:x-check", "--use", "1", "--event", "ev3")
    check("budget call: a new event has its own count; the per-day cap (4) then stops everything", c1 == 0 and d1["used"] == 4 and d1["left"] == 0 and c2 == 3 and d2["used"] == 4, (d1, d2))
    r3 = R("budget", "v51", "call:nope", "--use", "1"); c3, out3 = r3[0], r3[2] + r3[3]
    check("budget call:<unknown> is a clear error", c3 != 0 and "no call named 'nope'" in out3, out3)
    cg, dg, *_ = R("gate", "v51")
    check("gate prints budget_left: x, tl, alert and each call with a per_day limit", cg == 0 and dg["budget_left"]["calls"] == {"x-check": 0} and dg["budget_left"]["x"] > 0 and dg["budget_left"]["alert"] >= 0, dg)
    cs, ds, *_ = R("status", "v51")
    check("status prints budget_left and the call's limits", cs == 0 and ds["budget_left"]["calls"] == {"x-check": 0} and any("limits" in x for x in ds["calls"]), ds)
    xs = [R("budget", "v51", "x", "--use", "1", "--event", "evx")[0] for _ in range(4)]
    check("budget x --event enforces x_reads_per_event (3), and without --event says to pass it", xs == [0, 0, 0, 3] and "pass --event" in R("budget", "v51", "x")[2], xs)
    R("ext", "v51", "add", "calls", json.dumps({"name": "plain", "do": "check the quote page once"}))
    cp, dp, *_ = R("budget", "v51", "call:plain", "--use", "5")
    check("a call without limits is never capped (cap null)", cp == 0 and dp["cap"] is None and "left" not in dp, dp)
    e.close()
