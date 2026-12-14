#!/usr/bin/env python3
"""Tracker state helper for a tracker-builder bot. Stdlib only. Never prints secrets.

Layout: $TRACKERS_DIR (default /workspace/trackers)/<slug>/
  tracker.json   config (title, intake, mode, schedule, monitor, bar, x, caps, status)
  state.json     machine state (seen event ids, cursor, daily budgets, last report, stale episode)
  baseline.md    known facts with opened links (the story ledger; new items must add a fact to alert)
  log.md         one line per handled event / report / x read
  reports/       every report that was sent, as markdown

Commands (all print JSON unless noted):
  setup [--step kit|parallel|x|relay --status ok|skip --note S] [--tz Z]
                                   ensure _setup.json exists with install_id; record onboarding check status and owner timezone
  new SLUG --title T [--affects "why it matters"] --mode event|scheduled|both [--profile watch|reading-list|custom]
      [--monitor] [--every-days N --hour H --weekday D] [--host parent|child] [--intake-text S | --intake-url U]
                                   monitor-free by default (pass --monitor to opt into a Parallel monitor). --weekday:
                                   mon..sun or 0-6 with Monday=0 (Python's numbering; `brief` prints cron where Monday=1).
                                   --host: who will run it (default parent = Glimcastor). Mode both = alerts + recap digest.
  adopt SLUG (--monitor ID | --no-monitor) --agent-id ID --agent-name NAME --title T [--affects A] [--mode ...] [--baseline now|none]
      [--baseline-from FILE] [--old-routine NAME]... [--old-worker NAME] [--parallel-days N | --no-shadow] [--ext JSON|@file]
      [--trigger HOURS [--trigger-days D] [--trigger-minute M]] [--dry-run]
                                   make a story from an existing Parallel monitor and an existing bot. Never creates a
                                   monitor and never takes one a live story uses. Seeds the event cursor (default: every
                                   event so far is baseline), imports old notes into baseline.md, host child, and prints the
                                   adopt brief. The new routines run in shadow (draft, lint, archive, send nothing) until
                                   `cutover SLUG --yes`, so the old routines keep the owner's alerts during the parallel run.
                                   --no-shadow: cut over at once (the owner said so). --trigger 8-20: Tail Slap starts a
                                   monitor run once in each listed local hour (the monitor's own frequency stays as a
                                   backstop). Apply it with `relay SLUG apply`.
  cutover SLUG [--yes]             end an adopted story's shadow run; prints the exact retirement steps (Tail Slap
                                   schedule, route, hook, ping, old routines, pausing the old Worker's crons)
  relay SLUG show|apply|off        the story's Tail Slap schedule: monitor.trigger plus every extension source
                                   with `push` (rss, json, url). show prints the payload,
                                   apply puts it (relay.py sched put; admin key, no Cloudflare token), off removes it.
  ext SLUG show|validate|set|add|rm|schema   the story's extensions (base + declarative extras): skills, plugins,
                                   sources, report overrides (kind, length, sections, labeled signal, lint packs/words), calls.
                                   set KEY=JSON... | --file F; add LIST JSON; rm LIST NAME (LIST: skills plugins sources calls
                                   sections ban allow). Every write is validated; nothing is saved on an error.
                                   Hard floor no extension removes: sourced output; never place trades, move money, or
                                   give trading instructions; X stays read-only.
  source run SLUG [--name N] [--force] | record SLUG NAME JSON | list SLUG
                                   story inputs (rss/json/url/command/x_search/bot_fetch). run: fetch due kit sources
                                   and queue new items as events (ids src:<name>:...; mark them like any event), and
                                   list due bot-run sources (x_search, bot_fetch). record: dedup and queue bot-fetched items.
  hours SLUG show | set [--window 07:00-23:00] [--tz Z] [--days mon-fri] [--quiet hold|send] [--night-frequency 12h|none]
             | off | apply [--dry-run]
                                   active hours. Outside the window: hold = sweep/push gates skip (the first sweep after the
                                   window opens catches up), send = alerts still go out. Monitor-only: no stale notices at
                                   night; --night-frequency slows a Parallel monitor outside the window (switched on sweep).
  digest SLUG                      what a digest covers since the last one: already alerted (recap, don't re-alert), held, pending
  set SLUG KEY=JSON ...            set config keys (dotted paths ok: monitor.id='"monitor_x"')
  events SLUG [--limit 100]        new detected events since the cursor (pages newest-first until a seen id),
                                   plus errors, warnings, last completion and a stale flag. Writes only the story's state.json (cursor,
                                   pending queue, last completion); never the monitor. last completion = the newer of the
                                   events feed's newest completion and the monitor's last_run_at.
  mark SLUG OUTCOME ID...|all      record events from the last `events` call (or a source) as handled (full id, unique
                                   suffix, or `all`); OUTCOME: alert|noise|dup|baseline|error|digest|hold (hold = save for the
                                   digest). Writes a log line and a ledger entry (the digest recap reads it).
  budget SLUG KIND [--use N] [--event ID]   KIND: x|tl|alert|call:<name>. Checks today's count vs caps (and the global x
                                   cap); with --use, consumes N. --event ID also enforces the per-event cap (x: caps.x_reads_per_event;
                                   call:<name>: the call's extensions `limits.per_event`; `limits.per_day` is the daily cap).
                                   Prints used/cap/left. Exit 3 when a cap would be exceeded. `gate` and `status` print `budget_left`.
  report SLUG FILE [--kind alert|digest] [--shadow]   archive a sent report, stamp last_report_at (and last_digest_at
                                   for a digest); --shadow archives a draft from a shadow run in reports/shadow/, stamps nothing
  due [--slug S] [--host H]        scheduled trackers whose report is due now (local time). With no digest yet, the first
                                   is the first slot after the story was created (an adopted story: after its cutover).
  runlog SLUG --kind sweep|digest|push|check [--count NAME=N]... [--result quiet|sent|shadow] [--note S]
                                   one heartbeat line per run in log.md ("run sweep: monitor 0, sources 2, quiet") plus state.json
                                   last_run and runs.<kind> (time, result, counts, n), so a quiet run leaves a trace.
  list [--host parent|child]       one row per tracker (host: who runs it; child = its own story bot)
  status SLUG [active|paused|deleted] [--reopen]   no value = read-only: status, host, monitor id + live status, routines.
                                   A retired (deleted) story stays retired unless --reopen.
  gate (SLUG | --host parent) [--agent NAME] [--kind sweep|digest|push|check]   first step of every routine run. Exits only 0, 3 or 5:
                                   0 = run, 3 = skip quietly (paused, no monitor yet, another bot's name, or any error),
                                   5 = the story is gone/retired: delete this routine (pause if you can't)
                                   With --kind and active hours: sweep/push skip (3) in quiet hours when alerts are held; a
                                   sweep gate also switches the monitor to/from night_frequency (the gate's only network call).
                                   --kind check (aliases manual, check-now) is a manual "check now": it gates exactly like sweep.
                                   JSON adds shadow (adopted, not cut over: send nothing) and an extensions reminder.
  routine (SLUG | --host parent) KIND (--id ID | --pending-delete | --paused | --gone) [--id ID]
                                   record a routine this bot created, left to delete itself on its next run (gate exit 5),
                                   paused, or deleted. KIND: sweep|digest|push (tracker-digest etc. accepted). --gone --id X
                                   only removes X. --host parent: Glimcastor's shared routine, on every hosted story.
  retired SLUG [--by NAME | --bot-deleted]   story bot: after winddown + deleting (or pausing) routines, record the hand-off;
                                   prints the one-line reply for Glimcastor and what the owner still has to do (keep the
                                   bot when it still runs another story). --bot-deleted also clears its other retired stories.
  pushlog [--body JSON] [--webhook-id ID]   (v0.5.2) append one normalized _push_log.jsonl line for a push wake: local
                                   time, type, tracker, monitor_id, webhook_id, plus source/kind/count for source.new. Body on stdin.
  log SLUG TEXT                    append a log line
  stale SLUG open "note"|close|status   one notice per stale episode: `open` returns notify=true only the first time
  opened SLUG URL...               record source URLs you actually opened this run (lint checks reports against it)
  xfilter SLUG FILE... [--query NAME] [--kw REGEX]   run xfilter.py with the tracker's X config (keep/watch handles,
                                   keywords, min likes, x-state dedup). --kw overrides keywords (timeline checks).
  xargs SLUG [--query NAME]        print those flags (for reading; use `xfilter` to run)
  lint SLUG DRAFT_FILE [--kind alert|digest|reading-list|custom]   check a report draft: sourced links, unopened links
                                   (Watch), advisory style warnings, length/items, the story's report extensions (sections,
                                   labeled signal, word packs/lists) and the hard floor (no trading instructions, no trades
                                   or money moves, no X writes). Alerts also get advisory `repeats` (exit 0).
  hook SLUG [--url URL | --off]    point the tracker's monitor at the relay: webhook with all 3 event types +
                                   metadata {tracker, freq_h} (URL default: _setup.json push.relay_url); --off removes it
  brief SLUG                       the child bot for this story: name, description (profile) and the first-wake brief,
                                   rendered from templates/ and tracker.json. Read-only.
  winddown (--slug S... | --all) [--dry-run | --yes] [--keep-routes]
                                   converge to "nothing left": cancel each monitor (not one a live story also uses), mark
                                   it deleted, ring its push routine once so that routine's gate deletes it, drop its relay
                                   route + heartbeat; then re-check and print what is still left (verified_zero) plus the
                                   manual steps (routines, bots, keys; "keep the bot" when it still runs another story).
                                   --dry-run changes nothing. Safe to re-run: a failed relay step is retried.
  orphans [--cancel ID... --yes]   everything left behind, each with a `fix`: tagged monitors with no story folder
                                   (or a replaced/retired story's monitor still running), live stories whose monitor is
                                   gone, retired stories with routines left or a story bot not told, overdue
                                   self-deletes (stuck_pending_delete), unreadable story files, recent gate skips, relay
                                   routes with no live story. --cancel cancels listed orphan monitors (only ones it reported).
  sent SLUG check|record|list      per-bot sent log dedup (own_days + opt-in read_from)
  interests SLUG show|feedback|update   living interest profile (preserves Owner feedback)
  eject SLUG [--yes] [--retirement unenroll]   switch a story to custom (ejected) profile while keeping the 5-point core
  selfcheck                        verify this kit install (files present, scripts compile, VERSION, SHA256SUMS); offline

Files outside kit/ ($TRACKERS_DIR/_setup.json, _relay/, <slug>/) are user config and state; installing a new kit
replaces only kit/.
"""
import argparse, contextlib, datetime as dt, fcntl, json, math, os, posixpath, re, secrets, subprocess, sys, tempfile, time, urllib.parse

ROOT = os.environ.get("TRACKERS_DIR", "/workspace/trackers")
CLI = os.environ.get("PARALLEL_CLI", os.path.expanduser("~/.local/bin/parallel-cli"))
GLOBAL_X_CAP = int(os.environ.get("TRACKER_GLOBAL_X_CAP", "300"))   # shared x reads/day across all trackers
DEFAULT_CAPS = {"x_reads_per_event": 3, "x_reads_per_day": 30, "tl_checks_per_day": 2, "alerts_per_day": 3}
PENDING_CLAIM_MIN = 10  # concurrent wakes hide claimed pending items for this many minutes
ALERT_DUP_GUARD_MIN = 60  # hard duplicate-alert guard window in minutes (report exits 3 on repeat)
FREQ_HOURS = {"h": 1, "d": 24, "w": 168}
PROFILES = ("watch", "reading-list", "custom")
RETIRE_MODES = ("retire", "unenroll")
REPORT_KINDS = ("alert", "digest", "reading-list", "custom")
BLOCKED_ENV_EXACT = {"CLOUDFLARE_API_TOKEN", "PARALLEL_API_KEY", "PARALLEL_WEBHOOK_SECRET", "RELAY_ADMIN_KEY", "ROUTINE_SENDER_KEY", "ROUTINE_WEBHOOK_URL"}
BLOCKED_ENV_PREFIXES = ("ROUTINE_WEBHOOK_SECRET_", "CLOUDFLARE_", "PARALLEL_", "RELAY_ADMIN_")
TRACKING_PARAMS = {"fbclid", "gclid", "mc_cid", "mc_eid", "ref_src", "ref_url", "igshid", "spm"}
HOST_TRACKING_PARAMS = {
    ("x.com", "twitter.com"): {"s", "t"},
    ("youtube.com", "youtu.be", "open.spotify.com"): {"si", "feature"},
}

WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]

def parse_weekday(v):
    """mon..sun (any prefix of 3+ letters) or 0-6 with Monday=0. Returns the int the kit stores."""
    v = str(v).strip().lower()
    if v.isdigit() and 0 <= int(v) <= 6: return int(v)
    for i, n in enumerate(WEEKDAYS):
        if len(v) >= 3 and n.startswith(v): return i
    raise argparse.ArgumentTypeError(f"weekday must be mon..sun or 0-6 (Monday=0), got {v!r}")

