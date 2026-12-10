#!/usr/bin/env python3
"""Deploy, configure, check and remove Tail Slap (the real-time Cloudflare relay) on the user's own account. Stdlib only.

usage: relay.py <command> [options]
  doctor                     auth mode, proves the credentials can reach the account, workers.dev subdomain, node/npm;
                             JSON, exit 0 only when deployable. Wrong-account tokens fail and list the accounts they see.
  subdomain NAME             register NAME.workers.dev (API token only; one-time per account)
  deploy [--name N] [--poller-only | --full] [--skip-install]
                             copy the relay into the deploy dir, npm install, run tests, ensure KV, write
                             wrangler.jsonc, wrangler deploy; prints {"url": ...}
  secrets [--name N] [--routine-id ID] [--routine-url URL] [--only NAME]
                             put PARALLEL_WEBHOOK_SECRET (required), PARALLEL_API_KEY (when set: v0.5 run triggers and the
                             x_profiles poller) and, when given, the default route
                             ROUTINE_WEBHOOK_URL + ROUTINE_SENDER_KEY into the Worker via stdin; prints names only.
                             With --routine-id the sender key is read from $ROUTINE_WEBHOOK_SECRET_<id>. Without a default
                             route, run admin-key first (route mode).
  admin-key [--name N] [--rotate]
                             route mode: create the admin key (0600 file, $RELAY_ADMIN_KEY_FILE, default
                             $TRACKERS_DIR/_relay/admin.key) and put it into the Worker as RELAY_ADMIN_KEY. Reuses an
                             existing file unless --rotate. Needs Cloudflare access. Never prints the key.
  route add MONITOR_ID --routine-url URL --tracker SLUG [--routine-id ID] [--agent NAME] [--wait S] [--relay URL]
  route rm|get|ping MONITOR_ID [--relay URL]      route ls [--relay URL] (eventually consistent, ~60s)
                             manage one monitor's route with the admin key file; no Cloudflare token. The sender key
                             comes from $ROUTINE_WEBHOOK_SECRET_<id> (the calling bot's own routine). ID is that suffix
                             (a 12-character short id), NOT the routine's name and not the UUID a webhook URL may end in.
                             List the suffixes: env | grep -o '^ROUTINE_WEBHOOK_SECRET_[A-Za-z0-9]*' | cut -d_ -f4-
                             (names only, never values). Optional when the URL's last path part matches one, or when the
                             shell has exactly one such var (several and no match: an error that lists the suffixes). add polls up to 60s (--wait) until the route is visible, since KV reads lag; get polls
                             the same way when the route is missing (--wait 0 = once); ping retries with backoff
                             (--tries 3) and the Worker waits up to 20s for a cold routine. Relay URL default:
                             push.relay_url in _setup.json.
  sched put|get|rm MONITOR_ID [--file F|-] [--relay URL]
                             v0.5: a monitor's run trigger and push pollers in Tail Slap (admin key; no Cloudflare token).
                             put reads the JSON schedule {tracker, trigger, pollers} from --file (or stdin). The kit builds
                             it from tracker.json: `tracker.py relay SLUG apply`.
  items MONITOR_ID --source NAME [--clear] [--relay URL]
                             x_profiles candidates the relay stored for this monitor (untrusted post text), then clear
  old-worker show|pause|resume NAME [--backup F] [--yes]
                             a pre-kit per-story Worker's cron schedule (API token). pause = PUT schedules [] after saving
                             them to --backup (default $TRACKERS_DIR/_relay/old-workers/NAME.schedules.json); resume puts
                             the backup back. Never deletes the Worker (delete it in the dashboard once the story is cut over).
  health [URL] [--wait N] [--public] [--rescan]
                             authenticated admin health (default) or minimal public GET /health; exit 0 only when ok
  probe URL                  signed fake monitor.event.detected for tracker "probe"; exit 0 when forwarded
  forget URL MONITOR_ID      signed relay.forget: stop heartbeat checks for a cancelled monitor
  bundle OUT                 single-file ESM bundle (for the Cloudflare-connector deploy path)
  teardown [--name N] --yes  delete the Worker, its KV namespace and the admin key file, then re-list to prove
                             nothing is left (verified_zero)

Worker name: --name, else $RELAY_NAME, else push.worker in $TRACKERS_DIR/_setup.json (so installs made when the default
was "tracker-relay" keep working), else "tail-slap".
Auth (wrangler reads these; nothing is printed): CLOUDFLARE_API_TOKEN + CLOUDFLARE_ACCOUNT_ID env vars (preferred),
or an existing `wrangler login`. Env: RELAY_DEPLOY_DIR (default /workspace/trackers/relay-deploy),
RELAY_WRANGLER (wrangler command override, for tests), CLOUDFLARE_ACCOUNT_ID.
"""
import argparse, json, os, re, shutil, subprocess, sys, time, urllib.parse, urllib.request, urllib.error

KIT_RELAY = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.dirname(KIT_RELAY)
DEPLOY = os.environ.get("RELAY_DEPLOY_DIR", "/workspace/trackers/relay-deploy")
SECRETS = ["PARALLEL_WEBHOOK_SECRET", "ROUTINE_WEBHOOK_URL", "ROUTINE_SENDER_KEY"]
TRACKERS = os.environ.get("TRACKERS_DIR", "/workspace/trackers")
def admin_key_file(): return os.environ.get("RELAY_ADMIN_KEY_FILE", os.path.join(TRACKERS, "_relay", "admin.key"))
API = os.environ.get("RELAY_CF_API", "https://api.cloudflare.com/client/v4")  # override is for tests
DEFAULT_NAME = "tail-slap"

def die(msg, code=1): print(json.dumps({"ok": False, "error": msg})); sys.exit(code)
def out(obj): print(json.dumps(obj, indent=1))

