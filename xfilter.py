#!/usr/bin/env python3
"""Filter X search/timeline tool-result files for trackers. Read-only, no network.

usage: xfilter.py RESULT_FILE [RESULT_FILE ...] [--state STATE.json --query NAME] [--kw REGEX] [--min-likes N]
                  [--min-followers N] [--keep h1,h2,...] [--tz ZONE] [--max-chars 240] [--no-commit]

RESULT_FILE: the file a CallDynamicTool call wrote with write_to_file=true (search_posts_all / get_users_timeline).
  If the tool output was cut ('[... bytes omitted ... Full text: <path> ...]'), the full file named there is read instead.
Prints one line per NEW post that passes the filters:
  YYYY-MM-DD HH:MM TZ @user (followers) likes id | text | first urls
A post passes if author is in --keep, OR (matches --kw if given AND likes>=--min-likes AND followers>=--min-followers
 where either threshold met is enough when both are given: likes>=min-likes OR followers>=min-followers).
--state/--query: JSON file with {"since_id": {query: newest_id}, "seen": [post ids]}; posts already in "seen" are skipped;
  newest_id and new ids are recorded (cap 600) unless --no-commit. Next search for that query: pass since_id (not start_time).
Always prints a final line: META query=<name> newest_id=<id> posts=<n> new=<n> shown=<n>
"""
import json, sys, re, argparse, os, fcntl, contextlib, time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

def resolve_tz(name=None):
    for cand in (name, os.environ.get("TRACKER_TZ"), os.environ.get("TZ"), "UTC"):
        if cand:
            try: return ZoneInfo(cand)
            except Exception:
                if cand == name: raise SystemExit(f"unknown time zone {cand!r}")
    return timezone.utc

@contextlib.contextmanager
def state_lock(state_path, timeout=30):
    if not state_path:
        yield; return
    d = os.path.dirname(os.path.abspath(state_path))
    if d: os.makedirs(d, exist_ok=True)
    fd = os.open(state_path + ".lock", os.O_CREAT | os.O_RDWR, 0o644)
    try:
        t0 = time.time()
        while True:
            try: fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB); break
            except BlockingIOError:
                if time.time() - t0 > timeout: raise SystemExit(f"xfilter state lock held for {timeout}s")
                time.sleep(0.05)
        yield
    finally: os.close(fd)

def load(fn):
    s = open(fn).read()
    m = re.search(r"Full text: (/[^\s]+\.txt)", s)
    if m and "omitted" in s and os.path.exists(m.group(1)):
        s = open(m.group(1)).read()
    try:
        return json.loads(s)
    except ValueError:
        pass
    m2 = re.search(r'\{\s*"', s)
    if not m2:
        raise SystemExit(f"no JSON in {fn}: {s[:200]!r}")
    d, _ = json.JSONDecoder(strict=False).raw_decode(s[m2.start():])
    return d

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    ap.add_argument("--state"); ap.add_argument("--query", default="q")
    ap.add_argument("--kw"); ap.add_argument("--min-likes", type=int); ap.add_argument("--min-followers", type=int)
    ap.add_argument("--keep", default=""); ap.add_argument("--tz"); ap.add_argument("--max-chars", type=int, default=240)
    ap.add_argument("--no-commit", action="store_true")
    a = ap.parse_args()
    tz = resolve_tz(a.tz)
    keep = {h.strip().lstrip("@").lower() for h in a.keep.split(",") if h.strip().lstrip("@")}
    kw = re.compile(a.kw, re.I) if a.kw else None
    st = {"since_id": {}, "seen": []}
    with state_lock(a.state):
        if a.state and os.path.exists(a.state):
            st = json.load(open(a.state)); st.setdefault("since_id", {}); st.setdefault("seen", [])
        seen = set(st["seen"]); newest = 0; total = new = shown = 0; ids = []; errors_seen = 0
        for fn in a.files:
            d = load(fn)
            if (d.get("errors") and not d.get("data")) or (isinstance(d.get("status"), int) and d["status"] >= 400 and "data" not in d):
                print("ERRORS", json.dumps(d.get("errors") or d)[:300])
                errors_seen += 1
            users = {u["id"]: u for u in d.get("includes", {}).get("users", [])}
            for p in d.get("data", []):
                total += 1; pid = p["id"]; newest = max(newest, int(pid))
                if pid in seen: continue
                seen.add(pid); new += 1; ids.append(pid)
                u = users.get(p.get("author_id"), {}); un = u.get("username", "?"); fol = (u.get("public_metrics") or {}).get("followers_count", 0)
                lk = (p.get("public_metrics") or {}).get("like_count", 0)
                text = ((p.get("note_tweet") or {}).get("text") or p.get("text", "")).replace("\n", " ")
                ok = un.lower() in keep
                if not ok:
                    ok = True
                    if kw and not kw.search(text): ok = False
                    if ok and (a.min_likes is not None or a.min_followers is not None):
                        ok = (a.min_likes is not None and lk >= a.min_likes) or (a.min_followers is not None and fol >= a.min_followers)
                if not ok: continue
                shown += 1
                t = datetime.fromisoformat(p["created_at"].replace("Z", "+00:00")).astimezone(tz).strftime("%Y-%m-%d %H:%M %Z")
                urls = [e.get("expanded_url") for e in (p.get("entities") or {}).get("urls", []) if e.get("expanded_url") and "/photo/" not in e["expanded_url"] and "/video/" not in e["expanded_url"] and "twitter.com" not in e["expanded_url"] and "x.com/" not in e["expanded_url"]]
                print(f"{t} @{un} ({fol}) {lk}\u2665 {pid} | {text[:a.max_chars]}" + (f" | {' '.join(urls[:2])}" if urls else ""))
        if a.state and not a.no_commit:
            if newest: st["since_id"][a.query] = str(max(newest, int(st["since_id"].get(a.query, 0) or 0)))
            st["seen"] = (st["seen"] + ids)[-600:]
            tmp = f"{a.state}.tmp.{os.getpid()}"
            with open(tmp, "w") as f:
                json.dump(st, f); f.flush(); os.fsync(f.fileno())
            os.replace(tmp, a.state)
        print(f"META query={a.query} newest_id={newest or st['since_id'].get(a.query)} posts={total} new={new} shown={shown}" + (f" errors={errors_seen}" if errors_seen else ""))
        if errors_seen > 0 and total == 0:
            sys.exit(4)

if __name__ == "__main__":
    main()