def sweep_crons(c):
    """Sweep crons for alert stories. push_on (Tail Slap rings for news, the sweep is only a catch-up backstop): one sweep a
    day, 09:00. push_off (the sweep is the only way news arrives): three a day, 09:00, 12:00 and 21:00. With active hours
    they become the window's start (push_on), or start, midday and end (push_off); with hold the end run is the window's
    last in-window hour, because a gate at the closing minute is already quiet (a night cadence still adds a close run)."""
    ah = ah_of(c)
    if not ah: return {"push_on": "0 9 * * *", "push_off": "0 9,12,21 * * *", "zone": owner_zone_name(c)}
    s_, e_ = mins(ah["start"]), mins(ah["end"]) % 1440; mm = s_ % 60
    inside = lambda h: (s_ <= h * 60 + mm < (e_ or 1440)) if s_ < (e_ or 1440) else (h * 60 + mm >= s_ or h * 60 + mm < e_)
    hold = ah.get("quiet_alerts", "hold") == "hold"; night = bool(ah.get("night_frequency")) and monitor_enabled(c)
    close_h = (e_ // 60 + (1 if mm < (e_ % 60) else 0)) % 24
    extra = [s_ // 60] + ([close_h] if night else [])
    span = (e_ - s_) % 1440 or 1440
    mid = (s_ + span // 2) // 60 % 24
    last = close_h if night else (e_ // 60 if not hold else max((h for h in range(24) if inside(h)), key=lambda h: (h - s_ // 60) % 24, default=s_ // 60))
    def mk(hs):
        hs = sorted(set(hs + extra))
        days = parse_days(ah.get("days")); dow = "*"
        if hold and days and s_ < (e_ or 1440) and not (night and close_h < s_ // 60):
            dow = ",".join(str((DAY_KEYS.index(d) + 1) % 7) for d in days)
        return f"{mm} {','.join(map(str, hs))} * * {dow}"
    return {"push_on": mk([]), "push_off": mk([mid, last]), "zone": owner_zone_name(c)}

def schedule_info(c):
    """Human 'when' text plus the cron a routine should use. Cron weekday is (kit weekday + 1) % 7 (cron Sunday=0).
    Mode both returns the digest cron and the sweep crons."""
    sweep = sweep_crons(c) if has_alerts(c) else None
    live_push = monitor_enabled(c) or bool(relay_sched(c).get("pollers"))
    tz_name = owner_zone_name(c)
    if not has_digest(c):
        return {"when": "as news lands" if live_push else "on scheduled sweeps", "cron": None, "digest_cron": None, "weekday_name": None,
                "cron_note": "alerts: tracker-child picks the sweep cron from sweep_cron", "sweep_cron": sweep, "zone": tz_name}
    sc = c.get("schedule") or {}
    every, hour, minute, wd = sc.get("every_days") or 1, sc.get("hour", 8), sc.get("minute", 0) or 0, sc.get("weekday")
    hm = f"{hour}:{minute:02d}"
    name = WEEKDAYS[wd].capitalize() if wd is not None else None
    if every % 7 == 0 and wd is not None:
        cron = f"{minute} {hour} * * {(wd + 1) % 7}"
        when = (f"a weekly digest on {name}s" if every == 7 else f"a digest every {every} days on {name}s") + f" at {hm}"
        note = "fires weekly; `tracker.py due` skips weeks that aren't due" if every > 7 else "fires once a week"
    else:
        cron = f"{minute} {hour} * * *"
        when = ("a daily digest" if every == 1 else f"a digest every {every} days") + f" at {hm}"
        note = "fires daily" + ("" if every == 1 else f"; `tracker.py due` sends only every {every} days")
    if c.get("mode") == "both": when = ("alerts as news lands, plus " if live_push else "alerts on scheduled sweeps, plus ") + when
    elif not has_alerts(c):
        ah = ah_of(c)
        if ah and ah.get("quiet_alerts", "hold") == "hold":
            tz = zone(ah.get("tz")); days = parse_days(ah.get("days"))
            target_wd = wd if (every % 7 == 0 and wd is not None) else (DAY_KEYS.index(days[0]) if days else 0)
            base_day = dt.date(2026, 1, 5) + dt.timedelta(days=target_wd)  # 2026-01-05 is Monday
            probe = dt.datetime.combine(base_day, dt.time(hour, minute), tzinfo=tz)
            if not in_window(ah, probe):
                nf = next_flip(ah, probe)
                if nf:
                    if every % 7 == 0 and wd is not None:
                        cron = f"{nf.minute} {nf.hour} * * {(nf.weekday() + 1) % 7}"
                    else:
                        dow = ",".join(str((DAY_KEYS.index(d) + 1) % 7) for d in days) if (days and mins(ah["start"]) < (mins(ah["end"]) % 1440 or 1440)) else "*"
                        cron = f"{nf.minute} {nf.hour} * * {dow}"
                    note += f"; held until window opens at {nf.hour}:{nf.minute:02d}"
    return {"when": when, "cron": cron, "digest_cron": cron, "weekday_name": name, "cron_note": note, "sweep_cron": sweep, "zone": tz_name}

def routines_of(c):
    """[{kind, id, state, at?}] for routines recorded in tracker.json. v0.3.0 stored {kind: id}; that reads as active.
    Keys are normalized, so a record saved under the routine's name ('tracker-digest') reads as kind 'digest'."""
    rows = []
    for kind, v in (c.get("routines") or {}).items():
        if not v: continue
        if isinstance(v, str): rows.append({"kind": kind_key(kind), "id": v, "state": "active"})
        else:
            row = {"kind": kind_key(kind), "id": v.get("id"), "state": v.get("state") or "active"}
            if v.get("at"): row["at"] = v["at"]
            rows.append(row)
    return rows

def routine_label(r):
    state = {"pending-delete": "deletes itself on its next run"}.get(r["state"], r["state"])
    return f"tracker-{r['kind']} ({r['id']}, {state})"

def kind_key(k):
    """The kit's kind for a routine name or kind: 'tracker-digest', 'Digest' and 'digest' are all 'digest'."""
    k = str(k or "").strip().lower()
    return k[len("tracker-"):] if k.startswith("tracker-") else k

def profile_of(c):
    pr = (c or {}).get("profile")
    return pr if pr in PROFILES else "watch"

def monitor_enabled(c):
    """False only when a story explicitly opts out of a Parallel monitor (monitor: null or monitor.enabled: false)."""
    if not isinstance(c, dict) or "monitor" not in c: return True
    m = c.get("monitor")
    if m is None: return False
    if isinstance(m, dict) and m.get("enabled") is False: return False
    return True

def retirement_mode(c):
    r = (c or {}).get("retirement")
    return r.get("mode") if isinstance(r, dict) and r.get("mode") in RETIRE_MODES else "retire"

def is_custom_kinds(c):
    return profile_of(c) in ("reading-list", "custom")

def norm_kind(k, c=None):
    n = kind_key(k)
    if n in KINDS: return n
    if c is not None and is_custom_kinds(c) and n != "old" and re.fullmatch(NAME_RE, n): return n
    die(f"routine kind must be sweep, digest or push (the routine's name without 'tracker-'), got {k!r}")

def safe_url(u):
    u = str(u or "")
    if re.match(r"^https?://", u, re.I):
        sp = urllib.parse.urlsplit(u)
        port = f":{sp.port}" if sp.port else ""
        return f"{sp.scheme.lower()}://{(sp.hostname or '').lower()}{port}{sp.path}"
    return u[:80]

def scrub(s):
    """Redact token-shaped substrings and URL credentials before writing errors to state.json, log.md or stdout."""
    s = str(s or "")
    s = re.sub(r"(https?://)[^/\s@]+@", r"\1<redacted>@", s)
    s = re.sub(r"(?i)([?&](?:token|key|api[_-]?key|secret|auth|sig|password)=)[^&\s'\"]+", r"\1<redacted>", s)
    s = re.sub(r"\b(whsec|rk|sk|pk)_[A-Za-z0-9+/=_-]{8,}", "<redacted>", s)
    s = re.sub(r"(?i)\bBearer\s+\S+", "Bearer <redacted>", s)
    return re.sub(r"[A-Za-z0-9_\-]{36,}", "<redacted>", s)

def is_blocked_env(name):
    u = str(name or "").upper()
    return u in BLOCKED_ENV_EXACT or any(u.startswith(pre) for pre in BLOCKED_ENV_PREFIXES)

def setup_path(): return os.path.join(ROOT, "_setup.json")
def setup_data():
    try: return load(setup_path(), {}) or {}
    except Corrupt: return {}

def parent_agent_name():
    return str(setup_data().get("parent_agent_name") or "Glimcastor")

def setup_install_id():
    return os.environ.get("TRACKER_INSTALL_ID") or setup_data().get("install_id") or None

def ensure_install_id():
    """Lazily assign an install_id in _setup.json if _setup.json already exists (H1 orphan isolation)."""
    if not os.path.exists(setup_path()): return setup_install_id()
    with global_lock():
        d = load(setup_path(), {}) or {}
        if d.get("install_id"): return d["install_id"]
        iid = "inst_" + secrets.token_hex(8)
        d["install_id"] = iid
        save(setup_path(), d)
        return iid

SETUP_STEPS = ("kit", "parallel", "x", "push", "relay")
def cmd_setup(a):
    """Ensure _setup.json exists with an install_id, optionally record one onboarding step check."""
    os.makedirs(ROOT, exist_ok=True)
    with global_lock():
        d = load(setup_path(), {}) or {}
        if not d.get("install_id"): d["install_id"] = "inst_" + secrets.token_hex(8)
        if getattr(a, "step", None):
            st_val = getattr(a, "status", "ok") or "ok"
            step_key = "push" if a.step == "relay" else a.step
            cur = d.get(step_key) if isinstance(d.get(step_key), dict) else {}
            cur.update({"ok": st_val == "ok", "status": st_val, "checked_at": now().isoformat(timespec="minutes")})
            if getattr(a, "note", None) is not None: cur["note"] = scrub(a.note)[:300]
            d[step_key] = cur
        if getattr(a, "tz", None):
            try: zone(a.tz)
            except Exception: die(f"unknown time zone {a.tz!r} (e.g. America/New_York)")
            d["timezone"] = a.tz
        save(setup_path(), d)
    out({"ok": True, "path": setup_path(), "install_id": d["install_id"], "setup": d})

def slug_ok(s): return isinstance(s, str) and bool(SLUG_ANY.match(s)) and ".." not in s

def slug_arg(s):
    if not slug_ok(s): raise argparse.ArgumentTypeError(f"bad story slug {s!r}: use letters, digits and '-' (no '/', '..' or leading '_' / '.')")
    return s

def same_name(x, y): return " ".join(str(x or "").split()).casefold() == " ".join(str(y or "").split()).casefold()

def safe_cfg(slug):
    """tracker.json, or None when it is missing or unreadable (for commands that scan every story)."""
    try: return load(p(slug, "tracker.json"), None)
    except Corrupt: return None

@contextlib.contextmanager
def story_lock(slug, timeout=30, name=".lock"):
    """Exclusive per-story lock (flock on <slug>/.lock) so two bots never interleave a read-modify-write.
    state.json uses its own lock file (.state.lock), so the two never nest."""
    fd = os.open(p(slug, name), os.O_CREAT | os.O_RDWR, 0o644)
    try:
        t0 = time.time()
        while True:
            try: fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB); break
            except BlockingIOError:
                if time.time() - t0 > timeout: die(f"{slug} is locked by another tracker.py run for {timeout}s; try again")
                time.sleep(0.05)
        yield
    finally: os.close(fd)

def state_lock(slug, timeout=30): return story_lock(slug, timeout, ".state.lock")

@contextlib.contextmanager
def global_lock(timeout=30):
    """Exclusive fleet-wide lock on $TRACKERS_DIR/_global.lock for _global.json and _setup.json."""
    os.makedirs(ROOT, exist_ok=True)
    fd = os.open(os.path.join(ROOT, "_global.lock"), os.O_CREAT | os.O_RDWR, 0o644)
    try:
        t0 = time.time()
        while True:
            try: fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB); break
            except BlockingIOError:
                if time.time() - t0 > timeout: die(f"global lock held by another tracker.py run for {timeout}s; try again")
                time.sleep(0.05)
        yield
    finally: os.close(fd)

def mutate(slug, fn):
    """Re-read tracker.json under the story lock, apply fn(c), save. Commands never save a copy they read before a
    network call, so a concurrent `routine` / `retired` / `status` write is never lost."""
    cfg(slug)
    with story_lock(slug):
        c = cfg(slug); r = fn(c); save(p(slug, "tracker.json"), c)
    return c, r

def gate_note(kind, msg):
    """Remember why a gate skipped instead of answering (orphans reports these). Best effort, never raises."""
    try:
        if os.path.isdir(ROOT):
            with open(os.path.join(ROOT, "_gate_errors.jsonl"), "a") as f:
                f.write(json.dumps({"at": now().isoformat(timespec="minutes"), "slug": GATE["slug"], "agent": GATE["agent"], "kind": kind, "error": msg[:300]}) + "\n")
    except OSError: pass

def gate_skip(msg, kind="error"):
    """The gate never exits with anything but 0, 3 or 5: an error is a quiet skip (3), never a delete."""
    gate_note(kind, msg)
    print(json.dumps({"run": False, "action": "skip", "reason": f"gate error, skipping this run: {msg}", "error": msg})); sys.exit(3)

class Corrupt(Exception): pass

KINDS = ("sweep", "digest", "push")
GATE_ALIASES = {"check": "sweep", "manual": "sweep", "check-now": "sweep", "check_now": "sweep"}   # gate --kind only; routines stay sweep|digest|push
# how long a pending-delete routine may wait for its own next run before `orphans` calls it stuck, in hours:
# a digest fires at least weekly, a sweep at least daily, a push routine only when the relay rings it.
PENDING_MAX_H = {"digest": 8 * 24, "sweep": 26, "push": 2}
GONE = ("cancelled", "not_found")   # monitor states that bill nothing
SLUG_NEW = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
SLUG_ANY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
GATE = {"on": False, "agent": None, "slug": None}

def now(): return dt.datetime.now().astimezone()
def today(): return now().strftime("%Y-%m-%d")
def p(slug, *parts): return os.path.join(ROOT, slug, *parts)

def load(path, default):
    try:
        with open(path) as f: return json.load(f)
    except FileNotFoundError: return default
    except (ValueError, UnicodeDecodeError) as e:
        raise Corrupt(f"{path} is not valid JSON ({str(e)[:80]}); fix it by hand or restore it (log.md has the story's history)")

def save(path, obj):
    """Atomic write: temp file in the same dir, fsync, rename. Keeps the file's mode; never leaves a temp file behind."""
    d = os.path.dirname(path); os.makedirs(d, exist_ok=True)
    mode = os.stat(path).st_mode & 0o777 if os.path.exists(path) else 0o644
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp-")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(obj, f, indent=1); f.flush(); os.fsync(f.fileno())
        os.chmod(tmp, mode); os.replace(tmp, path)
    except BaseException:
        try: os.unlink(tmp)
        except OSError: pass
        raise

def cfg(slug):
    if not slug_ok(slug): die(f"bad story slug {slug!r}")
    c = load(p(slug, "tracker.json"), None)
    if c is None: die(f"no tracker '{slug}' in {ROOT}")
    return c

def st(slug):
    if not slug_ok(slug): die(f"bad story slug {slug!r}")
    s = load(p(slug, "state.json"), {})
    s.setdefault("seen", []); s.setdefault("cursor", {}); s.setdefault("budget", {})
    s.setdefault("stale", None); s.setdefault("warnings_surfaced", [])
    return s

def die(msg, code=2):
    if GATE["on"]: gate_skip(msg)
    print(json.dumps({"error": msg})); sys.exit(code)

def out(obj): print(json.dumps(obj, indent=1, ensure_ascii=False))

def cmd_runlog(a):
    """v0.5.4/v0.6.0: one heartbeat line per run, quiet runs included, so a run that sent nothing still shows in log.md and state.json."""
    c = cfg(a.slug); kind = kind_key(a.kind)
    if kind in GATE_ALIASES: kind = "check"
    if kind not in KINDS + ("check",):
        if not (is_custom_kinds(c) and re.fullmatch(NAME_RE, kind)):
            die(f"--kind must be sweep, digest, push or check (manual), got {a.kind!r}")
    counts = {}
    for kv in a.count or []:
        k, _, v = kv.partition("=")
        k = k.strip().lower()
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,23}", k) or not v.strip().isdigit(): die(f"--count wants NAME=N (a number), got {kv!r}")
        counts[k] = int(v)
    res = (a.result or "").strip().lower() or ("sent" if any(counts.get(k) for k in ("alert", "alerts", "items", "digest", "sent")) else "quiet")
    if not re.fullmatch(r"[a-z][a-z \-]{0,23}", res): die("--result wants one short word or two, e.g. quiet, sent, shadow, error")
    t = now(); parts = [f"{k} {v}" for k, v in counts.items()]
    line = f"run {kind}: {', '.join(parts) + ', ' if parts else ''}{res}" + (f" ({scrub(a.note.strip())[:160]})" if a.note else "")
    with state_lock(a.slug):
        s_ = st(a.slug); runs = s_.setdefault("runs", {})
        rec = {"at": t.isoformat(timespec="minutes"), "result": res, **({"counts": counts} if counts else {})}
        prev_r = runs.get(kind) or {}
        streak = (prev_r.get("error_streak", 0) + 1) if res == "error" else 0
        runs[kind] = {**rec, "n": prev_r.get("n", 0) + 1, **({"error_streak": streak} if streak else {})}
        s_["last_run"] = {**rec, "kind": kind}
        s_["error_streak"] = (s_.get("error_streak", 0) + 1) if res == "error" else 0
        # v0.6.0 (H7): a non-shadow, non-error digest/reading-list run satisfies today's slot even when quiet
        if has_digest(c) and not shadow_on(c) and res not in ("shadow", "error") and (kind == "digest" or (profile_of(c) == "reading-list" and kind != "check")):
            s_["last_digest_slot_at"] = t.isoformat(timespec="minutes")
        save(p(a.slug, "state.json"), s_)
    log_line(a.slug, line)
    out({"ok": True, "logged": line, "last_run": s_["last_run"], **({"last_digest_slot_at": s_["last_digest_slot_at"]} if s_.get("last_digest_slot_at") else {})})

def log_line(slug, text):
    clean = " ".join(str(text).splitlines()).strip()
    with open(p(slug, "log.md"), "a") as f: f.write(f"- {now().strftime('%Y-%m-%d %H:%M %Z')} {clean}\n")

def cmd_log(a):
    cfg(a.slug)
    if "\n" in a.text or "\r" in a.text:
        die("log text must be a single line (check for unclosed shell quotes)")
    log_line(a.slug, scrub(a.text))
    out({"ok": True})

def cmd_new(a):
    if not SLUG_NEW.match(a.slug): die(f"slug must be lowercase letters, digits and '-' (max 64), got {a.slug!r}")
    if os.path.exists(p(a.slug, "tracker.json")): die(f"tracker '{a.slug}' exists")
    if a.weekday is not None and a.mode != "event" and (a.every_days or 1) % 7:
        die("--weekday needs --every-days 7 (or 14, 21...); a weekday on a daily or N-day digest is ignored by `due`")
    if not 0 <= a.hour <= 23: die("--hour must be 0-23 (the owner's local time)")
    minute = getattr(a, "minute", 0) or 0
    if not 0 <= minute <= 59: die("--minute must be 0-59")
    prof = getattr(a, "profile", "watch") or "watch"
    want_mon = bool(getattr(a, "monitor", False))
    no_mon_flag = bool(getattr(a, "no_monitor", False))
    if want_mon and no_mon_flag: die("cannot pass both --monitor and --no-monitor")
    no_mon = not want_mon
    ret_mode = getattr(a, "retirement", None) or "retire"
    rep_kind = getattr(a, "report_kind", None)
    os.makedirs(p(a.slug, "reports"), exist_ok=True)
    os.makedirs(p(a.slug, "scripts"), exist_ok=True)
    sched = {"every_days": a.every_days, "hour": a.hour, "weekday": a.weekday, **({"minute": minute} if minute else {})} if a.mode != "event" else None
    affects = (getattr(a, "affects", None) or "").strip()
    c = {"slug": a.slug, "title": a.title, "profile": prof, "status": "active", "created": now().isoformat(timespec="minutes"),
         "intake": {"text": a.intake_text, "url": a.intake_url},
         "mode": a.mode,
         "schedule": sched,
         "monitor": None if no_mon else {"id": None, "query": None, "frequency": None, "processor": "lite"},
         "bar": {"material": [], "noise": []},
         "x": {"keep": [], "watch": [], "keywords": [], "min_likes": 50},
         "affects_you": affects, "caps": DEFAULT_CAPS,
         "host": a.host, "owner": {"agent_id": None, "agent_name": None}, "routines": {},
         "retirement": {"mode": ret_mode, "keep_history": ret_mode == "unenroll"}}
    if prof == "reading-list":
        c["dedup"] = {"own_days": 30}
        c["extensions"] = {"report": {"kind": rep_kind or "reading-list", "no_framing": True, "require_opened": False, "require_why": False}}
    elif rep_kind == "reading-list":
        c["extensions"] = {"report": {"kind": "reading-list", "no_framing": True, "require_opened": False, "require_why": False}}
    elif rep_kind:
        c["extensions"] = {"report": {"kind": rep_kind}}
    elif prof == "custom":
        c["extensions"] = {"report": {"kind": "custom"}}
    ip = getattr(a, "interest_profile", None)
    if ip:
        fp = p(a.slug, "interests.md") if ip in ("default", "true", "yes") else ip
        c["interest_profile"] = {"file": fp}
        if ip in ("default", "true", "yes") and not os.path.exists(fp):
            _write_text_atomic(fp, _default_interests_md(c))
    ensure_install_id()
    save(p(a.slug, "tracker.json"), c); save(p(a.slug, "state.json"), st(a.slug))
    with open(p(a.slug, "baseline.md"), "w") as f:
        f.write(f"# {a.title}: baseline\nKnown facts as of {today()}. Each line: fact | source link (opened) | source date.\n\n")
    log_line(a.slug, f"created (profile {prof}" + (", no monitor" if no_mon else "") + ")")
    out({"ok": True, "dir": p(a.slug), "profile": prof, "monitor_enabled": not no_mon})

def setpath(obj, dotted, val):
    keys = dotted.split("."); cur = obj
    for k in keys[:-1]:
        if not isinstance(cur.get(k), dict): cur[k] = {}
        cur = cur[k]
    cur[keys[-1]] = val

def _validate_dedup_field(sub, val):
    pos_num = lambda x: not isinstance(x, bool) and isinstance(x, (int, float)) and math.isfinite(x) and x > 0
    if "." in sub or sub not in ("own_days", "alert_guard_min", "allow", "read_from", "sent_file", "check_digests"):
        die(f"unknown dedup field {sub!r} (allowed: own_days, alert_guard_min, allow, read_from, sent_file, check_digests)")
    if sub == "own_days":
        if not pos_num(val): die("dedup.own_days must be a positive number of days")
    elif sub == "alert_guard_min":
        if not pos_num(val): die("dedup.alert_guard_min must be a positive number of minutes")
    elif sub == "allow":
        if not isinstance(val, list) or not all(isinstance(x, str) and x.strip() for x in val):
            die('dedup.allow must be a JSON list of non-empty host or URL prefixes (e.g. ["status.example.com"])')
    elif sub == "sent_file":
        if not isinstance(val, str) or not val.strip():
            die("dedup.sent_file must be a non-empty file path string")
    elif sub == "check_digests":
        if not isinstance(val, bool):
            die("dedup.check_digests must be true or false")
    elif sub == "read_from":
        if not isinstance(val, list):
            die('dedup.read_from must be a JSON list of slugs or {"slug":"...","days":7,"kinds":["alert"]} objects')
        for x in val:
            if isinstance(x, str) and x.strip(): continue
            if isinstance(x, dict) and isinstance(x.get("slug"), str) and x["slug"].strip():
                if x.get("days") is not None and not pos_num(x["days"]):
                    die('dedup.read_from days must be a positive number (e.g. 7, not "7d")')
                if x.get("kinds") is not None and (not isinstance(x["kinds"], list) or not all(isinstance(kk, str) and kk.strip() for kk in x["kinds"])):
                    die('dedup.read_from kinds must be a list of strings (e.g. ["alert"])')
                continue
            die('dedup.read_from must be a JSON list of slugs or {"slug":"...","days":7,"kinds":["alert"]} objects')

def cmd_set(a):
    def f(c):
        for kv in a.pairs:
            k, _, v = kv.partition("=")
            try: val = json.loads(v)
            except json.JSONDecodeError: val = v
            if k == "dedup":
                if val is not None and not isinstance(val, dict):
                    die("dedup must be a JSON object or null")
                if isinstance(val, dict):
                    for dk, dv in val.items():
                        if dv is not None: _validate_dedup_field(dk, dv)
            elif k.startswith("dedup."):
                _validate_dedup_field(k[len("dedup."):], val)
            if k.startswith("schedule."):
                sub = k[len("schedule."):]
                if sub not in ("every_days", "hour", "minute", "weekday"):
                    die(f"unknown schedule field {sub!r} (allowed: every_days, hour, minute, weekday)")
                if sub == "hour" and (isinstance(val, bool) or not isinstance(val, int) or not 0 <= val <= 23):
                    die("schedule.hour must be an integer 0-23")
                if sub == "minute" and (isinstance(val, bool) or not isinstance(val, int) or not 0 <= val <= 59):
                    die("schedule.minute must be an integer 0-59")
                if sub == "every_days" and val is not None and (isinstance(val, bool) or not isinstance(val, int) or val < 1):
                    die("schedule.every_days must be a positive integer")
                if sub == "weekday" and val is not None and (isinstance(val, bool) or not isinstance(val, int) or not 0 <= val <= 6):
                    die("schedule.weekday must be an integer 0-6 (Monday=0) or null")
                if c.get("schedule") is None: c["schedule"] = {"every_days": 1, "hour": 8, "weekday": None}
            old_mid = (c.get("monitor") or {}).get("id")
            if k == "monitor" and old_mid and (val is None or (isinstance(val, dict) and (val.get("enabled") is False or not val.get("id")))):
                die(f"{a.slug} still tracks Parallel monitor {old_mid}: cancel it first (parallel-cli monitor cancel {old_mid}), then `set {a.slug} monitor.id=null monitor=null`; otherwise it keeps billing where `orphans` can't see it")
            if k == "monitor.enabled" and val is False and old_mid:
                die(f"{a.slug} still tracks Parallel monitor {old_mid}: cancel it first (parallel-cli monitor cancel {old_mid}), then `set {a.slug} monitor.id=null monitor=null`; otherwise it keeps billing where `orphans` can't see it")
            if k == "monitor.id" and old_mid and not val:
                ms = monitor_status(old_mid)
                if ms is not None and ms not in GONE:
                    die(f"{a.slug} still tracks active Parallel monitor {old_mid} (status: {ms}): cancel it first (parallel-cli monitor cancel {old_mid}) before clearing monitor.id")
            if k.startswith("monitor.") and not isinstance(c.get("monitor"), dict):
                if val is None or (k == "monitor.enabled" and val is False): continue
                c["monitor"] = {"id": None, "query": None, "frequency": None, "processor": "lite"}
            setpath(c, k, val)
    mutate(a.slug, f); out({"ok": True})

def cli_json(args):
    try:
        r = subprocess.run([CLI, *args, "--json"], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as e:
        die(f"parallel-cli {' '.join(args[:2])} failed: {scrub(str(e))[:400]}", 4)
    if r.returncode != 0:
        die(f"parallel-cli {' '.join(args[:2])} failed: {scrub((r.stderr or r.stdout).strip())[:400]}", 4)
    i = r.stdout.find("{")
    if i < 0: die(f"parallel-cli {' '.join(args[:2])} returned non-JSON: {scrub(r.stdout.strip())[:200]}", 4)
    try: return json.loads(r.stdout[i:])
    except ValueError as e: die(f"parallel-cli {' '.join(args[:2])} returned bad JSON: {e}", 4)

def cli_try(args):
    """cli_json that returns None on any failure instead of exiting (for best-effort second opinions)."""
    try:
        r = subprocess.run([CLI, *args, "--json"], capture_output=True, text=True, timeout=60)
        if r.returncode: return None
        return json.loads(r.stdout[r.stdout.find("{"):])
    except (OSError, subprocess.SubprocessError, ValueError): return None

def parse_ts(ts):
    """An API timestamp (Z or offset, any fraction) as an aware datetime."""
    return dt.datetime.fromisoformat(str(ts).replace("Z", "+00:00"))

def newest_ts(tss):
    """The newest of several API timestamps (None and junk skipped), as the original string; None when there is none."""
    best = None
    for x in tss:
        if not x: continue
        try: d_ = parse_ts(x)
        except ValueError: continue
        if d_.tzinfo is None: d_ = d_.replace(tzinfo=dt.timezone.utc)
        if best is None or d_ > best[0]: best = (d_, x)
    return best[1] if best else None

def freq_hours(f):
    if not f: return 24
    f = {"hourly": "1h", "daily": "1d", "weekly": "1w", "every_two_weeks": "2w"}.get(f, f)
    return int(f[:-1]) * FREQ_HOURS[f[-1]]

def cmd_events(a):
    c, s = cfg(a.slug), st(a.slug)
    if not monitor_enabled(c):
        info = s.get("pending_info") or {}
        pend = [{"event_id": x, **info.get(x, {})} for x in s.get("pending") or []]
        out({"slug": a.slug, "monitor": None, "monitor_enabled": False, "events": [], "pending": pend,
             "note": "monitor-free story; use `tracker.py source run <slug>` for new items"}); return
    mid = (c.get("monitor") or {}).get("id")
    if not mid: die("tracker has no monitor id")
    if s["cursor"].get("monitor") != mid:   # new or replaced monitor: old completion times don't apply
        s["cursor"] = {"monitor": mid}
    seen = set(s["seen"]); new, errors, completions, warnings = [], [], [], []
    cursor, pages, hit_seen = None, 0, False
    # Boundary = ids of the newest page returned by the previous `events` call. Paging stops on the page that
    # contains one of them (everything older was already returned, or is pre-baseline history). Seen ids are
    # skipped wherever they sit, so marking one event never hides older unmarked ones.
    boundary = set(s["cursor"].get("boundary") or []); page_new_ids = []
    while pages < 10 and not hit_seen:
        args = ["monitor", "events", mid, "--limit", str(a.limit), "--include-completions"]
        if cursor: args += ["--cursor", cursor]
        d = cli_json(args); pages += 1
        for w in d.get("warnings") or []:
            if w not in warnings: warnings.append(w)
        for e in d.get("events", []):
            t = e.get("event_type")
            if t == "completion": completions.append(e.get("timestamp")); continue
            eid = e.get("event_id") or e.get("id") or f"{t}:{e.get('timestamp')}"
            if eid in seen: continue
            if t == "error":
                errors.append({"id": eid, "message": e.get("error_message") or e.get("error"), "at": e.get("timestamp")}); continue
            o = e.get("output") or e.get("changed_output") or {}
            if not isinstance(o, dict): o = {"content": o}
            basis = o.get("basis") or e.get("basis") or []
            cites = []
            for b in basis:
                if not isinstance(b, dict): continue
                for ci in b.get("citations") or []:
                    if isinstance(ci, str):
                        cites.append({"url": ci, "title": None, "excerpt": ""})
                    elif isinstance(ci, dict):
                        cites.append({"url": ci.get("url"), "title": ci.get("title"), "excerpt": (ci.get("excerpts") or [""])[0][:400]})
            raw_c = o.get("content")
            if raw_c is None and "changed_output" in e:
                body = {k: v for k, v in o.items() if k != "basis"}
                raw_c = body if body else None
            content = raw_c if isinstance(raw_c, str) else (json.dumps(raw_c, ensure_ascii=False) if raw_c is not None else None)
            item = {"event_id": eid, "group": e.get("event_group_id"), "event_date": e.get("event_date"),
                    "content": content, "confidence": [b.get("confidence") for b in basis if isinstance(b, dict)],
                    "citations": cites}
            if t == "snapshot" or "previous_output" in e:
                item["event_type"] = t or "snapshot"
                prev = e.get("previous_output")
                if prev is not None:
                    prev_c = prev.get("content") if isinstance(prev, dict) and "content" in prev else prev
                    item["previous_content"] = prev_c if isinstance(prev_c, str) else json.dumps(prev_c, ensure_ascii=False)
            new.append(item)
        page_ids = [e.get("event_id") or e.get("id") or f"{e.get('event_type')}:{e.get('timestamp')}"
                    for e in d.get("events", []) if e.get("event_type") != "completion"]
        if boundary and set(page_ids) & boundary: hit_seen = True   # reached events an earlier call already returned
        page_new_ids += page_ids
        cursor = d.get("next_cursor")
        if not cursor or not boundary: break   # first run: one page is the baseline
    last = newest_ts([*completions, s["cursor"].get("last_completion")])
    stale_after = 2.5 * stale_freq_h(c) + 1   # the slower of the day and night cadence
    age = lambda ts: (dt.datetime.now(dt.timezone.utc) - parse_ts(ts)).total_seconds() / 3600
    # v0.5.2: the events feed can stop listing completions while the monitor keeps running (seen Dec 8: a 4-day-old newest
    # completion, last_run_at that morning). Before calling it stale, or with no completion at all, ask the monitor itself.
    if not last or age(last) > stale_after:
        mg = cli_json(["monitor", "get", mid]) if not last else cli_try(["monitor", "get", mid])
        last = newest_ts([last, (mg or {}).get("last_run_at")])
    real_stale = bool(last) and age(last) > stale_after
    wi = window_info(c); stale = real_stale and not wi["quiet"]   # no stale notices in quiet hours
    if last: s["cursor"]["last_completion"] = last
    stale_closed = False
    fresh_w = [w for w in warnings if json.dumps(w) not in s["warnings_surfaced"]]
    if page_new_ids:   # newest-first: the ids of the newest page scanned become the next boundary
        s["cursor"]["boundary"] = page_new_ids[:200]
    mon_pending = [e["event_id"] for e in new] + [e["id"] for e in errors]; t_ = now().isoformat(timespec="minutes")
    with state_lock(a.slug):   # re-read: a source run or mark may have written since we started paging
        s2 = st(a.slug); s2["cursor"] = s["cursor"]
        s2["warnings_surfaced"] = s2.get("warnings_surfaced", []) + [json.dumps(w) for w in fresh_w if json.dumps(w) not in s2.get("warnings_surfaced", [])]
        if not real_stale and s2.get("stale"):
            s2["stale"] = None; stale_closed = True; log_line(a.slug, "stale episode closed")
        info = s2.setdefault("pending_info", {})
        for k in [k for k in info if not k.startswith("src:") and k not in mon_pending]: info.pop(k)
        for e in new: info[e["event_id"]] = {"source": "monitor", "content": (e.get("content") or "")[:300], "urls": [x["url"] for x in e["citations"] if x.get("url")][:3], "at": t_}
        s2["pending"] = mon_pending + [x for x in s2.get("pending", []) if x.startswith("src:")]
        save(p(a.slug, "state.json"), s2); s = s2
    src_pending = [x for x in s["pending"] if x.startswith("src:")]
    out({"tracker": a.slug, "monitor": mid, "first_run": not any(not x.startswith("src:") for x in s["seen"]), "new_events": new, "errors": errors,
         "new_warnings": fresh_w, "last_completion_utc": last, "stale": stale, "stale_episode_open": bool(s.get("stale")),
         "stale_closed": stale_closed, "pages": pages, **({"active_hours": wi} if wi["set"] else {}),
         **({"quiet_stale_suppressed": True} if real_stale and not stale else {}),
         **({"source_events_pending": len(src_pending)} if src_pending else {}), **({"shadow": True} if shadow_on(c) else {})})

def resolve(pending, ref):
    if ref in pending or ref.startswith("mevt_") and len(ref) > 40: return ref
    hits = [e for e in pending if e.endswith(ref)]
    if len(hits) != 1: die(f"'{ref}' matches {len(hits)} pending events; pass a full id or a unique suffix")
    return hits[0]

def cmd_mark(a):
    cfg(a.slug)
    with state_lock(a.slug):
        s = st(a.slug); pending = s.get("pending", [])
        a.ids = list(pending) if a.ids == ["all"] else [resolve(pending, r) for r in a.ids]
        if not a.ids: die("nothing to mark")
        s["pending"] = [e for e in pending if e not in a.ids]
        info = s.setdefault("pending_info", {}); led = s.setdefault("ledger", []); t = now().isoformat(timespec="minutes"); metrics = []
        for eid in a.ids:
            tgt = s.setdefault("src_seen", []) if eid.startswith("src:") else s["seen"]
            if eid not in tgt: tgt.append(eid)
            inf = info.pop(eid, {})
            led.append({"id": eid, "outcome": a.outcome, "at": t, **{k: inf[k] for k in ("source", "content", "urls") if k in inf}})
            if a.outcome == "alert" and "metric_value" in inf: metrics.append((inf["source"], inf["metric_value"]))
        for name, val_ in metrics:   # an alerted numeric metric becomes the reference for the next move
            ss = s.setdefault("sources", {}).setdefault(name, {"seen": []}); ss.update(ref_value=val_, ref_at=t, alerted_on=today())
        s["seen"] = s["seen"][-500:]; s["src_seen"] = s.get("src_seen", [])[-1000:]; s["ledger"] = led[-300:]
        mon = [i for i in a.ids if not i.startswith("src:")]
        if mon: s["cursor"]["last_handled"] = mon[0]; s["cursor"]["at"] = t
        save(p(a.slug, "state.json"), s)
    log_line(a.slug, f"{a.outcome}: {' '.join(i[-12:] for i in a.ids)}")
    out({"ok": True, "seen": len(s["seen"]), **({"sources_seen": len(s["src_seen"])} if s.get("src_seen") else {})})

def story_caps(c):
    """Base caps, then tracker.json caps, then the story's extensions caps (v0.5.2)."""
    return {**DEFAULT_CAPS, **(c.get("caps") or {}), **(ext_of(c).get("caps") or {})}

def budget_caps(c, kind):
    """(per-day cap, per-event cap or None) for x|tl|alert or call:<name> (the call's `limits` in the story's extensions)."""
    caps = story_caps(c)
    if kind.startswith("call:"):
        call = next((x for x in (ext_of(c).get("calls") or []) if x.get("name") == kind[5:]), None)
        if not call: die(f"no call named {kind[5:]!r} in {c.get('title') or 'this story'}'s extensions (tracker.py ext <slug> show)")
        lim = call.get("limits") or {}; return lim.get("per_day"), lim.get("per_event")
    return {"x": caps["x_reads_per_day"], "tl": caps["tl_checks_per_day"], "alert": caps["alerts_per_day"]}[kind], (caps["x_reads_per_event"] if kind == "x" else None)

def budget_left(c, s):
    """What is left today, for the gate and status: x, tl, alert and each call with a per_day limit."""
    b = s.get("budget") or {}; fresh = b.get("date") == today(); g = load(os.path.join(ROOT, "_global.json"), {})
    gx = g.get("x", 0) if g.get("date") == today() else 0
    left = {}
    for k in ("x", "tl", "alert"):
        cap = budget_caps(c, k)[0]; left[k] = max(0, cap - (b.get(k, 0) if fresh else 0))
    left["x"] = min(left["x"], max(0, GLOBAL_X_CAP - gx))
    calls = {x["name"]: max(0, x["limits"]["per_day"] - (b.get("call:" + x["name"], 0) if fresh else 0)) for x in ext_of(c).get("calls") or [] if (x.get("limits") or {}).get("per_day")}
    return {**left, **({"calls": calls} if calls else {})}

def cmd_budget(a):
    c = cfg(a.slug)
    kind = a.kind
    if kind not in ("x", "tl", "alert") and not kind.startswith("call:"): die("KIND must be x, tl, alert or call:<name>")
    cap, ev_cap = budget_caps(c, kind)
    lock_ctx = global_lock() if kind == "x" else contextlib.nullcontext()
    with lock_ctx, state_lock(a.slug):
        s = st(a.slug); b = s["budget"]
        if b.get("date") != today(): b.clear(); b["date"] = today()
        g = load(os.path.join(ROOT, "_global.json"), {})
        if g.get("date") != today(): g = {"date": today(), "x": 0}
        used = b.get(kind, 0); evs = b.setdefault("events", {}).setdefault(kind, {})
        ev_used = evs.get(a.event, 0) if a.event else None
        ok = (cap is None or used + a.use <= cap) and (a.kind != "x" or g["x"] + a.use <= GLOBAL_X_CAP) and not (ev_cap is not None and a.event and ev_used + a.use > ev_cap)
        if ok and a.use:
            b[kind] = used + a.use
            if a.event: evs[a.event] = ev_used + a.use; b["events"][kind] = dict(list(evs.items())[-100:])
            save(p(a.slug, "state.json"), s)
            if a.kind == "x": g["x"] += a.use; save(os.path.join(ROOT, "_global.json"), g)
        now_used = b.get(kind, 0)
        ev_now = evs.get(a.event, 0) if a.event else None
        gx_now = g["x"]
    out({"kind": kind, "used": now_used, "cap": cap, **({"left": max(0, cap - now_used)} if cap is not None else {}), "global_x": gx_now, "global_x_cap": GLOBAL_X_CAP, "ok": ok,
         **({"event": a.event, "event_used": ev_now, "event_cap": ev_cap} if a.event else {}),
         **({"note": f"{kind} has a per-event cap of {ev_cap}: pass --event <id> to enforce it"} if ev_cap is not None and not a.event else {}),
         **({"counter": "separate: a call's limits never draw on the base tl, x or alert budgets; spend base tl only for the base timeline check"} if kind.startswith("call:")
            else {"counter": "base tl budget (caps.tl_checks_per_day); an extension call with its own limits counts under call:<name>, not here"} if kind == "tl" else {})})
    if not ok: sys.exit(3)

def extract_md_links(text):
    """Extract [(title, url)] for markdown links plus (None, url) for bare URLs, preserving order."""
    items, seen = [], set()
    for m in re.finditer(r"\[([^\]]+)\]\((https?://[^\s)]+)\)", text):
        u = m.group(2).rstrip("/.,")
        if u not in seen: seen.add(u); items.append((m.group(1).strip()[:200], u))
    for u in re.findall(r"https?://[^\s)\]>]+", text):
        u2 = u.rstrip("/.,")
        if u2 not in seen: seen.add(u2); items.append((None, u2))
    return items

def _norm_url_path(path):
    """Decode percent-encoding, resolve dot-segments (e.g. /metrics/%2e%2e/outside -> /outside), and trim trailing slash."""
    if not path: return ""
    np = posixpath.normpath(urllib.parse.unquote(path))
    if not np.startswith("/"): np = "/" + np
    return "" if np == "/" else np.rstrip("/")

def _repeat_allow_url(c, u):
    """True when a URL is allowed to repeat (dedup.allow host/path prefixes, or enabled json threshold link_url/url)."""
    raw_u = str(u or "").strip().rstrip(".,")
    if not raw_u: return False
    # Parse raw URL directly (not canon_url's ?url= unwrap) so a host cannot spoof an allowed host via ?url=/?u=.
    sp = urllib.parse.urlsplit(raw_u)
    thost = (sp.hostname or "").lower()
    tpath = _norm_url_path(sp.path)
    if not thost or sp.scheme.lower() not in ("http", "https"): return False
    allow = (c.get("dedup") or {}).get("allow") if isinstance(c.get("dedup"), dict) else None
    if isinstance(allow, list):
        for pref in allow:
            if not isinstance(pref, str): continue
            pref = pref.strip()
            if not pref: continue
            if re.match(r"^https?://", pref, re.I):
                pp = urllib.parse.urlsplit(pref)
                phost = (pp.hostname or "").lower()
                if not phost or thost != phost: continue
                ppath = _norm_url_path(pp.path)
                if not ppath or tpath == ppath or tpath.startswith(ppath + "/"):
                    return True
            else:
                host_, sep, rest = pref.partition("/")
                host_ = host_.lower().strip()
                if not host_: continue
                if thost != host_ and not thost.endswith("." + host_): continue
                ppath = _norm_url_path("/" + rest) if (sep and rest.strip("/")) else ""
                if not ppath or tpath == ppath or tpath.startswith(ppath + "/"):
                    return True
    has_wrap_param = any(k in ("url", "u") and re.match(r"https?://", v, re.I) for k, v in urllib.parse.parse_qsl(sp.query, keep_blank_values=True))
    if not has_wrap_param:
        nu = norm_link(raw_u)
        for src in ext_of(c).get("sources") or []:
            if isinstance(src, dict) and src.get("enabled", True) and src.get("type") == "json" and src.get("value_path"):
                mu = src.get("link_url") or src.get("url")
                if mu:
                    msp = urllib.parse.urlsplit(str(mu).strip())
                    if (msp.hostname or "").lower() == thost and _norm_url_path(msp.path) == tpath and norm_link(mu) == nu:
                        return True
    return False

def cmd_report(a):
    c = cfg(a.slug); s = st(a.slug)
    with open(a.file) as f: text = f.read()
    kind = resolve_report_kind(c, text, a.kind, for_report=True)
    lres, hard_probs, all_probs = lint_text(a.slug, c, s, text, explicit_kind=kind)
    if hard_probs:
        out({"ok": False, "error": "report blocked by hard floor", "kind": kind, "problems": hard_probs}); sys.exit(3)
    if getattr(a, "strict", False) and all_probs:
        out({"ok": False, "error": "report failed lint (--strict)", "kind": kind, "problems": all_probs}); sys.exit(3)
    shadow = bool(a.shadow) or shadow_on(c)
    links = extract_md_links(text)
    def _write_report(d):
        os.makedirs(d, exist_ok=True)
        base = now().strftime('%Y-%m-%d-%H%M') + ("-" + kind if c.get("mode") == "both" else ""); n = 1
        while True:
            dst = os.path.join(d, f"{base}.md" if n == 1 else f"{base}-{n}.md")
            try:
                fd = os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
                with os.fdopen(fd, "w") as g: g.write(text)
                return dst
            except FileExistsError:
                n += 1
    if shadow:
        dst = _write_report(p(a.slug, "reports", "shadow"))
        log_line(a.slug, f"shadow {kind} drafted, not sent -> shadow/{os.path.basename(dst)}")
        out({"ok": True, "path": dst, "kind": kind, "shadow": True, "sent": False, "lint_ok": not all_probs,
             **({"lint_problems": all_probs} if all_probs else {})}); return
    # Duplicate guard + archive write + state/sent update under ONE state_lock (no TOCTOU race).
    with state_lock(a.slug):
        if kind == "alert" and links and not getattr(a, "allow_repeat", False):
            dd = c.get("dedup") if isinstance(c.get("dedup"), dict) else {}
            raw_gm = dd.get("alert_guard_min")
            try: guard_min = float(raw_gm) if raw_gm is not None else float(ALERT_DUP_GUARD_MIN)
            except (TypeError, ValueError): guard_min = float(ALERT_DUP_GUARD_MIN)
            if not math.isfinite(guard_min) or guard_min <= 0: guard_min = float(ALERT_DUP_GUARD_MIN)
            idx = read_sent_index(a.slug, c, guard_min / 1440.0, kinds=["alert"])
            for ti, u in links:
                if _repeat_allow_url(c, u): continue
                for k in link_keys(u):
                    if k in idx:
                        hit = idx[k]
                        out({"ok": False, "error": f"duplicate alert: {u} already sent at {hit.get('at') or '?'}",
                             "kind": kind, "url": u, "sent_at": hit.get("at"), "hint": "pass --allow-repeat to override"}); sys.exit(3)
        dst = _write_report(p(a.slug, "reports"))
        t_now = now()
        t = t_now.isoformat(timespec="minutes")
        t_sent = t_now.isoformat(timespec="seconds")
        s = st(a.slug); s["last_report_at"] = t
        if kind in ("digest", "reading-list"):
            s["last_digest_at"] = t; s["last_digest_slot_at"] = t
        else:
            al = s.setdefault("alert_links", [])
            al += [{"url": u, "at": t_sent} for _, u in links]
            s["alert_links"] = al[-300:]
        save(p(a.slug, "state.json"), s)
        if links:
            _append_sent_unlocked(a.slug, c, [{"url": u, "title": ti, "kind": kind, "at": t_sent, "date": today()} for ti, u in links])
    log_line(a.slug, f"{kind} sent -> {os.path.basename(dst)}" + ("" if not all_probs else f" (lint warnings: {len(all_probs)})"))
    out({"ok": True, "path": dst, "kind": kind, "lint_ok": not all_probs, "sent_recorded": len(links),
         **({"lint_problems": all_probs} if all_probs else {})})

def last_slot(c, t):
    tz_name = configured_zone_name(c)
    if tz_name: t = t.astimezone(zone(tz_name))
    sc = c.get("schedule") or {}; every, hour, minute, wd = sc.get("every_days") or 1, sc.get("hour", 8), sc.get("minute", 0) or 0, sc.get("weekday")
    cand = t.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if cand > t: cand -= dt.timedelta(days=1)
    if wd is not None and every % 7 == 0:
        while cand.weekday() != wd: cand -= dt.timedelta(days=1)
    return cand

def story_anchor(c):
    """When the story started reporting here: an adopted story's cutover (or adoption), else its creation time."""
    ad = c.get("adopted") or {}
    for v in (ad.get("cutover_at"), ad.get("at"), c.get("created")):
        try:
            if v: return dt.datetime.fromisoformat(v)
        except (TypeError, ValueError): pass
    return None

def is_due(c, s, t):
    """Digest due now? Mode both counts only digests (alerts don't reset it). With active hours that hold alerts, a
    digest never goes out in quiet hours, and one whose slot fell in quiet hours is due when the window opens."""
    tz_name = configured_zone_name(c)
    if tz_name: t = t.astimezone(zone(tz_name))
    sc = c.get("schedule") or {}
    every, hour, minute, wd = sc.get("every_days") or 1, sc.get("hour", 8), sc.get("minute", 0) or 0, sc.get("weekday")
    ah = ah_of(c); hold = bool(ah) and ah.get("quiet_alerts", "hold") == "hold"
    if hold and not in_window(ah, t): return False
    last = newest_ts([s.get("last_digest_at"), s.get("last_digest_slot_at"), s.get("last_report_at") if c.get("mode") == "scheduled" else None])
    lt = dt.datetime.fromisoformat(last) if last else None
    if lt is not None:
        lt = lt.astimezone(t.tzinfo) if lt.tzinfo else lt.replace(tzinfo=t.tzinfo)
    if not lt:   # v0.5.3: no digest yet: the first one is the first slot after the story was created or adopted
        anc = story_anchor(c)
        if anc is not None:
            anc = anc.astimezone(t.tzinfo) if anc.tzinfo else anc.replace(tzinfo=t.tzinfo)
            if last_slot(c, t) < anc: return False
    if (t.hour, t.minute) >= (hour, minute) and not (wd is not None and every % 7 == 0 and t.weekday() != wd):
        if not lt or (t.date() - lt.date()).days >= every: return True
    if hold:   # the slot fell in quiet hours: due at the window's next opening, within a day
        slot = last_slot(c, t)
        if not in_window(ah, slot) and t - slot < dt.timedelta(hours=24) and (not lt or (lt < slot and slot - lt > dt.timedelta(days=every, hours=-20))): return True
    return False

def trackers():
    if not os.path.isdir(ROOT): return []
    return sorted(d for d in os.listdir(ROOT) if os.path.exists(p(d, "tracker.json")))

def host(c): return c.get("host") or "parent"

def cmd_due(a):
    t = now(); due = []
    for slug in trackers():
        c = safe_cfg(slug)
        if c is None: continue
        if a.slug and slug not in a.slug: continue
        if a.host and host(c) != a.host: continue
        if c.get("status") == "active" and has_digest(c) and is_due(c, st(slug), t): due.append(slug)
    out({"due": due, "at": t.isoformat(timespec="minutes")})

def _effective_age_h(c, start_dt, t):
    raw = (t - start_dt).total_seconds() / 3600
    ah = ah_of(c)
    if ah and ah.get("quiet_alerts", "hold") == "hold" and parse_days(ah.get("days")) and not (c.get("health") or {}).get("max_gap_h"):
        if not in_window(ah, t):
            pf = prev_flip(ah, t)
            if pf: return max(0.0, (pf - start_dt).total_seconds() / 3600)
        else:
            open_dt = prev_flip(ah, t)
            prev_close = prev_flip(ah, open_dt - dt.timedelta(minutes=1)) if open_dt else None
            if open_dt and prev_close and start_dt <= prev_close:
                return max(0.0, ((prev_close - start_dt) + (t - open_dt)).total_seconds() / 3600)
    return raw

def story_health(slug, c, s, t=None):
    """Evaluate a story's run liveness without any network call or watchdog routine (v0.6.0 H7)."""
    t = t or now(); status = c.get("status"); lr = s.get("last_run")
    if status == "deleted": return {"state": "retired", "overdue": False, "last_run": lr}
    if status == "paused": return {"state": "paused", "overdue": False, "last_run": lr}
    hc = c.get("health") if isinstance(c.get("health"), dict) else {}
    sc = c.get("schedule") or {}
    if hc.get("max_gap_h"): exp_h = float(hc["max_gap_h"])
    elif has_digest(c) and not has_alerts(c): exp_h = float((sc.get("every_days") or 1) * 24 + 2)
    else: exp_h = float(max(26, stale_freq_h(c) * 2.5 + 1)) if monitor_enabled(c) else 26.0
    streak = int(s.get("error_streak") or 0)
    last_at = (lr or {}).get("at") or s.get("last_digest_slot_at") or s.get("last_report_at")
    if streak >= 3:
        return {"state": "error_streak", "overdue": True, "error_streak": streak, "last_run": lr, "expected_h": round(exp_h, 1)}
    if not last_at:
        anc = story_anchor(c)
        if anc:
            anc_age = _effective_age_h(c, anc, t)
            if anc_age > exp_h:
                return {"state": "never_ran", "overdue": True, "silent_h": round(anc_age, 1), "expected_h": round(exp_h, 1), "last_run": None}
        return {"state": "starting", "overdue": False, "expected_h": round(exp_h, 1), "last_run": None}
    try: age = _effective_age_h(c, parse_ts(last_at), t)
    except ValueError: age = 0.0
    if age > exp_h:
        return {"state": "overdue", "overdue": True, "silent_h": round(age, 1), "expected_h": round(exp_h, 1), "last_run": lr, "last_at": last_at}
    return {"state": "ok", "overdue": False, "age_h": round(max(0.0, age), 1), "expected_h": round(exp_h, 1), "last_run": lr}

def cmd_list(a):
    rows = []; t = now()
    for slug in trackers():
        try: c, s = cfg(slug), st(slug)
        except Corrupt as e: rows.append({"slug": slug, "error": str(e)}); continue
        if a.host and host(c) != a.host: continue
        if getattr(a, "active", False) and c.get("status") == "deleted": continue
        m = c.get("monitor") or {}; h = story_health(slug, c, s, t)
        rows.append({"slug": slug, "title": c.get("title"), "profile": profile_of(c), "status": c.get("status"), "host": host(c),
                     "agent": (c.get("owner") or {}).get("agent_name"), "mode": c.get("mode"),
                     "schedule": c.get("schedule"), "monitor": m.get("id"), "monitor_enabled": monitor_enabled(c), "frequency": m.get("frequency"),
                     "processor": m.get("processor"), "cron": schedule_info(c)["cron"], "routines": routines_of(c),
                     "last_report_at": s.get("last_report_at"), "last_run": s.get("last_run"), "health": h["state"], "seen": len(s["seen"]),
                     "active_hours": hours_text(ah_of(c)) if ah_of(c) else None, "extensions": ext_short(c),
                     **({"last_digest_at": s["last_digest_at"]} if s.get("last_digest_at") else {}), **({"shadow": True} if shadow_on(c) else {})})
    out(rows)

def monitor_status(mid):
    """The monitor's status from Parallel ('active', 'cancelled', ...), 'not_found' when Parallel says it doesn't exist
    (deleted, or another account: it bills nothing here), or None when it can't be read (network, auth)."""
    try:
        r = subprocess.run([CLI, "monitor", "get", mid, "--json"], capture_output=True, text=True, timeout=60)
        if r.returncode:
            return "not_found" if re.search(r"not[ _]found|\b404\b", (r.stderr or "") + (r.stdout or ""), re.I) else None
        return json.loads(r.stdout[r.stdout.find("{"):]).get("status")
    except (OSError, ValueError, subprocess.SubprocessError): return None

def cmd_status(a):
    c = cfg(a.slug)
    if a.value is None:   # read-only view
        mid = (c.get("monitor") or {}).get("id")
        e = ext_of(c); s = st(a.slug); h = story_health(a.slug, c, s)
        out({"slug": a.slug, "profile": profile_of(c), "status": c.get("status"), "host": host(c), "agent": (c.get("owner") or {}).get("agent_name"),
             "monitor": mid, "monitor_enabled": monitor_enabled(c), "monitor_status": monitor_status(mid) if mid else None,
             "retirement": retirement_mode(c), "routines": routines_of(c),
             "retired_at": (c.get("owner") or {}).get("retired_at"), "mode": c.get("mode"), "schedule": schedule_info(c),
             "active_hours": window_info(c), "extensions": ext_summary(e), "extensions_valid": not ext_errors(e, c),
             "calls": [f"{x.get('name')} ({x.get('when', 'every')}): {x.get('do')}" + (f" [limits {x['limits']}]" if x.get("limits") else "") for x in e.get("calls") or []],
             "budget_left": budget_left(c, s), "last_run": s.get("last_run"), "health": h,
             "sources": [{"name": n, "type": next((x.get("type") for x in e.get("sources") or [] if x.get("name") == n), None), "last_run": v.get("last_run"), "errors": v.get("errors", 0)}
                         for n, v in (s.get("sources") or {}).items()],
             **({"interest_profile": interest_file(a.slug, c)} if c.get("interest_profile") else {}),
             **({"dedup": c["dedup"]} if c.get("dedup") else {}),
             **({"adopted": c["adopted"], "shadow": shadow_on(c)} if c.get("adopted") else {})}); return
    had_mon = monitor_enabled(c) or bool((c.get("monitor") or {}).get("id"))
    if c.get("status") == "deleted" and a.value != "deleted" and not a.reopen:
        if had_mon:
            die(f"{a.slug} is retired: its monitor was cancelled and its routines removed themselves. Start a new story through "
                f"tracker-intake, or pass --reopen to bring this folder back (then rebuild its monitor and routines)")
        die(f"{a.slug} is retired: its routines removed themselves. Start a new story through "
            f"tracker-intake, or pass --reopen to bring this folder back (then rebuild its routines)")
    warn = []
    def f(c):
        prev = c.get("status"); c["status"] = a.value
        if prev == "deleted" and a.value != "deleted":
            o = c.setdefault("owner", {})
            for k in ("retired_at", "retired_by", "leftover"): o.pop(k, None)
            if monitor_enabled(c) or (c.get("monitor") or {}).get("id"):
                warn.append("reopened: the old monitor is cancelled; create a new one (tracker-manage 'Edit / pause / resume') and new routines")
            else:
                warn.append("reopened: create new routines (tracker-child)")
            if o.get("bot_deleted_at"): warn.append("its story bot was deleted: give it a new bot (tracker-intake) or set host='\"parent\"'")
    c, _ = mutate(a.slug, f); log_line(a.slug, f"status -> {a.value}" + (" (reopened)" if warn else ""))
    mid = (c.get("monitor") or {}).get("id")
    hint = None; ms = None
    if a.value == "deleted" and mid:
        ms = monitor_status(mid)
        if ms in GONE: log_line(a.slug, f"monitor already {ms}")
        else: hint = (f"run `tracker.py winddown --slug {a.slug} --yes` after the user confirms: it cancels the monitor "
                      f"(parallel-cli monitor cancel {mid}) and removes its relay route")
    if a.value == "paused" and mid: hint = f"monitor keeps billing while paused; for a long pause set a slow cadence: parallel-cli monitor update {mid} --frequency 30d"
    out({"ok": True, "status": a.value, "monitor_status": ms, "next": hint, **({"warnings": warn} if warn else {})})

def cmd_stale(a):
    c = cfg(a.slug)
    if a.action == "open" and window_info(c)["quiet"]:
        out({"notify": False, "deferred": True, "episode": st(a.slug).get("stale"),
             "reason": "quiet hours: no stale notice now; the first sweep after the window opens checks again"}); return
    notify = False; logged = None
    with state_lock(a.slug):
        s = st(a.slug)
        if a.action == "open" and not s.get("stale"):
            s["stale"] = {"since": now().isoformat(timespec="minutes"), "note": a.note}; notify = True
            logged = f"stale episode opened: {a.note}"
        elif a.action == "close" and s.get("stale"):
            s["stale"] = None; logged = "stale episode closed"
        save(p(a.slug, "state.json"), s); ep = s.get("stale")
    if logged: log_line(a.slug, logged)
    out({"notify": notify, "episode": ep})

def cmd_opened(a):
    cfg(a.slug)
    with state_lock(a.slug):
        s = st(a.slug); o = s.setdefault("opened", {}); t = now().isoformat(timespec="minutes")
        for u in a.urls: o[u.rstrip("/")] = t
        cutoff = (now() - dt.timedelta(days=2)).isoformat(timespec="minutes")
        s["opened"] = {u: v for u, v in o.items() if v >= cutoff}
        save(p(a.slug, "state.json"), s); n_open = len(s["opened"])
    out({"ok": True, "opened_recent": n_open})

def _x_source_for_query(c, query):
    q = str(query or "")
    if not q.startswith("src-"): return None
    name = q[4:]
    for s_ in ext_of(c).get("sources") or []:
        if isinstance(s_, dict) and s_.get("type") == "x_search" and s_.get("name") == name:
            return s_
    return None

def xfilter_args(slug, query, escape_kw=True):
    c = cfg(slug); x = c.get("x") or {}; src = _x_source_for_query(c, query)
    args = ["--state", p(slug, "x-state.json"), "--query", query]
    raw_keep = ((src.get("keep") or []) if src else []) + (x.get("keep") or []) + (x.get("watch") or [])
    keep = list(dict.fromkeys(str(h).strip().lstrip("@") for h in raw_keep if str(h).strip().lstrip("@")))
    if keep: args += ["--keep", ",".join(keep)]
    if x.get("keywords"):
        args += ["--kw", "|".join(re_escape_words(x["keywords"]) if escape_kw else x["keywords"])]
    ml = src["min_likes"] if (src and src.get("min_likes") is not None) else x.get("min_likes", 50)
    args += ["--min-likes", str(ml), "--tz", owner_zone_name(c)]
    return args

def re_escape_words(words):
    return [re.escape(w) for w in words]

def cmd_xfilter(a):
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "xfilter.py")
    extra = ["--kw", a.kw] if a.kw else []
    args = xfilter_args(a.slug, a.query)
    if a.kw: i = args.index("--kw") if "--kw" in args else None; args = args[:i] + args[i+2:] if i is not None else args
    r = subprocess.run([sys.executable, script, *a.files, *args, *extra], capture_output=True, text=True)
    sys.stdout.write(r.stdout); sys.stderr.write(r.stderr); sys.exit(r.returncode)

def cmd_xargs(a):
    args = xfilter_args(a.slug, a.query, escape_kw=False)
    print(" ".join(json.dumps(v) if " " in v or "|" in v else v for v in args))

BANNED = ["game-changer", "game changer", "significant", "major", "huge", "finally", "exciting", "groundbreaking",
          "revolutionary", "may potentially", "could potentially", "in today's", "it's worth noting", "notably", "landscape", "delve", "poised", "expect", "likely to", "game changing", "unlock"]
# opt-in domain/style lint packs (report.lint.packs: ["trading", "slop"])
ADVICE = ["buy", "sell", "bullish", "bearish", "buy signal", "sell signal", "go long", "go short", "take profit", "accumulate", "strong buy", "strong sell"]
LINT_PACKS = {"trading": ADVICE, "slop": BANNED}
# universal read-only hard floor: no extension turns these off
_TRADE_MSG = "trading instruction: reports never tell the reader to trade (a labeled signal is not an instruction)"
HARD_LINT = [
    (r"\b(?:you|we|i)\s+(?:should|must|ought to|need to)\s+(?:buy|sell|short|go long|go short|trade|dump|load up)\b", _TRADE_MSG),
    (r"\b(?:time to|go ahead and|i'd|we'd|(?:i|we)\s+(?:recommend|suggest|advise))\s+(?:buy|sell|short|trade|dump|load up)(?:ing)?\b", _TRADE_MSG),
    (r"(?<!\bto\s)\b(?:buy|sell|short)\s+(?:it\s+|them\s+|the\s+dip\s+|more\s+)?now\b", _TRADE_MSG),
    (r"\b(?:i|we)\s+(?:placed|executed|submitted|put in)\s+(?:an?\s+|the\s+)?(?:buy\s+|sell\s+|market\s+|limit\s+)?(?:order|trade)\b", "trading: this bot never trades"),
    (r"\b(?:i|we)\s+(?:bought|sold|shorted|traded)\b", "trading: this bot never trades"),
    (r"\b(?:i|we)\s+(?:sent|moved|transferred|withdrew|deposited|wired)\s+(?:\$|money|funds|usd|btc|bitcoin|eth|crypto|cash)\b", "money moves: this bot never moves money"),
    (r"\b(?:i|we)\s+(?:posted|replied|reposted|retweeted|quoted|liked|followed|dm'?d|messaged)\b[^.\n]{0,30}\b(?:on x|on twitter|tweet|post|@\w+)", "X is read-only: this bot never posts, replies, likes, follows or DMs"),
]

QUOTED_ATTR_RE = re.compile(r"""(?i)(?:[:]\s*|\b(?:said|says|wrote|stated|posted|tweeted|announced|noted|added)\s+)(?:"[^"\n]{1,300}"|'[^'\n]{1,300}'|“[^”\n]{1,300}”)""")

def _strip_quoted_for_lint(text):
    """Strip third-party markdown [link titles](url) and attributed direct quotes so real headlines/quotes don't trip lint."""
    s = MD_LINK_RE.sub(" ", text)
    return QUOTED_ATTR_RE.sub(" ", s)

def word_re(w): return r"(?<![\w-])" + re.escape(w.lower()) + r"(?![\w-])"

def head_of(line):
    return re.sub(r"[\s:*_#]+$", "", re.sub(r"^[\s#*_>]+", "", line)).strip().lower()

X_URL_RE = re.compile(r"^https?://(?:www\.|mobile\.)?(?:x|twitter)\.com/", re.I)
X_STATUS_RE = re.compile(r"https?://(?:www\.|mobile\.)?(?:x|twitter)\.com/[^/\s]+/status/(\d+)", re.I)
X_HANDLE_RE = re.compile(r"^https?://(?:www\.|mobile\.)?(?:x|twitter)\.com/([A-Za-z0-9_]{1,15})/status/\d+", re.I)
OFFICIAL_X_RE = re.compile(r"(?:\b(?:per|from|by|via)\s+@([A-Za-z0-9_]{1,15})\b|@([A-Za-z0-9_]{1,15})\s+(?:announced|confirmed|posted|said|released|published|stated)\b)", re.I)

def _x_fact_attributed(line, urls):
    attr = {(m.group(1) or m.group(2)).lower() for m in OFFICIAL_X_RE.finditer(line)}
    if not attr: return False
    cited = [m.group(1).lower() for u in urls for m in [X_HANDLE_RE.match(u)] if m and m.group(1).lower() != "i"]
    return bool(attr & set(cited)) if cited else True
MD_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^\s)]+)\)")
RL_ITEM_RE = re.compile(r"^(?:[-*•]|\d+[.)])\s+")
RL_HEADER_RE = re.compile(r"^(?:#{1,4}\s+\S.*|\*\*[^*\n]{1,60}\*\*:?|__[^_\n]{1,60}__:?)[\s]*$")
FRAMING_RE = re.compile(r"^(?:here(?:'s| is| are)\s+(?:today'?s|your)\b|good morning\b|morning!\b|daily digest[:! ]|today'?s (?:reading list|digest)\b|let me know if\b|hope this helps\b|have a (?:great|good) day\b|happy to (?:dive|dig|expand)\b|want me to\b)", re.I)

