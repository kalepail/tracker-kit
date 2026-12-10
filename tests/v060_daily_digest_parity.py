"""v0.6.x reading-list enrollment & parity proof harness. Run through tests/test_kit.py.

Proves a monitor-free curated reading-list bot enrolls onto tracker-kit with ZERO Parallel monitors,
passes grouped / ungrouped / colon-separated / numbered reading-list fixtures, enforces the reading-list
quality floor & hard floor, isolates shadow writes automatically before cutover, performs asymmetric
opt-in cross-bot dedup (web URLs, Bing redirects, X status IDs, 30-day own retention), preserves
## Owner feedback in interests.md, survives kit upgrades with bot-owned scripts/, clears `due` on quiet
days, and unenrolls cleanly without deleting the bot, its old routines, or its workspace history.
"""
import datetime as dt, json, os, subprocess, sys, tarfile

def _w(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f: f.write(text)
    return path

# Synthetic grouped reading list (13 items, 3 bold topic buckets, 9 X links + 4 web links)
DIGEST_GROUPED = """**cryptography / systems**
- [joint labs publish post-quantum curve transition note](https://example.org/news/pq-transition-note) — backs the timeline for migrating signing keys to NIST ML-DSA
- [protocol roadmap proposes June mini-fork for lean proofs](https://x.com/alice_proto/status/9000000000000000001) — useful benchmark alongside other L1 post-quantum timelines
- [testnet explorer reports block height stall at 699](https://x.com/bob_chain/status/9000000000000000002) — sealing the next checkpoint requires five distinct validators
- [browser extension adds post-quantum TLS indicator](https://x.com/carol_net/status/9000000000000000003) — consumer-facing visibility for hybrid key exchange rollout
- [merkle tree certificates walkthrough for modern TLS](https://x.com/dave_tls/status/9000000000000000004) — clear breakdown of certificate size savings under PQ signatures

**agents / tooling**
- [terminal multiplexer adds Lua hooks and policy guards](https://x.com/erin_term/status/9000000000000000005) — directly relevant to the scripted workspace layout you tested
- [multiplayer agent workflow cuts refactor wall-clock time](https://x.com/frank_dev/status/9000000000000000006) — concrete case study on parallel subagent coordination
- [open agent patterns handbook launches with free modules](https://example.org/blog/open-agent-patterns-handbook) — clean reference patterns for multi-bot fleets
- [PR capture plugin attaches short demo clips automatically](https://x.com/grace_cli/status/9000000000000000007) — strong idea to borrow for automated review summaries
- [security ops team details approval gates for autonomous triage](https://example.org/blog/security-ops-approval-gates) — practical write-up of bounded permissions in production
- [SDK exposes model capability metadata straight from providers](https://x.com/henry_sdk/status/9000000000000000008) — cuts down hand-maintained model tables
- [harness benchmark compares editor agent latency and UX](https://x.com/iris_ide/status/9000000000000000009) — good snapshot of where local coding harnesses are heading

**semiconductors**
- [supply-chain hearing surfaces older export-compliance terms](https://example.org/news/export-compliance-hearing) — regulatory headline worth tracking for chip supply
"""

# Synthetic ungrouped reading list (7 items, no topic headers)
DIGEST_UNGROUPED = """- [foundation advisory flags bn254 curve parameter margins](https://example.org/2026/12/06/bn254-security-advisory) — affects any zero-knowledge verifier relying on bn254 precompiles
- [defi bridge incident drains liquidity pool before hot-patch](https://x.com/jules_sec/status/9000000000000000010) — post-mortem notes partial funds frozen and contract patched
- [cryptographer summarizes curve-margin debate across teams](https://x.com/alice_proto/status/9000000000000000011) — connects the advisory to broader 128-bit security timelines
- [edge gateway adds per-request HTTP 402 payment trace logs](https://x.com/carol_net/status/9000000000000000012) — clean observability pattern for machine-to-machine payments
- [long-form coding model comparison highlights worktree habits](https://x.com/karl_eng/status/9000000000000000013) — grounded notes from daily use across three agent runners
- [thread compares bot hosting UX and portable memory layouts](https://x.com/liam_ops/status/9000000000000000014) — useful trade-offs on local vs cloud bot persistence
- [IDE release adds inline context-window and quota meters](https://x.com/maya_ui/status/9000000000000000015) — nice quality-of-life touch for long agent sessions
"""

# Synthetic colon-separated reading list (2 items)
DIGEST_COLON = """**payments + rwa**
- [network quarterly stablecoin settlement doubles quarter over quarter](https://x.com/payments_org/status/9000000000000000020): clean milestone stat for the payments thread
- [registered onchain treasury instrument launches with daily settlement](https://example.org/press/onchain-treasury-launch): concrete benchmark for regulated tokenization
"""

def run(check, Env, TK):
    KIT = os.path.dirname(TK)
    e = Env(); R = e.run; T = os.path.join(e.dir, "trackers")
    calls = os.path.join(e.dir, "calls.jsonl")
    def cli_calls(): return [json.loads(l) for l in open(calls)] if os.path.exists(calls) else []
    try:
        # Set up 4 Watchers so we test realistic multi-bot fleet coexistence
        for slug, title, mon in (("semi", "Semi Watch", "monitor_semi"), ("pqc", "PQC Watch", "monitor_pqc"),
                                 ("crypto", "Crypto Watch", "monitor_crypto"), ("world", "World Watch", "monitor_world")):
            R("new", slug, "--title", title, "--affects", f"{slug} matters", "--mode", "both" if slug == "world" else "event", "--host", "child")
            R("set", slug, f'monitor.id="{mon}"', 'monitor.frequency="1h"', f'owner={{"agent_id":"ag_{slug}","agent_name":"{title}"}}')

        # Existing reading-list workspace state outside trackers/
        dd_ws = os.path.join(e.dir, "reading-list-workspace")
        interests_path = _w(os.path.join(dd_ws, "interests.md"),
                            "# Daily Digest Interests\n\n## Active threads\n- post-quantum cryptography\n- multi-agent orchestration\n\n## Owner feedback\n- 2026-11-20 less: pure hype threads\n")
        d20 = (dt.date.today() - dt.timedelta(days=20)).isoformat()
        d35 = (dt.date.today() - dt.timedelta(days=35)).isoformat()
        sent_path = _w(os.path.join(dd_ws, "sent.jsonl"), "\n".join([
            json.dumps({"date": d20, "title": "recent twenty-day item", "url": "https://example.com/sent-20-days-ago", "topic": "agents"}),
            json.dumps({"date": d35, "title": "old thirty-five-day item", "url": "https://example.com/sent-35-days-ago", "topic": "agents"}),
        ]) + "\n")

        dd_ext = {
            "plugins": [
                {"name": "X", "why": "read the owner's posts, likes, bookmarks, and home timeline (read-only)"},
                {"name": "GitHub", "why": "read the owner's recent GitHub activity (read-only)"},
            ],
            "sources": [
                {"name": "bot-transcripts", "type": "bot_fetch", "note": "read recent chats with parent bot and active Watchers"},
                {"name": "x-personal", "type": "bot_fetch", "every": "1d", "plugin": "X", "note": "owner's X posts, likes, bookmarks, and home timeline (read-only)"},
                {"name": "github-activity", "type": "bot_fetch", "every": "1d", "plugin": "GitHub", "note": "recent GitHub PRs, commits, issues"},
                {"name": "workspace-files", "type": "command", "command": f"{sys.executable} {{scripts}}/scan_workspace.py", "every": "1d", "first_run": "emit"},
            ],
            "report": {"kind": "reading-list", "no_framing": True, "require_opened": False, "require_why": False},
        }
        ext_f = _w(os.path.join(e.dir, "dd-ext.json"), json.dumps(dd_ext))

        # ---- Proof 1: Adopt/enroll monitor-free reading-list bot with zero Parallel monitors
        code, d, *_ = R("adopt", "daily-digest", "--no-monitor",
                        "--agent-id", "ag_daily_digest", "--agent-name", "Daily Digest",
                        "--title", "Daily Digest", "--affects", "Daily morning reading list tuned to the owner's active threads",
                        "--mode", "scheduled", "--every-days", "1", "--hour", "8",
                        "--profile", "reading-list", "--retirement", "unenroll",
                        "--old-routine", "legacy-morning-digest",
                        "--interest-file", interests_path, "--sent-file", sent_path, "--own-days", "30",
                        "--read-from", "semi:7:alert", "--read-from", "pqc:7:alert", "--read-from", "crypto:7:alert", "--read-from", "world:7:alert,digest",
                        "--ext", "@" + ext_f, "--parallel-days", "3", extra={"FAKE_CALL_LOG": calls})
        check("Daily Digest adopts monitor-free with zero Parallel CLI calls and profile-accurate enroll_brief",
              code == 0 and d["monitor_enabled"] is False and d["profile"] == "reading-list" and d["retirement"] == "unenroll"
              and not cli_calls() and "{{" not in d["enroll_brief"] and "Daily Digest" in d["enroll_brief"]
              and "every report must cite source links" in d["enroll_brief"]
              and "opened this run" not in d["enroll_brief"]
              and "every run" in d["enroll_brief"] and "every sweep" not in d["enroll_brief"]
              and "keeping `--strict`" in d["enroll_brief"], d)
        code, d, *_ = R("gate", "daily-digest", "--agent", "Daily Digest", "--kind", "digest")
        check("Daily Digest gate exits 0 (shadow mode) with interest_profile path",
              code == 0 and d["run"] is True and d["shadow"] is True and d["interest_profile"] == interests_path, d)

        # v0.6.1 (Fable P0-2 / Astra P0 #6): report WITHOUT --shadow during shadow mode MUST still isolate writes!
        sent_before = open(sent_path).read()
        sh_draft = _w(os.path.join(e.dir, "sh-noflag.md"), "- [shadow isolated item](https://example.com/shadow-only-item) — must stay out of live sent log\n")
        code, d, *_ = R("report", "daily-digest", sh_draft, "--strict")
        check("v0.6.1 P0-2: report without --shadow auto-isolates while shadow_on(c) is true (sent.jsonl untouched)",
              code == 0 and d.get("shadow") is True and d.get("sent") is False and open(sent_path).read() == sent_before, d)
        # Quiet runlog during shadow must NOT stamp last_digest_slot_at
        code, d, *_ = R("runlog", "daily-digest", "--kind", "digest", "--result", "quiet")
        check("v0.6.1 P0-2: runlog during shadow mode does not stamp live last_digest_slot_at",
              code == 0 and "last_digest_slot_at" not in d, d)
        # Shadow unenroll dry-run must keep old_routines intact (Fable P1-1)
        code, d_wd, *_ = R("winddown", "--slug", "daily-digest", "--dry-run")
        man_wd = json.dumps(d_wd["manual"])
        check("v0.6.1 P1-1: shadow-unenroll dry-run tells bot to KEEP pre-adoption old_routines intact",
              code == 0 and "keep the pre-adoption routines legacy-morning-digest intact" in man_wd
              and "have no kit gate: delete them" not in man_wd, man_wd)

        code, d, *_ = R("cutover", "daily-digest", "--yes")
        code2, g2, *_ = R("gate", "daily-digest", "--agent", "Daily Digest", "--kind", "digest")
        check("Daily Digest cutover --yes ends shadow mode with monitor-free steps pausing shadow first",
              code == 0 and d["cutover_at"] and code2 == 0 and not g2.get("shadow")
              and "hook" not in json.dumps(d["steps"]) and "shadow routine first" in d["steps"][0], (d, g2))
        mons = json.dumps([{"monitor_id": f"monitor_{s}", "metadata": {"tracker": s}} for s in ("semi", "pqc", "crypto", "world")])
        code, d, *_ = R("orphans", extra={"FAKE_MONITORS": mons})
        check("Daily Digest visible in fleet orphans as healthy (clean=true, not in incomplete_stories)",
              code == 0 and d["clean"] is True and d["incomplete_stories"] == []
              and any(x["tracker"] == "daily-digest" and x["profile"] == "reading-list" for x in d["child_bots"]), d)

        # ---- Proof 2: Reading-list fixtures (grouped, ungrouped, colon, numbered/bullet, quoted headlines)
        for label, body, want_n in (("grouped (13 items, 3 buckets, 9 X links)", DIGEST_GROUPED, 13),
                                    ("ungrouped (7 items)", DIGEST_UNGROUPED, 7),
                                    ("colon separator (2 items)", DIGEST_COLON, 2)):
            f_ = _w(os.path.join(e.dir, f"dd-{want_n}.md"), body)
            code, d, *_ = R("lint", "daily-digest", f_)
            check(f"Reading-list parity passes lint: {label}",
                  code == 0 and d["ok"] is True and d["kind"] == "reading-list" and d["items"] == want_n and d["limit"] is None, d)

        # Numbered and unicode bullet lists pass (Fable P1-10)
        num_f = _w(os.path.join(e.dir, "dd-num.md"), "1. [first numbered read](https://example.com/n1) — crisp systems note\n• [unicode bullet read](https://example.com/n2) — useful compiler reference\n")
        code, d, *_ = R("lint", "daily-digest", num_f)
        check("v0.6.1 P1-10: reading-list lint accepts numbered (1.) and bullet (•) items",
              code == 0 and d["ok"] is True and d["items"] == 2, d)

        # Third-party headline containing BANNED or HARD_LINT words passes, while commentary hard-floor blocks and commentary slop warns (or blocks with slop pack)
        hl_ok = _w(os.path.join(e.dir, "dd-hl.md"),
                   "- [Major Buy Now, Pay Later volume doubles in Q4](https://example.com/sq) — fintech trend relevant to payments work\n"
                   "- [Why I sold my shares before earnings](https://example.com/sq2) — postmortem on corporate governance\n")
        hl_warn = _w(os.path.join(e.dir, "dd-hl-warn.md"), "- [SQLite write speedups](https://example.com/sq) — this is a major game-changer for your stack\n")
        hl_hard = _w(os.path.join(e.dir, "dd-hl-hard.md"), "- [SQLite write speedups](https://example.com/sq) — you should buy now before close\n")
        c_ok, d_ok, *_ = R("lint", "daily-digest", hl_ok)
        c_w, d_w, *_ = R("lint", "daily-digest", hl_warn)
        c_h, d_h, *_ = R("lint", "daily-digest", hl_hard)
        check("v1.0.0 reading-list lint: allows third-party headline words, emits advisory warnings on commentary slop, blocks commentary hard-floor",
              c_ok == 0 and not d_ok.get("warnings") and c_w == 0 and bool(d_w.get("warnings")) and c_h == 3, (d_ok, d_w, d_h))

        bad_cases = [
            ("missing link", "- just a bullet with no url at all here\n", "markdown link"),
            ("missing note (<2 words)", "- [good title](https://example.com/a) — neat\n", "short note"),
            ("framing chatter", "Good morning! Here is today's digest:\n- [good title](https://example.com/a) — connects to your zk work\n", "framing"),
            ("unlinked prose (P1-11)", "Here is a random unsourced paragraph of claims without any bullet.\n- [good title](https://example.com/a) — connects to your zk work\n", "unlinked prose"),
            ("empty draft", "\n", "too few items"),
            ("trading advice hard floor", "- [chip earnings](https://example.com/n) — you should buy now before close\n", "hard floor"),
            ("X write claim hard floor", "- [cool post](https://x.com/a/status/1) — i liked that post on x for you\n", "hard floor"),
        ]
        for label, body, needle in bad_cases:
            f_ = _w(os.path.join(e.dir, "dd-bad.md"), body)
            code, d, *_ = R("lint", "daily-digest", f_)
            check(f"Daily Digest reading-list lint rejects {label}",
                  code == 3 and any(needle in p_ for p_ in d["problems"]), (label, d))

        # Optional max_items enforced only when configured
        R("ext", "daily-digest", "set", "report.max_items=5")
        f8 = _w(os.path.join(e.dir, "dd-13-cap.md"), DIGEST_GROUPED)
        code, d, *_ = R("lint", "daily-digest", f8)
        check("Daily Digest optional max_items enforced when set", code == 3 and any("too many items" in x for x in d["problems"]), d)
        R("ext", "daily-digest", "set", "report.max_items=null")

        # ---- Proof 3: Per-bot sent logs & asymmetric opt-in cross-bot dedup (web + Bing redirect + X status ID + 30d)
        bing_bn254 = "https://www.bing.com/news/apiclick.aspx?ref=FexRss&url=https%3A%2F%2Fexample.org%2F2026%2F12%2F06%2Fbn254-security-advisory%3Futm_source%3Drss&c=99"
        R("opened", "pqc", bing_bn254)
        pqc_alert = _w(os.path.join(e.dir, "pqc-a.md"), f"pqc watch · alert\ntldr: bn254 advisory.\n\nwhat changed\n- foundation flags bn254 margins ([advisory, dec 6]({bing_bn254}))\n\nwhy it matters to you: pqc matters.\n")
        R("report", "pqc", pqc_alert, "--kind", "alert", "--strict")
        cry_alert = _w(os.path.join(e.dir, "cry-a.md"), "crypto watch · alert\ntldr: stablecoins doubled.\n\nwhat changed\n- settlement volume doubled per @payments_org ([post](https://x.com/payments_org/status/9000000000000000020?s=20))\n\nwhy it matters to you: crypto matters.\n")
        R("report", "crypto", cry_alert, "--kind", "alert", "--strict")

        code, d, *_ = R("sent", "daily-digest", "check",
                        "https://example.org/2026/12/06/bn254-security-advisory",
                        "https://twitter.com/i/status/9000000000000000020",
                        "https://example.com/sent-20-days-ago",
                        "https://example.com/sent-35-days-ago",
                        "https://example.com/brand-new")
        by_url = {x["url"]: x for x in d["duplicates"]}
        check("H11/A4: Daily Digest dedup catches PQC Bing-redirect alert, Crypto X status ID across twitter.com/x.com, and 20d legacy sent item; skips 35d item",
              code == 0
              and by_url.get("https://example.org/2026/12/06/bn254-security-advisory", {}).get("story") == "PQC Watch"
              and by_url.get("https://twitter.com/i/status/9000000000000000020", {}).get("story") == "Crypto Watch"
              and by_url.get("https://twitter.com/i/status/9000000000000000020", {}).get("matched_key") == "x:9000000000000000020"
              and by_url.get("https://example.com/sent-20-days-ago", {}).get("story") == "this story"
              and "https://example.com/sent-35-days-ago" in d["fresh"]
              and "https://example.com/brand-new" in d["fresh"], d)

        # Lint also surfaces repeats on reading-list (DIGEST_UNGROUPED contains bn254 alerted by PQC Watch!)
        f7 = _w(os.path.join(e.dir, "dd-7-rep.md"), DIGEST_UNGROUPED)
        code, d, *_ = R("lint", "daily-digest", f7)
        check("H11/A4: reading-list lint surfaces PQC Watch repeat on ungrouped digest",
              code == 0 and any(r["story"] == "PQC Watch" for r in (d.get("repeats") or [])), d)

        # Asymmetric dedup: Daily Digest sends a reading-list link; PQC Watch alert on the SAME link sees ZERO repeats!
        dd_send = _w(os.path.join(e.dir, "dd-send.md"), "- [fresh breaking pqc paper](https://example.com/fresh-pqc-paper) — worth reading with morning coffee\n")
        code, d, *_ = R("report", "daily-digest", dd_send, "--strict")
        check("Daily Digest report --strict archives and appends to existing sent.jsonl",
              code == 0 and d["sent_recorded"] == 1 and "fresh-pqc-paper" in open(sent_path).read(), d)
        R("opened", "pqc", "https://example.com/fresh-pqc-paper")
        pqc_fresh = _w(os.path.join(e.dir, "pqc-f.md"), "pqc watch · alert\ntldr: new paper.\n\nwhat changed\n- new lattice paper dropped ([src](https://example.com/fresh-pqc-paper))\n\nwhy it matters to you: pqc matters.\n")
        code, d, *_ = R("lint", "pqc", pqc_fresh)
        check("A4 asymmetry: PQC Watch alert is NOT suppressed by Daily Digest's sent log",
              code == 0 and "repeats" not in d, d)

        # ---- Proof 4: Living interest profile preserves ## Owner feedback across rewrites
        code, d, *_ = R("interests", "daily-digest", "feedback", "--more", "formal verification", "--less", "hardware rumors")
        check("Point 5: interests feedback appends dated more/less lines under ## Owner feedback", code == 0 and len(d["added"]) == 2, d)
        new_threads = _w(os.path.join(e.dir, "new-interests.md"), "# Daily Digest Interests\n\n## Active threads\n- TLA+ and formal verification\n- Post-quantum signature rollout\n")
        code, d, *_ = R("interests", "daily-digest", "update", "--file", new_threads)
        code2, s_int, *_ = R("interests", "daily-digest", "show")
        check("Point 5: interests update refreshes active threads while preserving all ## Owner feedback verbatim",
              code == 0 and d["feedback_preserved"] is True
              and "TLA+ and formal verification" in s_int["content"]
              and any("pure hype threads" in x for x in s_int["owner_feedback"])
              and any("formal verification" in x for x in s_int["owner_feedback"])
              and any("hardware rumors" in x for x in s_int["owner_feedback"]), (d, s_int))

        # ---- Proof 5: Bot-owned script in <slug>/scripts/ survives kit upgrade + runs with scrubbed env
        ws_script = _w(os.path.join(T, "daily-digest", "scripts", "scan_workspace.py"),
                       "import json, os\nassert 'PARALLEL_API_KEY' not in os.environ\nassert 'CLOUDFLARE_API_TOKEN' not in os.environ\nprint(json.dumps([{'id': 'ws:project-a', 'title': 'project active', 'url': 'https://example.com/ws', 'content': 'local repo'}]))\n")
        code, d, *_ = R("source", "run", "daily-digest", "--name", "workspace-files", "--force",
                        extra={"PARALLEL_API_KEY": "pk_leaked_if_bug", "CLOUDFLARE_API_TOKEN": "cf_leaked_if_bug"})
        check("Point 3/H2: Daily Digest bot-owned script runs with scrubbed env and returns items",
              code == 0 and len(d["new_events"]) == 1 and d["new_events"][0]["source"] == "workspace-files", d)
        # Simulate kit upgrade via install.sh into TRACKERS_DIR/kit -> verify <slug>/scripts/ survives untouched
        sums = os.path.join(KIT, "SHA256SUMS")
        if os.path.isfile(sums):
            listed = [l.split(None, 1)[1].strip().lstrip("*") for l in open(sums) if l.strip()]
            tb = os.path.join(e.dir, "kit-upgrade.tgz")
            with tarfile.open(tb, "w:gz") as tf:
                for rel in listed + ["SHA256SUMS"]:
                    tf.add(os.path.join(KIT, rel), arcname="tracker-kit/" + rel)
            kit_dest = os.path.join(T, "kit")
            ver = open(os.path.join(KIT, "VERSION")).read().strip()
            ru = subprocess.run(["bash", os.path.join(KIT, "install.sh"), ver, kit_dest], capture_output=True, text=True, timeout=60,
                                env={**os.environ, "TRACKER_KIT_TARBALL": tb, "PYTHONDONTWRITEBYTECODE": "1"})
            check("Point 3: kit upgrade replaces kit/ only and preserves daily-digest/scripts/scan_workspace.py",
                  ru.returncode == 0 and os.path.isfile(ws_script) and os.path.isfile(os.path.join(kit_dest, "VERSION")), ru.stdout + ru.stderr)

        # ---- Proof 6: Quiet empty day clears `due`, `health` tracks liveness & overdue
        sf = os.path.join(T, "daily-digest", "state.json"); sj = json.load(open(sf))
        sj.pop("last_digest_at", None); sj.pop("last_digest_slot_at", None); sj.pop("last_report_at", None); json.dump(sj, open(sf, "w"))
        code, d, *_ = R("runlog", "daily-digest", "--kind", "digest", "--result", "quiet")
        code_due, d_due, *_ = R("due", "--slug", "daily-digest")
        code_s, d_s, *_ = R("status", "daily-digest")
        check("Daily Digest empty day: runlog quiet clears `due` and shows health=ok in status",
              code == 0 and code_due == 0 and d_due["due"] == [] and code_s == 0 and d_s["health"]["state"] == "ok", (d, d_due, d_s))

        # ---- Proof 7: Safe Unenroll (Decision A2) — zero Parallel calls, keeps bot and workspace files!
        R("routine", "daily-digest", "digest", "--id", "rt_dd_8am")
        open(calls, "w").close() if os.path.exists(calls) else None
        code, d, *_ = R("winddown", "--slug", "daily-digest", "--yes", extra={"FAKE_CALL_LOG": calls})
        man = json.dumps(d["manual"])
        check("A2 unenroll: winddown makes 0 Parallel calls, verified_zero=true, tells owner to KEEP Daily Digest bot & workspace files",
              code == 0 and d["verified_zero"] is True and not cli_calls()
              and "keep the bot 'Daily Digest'" in man and "intact" in man and "delete the bot" not in man
              and "revoke" not in man and os.path.isfile(interests_path) and os.path.isfile(sent_path), (d, man))
        code, d, *_ = R("retired", "daily-digest", "--by", "Daily Digest")
        check("A2 unenroll: retired reply says unenrolled, verified_zero=true, and owner_action keeps the bot",
              code == 0 and d["verified_zero"] is True and d["reply"].startswith("unenrolled daily-digest:")
              and "keep the bot 'Daily Digest'" in d["owner_action"], d)
    finally:
        e.close()