def worker_name(arg):
    if arg: return arg
    if os.environ.get("RELAY_NAME"): return os.environ["RELAY_NAME"]
    try:
        with open(os.path.join(TRACKERS, "_setup.json")) as f:
            w = (json.load(f).get("push") or {}).get("worker")
        if w: return w
    except (OSError, ValueError): pass
    return DEFAULT_NAME

def wrangler_cmd():
    o = os.environ.get("RELAY_WRANGLER")
    if o: return o.split()
    local = os.path.join(DEPLOY, "node_modules", ".bin", "wrangler")
    return [local] if os.path.exists(local) else ["npx", "-y", "wrangler@4.161.0"]

def wr(args, stdin=None, check=True, cwd=None):
    env = {**os.environ, "WRANGLER_SEND_METRICS": "false", "CI": "1"}
    r = subprocess.run(wrangler_cmd() + args, input=stdin, capture_output=True, text=True, cwd=cwd or (DEPLOY if os.path.isdir(DEPLOY) else None), env=env)
    if check and r.returncode != 0:
        tail = scrub((r.stderr or r.stdout)[-1500:])
        die(f"wrangler {' '.join(args[:3])} failed: {tail}")
    return r

def scrub(s):  # never echo anything token-shaped
    s = re.sub(r"\b(whsec|rk|sk|pk)_[A-Za-z0-9+/=_-]{8,}", "<redacted>", str(s or ""))
    s = re.sub(r"(?i)\bBearer\s+\S+", "Bearer <redacted>", s)
    return re.sub(r"[A-Za-z0-9_\-]{36,}", "<redacted>", s)

def pinned_account():
    """v0.6.0/v0.6.1 (H3): pinned push.account_id from _setup.json, or None if not pinned yet. Refuses corrupt JSON."""
    p_ = os.path.join(TRACKERS, "_setup.json")
    try:
        with open(p_) as f:
            a = (json.load(f).get("push") or {}).get("account_id")
        return str(a) if a else None
    except FileNotFoundError: return None
    except ValueError as e: die(f"{p_} is malformed JSON ({e}); fix it before running Cloudflare commands")
    except OSError: return None

def _origin(u):
    p_ = urllib.parse.urlsplit(str(u or "").strip())
    return (p_.scheme.lower(), p_.netloc.lower())

def _configured_relay_origin():
    try:
        with open(os.path.join(TRACKERS, "_setup.json")) as h:
            u = (json.load(h).get("push") or {}).get("relay_url")
        return _origin(u) if u else None
    except (OSError, ValueError): return None

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl): return None