def resolve_report_kind(c, text, explicit=None, for_report=False):
    if explicit: return explicit
    rep = ext_of(c).get("report") or {}
    if rep.get("kind") in REPORT_KINDS: return rep["kind"]
    prof = profile_of(c)
    if prof == "reading-list": return "reading-list"
    if prof == "custom": return "custom"
    first = (text.splitlines() or [""])[0].lower()
    if for_report: return "digest" if ("digest" in first or c.get("mode") == "scheduled") else "alert"
    return "digest" if "digest" in first else "alert"

def _check_signal_block(lines, sig, sig_lines, block, problems):
    if not sig: return
    labels = [x.lower() for x in (sig.get("labels") or [])]
    disc = (sig.get("disclaimer") or "").strip().lower()
    disc_hint = f" ({sig['disclaimer']})" if disc else ""
    if len(sig_lines) > 1: problems.append(f"more than one {sig['kind']} line: keep one")
    if sig.get("required") and not sig_lines: problems.append(f"missing the {sig['kind']} line ('{sig['kind'].capitalize()}{disc_hint}: <one of {', '.join(labels)}>')")
    for i in sig_lines:
        L = lines[i].lower(); found = [lb for lb in labels if re.search(word_re(lb), L)]
        if len(found) != 1: problems.append(f"the {sig['kind']} line must name exactly one of: {', '.join(labels)} (found {found or 'none'})")
        if disc and disc not in L and "not advice" not in L: problems.append(f"label the {sig['kind']} clearly: put '{disc}' on the {sig['kind']} line")
        if sig.get("confidence") and not re.search(r"\b(low|medium|high)\b|\d+\s*%", L): problems.append(f"the {sig['kind']} line needs a confidence (low, medium, high or a %)")
        if sig.get("require_sources", True) and not any(re.search(r"https?://", lines[j]) for j in block if j >= i):
            problems.append(f"the {sig['kind']} needs a source: a link you opened on its line or right under it")

def lint_text(slug, c, s, text, explicit_kind=None):
    """Run output-kind-aware quality checks. Returns (result_dict, hard_problems, all_problems)."""
    rep = ext_of(c).get("report") or {}
    lines = text.splitlines(); low = text.lower()
    kind = resolve_report_kind(c, text, explicit_kind, for_report=False)
    problems, hard_problems, warnings = [], [], []
    lint_cfg = rep.get("lint") or {}
    allow = {w.lower() for w in (lint_cfg.get("allow") or [])}
    packs = {str(x).lower() for x in (lint_cfg.get("packs") or [])}
    # Strip third-party [link titles](url) and attributed direct quotes on ALL kinds so real headlines/quotes don't false-block.
    clean_low = _strip_quoted_for_lint(text).lower()
    for pat, msg in HARD_LINT:   # universal read-only hard floor: never bypassable
        m = re.search(pat, clean_low)
        if m:
            p_ = f"hard floor: {msg}: '{m.group(0)}'"
            problems.append(p_); hard_problems.append(p_)
    hard_ban = [w.lower() for w in (list(lint_cfg.get("ban") or []) + (BANNED if "slop" in packs else [])) if w.lower() not in allow]
    adv_slop = [] if "slop" in packs else [w.lower() for w in BANNED if w.lower() not in allow and w.lower() not in hard_ban]
    for w in hard_ban:
        if re.search(r"\b" + re.escape(w) + r"\b", clean_low): problems.append(f"banned word: '{w}'")
    for w in adv_slop:
        if re.search(r"\b" + re.escape(w) + r"\b", clean_low): warnings.append(f"style warning (filler word): '{w}'")
    words = len(text.split())
    sig = rep.get("signal") if isinstance(rep.get("signal"), dict) else None
    labels = [x.lower() for x in (sig or {}).get("labels") or []]
    block, sig_lines = set(), []
    if sig:
        kre = re.compile(r"^[\W_]*" + re.escape(sig["kind"].lower()) + r"\b")
        sig_lines = [i for i, l in enumerate(lines) if kre.match(l.strip().lower())]
        for i in sig_lines:
            j = i
            while j < len(lines) and lines[j].strip(): block.add(j); j += 1
    trading_words = [w for w in ADVICE if w not in allow and w not in labels] if "trading" in packs else []

    if kind == "custom":
        urls_all = [u.rstrip("/.,") for u in re.findall(r"https?://[^\s)\]>]+", text)]
        if not urls_all:
            problems.append("report has no source link (cite at least one https:// source)")
        if rep.get("require_opened"):
            opened = set(s.get("opened", {}))
            for u2 in urls_all:
                if X_URL_RE.match(u2): continue
                if u2 not in opened: problems.append(f"link not opened this run (open the page first, then run `opened`): {u2}")
        for i, line in enumerate(lines):
            if i in block or not trading_words: continue
            cl = _strip_quoted_for_lint(line).lower()
            for w in trading_words:
                if re.search(word_re(w), cl):
                    problems.append(f"trading word '{w}' (trading pack enabled)"); break
        _check_signal_block(lines, sig, sig_lines, block, problems)
        secs = sec_cfgs(rep)
        seen_heads = {head_of(l) for l in lines if l.strip()}
        for x in secs:
            if x["required"] and x["in"] in ("both", kind) and x["name"] not in seen_heads:
                problems.append(f"missing the '{x['name']}' section (this story's extensions require it)")
        item_count = sum(1 for l in lines if RL_ITEM_RE.match(l.strip()))
        if rep.get("min_items") is not None and item_count < int(rep["min_items"]):
            problems.append(f"too few items: {item_count} (minimum {int(rep['min_items'])})")
        if rep.get("max_items") is not None and item_count > int(rep["max_items"]):
            problems.append(f"too many items: {item_count} (limit {int(rep['max_items'])})")
        limit = int(rep["max_words"]) if rep.get("max_words") else None
        if limit is not None and words > limit:
            problems.append(f"too long: {words} words (limit {limit})")
        reps = repeats_reading_list(slug, c, text)
        res = {"ok": not problems, "kind": kind, "words": words, "limit": limit, "problems": problems,
               **({"warnings": warnings} if warnings else {}),
               **({"signal": sig["kind"]} if sig else {}),
               **({"repeats": reps, "repeat_rule": "advisory: these links already went out in this bot's sent log or an opted-in read_from story. Drop repeats unless there is a fresh angle."} if reps else {}),
               **({"extensions": ext_short(c)} if ext_of(c) else {})}
        return res, hard_problems, problems

    if kind == "reading-list":
        if rep.get("require_opened"):
            opened = set(s.get("opened", {}))
            for u in re.findall(r"https?://[^\s)\]>]+", text):
                u2 = u.rstrip("/.,")
                if X_URL_RE.match(u2): continue
                if u2 not in opened: problems.append(f"link not opened this run (open the page first, then run `opened`): {u2}")
        item_count = 0; no_framing = rep.get("no_framing", True); req_note = rep.get("require_note", True)
        for line in lines:
            st_ = line.strip()
            if not st_: continue
            if RL_ITEM_RE.match(st_):
                item_count += 1
                ms = list(MD_LINK_RE.finditer(st_))
                if not ms or not any(m.group(1).strip() for m in ms):
                    problems.append(f"reading-list item needs a markdown link [short title](https://...): {st_[:80]}")
                else:
                    rest = MD_LINK_RE.sub(" ", RL_ITEM_RE.sub("", st_, count=1))
                    rest = re.sub(r"^[\s—–\-:|,.;]+", "", rest)
                    why_words = re.findall(r"[A-Za-z0-9][A-Za-z0-9'-]*", rest)
                    if req_note and len(why_words) < 2:
                        problems.append(f"reading-list item needs a short note after the link (or set report.require_note=false): {st_[:80]}")
                    for w in trading_words:
                        if re.search(word_re(w), rest.lower()):
                            problems.append(f"trading word '{w}' (trading pack enabled)"); break
            else:
                if no_framing and FRAMING_RE.search(st_):
                    problems.append(f"framing chatter not allowed in reading-list: {st_[:80]}")
                elif no_framing and not RL_HEADER_RE.match(st_):
                    problems.append(f"unlinked prose not allowed in reading-list (use a bullet with [title](url) or a **topic** header): {st_[:80]}")
                for w in trading_words:
                    if re.search(word_re(w), _strip_quoted_for_lint(st_).lower()):
                        problems.append(f"trading word '{w}' (trading pack enabled)"); break
        min_items = int(rep["min_items"]) if rep.get("min_items") is not None else 1
        max_items = int(rep["max_items"]) if rep.get("max_items") is not None else None
        if item_count < min_items:
            problems.append(f"too few items: {item_count} (minimum {min_items}; on an empty day send nothing and log `runlog --result quiet`)")
        if max_items is not None and item_count > max_items:
            problems.append(f"too many items: {item_count} (limit {max_items})")
        limit = int(rep["max_words"]) if rep.get("max_words") else None
        if limit is not None and words > limit:
            problems.append(f"too long: {words} words (limit {limit})")
        reps = repeats_reading_list(slug, c, text)
        res = {"ok": not problems, "kind": kind, "items": item_count, "words": words, "limit": limit, "problems": problems,
               **({"warnings": warnings} if warnings else {}),
               **({"max_items": max_items} if max_items is not None else {}),
               **({"repeats": reps, "repeat_rule": "advisory: these links already went out in this bot's sent log or an opted-in read_from story. Drop repeats unless there is a fresh angle."} if reps else {}),
               **({"extensions": ext_short(c)} if ext_of(c) else {})}
        return res, hard_problems, problems

    since = s.get("last_digest_at") or (s.get("last_report_at") if c.get("mode") == "scheduled" else None)
    recap = alerted_urls(s, since) if kind == "digest" and c.get("mode") == "both" else set()
    recap_keys = set().union(*(link_keys(u) for u in recap)) if recap else set()
    opened = set(s.get("opened", {})) | recap
    for u in re.findall(r"https?://[^\s)\]>]+", text):
        u2 = u.rstrip("/.,")
        if X_URL_RE.match(u2): continue
        if u2 not in opened and not (recap_keys and (link_keys(u2) & recap_keys)):
            problems.append(f"link not opened this run (open the page first, then run `opened`): {u2}")
    secs = sec_cfgs(rep); custom = {x["name"]: x for x in secs}
    comp_sec = (sig.get("companion_section") or "").strip().lower() if sig else None
    fact_secs = {"what changed", "already sent"} | {n for n, x in custom.items() if x["facts"]}
    known = {"what changed", "on x", "already sent"} | ({comp_sec} if comp_sec else set()) | set(custom)
    section, seen_heads, sourced_facts = None, set(), 0
    for i, line in enumerate(lines):
        h = head_of(line); l = line.strip().lower()
        if h in known: section = h; seen_heads.add(h); continue
        if l.startswith("why it matters"): section = "why it matters"; seen_heads.add("why it matters")
        elif comp_sec and l.startswith(comp_sec): section = comp_sec; seen_heads.add(comp_sec)
        if (section in fact_secs or section is None) and RL_ITEM_RE.match(l) and i not in block:
            urls = [u.rstrip("/.,") for u in re.findall(r"https?://[^\s)\]>]+", line)]
            if not urls and "(same page)" not in l:
                problems.append(f"fact without a link: {line.strip()[:80]}")
            elif urls and all(X_URL_RE.match(u) for u in urls) and "(same page)" not in l and not _x_fact_attributed(line, urls):
                problems.append(f"X-only fact in '{section or 'alert'}' (corroborate with an opened web source, or attribute an official account as 'per @handle'): {line.strip()[:80]}")
            else:
                sourced_facts += 1
        if section in ("what changed", None) and recap:
            for u in re.findall(r"https?://[^\s)\]>]+", line):
                u2 = u.rstrip("/.,")
                if u2 in recap or (recap_keys and (link_keys(u2) & recap_keys)):
                    problems.append(f"re-alert: {u2} already went out in an alert since the last digest; give it one line under 'already sent', not 'what changed'")
    if (kind == "alert" or profile_of(c) == "watch") and sourced_facts == 0 and not any("fact without a link" in p_ or "X-only fact" in p_ for p_ in problems):
        problems.append(f"{kind} has no sourced fact line (add a bullet with an opened link or primary 'per @handle' X link)")
    for i, line in enumerate(lines):
        if i in block or not trading_words: continue
        cl = _strip_quoted_for_lint(line).lower()
        for w in trading_words:
            if re.search(word_re(w), cl):
                problems.append(f"trading word '{w}' (trading pack enabled)" + (f"; a {sig['kind']} goes only on the '{sig['kind'].capitalize()} (...):' line" if sig else "")); break
    _check_signal_block(lines, sig, sig_lines, block, problems)
    limit = int(rep.get("digest_max_words") or 220) if kind == "digest" else int(rep.get("max_words") or 140)
    if words > limit: problems.append(f"too long: {words} words (limit {limit})")
    sig_why = bool(sig and sig_lines and comp_sec and (comp_sec in seen_heads or re.search(r"(?m)^\s*[#*_ ]*" + re.escape(comp_sec), low)))
    req_why = rep.get("require_why") if "require_why" in rep else bool((c.get("affects_you") or "").strip())
    if req_why and "why it matters" not in low and not sig_why:
        problems.append("missing 'why it matters to you' line" + (f" (or the {sig['kind']} line plus a '{comp_sec}' section)" if sig and comp_sec else ""))
    for x in secs:
        if x["required"] and x["in"] in ("both", kind) and x["name"] not in seen_heads: problems.append(f"missing the '{x['name']}' section (this story's extensions require it)")
    reps = repeats(slug, c, s, text, known, alert_mode=(kind == "alert")) if (kind == "alert" or (kind == "digest" and (c.get("dedup") or {}).get("check_digests"))) else []
    res = {"ok": not problems, "kind": kind, "words": words, "limit": limit, "problems": problems,
           **({"warnings": warnings} if warnings else {}),
           **({"signal": sig["kind"]} if sig else {}),
           **({"repeats": reps, "repeat_rule": "advisory: a 'what changed' line whose links all went out already is old news. Drop it, or (another story) keep one "
               "line 'also in <story>, <time>' only if this story has its own angle. Recurring status or data pages reused every alert are fine."} if reps else {}),
           **({"extensions": ext_short(c)} if ext_of(c) else {})}
    return res, hard_problems, problems

def cmd_lint(a):
    c, s = cfg(a.slug), st(a.slug)
    text = open(a.file).read()
    res, _, problems = lint_text(a.slug, c, s, text, explicit_kind=a.kind)
    out(res)
    if problems: sys.exit(3)

def x_status_id(u):
    m = X_STATUS_RE.search(str(u or ""))
    return f"x:{m.group(1)}" if m else None

def norm_link(u):
    """Canonical URL for dedup: unwrap aggregator redirects, lowercase scheme/host, strip utm_* & tracking params & fragment."""
    u = str(u or "").strip().rstrip(".,")
    if not u: return ""
    c = canon_url(u)
    return c if "?" in c else c.rstrip("/")

def link_keys(u):
    """All canonical dedup keys for a URL (canonical URL plus canonical x:<status_id> for X/Twitter posts)."""
    ks = set()
    nl = norm_link(u)
    if nl: ks.add(nl)
    xid = x_status_id(u) or (x_status_id(nl) if nl else None)
    if xid: ks.add(xid)
    return ks

def sent_log_path(slug, c=None):
    c = c if c is not None else safe_cfg(slug)
    sf = ((c or {}).get("dedup") or {}).get("sent_file")
    if sf: return sf if os.path.isabs(sf) else p(slug, sf)
    return p(slug, "sent.jsonl")

def _parse_entry_time(row):
    at = row.get("at") or ""
    if at:
        try:
            d = parse_ts(at)
            return d if d.tzinfo else d.replace(tzinfo=now().tzinfo)
        except ValueError: pass
    ds = row.get("date") or ""
    if ds:
        try: return dt.datetime.combine(dt.date.fromisoformat(ds[:10]), dt.time(12, 0), tzinfo=now().tzinfo)
        except ValueError: pass
    return None

def _append_sent_unlocked(slug, c, rows):
    path = sent_log_path(slug, c); os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a") as f:
        for r in rows:
            u = str(r.get("url") or "").strip()
            if not u: continue
            rec = {"at": r.get("at") or now().isoformat(timespec="seconds"),
                   "date": r.get("date") or today(),
                   "kind": r.get("kind") or ("reading-list" if profile_of(c) == "reading-list" else "alert"),
                   "url": u, "canon": norm_link(u), "x_id": x_status_id(u),
                   **({"title": str(r["title"])[:200]} if r.get("title") else {}),
                   **({"topic": str(r["topic"])[:80]} if r.get("topic") else {})}
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        f.flush(); os.fsync(f.fileno())

def read_sent_index(slug, c, days, kinds=None):
    """{key: {at, kind, url, title?, story, source_slug}} for a story's sent log + legacy alert_links within `days`."""
    cut = now() - dt.timedelta(days=float(days))
    want_kinds = set(kinds) if kinds else None
    idx = {}; title = (c or {}).get("title") or slug
    path = sent_log_path(slug, c)
    if os.path.exists(path):
        try:
            with open(path) as f:
                for line in f:
                    line = line.strip()
                    if not line: continue
                    try: row = json.loads(line)
                    except ValueError: continue
                    et = _parse_entry_time(row)
                    if et is not None and et < cut: continue
                    rk = row.get("kind") or ("reading-list" if profile_of(c) == "reading-list" else "alert")
                    if want_kinds and rk not in want_kinds: continue
                    u = row.get("url") or row.get("canon")
                    if not u: continue
                    at_s = row.get("at") or row.get("date") or ""
                    info = {"at": at_s, "kind": rk, "url": u, "story": title, "source_slug": slug, **({"title": row["title"]} if row.get("title") else {})}
                    ks = link_keys(u)
                    if row.get("x_id"): ks.add(row["x_id"])
                    if row.get("canon"): ks.add(norm_link(row["canon"]))
                    for k in ks:
                        if k not in idx or at_s > idx[k]["at"]: idx[k] = info
        except OSError: pass
    # merge legacy state.json alert_links for backward compatibility with pre-v0.6.0 Watchers
    if not want_kinds or "alert" in want_kinds:
        try: s_ = st(slug)
        except Corrupt: s_ = {}
        cut_iso = cut.isoformat(timespec="minutes")
        for x in s_.get("alert_links") or []:
            if not x.get("url"): continue
            et = _parse_entry_time(x)
            if et is not None:
                if et < cut: continue
            elif (x.get("at") or "") < cut_iso:
                continue
            at_s = x.get("at") or ""
            info = {"at": at_s, "kind": "alert", "url": x["url"], "story": title, "source_slug": slug}
            for k in link_keys(x["url"]):
                if k not in idx or at_s > idx[k]["at"]: idx[k] = info
    return idx

def dedup_sources(slug, c):
    """Return (own_days, [(other_slug, other_cfg, days, kinds)]) honoring asymmetric opt-in read_from (Decision A4)."""
    dd = c.get("dedup") if isinstance(c.get("dedup"), dict) else {}
    prof = profile_of(c)
    own_days = float(dd["own_days"]) if dd.get("own_days") is not None else (30.0 if prof == "reading-list" else 3.0)
    others = []
    if "read_from" in dd:
        for item in dd.get("read_from") or []:
            if isinstance(item, str): oslug, odays, okinds = item, 7.0, None
            elif isinstance(item, dict): oslug, odays, okinds = item.get("slug"), float(item.get("days") or 7), item.get("kinds")
            else: continue
            if not oslug or oslug == slug: continue
            oc = safe_cfg(oslug)
            if not oc or oc.get("status") != "active": continue
            others.append((oslug, oc, odays, okinds))
    elif prof == "watch":
        # Watchers cross-read other active Watchers' alerts (48h) — never reading-list/custom unless explicitly opted in
        for o in trackers():
            if o == slug: continue
            oc = safe_cfg(o)
            if not oc or oc.get("status") != "active" or profile_of(oc) != "watch": continue
            others.append((o, oc, 2.0, ["alert"]))
    return own_days, others

def check_sent_urls(slug, c, urls):
    own_days, others = dedup_sources(slug, c)
    own_idx = read_sent_index(slug, c, own_days)
    other_idxs = [(oslug, oc.get("title") or oslug, read_sent_index(oslug, oc, odays, okinds)) for oslug, oc, odays, okinds in others]
    dups, fresh = [], []
    for u in urls:
        ks = link_keys(u); hit = None
        for k in ks:
            if k in own_idx: hit = {**own_idx[k], "story": "this story", "matched_key": k}; break
        if not hit:
            for oslug, otitle, oidx in other_idxs:
                for k in ks:
                    if k in oidx: hit = {**oidx[k], "story": otitle, "matched_key": k}; break
                if hit: break
        if hit: dups.append({**hit, "url": u, "matched_url": hit["url"]})
        else: fresh.append(u)
    return dups, fresh

def repeats_reading_list(slug, c, text):
    """Advisory repeats for reading-list items (checks web URLs AND X post IDs against own sent log + read_from)."""
    own_days, others = dedup_sources(slug, c)
    own_idx = read_sent_index(slug, c, own_days)
    other_idxs = [(oc.get("title") or oslug, read_sent_index(oslug, oc, odays, okinds)) for oslug, oc, odays, okinds in others]
    out_ = []
    for line in text.splitlines():
        if not RL_ITEM_RE.match(line.lstrip()): continue
        urls = [u.rstrip("/.,") for u in re.findall(r"https?://[^\s)\]>]+", line)]
        if not urls: continue
        matched = None
        for u in urls:
            for k in link_keys(u):
                if k in own_idx: matched = ("this story", own_idx[k]["at"], k); break
            if matched: break
        if not matched:
            for title, oidx in other_idxs:
                for u in urls:
                    for k in link_keys(u):
                        if k in oidx: matched = (title, oidx[k]["at"], k); break
                    if matched: break
                if matched: break
        if matched:
            out_.append({"line": line.strip()[:90], "story": matched[0], "at": matched[1], "matched_key": matched[2]})
    return out_

def repeats(slug, c, s, text, known=("what changed", "on x", "already sent"), alert_mode=False):
    """Advisory: alert lines (any section when alert_mode) or 'what changed' digest lines whose links already went out."""
    own_days, others_cfg = dedup_sources(slug, c)
    own = read_sent_index(slug, c, own_days, kinds=["alert"])
    others = [(oc.get("title") or oslug, read_sent_index(oslug, oc, odays, okinds)) for oslug, oc, odays, okinds in others_cfg]
    out_, section = [], None
    for line in text.splitlines():
        h = head_of(line)
        if h in known or h.startswith("why it matters"):
            section = h
            if not (alert_mode and h.startswith("why it matters") and re.search(r"https?://", line)):
                continue
        if not alert_mode and (section not in ("what changed", None) or not RL_ITEM_RE.match(line.lstrip())): continue
        if alert_mode and not (RL_ITEM_RE.match(line.lstrip()) or re.search(r"https?://", line)): continue
        raw_links = [u.rstrip("/.,") for u in re.findall(r"https?://[^\s)\]>]+", line)]
        links = [u for u in raw_links if not _repeat_allow_url(c, u)]
        web_links = [u for u in links if not X_URL_RE.match(u)]
        links = web_links or links
        if not links: continue
        hit_at = lambda idx: [next((idx[k]["at"] for k in link_keys(u) if k in idx), None) for u in links]
        own_hits = hit_at(own)
        if all(own_hits): out_.append({"line": line.strip()[:90], "story": "this story", "at": max(own_hits)}); continue
        for title, ol in others:
            ohits = hit_at(ol)
            if all(ohits): out_.append({"line": line.strip()[:90], "story": title, "at": max(ohits)}); break
    return out_

def cmd_sent(a):
    """Per-bot sent log CLI: check, record, list (Decision A4, H11)."""
    c = cfg(a.slug)
    if a.action == "list":
        days = a.days if a.days is not None else dedup_sources(a.slug, c)[0]
        path = sent_log_path(a.slug, c); cut = now() - dt.timedelta(days=float(days)); rows = []
        if os.path.exists(path):
            with open(path) as f:
                for line in f:
                    line = line.strip()
                    if not line: continue
                    try: r = json.loads(line)
                    except ValueError: continue
                    et = _parse_entry_time(r)
                    if et is None or et >= cut: rows.append(r)
        out({"slug": a.slug, "path": path, "days": days, "count": len(rows), "entries": rows[-200:]}); return
    if a.action == "check":
        urls = list(a.urls or [])
        if a.file:
            txt = sys.stdin.read() if a.file == "-" else open(a.file).read()
            urls += [u for _, u in extract_md_links(txt)]
        if not urls: die("sent check needs URL(s) or --file F")
        dups, fresh = check_sent_urls(a.slug, c, urls)
        out({"slug": a.slug, "checked": len(urls), "duplicates": dups, "fresh": fresh}); return
    if a.action == "record":
        rows = []
        if a.file:
            data = read_json_arg(a.file)
            items = data if isinstance(data, list) else [data]
            for it in items:
                if isinstance(it, str): rows.append({"url": it, "kind": a.kind, "topic": a.topic})
                elif isinstance(it, dict) and it.get("url"): rows.append({**it, "kind": it.get("kind") or a.kind, "topic": it.get("topic") or a.topic})
        for u in a.urls or []:
            if u.startswith("[") or u.startswith("{"):
                data = json.loads(u); items = data if isinstance(data, list) else [data]
                for it in items:
                    if isinstance(it, dict) and it.get("url"): rows.append({**it, "kind": it.get("kind") or a.kind, "topic": it.get("topic") or a.topic})
            else:
                rows.append({"url": u, "kind": a.kind, "topic": a.topic})
        if not rows: die("sent record needs URL(s), JSON or --file F")
        with state_lock(a.slug): _append_sent_unlocked(a.slug, c, rows)
        out({"ok": True, "slug": a.slug, "path": sent_log_path(a.slug, c), "recorded": len(rows)}); return
    die("sent actions: check | record | list")

# ---- living interest profile (v0.6.0, Point 5) -----------------------------------------------------------------------
def interest_file(slug, c=None):
    c = c if c is not None else cfg(slug)
    ip = c.get("interest_profile")
    if isinstance(ip, dict) and ip.get("file"):
        fp = ip["file"]
        return fp if os.path.isabs(fp) else os.path.abspath(p(slug, fp))
    return os.path.abspath(p(slug, "interests.md"))

def _default_interests_md(c):
    return f"# {c.get('title') or c.get('slug')}: Interests\n\n## Active threads\n\n## Long-running interests\n\n## Owner feedback\n"

def _split_feedback_section(md):
    """Extract the '## Owner feedback' section verbatim so rolling updates never drop owner rules."""
    m = re.search(r"(?m)^##\s+Owner feedback\s*$", md or "")
    if not m: return (md or "").rstrip() + "\n", ""
    head = md[:m.start()].rstrip() + "\n"
    rest = md[m.end():]
    nxt = re.search(r"(?m)^##\s+", rest)
    if nxt:
        fb = rest[:nxt.start()].strip()
        tail = rest[nxt.start():].lstrip()
        return head + "\n" + tail, fb
    return head, rest.strip()

def _write_text_atomic(path, text):
    d = os.path.dirname(path); os.makedirs(d, exist_ok=True)
    mode = os.stat(path).st_mode & 0o777 if os.path.exists(path) else 0o644
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp-")
    try:
        with os.fdopen(fd, "w") as f: f.write(text); f.flush(); os.fsync(f.fileno())
        os.chmod(tmp, mode); os.replace(tmp, path)
    except BaseException:
        try: os.unlink(tmp)
        except OSError: pass
        raise

def cmd_interests(a):
    c = cfg(a.slug); fp = interest_file(a.slug, c)
    if a.action == "show":
        if a.init and not os.path.exists(fp):
            with story_lock(a.slug):
                if not os.path.exists(fp): _write_text_atomic(fp, _default_interests_md(c))
        content = open(fp).read() if os.path.exists(fp) else ""
        _, fb = _split_feedback_section(content)
        fb_lines = [l.strip() for l in fb.splitlines() if l.strip()]
        out({"slug": a.slug, "path": fp, "exists": os.path.exists(fp), "updated_at": st(a.slug).get("interests_updated_at"),
             "owner_feedback": fb_lines, "content": content}); return
    if a.action == "feedback":
        entries = [f"- {today()} more: {x.strip()}" for x in (a.more or []) if x.strip()]
        entries += [f"- {today()} less: {x.strip()}" for x in (a.less or []) if x.strip()]
        entries += [f"- {today()} {x.strip()}" for x in (a.note or []) if x.strip()]
        if not entries: die("interests feedback needs --more, --less or --note")
        t = now().isoformat(timespec="minutes")
        with story_lock(a.slug):
            cur = open(fp).read() if os.path.exists(fp) else _default_interests_md(c)
            body, fb = _split_feedback_section(cur)
            fb_new = (fb + "\n" if fb else "") + "\n".join(entries)
            _write_text_atomic(fp, body.rstrip() + "\n\n## Owner feedback\n" + fb_new + "\n")
        with state_lock(a.slug):
            s = st(a.slug); s["interests_updated_at"] = t; save(p(a.slug, "state.json"), s)
        log_line(a.slug, f"interests feedback: {len(entries)} item(s)")
        out({"ok": True, "slug": a.slug, "path": fp, "added": entries, "updated_at": t}); return
    if a.action == "update":
        if not a.file: die("interests update needs --file F (or - for stdin)")
        new_md = sys.stdin.read() if a.file == "-" else open(a.file).read()
        t = now().isoformat(timespec="minutes")
        with story_lock(a.slug):
            cur = open(fp).read() if os.path.exists(fp) else ""
            _, old_fb = _split_feedback_section(cur)
            new_body, new_fb = _split_feedback_section(new_md)
            merged_fb = old_fb
            if new_fb:
                existing_lines = set(l.strip() for l in old_fb.splitlines() if l.strip())
                extra_lines = [l for l in new_fb.splitlines() if l.strip() and l.strip() not in existing_lines]
                if extra_lines: merged_fb = (merged_fb + "\n" if merged_fb else "") + "\n".join(extra_lines)
            final = new_body.rstrip() + "\n\n## Owner feedback\n" + (merged_fb + "\n" if merged_fb else "")
            _write_text_atomic(fp, final)
        with state_lock(a.slug):
            s = st(a.slug); s["interests_updated_at"] = t; save(p(a.slug, "state.json"), s)
        log_line(a.slug, "interests updated (owner feedback preserved)")
        out({"ok": True, "slug": a.slug, "path": fp, "updated_at": t, "feedback_preserved": bool(old_fb)}); return
    die("interests actions: show | feedback | update")

