"""v1.0.3 offline tests: rss dedup_by + custom headers, push.urgent validation & mapping,
Tail Slap 1.0.2 fail-closed version gate, atomic 60-min report dup guard + dedup.allow
host/path boundaries + json threshold link_url auto-exemption, scoped & enabled-only
source run + atomic pending claims + metric claim preservation, coalesced pushlog sources,
and lint repeats on why-it-matters URLs. Run through tests/test_kit.py."""
import concurrent.futures, datetime as dt, http.server, json, os, threading


def _w(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)
    return path


def _atom_xml(entries):
    rows = []
    for eid, title, link in entries:
        rows.append(
            f"<entry><id>{eid}</id><title>{title}</title>"
            f'<link rel="alternate" type="text/html" href="{link}"/>'
            f"<updated>2026-12-10T12:00:00Z</updated><summary>{title}</summary></entry>"
        )
    return '<?xml version="1.0" encoding="utf-8"?><feed xmlns="http://www.w3.org/2005/Atom">' + "".join(rows) + "</feed>"


def run(check, Env, TK):
    e = Env()
    T = os.path.join(e.dir, "trackers")
    no_cli = {"PARALLEL_CLI": "/usr/bin/false"}
    R = lambda *a, extra=None: e.run(*a, extra={**no_cli, **(extra or {})})
    try:
        # ---- 1. Local HTTP fixture server for Atom feed (dedup_by + headers) and JSON metric ----
        srv_state = {
            "entries": [
                ("urn:notice:2026-001", "Quarterly Notice", "https://feeds.example.org/n/1"),
                ("urn:notice:2026-002", "Quarterly Notice", "https://feeds.example.org/n/2"),
            ],
            "uas": [],
            "metric": 100.0,
        }

        class _Srv(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                srv_state["uas"].append(self.headers.get("User-Agent"))
                if self.path == "/atom.xml":
                    raw = _atom_xml(srv_state["entries"]).encode()
                    self.send_response(200); self.send_header("content-type", "application/atom+xml"); self.end_headers(); self.wfile.write(raw)
                elif self.path == "/metric.json":
                    raw = json.dumps({"reading": {"val": srv_state["metric"]}}).encode()
                    self.send_response(200); self.send_header("content-type", "application/json"); self.end_headers(); self.wfile.write(raw)
                else:
                    self.send_response(404); self.end_headers()
            def do_POST(self):
                _ = self.rfile.read(int(self.headers.get("content-length") or 0))
                raw = json.dumps({"ok": True}).encode()
                self.send_response(200); self.send_header("content-type", "application/json"); self.end_headers(); self.wfile.write(raw)
            def log_message(self, *a): pass

        srv = http.server.HTTPServer(("127.0.0.1", 0), _Srv)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_port}"

        try:
            # ---- 1. dedup_by: "id" vs default "id_or_title" + custom non-secret headers ----
            R("new", "rel", "--title", "Release Watch", "--affects", "Track releases and incidents", "--mode", "event")
            c_id, _, *_ = R("ext", "rel", "add", "sources", json.dumps({
                "name": "notices-id", "type": "rss", "url": base + "/atom.xml",
                "headers": {"User-Agent": "ReleaseWatch/1.0 ops@example.org"},
                "dedup_by": "id", "first_run": "emit",
            }))
            c_def, _, *_ = R("ext", "rel", "add", "sources", json.dumps({
                "name": "notices-def", "type": "rss", "url": base + "/atom.xml",
                "first_run": "emit",
            }))
            _, d_id1, *_ = R("source", "run", "rel", "--name", "notices-id", "--force")
            _, d_def1, *_ = R("source", "run", "rel", "--name", "notices-def", "--force")
            srv_state["entries"].append(("urn:notice:2026-003", "Quarterly Notice", "https://feeds.example.org/n/3"))
            _, d_id2, *_ = R("source", "run", "rel", "--name", "notices-id", "--force")
            _, d_def2, *_ = R("source", "run", "rel", "--name", "notices-def", "--force")
            check("v1.0.3 rss dedup_by=id keeps distinct items with identical titles; default id_or_title suppresses duplicates; custom UA sent",
                  c_id == 0 and c_def == 0
                  and len(d_id1["new_events"]) == 2 and len(d_def1["new_events"]) == 1
                  and len(d_id2["new_events"]) == 1 and len(d_def2["new_events"]) == 0
                  and "ReleaseWatch/1.0 ops@example.org" in srv_state["uas"],
                  f"id1={len(d_id1['new_events'])} def1={len(d_def1['new_events'])} id2={len(d_id2['new_events'])} def2={len(d_def2['new_events'])} uas={srv_state['uas']}")

            # ---- 2. relay_sched mapping, ext_render, blocked headers, push.urgent & dedup_by validation ----
            R("new", "pol", "--title", "Poller Story", "--affects", "Track platform feeds", "--mode", "event")
            feed_src = {
                "name": "struct-feed", "type": "rss", "url": "https://feeds.example.org/structured.atom",
                "headers": {"User-Agent": "PollerStory/1.0 contact@example.org"},
                "dedup_by": "id",
                "push": {"every_min": 10, "min_gap_min": 120, "hours": "6-22", "urgent": r"outage|critical|release"},
            }
            c_pf, d_pf, *_ = R("ext", "pol", "add", "sources", json.dumps(feed_src))
            _, show_pol, *_ = R("relay", "pol", "show")
            _, ext_pol, *_ = R("ext", "pol", "show")
            P = {x["name"]: x for x in show_pol["schedule"]["pollers"]}
            check("v1.0.3 relay_sched maps rss headers + dedup_by + push.urgent onto feed poller; ext_render mentions dedup_by & urgent",
                  c_pf == 0 and P["struct-feed"]["kind"] == "feed"
                  and P["struct-feed"]["headers"]["User-Agent"] == "PollerStory/1.0 contact@example.org"
                  and P["struct-feed"]["dedup_by"] == "id"
                  and P["struct-feed"]["urgent"] == feed_src["push"]["urgent"]
                  and P["struct-feed"]["min_gap_min"] == 120 and P["struct-feed"]["hours"] == "6-22"
                  and "dedup_by id" in ext_pol["instructions"] and "urgent:" in ext_pol["instructions"],
                  f"P={P} ins={ext_pol.get('instructions')}")

            # Blocked auth/secret headers
            bad_hdrs = ["Authorization", "X-Automation-Key", "Private-Token", "X-Token", "X-Secret", "X-Api-Token", "X-Bearer-Token"]
            hdr_res = []
            for h in bad_hdrs:
                c_h, d_h, *_ = R("ext", "pol", "add", "sources", json.dumps({
                    "name": "bad-h", "type": "rss", "url": "https://feeds.example.org/f.xml", "headers": {h: "val"},
                }))
                hdr_res.append((h, c_h == 3 and "auth/secret header" in json.dumps(d_h)))
            # push.urgent rejected on url and json numeric threshold; allowed on json list
            c_uu, d_uu, *_ = R("ext", "pol", "add", "sources", json.dumps({
                "name": "bad-uu", "type": "url", "url": "https://status.example.org/", "push": {"every_min": 10, "urgent": "down"},
            }))
            c_ju, d_ju, *_ = R("ext", "pol", "add", "sources", json.dumps({
                "name": "bad-ju", "type": "json", "url": "https://api.example.org/m", "value_path": "v", "threshold_pct": 5,
                "push": {"every_min": 10, "urgent": "spike"},
            }))
            c_jl, _, *_ = R("ext", "pol", "add", "sources", json.dumps({
                "name": "ok-jl", "type": "json", "url": "https://api.example.org/items", "items_path": "items",
                "push": {"every_min": 10, "urgent": "critical"},
            }))
            # dedup_by rejected on non-rss and invalid enum on rss
            c_dj, d_dj, *_ = R("ext", "pol", "add", "sources", json.dumps({
                "name": "bad-dj", "type": "json", "url": "https://api.example.org/items", "dedup_by": "id",
            }))
            c_de, d_de, *_ = R("ext", "pol", "add", "sources", json.dumps({
                "name": "bad-de", "type": "rss", "url": "https://feeds.example.org/a.xml", "dedup_by": "title",
            }))
            check("v1.0.3 ext validation rejects auth headers, push.urgent on url/json-threshold, and invalid dedup_by",
                  all(ok for _, ok in hdr_res)
                  and c_uu == 3 and "push.urgent" in json.dumps(d_uu)
                  and c_ju == 3 and "push.urgent" in json.dumps(d_ju)
                  and c_jl == 0
                  and c_dj == 3 and "dedup_by" in json.dumps(d_dj)
                  and c_de == 3 and "dedup_by" in json.dumps(d_de),
                  f"hdr={hdr_res} uu=({c_uu},{d_uu}) ju=({c_ju},{d_ju}) jl={c_jl} dj=({c_dj},{d_dj}) de=({c_de},{d_de})")

            # ---- 3. Worker 1.0.2 fail-closed version gate (1.0.1, missing version, dedup_by-only, 1.0.2 ok) ----
            os.makedirs(os.path.join(T, "_relay"), mode=0o700, exist_ok=True)
            kf = _w(os.path.join(T, "_relay", "admin.key"), "rk_" + "v" * 40); os.chmod(kf, 0o600)
            json.dump({"timezone": "UTC", "push": {"relay_url": base, "version": "1.0.1"}}, open(os.path.join(T, "_setup.json"), "w"))
            c_v101, _, o_v101, _ = R("relay", "pol", "apply")
            json.dump({"timezone": "UTC", "push": {"relay_url": base}}, open(os.path.join(T, "_setup.json"), "w"))
            c_vmiss, _, o_vmiss, _ = R("relay", "pol", "apply")
            # Also verify dedup_by-only feed poller trips 1.0.2 gate
            R("new", "pol-db", "--title", "Dedup Gate", "--mode", "event")
            R("ext", "pol-db", "add", "sources", json.dumps({
                "name": "db-only", "type": "rss", "url": "https://feeds.example.org/db.atom",
                "dedup_by": "id", "push": {"every_min": 10},
            }))
            c_dbmiss, _, o_dbmiss, _ = R("relay", "pol-db", "apply")
            json.dump({"timezone": "UTC", "push": {"relay_url": base, "version": "1.0.2"}}, open(os.path.join(T, "_setup.json"), "w"))
            c_v102, d_v102, *_ = R("relay", "pol", "apply")
            c_db102, d_db102, *_ = R("relay", "pol-db", "apply")
            check("v1.0.3 Tail Slap 1.0.2 version gate fails closed on 1.0.1 & missing push.version (including dedup_by), passes on 1.0.2",
                  c_v101 != 0 and "1.0.2+" in o_v101
                  and c_vmiss != 0 and "1.0.2+" in o_vmiss
                  and c_dbmiss != 0 and "1.0.2+" in o_dbmiss
                  and c_v102 == 0 and (d_v102 or {}).get("ok") is True
                  and c_db102 == 0 and (d_db102 or {}).get("ok") is True,
                  f"101=({c_v101},{o_v101}) miss=({c_vmiss},{o_vmiss}) dbmiss=({c_dbmiss},{o_dbmiss}) 102=({c_v102},{c_db102})")

            # ---- 4. 60-min hard dup guard, 3-day advisory lint, --allow-repeat, dedup.allow validation & boundaries, threshold link_url ----
            R("new", "dup", "--title", "Dup Guard Story", "--affects", "Track releases", "--mode", "event")
            u_main = "https://docs.example.org/release/42"
            R("opened", "dup", u_main)
            alert_body = (
                "Dup Guard Story · alert\n"
                "tldr: Release 42 published.\n\n"
                "what changed\n"
                f"- Release 42 posted ([notes]({u_main}))\n\n"
                "why it matters to you: affects deployment schedules.\n"
            )
            f1 = _w(os.path.join(e.dir, "dup1.md"), alert_body)
            f2 = _w(os.path.join(e.dir, "dup2.md"), alert_body)
            c_r1, _, *_ = R("report", "dup", f1, "--kind", "alert", "--strict")
            c_r2, d_r2, *_ = R("report", "dup", f2, "--kind", "alert", "--strict")
            reps_before = len(os.listdir(os.path.join(T, "dup", "reports")))
            c_r3, _, *_ = R("report", "dup", f2, "--kind", "alert", "--strict", "--allow-repeat")

            # Backdate sent.jsonl & state.json alert_links to 90 min ago (>60m hard guard, <3d advisory lint)
            t90 = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=90)).isoformat(timespec="minutes")
            sp = os.path.join(T, "dup", "sent.jsonl")
            rows = [json.loads(line) for line in open(sp) if line.strip()]
            for row in rows: row["at"] = t90
            _w(sp, "\n".join(json.dumps(r) for r in rows) + "\n")
            stp = os.path.join(T, "dup", "state.json"); stj = json.load(open(stp))
            for al in stj.get("alert_links") or []: al["at"] = t90
            json.dump(stj, open(stp, "w"))
            c_lint90, d_lint90, *_ = R("lint", "dup", f2, "--kind", "alert")
            # Test default 60m guard directly (without setting dedup.alert_guard_min), plus custom 120m and sub-minute 0.5m guard precision
            c_r90_default, _, *_ = R("report", "dup", f2, "--kind", "alert", "--strict")
            # Now f2 was just sent at second-precision; a 0.5-minute guard must still block an immediate repeat!
            c_bad_gm, *_ = R("set", "dup", "dedup.alert_guard_min=0")
            c_bad_gm2, *_ = R("set", "dup", "dedup.alert_guard_min=true")
            c_bad_nan, *_ = R("set", "dup", "dedup.alert_guard_min=NaN")
            c_bad_inf, *_ = R("set", "dup", "dedup.own_days=Infinity")
            c_bad_whole, *_ = R("set", "dup", 'dedup={"allow":"bad"}')
            c_bad_sf, *_ = R("set", "dup", 'dedup={"sent_file":123}')
            c_bad_sub, *_ = R("set", "dup", "dedup.own_days.extra=3")
            R("set", "dup", "dedup.alert_guard_min=0.5")
            c_r_sub, _, *_ = R("report", "dup", f2, "--kind", "alert", "--strict")
            # Backdate again to 90m ago and confirm alert_guard_min=120 blocks it
            rows = [json.loads(line) for line in open(sp) if line.strip()]
            for row in rows: row["at"] = t90
            _w(sp, "\n".join(json.dumps(r) for r in rows) + "\n")
            stj = json.load(open(stp))
            for al in stj.get("alert_links") or []: al["at"] = t90
            json.dump(stj, open(stp, "w"))
            R("set", "dup", "dedup.alert_guard_min=120")
            c_r120, d_r120, *_ = R("report", "dup", f2, "--kind", "alert", "--strict")
            R("set", "dup", "dedup.alert_guard_min=60")
            check("v1.0.3 60-min hard dup guard blocks within 60m (and 0.5m second-accurate), allows >60m by default while advisory lint still flags <3d, rejects NaN/Inf/bad dedup dict",
                  c_r1 == 0 and c_r2 == 3 and "duplicate alert" in json.dumps(d_r2) and reps_before == 1 and c_r3 == 0
                  and c_lint90 == 0 and len(d_lint90.get("repeats") or []) == 1
                  and c_r90_default == 0 and c_r_sub == 3
                  and c_bad_gm != 0 and c_bad_gm2 != 0 and c_bad_nan != 0 and c_bad_inf != 0 and c_bad_whole != 0 and c_bad_sf != 0 and c_bad_sub != 0
                  and c_r120 == 3,
                  f"r=({c_r1},{c_r2},cnt={reps_before},{c_r3}) l90=({c_lint90},{d_lint90}) def90={c_r90_default} sub={c_r_sub} bad=({c_bad_gm},{c_bad_gm2},{c_bad_nan},{c_bad_inf},{c_bad_whole},{c_bad_sf},{c_bad_sub}) r120={c_r120}")

            # dedup.allow validation + host/path boundary + auto-exempt json threshold link_url + no hardcoded quote exemptions
            c_allow_str, *_ = R("set", "dup", 'dedup.allow="status.example.org"')
            c_allow_empty, *_ = R("set", "dup", 'dedup.allow=[""]')
            c_allow_ok, *_ = R("set", "dup", 'dedup.allow=["status.example.org/metrics","https://dash.example.org/live"]')
            R("ext", "dup", "add", "sources", json.dumps({
                "name": "cpu-metric", "type": "json", "url": base + "/metric.json",
                "value_path": "reading.val", "threshold_pct": 5, "link_url": "https://telemetry.example.org/cpu",
            }))

            def _try_twice(tag, url):
                R("opened", "dup", url)
                bd = f"Dup Guard Story · alert\ntldr: Update {tag}.\n\nwhat changed\n- Metric {tag} ([src]({url}))\n\nwhy it matters to you: affects ops.\n"
                fp = _w(os.path.join(e.dir, f"allow-{tag}.md"), bd)
                c1_, *_ = R("report", "dup", fp, "--kind", "alert", "--strict")
                c2_, *_ = R("report", "dup", fp, "--kind", "alert", "--strict")
                return c1_, c2_

            ok_host_path = _try_twice("hp", "https://status.example.org/metrics")
            ok_sub_path = _try_twice("sub", "https://sub.status.example.org/metrics/cpu")
            blk_path_pfx = _try_twice("pfx", "https://status.example.org/metrics2")
            blk_spoof = _try_twice("spoof", "https://evil.example.net/status.example.org/metrics")
            blk_qspoof = _try_twice("qspoof", "https://evil.example.net/?ref=https://status.example.org/metrics")
            blk_uspoof = _try_twice("uspoof", "https://evil.example.net/?url=https://status.example.org/metrics/spoof-target")
            blk_trav = _try_twice("trav", "https://status.example.org/metrics/../outside")
            blk_pct_trav = _try_twice("pcttrav", "https://status.example.org/metrics/%2e%2e/outside2")
            blk_host_pfx = _try_twice("hostpfx", "https://notstatus.example.org/metrics")
            ok_scheme = _try_twice("sch", "https://dash.example.org/live/1")
            blk_scheme_sub = _try_twice("schsub", "https://sub.dash.example.org/live/1")
            ok_metric = _try_twice("metric", "https://telemetry.example.org/cpu")
            blk_metric_u = _try_twice("metricu", "https://telemetry.example.org/other?u=https://telemetry.example.org/cpu/sub")
            blk_yf = _try_twice("yf", "https://finance.yahoo.com/quote/ACME")
            blk_gf = _try_twice("gf", "https://www.google.com/finance/quote/ACME")
            check("v1.0.3 dedup.allow validates list, enforces host/path boundaries (blocking ?url= spoof & .. / %2e%2e traversal), auto-exempts json threshold link_url, drops hardcoded quote exemptions",
                  c_allow_str != 0 and c_allow_empty != 0 and c_allow_ok == 0
                  and ok_host_path == (0, 0) and ok_sub_path == (0, 0)
                  and blk_path_pfx == (0, 3) and blk_spoof == (0, 3) and blk_qspoof == (0, 3) and blk_uspoof == (0, 3) and blk_trav == (0, 3) and blk_pct_trav == (0, 3) and blk_host_pfx == (0, 3)
                  and ok_scheme == (0, 0) and blk_scheme_sub == (0, 3)
                  and ok_metric == (0, 0) and blk_metric_u == (0, 3)
                  and blk_yf == (0, 3) and blk_gf == (0, 3),
                  f"set=({c_allow_str},{c_allow_empty},{c_allow_ok}) hp={ok_host_path} sub={ok_sub_path} pfx={blk_path_pfx} spoof={blk_spoof} uspoof={blk_uspoof} trav={blk_trav} pct={blk_pct_trav} hostpfx={blk_host_pfx} sch={ok_scheme} schsub={blk_scheme_sub} met={ok_metric} metu={blk_metric_u} yf={blk_yf} gf={blk_gf}")

            # ---- 5. Concurrent cmd_report race: exactly 1 succeeds, 1 exits 3, 1 file, 1 sent.jsonl row ----
            R("new", "race", "--title", "Race Story", "--affects", "Concurrency safety", "--mode", "event")
            u_race = "https://docs.example.org/race/1"
            R("opened", "race", u_race)
            rf = _w(os.path.join(e.dir, "race.md"), (
                "Race Story · alert\ntldr: Concurrent event.\n\nwhat changed\n"
                f"- Event landed ([src]({u_race}))\n\nwhy it matters to you: affects ops.\n"
            ))
            bar = threading.Barrier(2)
            def _run_race():
                bar.wait()
                return R("report", "race", rf, "--kind", "alert", "--strict")[0]
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
                rcs = sorted(f.result() for f in [ex.submit(_run_race), ex.submit(_run_race)])
            r_files = os.listdir(os.path.join(T, "race", "reports"))
            r_sent = [l for l in open(os.path.join(T, "race", "sent.jsonl")) if l.strip()]
            check("v1.0.3 concurrent report race is atomic: 1 succeeds, 1 exits 3, 1 archived file, 1 sent.jsonl row",
                  rcs == [0, 3] and len(r_files) == 1 and len(r_sent) == 1,
                  f"rcs={rcs} files={r_files} sent={len(r_sent)}")

            # ---- 6. source run: disabled skip on --force, source record birth-claim, multi-name scoped claims, 50-item claim cap, metric claim preservation ----
            R("new", "srcw", "--title", "Source Claims", "--mode", "event")
            R("ext", "srcw", "add", "sources", json.dumps({"name": "dis-kit", "type": "rss", "url": base + "/atom.xml", "enabled": False, "first_run": "emit"}))
            R("ext", "srcw", "add", "sources", json.dumps({"name": "dis-bot", "type": "bot_fetch", "how": "test", "enabled": False, "first_run": "emit"}))
            R("ext", "srcw", "add", "sources", json.dumps({"name": "sa", "type": "bot_fetch", "how": "test", "first_run": "emit"}))
            R("ext", "srcw", "add", "sources", json.dumps({"name": "sb", "type": "bot_fetch", "how": "test", "first_run": "emit"}))
            R("ext", "srcw", "add", "sources", json.dumps({"name": "sc", "type": "bot_fetch", "how": "test", "first_run": "emit"}))
            c_dis, d_dis, *_ = R("source", "run", "srcw", "--force")
            sk_map = {x["name"]: x["why"] for x in d_dis.get("skipped") or []}
            bot_names = {x["name"] for x in d_dis.get("bot_sources_due") or []}
            # source record births already-claimed items -> immediate source run returns still_pending == []
            R("source", "record", "srcw", "dis-bot", json.dumps([{"id": "d1", "title": "Disabled 1", "url": "https://example.org/d1"}]))
            R("source", "record", "srcw", "sa", json.dumps([{"id": "a1", "title": "Alpha 1", "url": "https://example.org/a1"}]))
            R("source", "record", "srcw", "sb", json.dumps([{"id": "b1", "title": "Beta 1", "url": "https://example.org/b1"}]))
            R("source", "record", "srcw", "sc", json.dumps([{"id": "c1", "title": "Gamma 1", "url": "https://example.org/c1"}]))
            _, d_imm, *_ = R("source", "run", "srcw", "--force")
            # Expire claims on all items, then run --name sa,sb --force -> claims only sa & sb, leaves sc unclaimed; disabled source never surfaces!
            st_p = os.path.join(T, "srcw", "state.json"); sj = json.load(open(st_p))
            past_iso = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=20)).isoformat(timespec="seconds")
            for k_ in sj.get("pending_info") or {}:
                sj["pending_info"][k_]["claim_until"] = past_iso
            json.dump(sj, open(st_p, "w"))
            _, d_ab, *_ = R("source", "run", "srcw", "--name", "sa,sb", "--force")
            ab_srcs = sorted({x["source"] for x in d_ab.get("still_pending") or []})
            ab_claims_fresh = all(x.get("claim_until") == d_ab.get("claim_until") for x in d_ab.get("still_pending") or [])
            _, d_c, *_ = R("source", "run", "srcw", "--force")
            c_srcs = sorted({x["source"] for x in d_c.get("still_pending") or []})
            # Also verify repeatable --name sa --name sb
            sj2 = json.load(open(st_p))
            for k_ in sj2.get("pending_info") or {}:
                sj2["pending_info"][k_]["claim_until"] = past_iso
            json.dump(sj2, open(st_p, "w"))
            _, d_rep, *_ = R("source", "run", "srcw", "--name", "sa", "--name", "sb", "--force")
            rep_srcs = sorted({x["source"] for x in d_rep.get("still_pending") or []})
            check("v1.0.3 source run --force skips disabled sources (incl. pending), source record births claimed items, multi-name --name scopes still_pending claims",
                  c_dis == 0 and sk_map.get("dis-kit") == "disabled" and sk_map.get("dis-bot") == "disabled"
                  and "dis-bot" not in bot_names and d_dis["new_events"] == []
                  and d_imm["still_pending"] == []
                  and ab_srcs == ["sa", "sb"] and ab_claims_fresh and c_srcs == ["sc"] and rep_srcs == ["sa", "sb"],
                  f"sk={sk_map} imm={d_imm['still_pending']} ab={ab_srcs} fresh={ab_claims_fresh} c={c_srcs} rep={rep_srcs}")

            # 55 unclaimed pending items: Run 1 claims only returned 50; Run 2 gets remaining 5; Run 3 does not rewrite state.json
            R("new", "cap55", "--title", "Cap 55", "--mode", "event")
            R("ext", "cap55", "add", "sources", json.dumps({"name": "bulk", "type": "bot_fetch", "how": "test", "first_run": "emit"}))
            R("source", "record", "cap55", "bulk", json.dumps([{"id": f"i{k}", "title": f"Item {k}", "url": f"https://example.org/i/{k}"} for k in range(55)]))
            st55 = os.path.join(T, "cap55", "state.json"); s55 = json.load(open(st55))
            for k_ in s55.get("pending_info") or {}:
                s55["pending_info"][k_]["claim_until"] = past_iso
            json.dump(s55, open(st55, "w"))
            _, d_50, *_ = R("source", "run", "cap55", "--name", "bulk", "--force")
            _, d_5, *_ = R("source", "run", "cap55", "--name", "bulk", "--force")
            mt_before = os.stat(st55).st_mtime_ns
            _, d_0, *_ = R("source", "run", "cap55", "--name", "bulk", "--force")
            mt_after = os.stat(st55).st_mtime_ns
            check("v1.0.3 still_pending slices 50 before claiming (leaves 5 for next run) and skips state.json write when nothing newly claimed",
                  len(d_50["still_pending"]) == 50 and d_50.get("still_pending_total") == 55 and d_50["claimed"] == 50
                  and len(d_5["still_pending"]) == 5 and d_5["claimed"] == 5
                  and d_0["still_pending"] == [] and d_0["claimed"] == 0 and mt_before == mt_after,
                  f"r1=({len(d_50['still_pending'])},{d_50.get('still_pending_total')},{d_50['claimed']}) r2=({len(d_5['still_pending'])},{d_5['claimed']}) r3=({len(d_0['still_pending'])},{mt_before == mt_after})")

            # metric_record preserves active claim instead of wiping/replacing it
            R("new", "met", "--title", "Metric Claim", "--mode", "event")
            R("ext", "met", "add", "sources", json.dumps({
                "name": "m1", "type": "json", "url": base + "/metric.json",
                "value_path": "reading.val", "threshold_pct": 5, "label": "Load", "link_url": "https://dash.example.org/load",
            }))
            srv_state["metric"] = 100.0
            _, dm0, *_ = R("source", "run", "met", "--name", "m1", "--force")
            srv_state["metric"] = 120.0
            _, dm1, *_ = R("source", "run", "met", "--name", "m1", "--force")
            ev1_id = dm1["new_events"][0]["event_id"] if dm1["new_events"] else None
            srv_state["metric"] = 135.0
            _, dm2, *_ = R("source", "run", "met", "--name", "m1", "--force")
            sm_mid = json.load(open(os.path.join(T, "met", "state.json")))
            # Expire claim on ev1 -> next run replaces it with ev2
            sm_mid["pending_info"][ev1_id]["claim_until"] = past_iso
            json.dump(sm_mid, open(os.path.join(T, "met", "state.json"), "w"))
            srv_state["metric"] = 140.0
            _, dm3, *_ = R("source", "run", "met", "--name", "m1", "--force")
            ev2_id = dm3["new_events"][0]["event_id"] if dm3["new_events"] else None
            check("v1.0.3 metric_record preserves active leased event (updates last_value without wiping) and replaces once claim expires",
                  dm0["baselined"] == {"m1": 1} and ev1_id is not None
                  and dm2["new_events"] == [] and ev1_id in sm_mid["pending"] and sm_mid["sources"]["m1"]["last_value"] == 135.0
                  and ev2_id is not None and ev2_id != ev1_id,
                  f"dm0={dm0['baselined']} ev1={ev1_id} dm2={dm2['new_events']} mid={sm_mid.get('pending')} ev2={ev2_id}")

            # ---- 7. cmd_pushlog logs bounded validated sources[] on coalesced source.new ----
            big_sources = [{"name": f"s{i}", "kind": "feed", "count": i + 1, "content": "untrusted"} for i in range(10)]
            big_sources.insert(1, {"name": "bad-bool", "kind": "feed", "count": True})
            big_sources.insert(2, "not-a-dict")
            pl_body = json.dumps({"type": "source.new", "tracker": "pol", "source": "s0", "kind": "feed", "count": 1, "sources": big_sources})
            c_pl, d_pl, *_ = R("pushlog", "--body", pl_body)
            logged_srcs = (d_pl or {}).get("logged", {}).get("sources") or []
            check("v1.0.3 pushlog copies bounded (<=8) validated sources[] on coalesced source.new without untrusted fields",
                  c_pl == 0 and len(logged_srcs) == 8
                  and all(set(x.keys()) == {"name", "kind", "count"} for x in logged_srcs)
                  and all(x["name"] != "bad-bool" for x in logged_srcs),
                  f"pl=({c_pl},{d_pl})")

            # ---- 8. lint repeats() catches already-sent inline URL on 'why it matters to you:' line ----
            R("new", "whyrep", "--title", "Why Repeat", "--affects", "Track advisories", "--mode", "event")
            u_old = "https://docs.example.org/advisory/99"
            u_new = "https://docs.example.org/advisory/100"
            R("opened", "whyrep", u_old, u_new)
            w1 = _w(os.path.join(e.dir, "why1.md"), (
                "Why Repeat · alert\ntldr: Advisory 99 posted.\n\nwhat changed\n"
                f"- Advisory 99 published ([doc]({u_old}))\n\nwhy it matters to you: affects builds.\n"
            ))
            R("report", "whyrep", w1, "--kind", "alert", "--strict")
            w2 = _w(os.path.join(e.dir, "why2.md"), (
                "Why Repeat · alert\ntldr: Advisory 100 posted.\n\nwhat changed\n"
                f"- Advisory 100 published ([doc]({u_new}))\n\n"
                f"why it matters to you: follows up on [advisory 99]({u_old}).\n"
            ))
            c_wl, d_wl, *_ = R("lint", "whyrep", w2, "--kind", "alert")
            check("v1.0.3 lint repeats() catches already-sent inline URL on 'why it matters to you:' line",
                  c_wl == 0 and any("why it matters" in r.get("line", "").lower() for r in (d_wl.get("repeats") or [])),
                  f"wl=({c_wl},{d_wl})")
        finally:
            srv.shutdown()
    finally:
        e.close()
