"""v0.5.5 offline tests: the default sweep schedule. With Tail Slap one backstop sweep a day (09:00); without it three
(09:00, 12:00, 21:00); with active hours the window's start (push) or start, midday and last hour (no push). Through tests/test_kit.py."""
import json, os

def run(check, Env, TK):
    import importlib.util
    spec = importlib.util.spec_from_file_location("tk055", TK); tk = importlib.util.module_from_spec(spec); spec.loader.exec_module(tk)
    sc = tk.sweep_crons({})
    check("sweep cron default: one 9am backstop with Tail Slap, 9am/noon/9pm without", sc["push_on"] == "0 9 * * *" and sc["push_off"] == "0 9,12,21 * * *", sc)
    def w(**k): return tk.sweep_crons({"active_hours": {"start": "07:00", "end": "23:00", "tz": "America/New_York", **k}})
    s = w()
    check("sweep cron (hold window 07-23): push starts at the opening; no push = start, midday, last in-window hour",
          s["push_on"] == "0 7 * * *" and s["push_off"] == "0 7,15,22 * * *", s)
    s = w(quiet_alerts="send")
    check("sweep cron (send window 07-23): no push = start, midday, end", s["push_on"] == "0 7 * * *" and s["push_off"] == "0 7,15,23 * * *", s)
    s = w(night_frequency="12h")
    check("sweep cron (hold + night cadence): the close run is the end sweep", s["push_on"] == "0 7,23 * * *" and s["push_off"] == "0 7,15,23 * * *", s)
    s = tk.sweep_crons({"active_hours": {"start": "22:00", "end": "06:00", "tz": "UTC", "quiet_alerts": "hold"}})
    check("sweep cron (overnight window 22-06): start, midpoint and last hour, deduped and sorted", s["push_on"] == "0 22 * * *" and s["push_off"] == "0 2,5,22 * * *", s)
    s = tk.sweep_crons({"active_hours": {"start": "09:00", "end": "10:00", "tz": "UTC", "quiet_alerts": "hold"}})
    check("sweep cron (one-hour window): the three runs dedupe to one", s["push_on"] == "0 9 * * *" and s["push_off"] == "0 9 * * *", s)
    s = tk.sweep_crons({"active_hours": {"start": "07:30", "end": "23:30", "tz": "UTC", "quiet_alerts": "hold"}})
    check("sweep cron (window opens on :30): runs keep the :30 minute", s["push_off"] == "30 7,15,22 * * *", s)
    e = Env(); R = e.run
    R("new", "sc55", "--title", "Sc55", "--affects", "a", "--mode", "event", "--host", "child")
    R("set", "sc55", 'monitor.id="monitor_sc55"', 'monitor.frequency="1h"', 'owner={"agent_id":"ag_s","agent_name":"Sc55 Watch"}')
    code, d, *_ = R("brief", "sc55")
    check("brief: sweep_cron and the brief text carry the new defaults", code == 0 and d["schedule"]["sweep_cron"]["push_on"] == "0 9 * * *"
          and "`0 9 * * *` with Tail Slap on (one backstop sweep), else `0 9,12,21 * * *` (three a day)" in d["brief"], d.get("schedule"))