# ---- eject (v0.6.0, Point 7) -----------------------------------------------------------------------------------------
CORE_CONTRACT = [
    "registration in tracker.json (owner, routines, profile, retirement mode)",
    "gate check at the start of every routine run (exit 0/3/5)",
    "runlog heartbeat at the end of every run (including quiet runs)",
    "hard-floor lint (sourced output, read-only X, no trades or money moves)",
    "scoped winddown / unenroll of declared resources",
]

def cmd_eject(a):
    c = cfg(a.slug)
    if not a.yes:
        out({"dry_run": True, "slug": a.slug, "current_profile": profile_of(c), "would_set_profile": "custom",
             "monitor_kept": bool((c.get("monitor") or {}).get("id")), "retirement": a.retirement or retirement_mode(c),
             "core_contract": CORE_CONTRACT, "note": "re-run with --yes to switch this story to custom (ejected) mode"}); return
    t = now().isoformat(timespec="minutes")
    def f(c_):
        c_["profile"] = "custom"; c_["ejected_at"] = t
        if not getattr(a, "keep_format", False):
            ext = c_.setdefault("extensions", {})
            rep = ext.setdefault("report", {})
            rep["kind"] = "custom"
        if a.no_monitor and not (c_.get("monitor") or {}).get("id"): c_["monitor"] = None
        if a.retirement: c_["retirement"] = {"mode": a.retirement, "keep_history": True}
    c, _ = mutate(a.slug, f)
    log_line(a.slug, f"ejected to custom profile (retirement: {retirement_mode(c)})")
    out({"ok": True, "slug": a.slug, "profile": "custom", "ejected_at": t, "monitor_enabled": monitor_enabled(c),
         "retirement": retirement_mode(c), "core_contract": CORE_CONTRACT})

HOOK_EVENTS = ["monitor.event.detected", "monitor.execution.completed", "monitor.execution.failed"]
# parallel-cli's --webhook subscribes only monitor.event.detected; the relay's heartbeat needs completions too, so the
# webhook is set through the Parallel SDK that ships with parallel-cli (same stored login or PARALLEL_API_KEY).
HOOK_SNIPPET = r"""
import json, sys
from parallel_web_tools.core import monitor as m
a = json.load(sys.stdin)
kw = {"metadata": a["metadata"], "webhook": {"url": a["url"], "event_types": a["events"]} if a["url"] else None}
d = m._to_dict(m.create_client(None, "python").monitor.update(a["monitor_id"], **kw))
print(json.dumps({"monitor_id": d.get("monitor_id"), "webhook": d.get("webhook"), "metadata": d.get("metadata")}))
"""

def parallel_python():
    if os.environ.get("PARALLEL_PY"): return os.environ["PARALLEL_PY"]
    try:
        with open(os.path.realpath(CLI)) as f: first = f.readline()
        if first.startswith("#!") and "python" in first: return first[2:].strip().split()[0]
    except OSError: pass
    die(f"can't find the Python that runs {CLI}; set PARALLEL_PY")

def cmd_hook(a):
    c = cfg(a.slug); m = c.get("monitor") or {}
    if not m.get("id"): die(f"{a.slug} has no monitor yet")
    if a.off and monitor_status(m["id"]) in GONE:   # a cancelled monitor can't be updated and never calls the relay
        mutate(a.slug, lambda c_: c_.pop("push", None)); log_line(a.slug, "webhook off: monitor already cancelled")
        out({"ok": True, "tracker": a.slug, "monitor_id": m["id"], "webhook": None, "note": "monitor cancelled; nothing to remove"}); return
    url = None if a.off else (a.url or (load(os.path.join(ROOT, "_setup.json"), {}).get("push") or {}).get("relay_url"))
    if not a.off and not url: die("no relay url: pass --url or set push.relay_url in _setup.json")
    if url and not url.startswith("https://"): die("relay url must be https")
    meta = {"tracker": a.slug, "freq_h": str(stale_freq_h(c))}   # the slower of day and night cadence (active hours)
    iid = setup_install_id()
    if iid: meta["install_id"] = iid
    r = subprocess.run([parallel_python(), "-c", HOOK_SNIPPET], input=json.dumps({"monitor_id": m["id"], "url": url, "events": HOOK_EVENTS, "metadata": meta}),
                       capture_output=True, text=True, timeout=60)
    if r.returncode: die("webhook update failed: " + scrub((r.stderr.strip().splitlines() or ["?"])[-1])[:300])
    got = json.loads(r.stdout.strip().splitlines()[-1])
    if a.off:
        if got.get("webhook"): die(f"webhook still set: {got.get('webhook')}")
        mutate(a.slug, lambda c_: c_.pop("push", None)); log_line(a.slug, "webhook removed")
        out({"ok": True, "tracker": a.slug, **got}); return
    if sorted((got.get("webhook") or {}).get("event_types") or []) != sorted(HOOK_EVENTS): die(f"webhook not set as asked: {got.get('webhook')}")
    mutate(a.slug, lambda c_: c_.__setitem__("push", {"relay_url": url, "set_at": now().isoformat(timespec="seconds")}))
    log_line(a.slug, f"webhook -> relay {url}")
    out({"ok": True, "tracker": a.slug, **got})


KIT_DIR = os.path.dirname(os.path.abspath(__file__))
RELAY_PY = os.path.join(KIT_DIR, "relay", "relay.py")

def watch_shaped(c):
    """Watch stories get the Watch brief and name with or without a Parallel monitor; reading lists and custom bots enroll."""
    return profile_of(c) == "watch"

def default_routine_kind(c):
    if profile_of(c) == "reading-list": return "digest"
    if has_alerts(c) and not has_digest(c): return "sweep"
    if has_digest(c): return "digest"
    return "sweep" if profile_of(c) == "watch" else "run"

def uses_parallel_cli(c):
    if monitor_enabled(c): return True
    e = ext_of(c)
    for pl in e.get("plugins") or []:
        name = pl.get("name") if isinstance(pl, dict) else pl
        if str(name or "").strip().lower() == "parallel": return True
    for s_ in e.get("sources") or []:
        if not isinstance(s_, dict) or not s_.get("enabled", True): continue
        if str(s_.get("plugin") or "").strip().lower() == "parallel": return True
        if "parallel-cli" in str(s_.get("how") or "").lower(): return True
    return False

def uses_x(c):
    x = c.get("x") or {}
    if any(x.get(k) for k in ("keep", "watch", "keywords")): return True
    for s_ in ext_of(c).get("sources") or []:
        if isinstance(s_, dict) and s_.get("enabled", True) and s_.get("type") == "x_search": return True
    return False

def route_id_of(c, slug=None):
    mid = (c.get("monitor") or {}).get("id")
    if mid: return mid
    return f"story_{slug or c.get('slug')}" if not monitor_enabled(c) else "<monitor_id>"

def render(name, c):
    with open(os.path.join(KIT_DIR, "templates", name)) as f: t = f.read()
    si = schedule_info(c); when = si["when"]; sw = si.get("sweep_cron") or {}
    hold_note = "; it starts when the active hours open, so held alerts go out then" if (ah_of(c) or {}).get("quiet_alerts", "hold") == "hold" and ah_of(c) else ""
    srcs = [x for x in (ext_of(c).get("sources") or []) if isinstance(x, dict) and x.get("enabled", True)]
    pushed_names = {p_["name"] for p_ in (relay_sched(c).get("pollers") or [])}
    has_unpushed = any(x.get("name") not in pushed_names for x in srcs)
    if has_unpushed or (not monitor_enabled(c) and not pushed_names):   # some news only arrives on a sweep
        sweep_line = f"routine tracker-sweep (kind sweep), cron `{sw.get('push_off')}` in {sw.get('zone')} (sources without `push` only run on a sweep, so use this cron even when Tail Slap is on{hold_note})"
    else:
        sweep_line = (f"routine tracker-sweep (kind sweep), cron `{sw.get('push_on')}` with Tail Slap on (one backstop sweep), else `{sw.get('push_off')}` (three a day), in {sw.get('zone')}" + hold_note)
    digest_line = f"routine tracker-digest (kind digest), cron `{si['cron']}` in {si['zone']} ({si['cron_note']})" if si["cron"] else None
    cron_line = "; and ".join(x for x in [digest_line, sweep_line if has_alerts(c) else None] if x)
    m = c.get("monitor") or {}; ad = c.get("adopted") or {}; e = ext_of(c); dd = c.get("dedup") or {}
    rf_list = []
    for x in dd.get("read_from") or []:
        if isinstance(x, str): rf_list.append(x)
        elif isinstance(x, dict) and x.get("slug"): rf_list.append(f"{x['slug']} ({x.get('days', 7)}d)")
    if monitor_enabled(c):
        monitor_line = f"the monitor {m.get('id') or '(not created yet)'} ({m.get('frequency') or '(not set)'})"
        watch_scope = f" and its Parallel monitor ({m.get('id') or '(not created yet)'}). I read the web and X,"
        access_line = "kit selfcheck, Parallel auth, one built-in X search"
        push_step = "If Tail Slap is on, register your route and ping it."
        setup_scope = "my sweep or digest routine, my push routine, my Tail Slap route"
        built_by_tail = " and relay"
        sources_label = "X sources"
    else:
        monitor_line = "no Parallel monitor (news comes from the sources below)"
        watch_scope = " (monitor-free). I read only my declared sources,"
        acc = ["kit selfcheck"]
        if uses_parallel_cli(c): acc.append("Parallel auth")
        if uses_x(c): acc.append("one built-in X search")
        access_line = ", ".join(acc)
        has_rp = bool(relay_sched(c).get("pollers"))
        if has_rp:
            push_step = f"If Tail Slap is on, register your route (`story_{c['slug']}`), ask {parent_agent_name()} to apply pollers (`tracker.py relay {c['slug']} apply`), and ping it."
            setup_scope = "my sweep or digest routine, my push routine, my Tail Slap route"
            built_by_tail = " and relay"
        else:
            push_step = "No Tail Slap route needed (this story runs on its scheduled routines)."
            setup_scope = "my sweep or digest routine"
            built_by_tail = ""
        sources_label = "X sources" if uses_x(c) else "sources"
    rk = default_routine_kind(c)
    affects = (c.get("affects_you") or "").strip().rstrip(".")
    req_why = (e.get("report") or {}).get("require_why") if "require_why" in (e.get("report") or {}) else bool(affects)
    vals = {"title": c["title"], "slug": c["slug"], "affects": affects,
            "affects_clause": f" Why it matters to them: {affects}." if affects else "",
            "why_tldr_tail": ", why it matters" if req_why else "",
            "when": when,
            "profile": profile_of(c), "retirement_mode": retirement_mode(c),
            "monitor_id": m.get("id") or ("(none — monitor-free)" if not monitor_enabled(c) else "(not created yet)"),
            "frequency": m.get("frequency") or ("(none)" if not monitor_enabled(c) else "(not set)"),
            "monitor_line": monitor_line, "watch_scope": watch_scope, "access_line": access_line, "push_step": push_step,
            "setup_scope": setup_scope, "built_by_tail": built_by_tail, "sources_label": sources_label,
            "x_tldr_tail": ", what's on X" if (monitor_enabled(c) or uses_x(c)) else "",
            "enroll_monitor_phrase": "custom bot" if monitor_enabled(c) else "monitor-free bot",
            "enroll_monitor_note": (f"Monitor: {m.get('id') or '(not created yet)'} ({m.get('frequency') or '(not set)'})." if monitor_enabled(c) else "No Parallel monitor is created."),
            "interest_file": interest_file(c["slug"], c) if c.get("interest_profile") else "(none)",
            "sent_file": sent_log_path(c["slug"], c),
            "read_from": ", ".join(rf_list) or "none",
            "scripts_dir": p(c["slug"], "scripts"),
            "material": "; ".join((c.get("bar") or {}).get("material") or []) or "(see tracker.json)",
            "noise": "; ".join((c.get("bar") or {}).get("noise") or []) or "(see tracker.json)", "trackers_dir": ROOT,
            "cron_line": cron_line, "hours_line": "Active hours: " + hours_text(ah_of(c)) + "." if ah_of(c) else "Active hours: none (around the clock).",
            "ext_block": ext_render(c), "mode": c.get("mode") or "event", "agent_name": (c.get("owner") or {}).get("agent_name") or default_bot_name(c),
            "routine_kind": rk,
            "routine_line": (f"Routines: {cron_line}.\n" if profile_of(c) == "watch" and cron_line else f"Routine: {digest_line}.\n" if digest_line else ""),
            "interests_bullet": (f"- Living interests (`{interest_file(c['slug'], c)}`): read via `tracker.py interests {c['slug']} show`; refresh active threads with `interests update --file <md>` (owner feedback preserved) and record chat preferences with `interests feedback --more/--less`. During shadow mode, keep adopted `interests.md` read-only.\n"
                                 if c.get("interest_profile") else ""),
            "old_routines": ", ".join(ad.get("old_routines") or []) or "your old routines", "old_worker": ad.get("old_worker") or "(none recorded)",
            "shadow_until": ad.get("shadow_until") or "cutover", "seeded": str(ad.get("seeded_events", 0)),
            "baseline_note": f" from {os.path.basename(ad['baseline_from'])}" if ad.get("baseline_from") else " (no file given)",
            "relay_line": relay_line(c), "pollers": ", ".join(f"{x['name']} ({x['kind']})" for x in relay_sched(c)["pollers"]) or "none",
            "intro": (f"the owner said to end the shadow run: \"{c['title']}\" (slug {c['slug']}) is cut over to the kit now, and your kit routines send the reports."
                      if ad.get("shadow_until") else f"you are now the kit's story bot for \"{c['title']}\" (slug {c['slug']}), adopted from your existing setup with no shadow run: the owner said to switch now."),
            "custom_line": ("Customized for this story: " + ext_short(c) + (f"; labeled {e['report']['signal']['kind']} signal (sourced label, never a trading instruction)" if ((e.get("report") or {}).get("signal")) else "") + ". Hard floor stays: sourced output, no trades or money moves, read-only on X.") if e else ""}
    for k, v in vals.items(): t = t.replace("{{" + k + "}}", str(v))
    return t

def relay_line(c):
    sc = relay_sched(c); tr = sc.get("trigger"); parts = []
    if tr: parts.append(f"Tail Slap starts a monitor run in each of these hours ({tr.get('tz') or 'local'}): {tr['hours']}" + (f", {tr['days']}" if tr.get("days") else ""))
    if sc["pollers"]: parts.append("Tail Slap polls between runs and rings your push routine with `source.new`: "
                                   + "; ".join(f"{x['name']} ({x['kind']}, every {x['every_min']} min" + (f", hours {x['hours']}" if x.get("hours") else "") + ")" for x in sc["pollers"]))
    return ("Real time: " + ". ".join(parts) + ".") if parts else ""

def watch_name(title):
    base = title.strip()
    return base if base.lower().endswith(" watch") else f"{base} Watch"

def default_bot_name(c):
    return (watch_name(c["title"]) if watch_shaped(c) else c["title"])[:60]

def cmd_brief(a):
    c = cfg(a.slug)
    if not watch_shaped(c):
        fl = "; ".join(hard_floor_for(c))
        job = (c.get("affects_you") or c["title"]).strip().rstrip(".")
        when_s = schedule_info(c)["when"]
        when_s = (when_s[0].upper() + when_s[1:]) if when_s else "Scheduled run"
        desc = (f"I'm {default_bot_name(c)}, a {'monitored' if monitor_enabled(c) else 'monitor-free'} {profile_of(c)} bot in {parent_agent_name()}'s tracker-kit fleet "
                f"(slug `{c['slug']}`, retirement mode: `{retirement_mode(c)}`).\n\n"
                f"Job: {job}. {when_s}.\n"
                f"Files live under `{p(c['slug'])}/` (bot-owned scripts in `{p(c['slug'], 'scripts')}/` survive kit upgrades).\n"
                f"Hard floor: {fl}.")
    else:
        desc = render("child-description.md", c).strip()
    brief_tpl = "child-brief.md" if watch_shaped(c) else "enroll-brief.md"
    adopt_tpl = "enroll-brief.md" if not monitor_enabled(c) else "adopt-brief.md"
    out({"name": default_bot_name(c), "profile": profile_of(c),
         "description": desc, "description_chars": len(desc),
         "schedule": schedule_info(c), "active_hours": window_info(c), "extensions": ext_summary(ext_of(c)),
         "brief": render(brief_tpl, c).strip(), **({"adopt_brief": render(adopt_tpl, c).strip()} if c.get("adopted") else {})})

def relay_cmd(*args):
    r = subprocess.run([sys.executable, RELAY_PY, *args], capture_output=True, text=True, timeout=120)
    try: return r.returncode, json.loads(r.stdout)
    except ValueError: return r.returncode, {"error": scrub((r.stdout or r.stderr).strip())[-300:]}

def relay_on():
    return bool((load(os.path.join(ROOT, "_setup.json"), {}).get("push") or {}).get("relay_url"))

def admin_key_present():
    return os.path.exists(os.environ.get("RELAY_ADMIN_KEY_FILE", os.path.join(ROOT, "_relay", "admin.key")))

def relay_routes_and_scheds():
    """({monitor_id: route}, [sched_id]) from the relay, or (None, None) when route mode is off/unreachable."""
    if not (relay_on() and admin_key_present()): return None, None
    code, d = relay_cmd("route", "ls")
    if code != 0: return None, None
    return {r["monitor_id"]: r for r in d.get("routes", [])}, list(d.get("schedules") or [])

def relay_routes():
    return relay_routes_and_scheds()[0]

def setup_push(): return load(os.path.join(ROOT, "_setup.json"), {}).get("push") or {}

def bot_stories(slug, c, retiring=()):
    """Other live stories run by the same story bot (matched by agent_id, else by name). A bot that still runs one must
    not be deleted: deleting a bot deletes every routine on it."""
    o = c.get("owner") or {}; aid, name = o.get("agent_id"), o.get("agent_name")
    if not (aid or name): return []
    res = []
    for s_ in trackers():
        if s_ == slug or s_ in retiring: continue
        oc = safe_cfg(s_)
        if not oc or oc.get("status") == "deleted" or host(oc) != "child": continue
        oo = oc.get("owner") or {}
        if (aid and oo.get("agent_id") == aid) or (not aid and oo.get("agent_name") and same_name(oo["agent_name"], name)): res.append(s_)
    return res

def bot_name(c): return (c.get("owner") or {}).get("agent_name") or "(no bot name recorded: see owner.agent_id)"

def owner_bot_step(slug, c, retiring=()):
    """The owner's line for a retired/unenrolled child story: delete the bot, keep it when shared, or keep it on unenroll."""
    name = bot_name(c); rs = routines_of(c); left = ", ".join(routine_label(r) for r in rs)
    if retirement_mode(c) == "unenroll":
        return (f"keep the bot '{name}', its chat history, and its workspace files intact (retirement mode: unenroll). "
                + (f"Pause or remove only its enrolled kit routine(s) ({left}) if still listed." if rs else "No kit routines are left on it."))
    others = bot_stories(slug, c, retiring)
    if others:
        return (f"keep the bot '{name}': it still runs {', '.join(others)}, so don't delete it"
                + (f". Its {slug} routines ({left}) delete themselves on their next run (their gate exits 5)" if rs else "") + ".")
    return (f"delete the bot '{name}': right-click it in the sidebar > Delete ("
            + (f"{left}; deleting the bot removes them" if rs else "no routines are left on it")
            + f"). 'Hide from sidebar' is not enough: a hidden bot's routines keep running. Then tell {parent_agent_name()}, which runs `tracker.py retired {slug} --bot-deleted`.")

def push_routine_live(c):
    return any(r["kind"] == "push" and r["state"] in ("active", "pending-delete") for r in routines_of(c))

def apply_routine(c, kind, state, rid, slug):
    """Mutate c's routine record for one kind. Returns {changed, what, note, replaced?}."""
    r = {}
    for k, v in (c.get("routines") or {}).items(): r[kind_key(k)] = v   # migrate 'tracker-digest' keys to 'digest'
    cur = r.get(kind); cur_id = cur if isinstance(cur, str) else (cur or {}).get("id")
    cur_state = "active" if isinstance(cur, str) else (cur or {}).get("state")
    t = now().isoformat(timespec="minutes"); res = {"changed": True, "what": None, "note": None}
    if state == "active":
        if cur_id and cur_id != rid: res["replaced"] = cur_id; res["note"] = f"replaced {cur_id}: delete that routine if it still exists (one {kind} routine per story)"
        r[kind] = {"id": rid, "state": "active", "at": t}; res["what"] = f"routine {kind} -> {rid}"
    elif state == "gone":
        if not cur_id: res.update(changed=False, note=f"no {kind} routine recorded: nothing to do")
        elif rid and rid != cur_id: res.update(changed=False, note=f"the recorded {kind} routine is {cur_id}, not {rid}: left as is")
        else: r.pop(kind, None); res["what"] = f"routine {kind} ({cur_id}) deleted"
    else:
        use = rid or cur_id
        if not use: die(f"no {kind} routine recorded for {slug}: pass --id <routine id>")
        if use == cur_id and cur_state == state: res.update(changed=False, note=f"already {state}")
        else: r[kind] = {"id": use, "state": state, "at": t}; res["what"] = f"routine {kind} ({use}) {state}"
    c["routines"] = r
    return res

def age_h(iso):
    try: return (now() - dt.datetime.fromisoformat(iso)).total_seconds() / 3600
    except (TypeError, ValueError): return None

def gate_errors(hours=48):
    """Recent gate skips that need a person (owner mismatch, corrupt file, bad prompt), newest per (slug, kind, error)."""
    rows = {}
    try:
        with open(os.path.join(ROOT, "_gate_errors.jsonl")) as f: lines = f.readlines()[-500:]
    except OSError: return []
    for l in lines:
        try: e = json.loads(l)
        except ValueError: continue
        h = age_h(e.get("at"))
        if h is None or h > hours: continue
        k = (e.get("slug"), e.get("kind"), e.get("error")); prev = rows.get(k)
        rows[k] = {**e, "count": (prev or {}).get("count", 0) + 1}
    fixes = {"owner_mismatch": "renamed bot: tracker.py set <slug> owner.agent_name='\"<new name>\"'; story moved to another bot: delete the old bot's routine for it",
             "corrupt": "fix or restore the story's tracker.json (log.md has its history); until then its routines skip",
             "status": "set a real status: tracker.py status <slug> active|paused|deleted",
             "usage": "a routine's gate line is malformed: rewrite its prompt from tracker-child (or `gate --host parent` for Glimcastor's)"}
    return [{**e, "fix": fixes.get(e.get("kind"), "read the error; the routine skipped these runs")} for e in rows.values()]

def cleanup_steps(slug, c, retiring=()):
    """What still needs a person or another bot after this story's monitor is cancelled. One entry per bot, by name."""
    o = c.get("owner") or {}; rs = routines_of(c); name = bot_name(c)
    steps = []
    if host(c) == "child":
        if o.get("bot_deleted_at"): return steps
        if not o.get("retired_at"):
            verb = "unenrolled" if retirement_mode(c) == "unenroll" else "retired"
            steps.append({"tracker": slug, "who": parent_agent_name(), "do": f"SendToAgent '{name}' ({o.get('agent_id')}): \"the owner {verb} {slug}; run tracker-child 'Retire or unenroll'\" and wait for its `retired {slug}` reply"})
        steps.append({"tracker": slug, "who": "owner", "bot": name, "do": owner_bot_step(slug, c, retiring)})
    elif rs:
        kinds = sorted({r["kind"] for r in rs})
        steps.append({"tracker": slug, "who": "Glimcastor, on an owner turn", "do": "shared routines " + ", ".join(routine_label(r) for r in rs)
                      + ": delete them only if `tracker.py gate --host parent` exits 5 (no hosted story left), then record it: "
                      + "; ".join(f"`tracker.py routine --host parent {k} --gone`" for k in kinds)
                      + ". Otherwise they keep serving other stories and skip this one. Each also deletes itself on its next run once the gate says 5."})
    return steps

def cmd_winddown(a):
    if not (a.all or a.slug): die("pass --slug SLUG (repeatable) or --all")
    if not a.dry_run and not a.yes: die("winddown cancels monitors (permanent); re-run with --yes after the user confirms, or --dry-run")
    slugs = list(dict.fromkeys(trackers() if a.all else a.slug))
    for s_ in slugs:   # all-or-nothing precheck: an unknown or unreadable story stops the run before anything changes
        if not slug_ok(s_) or not os.path.exists(p(s_, "tracker.json")): die(f"no tracker '{s_}' in {ROOT}; for a monitor with no folder use `tracker.py orphans`")
        cfg(s_)
    retiring = set(slugs)
    push = setup_push(); relay = bool(push.get("relay_url")) and not a.keep_routes
    route_mode = relay and admin_key_present()
    steps, manual, stories, shared_mon, removed_relays = [], [], [], {}, set()
    for slug in slugs:
        c = cfg(slug); mid = (c.get("monitor") or {}).get("id"); had_push = bool(c.get("push")); had_sched = bool(c.get("relay_sched"))
        relay_id = mid or (f"story_{slug}" if not monitor_enabled(c) and (had_sched or had_push or relay_sched(c).get("pollers")) else None)
        # a monitor another live story also uses (adopted) is never cancelled, and its route stays
        users = [s_ for s_ in trackers() if s_ not in retiring and (safe_cfg(s_) or {}).get("status") != "deleted"
                 and ((safe_cfg(s_) or {}).get("monitor") or {}).get("id") == mid] if mid else []
        if users: shared_mon[slug] = users; steps.append({"tracker": slug, "do": "keep monitor: a live story uses it too", "monitor": mid, "used_by": users})
        ms = monitor_status(mid) if mid and not users else None
        if mid and not users and ms not in GONE:
            steps.append({"tracker": slug, "do": "cancel monitor", "monitor": mid})
            if not a.dry_run:
                try:
                    r = subprocess.run([CLI, "monitor", "cancel", mid, "--json"], capture_output=True, text=True, timeout=60)
                    if r.returncode: steps[-1]["error"] = scrub((r.stderr or r.stdout).strip())[-200:]
                    else: log_line(slug, "winddown: monitor cancelled")
                except (OSError, subprocess.SubprocessError) as ex:
                    steps[-1]["error"] = scrub(str(ex))[:200]
        # mark deleted before touching the relay: any routine woken from here on (the push ping below) gates to exit 5
        if c.get("status") != "deleted":
            do_label = "mark unenrolled (deleted)" if retirement_mode(c) == "unenroll" else "mark deleted"
            steps.append({"tracker": slug, "do": do_label})
            if not a.dry_run:
                t_ = now().isoformat(timespec="minutes")
                def _mark_del(c_):
                    c_["status"] = "deleted"
                    if retirement_mode(c_) == "unenroll":
                        c_.setdefault("retirement", {"mode": "unenroll", "keep_history": True})["unenrolled_at"] = t_
                mutate(slug, _mark_del); log_line(slug, f"status -> deleted (winddown, mode {retirement_mode(c)})")
        relay_ok = True
        if relay_id and route_mode and not users:
            # route rm also drops the relay's heartbeat, schedule, pollers, and items for this route ID.
            code, d = relay_cmd("route", "get", relay_id, "--wait", "0")
            sc_exists = False
            if had_sched or not mid:
                scode, sd = relay_cmd("sched", "get", relay_id)
                sc_exists = bool(scode or sd.get("exists"))
            if code or d.get("exists") or had_push or had_sched or sc_exists:
                if d.get("exists") and push_routine_live(cfg(slug)):
                    # a push routine only runs when the relay rings it: ring it once so its gate (exit 5) deletes it
                    steps.append({"tracker": slug, "do": "ring the push routine once so it deletes itself", "monitor": relay_id})
                    if not a.dry_run:
                        pc, pd = relay_cmd("route", "ping", relay_id, "--tries", "1")
                        if pc: steps[-1]["warning"] = pd.get("error") or pd
                steps.append({"tracker": slug, "do": "remove relay route, schedule and heartbeat", "monitor": relay_id})
                if not a.dry_run:
                    code, d = relay_cmd("route", "rm", relay_id)
                    if code: steps[-1]["error"] = d.get("error") or d; relay_ok = False
                    else:
                        removed_relays.add(relay_id)
                        if had_sched: mutate(slug, lambda c_: c_.pop("relay_sched", None))
        elif mid and relay and had_push and not users:
            # single-route relay (no admin key): a signed relay.forget drops the heartbeat
            steps.append({"tracker": slug, "do": "forget heartbeat on the relay", "monitor": mid})
            if not a.dry_run:
                if not os.environ.get("PARALLEL_WEBHOOK_SECRET"):
                    steps[-1]["error"] = "PARALLEL_WEBHOOK_SECRET not in env"; relay_ok = False
                else:
                    code, d = relay_cmd("forget", push["relay_url"], mid)
                    if code: steps[-1]["error"] = d.get("error") or d; relay_ok = False
            if not relay_ok or a.dry_run:
                manual.append({"tracker": slug, "who": "the bot that deployed Tail Slap", "do": f"python3 {RELAY_PY} forget {push['relay_url']} {mid} (needs PARALLEL_WEBHOOK_SECRET), or the relay sends one relay.stale for it"})
        elif relay_id and relay and (had_sched or (not mid and (had_push or relay_sched(c).get("pollers")))) and not users:
            steps.append({"tracker": slug, "do": "remove relay route and schedule (admin key missing)", "monitor": relay_id,
                          **({"error": "admin key missing (_relay/admin.key)"} if not a.dry_run else {})})
            relay_ok = False
            manual.append({"tracker": slug, "who": "the bot that deployed Tail Slap", "do": f"restore _relay/admin.key (or run `python3 {RELAY_PY} route rm {relay_id}`), then re-run `tracker.py winddown --slug {slug} --yes`"})
        elif not a.keep_routes and not relay and (had_push or had_sched) and not users:
            rid_miss = relay_id or mid or f"story_{slug}"
            steps.append({"tracker": slug, "do": "remove relay route/schedule (push.relay_url missing in _setup.json)", "monitor": rid_miss,
                          **({"error": "push.relay_url missing in _setup.json"} if not a.dry_run else {})})
            relay_ok = False
            manual.append({"tracker": slug, "who": "the bot that deployed Tail Slap", "do": f"set push.relay_url in _setup.json (or remove route {rid_miss} directly via `python3 {RELAY_PY} route rm {rid_miss}`), then re-run `tracker.py winddown --slug {slug} --yes`"})
        if had_push:
            # keep the record until the relay step worked, so a re-run retries it
            if relay_ok:
                steps.append({"tracker": slug, "do": "clear webhook record"})
                if not a.dry_run: mutate(slug, lambda c_: c_.pop("push", None))
            else: steps.append({"tracker": slug, "do": "keep webhook record (relay step failed; re-run winddown to retry)"})
    # verify: re-read everything from the source of truth (route get, not list: KV lists lag up to a minute)
    left = []
    verify_sleep = float(os.environ.get("TRACKER_WINDDOWN_VERIFY_SLEEP", "1.5"))
    for slug in slugs:
        c = cfg(slug); mid = (c.get("monitor") or {}).get("id"); o = c.get("owner") or {}; users = shared_mon.get(slug)
        had_sched_v = bool(c.get("relay_sched")) or (not mid and bool(relay_sched(c).get("pollers")))
        relay_id = mid or (f"story_{slug}" if not monitor_enabled(c) and (had_sched_v or bool(c.get("push"))) else None)
        mst = monitor_status(mid) if mid and not users else None
        if mid and not users and mst not in GONE: left.append({"tracker": slug, "left": "monitor not cancelled" if mst else "monitor status unreadable", "monitor": mid})
        if relay_id and route_mode and not users:
            tries = 3 if (not a.dry_run and relay_id in removed_relays) else 1
            code, d = 0, {}
            for attempt in range(tries):
                code, d = relay_cmd("route", "get", relay_id, "--wait", "0")
                if not code and d.get("exists") is False: break
                if attempt + 1 < tries and verify_sleep > 0: time.sleep(verify_sleep * (attempt + 1))
            if code or d.get("exists") is not False: left.append({"tracker": slug, "left": "relay route" if d.get("exists") else "relay route unverified", "monitor": relay_id})
            if had_sched_v or not mid:
                scode, sd = 0, {}
                for attempt in range(tries):
                    scode, sd = relay_cmd("sched", "get", relay_id)
                    if not scode and sd.get("exists") is False: break
                    if attempt + 1 < tries and verify_sleep > 0: time.sleep(verify_sleep * (attempt + 1))
                if scode or sd.get("exists") is not False: left.append({"tracker": slug, "left": "relay schedule" if sd.get("exists") else "relay schedule unverified", "monitor": relay_id})
        elif relay_id and relay and (had_sched_v or bool(c.get("push"))) and not users:
            why = "relay heartbeat unverified (admin key or PARALLEL_WEBHOOK_SECRET missing)" if (mid and not had_sched_v) else "relay route/schedule unverified (admin key missing)"
            left.append({"tracker": slug, "left": why, "monitor": relay_id})
        elif not a.keep_routes and not relay and (bool(c.get("push")) or bool(c.get("relay_sched"))) and not users:
            left.append({"tracker": slug, "left": "relay route/schedule unverified (push.relay_url missing in _setup.json)", "monitor": relay_id or mid or f"story_{slug}"})
        if c.get("status") != "deleted": left.append({"tracker": slug, "left": "status not deleted"})
        manual += cleanup_steps(slug, c, retiring)
        stories.append({"tracker": slug, "profile": profile_of(c), "retirement": retirement_mode(c), "host": host(c), "agent": o.get("agent_name"), "status": c.get("status"), "monitor_status": mst,
                        "child_retired": bool(o.get("retired_at")) if host(c) == "child" else None,
                        "bot_deleted": bool(o.get("bot_deleted_at")) if host(c) == "child" else None,
                        "routines_left": [routine_label(r) for r in routines_of(c)], **({"monitor_kept_for": users} if users else {}),
                        "mode": c.get("mode"), "extensions": ext_short(c), "sources": len((st(slug).get("sources") or {}))})
        ad = c.get("adopted") or {}
        if ad.get("old_worker") and retirement_mode(c) != "unenroll":
            manual.append({"tracker": slug, "who": "owner (or the bot that deployed it)", "do": f"if the Cloudflare Worker '{ad['old_worker']}' from before adoption still exists, delete it "
                           "(Workers & Pages > the Worker > Settings > Delete). Its monitor is cancelled, so it gets no more webhooks; Glimcastor never touches it"})
        if ad and not ad.get("cutover_at") and ad.get("old_routines"):
            if retirement_mode(c) == "unenroll":
                manual.append({"tracker": slug, "who": bot_name(c), "do": f"keep the pre-adoption routines {', '.join(ad['old_routines'])} intact (retirement mode: unenroll; remove only enrolled kit routines)"})
            else:
                manual.append({"tracker": slug, "who": bot_name(c), "do": f"the pre-adoption routines {', '.join(ad['old_routines'])} have no kit gate: delete them (deleting the bot removes them too)"})
    if host_gate()[0] == 5 and any(host(cfg(s_)) == "parent" and routines_of(cfg(s_)) for s_ in slugs):
        manual.append({"who": f"{parent_agent_name()}, on an owner turn", "do": f"no hosted story is left: delete {parent_agent_name()}'s own tracker-sweep / tracker-push routines, then `tracker.py routine --host parent sweep --gone` (and push)"})
    if a.all and push.get("relay_url"):
        manual.append({"do": "remove Tail Slap if no story uses it any more: relay.py teardown --yes (tracker-relay skill)", "who": "the bot that deployed it"})
    any_mon = any((cfg(s_).get("monitor") or {}).get("id") for s_ in slugs)
    if any_mon:
        manual.append({"do": "if you are done with Parallel: platform.parallel.ai > Settings > API keys > revoke the key; Settings > Webhooks > rotate the signing secret (it is org-wide)", "who": "owner"})
    # dry run: steps = what a real run would do; left = what exists right now (empty = already clean)
    real_steps = [s for s in steps if not s["do"].startswith("keep monitor")]
    out({"dry_run": a.dry_run, "trackers": slugs, "already_retired": not real_steps and not left, "steps": steps, "left": left,
         "verified_zero": not left, "stories": stories, "manual": manual})
    if left and not a.dry_run: sys.exit(1)

