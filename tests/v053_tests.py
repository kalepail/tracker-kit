"""v0.5.3 offline tests: the first digest waits for the first slot after a story starts; lint flags repeats
(this story's or another story's recent alert links). Run through tests/test_kit.py."""
import datetime as dt, importlib.util, json, os

def run(check, Env, TK):
    spec = importlib.util.spec_from_file_location("tk53", TK); tk = importlib.util.module_from_spec(spec); spec.loader.exec_module(tk)
    NY = tk.zone("America/New_York")
    def at(d_, h, m=0): return dt.datetime(2026, 12, d_, h, m, tzinfo=NY)
    # ---------------- due: no digest yet
    c = {"mode": "both", "schedule": {"every_days": 1, "hour": 7}, "created": at(8, 16, 16).isoformat()}
    check("due: a story created at 4:16 PM with a 7 AM digest is not due at 8:52 PM that day", not tk.is_due(c, {}, at(8, 20, 52)))
    check("due: ...and is due at 7:00 next morning", tk.is_due(c, {}, at(9, 7, 0)))
    ad = {**c, "created": at(1, 9).isoformat(), "adopted": {"at": at(8, 16, 16).isoformat(), "cutover_at": at(8, 16, 16).isoformat()}}
    check("due: an adopted story anchors on its cutover, not an older creation", not tk.is_due(ad, {}, at(8, 20, 52)) and tk.is_due(ad, {}, at(9, 7, 5)))
    early = {**c, "created": at(8, 6).isoformat()}
    check("due: created before the day's slot -> due at the slot", tk.is_due(early, {}, at(8, 7, 1)))
    check("due: a recorded digest still rules (unchanged)", not tk.is_due(c, {"last_digest_at": at(9, 7).isoformat()}, at(9, 21)))
    check("due: no created field keeps the old behavior", tk.is_due({"mode": "both", "schedule": {"every_days": 1, "hour": 7}}, {}, at(8, 20)))
    ah = {"start": "07:00", "end": "23:00", "tz": "America/New_York", "quiet_alerts": "hold"}
    c23 = {"mode": "both", "schedule": {"every_days": 1, "hour": 23}, "active_hours": ah, "created": at(8, 23, 30).isoformat()}
    check("due (hold): a story created after a quiet 23:00 slot waits for the next one", not tk.is_due(c23, {}, at(9, 7, 5)))
    check("due (hold): created before the quiet slot -> due when the window opens", tk.is_due({**c23, "created": at(8, 22).isoformat()}, {}, at(9, 7, 5)))
    check("norm_link: drops utm params, fragment and trailing slash",
          tk.norm_link("https://a.com/x/?utm_source=t&id=2#frag") == "https://a.com/x/?id=2" and tk.norm_link("https://a.com/x/") == "https://a.com/x")

    # ---------------- lint repeats through the CLI
    e = Env(); R = e.run
    for slug, title in (("aa", "AA Watch"), ("bb", "BB Watch")):
        R("new", slug, "--title", title, "--affects", "a", "--mode", "event")
    R("opened", "aa", "https://news.com/story", "https://news.com/story?utm_source=x", "https://price.com/btc")
    first = os.path.join(e.dir, "a1.md")
    open(first, "w").write("aa · alert\ntldr: x.\n\nwhat changed\n- thing happened ([news](https://news.com/story?utm_source=x))\n\nwhy it matters to you: y.\n")
    code, d, *_ = R("lint", "aa", first); check("lint: a first alert has no repeats", code == 0 and "repeats" not in d, d)
    R("report", "aa", first, "--kind", "alert")
    again = os.path.join(e.dir, "a2.md")
    open(again, "w").write("aa · alert\ntldr: x.\n\nwhat changed\n- thing happened ([news](https://news.com/story))\n- price ([p](https://price.com/btc))\n\nwhy it matters to you: y.\n")
    code, d, *_ = R("lint", "aa", again)
    reps = (d or {}).get("repeats") or []
    check("lint: re-sending this story's alerted link is flagged as a repeat (advisory, exit 0)",
          code == 0 and len(reps) == 1 and reps[0]["story"] == "this story" and "repeat_rule" in d, d)
    R("opened", "bb", "https://news.com/story")
    other = os.path.join(e.dir, "b1.md")
    open(other, "w").write("bb · alert\ntldr: x.\n\nwhat changed\n- same thing ([news](https://news.com/story/))\n\nwhy it matters to you: y.\n")
    code, d, *_ = R("lint", "bb", other); reps = (d or {}).get("repeats") or []
    check("lint: another active story's alert link from the last 48h is flagged with that story's title", code == 0 and reps and reps[0]["story"] == "AA Watch", d)
    R("status", "aa", "paused")
    code, d, *_ = R("lint", "bb", other); check("lint: a paused story's links are not counted", code == 0 and "repeats" not in d, d)
    code, d, *_ = R("lint", "bb", other, "--kind", "digest"); check("lint: digests don't get repeat notes", "repeats" not in (d or {}), d)
