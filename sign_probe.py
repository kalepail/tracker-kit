#!/usr/bin/env python3
"""Send one harmless Standard-Webhooks-signed POST, signed exactly like Parallel signs monitor webhooks.

usage: sign_probe.py URL [--type monitor.execution.completed] [--tracker probe] [--monitor monitor_probe] [--bearer-env NAME]
  Secret comes from env PARALLEL_WEBHOOK_SECRET (never printed). Prints only the HTTP status and response body.
  Relay check:   sign_probe.py https://tracker-relay.<you>.workers.dev/            -> 200 {"ignored": "monitor.execution.completed"}
  Direct check:  sign_probe.py https://api2.cursor.sh/automations/webhook/<id> --type monitor.event.detected
                 -> 200 means the routine webhook accepted a Parallel-style signature with no bearer key (direct path works);
                    401 means it needs the sender key, so use the relay.
  Relay forward:  sign_probe.py <relay url> --type monitor.event.detected   -> 200 {"forwarded":true,"tracker":"probe"}
  Relay forget:   sign_probe.py <relay url> --type relay.forget --monitor <id> -> 200 {"forgot":"<id>"}
  --bearer-env NAME adds 'Authorization: Bearer $NAME' (for a plain routine reachability test).
"""
import argparse, base64, hashlib, hmac, json, os, secrets, sys, time, urllib.request, urllib.error

ap = argparse.ArgumentParser(); ap.add_argument("url"); ap.add_argument("--type", default="monitor.execution.completed")
ap.add_argument("--tracker", default="probe"); ap.add_argument("--monitor", default="monitor_probe"); ap.add_argument("--bearer-env"); a = ap.parse_args()
sec = os.environ.get("PARALLEL_WEBHOOK_SECRET") or sys.exit("PARALLEL_WEBHOOK_SECRET not set")
key = base64.b64decode(sec[6:] if sec.startswith("whsec_") else sec)
body = json.dumps({"type": a.type, "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                   "data": {"monitor_id": a.monitor, "event": {"event_group_id": "mevtgrp_probe", "type": "completion"},
                            "metadata": {"tracker": a.tracker, "probe": "1"}}}, separators=(",", ":"))
wid, ts = "whevent_probe_" + secrets.token_hex(4), str(int(time.time()))
sig = base64.b64encode(hmac.new(key, f"{wid}.{ts}.{body}".encode(), hashlib.sha256).digest()).decode()
h = {"content-type": "application/json", "webhook-id": wid, "webhook-timestamp": ts, "webhook-signature": f"v1,{sig}", "user-agent": "tracker-builder-probe"}
if a.bearer_env: h["authorization"] = "Bearer " + (os.environ.get(a.bearer_env) or sys.exit(f"{a.bearer_env} not set"))
req = urllib.request.Request(a.url, data=body.encode(), headers=h, method="POST")
try:
    with urllib.request.urlopen(req, timeout=10) as r: print(r.status, r.read()[:300].decode(errors="replace"))
except urllib.error.HTTPError as e: print(e.code, e.read()[:300].decode(errors="replace"))