def host_gate():
    """(exit code, reason, slugs) for Glimcastor's shared routines. Never 5 while any story file is unreadable."""
    par, bad = [], []
    for s_ in trackers():
        try: c = load(p(s_, "tracker.json"), None)
        except Corrupt: bad.append(s_); continue
        if c is not None and host(c) == "parent": par.append((s_, c))
    act = [s_ for s_, c in par if c.get("status") == "active"]
    if act: return 0, "hosted stories are active", act
    if bad: return 3, f"unreadable story files ({', '.join(bad)}): skipping, not deleting anything", []
    if any(c.get("status") == "paused" for _, c in par): return 3, "every hosted story is paused", []
    if not os.path.isdir(ROOT): return 3, f"trackers dir {ROOT} is missing: skipping, not deleting anything", []
    return 5, "no story hosted by Glimcastor is left", []

def cmd_gate(a):
    """Exit 0 run, 3 skip quietly, 5 delete this routine. Nothing else: errors and bad input are a skip (3), never a delete."""
    def done(code, reason, **kw):
        out({"run": code == 0, "action": {0: "run", 3: "skip", 5: "delete_routine"}[code], "reason": reason, **kw}); sys.exit(code)
    if not os.path.isdir(ROOT): done(3, f"trackers dir {ROOT} is missing (box replaced, or TRACKERS_DIR wrong?): skipping, not deleting anything")
    if a.host == "parent":
        code, reason, act = host_gate(); done(code, reason, slugs=act)
    if not a.slug: gate_skip("pass SLUG or --host parent", "usage")
    if not slug_ok(a.slug): gate_skip(f"bad slug {a.slug!r}", "usage")
    try: c = load(p(a.slug, "tracker.json"), None)
    except Corrupt as e: gate_skip(str(e), "corrupt")
    if c is None: done(5, f"story folder {p(a.slug)} is gone")
    if c.get("status") == "deleted": done(5, "story is retired (status deleted)")
    if c.get("status") not in ("active", "paused"):
        gate_skip(f"unknown status {c.get('status')!r}; fix it with `tracker.py status {a.slug} active|paused|deleted`", "status")
    if monitor_enabled(c) and not (c.get("monitor") or {}).get("id"): done(3, "story has no monitor yet (intake not finished)")
    o = c.get("owner") or {}
    if a.agent and host(c) == "child" and o.get("agent_name") and not same_name(o["agent_name"], a.agent):
        # a renamed bot must not lose a live story's routine: skip and let `orphans` surface it, never delete
        gate_note("owner_mismatch", f"story is recorded as run by '{o['agent_name']}', gate called by '{a.agent}'")
        done(3, f"story is recorded as run by '{o['agent_name']}', not '{a.agent}': skipping. Renamed bot? "
                f"tracker.py set {a.slug} owner.agent_name='\"{a.agent}\"'. Story moved? delete this routine.")
    pname = parent_agent_name()
    if a.agent and host(c) == "parent" and not same_name(a.agent, pname): done(5, f"story is hosted by {pname}, not a story bot")
    if c.get("status") == "paused": done(3, "story is paused")
    kind = kind_key(a.kind) if a.kind else None
    if kind in GATE_ALIASES: kind = GATE_ALIASES[kind]   # v0.5.4: a manual "check now" gates like a sweep
    if kind and kind not in KINDS:
        if not (is_custom_kinds(c) and re.fullmatch(NAME_RE, kind)):
            gate_skip(f"--kind must be sweep, digest, push or check (manual), got {a.kind!r}", "usage")
    extra = {"profile": profile_of(c)}
    if c.get("interest_profile"): extra["interest_profile"] = interest_file(a.slug, c)
    if kind_key(a.kind or "") in GATE_ALIASES: extra["manual"] = True
    if ext_of(c): extra["extensions"] = f"read `tracker.py ext {a.slug} show` first and follow it (base + extensions; the hard floor always holds)"
    try: extra["budget_left"] = budget_left(c, st(a.slug))
    except Exception: pass   # never let a budget read turn a run into a skip
    if shadow_on(c):
        ad = c["adopted"]; extra["shadow"] = True; extra["shadow_until"] = ad.get("shadow_until")
        extra["shadow_note"] = ("shadow run: draft and lint as usual, archive with `tracker.py report <slug> <draft> --shadow --strict`, keep adopted interests.md read-only, log `runlog --result shadow`, send the owner nothing"
                                + ("; the parallel run is over: ask the owner about cutover" if ad.get("shadow_until") and today() >= ad["shadow_until"] else ""))
    wi = window_info(c)
    if wi["set"]:
        extra["active_hours"] = {k: wi[k] for k in ("in_window", "quiet", "hold", "opens_at", "closes_at") if k in wi}
        if kind == "sweep" and monitor_enabled(c) and (ah_of(c) or {}).get("night_frequency"): extra["night_cadence"] = hours_apply(a.slug, c)
        if wi["hold"] and kind in ("sweep", "push"):
            done(3, f"quiet hours until {wi.get('opens_at')}: alerts are held; the first sweep after the window opens catches up", **extra)
    done(0, "story is active" + (" (shadow run: send nothing)" if extra.get("shadow") else ""), **extra)

def cmd_routine(a):
    state = "paused" if a.paused else "pending-delete" if a.pending_delete else "gone" if a.gone else ("active" if a.id else None)
    if not state: die("pass --id ID, --pending-delete, --paused or --gone")
    if a.host == "parent":   # Glimcastor's shared routines are recorded on every hosted story
        if len(a.args) != 1: die("with --host parent pass only KIND, e.g. tracker.py routine --host parent sweep --gone")
        kind = norm_kind(a.args[0]); rows = []
        for s_ in trackers():
            c = safe_cfg(s_)
            if not c or host(c) != "parent": continue
            has = any(r_["kind"] == kind for r_ in routines_of(c))
            if (state == "active" and c.get("status") == "deleted") or (state != "active" and not has): continue
            _, res = mutate(s_, lambda c_: apply_routine(c_, kind, state, a.id, s_))
            if res["what"]: log_line(s_, res["what"] + " (shared)")
            rows.append({"tracker": s_, **res})
        out({"ok": True, "host": "parent", "kind": kind, "stories": rows}); return
    if len(a.args) != 2: die("usage: tracker.py routine SLUG KIND (--id ID | --pending-delete | --paused | --gone); KIND is sweep, digest, push or old")
    if kind_key(a.args[1]) == "old": return routine_old(a, a.args[0], state)
    slug = a.args[0]
    if not slug_ok(slug): die(f"bad story slug {slug!r}")
    c0 = cfg(slug); kind = norm_kind(a.args[1], c0)
    c, res = mutate(slug, lambda c_: apply_routine(c_, kind, state, a.id, slug))
    if res["what"]: log_line(slug, res["what"])
    out({"ok": True, "kind": kind, "changed": res["changed"], **({"note": res["note"]} if res["note"] else {}),
         **({"replaced": res["replaced"]} if res.get("replaced") else {}), "routines": routines_of(c)})

def cmd_pushlog(a):
    """v0.5.2: one normalized line per push wake: local time with offset, type, tracker, monitor_id, webhook_id, and for
    source.new the poller's source, kind and count. Only these fields are copied (the body is untrusted); never content."""
    raw = a.body if a.body is not None else sys.stdin.read()
    try: b = json.loads(raw)
    except json.JSONDecodeError: die("pushlog: the body is not JSON")
    if not isinstance(b, dict): die("pushlog: the body must be a JSON object")
    s_ = lambda v, n=80: v[:n] if isinstance(v, str) else None
    typ = s_(b.get("type"), 40)
    row = {"at": now().isoformat(timespec="seconds"), "type": typ, "tracker": s_(b.get("tracker"), 64), "monitor_id": s_(b.get("monitor_id")),
           "webhook_id": s_(a.webhook_id) or s_(b.get("webhook_id"))}
    if typ == "source.new":
        row.update({"source": s_(b.get("source"), 48), "kind": s_(b.get("kind"), 20),
                    "count": b.get("count") if isinstance(b.get("count"), int) and not isinstance(b.get("count"), bool) else None})
        if isinstance(b.get("sources"), list):
            srcs_clean = []
            for x in b["sources"]:
                if not isinstance(x, dict): continue
                nm = s_(x.get("name"), 48); kd = s_(x.get("kind"), 20); cnt = x.get("count")
                if nm and kd and isinstance(cnt, int) and not isinstance(cnt, bool):
                    srcs_clean.append({"name": nm, "kind": kd, "count": cnt})
                    if len(srcs_clean) >= 8: break
            if srcs_clean:
                row["sources"] = srcs_clean
    path = os.path.join(ROOT, "_push_log.jsonl"); os.makedirs(ROOT, exist_ok=True)
    with open(path, "a") as h:
        fcntl.flock(h, fcntl.LOCK_EX); h.write(json.dumps(row, ensure_ascii=False) + "\n"); fcntl.flock(h, fcntl.LOCK_UN)
    out({"ok": True, "logged": row})

def routine_old(a, slug, state):
    """v0.5.2: record what happened to an adopted story's pre-kit routine: --gone (deleted) or --paused (an agent turn
    can't delete a schedule-only routine; the owner deletes it). orphans lists the paused and unrecorded ones."""
    if not slug_ok(slug): die(f"bad story slug {slug!r}")
    if state not in ("gone", "paused") or not a.id: die("usage: tracker.py routine SLUG old --id <old routine name> (--gone | --paused)")
    c = cfg(slug); ad = c.get("adopted") or {}
    if not ad: die(f"{slug} wasn't adopted: it has no old routines")
    t_ = now().isoformat(timespec="minutes")
    def f(c_):
        ad_ = c_["adopted"]; olds = ad_.setdefault("old_routines", [])
        if a.id not in olds: olds.append(a.id)
        ad_.setdefault("old_routine_state", {})[a.id] = {"state": state, "at": t_}
    c, _ = mutate(slug, f); log_line(slug, f"old routine {a.id}: {state}")
    left = old_routines_left(slug, c)
    out({"ok": True, "old_routine": a.id, "state": state, "left": left,
         **({"owner_action": owner_old_action(c, [x["name"] for x in left if x["state"] == "paused"])} if any(x["state"] == "paused" for x in left) else {})})

def old_routines_left(slug, c):
    """Old routines of an adopted story not recorded as gone: [{name, state: paused|unrecorded}]."""
    ad = c.get("adopted") or {}; recs = ad.get("old_routine_state") or {}
    return [{"name": n, "state": (recs.get(n) or {}).get("state") or "unrecorded"} for n in ad.get("old_routines") or [] if (recs.get(n) or {}).get("state") != "gone"]

def owner_old_action(c, names):
    return (f"delete the paused routine{'s' if len(names) > 1 else ''} {', '.join(names)} from {bot_name(c)}'s routine list "
            "(a bot can't delete a schedule-only routine from an agent-started turn; paused, it sends nothing)")

def cmd_retired(a):
    c = cfg(a.slug); name = (c.get("owner") or {}).get("agent_name") or a.by or "this bot"
    if a.bot_deleted:
        if host(c) != "child": die(f"{a.slug} is hosted by Glimcastor (host parent): there is no story bot to delete")
        if c.get("status") != "deleted": die(f"{a.slug} is still {c.get('status')}: run `tracker.py winddown --slug {a.slug} --yes` first")
        t = now().isoformat(timespec="minutes"); o0 = c.get("owner") or {}
        def gone(c_):
            o = c_.setdefault("owner", {}); o["bot_deleted_at"] = o.get("bot_deleted_at") or t; c_["routines"] = {}
        # the deleted bot took every routine it had: clear them on its other retired stories too
        same = [s_ for s_ in trackers() if s_ != a.slug and host(safe_cfg(s_) or {}) == "child"
                and ((o0.get("agent_id") and ((safe_cfg(s_) or {}).get("owner") or {}).get("agent_id") == o0["agent_id"])
                     or (not o0.get("agent_id") and o0.get("agent_name") and same_name(((safe_cfg(s_) or {}).get("owner") or {}).get("agent_name"), o0["agent_name"])))]
        also = [s_ for s_ in same if (safe_cfg(s_) or {}).get("status") == "deleted"]
        live = [s_ for s_ in same if (safe_cfg(s_) or {}).get("status") != "deleted"]
        for s_ in [a.slug] + also:
            mutate(s_, gone); log_line(s_, f"owner deleted the bot '{name}' (its routines went with it)")
        out({"ok": True, "tracker": a.slug, "bot_deleted": True, "routines_left": [], "also_cleared": also, "still_live": live,
             **({"warning": f"that bot also ran {', '.join(live)}, which now has no bot: retire it (winddown) or give it a new one (tracker-intake)"} if live else {})})
        return
    if c.get("status") != "deleted":
        die(f"{a.slug} is still {c.get('status')}: on an owner turn run `tracker.py winddown --slug {a.slug} --yes` first; otherwise ask Glimcastor")
    mid = (c.get("monitor") or {}).get("id"); ms = monitor_status(mid) if mid else None
    def f(c_):
        o = c_.setdefault("owner", {}); already = bool(o.get("retired_at"))
        if not already: o["retired_at"] = now().isoformat(timespec="minutes"); o["retired_by"] = a.by or o.get("agent_name")
        o["leftover"] = [routine_label(r) for r in routines_of(c_)]
        return already
    c, already = mutate(a.slug, f); left = c["owner"]["leftover"]
    if not already: log_line(a.slug, "retired by story bot; left: " + (", ".join(left) or "nothing"))
    zero = (ms in GONE) if mid else True
    if host(c) == "child":
        if retirement_mode(c) == "unenroll": owner_action = owner_bot_step(a.slug, c)
        else:
            others = bot_stories(a.slug, c)
            if others: owner_action = owner_bot_step(a.slug, c)
            else: owner_action = (f"delete the bot '{name}': right-click it in the sidebar > Delete" + (f" (that also removes {', '.join(left)})" if left else " (it has no routines left)")
                                  + ". 'Hide from sidebar' keeps routines running.")
    else: owner_action = ("delete " + ", ".join(left) + " if `tracker.py gate --host parent` exits 5") if left else "nothing"
    mtxt = ({"not_found": "gone", None: "unreadable"}.get(ms, ms)) if mid else "none"
    verb = "unenrolled" if retirement_mode(c) == "unenroll" else "retired"
    reply = f"{verb} {a.slug}: monitor {mtxt}, verified_zero {str(zero).lower()}, routines left: {', '.join(left) or 'none'}"
    o = c.get("owner") or {}
    warn = f"--by '{a.by}' differs from the recorded bot '{o.get('agent_name')}'" if a.by and o.get("agent_name") and not same_name(a.by, o["agent_name"]) else None
    out({"ok": zero, "tracker": a.slug, "already": already, "monitor_status": ms, "verified_zero": zero, "routines_left": left,
         "owner_action": owner_action, "reply": reply, **({"warning": warn} if warn else {})})
    if not zero: sys.exit(1)

def list_monitors(soft=False):
    mons, cur = [], None
    for _ in range(20):
        args = ["monitor", "list", "--limit", "500"] + (["--cursor", cur] if cur else [])
        if soft:
            try:
                r = subprocess.run([CLI, *args, "--json"], capture_output=True, text=True, timeout=60)
                if r.returncode: return None, scrub((r.stderr or r.stdout).strip())[:200] or f"exit {r.returncode}"
                i = r.stdout.find("{")
                if i < 0: return None, "non-JSON output"
                d = json.loads(r.stdout[i:])
            except (OSError, subprocess.SubprocessError, ValueError) as e:
                return None, scrub(str(e))[:200]
        else:
            d = cli_json(args)
        mons += d.get("monitors", []); cur = d.get("next_cursor")
        if not cur: break
    return (mons, None) if soft else mons

def find_orphans():
    stories, corrupt = {}, []
    for s_ in trackers():
        try: c = load(p(s_, "tracker.json"), None)
        except Corrupt as e: corrupt.append({"tracker": s_, "error": str(e), "fix": "fix or restore tracker.json (log.md has its history); until then its gates skip and winddown refuses"}); continue
        if c is not None: stories[s_] = c
    any_monitors = any(monitor_enabled(c) or (c.get("monitor") or {}).get("id") for c in stories.values())
    if not stories and not corrupt:
        mons, monitors_checked, monitors_skip = [], False, "no stories in TRACKERS_DIR; refusing to treat remote monitors as orphans"
    elif not any_monitors:
        mons, monitors_checked, monitors_skip = [], False, "no stories use a Parallel monitor"
    else:
        got, err = list_monitors(soft=True)
        if got is None:
            mons, monitors_checked, monitors_skip = [], False, f"parallel-cli monitor list failed ({err}): monitor findings skipped; local findings below are still checked"
        else:
            mons, monitors_checked, monitors_skip = got, True, None
    active_ids = {m["monitor_id"] for m in mons}
    owner_of = {}   # monitor id -> story; a live story wins over a retired one that used the same monitor
    for s_, c in stories.items():
        mid = (c.get("monitor") or {}).get("id")
        if mid and (mid not in owner_of or stories[owner_of[mid]].get("status") == "deleted"): owner_of[mid] = s_
    hg = host_gate()[0]; my_iid = setup_install_id()
    untracked, retired_running, foreign = [], [], []
    for m in mons:
        mid = m["monitor_id"]; meta = m.get("metadata") or {}; tag = meta.get("tracker"); m_iid = meta.get("install_id"); s_ = owner_of.get(mid)
        if m_iid and m_iid != my_iid:
            foreign.append({"monitor_id": mid, "tracker": tag or s_, "install_id": m_iid,
                            "reason": f"tagged with another kit install_id ({m_iid}); ignored and not cancelable from this install ({my_iid or 'unset'})"})
            continue
        if s_ and stories[s_].get("status") == "deleted":
            retired_running.append({"monitor_id": mid, "tracker": s_, "reason": "story is retired but its monitor still runs",
                                    "fix": f"tracker.py winddown --slug {s_} --yes"}); continue
        if s_ or not tag or tag == "probe": continue
        reason = ("no story folder for this tag" if tag not in stories else
                  f"story '{tag}' uses another monitor ({(stories[tag].get('monitor') or {}).get('id')}); this one was replaced but not cancelled")
        untracked.append({"monitor_id": mid, "tracker": tag, "webhook": (m.get("webhook") or {}).get("url"), "reason": reason,
                          "fix": f"after the owner confirms: tracker.py orphans --cancel {mid} --yes (or adopt it through tracker-intake)"})
    dead, incomplete, leftover, unretired, child_bots, no_owner, stuck = [], [], [], [], [], [], []
    for s_, c in stories.items():
        mid = (c.get("monitor") or {}).get("id"); o = c.get("owner") or {}; status = c.get("status")
        for r in routines_of(c):   # left to delete itself, but its next run is overdue: paused, already gone, or never rung
            h = age_h(r.get("at"))
            if r["state"] == "pending-delete" and h is not None and h > PENDING_MAX_H.get(r["kind"], 26):
                stuck.append({"tracker": s_, "routine": routine_label(r), "waited_h": round(h, 1),
                              "fix": (f"it never ran its self-delete (paused, already deleted, or a push routine with no route left). "
                                      + (f"Owner: {owner_bot_step(s_, c)} If you know it's gone: tracker.py routine {s_} {r['kind']} --gone"
                                         if host(c) == "child" else f"{parent_agent_name()}, on an owner turn: delete it, then tracker.py routine --host parent {r['kind']} --gone"))})
        if status != "deleted":
            if mid and monitors_checked and mid not in active_ids:
                dead.append({"tracker": s_, "monitor_id": mid, "fix": f"retire it (tracker.py winddown --slug {s_} --yes) or rebuild the monitor (tracker-manage 'Edit / pause / resume')"})
            if monitor_enabled(c) and not mid:
                incomplete.append({"tracker": s_, "fix": "finish intake (tracker-intake step 4) or tracker.py winddown --slug " + s_ + " --yes"})
            elif not monitor_enabled(c) and profile_of(c) == "watch" and not any(isinstance(x, dict) and x.get("enabled", True) for x in (ext_of(c).get("sources") or [])):
                incomplete.append({"tracker": s_, "fix": f"add at least one source (`tracker.py ext {s_} add sources ...`) or retire it (`tracker.py winddown --slug {s_} --yes`)"})
            if host(c) == "child":
                if o.get("agent_id"): child_bots.append({"tracker": s_, "agent_id": o["agent_id"], "agent": o.get("agent_name"), "profile": profile_of(c),
                                                         "check": "if this bot no longer exists, tracker.py winddown --slug " + s_ + " --yes, then tracker.py retired " + s_ + " --bot-deleted"})
                else: no_owner.append({"tracker": s_, "fix": "host is child but no bot recorded: set owner after CreateAgent, or host='\"parent\"'"})
            continue
        if host(c) == "child" and not o.get("retired_at") and not o.get("bot_deleted_at"):
            verb = "unenrolled" if retirement_mode(c) == "unenroll" else "retired"
            unretired.append({"tracker": s_, "agent": o.get("agent_name"), "fix": f"SendToAgent '{bot_name(c)}' ({o.get('agent_id')}): \"the owner {verb} {s_}; run tracker-child 'Retire or unenroll'\""})
        rs = routines_of(c)
        # a retired hosted story's shared routines are not left over while they still serve another hosted story
        if rs and (host(c) == "child" or hg == 5):
            steps_ = cleanup_steps(s_, c)
            leftover.append({"tracker": s_, "host": host(c), "agent": o.get("agent_name"), "routines": [routine_label(r) for r in rs],
                             "fix": steps_[-1]["do"] if steps_ else ""})
    source_errors, shadow_overdue, old_left, overdue_stories = [], [], [], []
    t_now = now()
    for s_, c in stories.items():
        if c.get("status") == "deleted": continue
        if (c.get("adopted") or {}).get("cutover_at"):
            for x in old_routines_left(s_, c):
                old_left.append({"tracker": s_, "agent": bot_name(c), "routine": x["name"], "state": x["state"],
                                 "fix": owner_old_action(c, [x["name"]]) if x["state"] == "paused" else
                                        f"{bot_name(c)}: check its routine list, then tracker.py routine {s_} old --id {x['name']} --gone (deleted) or --paused"})
        try: s_st = st(s_); ss_all = (s_st.get("sources") or {})
        except Corrupt: s_st = {}; ss_all = {}
        active_srcs = {x.get("name") for x in (ext_of(c).get("sources") or []) if isinstance(x, dict) and x.get("enabled", True)}
        for n, v in ss_all.items():
            if n in active_srcs and v.get("errors", 0) >= 3:
                source_errors.append({"tracker": s_, "source": n, "errors": v["errors"], "last_error": v.get("last_error"),
                                      "fix": f"tracker.py source list {s_}; fix it with tracker.py ext {s_} add sources '<fixed json>', or rm it: tracker.py ext {s_} rm sources {n}"})
        ad = c.get("adopted") or {}
        if shadow_on(c) and ad.get("shadow_until") and (t_now.date() - dt.date.fromisoformat(ad["shadow_until"])).days > 7:
            shadow_overdue.append({"tracker": s_, "shadow_until": ad["shadow_until"], "old_worker": ad.get("old_worker"), "old_routines": ad.get("old_routines"),
                                   "fix": f"the parallel run ended over a week ago and both setups still run: ask the owner, then tracker.py cutover {s_} --yes and retire the old routines and Worker"})
        h_ = story_health(s_, c, s_st, t_now)
        if h_.get("overdue"):
            overdue_stories.append({"tracker": s_, "agent": bot_name(c) if host(c) == "child" else parent_agent_name(), **h_,
                                    "fix": f"check {bot_name(c) if host(c) == 'child' else parent_agent_name()}'s routines and `tracker.py status {s_}`"})
    routes, r_scheds = relay_routes_and_scheds()
    live_mids = set()
    for s_, c in stories.items():
        if c.get("status") == "deleted": continue
        mid = (c.get("monitor") or {}).get("id")
        if mid: live_mids.add(mid)
        elif not monitor_enabled(c): live_mids.add(f"story_{s_}")
    stray = [{"monitor_id": mid, "tracker": r.get("tracker"), "agent": r.get("agent"), "fix": f"python3 {RELAY_PY} route rm {mid}"}
             for mid, r in (routes or {}).items() if mid not in live_mids]
    stray_scheds = [{"monitor_id": sid, "fix": f"python3 {RELAY_PY} route rm {sid}"}
                    for sid in (r_scheds or []) if sid not in live_mids and sid not in (routes or {})]
    res = {"untracked_monitors": untracked, "retired_but_running": retired_running, "foreign_monitors": foreign, "trackers_without_active_monitor": dead,
           "incomplete_stories": incomplete, "leftover_routines": leftover, "stuck_pending_delete": stuck, "unretired_story_bots": unretired,
           "child_without_owner": no_owner, "stray_routes": stray, **({"stray_schedules": stray_scheds} if stray_scheds else {}),
           "corrupt_stories": corrupt, "gate_errors": gate_errors(),
           "monitors_checked": monitors_checked, **({"monitors_skipped_reason": monitors_skip} if monitors_skip else {}),
           "routes_checked": routes is not None,
           "checks_complete": (monitors_checked or (not corrupt and not any_monitors)) and (routes is not None or not relay_on()),
           "child_bots": child_bots, "source_errors": source_errors, "shadow_overdue": shadow_overdue,
           "old_routines_left": old_left, "overdue_stories": overdue_stories}
    res["clean"] = not any(res.get(k) for k in ("untracked_monitors", "retired_but_running", "trackers_without_active_monitor", "incomplete_stories",
                                                 "leftover_routines", "stuck_pending_delete", "unretired_story_bots", "child_without_owner",
                                                 "stray_routes", "stray_schedules", "corrupt_stories", "gate_errors"))
    res["attention"] = bool(source_errors or shadow_overdue or old_left or overdue_stories)   # not orphans, but they need a person
    return res

def cmd_orphans(a):
    if a.cancel and not trackers():
        die(f"refusing orphans --cancel: TRACKERS_DIR ({ROOT}) has 0 stories (wrong directory or empty workspace?)")
    res = find_orphans()
    if not a.cancel: out(res); return
    if not res["monitors_checked"]:
        die(f"refusing orphans --cancel: monitors were not checked ({res.get('monitors_skipped_reason') or 'unknown error'})", 4)
    if not a.yes: die("orphans --cancel cancels monitors (permanent); re-run with --yes after the owner confirms")
    allowed = {m["monitor_id"]: m.get("tracker") for m in res["untracked_monitors"] + res["retired_but_running"]}
    done_, refused = [], []
    for mid in dict.fromkeys(a.cancel):
        if mid not in allowed: refused.append({"monitor_id": mid, "why": "not reported by orphans (untagged, foreign install_id, owned by a live story, or already cancelled)"}); continue
        try:
            r = subprocess.run([CLI, "monitor", "cancel", mid, "--json"], capture_output=True, text=True, timeout=60)
            err_ = None if not r.returncode else scrub((r.stderr or r.stdout).strip())[-200:]
        except (OSError, subprocess.SubprocessError) as ex:
            err_ = scrub(str(ex))[:200]
        st_ = monitor_status(mid)
        done_.append({"monitor_id": mid, "tracker": allowed[mid], "status": st_, "error": err_})
        t_ = allowed[mid]
        if slug_ok(t_) and os.path.exists(p(t_, "tracker.json")): log_line(t_, f"orphan monitor {mid} cancelled")
    after = find_orphans()
    ok = all(d["status"] in GONE for d in done_) and not refused
    out({"cancelled": done_, "refused": refused, "verified": ok, "after": after})
    if not ok: sys.exit(1)

# ------------------------------------------------------------------------------------------------------------------
# v0.4.0: modes (event | scheduled | both), active hours, per-story extensions, extra sources, adopt + shadow runs
# ------------------------------------------------------------------------------------------------------------------
MODES = ("event", "scheduled", "both")
OUTCOMES = ("alert", "noise", "dup", "baseline", "error", "digest", "hold")
DAY_KEYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
HARD_FLOOR = ["every fact needs a source you opened this run or primary 'per @handle' X attribution (no extension can turn link checks off)",
              "never place trades, move money, or give trading instructions",
              "X is read-only: no posts, replies, likes, reposts, follows or DMs"]
HARD_FLOOR_RL = ["every report must cite source links",
                 "never place trades, move money, or give trading instructions",
                 "X is read-only: no posts, replies, likes, reposts, follows or DMs"]

def hard_floor_for(c):
    rep = (ext_of(c).get("report") or {}) if isinstance(c, dict) else {}
    eff = rep.get("kind") if rep.get("kind") in REPORT_KINDS else ("reading-list" if profile_of(c) == "reading-list" else "custom" if profile_of(c) == "custom" else None)
    if eff in ("reading-list", "custom") and not rep.get("require_opened", False):
        return HARD_FLOOR_RL
    return HARD_FLOOR
BOT_TYPES = ("x_search", "bot_fetch")   # sources the story bot runs with its own tools, then records
KIT_TYPES = ("url", "rss", "json", "command")   # sources `tracker.py source run` fetches itself
def kit_runs(src): return src["type"] in KIT_TYPES

def has_digest(c): return c.get("mode") in ("scheduled", "both")
def has_alerts(c): return c.get("mode") in ("event", "both") or not c.get("mode")
def ext_of(c):
    e = c.get("extensions")
    return e if isinstance(e, dict) else {}

def kit_version():
    try:
        with open(os.path.join(KIT_DIR, "VERSION")) as f: return f.read().strip()
    except OSError: return "v?"

# ---- active hours ------------------------------------------------------------------------------------------------
HM_RE = r"^(([01]?[0-9]|2[0-3]):[0-5][0-9]|24:00)$"
FREQ_RE = r"^([1-9][0-9]{0,3}[hdw]|hourly|daily|weekly|every_two_weeks)$"

def mins(v):
    h, m = str(v).split(":"); return int(h) * 60 + int(m)

def zone(name):
    if not name: return now().tzinfo
    from zoneinfo import ZoneInfo
    return ZoneInfo(name)

def parse_days(v):
    """None (every day), a list of mon..sun, or a string: 'mon-fri', 'mon,wed,fri', 'weekdays', 'weekends', 'daily'."""
    if v in (None, "", "daily", "all", "every day"): return None
    if isinstance(v, str):
        v = v.strip().lower()
        if v == "weekdays": return DAY_KEYS[:5]
        if v == "weekends": return DAY_KEYS[5:]
        out = []
        for part in v.split(","):
            part = part.strip()
            if "-" in part:
                a_, b_ = (parse_weekday(x) for x in part.split("-", 1))
                i = a_
                while True:
                    out.append(DAY_KEYS[i])
                    if i == b_: break
                    i = (i + 1) % 7
            elif part: out.append(DAY_KEYS[parse_weekday(part)])
        return sorted(set(out), key=DAY_KEYS.index)
    if isinstance(v, list): return sorted({DAY_KEYS[parse_weekday(x)] for x in v}, key=DAY_KEYS.index)
    raise ValueError("days must be a list or a string like mon-fri")

def ah_of(c):
    ah = c.get("active_hours")
    return ah if isinstance(ah, dict) and ah.get("start") and ah.get("end") else None

def in_window(ah, t):
    lt = t.astimezone(zone(ah.get("tz"))); s, e = mins(ah["start"]), mins(ah["end"])
    m = lt.hour * 60 + lt.minute; wd = lt.weekday()
    days = {DAY_KEYS.index(d) for d in (parse_days(ah.get("days")) or DAY_KEYS)}
    if s == e or (s == 0 and e == 1440): return wd in days
    if s < e: return s <= m < e and wd in days
    return (m >= s and wd in days) or (m < e and (wd - 1) % 7 in days)   # overnight window: days name the start day

