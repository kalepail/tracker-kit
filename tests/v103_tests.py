"""v1.0.3 offline tests: feed headers (SEC EDGAR atom), push.urgent mapping,
report duplicate guard + --allow-repeat, pending claim for concurrent wakes,
and Tail Slap 1.0.2 version gate. Run through tests/test_kit.py."""
import http.server, json, os, threading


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
        R("new", "nv", "--title", "NVDA Watch", "--affects", "Filings and guidance", "--mode", "event")

        # 1. SEC EDGAR via rss + headers User-Agent + match/exclude + push (mapped to feed poller)
        edgar = {
            "name": "sec-edgar",
            "type": "rss",
            "url": "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0001045810&type=&dateb=&owner=include&count=10&output=atom",
            "headers": {"User-Agent": "NVDA Watch contact@example.com"},
            "match": r"\b(10-K|10-Q|8-K|NT 10-Q|NT 10-K|DEF 14A|SC 13D)\b",
            "exclude": r"\bForm 4\b",
            "every": "1h",
            "push": {"every_min": 10},
            "note": "Relay push for realtime; omit or disable any local command fallback that also alerts the same CIK",
        }
        c1, d1, *_ = R("ext", "nv", "add", "sources", json.dumps(edgar))
        news = {
            "name": "news", "type": "rss", "url": "https://feeds.example.org/nvda",
            "match": r"nvidia|nvda", "push": {"every_min": 10, "min_gap_min": 120, "hours": "6-22",
                                              "urgent": r"10-Q|8-K|guidance|resign|CEO|M&A|halt"},
        }
        c2, d2, *_ = R("ext", "nv", "add", "sources", json.dumps(news))
        _, show, *_ = R("relay", "nv", "show")
        P = {x["name"]: x for x in show["schedule"]["pollers"]}
        check("v1.0.3 relay_sched maps rss headers + push.urgent onto feed pollers",
              c1 == 0 and c2 == 0
              and P["sec-edgar"]["kind"] == "feed"
              and P["sec-edgar"]["headers"]["User-Agent"] == "NVDA Watch contact@example.com"
              and P["news"]["urgent"] == news["push"]["urgent"]
              and P["news"]["min_gap_min"] == 120 and P["news"]["hours"] == "6-22",
              f"p={P}")

        # Auth headers still blocked on rss
        c_bad, d_bad, *_ = R("ext", "nv", "add", "sources", json.dumps({
            "name": "bad", "type": "rss", "url": "https://example.org/f.xml",
            "headers": {"Authorization": "Bearer x"},
        }))
        check("v1.0.3 rss rejects auth headers like json",
              c_bad == 3 and "auth/secret header" in json.dumps(d_bad), d_bad)

        # 2. Version gate: feed headers / urgent need Worker 1.0.2+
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
            json.dump({"timezone": "America/New_York", "push": {"relay_url": rbase, "version": "1.0.1"}}, open(os.path.join(T, "_setup.json"), "w"))
            c_old, d_old, o_old, _ = R("relay", "nv", "apply")
            json.dump({"timezone": "America/New_York", "push": {"relay_url": rbase, "version": "1.0.2"}}, open(os.path.join(T, "_setup.json"), "w"))
            c_new, d_new, o_new, _ = R("relay", "nv", "apply")
        finally:
            rsrv.shutdown()
        check("v1.0.3 Tail Slap 1.0.2 version gate for feed headers / push.urgent",
              c_old != 0 and "1.0.2+" in o_old and c_new == 0 and d_new.get("ok") is True,
              f"old=({c_old},{o_old}) new=({c_new},{d_new})")

        # 3. Duplicate alert guard in report
        R("opened", "nv", "https://www.sec.gov/Archives/edgar/data/1045810/000104581026000101/nvda-20261025.htm")
        body = (
            "NVDA Watch · alert\n"
            "tldr: 10-Q filed.\n\n"
            "what changed\n"
            "- NVIDIA filed its 10-Q ([filing](https://www.sec.gov/Archives/edgar/data/1045810/000104581026000101/nvda-20261025.htm))\n\n"
            "why it matters to you: affects filings and guidance.\n"
        )
        draft = _w(os.path.join(e.dir, "alert-103.md"), body)
        c_r1, d_r1, *_ = R("report", "nv", draft, "--kind", "alert", "--strict")
        draft2 = _w(os.path.join(e.dir, "alert-103b.md"), body)
        c_r2, d_r2, *_ = R("report", "nv", draft2, "--kind", "alert", "--strict")
        c_r3, d_r3, *_ = R("report", "nv", draft2, "--kind", "alert", "--strict", "--allow-repeat")
        # Yahoo quote pages are allowed to repeat
        R("opened", "nv", "https://finance.yahoo.com/quote/NVDA")
        qbody = (
            "NVDA Watch · alert\n"
            "tldr: Price move.\n\n"
            "what changed\n"
            "- NVDA at $130 ([quote](https://finance.yahoo.com/quote/NVDA))\n\n"
            "why it matters to you: affects filings and guidance.\n"
        )
        qd1 = _w(os.path.join(e.dir, "quote1.md"), qbody)
        qd2 = _w(os.path.join(e.dir, "quote2.md"), qbody)
        c_q1, _, *_ = R("report", "nv", qd1, "--kind", "alert", "--strict")
        c_q2, _, *_ = R("report", "nv", qd2, "--kind", "alert", "--strict")
        check("v1.0.3 report blocks duplicate alert links; --allow-repeat and quote pages exempt",
              c_r1 == 0 and c_r2 == 3 and "duplicate alert" in json.dumps(d_r2)
              and c_r3 == 0 and c_q1 == 0 and c_q2 == 0,
              f"r=({c_r1},{c_r2},{d_r2},{c_r3}) q=({c_q1},{c_q2})")

        # 4. Pending claim: second source run hides items claimed by the first
        R("new", "cl", "--title", "Claim Story", "--mode", "event")
        R("ext", "cl", "add", "sources", json.dumps({"name": "rel", "type": "bot_fetch", "how": "test", "every": "1h", "first_run": "emit"}))
        items = json.dumps([{"id": "r1", "title": "Release one", "url": "https://example.org/r1"}])
        R("source", "record", "cl", "rel", items)
        c_a, d_a, *_ = R("source", "run", "cl", "--force")
        still1 = d_a.get("still_pending") or []
        claimed1 = d_a.get("claimed") or 0
        c_b, d_b, *_ = R("source", "run", "cl", "--force")
        still2 = d_b.get("still_pending") or []
        check("v1.0.3 pending claim hides items from a concurrent source run for ~10 minutes",
              claimed1 >= 1 and any(x.get("event_id", "").startswith("src:rel:") for x in still1)
              and still2 == [],
              f"a={d_a} b={d_b}")

        # 5. Double-count guidance: declaring both push EDGAR and a local fallback without push is allowed;
        #    applying push on both would be the mistake — document via note field acceptance above.
        check("v1.0.3 EDGAR story shape accepted (rss+headers+push; local fallback is a separate command without push)",
              "sec-edgar" in json.dumps(json.load(open(os.path.join(T, "nv", "tracker.json")))),
              "ok")

    finally:
        e.close()
