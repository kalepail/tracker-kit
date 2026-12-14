"""v0.6.0 offline hardening & core-contract tests (H1-H11). Run through tests/test_kit.py."""
import concurrent.futures, datetime as dt, http.server, json, os, shutil, subprocess, sys, tarfile, tempfile, threading

def _w(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f: f.write(text)
    return path

def run(check, Env, TK):
    KIT = os.path.dirname(TK)
    RP = os.path.join(KIT, "relay", "relay.py")
    XF = os.path.join(KIT, "xfilter.py")
    e = Env(); R = e.run; T = os.path.join(e.dir, "trackers")
    calls = os.path.join(e.dir, "calls.jsonl")
    def cli_calls(): return [json.loads(l) for l in open(calls)] if os.path.exists(calls) else []
    try:
        # ---- H10: selfcheck checks VERSION, relay version, CHARTER.md, and canonical skills pins
        code, _, sout, serr = R("selfcheck")
        check("selfcheck verifies v0.6.0 kit, relay, CHARTER.md, and all 9 canonical skills pins",
              code == 0 and "all canonical skills/ match VERSION" in sout, sout + serr)

        # ---- H1: empty TRACKERS_DIR refuses orphans --cancel and skips Parallel scan
        code, d, *_ = R("orphans", extra={"FAKE_CALL_LOG": calls, "FAKE_MONITORS": json.dumps([{"monitor_id": "monitor_prod", "metadata": {"tracker": "nvda"}}])})
        check("H1: orphans on empty TRACKERS_DIR skips Parallel scan and reports zero untracked monitors",
              code == 0 and d["monitors_checked"] is False and d["untracked_monitors"] == [] and not cli_calls(), d)
        code, d, out, _ = R("orphans", "--cancel", "monitor_prod", "--yes", extra={"FAKE_CALL_LOG": calls})
        check("H1: orphans --cancel refused when TRACKERS_DIR has 0 stories", code != 0 and "0 stories" in out and not cli_calls(), out)

        # ---- H1: monitor-free fleet skips Parallel scan cleanly and is never incomplete
        code, d, *_ = R("new", "free-bot", "--title", "Free Bot", "--affects", "test", "--mode", "scheduled", "--no-monitor", "--profile", "reading-list", "--interest-profile", "default", "--host", "child")
        check("new --no-monitor --profile reading-list --interest-profile default creates scripts/ and interests.md",
              code == 0 and d["monitor_enabled"] is False and os.path.isdir(os.path.join(T, "free-bot", "scripts"))
              and os.path.isfile(os.path.join(T, "free-bot", "interests.md")), d)
        c_bad_rf, d_bad_rf, *_ = R("set", "free-bot", 'dedup.read_from="not-a-list"')
        c_bad_days, d_bad_days, *_ = R("set", "free-bot", 'dedup.read_from=[{"slug":"watch1","days":"7d"}]')
        check("set rejects malformed dedup.read_from and non-numeric days loudly",
              c_bad_rf != 0 and "dedup.read_from" in json.dumps(d_bad_rf)
              and c_bad_days != 0 and "positive number" in json.dumps(d_bad_days), (d_bad_rf, d_bad_days))
        # Astra P0 #2: brief rendered BEFORE saving owner uses exact default_bot_name (not 'the story bot') and monitor-free description
        code_b, d_b, *_ = R("brief", "free-bot")
        check("v0.6.1 P0-2: brief before owner save renders exact child name (not 'the story bot') and monitor-free description",
              code_b == 0 and d_b["name"] == "Free Bot" and '--agent "Free Bot"' in d_b["brief"]
              and "the story bot" not in d_b["brief"] and "Parallel monitor" not in d_b["description"], d_b)
        R("set", "free-bot", 'owner={"agent_id":"ag_fb","agent_name":"Free Bot"}')
        code, d, *_ = R("gate", "free-bot", "--agent", "Free Bot", "--kind", "digest")
        check("gate passes (exit 0) for monitor-free story", code == 0 and d["run"] is True and d["profile"] == "reading-list", d)
        open(calls, "w").close() if os.path.exists(calls) else None
        code, d, *_ = R("orphans", extra={"FAKE_CALL_LOG": calls})
        check("H1: monitor-free fleet skips Parallel list completely, clean=true, not incomplete",
              code == 0 and d["monitors_checked"] is False and d["clean"] is True and d["incomplete_stories"] == [] and not cli_calls(), d)

        # ---- H1: automatic install_id in _setup.json + hook metadata + foreign_monitors isolation
        _w(os.path.join(T, "_setup.json"), json.dumps({"push": {"relay_url": "https://relay.test/"}}))
        R("new", "watch1", "--title", "Watch One", "--affects", "a", "--mode", "event")
        iid = json.load(open(os.path.join(T, "_setup.json"))).get("install_id")
        check("H1: new automatically initializes inst_* install_id in _setup.json", str(iid or "").startswith("inst_"), iid)
        R("set", "watch1", 'monitor.id="monitor_w1"', 'monitor.frequency="1h"')
        fpy = _w(os.path.join(e.dir, "fake-py"), "#!/usr/bin/env python3\nimport json,os,sys\na=json.load(sys.stdin)\nopen(os.environ['FAKE_PY_LOG'],'w').write(json.dumps(a))\nprint(json.dumps({'monitor_id':a['monitor_id'],'webhook':{'url':a['url'],'event_types':a['events']},'metadata':a['metadata']}))\n")
        os.chmod(fpy, 0o755); fpl = os.path.join(e.dir, "py.log")
        code, d, *_ = R("hook", "watch1", "--url", "https://relay.test/", extra={"PARALLEL_PY": fpy, "FAKE_PY_LOG": fpl})
        meta = json.load(open(fpl))["metadata"]
        check("H1: hook stamps install_id into Parallel monitor metadata", code == 0 and meta.get("install_id") == iid, meta)
        mons = json.dumps([
            {"monitor_id": "monitor_w1", "metadata": {"tracker": "watch1", "install_id": iid}},
            {"monitor_id": "monitor_foreign", "metadata": {"tracker": "other-story", "install_id": "inst_otherbox0001"}},
            {"monitor_id": "monitor_mine_orph", "metadata": {"tracker": "lost-story", "install_id": iid}},
        ])
        mst = os.path.join(e.dir, "ms.json")
        code, d, *_ = R("orphans", extra={"FAKE_MONITORS": mons, "FAKE_MON_STATE": mst})
        check("H1: foreign install_id monitor classified as foreign_monitors (not untracked), local orphan detected",
              code == 0 and [x["monitor_id"] for x in d["foreign_monitors"]] == ["monitor_foreign"]
              and [x["monitor_id"] for x in d["untracked_monitors"]] == ["monitor_mine_orph"], d)
        code, d, *_ = R("orphans", "--cancel", "monitor_foreign", "--yes", extra={"FAKE_MONITORS": mons, "FAKE_MON_STATE": mst})
        check("H1: orphans --cancel refuses foreign install_id monitor",
              code != 0 and len(d["refused"]) == 1 and d["cancelled"] == [], d)

        # ---- H10: configurable parent_agent_name in _setup.json
        sp_ = os.path.join(T, "_setup.json"); sd = json.load(open(sp_)); sd["parent_agent_name"] = "CustomParent"; json.dump(sd, open(sp_, "w"))
        code1, *_ = R("gate", "watch1", "--agent", "CustomParent")
        code2, *_ = R("gate", "watch1", "--agent", "Glimcastor")
        check("H10: parent_agent_name from _setup.json controls host=parent gate check", code1 == 0 and code2 == 5, (code1, code2))
        sd.pop("parent_agent_name"); json.dump(sd, open(sp_, "w"))

        # ---- H2: scrubbed env in command sources, blocklist, {scripts} traversal guard, error scrubbing, bot_fetch
        probe = _w(os.path.join(T, "free-bot", "scripts", "env_probe.py"),
                   "import json, os\nprint(json.dumps([{'id':'p1','title':'env','content':json.dumps({k: os.environ.get(k) for k in ['PARALLEL_API_KEY','CLOUDFLARE_API_TOKEN','ROUTINE_WEBHOOK_SECRET_ABC','RELAY_ADMIN_KEY','SAFE_CUSTOM_VAR','TRACKER_SLUG','TRACKER_SCRIPTS_DIR']})}]))\n")
        bad_sec = {"name": "badenv", "type": "command", "command": f"{sys.executable} {{scripts}}/env_probe.py", "env_allow": ["CLOUDFLARE_API_TOKEN"]}
        code, d, *_ = R("ext", "free-bot", "add", "sources", json.dumps(bad_sec))
        check("H2: ext rejects fleet secrets in command env_allow", code == 3 and any("fleet secret" in x for x in d["errors"]), d)
        good_cmd = {"name": "probe", "type": "command", "command": f"{sys.executable} {{scripts}}/env_probe.py", "env_allow": ["SAFE_CUSTOM_VAR"], "first_run": "emit"}
        code, d, *_ = R("ext", "free-bot", "add", "sources", json.dumps(good_cmd))
        code2, d2, *_ = R("source", "run", "free-bot", "--name", "probe", "--force", extra={
            "PARALLEL_API_KEY": "pk_secret_1234567890", "CLOUDFLARE_API_TOKEN": "cf_secret_token_abcdefghijklmnopqrstuvwxyz123456",
            "ROUTINE_WEBHOOK_SECRET_ABC": "sk_routine_123456", "RELAY_ADMIN_KEY": "rk_admin_secret_1234567890", "SAFE_CUSTOM_VAR": "hello-ok"
        })
        ev_env = json.loads(d2["new_events"][0]["content"].split(" ", 1)[1]) if d2 and d2.get("new_events") else {}
        check("H2: command source receives zero ambient fleet secrets, keeps TRACKER_* and safe env_allow",
              code == 0 and code2 == 0 and ev_env.get("PARALLEL_API_KEY") is None and ev_env.get("CLOUDFLARE_API_TOKEN") is None
              and ev_env.get("ROUTINE_WEBHOOK_SECRET_ABC") is None and ev_env.get("RELAY_ADMIN_KEY") is None
              and ev_env.get("SAFE_CUSTOM_VAR") == "hello-ok" and ev_env.get("TRACKER_SLUG") == "free-bot", (d2, ev_env))
        # path traversal guard on {scripts}
        esc_cmd = {"name": "esc", "type": "command", "command": f"{sys.executable} {{scripts}}/../../outside.py"}
        R("ext", "free-bot", "add", "sources", json.dumps(esc_cmd))
        code, d, *_ = R("source", "run", "free-bot", "--name", "esc", "--force")
        check("H2: {scripts} rejects .. path traversal", code != 0 and "escapes" in json.dumps(d["errors"]), d)
        R("ext", "free-bot", "rm", "sources", "esc")
        # failing command error scrubbing
        leak_sc = _w(os.path.join(T, "free-bot", "scripts", "fail_leak.py"),
                     "import sys; sys.stderr.write('boom whsec_secretpayloadvalue1234567890 Bearer tok_abcdef1234567890\\n'); sys.exit(1)\n")
        R("ext", "free-bot", "add", "sources", json.dumps({"name": "leaky", "type": "command", "command": f"{sys.executable} {{scripts}}/fail_leak.py"}))
        code, d, *_ = R("source", "run", "free-bot", "--name", "leaky", "--force")
        st_fb = json.load(open(os.path.join(T, "free-bot", "state.json")))
        le = st_fb["sources"]["leaky"]["last_error"]
        check("H2: failing command errors scrub secret-shaped tokens before saving state.json",
              code != 0 and "whsec_" not in le and "tok_abcdef" not in le and "<redacted>" in le, le)
        R("ext", "free-bot", "rm", "sources", "leaky")
        # bot_fetch source type + --empty + --error
        R("ext", "free-bot", "add", "sources", json.dumps({"name": "gh-act", "type": "bot_fetch", "every": "1d", "plugin": "GitHub", "how": "read recent PRs"}))
        code, d, *_ = R("source", "run", "free-bot", "--name", "gh-act", "--force")
        check("Point 3: bot_fetch appears in bot_sources_due with instructions",
              code == 0 and any(x["name"] == "gh-act" and x["type"] == "bot_fetch" for x in d["bot_sources_due"]), d)
        code, d, *_ = R("source", "record", "free-bot", "gh-act", "--empty")
        check("Point 3: source record --empty marks source healthy", code == 0 and d["empty"] is True, d)
        for _ in range(3): R("source", "record", "free-bot", "gh-act", "--error", "github api 503 with whsec_12345678901234")
        code, d, *_ = R("orphans", extra={"FAKE_MONITORS": mons})
        se = [x for x in d["source_errors"] if x["source"] == "gh-act"]
        check("Point 3: 3 bot_fetch --error runs surface in orphans with scrubbed message",
              bool(se) and se[0]["errors"] == 3 and "whsec_" not in (se[0].get("last_error") or ""), se)
        R("source", "record", "free-bot", "gh-act", "--empty")

        # ---- H6: Watch X-only fact rejection, per @official allowed, hard-floor blocks cmd_report unconditionally
        R("opened", "watch1", "https://example.com/official")
        x_only = _w(os.path.join(e.dir, "xonly.md"), "watch one · alert\ntldr: rumor spread.\n\nwhat changed\n- company raised prices ([x post](https://x.com/random/status/12345))\n\nwhy it matters to you: affects a.\n")
        code, d, *_ = R("lint", "watch1", x_only)
        check("H6: Watch 'what changed' rejects unattributed X-only fact", code == 3 and any("X-only fact" in x for x in d["problems"]), d)
        x_off = _w(os.path.join(e.dir, "xoff.md"), "watch one · alert\ntldr: pricing updated.\n\nwhat changed\n- company raised prices per @acme ([post](https://x.com/acme/status/12345))\n\nwhy it matters to you: affects a.\n")
        code, d, *_ = R("lint", "watch1", x_off)
        check("H6: Watch 'what changed' allows primary attribution 'per @handle'", code == 0 and d["ok"] is True, d)
        hard_bad = _w(os.path.join(e.dir, "hardbad.md"), "watch one · alert\ntldr: move fast.\n\nwhat changed\n- earnings beat ([src](https://example.com/official))\n\nwhy it matters to you: you should buy now.\n")
        code, d, *_ = R("report", "watch1", hard_bad)
        check("H6: cmd_report unconditionally blocks hard-floor violation (even without --strict)",
              code == 3 and d["ok"] is False and "hard floor" in json.dumps(d) and not os.listdir(os.path.join(T, "watch1", "reports")), d)
        slop_bad = _w(os.path.join(e.dir, "slop.md"), "watch one · alert\ntldr: major win.\n\nwhat changed\n- earnings beat ([src](https://example.com/official))\n\nwhy it matters to you: affects a.\n")
        R("ext", "watch1", "set", 'report.lint={"packs":["slop"]}')
        code, d, *_ = R("report", "watch1", slop_bad, "--strict")
        check("H6: cmd_report --strict refuses any lint problem (slop pack enabled)", code == 3 and d["ok"] is False and "major" in json.dumps(d), d)
        R("ext", "watch1", "set", 'report.lint={"packs":[]}')
        code, d, *_ = R("ext", "watch1", "set", "report.require_opened=false")
        check("H6: Watch alert/digest report kind cannot disable require_opened", code == 3 and any("reading-list or custom" in x for x in d["errors"]), d)
        # v1.0.0: profile walls relaxed — Watch may opt into reading-list report kind explicitly, while alert/digest keeps opened-link floor
        unopened_rl = _w(os.path.join(e.dir, "unopened-rl.md"), "- [unopened article](https://example.com/never-opened) — trying reading-list format\n")
        c_wl, d_wl, *_ = R("lint", "watch1", unopened_rl, "--kind", "reading-list")
        c_wa, d_wa, *_ = R("lint", "watch1", "watch one · alert\ntldr: test.\n\nwhat changed\n- item ([a](https://example.com/never-opened))\n\nwhy it matters to you: a.\n" if False else _w(os.path.join(e.dir, "unopened-alert.md"), "watch one · alert\ntldr: test.\n\nwhat changed\n- item ([a](https://example.com/never-opened))\n\nwhy it matters to you: a.\n"))
        check("v1.0.0 report kind flexibility: reading-list kind works cleanly while alert kind enforces opened-link floor",
              c_wl == 0 and c_wa == 3 and "not opened" in json.dumps(d_wa), (d_wl, d_wa))

        # ---- H7: quiet digest slot clears `due`, `list`/`status`/`orphans` detect ok, overdue & error_streak
        code, d, *_ = R("runlog", "free-bot", "--kind", "digest", "--result", "quiet")
        check("H7: quiet digest runlog stamps last_digest_slot_at", code == 0 and bool(d.get("last_digest_slot_at")), d)
        code, d, *_ = R("due", "--slug", "free-bot")
        check("H7: quiet digest satisfies today's slot so `due` does not re-fire", code == 0 and d["due"] == [], d)
        code, d, *_ = R("status", "free-bot")
        code_l, dl, *_ = R("list")
        fb_row = next((x for x in dl if x["slug"] == "free-bot"), {})
        check("H7: status and list report health=ok after fresh quiet run",
              code == 0 and d["health"]["state"] == "ok" and fb_row.get("health") == "ok", (d, fb_row))
        # backdate last_run by 30h -> overdue in status, list & orphans
        sf = os.path.join(T, "free-bot", "state.json"); sj = json.load(open(sf))
        old_iso = (dt.datetime.now().astimezone() - dt.timedelta(hours=30)).isoformat(timespec="minutes")
        sj["last_run"]["at"] = old_iso; json.dump(sj, open(sf, "w"))
        code, d, *_ = R("status", "free-bot")
        code2, d2, *_ = R("orphans", extra={"FAKE_MONITORS": mons})
        check("H7: stale last_run triggers overdue in status and overdue_stories in orphans",
              code == 0 and d["health"]["state"] == "overdue" and any(x["tracker"] == "free-bot" for x in d2["overdue_stories"]) and d2["attention"], (d, d2.get("overdue_stories")))
        # 3 consecutive errors -> error_streak
        for _ in range(3): R("runlog", "free-bot", "--kind", "digest", "--result", "error", "--note", "boom")
        code, d, *_ = R("status", "free-bot")
        check("H7: 3 consecutive error runs surface as error_streak in status", code == 0 and d["health"]["state"] == "error_streak", d)

        # Fable P0-4: non-watch reading-list pending queue caps at 200 items and source run caps still_pending at 50 + total
        big_batch = json.dumps([{"id": f"item-{i}", "title": f"Item {i}", "url": f"https://example.com/i/{i}"} for i in range(260)])
        R("ext", "free-bot", "add", "sources", json.dumps({"name": "bulk", "type": "bot_fetch", "first_run": "emit"}))
        R("source", "record", "free-bot", "bulk", big_batch)
        sf_bulk = os.path.join(T, "free-bot", "state.json")
        st_bulk = json.load(open(sf_bulk))
        # Expire initial claim leases from `source record` so `source run` exercises still_pending pagination
        for inf in (st_bulk.get("pending_info") or {}).values():
            if isinstance(inf, dict) and "claim_until" in inf:
                inf["claim_until"] = "2020-01-01T00:00:00+00:00"
        json.dump(st_bulk, open(sf_bulk, "w"))
        code_sr, d_sr, *_ = R("source", "run", "free-bot", "--name", "bulk")
        check("v0.6.1 P0-4: non-watch pending queue caps at 200 and source run caps still_pending to 50 with still_pending_total",
              len([x for x in st_bulk["pending"] if x.startswith("src:")]) == 200
              and code_sr == 0 and len(d_sr["still_pending"]) == 50 and d_sr.get("still_pending_total") == 200,
              (len(st_bulk["pending"]), len(d_sr.get("still_pending", [])), d_sr.get("still_pending_total")))
        R("ext", "free-bot", "rm", "sources", "bulk")

        # Fable P1-6: never_ran story past cadence surfaces in orphans overdue_stories
        R("new", "never-ran", "--title", "Never Ran", "--affects", "test", "--mode", "scheduled", "--no-monitor", "--profile", "reading-list")
        tj_nr = os.path.join(T, "never-ran", "tracker.json"); nrc = json.load(open(tj_nr))
        nrc["created"] = (dt.datetime.now().astimezone() - dt.timedelta(hours=40)).isoformat(timespec="minutes")
        json.dump(nrc, open(tj_nr, "w"))
        code_nr, d_nr, *_ = R("orphans", extra={"FAKE_MONITORS": mons})
        check("v0.6.1 P1-6: overdue never_ran story surfaces in orphans overdue_stories with attention=true",
              code_nr == 0 and d_nr["attention"] is True and any(x["tracker"] == "never-ran" and x["state"] == "never_ran" for x in d_nr["overdue_stories"]),
              d_nr.get("overdue_stories"))
        R("winddown", "--slug", "never-ran", "--yes")

        # ---- Point 7: eject to custom + custom routine kinds
        code, d, *_ = R("eject", "free-bot")
        check("Point 7: eject without --yes is dry-run listing 5 core obligations", code == 0 and d["dry_run"] is True and len(d["core_contract"]) == 5, d)
        code, d, *_ = R("eject", "free-bot", "--yes", "--retirement", "unenroll")
        check("Point 7: eject --yes sets profile=custom", code == 0 and d["profile"] == "custom" and d["retirement"] == "unenroll", d)
        code1, d1, *_ = R("routine", "free-bot", "morning-brief", "--id", "rt_mb")
        code2, d2, *_ = R("gate", "free-bot", "--agent", "Free Bot", "--kind", "morning-brief")
        code3, d3, *_ = R("runlog", "free-bot", "--kind", "morning-brief", "--count", "items=3")
        check("Point 7: custom/ejected bot accepts custom routine kinds and infers result=sent from --count items=3",
              code1 == 0 and code2 == 0 and code3 == 0 and d1["kind"] == "morning-brief" and d3["last_run"]["result"] == "sent", (d1, d2, d3))

        # ---- H5: concurrent locking stress test (budget + _global.json, opened, xfilter.py)
        R("new", "lk1", "--title", "Lock1", "--affects", "a", "--mode", "event")
        R("new", "lk2", "--title", "Lock2", "--affects", "a", "--mode", "event")
        def run_tk(*args):
            return subprocess.run([sys.executable, TK, *args], capture_output=True, text=True,
                                  env={**os.environ, "TRACKERS_DIR": T, "PARALLEL_CLI": e.cli, "PYTHONDONTWRITEBYTECODE": "1"}, timeout=60).returncode
        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
            futs = [ex.submit(run_tk, "budget", "lk1" if i % 2 == 0 else "lk2", "x", "--use", "1") for i in range(12)]
            futs += [ex.submit(run_tk, "opened", "lk1", f"https://example.com/p/{i}") for i in range(8)]
            rcs = [f.result() for f in futs]
        g = json.load(open(os.path.join(T, "_global.json")))
        s1 = json.load(open(os.path.join(T, "lk1", "state.json")))
        s2 = json.load(open(os.path.join(T, "lk2", "state.json")))
        check("H5: concurrent multiprocess budget + _global.json + opened loses zero updates",
              all(rc == 0 for rc in rcs) and g["x"] == 12 and s1["budget"]["x"] == 6 and s2["budget"]["x"] == 6 and len(s1["opened"]) == 8,
              (rcs, g, s1.get("budget"), s2.get("budget"), len(s1.get("opened", {}))))
        # xfilter.py concurrent lock stress test
        xf_state = os.path.join(e.dir, "xf-state.json")
        xf_files = []
        for i in range(6):
            p_ = _w(os.path.join(e.dir, f"xf-{i}.json"), json.dumps({
                "data": [{"id": str(5000 + i), "author_id": "u1", "created_at": "2026-12-08T14:00:00Z", "text": f"post {i}", "public_metrics": {"like_count": 100}}],
                "includes": {"users": [{"id": "u1", "username": "alice", "public_metrics": {"followers_count": 5000}}]}
            }))
            xf_files.append(p_)
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
            xrcs = [f.result().returncode for f in [ex.submit(subprocess.run, [sys.executable, XF, fn, "--state", xf_state, "--query", f"q{i}"], capture_output=True, text=True, timeout=60) for i, fn in enumerate(xf_files)]]
        xst = json.load(open(xf_state))
        check("H5: concurrent xfilter.py keeps valid JSON and loses zero seen post IDs",
              all(rc == 0 for rc in xrcs) and len(set(xst["seen"])) == 6, (xrcs, xst))

        # xfilter.py within-batch dedup across duplicate input files (Astra P1 #2)
        dup_out = subprocess.run([sys.executable, XF, xf_files[0], xf_files[0], "--state", os.path.join(e.dir, "xf-dup.json"), "--query", "qd"],
                                 capture_output=True, text=True, timeout=30).stdout
        check("v0.6.1 P1-2: xfilter.py deduplicates identical post IDs within a single batch",
              dup_out.count("post 0") == 1 and "shown=1" in dup_out, dup_out)

        # ---- H3 & H9: relay.py account pinning + audit log + admin vs public health
        _relay_hardening_checks(check, RP)

        # ---- H10: install.sh TRACKER_KIT_SHA256 + refusal of branch fallback
        _install_hardening_checks(check, KIT)
        _v062_e2e_checks(check, Env, TK)
    finally:
        e.close()

def _relay_hardening_checks(check, RP):
    d = tempfile.mkdtemp(prefix="v060-relay-")
    try:
        # Single-account fake CF API serving TWO distinct servers (personal vs work)
        def mk_cf(acct_id, acct_name):
            class H(http.server.BaseHTTPRequestHandler):
                def log_message(self, *a): pass
                def do_GET(self):
                    path = self.path.split("?")[0]
                    if path == "/user/tokens/verify": body = {"success": True, "result": {"status": "active"}}
                    elif path == "/accounts": body = {"success": True, "result": [{"id": acct_id, "name": acct_name}]}
                    elif path.endswith("/workers/subdomain"): body = {"success": True, "result": {"subdomain": "me"}}
                    elif path.endswith("/schedules"): body = {"success": True, "result": {"schedules": [{"cron": "0 * * * *"}]}}
                    elif "/workers/scripts/" in path: body = {"success": False, "errors": [{"code": 10007}]}
                    else: body = {"success": True, "result": {}}
                    raw = json.dumps(body).encode(); self.send_response(200); self.send_header("content-type", "application/json"); self.end_headers(); self.wfile.write(raw)
                def do_PUT(self):
                    self.rfile.read(int(self.headers.get("content-length") or 0))
                    raw = json.dumps({"success": True, "result": {}}).encode(); self.send_response(200); self.send_header("content-type", "application/json"); self.end_headers(); self.wfile.write(raw)
            srv = http.server.HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
            return srv

        personal_id = "1" * 32; work_id = "2" * 32
        s_pers = mk_cf(personal_id, "Personal"); s_work = mk_cf(work_id, "Work Org")
        # Fake health server supporting minimal GET /health AND authenticated POST /admin/routes op=health
        admin_k = "rk_" + "z" * 40
        last_health_req = {}
        class HH(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def do_GET(self):
                raw = json.dumps({"ok": True, "version": "0.6.1", "kv": "ok", "missing": [], "modes": {"default": False, "routes": True}}).encode()
                self.send_response(200); self.send_header("content-type", "application/json"); self.end_headers(); self.wfile.write(raw)
            def do_POST(self):
                b = json.loads(self.rfile.read(int(self.headers["content-length"])))
                last_health_req.clear(); last_health_req.update(b)
                if self.headers.get("authorization") != "Bearer " + admin_k:
                    code, body = 401, {"error": "bad admin key"}
                elif b.get("op") == "health":
                    code, body = 200, {"ok": True, "version": "0.6.1", "kv": "ok", "monitors": 2, "routes": 4, "stale": [], "schedules": {}, "rescanned": bool(b.get("rescan"))}
                else: code, body = 400, {"error": "op"}
                raw = json.dumps(body).encode(); self.send_response(code); self.send_header("content-type", "application/json"); self.end_headers(); self.wfile.write(raw)
        hsrv = http.server.HTTPServer(("127.0.0.1", 0), HH); threading.Thread(target=hsrv.serve_forever, daemon=True).start()
        try:
            fw = _w(os.path.join(d, "fw.py"), """#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]
if a[:3] == ["kv", "namespace", "list"]: print(json.dumps([{"id": "f"*32, "title": "tail-slap-dedup"}]))
elif a[:2] == ["secret", "put"]: sys.stdin.read()
elif a[:1] == ["deploy"]: print("https://tail-slap.me.workers.dev")
elif a[:1] == ["delete"]: print("Successfully deleted")
""")
            os.chmod(fw, 0o755)
            T = os.path.join(d, "trackers"); os.makedirs(T, exist_ok=True)
            _w(os.path.join(T, "_setup.json"), json.dumps({"push": {"worker": "tail-slap", "relay_url": f"http://127.0.0.1:{hsrv.server_port}/"}}))
            base = {k: v for k, v in os.environ.items() if not k.startswith(("CLOUDFLARE_", "ROUTINE_WEBHOOK_SECRET_", "RELAY_"))}
            def rr(*args, cf_srv=s_pers, extra=None):
                env = {**base, "TRACKERS_DIR": T, "RELAY_DEPLOY_DIR": os.path.join(d, "dep"), "RELAY_WRANGLER": f"{sys.executable} {fw}",
                       "CLOUDFLARE_API_TOKEN": "tok_super_secret_value_0123456789abcdef0123456789",
                       "RELAY_CF_API": f"http://127.0.0.1:{cf_srv.server_port}", "PYTHONDONTWRITEBYTECODE": "1", **(extra or {})}
                r = subprocess.run([sys.executable, RP, *args], capture_output=True, text=True, env=env, timeout=60)
                try: j = json.loads(r.stdout)
                except ValueError: j = None
                return r.returncode, j, r.stdout + r.stderr
            code, j, out = rr("deploy", "--skip-install")
            setup = json.load(open(os.path.join(T, "_setup.json")))
            check("H3: relay deploy pins push.account_id in _setup.json", code == 0 and setup["push"]["account_id"] == personal_id, (j, setup))
            # Now try doctor, deploy, old-worker, and teardown using a single-account token for the WORK account!
            c_doc, j_doc, _ = rr("doctor", cf_srv=s_work)
            c_dep, j_dep, _ = rr("deploy", "--skip-install", cf_srv=s_work)
            c_td, j_td, _ = rr("teardown", "--yes", cf_srv=s_work)
            check("H3: pinned push.account_id refuses wrong-account token (even when token sees only 1 account)",
                  c_doc != 0 and "account mismatch" in (j_doc or {}).get("error", "")
                  and c_dep != 0 and "account mismatch" in (j_dep or {}).get("error", "")
                  and c_td != 0 and "account mismatch" in (j_td or {}).get("error", ""), (j_doc, j_dep, j_td))
            # H4: relay.py health uses admin when admin.key exists, --public hits GET /health
            os.makedirs(os.path.join(T, "_relay"), mode=0o700, exist_ok=True)
            kf = _w(os.path.join(T, "_relay", "admin.key"), admin_k); os.chmod(kf, 0o600)
            c_ha, j_ha, _ = rr("health")
            c_hp, j_hp, _ = rr("health", "--public")
            c_hr, j_hr, _ = rr("health", "--rescan")
            # Astra P0 #3: bulk secrets checks pinned account; arbitrary URL health never sends admin key
            c_sec_bad, j_sec_bad, _ = rr("secrets", cf_srv=s_work, extra={"PARALLEL_WEBHOOK_SECRET": "whsec_abc1234567890"})
            c_other, j_other, _ = rr("health", f"http://localhost:{hsrv.server_port}/")
            check("H4/v0.6.1: relay.py health uses admin on configured origin, --rescan passes rescan:true, arbitrary origin stays public, bulk secrets enforces pinned account",
                  c_ha == 0 and j_ha["mode"] == "admin" and j_ha["routes"] == 4
                  and c_hp == 0 and j_hp["mode"] == "public" and "routes" not in j_hp
                  and c_hr == 0 and j_hr.get("rescanned") is True
                  and c_other == 0 and j_other["mode"] == "public" and "routes" not in j_other
                  and c_sec_bad != 0 and "account mismatch" in (j_sec_bad or {}).get("error", ""),
                  (j_ha, j_hp, j_hr, j_other, j_sec_bad))
            # H9: destructive audit log
            rr("old-worker", "pause", "nvda-hook", "--yes")
            rr("admin-key", "--rotate")
            rr("teardown", "--yes")
            audit_raw = open(os.path.join(T, "_relay", "audit.jsonl")).read()
            ops = [json.loads(l)["op"] for l in audit_raw.splitlines() if l.strip()]
            check("H9: _relay/audit.jsonl logs deploy, old-worker-pause, admin-key, teardown with zero secret leaks",
                  {"deploy", "old-worker-pause", "admin-key", "teardown"} <= set(ops) and "tok_super_secret" not in audit_raw and admin_k not in audit_raw, (ops, audit_raw))
        finally:
            s_pers.shutdown(); s_work.shutdown(); hsrv.shutdown()
    finally:
        shutil.rmtree(d, ignore_errors=True)

def _install_hardening_checks(check, KIT):
    import hashlib
    d = tempfile.mkdtemp(prefix="v060-inst-")
    try:
        sums = os.path.join(KIT, "SHA256SUMS")
        if not os.path.isfile(sums): return
        listed = [l.split(None, 1)[1].strip().lstrip("*") for l in open(sums) if l.strip()]
        tb = os.path.join(d, "kit.tgz")
        with tarfile.open(tb, "w:gz") as tf:
            for rel in listed + ["SHA256SUMS"]:
                tf.add(os.path.join(KIT, rel), arcname="tracker-kit/" + rel)
        good_sha = hashlib.sha256(open(tb, "rb").read()).hexdigest()
        dest = os.path.join(d, "trackers", "kit")
        ver = open(os.path.join(KIT, "VERSION")).read().strip()
        # Wrong TRACKER_KIT_SHA256 rejected
        r1 = subprocess.run(["bash", os.path.join(KIT, "install.sh"), ver, dest], capture_output=True, text=True, timeout=60,
                            env={**os.environ, "TRACKER_KIT_TARBALL": tb, "TRACKER_KIT_SHA256": "0" * 64, "PYTHONDONTWRITEBYTECODE": "1"})
        # Matching TRACKER_KIT_SHA256 succeeds
        r2 = subprocess.run(["bash", os.path.join(KIT, "install.sh"), ver, dest], capture_output=True, text=True, timeout=60,
                            env={**os.environ, "TRACKER_KIT_TARBALL": tb, "TRACKER_KIT_SHA256": good_sha, "PYTHONDONTWRITEBYTECODE": "1"})
        check("H10: install.sh enforces optional TRACKER_KIT_SHA256 tarball pinning",
              r1.returncode != 0 and "tarball sha256 mismatch" in r1.stdout and r2.returncode == 0, (r1.stdout, r2.stdout))
        # Branch fallback refused without TRACKER_KIT_ALLOW_BRANCH=1 (stub curl in PATH that fails tags URL)
        bin_d = os.path.join(d, "bin"); os.makedirs(bin_d)
        fc = _w(os.path.join(bin_d, "curl"), "#!/usr/bin/env bash\nexit 22\n"); os.chmod(fc, 0o755)
        r3 = subprocess.run(["bash", os.path.join(KIT, "install.sh"), "main", os.path.join(d, "dest2")], capture_output=True, text=True, timeout=30,
                            env={**os.environ, "PATH": bin_d + ":" + os.environ.get("PATH", ""), "PYTHONDONTWRITEBYTECODE": "1"})
        check("H10: install.sh refuses silent mutable branch fallback by default",
              r3.returncode != 0 and "refusing mutable branch fallback" in r3.stdout, r3.stdout + r3.stderr)
    finally:
        shutil.rmtree(d, ignore_errors=True)

def _v062_e2e_checks(check, Env, TK):
    e = Env()
    try:
        R = e.run
        T = os.path.join(e.dir, "trackers")
        ex = {"TRACKER_WINDDOWN_VERIFY_SLEEP": "0"}

        # 1. tracker.py setup creates _setup.json + eager install_id while preserving existing push config
        d_su = tempfile.mkdtemp(prefix="tk-v062-setup-")
        try:
            c1, j1, out1, err1 = R("setup", "--step", "kit", "--status", "ok", "--note", "v0.6.2", "--tz", "America/New_York", extra={**ex, "TRACKERS_DIR": d_su})
            check("v0.6.2 setup: creates _setup.json with eager install_id and timezone",
                  c1 == 0 and str((j1 or {}).get("install_id", "")).startswith("inst_")
                  and j1["setup"]["kit"]["ok"] is True and j1["setup"]["timezone"] == "America/New_York", out1 + err1)
            sfile = os.path.join(d_su, "_setup.json")
            sd = json.load(open(sfile)); sd["push"] = {"relay_url": "https://relay.example.workers.dev", "account_id": "acct123"}
            json.dump(sd, open(sfile, "w"))
            c2, j2, out2, err2 = R("setup", "--step", "relay", "--status", "ok", "--note", "0.6.1", extra={**ex, "TRACKERS_DIR": d_su})
            check("v0.6.2 setup: preserves push.relay_url/account_id on --step relay",
                  c2 == 0 and j2["setup"]["push"]["relay_url"] == "https://relay.example.workers.dev"
                  and j2["setup"]["push"]["account_id"] == "acct123" and j2["setup"]["push"]["ok"] is True, out2 + err2)
        finally:
            shutil.rmtree(d_su, ignore_errors=True)

        # 2. schedule.minute support + validation, clean descriptions (no double period), concrete routine_kind + Routine line
        c_m, _, om, em = R("new", "min-rl", "--title", "Systems List", "--mode", "scheduled", "--profile", "reading-list",
                           "--every-days", "1", "--hour", "8", "--minute", "30", "--host", "child",
                           "--affects", "Keeps me sharp on distributed systems.", extra=ex)
        check("v0.6.2 new: --minute 30 succeeds on reading-list", c_m == 0, om + em)
        _, br_m, _, _ = R("brief", "min-rl", extra=ex)
        check("v0.6.2 schedule.minute: brief cron is 30 8 * * * and Routine line appears in enroll-brief",
              br_m["schedule"]["cron"] == "30 8 * * *" and "8:30" in br_m["schedule"]["when"]
              and "Routine: routine tracker-digest (kind digest), cron `30 8 * * *`" in br_m["brief"]
              and ".." not in br_m["description"] and "A daily digest at 8:30." in br_m["description"], br_m)
        s_ok, _, _, _ = R("set", "min-rl", "schedule.minute=45", extra=ex)
        _, br_m2, _, _ = R("brief", "min-rl", extra=ex)
        sb1, _, _, sb1e = R("set", "min-rl", "schedule.minute=75", extra=ex)
        sb2, _, _, sb2e = R("set", "min-rl", "schedule.bogus=1", extra=ex)
        check("v0.6.2 set schedule.*: accepts valid minute and rejects invalid/unknown keys",
              s_ok == 0 and br_m2["schedule"]["cron"] == "45 8 * * *" and sb1 != 0 and sb2 != 0,
              f"{br_m2['schedule']} | {sb1e} | {sb2e}")

        # 3. Watch description has no double period + explicit retirement.mode="retire"; watch can choose --report-kind reading-list (v1.0.0)
        wb, _, _, _ = R("new", "w-rl-rk", "--title", "RL Watch", "--mode", "scheduled", "--every-days", "1", "--profile", "watch",
                        "--report-kind", "reading-list", "--affects", "test.", extra=ex)
        wo, _, _, _ = R("new", "w-dot", "--title", "Dot Watch", "--mode", "event", "--profile", "watch", "--monitor",
                        "--affects", "Hits our workers deploys.", extra=ex)
        _, br_w, _, _ = R("brief", "w-dot", extra=ex)
        cfg_w = json.load(open(os.path.join(T, "w-dot", "tracker.json")))
        cfg_wrl = json.load(open(os.path.join(T, "w-rl-rk", "tracker.json")))
        check("v1.0.0 watch: accepts --report-kind reading-list, strips double period, persists retirement.mode=retire",
              wb == 0 and cfg_wrl["extensions"]["report"]["kind"] == "reading-list"
              and wo == 0 and ".." not in br_w["description"]
              and cfg_w.get("retirement", {}).get("mode") == "retire", br_w["description"])

        # 4. Custom bot: --report-kind reading-list, zero literal <kind> in brief, events exits 0 cleanly on monitor-free
        co, _, _, _ = R("new", "cust-hn", "--title", "HN Custom", "--mode", "scheduled", "--profile", "custom",
                        "--no-monitor", "--retirement", "unenroll", "--report-kind", "reading-list",
                        "--every-days", "1", "--hour", "9", "--minute", "15", "--host", "child",
                        "--affects", "Top 3 HN links.", extra=ex)
        _, br_c, _, _ = R("brief", "cust-hn", extra=ex)
        evc, ev_cj, _, _ = R("events", "cust-hn", extra=ex)
        evw, _, _, evwe = R("events", "w-dot", extra=ex)
        check("v0.6.2 custom & events: --report-kind applied, no <kind> placeholder, monitor-free events returns 0 while watch missing id fails",
              co == 0 and "<kind>" not in br_c["brief"] and "--kind digest" in br_c["brief"]
              and "cron `15 9 * * *`" in br_c["brief"]
              and evc == 0 and ev_cj.get("monitor_enabled") is False and ev_cj.get("events") == []
              and evw != 0, f"{ev_cj} | {evwe}")

        # 5. source run --dry-run (no state mutation) + reading-list default first_run=emit
        sc_path = os.path.join(T, "min-rl", "scripts", "feed.py")
        with open(sc_path, "w") as fh:
            fh.write('import json; print(json.dumps([{"id":"i1","title":"Rust TPDE","url":"https://example.org/tpde","date":"2026-12-09"}]))\n')
        as_c, _, _, _ = R("ext", "min-rl", "add", "sources",
                          json.dumps({"name": "feed", "type": "command", "command": "python3 {scripts}/feed.py"}), extra=ex)
        dc, dj, _, _ = R("source", "run", "min-rl", "--dry-run", extra=ex)
        st_after_dry = json.load(open(os.path.join(T, "min-rl", "state.json")))
        rc, rj, _, _ = R("source", "run", "min-rl", extra=ex)
        check("v0.6.2 source run --dry-run + reading-list first_run=emit",
              as_c == 0 and dc == 0 and dj.get("dry_run") is True
              and dj["sources"][0]["count"] == 1 and not st_after_dry.get("sources")
              and rc == 0 and len(rj.get("new_events") or []) == 1 and not rj.get("baselined"),
              f"dry={dj} real={rj}")

        # 6. list --active hides deleted stories while default list keeps them
        R("winddown", "--slug", "cust-hn", "--yes", extra=ex)
        _, ls_all, _, _ = R("list", extra=ex)
        _, ls_act, _, _ = R("list", "--active", extra=ex)
        check("v0.6.2 list --active hides retired/deleted stories",
              any(x["slug"] == "cust-hn" for x in ls_all) and not any(x["slug"] == "cust-hn" for x in ls_act),
              f"all={len(ls_all)} act={len(ls_act)}")

        # 7. winddown KV eventual-consistency retry on route get after route rm
        state_kv = {"deleted": False, "lag_reads": 1}
        class LagRelay(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))).decode())
                op = body.get("op")
                if op in ("del", "delete", "rm", "remove"):
                    state_kv["deleted"] = True
                    resp = {"ok": True}
                elif op == "get":
                    if state_kv["deleted"]:
                        if state_kv["lag_reads"] > 0:
                            state_kv["lag_reads"] -= 1
                            resp = {"ok": True, "exists": True, "route": {"monitor_id": body.get("monitor_id")}}
                        else:
                            resp = {"ok": True, "exists": False}
                    else:
                        resp = {"ok": True, "exists": True, "route": {"monitor_id": body.get("monitor_id")}}
                else:
                    resp = {"ok": True, "routes": [], "schedules": []}
                raw = json.dumps(resp).encode()
                self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), LagRelay)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            os.makedirs(os.path.join(T, "_relay"), exist_ok=True)
            kf = os.path.join(T, "_relay", "admin.key")
            open(kf, "w").write("rk_test_admin_key_" + "a" * 32); os.chmod(kf, 0o600)
            msf = os.path.join(e.dir, "mstate.json")
            json.dump({"monitor_lag001": "active"}, open(msf, "w"))
            json.dump({"push": {"relay_url": f"http://127.0.0.1:{srv.server_address[1]}"}}, open(os.path.join(T, "_setup.json"), "w"))
            lag_ex = {**ex, "FAKE_MON_STATE": msf}
            R("new", "lag-w", "--title", "Lag Watch", "--mode", "event", "--affects", "Test lag", extra=lag_ex)
            R("set", "lag-w", 'monitor.id="monitor_lag001"', 'push={"relay_url":"http://127.0.0.1"}', extra=lag_ex)
            wc, wj, wout, werr = R("winddown", "--slug", "lag-w", "--yes", extra=lag_ex)
            check("v0.6.2 winddown: retries route get across KV eventual-consistency lag",
                  wc == 0 and (wj or {}).get("verified_zero") is True and state_kv["lag_reads"] == 0, wout + werr)
        finally:
            srv.shutdown()
    finally:
        e.close()