def audit_log(op, **fields):
    """v0.6.0 (H9): structured audit trail for destructive/stateful Cloudflare operations; never logs secrets."""
    try:
        d = os.path.join(TRACKERS, "_relay"); os.makedirs(d, mode=0o700, exist_ok=True)
        row = {"at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "op": op}
        for k, v in fields.items():
            row[k] = scrub(v) if isinstance(v, str) else v
        with open(os.path.join(d, "audit.jsonl"), "a") as h:
            h.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError: pass

def api(method, path, body=None):
    tok = os.environ.get("CLOUDFLARE_API_TOKEN")
    if not tok: return None
    req = urllib.request.Request(API + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"authorization": "Bearer " + tok, "content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r: return json.loads(r.read())
    except urllib.error.HTTPError as e:
        try: return json.loads(e.read())
        except Exception: return {"success": False, "errors": [{"code": e.code, "message": f"HTTP {e.code}"}]}

def find_account():
    """(account_id, error). CLOUDFLARE_ACCOUNT_ID wins (proved separately); else the single account the token or
    wrangler login can see."""
    a = os.environ.get("CLOUDFLARE_ACCOUNT_ID")
    if a: return a, None
    if os.environ.get("CLOUDFLARE_API_TOKEN"):
        accts = visible_accounts()
        if accts and len(accts) == 1: return accts[0]["id"], None
        if accts: return None, "set CLOUDFLARE_ACCOUNT_ID: the token sees " + ", ".join(f"{x['name']} ({x['id']})" for x in accts)
        return None, "the token cannot list accounts; set CLOUDFLARE_ACCOUNT_ID to the relay account's id"
    r = wr(["whoami"], check=False)
    ids = sorted(set(re.findall(r"\b[0-9a-f]{32}\b", r.stdout)))
    if len(ids) == 1: return ids[0], None
    if ids: return None, f"set CLOUDFLARE_ACCOUNT_ID: {len(ids)} accounts visible, pick the one for the relay"
    return None, "not logged in to Cloudflare: provide CLOUDFLARE_API_TOKEN (secret card) or a wrangler login"

def visible_accounts():
    """[{name,id}] the API token can see, or None when there is no token / the call failed."""
    r = api("GET", "/accounts?per_page=50")
    if not (r and r.get("success")): return None
    return [{"name": x.get("name"), "id": x.get("id")} for x in r.get("result", [])]

def prove_account(aid):
    """With an API token: the token must be able to read account `aid`. Returns an error string or None."""
    if not os.environ.get("CLOUDFLARE_API_TOKEN"): return None
    accts = visible_accounts()
    if accts is None:
        one = api("GET", f"/accounts/{aid}")
        if one and one.get("success"): return None  # token can't list accounts but can read this one
        return f"token cannot read account {aid}: " + json.dumps((one or {}).get("errors", [])) + ". Check the token's Account Resources."
    if any(x["id"] == aid for x in accts): return None
    names = ", ".join(f"{x['name']} ({x['id']})" for x in accts) or "none"
    return (f"the API token cannot reach account {aid}. Accounts this token can see: {names}. "
            "Create the token again and under Account Resources pick the exact account for the relay, then send it through a new card.")

def account_id():
    a, err = find_account()
    if err: die(err)
    pin = pinned_account()
    if pin and pin != a:
        die(f"account mismatch: _setup.json pins push.account_id={pin}, refusing to touch account {a}. "
            "Check your Cloudflare token or update push.account_id explicitly before proceeding.")
    err = prove_account(a)
    if err: die(err)
    os.environ["CLOUDFLARE_ACCOUNT_ID"] = a  # wrangler then never prompts for an account
    return a

def cmd_doctor(a):
    res = {"ok": False, "auth": None, "account_id": None, "account_name": None, "subdomain": None, "node": shutil.which("node") is not None, "npm": shutil.which("npm") is not None}
    if os.environ.get("CLOUDFLARE_API_TOKEN"):
        v = api("GET", "/user/tokens/verify")
        aid = os.environ.get("CLOUDFLARE_ACCOUNT_ID")
        if not (v and v.get("success")) and aid: v = api("GET", f"/accounts/{aid}/tokens/verify")  # account-owned token
        res["auth"] = "api_token" if v and v.get("success") and v["result"].get("status") == "active" else "api_token_invalid"
        if res["auth"] == "api_token_invalid": res["error"] = "token rejected by Cloudflare: " + json.dumps((v or {}).get("errors", []))
    else:
        r = wr(["whoami"], check=False)
        res["auth"] = "wrangler_login" if "You are logged in" in r.stdout else "none"
    if res["auth"] in ("api_token", "wrangler_login"):
        res["account_id"], err = find_account()
        if err: res["error"] = err; res["account_id"] = None
        elif res["auth"] == "api_token":
            err = prove_account(res["account_id"])
            if err: res["error"] = err; res["account_id"] = None; res["accounts_visible"] = visible_accounts()
            else: res["account_name"] = next((x["name"] for x in visible_accounts() or [] if x["id"] == res["account_id"]), None)
        elif os.environ.get("CLOUDFLARE_ACCOUNT_ID"):  # wrangler login: the id must be one whoami lists
            seen = set(re.findall(r"\b[0-9a-f]{32}\b", wr(["whoami"], check=False).stdout))
            if seen and res["account_id"] not in seen:
                res["error"] = f"the wrangler login cannot reach account {res['account_id']}; it sees: " + ", ".join(sorted(seen)); res["account_id"] = None
    pin = pinned_account()
    if res["account_id"] and pin and pin != res["account_id"]:
        res["pinned_account_id"] = pin
        res["error"] = f"account mismatch: _setup.json pins push.account_id={pin}, resolved {res['account_id']}"
        res["account_id"] = None
    if res["account_id"] and os.environ.get("CLOUDFLARE_API_TOKEN"):
        s = api("GET", f"/accounts/{res['account_id']}/workers/subdomain")
        if s and s.get("success"): res["subdomain"] = s["result"].get("subdomain")
        elif s: res["subdomain_error"] = json.dumps(s.get("errors", []))
    res["ok"] = res["auth"] in ("api_token", "wrangler_login") and bool(res["account_id"]) and res["node"] and res["npm"]
    if res["auth"] == "api_token" and res["account_id"] and not res["subdomain"]:
        res["next"] = "no workers.dev subdomain yet: relay.py subdomain <name>"
    out(res); sys.exit(0 if res["ok"] else 1)

def cmd_subdomain(a):
    if not os.environ.get("CLOUDFLARE_API_TOKEN"): die("needs CLOUDFLARE_API_TOKEN; with a wrangler login, pick the subdomain in the dashboard (Workers & Pages) instead")
    aid = account_id(); r = api("PUT", f"/accounts/{aid}/workers/subdomain", {"subdomain": a.name})
    if not r.get("success"): die("subdomain not set: " + json.dumps(r.get("errors", [])))
    out({"ok": True, "subdomain": r["result"]["subdomain"]})

def ensure_kv(title):
    lst = json.loads(wr(["kv", "namespace", "list"]).stdout or "[]")
    hit = [n for n in lst if n.get("title") in (title, f"{title}")]
    if hit: return hit[0]["id"], False
    wr(["kv", "namespace", "create", title])
    lst = json.loads(wr(["kv", "namespace", "list"]).stdout or "[]")
    hit = [n for n in lst if n.get("title") == title]
    if not hit: die(f"KV namespace {title} not found after create")
    return hit[0]["id"], True

def strip_jsonc(s): return re.sub(r"^\s*//.*$", "", s, flags=re.M)

def saved_relay_mode(name):
    p_ = os.path.join(TRACKERS, "_setup.json")
    try:
        push = (json.load(open(p_)).get("push") or {}) if os.path.exists(p_) else {}
    except (OSError, ValueError):
        return "full"
    if isinstance(push, dict) and (push.get("worker") or DEFAULT_NAME) == name and push.get("mode") == "poller-only":
        return "poller-only"
    return "full"

def cmd_deploy(a):
    a.name = worker_name(a.name); aid = account_id()
    if getattr(a, "poller_only", False) and getattr(a, "full", False):
        die("cannot pass both --poller-only and --full")
    mode = "poller-only" if getattr(a, "poller_only", False) else ("full" if getattr(a, "full", False) else saved_relay_mode(a.name))
    os.makedirs(DEPLOY, exist_ok=True)
    for sub in ("src", "test"):
        shutil.rmtree(os.path.join(DEPLOY, sub), ignore_errors=True)
        shutil.copytree(os.path.join(KIT_RELAY, sub), os.path.join(DEPLOY, sub))
    shutil.copy(os.path.join(KIT_RELAY, "package.json"), DEPLOY)
    if not a.skip_install:
        r = subprocess.run(["npm", "install", "--no-audit", "--no-fund", "--loglevel=error"], cwd=DEPLOY, capture_output=True, text=True)
        if r.returncode: die("npm install failed: " + scrub(r.stderr[-800:]))
        t = subprocess.run(["node", "test/run.mjs"], cwd=DEPLOY, capture_output=True, text=True)
        if t.returncode: die("relay tests failed: " + t.stdout[-800:] + t.stderr[-400:])
    kv_id, created = ensure_kv(f"{a.name}-dedup")
    cfg = json.loads(strip_jsonc(open(os.path.join(KIT_RELAY, "wrangler.jsonc.example")).read()))
    cfg.update({"name": a.name, "account_id": aid}); cfg["kv_namespaces"][0]["id"] = kv_id
    cfg.setdefault("vars", {})["RELAY_MODE"] = mode
    with open(os.path.join(DEPLOY, "wrangler.jsonc"), "w") as f: json.dump(cfg, f, indent=1)
    r = wr(["deploy"], check=False, cwd=DEPLOY)
    txt = r.stdout + r.stderr
    if r.returncode:
        if "workers.dev" in txt and "subdomain" in txt.lower():
            die("this account has no workers.dev subdomain yet: run `relay.py subdomain <name>` (API token) or pick one in the dashboard under Workers & Pages, then deploy again")
        die("wrangler deploy failed: " + scrub(txt[-1500:]))
    m = re.search(r"https://[a-z0-9\-\.]+\.workers\.dev", txt)
    url = (m.group(0) + "/") if m else None
    rv = relay_version(); rec = record_deploy(a.name, rv, aid, url, mode=mode)
    audit_log("deploy", worker=a.name, account_id=aid, kv_id=kv_id, relay_version=rv, url=url, mode=mode)
    out({"ok": True, "name": a.name, "url": url, "account_id": aid, "kv_id": kv_id, "kv_created": created, "mode": mode,
         "deploy_dir": DEPLOY, "cron": cfg["triggers"]["crons"], "relay_version": rv, **({"setup_updated": rec} if rec else {})})

def relay_version():
    try: return open(os.path.join(KIT_RELAY, "src", "relay.ts")).read().split('RELAY_VERSION = "', 1)[1].split('"', 1)[0]
    except (OSError, IndexError): return None

def record_deploy(name, version, aid=None, url=None, mode=None):
    """v0.5.2/v0.6.1/v0.7.0: keep push.version, push.mode, pinned push.account_id, and fresh push.relay_url in _setup.json under _global.lock."""
    if not version: return None
    import fcntl
    p_ = os.path.join(TRACKERS, "_setup.json")
    os.makedirs(TRACKERS, exist_ok=True)
    with open(os.path.join(TRACKERS, "_global.lock"), "a+") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        try:
            if os.path.exists(p_):
                try:
                    with open(p_) as h: s = json.load(h)
                except ValueError as e: die(f"{p_} is malformed JSON ({e}); fix it before updating deploy metadata")
                except OSError: return None
                push = s.get("push")
                if isinstance(push, dict):
                    if push.get("worker") and push["worker"] != name: return None
                    push["worker"] = name
                else:
                    push = {"worker": name}; s["push"] = push
            else:
                s = {"push": {"worker": name}}; push = s["push"]
            push["ok"] = True; push["status"] = "ok"
            if push.get("note") in ("skipped", "torn down"): push.pop("note", None)
            push["version"] = version; push["deployed_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
            if aid: push["account_id"] = aid
            if url and not push.get("relay_url"): push["relay_url"] = url
            if mode: push["mode"] = mode
            tmp = p_ + ".tmp"
            with open(tmp, "w") as h: json.dump(s, h, indent=1)
            os.replace(tmp, p_)
            return {"push.version": version, **({"push.mode": mode} if mode else {}), **({"push.account_id": aid} if aid else {}), **({"push.relay_url": push["relay_url"]} if push.get("relay_url") == url and url else {})}
        finally:
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)

def clear_deploy(name):
    """After verified teardown, clear active push relay fields in _setup.json while preserving account_id."""
    import fcntl
    p_ = os.path.join(TRACKERS, "_setup.json")
    if not os.path.exists(p_): return False
    with open(os.path.join(TRACKERS, "_global.lock"), "a+") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        try:
            try:
                with open(p_) as h: s = json.load(h)
            except (OSError, ValueError): return False
            push = s.get("push")
            if not isinstance(push, dict): return False
            if push.get("worker") and push["worker"] != name: return False
            for k in ("relay_url", "mode", "version", "deployed_at", "worker"):
                push.pop(k, None)
            push["ok"] = False; push["status"] = "skip"; push["note"] = "torn down"
            tmp = p_ + ".tmp"
            with open(tmp, "w") as h: json.dump(s, h, indent=1)
            os.replace(tmp, p_)
            return True
        finally:
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)

def routine_env(rid):
    """Name of the env var ROUTINE_WEBHOOK_SECRET_<id> for routine `rid` (dashes etc. become underscores; case-insensitive), or None."""
    want = "ROUTINE_WEBHOOK_SECRET_" + rid
    for k in (want, re.sub(r"[^A-Za-z0-9_]", "_", want), re.sub(r"[^A-Za-z0-9_]", "_", want).upper()):
        if os.environ.get(k): return k
    return None

def routine_key(rid):
    k = routine_env(rid)
    return os.environ[k] if k else None

SECRET_PREFIX = "ROUTINE_WEBHOOK_SECRET_"
def secret_envs(): return sorted(n for n in os.environ if n.upper().startswith(SECRET_PREFIX) and os.environ.get(n))

def resolve_key(routine_id=None, routine_url=None):
    """(sender key, how, short id). The key lives in $ROUTINE_WEBHOOK_SECRET_<short id>: --routine-id must be that short id, not the routine's name.
    Tries the id as given, the id parts of the routine URL, then (when this bot has exactly one such env var) that one. Never prints a key."""
    cands = []
    if routine_id: cands.append(routine_id)
    if routine_url:
        tail = [x for x in urllib.parse.urlsplit(routine_url).path.split("/") if x]
        if tail: cands += [tail[-1], tail[-1].replace("-", "")]
    for c in cands:
        for v in dict.fromkeys([c, c.replace("-", ""), c.replace("-", "")[:12], c.replace("-", "")[-12:]]):
            if not v: continue
            k = routine_env(v)
            if k: return os.environ[k], "id" if v == routine_id else "url", k[len(SECRET_PREFIX):]
    have = secret_envs()
    if len(have) == 1: return os.environ[have[0]], "only", have[0][len(SECRET_PREFIX):]
    names = ", ".join(n[len(SECRET_PREFIX):] for n in have)
    die((f"no env var ROUTINE_WEBHOOK_SECRET_{routine_id} (--routine-id must be the short id in that name, not the routine's name). " if routine_id else "no --routine-id given. ")
        + (f"This shell has several: suffixes {names}. Pass the one for your tracker-push routine as --routine-id (the <id> in ROUTINE_WEBHOOK_SECRET_<id>, "
           "not the routine's name or a UUID): it is the var that appeared when you created that routine; "
           "list them with: env | grep -o '^ROUTINE_WEBHOOK_SECRET_[A-Za-z0-9]*' | cut -d_ -f4-" if len(have) > 1 else
           "This shell has none: run in a fresh `bash -lc` after the routine exists; if it is still missing, send the ROUTINE_SENDER_KEY card."))

def cmd_secrets(a):
    a.name = worker_name(a.name)
    if a.only:  # one secret from its env var (e.g. adding PARALLEL_API_KEY to a 0.3 relay)
        if a.only not in [*SECRETS, "PARALLEL_API_KEY", "RELAY_ADMIN_KEY"]: die(f"--only must name a relay secret, not {a.only}")
        if not os.environ.get(a.only): die(f"env var {a.only} is not set (send a secret card)")
        account_id(); wr(["secret", "put", a.only, "--name", a.name], stdin=os.environ[a.only])
        return out({"ok": True, "set": [a.only]})
    if a.routine_url: os.environ["ROUTINE_WEBHOOK_URL"] = a.routine_url
    if a.routine_id and not os.environ.get("ROUTINE_SENDER_KEY"):
        os.environ["ROUTINE_SENDER_KEY"] = resolve_key(a.routine_id, a.routine_url)[0]
    pair = [k for k in SECRETS[1:] if os.environ.get(k)]
    mode = saved_relay_mode(a.name)
    if mode == "poller-only":
        missing = []
        if len(pair) == 1: missing += [k for k in SECRETS[1:] if k not in pair]
        elif not pair and not os.path.exists(admin_key_file()): missing += SECRETS[1:]
        if missing:
            die("missing env vars (send a secret card for each): " + ", ".join(missing) +
                (". Or route mode: run `relay.py admin-key` first; each story bot then adds its own route." if not pair else ""))
        if not pair:
            return out({"ok": True, "set": [], "default_route": False, "mode": "poller-only",
                        "note": "poller-only relay needs no Parallel secrets; ready for feed/sec_edgar/price pollers"})
        aid = account_id(); done = []
        for k in pair:
            wr(["secret", "put", k, "--name", a.name], stdin=os.environ[k])
            done.append(k)
        audit_log("secrets", worker=a.name, account_id=aid, set=done, mode="poller-only")
        return out({"ok": True, "set": done, "default_route": True, "mode": "poller-only"})
    missing = [] if os.environ.get("PARALLEL_WEBHOOK_SECRET") else ["PARALLEL_WEBHOOK_SECRET"]
    if len(pair) == 1: missing += [k for k in SECRETS[1:] if k not in pair]
    elif not pair and not os.path.exists(admin_key_file()): missing += SECRETS[1:]
    if missing:
        die("missing env vars (send a secret card for each): " + ", ".join(missing) +
            (". Or route mode: run `relay.py admin-key` first; each story bot then adds its own route." if not pair else ""))
    aid = account_id(); done = []
    for k in ["PARALLEL_WEBHOOK_SECRET", *pair, *(["PARALLEL_API_KEY"] if os.environ.get("PARALLEL_API_KEY") else [])]:
        wr(["secret", "put", k, "--name", a.name], stdin=os.environ[k])
        done.append(k)
    audit_log("secrets", worker=a.name, account_id=aid, set=done, mode="full")
    out({"ok": True, "set": done, "default_route": bool(pair), "mode": "full"})

def read_admin_key():
    f = admin_key_file()
    try:
        if os.stat(f).st_mode & 0o077: die(f"{f} is readable by others; run chmod 600 on it")
        with open(f) as h: k = h.read().strip()
    except FileNotFoundError: die(f"no admin key at {f}: the relay owner runs `relay.py admin-key` (route mode)")
    if len(k) < 32: die(f"{f} looks truncated; run `relay.py admin-key --rotate`")
    return k

def cmd_admin_key(a):
    import secrets as _s
    a.name = worker_name(a.name); f = admin_key_file()
    aid = account_id()
    os.makedirs(os.path.dirname(f), mode=0o700, exist_ok=True); os.chmod(os.path.dirname(f), 0o700)
    created = a.rotate or not os.path.exists(f)
    key = ("rk_" + _s.token_urlsafe(32)) if created else read_admin_key()
    wr(["secret", "put", "RELAY_ADMIN_KEY", "--name", a.name], stdin=key)
    if created:
        fd = os.open(f + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as h: h.write(key)
        os.replace(f + ".tmp", f)
    audit_log("admin-key", worker=a.name, account_id=aid, created=created, rotated=bool(a.rotate))
    out({"ok": True, "file": f, "created": created, "set": ["RELAY_ADMIN_KEY"]})

def relay_url(arg):
    if arg: return arg.rstrip("/")
    try:
        with open(os.path.join(TRACKERS, "_setup.json")) as h: u = (json.load(h).get("push") or {}).get("relay_url")
    except (OSError, ValueError): u = None
    if not u: die("no relay url: pass --relay or set push.relay_url in _setup.json")
    return u.rstrip("/")

def check_admin_origin(url):
    pu = urllib.parse.urlsplit(url)
    host = (pu.hostname or "").lower()
    if pu.scheme.lower() != "https" and host not in ("127.0.0.1", "localhost", "::1"):
        die(f"refusing to send admin key over non-HTTPS origin: {url}")
    cfg_orig = _configured_relay_origin()
    if cfg_orig is not None and _origin(url) != cfg_orig:
        die(f"refusing to send relay credentials to {url}: configured push.relay_url origin is {cfg_orig[0]}://{cfg_orig[1]}")

def admin_call(url, body, timeout=20):
    check_admin_origin(url)
    req = urllib.request.Request(url + "/admin/routes", data=json.dumps(body).encode(), method="POST",
                                 headers={"authorization": "Bearer " + read_admin_key(), "content-type": "application/json", "user-agent": "tracker-relay-admin"})
    opener = urllib.request.build_opener(_NoRedirect())
    try:
        with opener.open(req, timeout=timeout) as r: return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        try: return e.code, json.loads(e.read())
        except Exception: return e.code, {}
    except Exception as e: return 0, {"error": type(e).__name__}

def wait_route(url, mid, secs, tracker=None):
    """Poll `get` until the route is visible (KV reads can lag ~30-60s at another location). Returns (visible, seconds waited)."""
    t0 = time.time(); delay = 2.0
    while True:
        code, b = admin_call(url, {"op": "get", "monitor_id": mid})
        if code == 200 and b.get("exists") and (not tracker or b.get("tracker") == tracker): return True, round(time.time() - t0)
        if time.time() - t0 + delay > secs: return False, round(time.time() - t0)
        time.sleep(delay); delay = min(delay * 1.5, 8)

def ping_route(url, mid, tries):
    """Test doorbell. The Worker itself retries a slow routine; this retries a failed call (cold routine, network) with backoff.
    A 404 (no route yet) retries too while KV catches up; a 401 on the routine does not."""
    b = {}; code = 0
    for i in range(max(1, tries)):
        if i: time.sleep(2 * i)
        code, b = admin_call(url, {"op": "ping", "monitor_id": mid}, timeout=75)
        if code == 200: b["attempts"] = i + 1; return code, b
        if code == 502 and re.search(r"returned (401|403|404)", str(b.get("error", ""))): break
    b["attempts"] = i + 1; return code, b

def cmd_route(a):
    url = relay_url(a.relay)
    if a.op == "add":
        if not (a.monitor_id and a.routine_url and a.tracker): die("route add needs MONITOR_ID --routine-url --tracker (and --routine-id, the short id in ROUTINE_WEBHOOK_SECRET_<id>, unless this shell has exactly one)")
        if not a.routine_url.startswith("https://"): die("routine url must be https")
        check_admin_origin(url)
        k, how, sid = resolve_key(a.routine_id, a.routine_url)
        code, b = admin_call(url, {"op": "put", "monitor_id": a.monitor_id, "url": a.routine_url, "key": k, "tracker": a.tracker, "agent": a.agent or ""})
        if code == 200:
            b["secret_id"] = sid; b["key_from"] = {"id": "--routine-id", "url": "the routine URL", "only": "the only ROUTINE_WEBHOOK_SECRET_* env var"}[how]
            w = 60 if a.wait is None else a.wait
            if w: b["visible"], b["waited_s"] = wait_route(url, a.monitor_id, w, a.tracker)   # KV is eventually consistent
    elif a.op == "get":
        if not a.monitor_id: die("route get needs MONITOR_ID")
        code, b = admin_call(url, {"op": "get", "monitor_id": a.monitor_id})
        w = 60 if a.wait is None else a.wait
        if code == 200 and not b.get("exists") and w:
            ok_, waited = wait_route(url, a.monitor_id, w); code, b = admin_call(url, {"op": "get", "monitor_id": a.monitor_id}); b["waited_s"] = waited
    elif a.op == "ping":
        if not a.monitor_id: die("route ping needs MONITOR_ID")
        code, b = ping_route(url, a.monitor_id, a.tries)
    elif a.op == "rm":
        if not a.monitor_id: die("route rm needs MONITOR_ID")
        code, b = admin_call(url, {"op": "del", "monitor_id": a.monitor_id})
    else:
        code, b = admin_call(url, {"op": "list"})
    out({"status": code, **b}); sys.exit(0 if code == 200 else 1)

def cmd_sched(a):
    url = relay_url(a.relay)
    if not a.monitor_id: die("sched needs MONITOR_ID")
    if a.op == "put":
        src = sys.stdin.read() if a.file in (None, "-") else open(a.file).read()
        try: sc = json.loads(src)
        except ValueError as e: die(f"schedule is not JSON: {e}")
        code, b = admin_call(url, {"op": "sched_put", "monitor_id": a.monitor_id, "sched": sc})
    else:
        code, b = admin_call(url, {"op": {"get": "sched_get", "rm": "sched_del"}[a.op], "monitor_id": a.monitor_id})
    out({"status": code, **b}); sys.exit(0 if code == 200 else 1)

def cmd_items(a):
    code, b = admin_call(relay_url(a.relay), {"op": "items", "monitor_id": a.monitor_id, "source": a.source, "clear": bool(a.clear)})
    out({"status": code, **b}); sys.exit(0 if code == 200 else 1)

def read_backup(path):
    """Cron list from a pause backup: the kit's {"crons": [...]} or a saved Cloudflare GET .../schedules response."""
    try:
        with open(path) as h: d = json.load(h)
    except (OSError, ValueError): return None
    if isinstance(d.get("crons"), list): return d["crons"]
    sc = (d.get("result") or {}).get("schedules") if isinstance(d.get("result"), dict) else None
    return [x.get("cron") for x in sc if x.get("cron")] if isinstance(sc, list) else None

def cmd_old_worker(a):
    aid = account_id()
    if not os.environ.get("CLOUDFLARE_API_TOKEN"): die("old-worker needs CLOUDFLARE_API_TOKEN (Workers Scripts: Edit)")
    if a.name in (worker_name(None), DEFAULT_NAME): die(f"{a.name} is the Tail Slap relay, not an old per-story Worker")
    path = f"/accounts/{aid}/workers/scripts/{a.name}/schedules"
    bk = a.backup or os.path.join(TRACKERS, "_relay", "old-workers", f"{a.name}.schedules.json")
    cur = api("GET", path)
    if not (cur and cur.get("success")): die(f"cannot read {a.name} schedules: {json.dumps((cur or {}).get('errors', []))}")
    crons = [x.get("cron") for x in (cur.get("result") or {}).get("schedules", [])]
    if a.op == "show":
        saved = read_backup(bk)
        return out({"ok": True, "worker": a.name, "crons": crons, "backup": bk if saved is not None else None, **({"backup_crons": saved} if saved is not None else {})})
    if a.op == "pause":
        if not crons: return out({"ok": True, "worker": a.name, "crons": [], "note": "already paused", "backup": bk if os.path.exists(bk) else None})
        if not a.yes: die(f"pause removes {a.name}'s crons {crons} (backup first, Worker kept); rerun with --yes")
        os.makedirs(os.path.dirname(bk), exist_ok=True)
        with open(bk, "w") as h: json.dump({"worker": a.name, "account": aid, "crons": crons, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}, h, indent=1)
        r = api("PUT", path, [])
    else:  # resume
        saved = read_backup(bk)
        if saved is None: die(f"no backup at {bk} (the kit's {{crons: [...]}} or a saved Cloudflare schedules response)")
        if not a.yes: die(f"resume puts {saved} back on {a.name}; rerun with --yes")
        r = api("PUT", path, [{"cron": c} for c in saved])
    if not (r and r.get("success")): die(f"{a.op} failed: {json.dumps((r or {}).get('errors', []))}")
    after = [x.get("cron") for x in (api("GET", path).get("result") or {}).get("schedules", [])]
    audit_log(f"old-worker-{a.op}", worker=a.name, account_id=aid, before=crons, after=after)
    out({"ok": True, "worker": a.name, "op": a.op, "before": crons, "after": after, "backup": bk})

def get_json(url):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"user-agent": "tracker-relay-check"}), timeout=15) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        try: return e.code, json.loads(e.read())
        except Exception: return e.code, {}
    except Exception as e: return 0, {"error": type(e).__name__}