def next_flip(ah, t):
    """When the window next opens (if closed now) or closes (if open now), in the window's zone. None if never."""
    tz = zone(ah.get("tz")); lt = t.astimezone(tz); cur = in_window(ah, t); cands = []
    for d in range(0, 9):
        day = lt.date() + dt.timedelta(days=d)
        for v in (ah["start"], ah["end"]):
            mm = mins(v); dd = day + dt.timedelta(days=mm // 1440); mm %= 1440
            cands.append(dt.datetime.combine(dd, dt.time(mm // 60, mm % 60), tzinfo=tz))
    for ct in sorted(cands):
        if ct > lt and in_window(ah, ct) != cur: return ct
    return None

def prev_flip(ah, t):
    """Most recent window open (if in_window) or close (if quiet) at or before t. None if never."""
    tz = zone(ah.get("tz")); lt = t.astimezone(tz); cur = in_window(ah, t); cands = []
    for d in range(-8, 1):
        day = lt.date() + dt.timedelta(days=d)
        for v in (ah["start"], ah["end"]):
            mm = mins(v); dd = day + dt.timedelta(days=mm // 1440); mm %= 1440
            cands.append(dt.datetime.combine(dd, dt.time(mm // 60, mm % 60), tzinfo=tz))
    for ct in sorted(cands, reverse=True):
        if ct <= lt and in_window(ah, ct) == cur and in_window(ah, ct - dt.timedelta(minutes=1)) != cur:
            return ct
    return None

def hours_text(ah):
    if not ah: return "no active hours (runs and alerts around the clock)"
    days = parse_days(ah.get("days")); tz = ah.get("tz") or str(now().tzinfo)
    t = f"{ah['start']}-{ah['end']} {tz}" + (f", {','.join(days)}" if days else "")
    t += "; quiet hours: " + ("alerts held until the window opens" if ah.get("quiet_alerts", "hold") == "hold" else "alerts still sent")
    if ah.get("night_frequency"): t += f"; monitor runs every {ah['night_frequency']} outside the window"
    return t

def window_info(c, t=None):
    ah = ah_of(c)
    if not ah: return {"set": False, "in_window": True, "quiet": False, "hold": False}
    t = t or now(); inw = in_window(ah, t); nf = next_flip(ah, t)
    hold = ah.get("quiet_alerts", "hold") == "hold"
    return {"set": True, "in_window": inw, "quiet": not inw, "hold": (not inw) and hold, "quiet_alerts": "hold" if hold else "send",
            ("closes_at" if inw else "opens_at"): nf.isoformat(timespec="minutes") if nf else None, "text": hours_text(ah)}

def hours_errors(ah, path="active_hours"):
    errs = []
    if not isinstance(ah, dict): return [f"{path}: must be an object like {{\"start\": \"07:00\", \"end\": \"23:00\"}}"]
    for k in ah:
        if k not in ("start", "end", "tz", "days", "quiet_alerts", "night_frequency"): errs.append(f"{path}.{k}: unknown key (allowed: start, end, tz, days, quiet_alerts, night_frequency)")
    for k in ("start", "end"):
        if not re.match(HM_RE, str(ah.get(k) or "")): errs.append(f"{path}.{k}: must be HH:MM (24h), got {ah.get(k)!r}")
    if ah.get("tz"):
        try: zone(ah["tz"])
        except Exception: errs.append(f"{path}.tz: unknown time zone {ah['tz']!r} (e.g. America/New_York)")
    try: parse_days(ah.get("days"))
    except (ValueError, argparse.ArgumentTypeError) as e: errs.append(f"{path}.days: {e}")
    if ah.get("quiet_alerts") not in (None, "hold", "send"): errs.append(f"{path}.quiet_alerts: hold or send, got {ah.get('quiet_alerts')!r}")
    nf = ah.get("night_frequency")
    if nf is not None and not re.match(FREQ_RE, str(nf)): errs.append(f"{path}.night_frequency: a Parallel frequency like 6h, 12h or 1d, got {nf!r}")
    return errs

def trigger_hours(tr):
    hs = set()
    for part in str(tr.get("hours") or "").split(","):
        part = part.strip()
        if not part: continue
        a_, _, b_ = part.partition("-"); a_, b_ = int(a_), int(b_ or a_)
        if not (0 <= a_ <= b_ <= 23): raise ValueError(f"bad trigger hours {tr.get('hours')!r}")
        hs.update(range(a_, b_ + 1))
    if not hs: raise ValueError("trigger hours are empty")
    return sorted(hs)

def trigger_gap_h(tr):
    """Longest gap between triggered runs across a week (hours), e.g. '8' daily = 24, '8-20' = 12, weekdays '8' = 72."""
    days = parse_days(tr.get("days")) or DAY_KEYS; hs = trigger_hours(tr)
    slots = sorted(DAY_KEYS.index(d) * 24 + h for d in days for h in hs)
    return max((slots[(i + 1) % len(slots)] - x) % 168 or 168 for i, x in enumerate(slots))

def stale_freq_h(c):
    """Hours between monitor runs for stale checks: the slower of the day and night cadence, or (v0.5) the longest gap
    between Tail Slap's triggered runs when the monitor is triggered (its own frequency is then only a slow backstop)."""
    m = c.get("monitor") or {}; ah = ah_of(c) or {}
    if m.get("trigger"): return min(trigger_gap_h(m["trigger"]), freq_hours(m.get("frequency")))
    return max(freq_hours(m.get("frequency")), freq_hours(ah.get("night_frequency")) if ah.get("night_frequency") else 0)

def hours_apply(slug, c, dry=False, timeout=60):
    """Night cadence: set the monitor's frequency to night_frequency outside the window and back inside it.
    Parallel has no per-hour pause, so this is the only way to bill less at night. Best effort, never raises."""
    ah = ah_of(c); m = c.get("monitor") or {}
    if not ah or not ah.get("night_frequency"): return {"changed": False, "why": "no active_hours.night_frequency set"}
    if not m.get("id") or not m.get("frequency"): return {"changed": False, "why": "no monitor id or day frequency recorded"}
    if c.get("status") != "active": return {"changed": False, "why": f"story is {c.get('status')}"}
    inw = in_window(ah, now()); want = m["frequency"] if inw else ah["night_frequency"]; phase = "day" if inw else "night"
    cur = (st(slug).get("hours_applied") or {}).get("frequency")
    if cur == want: return {"changed": False, "frequency": want, "phase": phase}
    if dry: return {"changed": True, "dry_run": True, "frequency": want, "phase": phase, "was": cur}
    try:
        r = subprocess.run([CLI, "monitor", "update", m["id"], "--frequency", want, "--json"], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as e: return {"changed": False, "error": scrub(str(e))[:200]}
    if r.returncode: return {"changed": False, "error": scrub((r.stderr or r.stdout).strip())[-200:]}
    with state_lock(slug):
        s = st(slug); s["hours_applied"] = {"frequency": want, "phase": phase, "at": now().isoformat(timespec="minutes")}
        save(p(slug, "state.json"), s)
    log_line(slug, f"active hours: monitor frequency -> {want} ({phase})")
    return {"changed": True, "frequency": want, "phase": phase, "was": cur}

def cmd_hours(a):
    c = cfg(a.slug)
    if a.action == "show":
        wi = window_info(c); out({"slug": a.slug, "active_hours": ah_of(c), **wi, "stale_after_h": round(2.5 * stale_freq_h(c) + 1, 1) if monitor_enabled(c) else None,
                                 "applied": st(a.slug).get("hours_applied"), "monitor_billing": monitor_billing_note(c)}); return
    if a.action == "apply":
        res = hours_apply(a.slug, c, dry=a.dry_run); out({"slug": a.slug, **res}); sys.exit(1 if res.get("error") else 0)
    if a.action == "off":
        mutate(a.slug, lambda c_: c_.pop("active_hours", None)); log_line(a.slug, "active hours off")
        warn = []
        if monitor_enabled(c) and (st(a.slug).get("hours_applied") or {}).get("phase") == "night":
            warn.append(f"the monitor may still run at the night cadence: parallel-cli monitor update {(c.get('monitor') or {}).get('id')} --frequency {(c.get('monitor') or {}).get('frequency')} --json")
        out({"ok": True, "active_hours": None, **({"warnings": warn} if warn else {})}); return
    ah = dict(ah_of(c) or {})
    if a.window:
        if not re.match(r"^\d{1,2}:\d{2}-\d{1,2}:\d{2}$", a.window): die("window must look like 07:00-23:00")
        ah["start"], ah["end"] = a.window.split("-")
    for k, v in (("tz", a.tz), ("quiet_alerts", a.quiet)):
        if v: ah[k] = v
    if a.days is not None: ah["days"] = None if a.days in ("", "daily", "all") else a.days
    if a.night_frequency is not None:
        nf = None if a.night_frequency in ("", "none", "off") else a.night_frequency
        if nf and not monitor_enabled(c):
            die("--night-frequency only applies to Parallel monitors; this story is monitor-free ($0 monitor billing)")
        ah["night_frequency"] = nf
    ah.setdefault("tz", owner_zone_name()); ah.setdefault("quiet_alerts", "hold")
    try:
        if ah.get("days") is not None: ah["days"] = parse_days(ah["days"])
    except (ValueError, argparse.ArgumentTypeError) as e: die(f"active_hours.days: {e}")
    errs = hours_errors(ah)
    if errs: die("; ".join(errs))
    ah = {k: v for k, v in ah.items() if v is not None}
    mutate(a.slug, lambda c_: c_.__setitem__("active_hours", ah)); c = cfg(a.slug)
    log_line(a.slug, f"active hours: {hours_text(ah)}")
    warn = []
    sc = c.get("schedule") or {}
    if has_digest(c):
        dm = sc.get("minute", 0) or 0; dh = sc.get("hour", 8)
        days_ = parse_days(ah.get("days"))
        tz_ = zone(ah.get("tz"))
        if days_:
            target_wd = DAY_KEYS.index(days_[0])
            probe = dt.datetime.combine(dt.date(2026, 1, 5) + dt.timedelta(days=target_wd), dt.time(dh, dm), tzinfo=tz_)
        else:
            probe = now().astimezone(tz_).replace(hour=dh, minute=dm, second=0, microsecond=0)
        if not in_window(ah, probe):
            if ah.get("quiet_alerts") == "hold":
                tail = ": with quiet_alerts hold, `tracker.py brief` schedules the digest at window opening" if not has_alerts(c) else ": with quiet_alerts hold, the digest is due when the window opens"
            else:
                tail = ""
            warn.append(f"the digest time {dh}:{dm:02d} is outside the window" + tail)
    if ah.get("night_frequency") and c.get("push"): warn.append("re-run `tracker.py hook <slug>` so Tail Slap's stale timer uses the night cadence")
    if ah.get("quiet_alerts") == "hold" and has_alerts(c): warn.append("hold needs a sweep routine that fires at the window's start: update the sweep cron to `tracker.py brief <slug>` schedule.sweep_cron")
    out({"ok": True, "active_hours": ah, **window_info(c), "monitor_billing": monitor_billing_note(c), **({"warnings": warn} if warn else {})})

def local_zone_name():
    tz = os.environ.get("TZ")
    if tz and "/" in tz: return tz
    try:
        link = os.path.realpath("/etc/localtime")
        if "zoneinfo/" in link: return link.split("zoneinfo/", 1)[1]
    except OSError: pass
    return "UTC"

def configured_zone_name(c=None):
    for z in ((ah_of(c) or {}).get("tz") if c else None, os.environ.get("TRACKER_TZ"), setup_data().get("timezone")):
        if z:
            try: zone(z); return z
            except Exception: pass
    return None

def owner_zone_name(c=None):
    return configured_zone_name(c) or local_zone_name()

def monitor_billing_note(c):
    if not monitor_enabled(c): return "no Parallel monitor ($0 monitor billing; active hours only hold alerts)"
    ah = ah_of(c); m = c.get("monitor") or {}; f = m.get("frequency")
    if not ah: return f"monitor runs every {f or '?'} around the clock"
    day_h = freq_hours(f)
    if not ah.get("night_frequency"):
        return (f"Parallel can't pause a monitor by the hour: it still runs every {f or '?'} around the clock and bills every run. "
                "Active hours only hold alerts and skip stale notices at night. Set night_frequency (e.g. 12h) to run less outside the window.")
    s_, e_ = mins(ah["start"]), mins(ah["end"]); open_h = ((e_ - s_) % 1440 or 1440) / 60
    days = len(parse_days(ah.get("days")) or DAY_KEYS)
    runs = days * (open_h / day_h + (24 - open_h) / freq_hours(ah["night_frequency"])) / 7
    return (f"about {runs:.1f} monitor runs a day on average (every {f} in the window, every {ah['night_frequency']} outside it) "
            f"instead of {24 / day_h:.1f}; the switch happens on the first sweep after the window opens or closes")

# ---- extensions: schema, validation, rendering -----------------------------------------------------------------------
NAME_RE = r"^[a-z0-9][a-z0-9_-]{0,47}$"
EVERY_RE = r"^[1-9][0-9]{0,3}[mhdw]$"
BLOCKED_HEADER_EXACT = {
    "authorization", "proxy-authorization", "cookie", "set-cookie",
    "x-api-key", "api-key", "x-auth-token", "x-access-token",
    "x-automation-key", "private-token", "x-token", "x-secret", "x-api-token", "x-bearer-token",
}
BLOCKED_HEADER_PREFIXES = ("x-auth-", "x-secret-", "x-token-", "x-api-key", "x-api-token", "x-bearer-")
def is_blocked_header(name):
    k = str(name or "").strip().lower()
    return k in BLOCKED_HEADER_EXACT or any(k.startswith(pre) for pre in BLOCKED_HEADER_PREFIXES)

SOURCE_TYPES = {
    "rss": {"req": [], "opt": ["url", "urls", "match", "exclude", "source_match", "headers", "dedup_by", "max_bytes"],
            "doc": "RSS, Atom, or RDF feed(s): `url` or `urls` (up to 20); case-insensitive Python regexes `match`, `exclude`, `source_match`; optional non-secret `headers` (e.g. a declared User-Agent); optional `dedup_by` (`id_or_title` default, or `id` for structured feeds with repeated titles); optional `max_bytes` (default 15 MB, max 25 MB); pushable via Tail Slap"},
    "json": {"req": ["url"], "opt": ["items_path", "id_field", "title_field", "url_field", "date_field", "content_field", "match", "exclude", "value_path", "ref_path", "threshold_pct", "label", "link_url", "headers", "max_bytes"],
             "doc": "HTTP JSON API endpoint: list mode (`items_path` + field names + optional `match`/`exclude`) OR numeric threshold mode (`value_path` + `threshold_pct` + optional `ref_path`/`label`/`link_url`); optional non-secret `headers`; pushable via Tail Slap"},
    "url": {"req": ["url"], "opt": ["pattern"],
            "doc": "fetch a webpage, diff its text (or pull items with a regex `pattern`); pushable via Tail Slap"},
    "command": {"req": ["command"], "opt": ["timeout", "env_allow"],
                "doc": "bot-owned script/command whose JSON stdout is a list of items {id, title, url, date, content}; runs with scrubbed env ({kit}, {story}, {scripts})"},
    "x_search": {"req": ["query"], "opt": ["min_likes", "max_results", "keep"],
                 "doc": "built-in read-only X search, filtered with xfilter (owner timezone), recorded via `source record`"},
    "bot_fetch": {"req": [], "opt": ["plugin", "how", "format"],
                  "doc": "bot-run read-only connector, personal signal, scheduled web search (built-in or on-demand Parallel), recorded via `source record` (--empty / --error supported)"},
}
SOURCE_COMMON = ["name", "type", "every", "active_hours", "enabled", "first_run", "note", "push"]
PUSH_TYPES = ("rss", "json", "url")   # generic HTTP primitives Tail Slap can poll between sweeps
HOURS_LIST_RE = r"^([01]?[0-9]|2[0-3])(-([01]?[0-9]|2[0-3]))?(,([01]?[0-9]|2[0-3])(-([01]?[0-9]|2[0-3]))?)*$"
EXT_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema", "title": "tracker.json extensions", "type": "object", "additionalProperties": False,
    "properties": {
        "notes": {"type": "string", "maxLength": 2000},
        "skills": {"type": "array", "maxItems": 20, "items": {"type": "string", "pattern": r"^[a-z0-9][a-z0-9:_-]{0,63}$"}},
        "plugins": {"type": "array", "maxItems": 20, "items": {"anyOf": [{"type": "string", "minLength": 1, "maxLength": 80},
                    {"type": "object", "additionalProperties": False, "required": ["name"],
                     "properties": {"name": {"type": "string", "minLength": 1, "maxLength": 80}, "id": {"type": ["string", "integer"]}, "why": {"type": "string", "maxLength": 200}}}]}},
        "sources": {"type": "array", "maxItems": 20, "items": {"type": "object", "required": ["name", "type"], "properties": {
            "name": {"type": "string", "pattern": NAME_RE}, "type": {"enum": list(SOURCE_TYPES)},
            "every": {"type": "string", "pattern": EVERY_RE}, "active_hours": {"anyOf": [{"enum": ["story", "always"]}, {"type": "object"}]},
            "enabled": {"type": "boolean"}, "first_run": {"enum": ["baseline", "emit"]}, "note": {"type": "string", "maxLength": 400},
            "url": {"type": "string", "pattern": r"^(https?|file)://"}, "pattern": {"type": "string", "maxLength": 300}, "match": {"type": "string", "maxLength": 2000},
            "urls": {"type": "array", "minItems": 1, "maxItems": 20, "items": {"type": "string", "pattern": r"^(https?|file)://"}},
            "exclude": {"type": "string", "maxLength": 2000}, "source_match": {"type": "string", "maxLength": 2000},
            "max_bytes": {"type": "integer", "minimum": 100000, "maximum": 25000000},
            "items_path": {"type": "string", "maxLength": 200}, "id_field": {"type": "string", "maxLength": 120},
            "title_field": {"type": "string", "maxLength": 120}, "url_field": {"type": "string", "maxLength": 120},
            "date_field": {"type": "string", "maxLength": 120}, "content_field": {"type": "string", "maxLength": 120},
            "value_path": {"type": "string", "maxLength": 200}, "ref_path": {"type": "string", "maxLength": 200},
            "threshold_pct": {"type": "number", "exclusiveMinimum": 0, "maximum": 1000},
            "label": {"type": "string", "minLength": 1, "maxLength": 80}, "link_url": {"type": "string", "pattern": r"^https?://"},
            "headers": {"type": "object"},
            "dedup_by": {"type": "string", "enum": ["id", "id_or_title"]},
            "push": {"type": "object", "additionalProperties": False, "properties": {
                "every_min": {"type": "integer", "minimum": 10, "maximum": 1440}, "min_gap_min": {"type": "integer", "minimum": 0, "maximum": 1440},
                "hours": {"type": "string", "pattern": HOURS_LIST_RE}, "days": {"type": "string", "maxLength": 40},
                "urgent": {"type": "string", "maxLength": 2000}}},
            "command": {"type": "string", "maxLength": 1000}, "timeout": {"type": "integer", "minimum": 1, "maximum": 300},
            "env_allow": {"type": "array", "maxItems": 16, "items": {"type": "string", "pattern": r"^[A-Za-z_][A-Za-z0-9_]{0,63}$"}},
            "plugin": {"type": "string", "minLength": 1, "maxLength": 80}, "how": {"type": "string", "maxLength": 400}, "format": {"type": "string", "maxLength": 80},
            "query": {"type": "string", "maxLength": 512}, "min_likes": {"type": "integer", "minimum": 0}, "max_results": {"type": "integer", "minimum": 10, "maximum": 100},
            "keep": {"type": "array", "items": {"type": "string", "pattern": r"^@?[A-Za-z0-9_]{1,15}$"}}}}},
        "report": {"type": "object", "additionalProperties": False, "properties": {
            "kind": {"enum": ["alert", "digest", "reading-list", "custom"]},
            "max_words": {"type": "integer", "minimum": 40, "maximum": 2000}, "digest_max_words": {"type": "integer", "minimum": 60, "maximum": 2000},
            "max_items": {"type": "integer", "minimum": 1, "maximum": 100}, "min_items": {"type": "integer", "minimum": 0, "maximum": 50},
            "no_framing": {"type": "boolean"}, "require_opened": {"type": "boolean"},
            "require_why": {"type": "boolean"}, "require_note": {"type": "boolean"}, "style": {"type": "string", "maxLength": 400},
            "sections": {"type": "array", "maxItems": 12, "items": {"anyOf": [{"type": "string", "minLength": 2, "maxLength": 40},
                         {"type": "object", "additionalProperties": False, "required": ["name"], "properties": {
                             "name": {"type": "string", "minLength": 2, "maxLength": 40}, "required": {"type": "boolean"},
                             "facts": {"type": "boolean"}, "in": {"enum": ["alert", "digest", "both", "custom"]}, "note": {"type": "string", "maxLength": 200}}}]}},
            "signal": {"type": ["object", "null"], "additionalProperties": False, "required": ["kind", "labels"], "properties": {
                "kind": {"type": "string", "pattern": r"^[a-z][a-z -]{1,23}$"}, "labels": {"type": "array", "minItems": 2, "maxItems": 8, "items": {"type": "string", "pattern": r"^[a-z][a-z -]{0,23}$"}},
                "require_sources": {"type": "boolean"}, "required": {"type": "boolean"}, "confidence": {"type": "boolean"},
                "disclaimer": {"type": "string", "minLength": 3, "maxLength": 120}, "companion_section": {"type": "string", "minLength": 2, "maxLength": 60}, "rules": {"type": "string", "maxLength": 1500}}},
            "lint": {"type": "object", "additionalProperties": False, "properties": {
                "packs": {"type": "array", "maxItems": 10, "items": {"enum": ["trading", "slop"]}},
                "ban": {"type": "array", "maxItems": 50, "items": {"type": "string", "minLength": 2, "maxLength": 40}},
                "allow": {"type": "array", "maxItems": 50, "items": {"type": "string", "minLength": 2, "maxLength": 40}}}}}},
        "calls": {"type": "array", "maxItems": 20, "items": {"type": "object", "additionalProperties": False, "required": ["name", "do"], "properties": {
            "name": {"type": "string", "pattern": NAME_RE}, "when": {"enum": ["sweep", "push", "digest", "every"]},
            "do": {"type": "string", "minLength": 3, "maxLength": 600}, "skill": {"type": "string", "pattern": r"^[a-z0-9][a-z0-9:_-]{0,63}$"},
            "limits": {"type": "object", "additionalProperties": False, "minProperties": 1, "properties": {
                "per_event": {"type": "integer", "minimum": 1, "maximum": 50}, "per_day": {"type": "integer", "minimum": 1, "maximum": 500}}}}}},
        "caps": {"type": "object", "additionalProperties": False, "minProperties": 1, "properties": {
            "alerts_per_day": {"type": "integer", "minimum": 1, "maximum": 50}, "tl_checks_per_day": {"type": "integer", "minimum": 0, "maximum": 20},
            "x_reads_per_event": {"type": "integer", "minimum": 0, "maximum": 10}, "x_reads_per_day": {"type": "integer", "minimum": 0, "maximum": 200}}},
    }}
FLOOR_KEYS = re.compile(r"^(allow_unsourced|skip_links|no_links|allow_unopened|require_links|links|allow_trading|trade|trading|move_money|x_write|post_to_x|allow_posting|auto_trade)$", re.I)
NEG = re.compile(r"\b(never|don'?t|do not|no|not|without|nor|avoid)\b[^.;:!]{0,30}$", re.I)
FLOOR_TEXT = [
    (r"\b(place|execute|submit|make|send)\s+(an?\s+|the\s+|a\s+market\s+|a\s+limit\s+)?(buy\s+|sell\s+)?(order|trade)s?\b", "trading"),
    (r"(^|[.;:!]\s*|\b(?:then|and|please)\s+)(buy|sell|short|trade)\b(?![\w-])(?!\s+(?:deadline|war|wars|tariff|tariffs|policy|policies|route|routes|rumors?|deal|deals|talks|links?|button|buttons|page|pages|price|prices|listings?|options?)\b)", "trading"),
    (r"\b(send|move|transfer|withdraw|deposit|wire)\s+(money|funds|cash|\$|usd|btc|bitcoin|eth|crypto|the balance)\b", "moving money"),
    (r"\b(move_money|place_order|create_order|submit_order)\b", "moving money or trading"),
    (r"(^|[.;:!]\s*|\b(?:then|and|to|please)\s+)(post|tweet|reply|repost|retweet|quote|follow|unfollow|dm)(?![-\w])[^.;]{0,25}\b(on x|on twitter|to x)\b", "X is read-only"),
    (r"\blike\s+(the\s+|a\s+|their\s+)?(post|tweet)s?\b(?!\s+(?:count|counts|metrics?|threshold|thresholds|stats?|numbers?|ratio)\b)", "X is read-only"),
    (r"\b(create_post|post_tweet|create_tweet|like_post|like_tweet|repost_post|send_dm|follow_user)\b", "X is read-only"),
]

def jtype(v):
    return ("null" if v is None else "boolean" if isinstance(v, bool) else "integer" if isinstance(v, int) else "number" if isinstance(v, float)
            else "string" if isinstance(v, str) else "array" if isinstance(v, list) else "object" if isinstance(v, dict) else type(v).__name__)

def schema_errors(v, sc, path):
    """A small JSON Schema subset: type, enum, pattern, required, properties, additionalProperties, items, anyOf, min/max."""
    errs = []
    if "anyOf" in sc:
        alts = [schema_errors(v, s_, path) for s_ in sc["anyOf"]]
        if all(alts): errs.append(f"{path}: doesn't match any allowed form ({'; '.join(min(alts, key=len))})")
        return errs
    if "enum" in sc and v not in sc["enum"]: return [f"{path}: must be one of {sc['enum']}, got {v!r}"]
    t = sc.get("type"); vt = jtype(v)
    if t:
        ok = vt in (t if isinstance(t, list) else [t]) or (vt == "integer" and "number" in (t if isinstance(t, list) else [t]))
        if not ok: return [f"{path}: must be {t if isinstance(t, str) else ' or '.join(t)}, got {vt}"]
    if isinstance(v, str):
        if "pattern" in sc and not re.search(sc["pattern"], v): errs.append(f"{path}: {v!r} doesn't match {sc['pattern']}")
        if len(v) < sc.get("minLength", 0): errs.append(f"{path}: too short")
        if len(v) > sc.get("maxLength", 10**9): errs.append(f"{path}: longer than {sc['maxLength']} characters")
    if vt in ("integer", "number"):
        if "minimum" in sc and v < sc["minimum"]: errs.append(f"{path}: must be >= {sc['minimum']}")
        if "exclusiveMinimum" in sc and v <= sc["exclusiveMinimum"]: errs.append(f"{path}: must be > {sc['exclusiveMinimum']}")
        if "maximum" in sc and v > sc["maximum"]: errs.append(f"{path}: must be <= {sc['maximum']}")
    if vt == "integer" and "pattern" in sc and not re.search(sc["pattern"], str(v)): errs.append(f"{path}: {v!r} doesn't match {sc['pattern']}")
    if isinstance(v, list):
        if len(v) < sc.get("minItems", 0): errs.append(f"{path}: needs at least {sc['minItems']} items")
        if len(v) > sc.get("maxItems", 10**9): errs.append(f"{path}: at most {sc['maxItems']} items")
        if "items" in sc:
            for i, x in enumerate(v): errs += schema_errors(x, sc["items"], f"{path}[{i}]")
    if isinstance(v, dict):
        for k in sc.get("required", []):
            if k not in v: errs.append(f"{path}.{k}: required")
        props = sc.get("properties", {})
        for k, x in v.items():
            if FLOOR_KEYS.match(str(k)): errs.append(f"{path}.{k}: hard floor: {HARD_FLOOR[0] if 'link' in k or 'unsourced' in k or 'unopened' in k else HARD_FLOOR[1] if 'trad' in k or 'money' in k else HARD_FLOOR[2]}; no extension can change it"); continue
            if k in props: errs += schema_errors(x, props[k], f"{path}.{k}")
            elif sc.get("additionalProperties") is False: errs.append(f"{path}.{k}: unknown key (allowed: {', '.join(props)})")
    return errs

def floor_text_errors(path, text):
    errs = []
    for pat, what in FLOOR_TEXT:
        for m in re.finditer(pat, text or "", re.I):
            lead = m.group(1) if pat.startswith("(^|") else ""   # the clause-start group isn't part of the verb
            if NEG.search(text[:m.start()] + (lead or "")): continue
            errs.append(f"{path}: hard floor ({what}): {m.group(0).strip()!r}. Extensions can't ask for that; say what to read or check instead")
            break
    return errs

def ext_errors(e, c=None):
    if not isinstance(e, dict): return ["extensions: must be a JSON object"]
    errs = schema_errors(e, EXT_SCHEMA, "extensions")
    names = set()
    for i, src in enumerate(e.get("sources") or []):
        if not isinstance(src, dict): continue
        path = f"extensions.sources[{i}]"; t = src.get("type"); spec = SOURCE_TYPES.get(t)
        if src.get("name") in names: errs.append(f"{path}.name: duplicate source name {src.get('name')!r}")
        names.add(src.get("name"))
        if not spec: continue
        for k in spec["req"]:
            if k not in src: errs.append(f"{path}.{k}: required for type {t}")
        for k in src:
            if k not in SOURCE_COMMON + spec["req"] + spec["opt"]: errs.append(f"{path}.{k}: not a {t} field (allowed: {', '.join(spec['req'] + spec['opt'] + SOURCE_COMMON[2:])})")
        if isinstance(src.get("active_hours"), dict): errs += hours_errors(src["active_hours"], f"{path}.active_hours")
        for k in ("note", "query", "command", "how"):
            if isinstance(src.get(k), str): errs += floor_text_errors(f"{path}.{k}", src[k])
        if t == "command" and isinstance(src.get("env_allow"), list):
            for ev in src["env_allow"]:
                if is_blocked_env(ev):
                    errs.append(f"{path}.env_allow: {ev!r} is a fleet secret and cannot be passed to command scripts")
        if t == "url" and isinstance(src.get("pattern"), str) and src["pattern"]:
            try: re.compile(src["pattern"])
            except re.error as x: errs.append(f"{path}.pattern: bad regex ({x})")
        if t == "rss":
            if not src.get("url") and not src.get("urls"): errs.append(f"{path}: rss needs url or urls")
            for k in ("match", "exclude", "source_match"):
                if isinstance(src.get(k), str) and src[k]:
                    try: re.compile(src[k])
                    except re.error as x: errs.append(f"{path}.{k}: bad regex ({x})")
        if t == "json":
            if bool(src.get("value_path")) != ("threshold_pct" in src and src.get("threshold_pct") is not None):
                errs.append(f"{path}: json threshold mode requires both value_path and threshold_pct")
            for k in ("match", "exclude"):
                if isinstance(src.get(k), str) and src[k]:
                    try: re.compile(src[k])
                    except re.error as x: errs.append(f"{path}.{k}: bad regex ({x})")
        if t in ("rss", "json") and isinstance(src.get("headers"), dict):
            if len(src["headers"]) > 10: errs.append(f"{path}.headers: at most 10 headers")
            for hk, hv in src["headers"].items():
                if not isinstance(hk, str) or not isinstance(hv, str) or "\n" in hk or "\r" in hk or "\n" in hv or "\r" in hv:
                    errs.append(f"{path}.headers.{hk}: header names and values must be single-line strings")
                elif is_blocked_header(hk):
                    errs.append(f"{path}.headers.{hk}: auth/secret headers are not allowed in tracker.json (use a read-only connector via bot_fetch or a command script)")
        if "push" in src and t not in PUSH_TYPES: errs.append(f"{path}.push: Tail Slap can push {', '.join(PUSH_TYPES)} sources, not {t}")
        if isinstance(src.get("push"), dict):
            if isinstance(src["push"].get("days"), str) and src["push"]["days"]:
                try: parse_days(src["push"]["days"])
                except (ValueError, argparse.ArgumentTypeError) as x: errs.append(f"{path}.push.days: {x}")
            if "urgent" in src["push"] and src["push"].get("urgent") is not None:
                if t == "url" or (t == "json" and src.get("value_path")):
                    errs.append(f"{path}.push.urgent: urgent regex is only supported on rss and json list sources (not {t}{' threshold' if t == 'json' else ''})")
                elif isinstance(src["push"].get("urgent"), str) and src["push"]["urgent"]:
                    try: re.compile(src["push"]["urgent"])
                    except re.error as x: errs.append(f"{path}.push.urgent: bad regex ({x})")
    cn = set()
    for i, call in enumerate(e.get("calls") or []):
        if isinstance(call, dict):
            if call.get("name") in cn: errs.append(f"extensions.calls[{i}].name: duplicate call name {call.get('name')!r}")
            cn.add(call.get("name")); errs += floor_text_errors(f"extensions.calls[{i}].do", call.get("do") or "")
            if isinstance(call.get("limits"), dict) and not call["limits"]: errs.append(f"extensions.calls[{i}].limits: set per_event and/or per_day")
    if isinstance(e.get("notes"), str): errs += floor_text_errors("extensions.notes", e["notes"])
    rep = e.get("report") or {}
    if isinstance(rep, dict):
        eff_kind = rep.get("kind") or ("reading-list" if profile_of(c) == "reading-list" else "custom" if profile_of(c) == "custom" else "alert")
        if rep.get("require_opened") is False and eff_kind not in ("reading-list", "custom"):
            errs.append("extensions.report.require_opened: only reading-list or custom report kinds may set require_opened=false (Watch alert/digest floor requires opened links)")
        if isinstance(rep.get("style"), str): errs += floor_text_errors("extensions.report.style", rep["style"])
        sig = rep.get("signal")
        if isinstance(sig, dict):
            for k in ("disclaimer", "rules"):
                if isinstance(sig.get(k), str): errs += floor_text_errors(f"extensions.report.signal.{k}", sig[k])
            if isinstance(sig.get("labels"), list) and len(set(sig["labels"])) != len(sig["labels"]): errs.append("extensions.report.signal.labels: duplicate labels")
        for i, w in enumerate(((rep.get("lint") or {}).get("allow") or []) if isinstance(rep.get("lint"), dict) else []):
            if isinstance(w, str) and any(re.search(pat, w, re.I) for pat, _ in HARD_LINT):
                errs.append(f"extensions.report.lint.allow[{i}]: {w!r} is a hard-floor phrase; no extension can allow it")
    return errs

def ext_summary(e):
    rep = e.get("report") or {}; sig = rep.get("signal")
    return {"skills": e.get("skills") or [], "plugins": [x if isinstance(x, str) else x.get("name") for x in e.get("plugins") or []],
            "sources": [f"{s_.get('name')} ({s_.get('type')})" for s_ in e.get("sources") or [] if s_.get("enabled", True)],
            "calls": [x.get("name") for x in e.get("calls") or []],
            "report": ([f"signal: {sig['kind']}"] if sig else []) + ([f"sections: {', '.join(sec_names(rep))}"] if rep.get("sections") else [])
                      + ([f"max {rep['max_words']} words"] if rep.get("max_words") else []),
            "caps": [f"{k} {v}" for k, v in (e.get("caps") or {}).items()]}

def ext_short(c):
    e = ext_of(c)
    if not e: return "base only"
    sm = ext_summary(e); parts = []
    for k in ("skills", "plugins", "sources", "calls"):
        if sm[k]: parts.append(f"{len(sm[k])} {k}")
    if sm["report"]: parts.append("report: " + "; ".join(sm["report"]))
    if sm["caps"]: parts.append("caps: " + ", ".join(sm["caps"]))
    return ", ".join(parts) or "base only"

def sec_names(rep):
    return [(x if isinstance(x, str) else x.get("name") or "").strip().lower() for x in rep.get("sections") or []]

def sec_cfgs(rep):
    out_ = []
    for x in rep.get("sections") or []:
        x = {"name": x} if isinstance(x, str) else dict(x)
        x["name"] = x["name"].strip().lower(); x.setdefault("facts", True); x.setdefault("required", False); x.setdefault("in", "both")
        out_.append(x)
    return out_

def ext_render(c, slug=None):
    """The story bot's instructions for its extensions (brief, adopt brief, `ext show`)."""
    slug = slug or c.get("slug"); e = ext_of(c)
    lines = [f"Extensions: every story has a base and may have extensions. Start every run with `python3 {os.path.join(KIT_DIR, 'tracker.py')} ext {slug} show` and follow it; extensions override the defaults, never the hard floor."]
    if not e: lines.append("- none: base defaults only.")
    if e.get("skills"): lines.append("- load these skills every run: " + ", ".join(e["skills"]))
    for pl in e.get("plugins") or []:
        pl = {"name": pl} if isinstance(pl, str) else pl
        lines.append(f"- plugin needed: {pl['name']}" + (f" (id {pl['id']})" if pl.get("id") else "") + (f": {pl['why']}" if pl.get("why") else "")
                     + ". Check it's connected on the first wake; if not, tell the owner what it adds and keep running without it.")
    for s_ in e.get("sources") or []:
        if not s_.get("enabled", True): continue
        how = ("the kit fetches it: `tracker.py source run " + slug + "`" if kit_runs(s_)
               else f"you run it, then `tracker.py source record {slug} {s_['name']} '<json>'`")
        what = {"url": s_.get("url"),
                "rss": (s_.get("url") or f"{len(s_.get('urls') or [])} feeds") + (f" (dedup_by {s_['dedup_by']})" if s_.get("dedup_by") else ""),
                "json": (f"{s_.get('url')} (metric {s_.get('value_path')}, {s_.get('threshold_pct')}%+ move)" if s_.get("value_path") else f"{s_.get('url')}" + (f" ({s_.get('items_path')})" if s_.get("items_path") else "")),
                "command": s_.get("command"), "x_search": f"X search {s_.get('query')!r} (read-only)",
                "bot_fetch": s_.get("how") or s_.get("note") or (f"via {s_['plugin']} plugin" if s_.get("plugin") else "bot-side signal")}[s_["type"]]
        pu = s_.get("push")
        pushed = (f"; Tail Slap checks it every {pu.get('every_min', 10)} min" + (f" in hours {pu['hours']}" if pu.get("hours") else "")
                  + (f" (urgent: {pu['urgent']})" if pu.get("urgent") else "")
                  + " and rings `source.new` (run `tracker.py source run " + slug + f" --name {s_['name']} --force`, or `--name <comma-joined>` on coalesced `sources[]`)") if isinstance(pu, dict) else ""
        lines.append(f"- source {s_['name']} ({s_['type']}, every {s_.get('every') or ('sweep' if monitor_enabled(c) else 'run')}): {what}; {how}{pushed}" + (f". {s_['note']}" if s_.get("note") else ""))
    for x in e.get("calls") or []:
        lim = x.get("limits") or {}
        lines.append(f"- call {x['name']} on {x.get('when', 'every')} run: {x['do']}" + (f" (skill {x['skill']})" if x.get("skill") else "")
                     + (f"; limits: {' and '.join(f'max {v} per {k[4:]}' for k, v in lim.items())}; before each use run `{os.path.join(KIT_DIR, 'tracker.py')} budget {slug} call:{x['name']} --use 1"
                        + (" --event <event id>" if "per_event" in lim else "") + "` (exit 3: skip the call)" if lim else ""))
    rep = e.get("report") or {}
    if rep.get("max_words") or rep.get("digest_max_words"): lines.append(f"- report length: alerts up to {rep.get('max_words', 140)} words, digests up to {rep.get('digest_max_words', 220)}")
    for sc_ in sec_cfgs(rep): lines.append(f"- report section '{sc_['name']}'" + (" (required" + ("" if sc_["in"] == "both" else f" in {sc_['in']}s") + ")" if sc_["required"] else "") + ("; its bullets need opened links" if sc_["facts"] else "") + (f": {sc_['note']}" if sc_.get("note") else ""))
    sig = rep.get("signal")
    if sig:
        disc_part = f" ({sig['disclaimer']})" if sig.get("disclaimer") else ""
        lines.append(f"- {sig['kind']} signal (the owner opted in): one line starting '{sig['kind'].capitalize()}{disc_part}:' with exactly one of {', '.join(sig['labels'])}"
                     + (" and a confidence" if sig.get("confidence") else "") + (", backed by opened sources in that line or right under it" if sig.get("require_sources", True) else "")
                     + ". It's a sourced label, never a trading instruction." + (f" Rules: {sig['rules']}" if sig.get("rules") else ""))
    lt = rep.get("lint") or {}
    if lt.get("packs"): lines.append("- enabled lint packs: " + ", ".join(lt["packs"]))
    if lt.get("ban"): lines.append("- extra banned words: " + ", ".join(lt["ban"]))
    if lt.get("allow"): lines.append("- words allowed despite the defaults: " + ", ".join(lt["allow"]))
    if rep.get("style"): lines.append(f"- style: {rep['style']}")
    if e.get("notes"): lines.append(f"- notes: {e['notes']}")
    lines.append("Hard floor (no extension removes it): " + "; ".join(hard_floor_for(c)) + ".")
    return "\n".join(lines)

def cmd_ext(a):
    if a.action == "schema": out(EXT_SCHEMA); return
    c = cfg(a.slug); e = ext_of(c)
    if a.action == "show":
        errs = ext_errors(e, c)
        out({"slug": a.slug, "extensions": e, "valid": not errs, "errors": errs, "summary": ext_summary(e), "short": ext_short(c),
             "mode": c.get("mode"), "active_hours": window_info(c), "instructions": ext_render(c, a.slug), "hard_floor": hard_floor_for(c)}); return
    if a.action == "validate":
        cand = read_json_arg(a.file) if a.file else e; errs = ext_errors(cand, c)
        out({"slug": a.slug, "valid": not errs, "errors": errs}); sys.exit(3 if errs else 0)
    if a.action == "set":
        if a.file: new = read_json_arg(a.file)
        else:
            if not a.args: die("ext set needs KEY=JSON pairs (e.g. report.max_words=180) or --file F")
            new = json.loads(json.dumps(e))
            for kv in a.args:
                k, eq, v = kv.partition("=")
                if not eq: die(f"expected KEY=JSON, got {kv!r}")
                try: val = json.loads(v)
                except json.JSONDecodeError: val = v
                if val is None: delpath(new, k)
                else: setpath(new, k, val)
    elif a.action in ("add", "rm"):
        if len(a.args) != 2: die(f"usage: tracker.py ext SLUG {a.action} LIST {'JSON' if a.action == 'add' else 'NAME'}; LIST: skills|plugins|sources|calls|sections|ban|allow")
        lst, val = a.args; path = {"sections": "report.sections", "ban": "report.lint.ban", "allow": "report.lint.allow"}.get(lst, lst)
        if path not in ("skills", "plugins", "sources", "calls", "report.sections", "report.lint.ban", "report.lint.allow"): die(f"unknown list {lst!r}: skills|plugins|sources|calls|sections|ban|allow")
        new = json.loads(json.dumps(e)); cur = getpath(new, path) or []
        key = lambda x: (x.get("name") if isinstance(x, dict) else x)
        if a.action == "add":
            try: item = json.loads(val)
            except json.JSONDecodeError: item = val
            cur = [x for x in cur if key(x) != key(item)] + [item]
        else:
            if not any(key(x) == val for x in cur): die(f"no {lst} entry named {val!r}")
            cur = [x for x in cur if key(x) != val]
        if cur: setpath(new, path, cur)
        else: delpath(new, path)
    else: die(f"unknown ext action {a.action!r}")
    prune(new); errs = ext_errors(new, c)
    if errs: out({"ok": False, "errors": errs, "hint": "nothing saved; `tracker.py ext SLUG schema` prints the schema"}); sys.exit(3)
    mutate(a.slug, lambda c_: c_.__setitem__("extensions", new) if new else c_.pop("extensions", None))
    if a.action == "rm" and lst == "sources":
        with state_lock(a.slug):
            s_ = st(a.slug)
            if isinstance(s_.get("sources"), dict) and val in s_["sources"]:
                s_["sources"].pop(val, None)
                save(p(a.slug, "state.json"), s_)
    log_line(a.slug, f"extensions {a.action}: {ext_short(cfg(a.slug))}")
    out({"ok": True, "extensions": new, "short": ext_short(cfg(a.slug))})

def read_json_arg(v):
    try:
        if v == "-": return json.load(sys.stdin)
        if v.startswith("@") or os.path.isfile(v):
            with open(v.lstrip("@")) as f: return json.load(f)
        return json.loads(v)
    except (OSError, ValueError) as e: die(f"can't read JSON from {v[:60]!r}: {e}")

def getpath(obj, dotted):
    cur = obj
    for k in dotted.split("."):
        if not isinstance(cur, dict): return None
        cur = cur.get(k)
    return cur

def delpath(obj, dotted):
    keys = dotted.split("."); cur = obj
    for k in keys[:-1]:
        cur = cur.get(k) if isinstance(cur, dict) else None
        if cur is None: return
    if isinstance(cur, dict): cur.pop(keys[-1], None)

def prune(d):
    if isinstance(d, dict):
        for k in list(d):
            prune(d[k])
            if d[k] in ({}, None): d.pop(k)
    return d

# ---- sources ---------------------------------------------------------------------------------------------------------
def every_h(v):
    if not v: return 0
    n, u = int(v[:-1]), v[-1]
    return n / 60 if u == "m" else n * FREQ_HOURS[u]

def src_window_ok(c, src, t):
    w = src.get("active_hours", "story")
    if w == "always": return True
    ah = w if isinstance(w, dict) else ah_of(c)
    return in_window(ah, t) if ah else True

def src_due(c, src, ss, t):
    if not src.get("enabled", True): return False, "disabled"
    if not src_window_ok(c, src, t): return False, "outside its active hours"
    h = every_h(src.get("every")); last = ss.get("last_run")
    if h and last:
        age = (t - dt.datetime.fromisoformat(last)).total_seconds() / 3600
        if age < h - 0.05: return False, f"ran {age:.1f}h ago (every {src['every']})"
    return True, "due"

def sha(v): import hashlib; return hashlib.sha256(str(v).encode()).hexdigest()

def fetch_bytes(url, headers=None, limit=2_000_000, timeout=25, strict_limit=False):
    import urllib.request, zlib
    if url.startswith("file://"):
        if not os.environ.get("TRACKER_ALLOW_FILE_URLS"): raise ValueError("file:// urls are only for tests (TRACKER_ALLOW_FILE_URLS)")
    elif not url.startswith(("https://", "http://")): raise ValueError("only http(s) urls")
    hdrs = {"User-Agent": f"tracker-kit/{kit_version()} (+https://github.com/kalepail/tracker-kit)", "Accept-Encoding": "gzip"}
    if headers: hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        enc = (r.headers.get("Content-Encoding") or "").lower() if getattr(r, "headers", None) else ""
        if "gzip" in enc:
            dec = zlib.decompressobj(16 + zlib.MAX_WBITS); chunks = []; total = 0
            while total <= limit:
                blk = r.read(65536)
                if not blk: break
                part = dec.decompress(blk, limit + 1 - total)
                chunks.append(part); total += len(part)
                if dec.unconsumed_tail: total = limit + 1; break
            if total <= limit:
                tail = dec.flush(limit + 1 - total); chunks.append(tail); total += len(tail)
            data = b"".join(chunks)
        else:
            data = r.read(limit + 1)
    if strict_limit and len(data) > limit:
        raise ValueError(f"response exceeds {limit} byte limit (set max_bytes up to 25000000 or use a narrower feed)")
    return data[:limit]

def fetch_text(url, headers=None, limit=2_000_000, timeout=25, strict_limit=False):
    return fetch_bytes(url, headers=headers, limit=limit, timeout=timeout, strict_limit=strict_limit).decode("utf-8", "replace")

def strip_html(s):
    import html as h
    s = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", s or ""); s = re.sub(r"(?s)<[^>]+>", " ", s)
    return " ".join(h.unescape(s).split())

def items_url(slug, src, dry=False):
    text = strip_html(fetch_text(src["url"]))
    if src.get("pattern"):
        seen_, items = set(), []
        for m in re.finditer(src["pattern"], text):
            v = (m.group(1) if m.groups() else m.group(0)).strip()
            if v and v not in seen_: seen_.add(v); items.append({"id": "m:" + sha(v)[:24], "title": v[:200], "url": src["url"], "content": v[:400]})
        return items
    path = p(slug, "sources", f"{src['name']}.txt"); old = ""
    try:
        with open(path) as f: old = f.read()
    except OSError: pass
    if not dry:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f: f.write(text[:200000])
    sent = lambda t: [x.strip() for x in re.split(r"(?<=[.!?])\s+", t) if len(x.strip()) > 20]
    added = [x for x in sent(text) if x not in set(sent(old))][:5]
    return [{"id": "h:" + sha(text)[:24], "title": f"page changed: {src['url']}", "url": src["url"],
             "content": (" | ".join(added) or text[:300])[:600]}]

def items_rss(src, partial_errs=None):
    urls = src.get("urls") or [src["url"]]; items, errs = [], []
    lim = int(src.get("max_bytes") or 15_000_000)
    hdrs = None
    if isinstance(src.get("headers"), dict):
        hdrs = {k: v for k, v in src["headers"].items() if isinstance(k, str) and isinstance(v, str) and not is_blocked_header(k)}
    for u in urls:
        try: items += items_feed(u, limit=lim, headers=hdrs)
        except Exception as ex: errs.append(f"{safe_url(u)[:80]}: {ex.__class__.__name__}: {scrub(str(ex))}"[:200])
    if errs and len(errs) == len(urls): raise ValueError("; ".join(errs[:3]))
    if errs and partial_errs is not None: partial_errs.extend(errs)
    m, x, sm = src.get("match"), src.get("exclude"), src.get("source_match")
    if m: items = [i for i in items if re.search(m, i.get("title") or "", re.I)]
    if x: items = [i for i in items if not re.search(x, i.get("title") or "", re.I)]
    if sm: items = [i for i in items if not i.get("outlet") or re.search(sm, i["outlet"], re.I)]   # a feed without outlets (one publisher) passes
    by_id = src.get("dedup_by") == "id"
    seen, out_ = set(), []
    for i in items:   # the same story from several queries (same URL, or same headline behind different redirect links) is one item
        ks = {i.get("id") or i.get("url")} - {None} if by_id else {i.get("url") or i.get("id"), title_key(i.get("title"))} - {None}
        if ks & seen: continue
        seen |= ks; out_.append(i)
    return out_

def title_key(t):
    k = re.sub(r"\W+", " ", (t or "").lower()).strip()
    return f"t:{k}" if len(k) >= 12 else None

def canon_url(u):
    """Unwrap aggregator redirects (Bing apiclick ...&url=<real>), lowercase scheme/host, drop utm_* & tracking params & fragment."""
    if not u or not re.match(r"https?://", u, re.I): return u
    sp = urllib.parse.urlsplit(u); q = urllib.parse.parse_qsl(sp.query, keep_blank_values=True)
    inner = next((v for k, v in q if k in ("url", "u") and re.match(r"https?://", v, re.I)), None)
    if inner: return canon_url(inner)
    host_ = (sp.hostname or "").lower()
    extra = {p_ for hosts, ps in HOST_TRACKING_PARAMS.items() if any(host_ == h or host_.endswith("." + h) for h in hosts) for p_ in ps}
    kept = [(k, v) for k, v in q if not k.lower().startswith("utm_") and k.lower() not in TRACKING_PARAMS and k.lower() not in extra]
    return urllib.parse.urlunsplit((sp.scheme.lower(), sp.netloc.lower(), sp.path, urllib.parse.urlencode(kept), ""))

def items_feed(url, limit=15_000_000, headers=None):
    import xml.etree.ElementTree as ET
    root = ET.fromstring(fetch_bytes(url, headers=headers, limit=limit, strict_limit=True)); A = "{http://www.w3.org/2005/Atom}"; items = []
    def outlet(el):
        for ch in el:
            if ch.tag.split("}")[-1].lower() in ("source", "news:source") and (ch.text or "").strip(): return ch.text.strip()
        return None
    def t(el, *names):
        for n in names:
            x = el.find(n)
            if x is not None and ((x.text or "").strip() or x.get("href")): return (x.text or "").strip() or x.get("href")
        return None
    def atom_link(el):
        links = [x for x in el.findall(A + "link") if x.get("href")]
        for x in links:
            rel = (x.get("rel") or "alternate").lower(); tp = (x.get("type") or "").lower()
            if rel == "alternate" and (not tp or "html" in tp): return canon_url(x.get("href"))
        for x in links:
            if (x.get("rel") or "alternate").lower() == "alternate": return canon_url(x.get("href"))
        return canon_url(links[0].get("href")) if links else None
    for it in (el for el in root.iter() if el.tag == "item" or el.tag.endswith("}item")):
        ns = it.tag[:-4] if it.tag.endswith("}item") else ""
        link = canon_url(t(it, ns + "link", "link")); g = t(it, ns + "guid", "guid")
        title_ = t(it, ns + "title", "title")
        items.append({"id": (canon_url(g) if g and g.startswith("http") else g) or link or title_, "title": title_, "url": link, "outlet": outlet(it),
                      "date": t(it, ns + "pubDate", "pubDate", "{http://purl.org/dc/elements/1.1/}date"),
                      "content": strip_html(t(it, ns + "description", "description") or "")[:400]})
    for it in root.iter(A + "entry"):
        link = atom_link(it)
        items.append({"id": t(it, A + "id") or link, "title": t(it, A + "title"), "url": link, "date": t(it, A + "updated", A + "published"),
                      "content": strip_html(t(it, A + "summary", A + "content") or "")[:400]})
    return items

def _json_path(obj, path):
    """Traverse a dotted path supporting dict keys and integer indices (negative index skips trailing nulls)."""
    if not path: return obj
    cur = obj
    for part in str(path).split("."):
        if cur is None: return None
        if isinstance(cur, dict): cur = cur.get(part)
        elif isinstance(cur, list):
            try: idx = int(part)
            except ValueError: return None
            if idx < 0:
                non_null = [x for x in cur if x is not None]
                cur = non_null[idx] if abs(idx) <= len(non_null) else None
            else:
                cur = cur[idx] if 0 <= idx < len(cur) else None
        else:
            return None
    return cur

def _json_fetch(src):
    lim = int(src.get("max_bytes") or 15_000_000)
    hdrs = {"Accept": "application/json"}
    if isinstance(src.get("headers"), dict):
        for k, v in src["headers"].items():
            if not is_blocked_header(k): hdrs[k] = v
    raw = fetch_bytes(src["url"], headers=hdrs, limit=lim, strict_limit=True)
    return json.loads(raw.decode("utf-8", "replace"))

def items_json(src):
    """Fetch a JSON API list source using items_path and configurable field names (with sensible defaults)."""
    d = _json_fetch(src)
    rows = _json_path(d, src.get("items_path")) if src.get("items_path") else d
    if not isinstance(rows, list):
        raise ValueError(f"json source expected a list at {src.get('items_path') or 'root'}, got {type(rows).__name__}")
    id_f, ti_f, url_f = src.get("id_field"), src.get("title_field"), src.get("url_field")
    dt_f, ct_f = src.get("date_field"), src.get("content_field")
    def pick(row, field, fallbacks):
        if field: return _json_path(row, field)
        for fb in fallbacks:
            v = row.get(fb) if isinstance(row, dict) else None
            if v is not None and v != "": return v
        return None
    items = []
    for row in rows[:2000]:
        if not isinstance(row, dict): row = {"title": str(row)}
        title = pick(row, ti_f, ("title", "name", "headline", "summary"))
        url = pick(row, url_f, ("url", "html_url", "link", "href"))
        iid = pick(row, id_f, ("id", "guid", "slug", "url", "html_url"))
        date = pick(row, dt_f, ("date", "published_at", "updated_at", "created_at"))
        content = pick(row, ct_f, ("content", "body", "summary", "description"))
        if url and isinstance(url, str): url = canon_url(url)
        items.append({"id": str(iid if iid is not None else (url or title or sha(json.dumps(row, sort_keys=True))[:24])),
                      "title": str(title) if title is not None else None,
                      "url": str(url) if url is not None else None,
                      "date": str(date) if date is not None else None,
                      "content": strip_html(str(content))[:400] if content is not None else None})
    m, x = src.get("match"), src.get("exclude")
    if m: items = [i for i in items if re.search(m, i.get("title") or "", re.I)]
    if x: items = [i for i in items if not re.search(x, i.get("title") or "", re.I)]
    return items

def metric_json(src):
    """Fetch a numeric value (and optional upstream ref_path) from a JSON endpoint."""
    d = _json_fetch(src)
    val = _json_path(d, src["value_path"])
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError(f"json value_path {src['value_path']!r} did not resolve to a number (got {val!r})")
    ref = _json_path(d, src["ref_path"]) if src.get("ref_path") else None
    if isinstance(ref, bool) or not isinstance(ref, (int, float)): ref = None
    return {"value": float(val), "ref": float(ref) if ref is not None else None, "url": src.get("link_url") or src["url"]}

SAFE_ENV_KEYS = ("PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "LC_CTYPE", "TZ", "TMPDIR", "TERM", "TRACKER_ALLOW_FILE_URLS")

def items_cmd(slug, src):
    """Run a command source with {kit}/{story}/{scripts} placeholders and a scrubbed allow-listed environment (H2)."""
    import shlex
    story_dir = os.path.abspath(p(slug)); scripts_dir = os.path.abspath(p(slug, "scripts"))
    raw_cmd = src["command"]
    uses_scripts = "{scripts}" in raw_cmd
    cmd = raw_cmd.replace("{kit}", KIT_DIR).replace("{story}", story_dir).replace("{scripts}", scripts_dir)
    argv = shlex.split(cmd)
    if uses_scripts:
        for tok in argv:
            if tok.startswith(scripts_dir) or ("{scripts}" in raw_cmd and ".." in tok and scripts_dir in tok):
                real = os.path.abspath(tok)
                if real != scripts_dir and not real.startswith(scripts_dir + os.sep):
                    raise ValueError(f"{{scripts}} path escapes {scripts_dir}: {tok}")
    sub_env = {k: v for k, v in os.environ.items() if k in SAFE_ENV_KEYS or k.startswith("PYTHON")}
    for ev in src.get("env_allow") or []:
        if is_blocked_env(ev): raise ValueError(f"blocked fleet secret in env_allow: {ev}")
        if ev in os.environ: sub_env[ev] = os.environ[ev]
    sub_env.update({"TRACKER_SLUG": slug, "TRACKER_SOURCE": src["name"], "TRACKER_STORY_DIR": story_dir, "TRACKER_SCRIPTS_DIR": scripts_dir, "TRACKERS_DIR": ROOT})
    r = subprocess.run(argv, capture_output=True, text=True, timeout=src.get("timeout", 60), env=sub_env)
    if r.returncode: raise ValueError(f"command exited {r.returncode}: {scrub((r.stderr or r.stdout).strip())[-200:]}")
    d = json.loads(r.stdout[r.stdout.find("[") if r.stdout.lstrip().startswith("[") else r.stdout.find("{"):])
    items = d if isinstance(d, list) else d.get("items") or d.get("events") or []
    if not isinstance(items, list): raise ValueError("command output must be a JSON list of items or {\"items\": [...]}")
    return items

def norm_item(it):
    if not isinstance(it, dict): it = {"title": str(it)}
    iid = str(it.get("id") or it.get("url") or sha(json.dumps(it, sort_keys=True))[:24])
    return {"id": iid[:300], "title": str(it.get("title") or it.get("text") or "")[:300] or None, "url": it.get("url"),
            "date": it.get("date") or it.get("created_at"), "content": str(it.get("content") or it.get("text") or "")[:600] or None,
            **({k: it[k] for k in ("author", "likes", "outlet") if it.get(k) is not None})}

def src_event(src, it):
    eid = f"src:{src['name']}:{sha(it['id'])[:16]}"
    return {"event_id": eid, "source": src["name"], "source_type": src["type"], "group": None, "event_date": it.get("date") or today(),
            "content": " ".join(x for x in [it.get("title"), it.get("content") if it.get("content") != it.get("title") else None] if x)[:800],
            "citations": [{"url": it["url"], "title": it.get("title"), "excerpt": (it.get("content") or "")[:400], **({"outlet": it["outlet"]} if it.get("outlet") else {})}] if it.get("url") else [],
            **({"author": it["author"]} if it.get("author") else {})}

def _claim_bounds(now_dt=None):
    """Return (now_utc, now_iso_sec, claim_until_iso_sec) for pending-item lease stamps."""
    cur = now_dt.astimezone(dt.timezone.utc) if now_dt is not None else dt.datetime.now(dt.timezone.utc)
    until = cur + dt.timedelta(minutes=PENDING_CLAIM_MIN)
    return cur, cur.isoformat(timespec="seconds"), until.isoformat(timespec="seconds")

def is_claimed(inf, now_dt=None):
    """True when a pending_info entry holds an active unexpired claim lease."""
    cu = (inf or {}).get("claim_until")
    if not cu: return False
    try:
        dt_cu = parse_ts(cu)
        if dt_cu.tzinfo is None: dt_cu = dt_cu.replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return False
    cur = now_dt if now_dt is not None else dt.datetime.now(dt.timezone.utc)
    if cur.tzinfo is None: cur = cur.replace(tzinfo=dt.timezone.utc)
    return dt_cu > cur

def record_items(slug, src, items, ok=True, err=None, preserve_seen=False):
    """Dedup items against the source's seen ids, queue new ones as pending events. First run of a source baselines."""
    new, base = [], 0
    with state_lock(slug):
        s = st(slug); ss = s.setdefault("sources", {}).setdefault(src["name"], {"seen": []}); t = now().isoformat(timespec="minutes")
        ss["last_run"] = t
        if not ok:
            ss["errors"] = ss.get("errors", 0) + 1; ss["last_error"] = scrub(err or "?")[:300]; save(p(slug, "state.json"), s); return [], 0
        default_first = "emit" if profile_of(safe_cfg(slug)) == "reading-list" else "baseline"
        baseline = not ss.get("initialized") and src.get("first_run", default_first) == "baseline"
        mode = src.get("dedup_by") or "id_or_title"
        if src.get("type") == "rss" and mode == "id" and ss.get("dedup_by") != "id":
            # One-time migration from id_or_title -> id: drop legacy title keys (`t:...`) so real IDs aren't shadowed.
            ss["seen"] = [k for k in ss.get("seen") or [] if not (isinstance(k, str) and k.startswith("t:"))]
        seen = set(ss["seen"]); pend = s.setdefault("pending", []); info = s.setdefault("pending_info", {})
        _, claim_at, claim_until = _claim_bounds()
        cur_keys, cur_set = [], set()
        for raw in items:
            it = norm_item(raw); tk = title_key(it.get("title")) if src.get("type") == "rss" and src.get("dedup_by") != "id" else None; ks = {it["id"], tk} - {None}
            for k_ in sorted(ks):
                if k_ not in cur_set: cur_set.add(k_); cur_keys.append(k_)
            if ks & seen: continue   # same id, or (rss) the same headline behind another link (a second query, a new redirect param)
            seen |= ks
            if baseline: base += 1; continue
            ev = src_event(src, it); new.append(ev)
            if ev["event_id"] not in pend: pend.append(ev["event_id"])
            info[ev["event_id"]] = {"source": src["name"], "content": ev["content"][:300], "urls": [x["url"] for x in ev["citations"]][:3], "at": t,
                                    "claimed_at": claim_at, "claim_until": claim_until}
        if cur_keys:
            cap = min(20000, max(1000, (len(ss["seen"]) + len(cur_keys)) if preserve_seen else (len(cur_keys) + 200)))
            old_only = [k for k in ss["seen"] if k not in cur_set]
            keep_old = max(0, cap - len(cur_keys))
            ss["seen"] = (old_only[-keep_old:] if keep_old else []) + cur_keys[:cap]
        if src.get("type") == "rss": ss["dedup_by"] = mode
        ss["initialized"] = True; ss["errors"] = 0; ss["last_ok"] = t; ss.pop("last_error", None)
        if profile_of(safe_cfg(slug)) != "watch":
            cut = (now() - dt.timedelta(days=7)).isoformat(timespec="minutes")
            src_kept = [x for x in pend if x.startswith("src:") and (info.get(x) or {}).get("at", t) >= cut][-200:]
            non_src = [x for x in pend if not x.startswith("src:")]
            kept_set = set(non_src) | set(src_kept)
            s["pending"] = non_src + src_kept
            for k_ in [k_ for k_ in list(info) if k_.startswith("src:") and k_ not in kept_set]: info.pop(k_, None)
        save(p(slug, "state.json"), s)
    if new or base: log_line(slug, f"source {src['name']}: {len(new)} new" + (f", {base} baselined" if base else ""))
    return new, base

def metric_record(slug, src, obs):
    """Record a numeric observation from a json value_path source. Flags moves >= threshold_pct vs ref_value (or ref_path)."""
    try: val = float(obs["value"])
    except (KeyError, TypeError, ValueError): die("metric record needs {\"value\": <number>}")
    thr = float(src["threshold_pct"]); label = src.get("label") or src["name"]; ev = None
    with state_lock(slug):
        s = st(slug); ss = s.setdefault("sources", {}).setdefault(src["name"], {"seen": []}); t = now().isoformat(timespec="minutes")
        ss.update(last_run=t, last_ok=t, last_value=val, errors=0, initialized=True); trig = None
        if ss.get("ref_value") is None: ss["ref_value"] = val; ss["ref_at"] = t; base = True
        else:
            base = False; ref = float(ss["ref_value"])
            if ref != 0:
                mv = (val - ref) / ref * 100
                if abs(mv) >= thr: trig = ("last alerted value", ref, mv)
        ext_ref = obs.get("ref")
        if not trig and ext_ref is not None and float(ext_ref) != 0 and ss.get("alerted_on") != today():
            mv2 = (val - float(ext_ref)) / float(ext_ref) * 100
            if abs(mv2) >= thr: trig = ("baseline value", float(ext_ref), mv2); base = False
        if trig:
            pend = s.setdefault("pending", []); info = s.setdefault("pending_info", {})
            now_dt, claim_at, claim_until = _claim_bounds()
            existing = [x for x in pend if x.startswith(f"src:{src['name']}:")]
            if any(is_claimed(info.get(old), now_dt) for old in existing):
                save(p(slug, "state.json"), s)
                return [], 0
            for old in existing: pend.remove(old); info.pop(old, None)
            eid = f"src:{src['name']}:{sha(f'{t}:{val}')[:16]}"
            content = f"{label} {val:g} is {trig[2]:+.2f}% vs {trig[0]} {trig[1]:g} (threshold {thr:g}%)"
            url = obs.get("url") or src.get("link_url") or src.get("url")
            ev = {"event_id": eid, "source": src["name"], "source_type": "json", "group": None, "event_date": today(), "content": content,
                  "citations": [{"url": url, "title": f"{label} value", "excerpt": ""}] if url else [], "metric_value": val}
            pend.append(eid)
            info[eid] = {"source": src["name"], "content": content, "urls": [url] if url else [], "at": t,
                         "metric_value": val, "claimed_at": claim_at, "claim_until": claim_until}
        save(p(slug, "state.json"), s)
    return ([ev] if ev else []), (1 if base and not ev else 0)

def cmd_source(a):
    c = cfg(a.slug); srcs = {s_["name"]: s_ for s_ in ext_of(c).get("sources") or [] if isinstance(s_, dict) and s_.get("name")}
    if a.action == "list":
        s = st(a.slug); t = now(); rows = []
        for n, src in srcs.items():
            ss = (s.get("sources") or {}).get(n) or {}; due, why = src_due(c, src, ss, t)
            rows.append({"name": n, "type": src["type"], "runs": "kit" if kit_runs(src) else "bot", "every": src.get("every"),
                         "push": src.get("push"), "due": due, "why": why,
                         "last_run": ss.get("last_run"), "last_ok": ss.get("last_ok"), "errors": ss.get("errors", 0), "last_error": ss.get("last_error"),
                         "seen": len(ss.get("seen") or []), **({"ref_value": ss["ref_value"]} if "ref_value" in ss else {})})
        out({"slug": a.slug, "sources": rows}); return
    if a.action == "record":
        if not a.args: die("usage: tracker.py source record SLUG NAME [JSON] [--empty | --error MSG]")
        name = a.args[0]
        if name not in srcs: die(f"no source {name!r} in {a.slug}'s extensions (tracker.py ext {a.slug} show)")
        src = srcs[name]
        if getattr(a, "error", None):
            record_items(a.slug, src, [], ok=False, err=a.error)
            out({"slug": a.slug, "source": name, "ok": False, "error_recorded": scrub(a.error)[:300]}); return
        if getattr(a, "empty", False):
            new, base = record_items(a.slug, src, [])
            out({"slug": a.slug, "source": name, "new_events": new, "baselined": base, "empty": True}); return
        if len(a.args) != 2: die("usage: tracker.py source record SLUG NAME JSON (an item, a list of items, @file or -) or --empty / --error MSG")
        val = a.args[1]; data = read_json_arg(val)
        items = data if isinstance(data, list) else (data.get("items") if isinstance(data, dict) and "items" in data else [data])
        new, base = record_items(a.slug, src, items)
        out({"slug": a.slug, "source": name, "new_events": new, "baselined": base, "next": "handle new_events (tracker-run A.3), then `tracker.py mark`" if new else None}); return
    if a.action != "run": die("source actions: run | record | list")
    want_names = None
    if a.name:
        want_names = set()
        for raw_n in a.name:
            for part in str(raw_n).split(","):
                part = part.strip()
                if part: want_names.add(part)
        if not want_names: die("--name requires at least one source name")
        for wn in sorted(want_names):
            if wn not in srcs: die(f"no source {wn!r} in {a.slug}'s extensions")
    dry = bool(getattr(a, "dry_run", False))
    if c.get("status") != "active" and not (a.force or dry): out({"slug": a.slug, "skipped": f"story is {c.get('status')}"}); return
    t = now(); s = st(a.slug); new_all, errors, partial_all, skipped, base_all, bot_due = [], [], [], [], {}, []
    for n, src in srcs.items():
        if want_names is not None and n not in want_names: continue
        if not src.get("enabled", True): skipped.append({"name": n, "why": "disabled"}); continue
        ss = (s.get("sources") or {}).get(n) or {}; due, why = src_due(c, src, ss, t)
        if not kit_runs(src):
            if due or a.force or dry: bot_due.append({"name": n, "type": src["type"], "how": bot_source_how(a.slug, src)})
            else: skipped.append({"name": n, "why": why})
            continue
        if not (due or a.force or dry): skipped.append({"name": n, "why": why}); continue
        try:
            if src["type"] == "json" and src.get("value_path"):
                obs = metric_json(src)
                if dry: new_all.append({"source": n, "type": "json", "preview": obs})
                else:
                    new, base = metric_record(a.slug, src, obs); new_all += new
                    if base: base_all[n] = base
                continue
            p_errs = []
            items = {"url": lambda: items_url(a.slug, src, dry=dry), "rss": lambda: items_rss(src, partial_errs=p_errs),
                     "json": lambda: items_json(src), "command": lambda: items_cmd(a.slug, src)}[src["type"]]()
            if p_errs: partial_all += [{"name": n, "error": e_} for e_ in p_errs]
            if dry:
                normed = [norm_item(raw) for raw in items]
                new_all.append({"source": n, "type": src["type"], "count": len(normed), "sample": normed[:5]})
            else:
                new, base = record_items(a.slug, src, items, preserve_seen=bool(p_errs)); new_all += new
                if base: base_all[n] = base
        except Exception as ex:
            msg = scrub(f"{ex.__class__.__name__}: {ex}")[:300]
            if not dry: record_items(a.slug, src, [], ok=False, err=msg)
            errors.append({"name": n, "error": msg})
    if dry:
        out({"slug": a.slug, "dry_run": True, "sources": new_all, "errors": errors, **({"partial_errors": partial_all} if partial_all else {}), "skipped": skipped, "bot_sources_due": bot_due})
        if errors and not new_all: sys.exit(1)
        return
    # Claim surfaced still_pending items (~10 min) so a concurrent wake does not alert the same item twice.
    # Fresh items were already stamped atomically inside record_items/metric_record.
    now_dt, claim_at, claim_until = _claim_bounds()
    disabled_srcs = {n for n, src in srcs.items() if not src.get("enabled", True)}
    with state_lock(a.slug):
        s = st(a.slug); info = s.setdefault("pending_info", {}); fresh = {e_["event_id"] for e_ in new_all}
        still_all = []
        for x in s.get("pending", []):
            if not x.startswith("src:") or x in fresh: continue
            inf = info.get(x) or {}
            parts = x.split(":", 2)
            sname = parts[1] if len(parts) >= 3 else inf.get("source")
            if sname in disabled_srcs or inf.get("source") in disabled_srcs: continue
            if want_names is not None and sname not in want_names and inf.get("source") not in want_names: continue
            if is_claimed(inf, now_dt): continue  # claimed by another wake
            still_all.append({"event_id": x, **inf})
        still_total = len(still_all)
        shown = still_all[-50:]
        newly_claimed = [it["event_id"] for it in shown]
        if newly_claimed:
            for it in shown:
                eid = it["event_id"]
                slot = info.setdefault(eid, {})
                slot["claimed_at"] = claim_at; slot["claim_until"] = claim_until
                it["claimed_at"] = claim_at; it["claim_until"] = claim_until
            save(p(a.slug, "state.json"), s)
    out({"slug": a.slug, "new_events": new_all, "baselined": base_all, "errors": errors, **({"partial_errors": partial_all} if partial_all else {}), "skipped": skipped, "bot_sources_due": bot_due,
         "still_pending": shown, **({"still_pending_total": still_total} if still_total > 50 else {}),
         "claimed": len(fresh) + len(newly_claimed), "claim_until": claim_until})
    if errors and not new_all: sys.exit(1)

def bot_source_how(slug, src):
    K_ = os.path.join(KIT_DIR, "tracker.py")
    if src["type"] == "x_search":
        return (f"budget first (`{K_} budget {slug} x --use 1`). Built-in search_posts_all, query {src['query']!r}, max_results {src.get('max_results', 25)}, "
                f"write_to_file; filter with `{K_} xfilter {slug} <file> --query src-{src['name']}`; then `{K_} source record {slug} {src['name']} <json list of kept posts "
                "{id, url, text, author, created_at}>`. Read-only: never post, reply, like, follow or DM.")
    how_txt = src.get("how") or src.get("note") or (f"fetch via {src['plugin']} plugin" if src.get("plugin") else "fetch this bot-owned signal")
    return (f"{how_txt} (read-only), then `{K_} source record {slug} {src['name']} '<json list {{id, title, url, date, content}}>'` "
            f"(or `--empty` if nothing new, `--error \"<msg>\"` if it failed).")

# ---- digest recap (mode both) ----------------------------------------------------------------------------------------
def ledger_since(s, since):
    return [x for x in s.get("ledger") or [] if not since or (x.get("at") or "") > since]

def alerted_urls(s, since):
    urls = set()
    for x in ledger_since(s, since):
        if x.get("outcome") == "alert": urls.update(u.rstrip("/") for u in x.get("urls") or [] if u)
    for x in s.get("alert_links") or []:
        if not since or (x.get("at") or "") > since: urls.add(x["url"].rstrip("/"))
    return urls

def cmd_digest(a):
    c, s = cfg(a.slug), st(a.slug); since = s.get("last_digest_at") or (s.get("last_report_at") if c.get("mode") == "scheduled" else None)
    led = ledger_since(s, since); by = {}
    for x in led: by.setdefault(x.get("outcome"), []).append(x)
    pend = s.get("pending") or []; info = s.get("pending_info") or {}
    out({"slug": a.slug, "mode": c.get("mode"), "since": since, "already_alerted": by.get("alert", []), "held_for_digest": by.get("hold", []),
         "pending": [{"event_id": x, **info.get(x, {})} for x in pend], "counts": {k: len(v) for k, v in by.items()},
         "alerted_links": sorted(alerted_urls(s, since)),
         "rule": "the digest summarises: alerted items get one line each under 'already sent' (no re-alert); held and pending items are the news"})

# ---- adopt an existing monitor + bot ---------------------------------------------------------------------------------
def scan_all_events(mid, limit=100, pages=10):
    ids, first, completions, cur = [], [], [], None
    for n in range(pages):
        d = cli_json(["monitor", "events", mid, "--limit", str(limit), "--include-completions"] + (["--cursor", cur] if cur else []))
        page = []
        for e_ in d.get("events", []):
            if e_.get("event_type") == "completion": completions.append(e_.get("timestamp")); continue
            page.append(e_.get("event_id") or e_.get("id") or f"{e_.get('event_type')}:{e_.get('timestamp')}")
        if n == 0: first = page
        ids += page; cur = d.get("next_cursor")
        if not cur: break
    return ids, first, (max(completions) if completions else None)

def _parse_read_from(items):
    res = []
    for raw in items or []:
        parts = str(raw).split(":")
        slug = parts[0].strip()
        if not slug_ok(slug): die(f"--read-from bad slug {slug!r}")
        entry = {"slug": slug}
        if len(parts) >= 2 and parts[1].strip():
            if not parts[1].strip().isdigit(): die(f"--read-from days must be an integer, got {raw!r}")
            entry["days"] = int(parts[1].strip())
        if len(parts) >= 3 and parts[2].strip():
            entry["kinds"] = [x.strip() for x in parts[2].split(",") if x.strip()]
        res.append(entry)
    return res

def cmd_adopt(a):
    if not SLUG_NEW.match(a.slug): die(f"slug must be lowercase letters, digits and '-' (max 64), got {a.slug!r}")
    if os.path.exists(p(a.slug, "tracker.json")): die(f"tracker '{a.slug}' exists")
    no_mon = bool(getattr(a, "no_monitor", False))
    if not no_mon and not a.monitor:
        die("pass --monitor monitor_... or --no-monitor (for a monitor-free bot like a digest)")
    if no_mon and a.monitor:
        die("cannot pass both --monitor and --no-monitor")
    if a.mode != "event" and a.weekday is not None and (a.every_days or 1) % 7: die("--weekday needs --every-days 7 (or 14, 21...)")
    if not 0 <= a.hour <= 23: die("--hour must be 0-23 (the owner's local time)")
    if a.baseline_from and not os.path.isfile(a.baseline_from): die(f"--baseline-from {a.baseline_from}: no such file")
    prof = getattr(a, "profile", None) or (("reading-list" if a.mode == "scheduled" else "custom") if no_mon else "watch")
    ret_mode = getattr(a, "retirement", None) or ("unenroll" if no_mon else "retire")
    ext = read_json_arg(a.ext) if a.ext else None
    if prof == "reading-list":
        ext = dict(ext or {})
        rep = dict(ext.get("report") or {})
        rep.setdefault("kind", "reading-list"); rep.setdefault("no_framing", True); rep.setdefault("require_opened", False); rep.setdefault("require_why", False)
        ext["report"] = rep
    elif prof == "custom":
        ext = dict(ext or {})
        rep = dict(ext.get("report") or {})
        rep.setdefault("kind", "custom")
        ext["report"] = rep
    if ext is not None:
        errs = ext_errors(ext, {"profile": prof})
        if errs: out({"ok": False, "errors": errs}); sys.exit(3)
    t = now()
    if no_mon:
        info, freq, seeded, first, last, trig = {}, None, [], [], None, None
        if a.trigger: die("--trigger requires a Parallel monitor (remove --no-monitor)")
    else:
        if not re.match(r"^monitor_[A-Za-z0-9]+$", a.monitor or ""): die("--monitor must be an existing Parallel monitor id (monitor_...)")
        users = [s_ for s_ in trackers() if (safe_cfg(s_) or {}).get("status") != "deleted" and ((safe_cfg(s_) or {}).get("monitor") or {}).get("id") == a.monitor]
        if users: die(f"monitor {a.monitor} already belongs to {', '.join(users)}: adopt never shares a monitor and never creates a second one")
        info = cli_json(["monitor", "get", a.monitor])   # read-only; exits 4 when the monitor can't be read
        if info.get("status") != "active":
            die(f"monitor {a.monitor} is {info.get('status')}: adopt only takes a running monitor. Start a new story with tracker-intake instead")
        freq = a.frequency or info.get("frequency")
        seeded, first, last = ([], [], None)
        if a.baseline == "now": seeded, first, last = scan_all_events(a.monitor)
        trig = None
        if a.trigger:
            trig = {"hours": a.trigger, **({"days": a.trigger_days} if a.trigger_days else {}), "minute": a.trigger_minute, "tz": owner_zone_name()}
            try: trigger_gap_h(trig)
            except (ValueError, argparse.ArgumentTypeError) as x: die(f"--trigger: {x}")
            if not 0 <= a.trigger_minute <= 59: die("--trigger-minute must be 0-59")
    if a.no_shadow: a.parallel_days = 0
    shadow_until = (t + dt.timedelta(days=a.parallel_days)).date().isoformat() if a.parallel_days > 0 else None
    mon_obj = None if no_mon else {"id": a.monitor, "query": (info.get("settings") or {}).get("query") or info.get("query"), "frequency": freq,
                                   "processor": info.get("processor") or "lite", **({"trigger": trig} if trig else {})}
    ad_min = getattr(a, "minute", 0) or 0
    if not 0 <= ad_min <= 59: die("--minute must be 0-59")
    c = {"slug": a.slug, "title": a.title, "profile": prof, "status": "active", "created": t.isoformat(timespec="minutes"),
         "intake": {"text": a.intake_text or f"{'enrolled' if no_mon else 'adopted'} from {a.agent_name}'s existing setup", "url": None}, "mode": a.mode,
         "schedule": {"every_days": a.every_days, "hour": a.hour, "weekday": a.weekday, **({"minute": ad_min} if ad_min else {})} if a.mode != "event" else None,
         "monitor": mon_obj,
         "bar": {"material": [], "noise": []}, "x": {"keep": [], "watch": [], "keywords": [], "min_likes": 50},
         "affects_you": (getattr(a, "affects", None) or "").strip(), "caps": DEFAULT_CAPS, "host": "child",
         "owner": {"agent_id": a.agent_id, "agent_name": a.agent_name}, "routines": {},
         "adopted": {"at": t.isoformat(timespec="minutes"), "from_agent": a.agent_name, "old_routines": a.old_routine or [],
                     "old_worker": a.old_worker, "parallel_days": a.parallel_days, "shadow_until": shadow_until, "cutover_at": None if shadow_until else t.isoformat(timespec="minutes"),
                     "baseline_from": os.path.abspath(a.baseline_from) if a.baseline_from else None, "seeded_events": len(seeded)}}
    if ret_mode != "retire":
        c["retirement"] = {"mode": ret_mode, "keep_history": True}
    if getattr(a, "interest_file", None):
        c["interest_profile"] = {"file": a.interest_file}
    dd = {}
    if getattr(a, "own_days", None) is not None: dd["own_days"] = a.own_days
    elif prof == "reading-list": dd["own_days"] = 30
    if getattr(a, "sent_file", None): dd["sent_file"] = a.sent_file
    if getattr(a, "read_from", None): dd["read_from"] = _parse_read_from(a.read_from)
    if dd: c["dedup"] = dd
    if ext: c["extensions"] = ext
    if a.dry_run:
        out({"ok": True, "dry_run": True, "would_create": p(a.slug), "profile": prof, "monitor": a.monitor, "monitor_enabled": not no_mon,
             "monitor_status": info.get("status") if not no_mon else None, "frequency": freq,
             "would_seed": len(seeded), "shadow_until": shadow_until, "creates_monitor": False, "trigger": trig, "retirement": ret_mode,
             **({"relay_schedule": relay_sched(c)} if trig or any("push" in x for x in (ext or {}).get("sources") or []) else {})}); return
    os.makedirs(p(a.slug, "reports"), exist_ok=True)
    os.makedirs(p(a.slug, "scripts"), exist_ok=True)
    ensure_install_id()
    save(p(a.slug, "tracker.json"), c)
    s = st(a.slug)
    if not no_mon:
        s["cursor"] = {"monitor": a.monitor, **({"boundary": first[:200]} if first else {}), **({"last_completion": last} if last else {})}
        s["seen"] = list(reversed(seeded))[-500:]
    save(p(a.slug, "state.json"), s)
    with open(p(a.slug, "baseline.md"), "w") as f:
        f.write(f"# {a.title}: baseline\nKnown facts as of {today()}. Each line: fact | source link (opened) | source date.\n\n")
        if a.baseline_from:
            with open(a.baseline_from, errors="replace") as g: imported = g.read()
            f.write(f"## Imported from {os.path.basename(a.baseline_from)} ({today()}, adopted from {a.agent_name})\n"
                    "Old notes, kept as known history: nothing here is news again.\n\n" + imported.rstrip() + "\n")
    if no_mon:
        log_line(a.slug, f"enrolled bot '{a.agent_name}' (profile {prof}, monitor-free, retirement {ret_mode})"
                 + (f"; shadow run until {shadow_until}" if shadow_until else "; cut over at enrollment"))
    else:
        log_line(a.slug, f"adopted monitor {a.monitor} and bot '{a.agent_name}'; {len(seeded)} existing events seeded as seen"
                 + (f"; shadow run until {shadow_until}" if shadow_until else "; no shadow run (cut over at adoption)")
                 + (f"; Tail Slap triggers runs at {trig['hours']}" if trig else ""))
    brief_name = "enroll-brief.md" if no_mon else ("adopt-brief.md" if shadow_until else "cutover-brief.md")
    rendered_brief = render(brief_name, c).strip()
    out({"ok": True, "dir": p(a.slug), "profile": prof, "monitor": a.monitor, "monitor_enabled": not no_mon, "monitor_created": False,
         "seeded_events": len(seeded), "shadow_until": shadow_until, "retirement": ret_mode,
         "name": a.agent_name, "schedule": schedule_info(c), "adopt_brief": rendered_brief,
         **({"enroll_brief": rendered_brief} if no_mon else {}),
         "trigger": trig, "cutover_steps": None if shadow_until else cutover_steps(a.slug, c),
         "next": (f"`tracker.py relay {a.slug} apply` (Tail Slap schedule), then " if trig or relay_sched(c).get("pollers") else "")
                 + f"SendToAgent '{a.agent_name}' ({a.agent_id}) the adopt_brief"})

def shadow_on(c):
    ad = c.get("adopted") or {}
    return bool(ad) and not ad.get("cutover_at")

def cutover_steps(slug, c):
    """Exact commands, in order, to move an adopted story off its old Worker and routines (v0.5/v0.6)."""
    ad = c.get("adopted") or {}; mid = (c.get("monitor") or {}).get("id"); K_ = os.path.join(KIT_DIR, "tracker.py"); R_ = RELAY_PY
    if not monitor_enabled(c) and not mid:
        steps = ["story bot: pause or delete any temporary shadow routine first so only one sender and sent-log writer runs"]
        sc = relay_sched(c)
        if sc.get("pollers"):
            rid = f"story_{slug}"
            steps.append(f"{parent_agent_name()}: `{K_} relay {slug} apply` (Tail Slap now polls {', '.join(x['name'] for x in sc['pollers'])}), then `python3 {R_} health <relay_url>`")
            steps.append(f"story bot: create its tracker-push routine (webhook), then `python3 {R_} route add {rid} --routine-id <secret id> --routine-url <url> --tracker {slug} --agent '{bot_name(c)}'`, `python3 {R_} route ping {rid}`, and `{K_} routine {slug} push --id <routine id>`")
        if profile_of(c) == "watch" and has_alerts(c) and has_digest(c):
            steps.append(f"story bot: update/create both tracker-sweep (`--kind sweep`) and tracker-digest (`--kind digest`) routine prompts to start with `{K_} gate {slug} --agent '{bot_name(c)}' --kind sweep` (or `--kind digest`), lint with `{K_} lint {slug} <draft>`, archive with `{K_} report {slug} <draft> --strict`, and end with `{K_} runlog {slug} --kind sweep --result sent|quiet` (or `--kind digest`)")
            steps.append(f"story bot: record both live routines with `{K_} routine {slug} sweep --id <sweep id>` and `{K_} routine {slug} digest --id <digest id>` and verify `gate` exits 0")
        else:
            rk = default_routine_kind(c)
            steps.append(f"story bot: update its scheduled routine prompt to start with `{K_} gate {slug} --agent '{bot_name(c)}' --kind {rk}`, lint drafts with `{K_} lint {slug} <draft>`, archive with `{K_} report {slug} <draft> --strict` (remove any legacy duplicate sent.jsonl append), and end with `{K_} runlog {slug} --kind {rk} --result sent|quiet`")
            steps.append(f"story bot: record its live routine with `{K_} routine {slug} {rk} --id <routine id>` and verify `gate` exits 0")
        return steps
    sc = relay_sched(c); has_sched = bool(sc.get("trigger") or sc.get("pollers")); ow = ad.get("old_worker")
    steps = []
    if has_sched: steps.append(f"Glimcastor: `{K_} relay {slug} apply` (Tail Slap now triggers runs at {((sc.get('trigger') or {}).get('hours')) or '-'} and polls "
                               f"{', '.join(x['name'] for x in sc.get('pollers') or []) or 'nothing'}), then `python3 {R_} health <relay_url>`")
    if ow: steps.append(f"Glimcastor, right after the schedule is in: `python3 {R_} old-worker pause {ow} --yes` (removes only its cron triggers, saves them for "
                        f"`python3 {R_} old-worker resume {ow} --yes`; the Worker keeps forwarding webhooks to the old routines until the hook moves)")
    steps += [f"story bot: tracker-child step 3: create its tracker-push routine (webhook), then `python3 {R_} route add {mid} --routine-id <secret id> --routine-url <url> --tracker {slug} --agent '<its name>'` (secret id = the 12-character suffix of its env var ROUTINE_WEBHOOK_SECRET_<id>, not the routine's name or a URL's UUID; list suffixes: env | grep -o '^ROUTINE_WEBHOOK_SECRET_[A-Za-z0-9]*' | cut -d_ -f4-; `route add` and `route get` wait up to 60s for the route to be visible), "
              f"`python3 {R_} route get {mid}`, `python3 {R_} health <relay_url>`; only when both are ok: `{K_} hook {slug}` (moves the monitor's webhook from the old Worker to Tail Slap), "
              f"then `python3 {R_} route ping {mid}` and record the routine with `{K_} routine {slug} push --id <routine id>`",
              "story bot: create its sweep routine (and digest routine for mode both/scheduled) per tracker-child",
              f"story bot, only after the hook moved and the ping woke it: delete its old routines: {', '.join(ad.get('old_routines') or []) or '(none recorded)'} "
              "(listing all its routines first; ask the owner about any other alert routine; until the hook moves the old Worker still forwards events to them). "
              "An agent-started turn can't delete a schedule-only routine: pause it and tell the owner to delete it. Record each: "
              f"`{K_} routine {slug} old --id <name> --gone` or `--paused`; then reply with one ready line"]
    if ow: steps.append(f"later, the owner: delete the paused Worker '{ow}' in the Cloudflare dashboard once a week of Tail Slap alerts looks right "
                        "(nothing in the kit deletes it)")
    return steps

def cmd_cutover(a):
    c = cfg(a.slug); ad = c.get("adopted") or {}
    if not ad: die(f"{a.slug} wasn't adopted: nothing to cut over")
    steps = cutover_steps(a.slug, c)
    left = old_routines_left(a.slug, c); paused = [x["name"] for x in left if x["state"] == "paused"]
    oa = {"owner_action": owner_old_action(c, paused)} if paused else \
         ({"owner_action_if_paused": owner_old_action(c, [x["name"] for x in left])} if left else {})
    brief_tpl = "enroll-brief.md" if not monitor_enabled(c) else "cutover-brief.md"
    if ad.get("cutover_at"): out({"ok": True, "already": True, "cutover_at": ad["cutover_at"], "steps": steps, "old_routines_left": left, **oa,
                                  "cutover_brief": render(brief_tpl, c).strip()}); return
    if not a.yes: out({"dry_run": True, "shadow_until": ad.get("shadow_until"), "steps": steps, "note": "re-run with --yes after the owner says yes"}); return
    mutate(a.slug, lambda c_: c_["adopted"].__setitem__("cutover_at", now().isoformat(timespec="minutes")))
    log_line(a.slug, "cutover: shadow run ended; the kit routines now send reports")
    out({"ok": True, "cutover_at": cfg(a.slug)["adopted"]["cutover_at"], "steps": steps, "cutover_brief": render(brief_tpl, cfg(a.slug)).strip(),
         "old_routines_left": left, **oa, "next": f"SendToAgent the cutover_brief to {bot_name(c)}; run the {parent_agent_name()} steps above first"})


# ---- Tail Slap schedule (v0.5) -------------------------------------------------------------------------------------
def relay_sched(c):
    """The payload for relay.py sched put: monitor.trigger plus each enabled extension source with `push` (rss, json, url)."""
    tz = owner_zone_name(c); pollers = []
    for src in ext_of(c).get("sources") or []:
        if not isinstance(src, dict) or not isinstance(src.get("push"), dict) or not src.get("enabled", True): continue
        pu = src["push"]; t_ = src["type"]
        base = {"name": src["name"], "every_min": pu.get("every_min", 10), "tz": tz,
                **({"min_gap_min": pu["min_gap_min"]} if "min_gap_min" in pu else {}), **({"hours": pu["hours"]} if pu.get("hours") else {}),
                **({"days": pu["days"]} if pu.get("days") else {}), **({"urgent": pu["urgent"]} if pu.get("urgent") else {})}
        if t_ == "rss": pollers.append({**base, "kind": "feed", "urls": src.get("urls") or [src["url"]],
                                        **{k: src[k] for k in ("match", "exclude", "source_match", "headers", "dedup_by") if src.get(k)}})
        elif t_ == "url": pollers.append({**base, "kind": "url", "url": src["url"],
                                          **({"pattern": src["pattern"]} if src.get("pattern") else {})})
        elif t_ == "json": pollers.append({**base, "kind": "json", "url": src["url"],
                                           **{k: src[k] for k in ("items_path", "id_field", "title_field", "match", "exclude", "value_path", "ref_path", "threshold_pct", "headers") if src.get(k) is not None}})
    tr = (c.get("monitor") or {}).get("trigger")
    trig = {**{k: v for k, v in tr.items() if v is not None}, "tz": (tr.get("tz") or tz)} if tr else None
    return {"tracker": c["slug"], "trigger": trig, "pollers": pollers}

def relay_live(mid):
    """v0.5.2: what Tail Slap holds now for this monitor: trigger state and per-poller liveness (last_poll, last_ok,
    last_ring, pending, err). Best effort: None (with why) without the admin key or relay URL, or on any error."""
    if not setup_push().get("relay_url"): return {"skipped": "no push.relay_url in _setup.json"}
    if not os.path.exists(os.path.join(ROOT, "_relay", "admin.key")) and not os.environ.get("RELAY_ADMIN_KEY_FILE"): return {"skipped": "no admin key file"}
    try:
        r = subprocess.run([sys.executable, RELAY_PY, "sched", "get", mid], capture_output=True, text=True, timeout=45)
        d = json.loads(r.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as e: return {"error": str(e)[:200]}
    if r.returncode or not d.get("exists"): return {"exists": bool(d.get("exists")), **({"error": d.get("error")} if d.get("error") else {})}
    return {"exists": True, "trigger_state": d.get("trigger_state"), "pollers": d.get("poller_live") or {},
            **({"note": "relay older than 0.5.2: no per-poller liveness; redeploy"} if "poller_live" not in d else {})}

def cmd_relay(a):
    c = cfg(a.slug); mid = (c.get("monitor") or {}).get("id")
    if not mid:
        if not monitor_enabled(c): mid = f"story_{a.slug}"
        else: die(f"{a.slug} has no monitor")
    sc = relay_sched(c)
    if a.action == "show": out({"slug": a.slug, "monitor_id": mid, "schedule": sc, "applied": c.get("relay_sched"), "live": relay_live(mid)}); return
    if a.action == "apply":
        if not (sc["trigger"] or sc["pollers"]): die(f"{a.slug} has nothing for Tail Slap: no monitor.trigger and no source with push. Use `relay {a.slug} off` to clear")
        ver_str = str(setup_push().get("version") or "").lstrip("v")
        vnum = tuple(int(x) for x in ver_str.split(".")) if ver_str and all(x.isdigit() for x in ver_str.split(".")) else None
        needs_102 = any(p_.get("urgent") or (p_.get("kind") == "feed" and (p_.get("headers") or p_.get("dedup_by"))) for p_ in sc["pollers"])
        if needs_102 and (vnum is None or vnum < (1, 0, 2)):
            cur_v = ver_str or "unknown (missing push.version in _setup.json)"
            die(f"Tail Slap {cur_v} does not support feed headers, dedup_by, or push.urgent (requires Tail Slap 1.0.2+); redeploy with `python3 {RELAY_PY} deploy` first")
        needs_100 = any(p_.get("kind") in ("url", "json") for p_ in sc["pollers"])
        if needs_100 and (vnum is None or vnum < (1, 0, 0)):
            cur_v = ver_str or "unknown (missing push.version in _setup.json)"
            die(f"Tail Slap {cur_v} does not support url/json push pollers (requires Tail Slap 1.0.0+); redeploy with `python3 {RELAY_PY} deploy` first")
        r = subprocess.run([sys.executable, RELAY_PY, "sched", "put", mid, "--file", "-"], input=json.dumps(sc), capture_output=True, text=True, timeout=60)
    else:
        r = subprocess.run([sys.executable, RELAY_PY, "sched", "rm", mid], capture_output=True, text=True, timeout=60)
    try: got = json.loads(r.stdout)
    except ValueError: got = {"raw": (r.stdout or r.stderr)[-300:]}
    if r.returncode: out({"ok": False, "slug": a.slug, **got}); sys.exit(1)
    rec = {"applied_at": now().isoformat(timespec="seconds"), "sha": sha(json.dumps(sc, sort_keys=True))[:12],
           "trigger": (sc["trigger"] or {}).get("hours"), "pollers": [x["name"] for x in sc["pollers"]]} if a.action == "apply" else None
    mutate(a.slug, lambda c_: c_.__setitem__("relay_sched", rec) if rec else c_.pop("relay_sched", None))
    log_line(a.slug, f"Tail Slap schedule {'applied: trigger ' + str(rec['trigger']) + ', pollers ' + (', '.join(rec['pollers']) or 'none') if rec else 'removed'}")
    out({"ok": True, "slug": a.slug, "monitor_id": mid, **got})

def cmd_selfcheck(a):
    kit = os.path.dirname(os.path.abspath(__file__))
    test = os.path.join(kit, "tests", "test_kit.py")
    if not os.path.exists(test): die(f"missing {test}; reinstall the kit")
    sys.exit(subprocess.run([sys.executable, test, "--quick"], env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}).returncode)

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    n = sp.add_parser("new"); n.add_argument("slug"); n.add_argument("--title", required=True)
    n.add_argument("--mode", choices=list(MODES), required=True)
    n.add_argument("--profile", choices=list(PROFILES), default="watch", help="watch (default), reading-list, or custom")
    n.add_argument("--monitor", action="store_true", help="opt into a Parallel monitor (stories are monitor-free by default)")
    n.add_argument("--no-monitor", action="store_true", help="deprecated no-op (stories are monitor-free by default)")
    n.add_argument("--retirement", choices=list(RETIRE_MODES), default="retire", help="retire (default) or unenroll (keep bot + history)")
    n.add_argument("--report-kind", choices=list(REPORT_KINDS), help="default report kind (e.g. reading-list on a custom bot)")
    n.add_argument("--interest-profile", help="path to interests.md (or 'default' for <story>/interests.md)")
    n.add_argument("--every-days", type=int); n.add_argument("--hour", type=int, default=8); n.add_argument("--minute", type=int, default=0); n.add_argument("--weekday", type=parse_weekday, help="mon..sun or 0-6, Monday=0")
    n.add_argument("--host", choices=["parent", "child"], default="parent", help="who runs the story: parent (Glimcastor, default) or child (its own story bot)")
    n.add_argument("--intake-text"); n.add_argument("--intake-url")
    n.add_argument("--affects", default="", help="optional one line: why this topic matters to the user (feeds 'why it matters')")
    n.set_defaults(f=cmd_new)
    x = sp.add_parser("set"); x.add_argument("slug"); x.add_argument("pairs", nargs="+"); x.set_defaults(f=cmd_set)
    e = sp.add_parser("events"); e.add_argument("slug"); e.add_argument("--limit", type=int, default=100); e.set_defaults(f=cmd_events)
    m = sp.add_parser("mark"); m.add_argument("slug"); m.add_argument("outcome", choices=list(OUTCOMES))
    m.add_argument("ids", nargs="+"); m.set_defaults(f=cmd_mark)
    b = sp.add_parser("budget"); b.add_argument("slug"); b.add_argument("kind", help="x | tl | alert | call:<name> (a call with `limits`)")
    b.add_argument("--use", type=int, default=0); b.add_argument("--event", help="event id: enforces the per-event cap (x: x_reads_per_event; call: limits.per_event)"); b.set_defaults(f=cmd_budget)
    r = sp.add_parser("report"); r.add_argument("slug"); r.add_argument("file"); r.add_argument("--kind", choices=list(REPORT_KINDS))
    r.add_argument("--shadow", action="store_true", help="adopted story in its parallel run: archive the draft, send nothing, stamp nothing")
    r.add_argument("--strict", action="store_true", help="refuse to archive if lint reports any problem (hard-floor problems always block)")
    r.add_argument("--allow-repeat", action="store_true", help="allow alert links already present in sent.jsonl (default: block duplicates)"); r.set_defaults(f=cmd_report)
    ad = sp.add_parser("adopt", help="adopt an existing bot (with --monitor ID or --no-monitor; never creates a monitor)")
    ad.add_argument("slug"); ad.add_argument("--monitor", help="existing Parallel monitor id (monitor_...); omit with --no-monitor")
    ad.add_argument("--no-monitor", action="store_true", help="enroll a monitor-free bot (e.g. a reading list or custom bot)")
    ad.add_argument("--profile", choices=list(PROFILES), help="watch | reading-list | custom")
    ad.add_argument("--retirement", choices=list(RETIRE_MODES), help="retire | unenroll (default unenroll for --no-monitor)")
    ad.add_argument("--interest-file", help="existing living interest profile path (e.g. <path>/interests.md)")
    ad.add_argument("--sent-file", help="existing per-bot sent.jsonl path (e.g. <path>/sent.jsonl)")
    ad.add_argument("--own-days", type=int, help="own sent-log dedup window in days (default 30 for reading-list, 3 for watch)")
    ad.add_argument("--read-from", action="append", help="opt-in cross-bot sent log to read: SLUG[:DAYS[:KIND1,KIND2]] (repeatable)")
    ad.add_argument("--agent-id", required=True); ad.add_argument("--agent-name", required=True)
    ad.add_argument("--title", required=True); ad.add_argument("--affects", default=""); ad.add_argument("--mode", choices=list(MODES), default="event")
    ad.add_argument("--every-days", type=int); ad.add_argument("--hour", type=int, default=8); ad.add_argument("--minute", type=int, default=0); ad.add_argument("--weekday", type=parse_weekday)
    ad.add_argument("--frequency", help="override the monitor's frequency as recorded (default: what Parallel reports)")
    ad.add_argument("--baseline", choices=["now", "none"], default="now", help="now (default): every event so far counts as seen; none: the first `events` call is the baseline")
    ad.add_argument("--baseline-from", help="the old bot's state/notes file to import into baseline.md")
    ad.add_argument("--old-routine", action="append", help="a pre-adoption routine to retire after the parallel run (repeatable)")
    ad.add_argument("--old-worker", help="the old Cloudflare Worker that wakes the bot today")
    ad.add_argument("--parallel-days", type=int, default=3, help="days to run in shadow next to the old setup (0 = cut over now)")
    ad.add_argument("--no-shadow", action="store_true", help="cut over at adoption (same as --parallel-days 0), when the owner said so")
    ad.add_argument("--trigger", help="local hours Tail Slap triggers a monitor run: '8', '8-20' or '7,9,11' (v0.5)")
    ad.add_argument("--trigger-days", help="days for --trigger: daily (default), weekdays, mon-fri, mon,wed,fri")
    ad.add_argument("--trigger-minute", type=int, default=0, help="minute past the hour for --trigger (default 0)")
    ad.add_argument("--ext", help="extensions JSON (inline, @file or -), validated"); ad.add_argument("--intake-text")
    ad.add_argument("--dry-run", action="store_true"); ad.set_defaults(f=cmd_adopt)
    co = sp.add_parser("cutover"); co.add_argument("slug"); co.add_argument("--yes", action="store_true"); co.set_defaults(f=cmd_cutover)
    rl = sp.add_parser("relay", help="the story's Tail Slap schedule (run triggers, push sources): show | apply | off")
    rl.add_argument("slug"); rl.add_argument("action", choices=["show", "apply", "off"]); rl.set_defaults(f=cmd_relay)
    ex = sp.add_parser("ext", help="the story's extensions: show | validate | set | add | rm | schema")
    ex.add_argument("slug"); ex.add_argument("action", choices=["show", "validate", "set", "add", "rm", "schema"]); ex.add_argument("args", nargs="*")
    ex.add_argument("--file", help="JSON file (or - for stdin) for set/validate"); ex.set_defaults(f=cmd_ext)
    so = sp.add_parser("source", help="extra sources: run | record | list")
    so.add_argument("action", choices=["run", "record", "list"]); so.add_argument("slug"); so.add_argument("args", nargs="*")
    so.add_argument("--name", action="append", help="run only named source(s); repeatable or comma-separated"); so.add_argument("--force", action="store_true", help="ignore cadence and active hours")
    so.add_argument("--dry-run", action="store_true", help="for `source run`: fetch and preview items without writing state.json")
    so.add_argument("--empty", action="store_true", help="for `source record`: record a clean empty run (resets errors)")
    so.add_argument("--error", help="for `source record`: record a source fetch error (triggers orphan alert at 3)"); so.set_defaults(f=cmd_source)
    hr = sp.add_parser("hours", help="active hours: show | set | off | apply")
    hr.add_argument("slug"); hr.add_argument("action", choices=["show", "set", "off", "apply"]); hr.add_argument("--window", help="HH:MM-HH:MM, e.g. 07:00-23:00")
    hr.add_argument("--tz"); hr.add_argument("--days", help="mon-fri, weekdays, mon,wed,fri or daily"); hr.add_argument("--quiet", choices=["hold", "send"])
    hr.add_argument("--night-frequency", help="monitor cadence outside the window (e.g. 12h), or none"); hr.add_argument("--dry-run", action="store_true")
    hr.set_defaults(f=cmd_hours)
    dg = sp.add_parser("digest"); dg.add_argument("slug"); dg.set_defaults(f=cmd_digest)
    du = sp.add_parser("due"); du.add_argument("--slug", action="append"); du.add_argument("--host", choices=["parent", "child"]); du.set_defaults(f=cmd_due)
    ls = sp.add_parser("list"); ls.add_argument("--host", choices=["parent", "child"]); ls.add_argument("--active", action="store_true", help="hide retired/deleted stories"); ls.set_defaults(f=cmd_list)
    su = sp.add_parser("setup", help="ensure _setup.json and install_id exist; optionally record an onboarding step")
    su.add_argument("--step", choices=list(SETUP_STEPS)); su.add_argument("--status", choices=["ok", "skip", "fail"], default="ok")
    su.add_argument("--note"); su.add_argument("--tz", help="record owner timezone (e.g. America/New_York)"); su.set_defaults(f=cmd_setup)
    sn = sp.add_parser("sent", help="per-bot sent log and opt-in cross-bot dedup: check | record | list")
    sn.add_argument("slug"); sn.add_argument("action", choices=["check", "record", "list"]); sn.add_argument("urls", nargs="*")
    sn.add_argument("--file", help="markdown or JSON file (or - for stdin)"); sn.add_argument("--days", type=float)
    sn.add_argument("--kind", choices=list(REPORT_KINDS)); sn.add_argument("--topic"); sn.set_defaults(f=cmd_sent)
    ip = sp.add_parser("interests", help="living interest profile: show | feedback | update")
    ip.add_argument("slug"); ip.add_argument("action", choices=["show", "feedback", "update"])
    ip.add_argument("--init", action="store_true", help="with `show`: create starter interests.md if missing")
    ip.add_argument("--more", action="append"); ip.add_argument("--less", action="append"); ip.add_argument("--note", action="append")
    ip.add_argument("--file", help="with `update`: new markdown file (or - for stdin); preserves ## Owner feedback"); ip.set_defaults(f=cmd_interests)
    ej = sp.add_parser("eject", help="move a story to custom (ejected) profile while keeping the 5 core fleet obligations")
    ej.add_argument("slug"); ej.add_argument("--yes", action="store_true"); ej.add_argument("--no-monitor", action="store_true")
    ej.add_argument("--keep-format", action="store_true", help="keep existing report format instead of switching to neutral custom kind")
    ej.add_argument("--retirement", choices=list(RETIRE_MODES)); ej.set_defaults(f=cmd_eject)
    br = sp.add_parser("brief"); br.add_argument("slug"); br.set_defaults(f=cmd_brief)
    wd = sp.add_parser("winddown"); wd.add_argument("--slug", action="append"); wd.add_argument("--all", action="store_true")
    wd.add_argument("--dry-run", action="store_true"); wd.add_argument("--yes", action="store_true"); wd.add_argument("--keep-routes", action="store_true")
    wd.set_defaults(f=cmd_winddown)
    orp = sp.add_parser("orphans"); orp.add_argument("--cancel", nargs="+", metavar="MONITOR_ID", help="cancel these orphan monitors (must be listed by orphans)")
    orp.add_argument("--yes", action="store_true"); orp.set_defaults(f=cmd_orphans)
    g = sp.add_parser("gate", help="first step of every routine run: should it run, skip or delete itself?")
    g.add_argument("slug", nargs="?"); g.add_argument("--host", choices=["parent"]); g.add_argument("--agent", help="this bot's name; a story now owned by another bot stops")
    g.add_argument("--kind", help="the routine's kind (sweep, digest, push, or custom kind on reading-list/custom stories)")
    g.set_defaults(f=cmd_gate)
    rt = sp.add_parser("routine"); rt.add_argument("args", nargs="+", metavar="SLUG KIND", help="SLUG KIND, or just KIND with --host parent. KIND: sweep | digest | push (or custom kind on reading-list/custom)")
    rt.add_argument("--host", choices=["parent"], help="Glimcastor's shared routines: apply to every hosted story that records this kind")
    rt.add_argument("--id", help="the routine's id (records it active; with a state flag, names which routine)")
    rg = rt.add_mutually_exclusive_group(); rg.add_argument("--paused", action="store_true")
    rg.add_argument("--pending-delete", action="store_true", help="couldn't delete it on this turn; left running so its gate (exit 5) deletes it on its next run")
    rg.add_argument("--gone", action="store_true")
    rt.set_defaults(f=cmd_routine)
    rd = sp.add_parser("retired"); rd.add_argument("slug"); rd.add_argument("--by", help="the story bot's name")
    rd.add_argument("--bot-deleted", action="store_true", help="Glimcastor: the owner deleted the story bot (its routines went with it)"); rd.set_defaults(f=cmd_retired)
    sa = sp.add_parser("stale"); sa.add_argument("slug"); sa.add_argument("action", choices=["open", "close", "status"])
    sa.add_argument("note", nargs="?", default=""); sa.set_defaults(f=cmd_stale)
    o = sp.add_parser("opened"); o.add_argument("slug"); o.add_argument("urls", nargs="+"); o.set_defaults(f=cmd_opened)
    xf = sp.add_parser("xfilter"); xf.add_argument("slug"); xf.add_argument("files", nargs="+"); xf.add_argument("--query", default="ev")
    xf.add_argument("--kw", help="override keywords (regex), e.g. the event's entities for a timeline check"); xf.set_defaults(f=cmd_xfilter)
    xa = sp.add_parser("xargs"); xa.add_argument("slug"); xa.add_argument("--query", default="ev"); xa.set_defaults(f=cmd_xargs)
    li = sp.add_parser("lint"); li.add_argument("slug"); li.add_argument("file", help="the report draft (markdown) you are about to send")
    li.add_argument("--kind", choices=list(REPORT_KINDS), help="default: from extensions.report.kind / profile / first line"); li.set_defaults(f=cmd_lint)
    s = sp.add_parser("status"); s.add_argument("slug"); s.add_argument("value", nargs="?", choices=["active", "paused", "deleted"], help="omit to just read the status")
    s.add_argument("--reopen", action="store_true", help="bring a retired (deleted) story back; clears its retirement record"); s.set_defaults(f=cmd_status)
    pl = sp.add_parser("pushlog", help="append one line to _push_log.jsonl from a Tail Slap body (stdin or --body)")
    pl.add_argument("--body", help="the webhook body JSON (default: stdin)"); pl.add_argument("--webhook-id", help="the wake's webhook/event id, if the routine gives one")
    pl.set_defaults(f=cmd_pushlog)
    rl = sp.add_parser("runlog"); rl.add_argument("slug"); rl.add_argument("--kind", required=True); rl.add_argument("--count", action="append", metavar="NAME=N")
    rl.add_argument("--result", help="quiet (default when no alert count), sent, shadow ..."); rl.add_argument("--note"); rl.set_defaults(f=cmd_runlog)
    l = sp.add_parser("log"); l.add_argument("slug"); l.add_argument("text"); l.set_defaults(f=cmd_log)
    hk = sp.add_parser("hook"); hk.add_argument("slug"); hk.add_argument("--url"); hk.add_argument("--off", action="store_true", help="remove the webhook (relay teardown)"); hk.set_defaults(f=cmd_hook)
    sp.add_parser("selfcheck").set_defaults(f=cmd_selfcheck)
    GATE["on"] = sys.argv[1:2] == ["gate"]
    if GATE["on"]:   # the gate answers 0, 3 or 5 and nothing else, even for bad flags or a crash
        sp.choices["gate"].error = ap.error = lambda msg: gate_skip(f"bad gate arguments: {msg}", "usage")
    try:
        a = ap.parse_args()
        if GATE["on"]: GATE["slug"], GATE["agent"] = a.slug, a.agent
        a.f(a)
    except Corrupt as e: die(str(e))
    except (KeyboardInterrupt, SystemExit): raise
    except Exception as e:
        if GATE["on"]: gate_skip(f"{e.__class__.__name__}: {e}")
        raise

if __name__ == "__main__":
    main()
