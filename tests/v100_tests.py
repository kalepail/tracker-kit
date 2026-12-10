"""v1.0.0 offline tests: domain-neutral hard floor & lint packs, advisory slop,
quoted/link-title stripping across all report kinds, neutral custom report kind & eject,
optional --affects, relaxed profile walls, generic json source & url/json push version gate,
xfilter/relay timezone neutrality, and clean rejection of removed vertical types.
Run through tests/test_kit.py."""
import http.server, json, os, subprocess, sys, threading

KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
XFILTER = os.path.join(KIT, "xfilter.py")


def _w(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)
    return path


def run(check, Env, TK):
    e = Env()
    T = os.path.join(e.dir, "trackers")
    no_cli = {"PARALLEL_CLI": "/usr/bin/false"}
    R = lambda *a, extra=None: e.run(*a, extra={**no_cli, **(extra or {})})
    try:
        # 1. Benign non-finance English sentences PASS HARD_LINT & quoted/link-title stripping across Watch alert
        R("new", "gen", "--title", "General News", "--affects", "Track releases and hardware", "--mode", "event")
        R("opened", "gen", "https://example.org/switch", "https://example.org/nba",
          "https://example.org/q3", "https://example.org/charity", "https://example.org/blog",
          "https://example.org/kernel", "https://example.org/deal")

        def lint(slug, body, *args):
            fp = _w(os.path.join(e.dir, "draft-v100.md"), body)
            return R("lint", slug, fp, *args)

        benign_alerts = [
            ("available to buy now", "The Switch 2 is available to buy now in the US ([store](https://example.org/switch))"),
            ("sports trade rumor", "GM says they could trade the pick before Thursday ([report](https://example.org/nba))"),
            ("attributed direct quote sold", "CEO said 'we sold 2 million units in Q3' ([release](https://example.org/q3))"),
            ("attributed direct quote sent", 'Charity announced "we sent $500k to flood relief" ([update](https://example.org/charity))'),
            ("attributed direct quote posted", 'Maintainers wrote "we posted the changelog on X" ([notes](https://example.org/blog))'),
            ("link title buy now on Watch", "[Switch 2 available to buy now](https://example.org/switch) in retail listings"),
            ("ordinary M&A buy word", "Microsoft agreed to buy the studio ([press](https://example.org/deal))"),
        ]
        benign_ok = []
        for label, line in benign_alerts:
            body = f"General News · alert\ntldr: update landed.\n\nwhat changed\n- {line}\n\nwhy it matters to you: affects releases.\n"
            c, d, *_ = lint("gen", body, "--kind", "alert")
            benign_ok.append((label, c, d.get("problems") if d else None))
        check("v1.0.0 HARD_LINT & quote/link stripping pass all 7 benign non-finance alerts",
              all(c == 0 for _, c, _ in benign_ok), benign_ok)

        # Real read-only / trading / X-write violations STILL FAIL HARD_LINT
        bad_hard = [
            ("you should buy now", "you should buy now before close"),
            ("buy the dip now", "buy the dip now while it is down"),
            ("we bought more btc", "we bought more btc on the drop"),
            ("i liked on x", "i liked that post on x for you"),
            ("we transferred funds", "we transferred funds to cold storage"),
            ("unquoted we sold", "we sold 2 million shares this morning"),
        ]
        hard_fail = []
        for label, phrase in bad_hard:
            body = f"General News · alert\ntldr: update.\n\nwhat changed\n- filing published ([src](https://example.org/q3))\n\nwhy it matters to you: {phrase}.\n"
            c, d, *_ = lint("gen", body, "--kind", "alert")
            hard_fail.append((label, c, d.get("problems") if d else None))
        check("v1.0.0 HARD_LINT still blocks all 6 real trading, money-move, and X-write violations",
              all(c == 3 and any("hard floor" in p_ for p_ in (probs or [])) for _, c, probs in hard_fail), hard_fail)

        # 2. FLOOR_TEXT benign extension notes PASS while real trading / X-write / money-move instructions FAIL
        benign_notes = [
            "Track NBA rumors and trade deadline moves",
            "Check SEC filings and post-earnings transcripts on X",
            "Follow developer blog and like the post metrics",
            "Monitor hardware restocks; buy links when in stock",
        ]
        note_ok = []
        for i, note in enumerate(benign_notes):
            c, d, *_ = R("ext", "gen", "add", "calls", json.dumps({"name": f"ok{i}", "do": note}))
            note_ok.append((note, c, d))
        check("v1.0.0 FLOOR_TEXT passes all 4 benign non-finance extension notes",
              all(c == 0 for _, c, _ in note_ok), note_ok)

        bad_notes = [
            ("then buy BTC", "trading"),
            ("reply to @user on X with summary", "X is read-only"),
            ("then transfer funds to treasury", "moving money"),
            ("place an order for 10 shares", "trading"),
        ]
        note_bad = []
        for note, needle in bad_notes:
            c, d, *_ = R("ext", "gen", "add", "calls", json.dumps({"name": "bad", "do": note}))
            note_bad.append((note, c, any(needle in e_ for e_ in (d.get("errors") or []))))
        check("v1.0.0 FLOOR_TEXT still rejects real trading, X-write, and money-move calls",
              all(c == 3 and hit for _, c, hit in note_bad), note_bad)

        # 3. Advisory BANNED (slop) + opt-in lint packs ("trading", "slop") + explicit lint.ban
        slop_body = (
            "General News · alert\n"
            "tldr: Linux kernel ships major version 7.0.\n\n"
            "what changed\n"
            "- Linux kernel 7.0 tagged ([release](https://example.org/kernel))\n\n"
            "why it matters to you: affects builds.\n"
        )
        c_def, d_def, *_ = lint("gen", slop_body, "--kind", "alert")
        R("ext", "gen", "set", 'report.lint={"packs":["slop"]}')
        c_slop, d_slop, *_ = lint("gen", slop_body, "--kind", "alert")
        R("ext", "gen", "set", 'report.lint={"packs":["trading"],"allow":["buy"]}')
        tr_ok_body = (
            "General News · alert\ntldr: Acquisition announced.\n\nwhat changed\n"
            "- Company agreed to buy studio ([press](https://example.org/deal))\n\nwhy it matters to you: affects licensing.\n"
        )
        tr_bad_body = (
            "General News · alert\ntldr: Analyst turns bearish.\n\nwhat changed\n"
            "- Analyst turns bearish on chip margins ([press](https://example.org/deal))\n\nwhy it matters to you: affects licensing.\n"
        )
        c_tok, d_tok, *_ = lint("gen", tr_ok_body, "--kind", "alert")
        c_tbad, d_tbad, *_ = lint("gen", tr_bad_body, "--kind", "alert")
        check("v1.0.0 lint packs: default slop is advisory warning (exit 0); packs=['slop'] blocks; packs=['trading'] blocks 'bearish' while allow=['buy'] works",
              c_def == 0 and any("major" in w_ for w_ in (d_def.get("warnings") or []))
              and c_slop == 3 and any("major" in p_ for p_ in d_slop["problems"])
              and c_tok == 0 and c_tbad == 3 and any("bearish" in p_ for p_ in d_tbad["problems"]),
              f"def={d_def} slop={d_slop} tok={d_tok} tbad={d_tbad}")

        # 4. Neutral report.kind="custom", eject (--keep-format vs default), optional --affects
        c_cu, d_cu, *_ = R("new", "cust1", "--title", "Release Bot", "--mode", "scheduled", "--every-days", "1", "--profile", "custom")
        cfg_cu = json.load(open(os.path.join(T, "cust1", "tracker.json")))
        cu_ok = "Release Bot summary\n\nRust 1.95 landed with faster incremental builds: https://example.org/rust-195\n"
        cu_nolink = "Release Bot summary\n\nRust 1.95 landed with faster incremental builds.\n"
        cu_hard = "Release Bot summary\n\nSee https://example.org/rust-195 — you should buy now!\n"
        lc_ok, ld_ok, *_ = lint("cust1", cu_ok)
        lc_nl, ld_nl, *_ = lint("cust1", cu_nolink)
        lc_hd, ld_hd, *_ = lint("cust1", cu_hard)
        # eject default switches report.kind -> custom; --keep-format preserves existing
        R("new", "ej1", "--title", "Eject Default", "--mode", "event")
        R("new", "ej2", "--title", "Eject Keep", "--mode", "scheduled", "--every-days", "1", "--profile", "reading-list")
        R("eject", "ej1", "--yes")
        R("eject", "ej2", "--yes", "--keep-format")
        cfg_ej1 = json.load(open(os.path.join(T, "ej1", "tracker.json")))
        cfg_ej2 = json.load(open(os.path.join(T, "ej2", "tracker.json")))
        # optional --affects on watch omits why-check and omits "Why it matters to them:" from description
        R("new", "noaff", "--title", "Civic Agendas", "--mode", "event", "--host", "child")
        R("opened", "noaff", "https://example.org/agenda")
        _, br_na, *_ = R("brief", "noaff")
        na_body = "Civic Agendas · alert\ntldr: Zoning hearing posted.\n\nwhat changed\n- City posted Tuesday agenda ([city](https://example.org/agenda))\n"
        lc_na, ld_na, *_ = lint("noaff", na_body, "--kind", "alert")
        check("v1.0.0 custom kind, eject (--keep-format), and optional --affects",
              c_cu == 0 and cfg_cu["affects_you"] == "" and cfg_cu["extensions"]["report"]["kind"] == "custom"
              and lc_ok == 0 and ld_ok["kind"] == "custom"
              and lc_nl == 3 and any("no source link" in p_ for p_ in ld_nl["problems"])
              and lc_hd == 3 and any("hard floor" in p_ for p_ in ld_hd["problems"])
              and cfg_ej1["extensions"]["report"]["kind"] == "custom"
              and cfg_ej2["extensions"]["report"]["kind"] == "reading-list"
              and "Why it matters to them:" not in br_na["description"] and lc_na == 0,
              f"cu=({lc_ok},{lc_nl},{lc_hd}) ej=({cfg_ej1.get('extensions')},{cfg_ej2.get('extensions')}) na=({lc_na},{ld_na})")

        # 5. reading-list require_note=false & generic status signal + companion_section
        R("new", "rl-bare", "--title", "Link Dump", "--mode", "scheduled", "--every-days", "1", "--profile", "reading-list")
        R("ext", "rl-bare", "set", "report.require_note=false")
        rl_bare = "- [Rust 1.95 release notes](https://example.org/rust)\n- [SQLite 3.50 changelog](https://example.org/sqlite)\n"
        lc_rl, ld_rl, *_ = lint("rl-bare", rl_bare)
        R("new", "statw", "--title", "Cloud Status", "--affects", "Production deploys", "--mode", "event")
        R("ext", "statw", "set", 'report.signal={"kind":"status","labels":["normal","degraded","outage"],"require_sources":true,"companion_section":"impact"}')
        R("opened", "statw", "https://status.example.org/inc/42")
        st_draft = (
            "Cloud Status · alert\n"
            "tldr: EU-West API elevated 5xx.\n\n"
            "what changed\n"
            "- Incident #42 opened for EU-West gateway ([status](https://status.example.org/inc/42))\n\n"
            "status: degraded, per [status](https://status.example.org/inc/42)\n\n"
            "impact\n"
            "- Elevated retries on EU-West webhook deliveries\n"
        )
        lc_st, ld_st, *_ = lint("statw", st_draft, "--kind", "alert")
        check("v1.0.0 reading-list require_note=false and generic status signal + companion_section",
              lc_rl == 0 and ld_rl["items"] == 2 and lc_st == 0 and ld_st["signal"] == "status",
              f"rl=({lc_rl},{ld_rl}) st=({lc_st},{ld_st})")

        # 6. Removed vertical types cleanly rejected + blocked auth headers on json rejected + relay 1.0.0 version gate
        rej_types = []
        for bad_t in ("sec_edgar", "price", "x_profiles"):
            c, d, *_ = R("ext", "gen", "add", "sources", json.dumps({"name": "bad", "type": bad_t}))
            rej_types.append((bad_t, c == 3 and "rss" in json.dumps(d) and "json" in json.dumps(d)))
        c_bh1, d_bh1, *_ = R("ext", "gen", "add", "sources", json.dumps({"name": "bh1", "type": "json", "url": "https://api.example.org/x", "headers": {"Authorization": "Bearer secret"}}))
        c_bh2, d_bh2, *_ = R("ext", "gen", "add", "sources", json.dumps({"name": "bh2", "type": "json", "url": "https://api.example.org/x", "headers": {"X-Api-Key": "secret"}}))

        # Version gate: pre-1.0.0 Tail Slap refuses url/json push apply with clear upgrade hint, while allowing rss
        os.makedirs(os.path.join(T, "_relay"), mode=0o700, exist_ok=True)
        kf = _w(os.path.join(T, "_relay", "admin.key"), "rk_" + "v" * 40); os.chmod(kf, 0o600)
        class _DummyRelay(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                _ = self.rfile.read(int(self.headers.get("content-length") or 0))
                raw = json.dumps({"ok": True}).encode()
                self.send_response(200); self.send_header("content-type", "application/json"); self.end_headers(); self.wfile.write(raw)
            def log_message(self, *a): pass
        rsrv = http.server.HTTPServer(("127.0.0.1", 0), _DummyRelay)
        threading.Thread(target=rsrv.serve_forever, daemon=True).start()
        try:
            rbase = f"http://127.0.0.1:{rsrv.server_port}"
            json.dump({"timezone": "Europe/London", "push": {"relay_url": rbase, "version": "0.7.2"}}, open(os.path.join(T, "_setup.json"), "w"))
            R("new", "vg", "--title", "VerGate", "--mode", "event")
            R("ext", "vg", "add", "sources", json.dumps({"name": "rel", "type": "json", "url": "https://api.example.org/releases", "push": {"every_min": 10}}))
            c_old, d_old, o_old, _ = R("relay", "vg", "apply")
            json.dump({"timezone": "Europe/London", "push": {"relay_url": rbase, "version": "1.0.0"}}, open(os.path.join(T, "_setup.json"), "w"))
            c_new, d_new, o_new, _ = R("relay", "vg", "apply")
            # relay show stamps explicit tz from _setup.json onto monitor.trigger
            R("new", "tztrig", "--title", "TZ Trig", "--mode", "event", "--monitor")
            R("set", "tztrig", 'monitor.id="monitor_tz1"', 'monitor.trigger={"hours":"9"}')
            _, d_tz, *_ = R("relay", "tztrig", "show")
        finally:
            rsrv.shutdown()
        check("v1.0.0 legacy types rejected, auth headers blocked, relay 1.0.0 version gate & explicit trigger tz",
              all(ok_ for _, ok_ in rej_types)
              and c_bh1 == 3 and "auth/secret header" in json.dumps(d_bh1)
              and c_bh2 == 3 and "auth/secret header" in json.dumps(d_bh2)
              and c_old != 0 and "1.0.0+" in o_old and c_new == 0 and d_new.get("ok") is True
              and d_tz["schedule"]["trigger"]["tz"] == "Europe/London",
              f"rej={rej_types} bh=({c_bh1},{c_bh2}) vg=({c_old}:{o_old},{c_new}) tz={d_tz.get('schedule')}")

        # 7. Timezone neutrality in xfilter.py (--tz Europe/London, Asia/Tokyo, default UTC) & tracker.py xfilter
        xf_f = _w(os.path.join(e.dir, "xf-tz.json"), json.dumps({
            "data": [{"id": "88001", "author_id": "u1", "created_at": "2026-12-10T15:00:00Z", "text": "Release posted", "public_metrics": {"like_count": 100}}],
            "includes": {"users": [{"id": "u1", "username": "devteam", "public_metrics": {"followers_count": 1000}}]}
        }))
        clean_env = {k: v for k, v in os.environ.items() if k not in ("TZ", "TRACKER_TZ")}
        r_utc = subprocess.run([sys.executable, XFILTER, xf_f, "--no-commit"], capture_output=True, text=True, env=clean_env)
        r_lon = subprocess.run([sys.executable, XFILTER, xf_f, "--tz", "Europe/London", "--no-commit"], capture_output=True, text=True, env=clean_env)
        r_tok = subprocess.run([sys.executable, XFILTER, xf_f, "--tz", "Asia/Tokyo", "--no-commit"], capture_output=True, text=True, env=clean_env)
        # Through tracker.py xfilter: uses _setup.json timezone (Europe/London)
        c_tx, _, o_tx, _ = R("xfilter", "gen", xf_f, "--query", "tzq")
        check("v1.0.0 xfilter.py --tz defaults to UTC and honors Europe/London, Asia/Tokyo, and _setup.json owner timezone",
              r_utc.returncode == 0 and "2026-12-10 15:00 UTC" in r_utc.stdout and " ET " not in r_utc.stdout
              and r_lon.returncode == 0 and "2026-12-10 15:00 GMT" in r_lon.stdout
              and r_tok.returncode == 0 and "2026-12-11 00:00 JST" in r_tok.stdout
              and c_tx == 0 and "2026-12-10 15:00 GMT" in o_tx,
              f"utc={r_utc.stdout!r} lon={r_lon.stdout!r} tok={r_tok.stdout!r} tx={o_tx!r}")

        # 8. v1.0.1 B1: non-string regex fields in ext sources return clean exit 3 validation error (no TypeError)
        c_b1_json, d_b1_json, _, err_b1_json = R("ext", "gen", "add", "sources", json.dumps({
            "name": "bad-ex", "type": "json", "url": "https://api.example.org/r", "exclude": ["canary", "beta"]
        }))
        c_b1_rss, d_b1_rss, _, err_b1_rss = R("ext", "gen", "add", "sources", json.dumps({
            "name": "bad-rss", "type": "rss", "url": "https://example.org/feed.xml", "match": ["v1"]
        }))
        c_b1_url, d_b1_url, _, err_b1_url = R("ext", "gen", "add", "sources", json.dumps({
            "name": "bad-url", "type": "url", "url": "https://example.org/page", "pattern": ["v1"]
        }))
        check("v1.0.1 B1: non-string regex fields in json/rss/url return exit 3 schema error with zero TypeError",
              c_b1_json == 3 and "Traceback" not in err_b1_json and "must be string" in json.dumps(d_b1_json)
              and c_b1_rss == 3 and "Traceback" not in err_b1_rss and "must be string" in json.dumps(d_b1_rss)
              and c_b1_url == 3 and "Traceback" not in err_b1_url and "must be string" in json.dumps(d_b1_url),
              f"json=({c_b1_json},{d_b1_json},{err_b1_json}) rss=({c_b1_rss},{d_b1_rss}) url=({c_b1_url},{d_b1_url})")

        # 9. v1.0.1 B3: eject --yes on a reading-list bot overwrites report.kind -> custom (while --keep-format keeps reading-list)
        R("new", "ej-rl", "--title", "Eject RL", "--mode", "scheduled", "--every-days", "1", "--profile", "reading-list")
        R("eject", "ej-rl", "--yes")
        cfg_ejrl = json.load(open(os.path.join(T, "ej-rl", "tracker.json")))
        check("v1.0.1 B3: eject --yes overwrites reading-list report.kind to custom",
              cfg_ejrl["profile"] == "custom" and cfg_ejrl["extensions"]["report"]["kind"] == "custom",
              cfg_ejrl.get("extensions"))

        # 10. v1.0.1 Snapshot Monitor support in tracker.py events (changed_output, previous_output, string + dict citations)
        snap_cli = _w(os.path.join(e.dir, "fake_snap_cli.py"), r'''#!/usr/bin/env python3
import json, sys
a = sys.argv[1:]
if a[:2] == ["monitor", "events"]:
    print(json.dumps({
        "events": [
            {
                "event_type": "snapshot",
                "event_id": "mevt_snap_001",
                "event_group_id": "mevtgrp_s1",
                "event_date": "2026-12-10",
                "previous_output": {"content": {"pro_price": "$20/mo"}},
                "changed_output": {
                    "content": {"pro_price": "$25/mo"},
                    "basis": [
                        {"confidence": "high", "citations": [
                            "https://example.org/pricing",
                            {"url": "https://example.org/blog/pricing", "title": "Pricing update", "excerpts": ["Pro plan is now $25/mo"]}
                        ]}
                    ]
                }
            },
            {"event_type": "completion", "timestamp": "2026-12-10T12:00:00Z"}
        ],
        "next_cursor": None
    }))
elif a[:2] == ["monitor", "get"]:
    print(json.dumps({"monitor_id": "monitor_snap1", "status": "active", "last_run_at": "2026-12-10T12:00:00Z"}))
else:
    print(json.dumps({"ok": True}))
''')
        os.chmod(snap_cli, 0o755)
        R("new", "snapw", "--title", "Pricing Snapshot", "--mode", "event", "--monitor")
        R("set", "snapw", 'monitor.id="monitor_snap1"', 'monitor.frequency="1d"')
        c_sn, d_sn, o_sn, err_sn = R("events", "snapw", extra={"PARALLEL_CLI": snap_cli})
        ev0 = (d_sn or {}).get("new_events", [{}])[0] if d_sn else {}
        check("v1.0.1 events parses Parallel snapshot monitors (changed_output, previous_output, string+dict citations)",
              c_sn == 0 and len((d_sn or {}).get("new_events", [])) == 1
              and ev0.get("event_type") == "snapshot"
              and "$25/mo" in (ev0.get("content") or "")
              and "$20/mo" in (ev0.get("previous_content") or "")
              and [ci["url"] for ci in ev0.get("citations", [])] == ["https://example.org/pricing", "https://example.org/blog/pricing"],
              f"rc={c_sn} out={o_sn} err={err_sn}")

        # 11. v1.0.2 ext rm sources prunes state.json + orphans ignores removed/disabled sources with >=3 errors
        R("new", "rmsrc", "--title", "Src Prune", "--mode", "scheduled", "--every-days", "1")
        R("ext", "rmsrc", "add", "sources", json.dumps({"name": "bad-bot", "type": "bot_fetch", "how": "test"}))
        R("ext", "rmsrc", "add", "sources", json.dumps({"name": "dis-bot", "type": "bot_fetch", "how": "test"}))
        for _ in range(3):
            R("source", "record", "rmsrc", "bad-bot", "--error", "boom")
            R("source", "record", "rmsrc", "dis-bot", "--error", "boom2")
        _, orp_before, *_ = R("orphans")
        R("ext", "rmsrc", "rm", "sources", "bad-bot")
        R("ext", "rmsrc", "add", "sources", json.dumps({"name": "dis-bot", "type": "bot_fetch", "how": "test", "enabled": False}))
        st_rm = json.load(open(os.path.join(T, "rmsrc", "state.json")))
        _, orp_after, *_ = R("orphans")
        check("v1.0.2 ext rm sources prunes state and orphans ignores removed/disabled failing sources",
              len([x for x in orp_before["source_errors"] if x["tracker"] == "rmsrc"]) == 2
              and "bad-bot" not in (st_rm.get("sources") or {})
              and len([x for x in orp_after["source_errors"] if x["tracker"] == "rmsrc"]) == 0,
              f"before={orp_before['source_errors']} st={st_rm.get('sources')} after={orp_after['source_errors']}")

        # 12. v1.0.2 log rejects multiline shell dumps & scrubs tokens; runlog collapses newlines to 1 line
        c_ml, _, o_ml, err_ml = R("log", "rmsrc", "line one\npython3 tracker.py mark rmsrc noise x")
        c_tok_log, *_ = R("log", "rmsrc", "checked with whsec_1234567890123456 ok")
        c_rl_nl, *_ = R("runlog", "rmsrc", "--kind", "sweep", "--result", "quiet", "--note", "note line1\nnote line2")
        log_txt = open(os.path.join(T, "rmsrc", "log.md")).read()
        log_lines = [ln for ln in log_txt.splitlines() if ln.strip()]
        check("v1.0.2 log rejects multiline text & scrubs secrets; runlog keeps log.md strictly one bullet per line",
              c_ml != 0 and "single line" in (o_ml + err_ml)
              and c_tok_log == 0 and "whsec_1234567890123456" not in log_txt
              and c_rl_nl == 0 and "note line1 note line2" in log_txt
              and all(ln.startswith("- ") for ln in log_lines),
              f"ml=({c_ml},{o_ml},{err_ml}) lines={log_lines}")
    finally:
        e.close()