def cmd_health(a):
    url = relay_url(a.url)
    cfg_orig = _configured_relay_origin()
    same_origin = (not a.url) or (cfg_orig is not None and _origin(url) == cfg_orig)
    use_admin = not getattr(a, "public", False) and os.path.exists(admin_key_file()) and same_origin
    if getattr(a, "rescan", False) and not use_admin:
        die("--rescan requires authenticated admin health against the configured push.relay_url origin")
    deadline = time.time() + a.wait  # a fresh workers.dev name or new secrets take a few seconds to reach the edge
    while True:
        if use_admin: code, body = admin_call(url, {"op": "health", **({"rescan": True} if getattr(a, "rescan", False) else {})})
        else: code, body = get_json(url + "/health")
        if (code == 200 and body.get("ok")) or time.time() >= deadline: break
        time.sleep(5)
    out({"status": code, "mode": "admin" if use_admin else "public", **body}); sys.exit(0 if code == 200 and body.get("ok") else 1)

def probe(url, typ, monitor, tracker):
    r = subprocess.run([sys.executable, os.path.join(KIT, "sign_probe.py"), url, "--type", typ, "--tracker", tracker, "--monitor", monitor],
                       capture_output=True, text=True)
    return (r.stdout or r.stderr).strip()

def cmd_probe(a):
    res = probe(a.url, "monitor.event.detected", "monitor_probe", "probe"); print(res)
    sys.exit(0 if res.startswith("200") and '"forwarded":true' in res.replace(" ", "") else 1)

