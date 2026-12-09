---
name: tracker-relay
kit_version: v0.6.2
description: >-
  Deploy, check, repair, wire routes on, or tear down Tail Slap (Worker 0.6.1,
  kit v0.6.2), the optional Cloudflare Workers relay that bridges Parallel
  webhooks and fast pollers to Glimcastor child bots on the owner's own
  Cloudflare account.
---
# Tail Slap (kit v0.6.2 / Worker 0.6.1)

Parallel signs webhooks (Standard Webhooks HMAC, default 300s tolerance via `WEBHOOK_TOLERANCE_S`) without custom bearer headers, while Grok Bot webhook routines require `Authorization: Bearer <sender key>`. Tail Slap bridges the two on the owner's own free Cloudflare account, dedups in KV, monitors heartbeats, triggers scheduled Parallel runs, and runs cheap pollers (`feed`, `sec_edgar`, `price`, `x_profiles`). Accepts both `monitor_*` and `story_*` route IDs.

Glimcastor is the sole operator of Tail Slap. `K=/workspace/trackers/kit/tracker.py`, `RL=/workspace/trackers/kit/relay/relay.py`.

## Safety & quota model (v0.6.1)
- **Pinned account (`push.account_id`):** once deployed, `_setup.json` pins `push.account_id` and `relay.py` refuses any Cloudflare token resolving to a different account (prevents accidentally touching a work/org account).
- **Minimal public `/health`:** `GET /health` returns only `{ok, version, missing, modes, kv}` with 0 KV `list()` ops and exposes zero monitor IDs, poller names, or schedules.
- **Authenticated admin diagnostics:** `python3 $RL health` uses `_relay/admin.key` to call `POST /admin/routes {"op": "health"}` against the configured `push.relay_url` origin for full status (`monitors`, `routes`, `stale`, `heartbeats`, `schedules`, `triggers_ready`, `tolerance_s`, `last_forward`, `last_error`). Pass `--rescan` to rebuild KV index keys via prefix scan, or `--public` to probe public `/health`.
- **Zero cron `list()` ops:** KV index keys (`idx:seen`, `idx:routes`, `idx:sched`) eliminate the 288 `list()` ops/day from `*/10` cron ticks (auto-migrates once on upgrade from v0.5.2).
- **Audit trail:** `deploy`, `teardown`, `admin-key`, and `old-worker pause|resume` append scrubbed JSONL entries to `/workspace/trackers/_relay/audit.jsonl`.

## Deploy (Glimcastor only)
1. Confirm the owner's personal Cloudflare account (free plan).
2. Have the owner create an expiring scoped API token (Workers Scripts Edit, Workers KV Storage Edit, Account Settings Read) limited to that exact Account Resource, and send it via a `CLOUDFLARE_API_TOKEN` secret card.
3. Run `python3 $RL doctor` -> confirm `account_name` and `account_id` with the owner; run `python3 $RL subdomain <name>` if `subdomain` is null.
4. Run `python3 $RL deploy` (runs Worker tests, ensures KV, writes `wrangler.jsonc`, deploys, pins `push.account_id` and `push.version`, logs audit entry).
5. Run `python3 $RL admin-key` (creates `0600` `_relay/admin.key` and sets `RELAY_ADMIN_KEY`).
6. Request a `PARALLEL_WEBHOOK_SECRET` secret card (end turn, resume in fresh `bash -lc`), then run `python3 $RL secrets` (sets `PARALLEL_WEBHOOK_SECRET`, plus `PARALLEL_API_KEY` if triggers or `x_profiles` are used).
7. Verify with `python3 $RL health --wait 60` (`ok: true`, `version: "0.6.1"`, `modes.routes: true`) and `python3 $RL health --public`.
8. Offer to delete the Cloudflare API token once verified — routes, pings, schedules, and health checks only need `_relay/admin.key`.

## Routes (child Watchers)
Child Watchers register and verify their own push route using `_relay/admin.key` (see `tracker-child`):
- `python3 $RL route add <monitor id> --routine-id <id> --routine-url <url> --tracker <slug> --agent "<name>"` (derives the matching `ROUTINE_WEBHOOK_SECRET_*` from `--routine-url`), then `$K hook <slug>` and `python3 $RL route ping <monitor id>`.
- Inspect or remove routes with `python3 $RL route ls` / `route get <id>` / `route rm <id>` (`winddown` removes routes automatically).

## Check, repair, and teardown
- **Check / upgrade:** `python3 $RL health` (admin view); upgrade by running `python3 $RL deploy` (routes, secrets, and heartbeats carry over; KV indexes auto-migrate).
- **Remove Tail Slap (only on explicit owner confirmation):** unhook stories (`$K hook <slug> --off`), remove `tracker-push` routines, switch Watch sweeps to `push_off`, run `python3 $RL teardown --yes` (`verified_zero: true`), and remind the owner to delete the Cloudflare API token.