def cmd_forget(a):
    res = probe(a.url, "relay.forget", a.monitor_id, ""); print(res); sys.exit(0 if res.startswith("200") else 1)

def cmd_bundle(a):
    src = os.path.join(KIT_RELAY, "src", "index.ts")
    r = subprocess.run(["npx", "-y", "esbuild@0.25", src, "--bundle", "--format=esm", "--platform=neutral", "--target=es2022", f"--outfile={a.out}"], capture_output=True, text=True)
    if r.returncode: die("esbuild failed: " + r.stderr[-500:])
    out({"ok": True, "bundle": a.out, "main_module": os.path.basename(a.out)})

def cmd_teardown(a):
    a.name = worker_name(a.name)
    if not a.yes: die("teardown deletes the Worker, its KV and the admin key file; re-run with --yes after the user confirms")
    aid = account_id()
    r = wr(["delete", "--name", a.name, "--force"], check=False)
    gone = r.returncode == 0 or "does not exist" in (r.stdout + r.stderr) or "10007" in (r.stdout + r.stderr)
    errors = []
    if not gone:
        errors.append("worker delete: " + scrub((r.stderr or r.stdout)[-300:]))
    worker_left = None
    if os.environ.get("CLOUDFLARE_API_TOKEN"):
        w = api("GET", f"/accounts/{os.environ['CLOUDFLARE_ACCOUNT_ID']}/workers/scripts/{a.name}/settings")
        worker_left = bool(w and w.get("success"))
    title = f"{a.name}-dedup"
    kv = [n["id"] for n in json.loads(wr(["kv", "namespace", "list"]).stdout or "[]") if n.get("title") == title]
    if gone and worker_left is not True:
        for i in kv:
            d = wr(["kv", "namespace", "delete", "--namespace-id", i, "--skip-confirmation"], check=False)
            if d.returncode: errors.append(f"kv {i}: " + scrub((d.stderr or d.stdout)[-300:]))
        left = [n["id"] for n in json.loads(wr(["kv", "namespace", "list"]).stdout or "[]") if n.get("title") == title]  # re-list: prove it
    else:
        left = list(kv)
    zero = gone and not left and worker_left is not True
    f = admin_key_file(); had_key = os.path.exists(f); removed_key = False
    if zero and had_key:
        os.remove(f); removed_key = True
    setup_cleared = clear_deploy(a.name) if zero else False
    audit_log("teardown", worker=a.name, account_id=aid, verified_zero=zero, kv_deleted=[i for i in kv if i not in left], kv_remaining=left, admin_key_removed=removed_key, setup_cleared=setup_cleared)
    out({"ok": zero, "worker_deleted": gone, "worker_still_listed": worker_left, "kv_deleted": [i for i in kv if i not in left],
         "kv_remaining": left, "admin_key_removed": removed_key, "setup_cleared": setup_cleared, "errors": errors, "verified_zero": zero,
         "manual": "delete the Cloudflare API token yourself: My Profile > API Tokens > the relay token > Delete"})
    sys.exit(0 if zero else 1)

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("doctor").set_defaults(f=cmd_doctor)
    s = sp.add_parser("subdomain"); s.add_argument("name"); s.set_defaults(f=cmd_subdomain)
    d = sp.add_parser("deploy"); d.add_argument("--name"); d.add_argument("--skip-install", action="store_true"); d.add_argument("--poller-only", action="store_true", help="deploy without Parallel webhook ingress (RSS/SEC/price pollers only)"); d.add_argument("--full", action="store_true", help="deploy in full mode (Parallel webhooks + pollers)"); d.set_defaults(f=cmd_deploy)
    x = sp.add_parser("secrets"); x.add_argument("--name"); x.add_argument("--routine-id"); x.add_argument("--routine-url"); x.add_argument("--only"); x.set_defaults(f=cmd_secrets)
    sc = sp.add_parser("sched"); sc.add_argument("op", choices=["put", "get", "rm"]); sc.add_argument("monitor_id"); sc.add_argument("--file"); sc.add_argument("--relay"); sc.set_defaults(f=cmd_sched)
    it = sp.add_parser("items"); it.add_argument("monitor_id"); it.add_argument("--source", required=True); it.add_argument("--clear", action="store_true"); it.add_argument("--relay"); it.set_defaults(f=cmd_items)
    ow = sp.add_parser("old-worker"); ow.add_argument("op", choices=["show", "pause", "resume"]); ow.add_argument("name"); ow.add_argument("--backup"); ow.add_argument("--yes", action="store_true"); ow.set_defaults(f=cmd_old_worker)
    h = sp.add_parser("health"); h.add_argument("url", nargs="?", help="default: push.relay_url in _setup.json"); h.add_argument("--wait", type=int, default=0, help="poll up to N seconds for ok"); h.add_argument("--public", action="store_true", help="hit minimal public GET /health instead of authenticated admin health"); h.add_argument("--rescan", action="store_true", help="rebuild KV index keys via prefix scan during authenticated admin health"); h.set_defaults(f=cmd_health)
    p = sp.add_parser("probe"); p.add_argument("url"); p.set_defaults(f=cmd_probe)
    g = sp.add_parser("forget"); g.add_argument("url"); g.add_argument("monitor_id"); g.set_defaults(f=cmd_forget)
    b = sp.add_parser("bundle"); b.add_argument("out"); b.set_defaults(f=cmd_bundle)
    k = sp.add_parser("admin-key"); k.add_argument("--name"); k.add_argument("--rotate", action="store_true"); k.set_defaults(f=cmd_admin_key)
    ro = sp.add_parser("route"); ro.add_argument("op", choices=["add", "rm", "get", "ls", "ping"]); ro.add_argument("monitor_id", nargs="?")
    ro.add_argument("--wait", type=int, default=None, help="seconds to poll until the route is visible (add: default 60; get: default 60 when missing; 0 = no wait)")
    ro.add_argument("--tries", type=int, default=3, help="ping attempts (default 3, with backoff)")
    ro.add_argument("--routine-id", help="the short id in ROUTINE_WEBHOOK_SECRET_<id> (not the routine's name); optional when the URL carries it or this shell has exactly one"); ro.add_argument("--routine-url"); ro.add_argument("--tracker"); ro.add_argument("--agent"); ro.add_argument("--relay")
    ro.set_defaults(f=cmd_route)
    t = sp.add_parser("teardown"); t.add_argument("--name"); t.add_argument("--yes", action="store_true"); t.set_defaults(f=cmd_teardown)
    a = ap.parse_args(); a.f(a)

if __name__ == "__main__": main()
