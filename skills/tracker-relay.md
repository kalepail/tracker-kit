---
name: tracker-relay
kit_version: v0.7.2
description: >-
  Deploy, check, repair, wire routes on, or tear down Tail Slap (Worker 0.7.2,
  kit v0.7.2), the optional Cloudflare Workers relay that rings child bot push
  routines from fast pollers (RSS, SEC, price) and/or Parallel monitor webhooks
  on the owner's own Cloudflare account.
---
# Tail Slap (kit v0.7.2 / Worker 0.7.2)

Tail Slap runs on the owner's own free Cloudflare account and rings child bots' webhook routines (`Authorization: Bearer <sender key>`) in two modes:
- **Poller-only mode (`--poller-only`, zero Parallel account needed):** polls `feed`, `sec_edgar`, and Yahoo `price` sources every 10 minutes on `story_<slug>` routes and rings `source.new` doorbells.
- **Full mode (`--full`, default):** adds Parallel Monitor webhook verification (Standard Webhooks HMAC, default 300s tolerance via `WEBHOOK_TOLERANCE_S`), KV dedup, completion heartbeats, scheduled Parallel run triggers, and `x_profiles` polling on `monitor_*` routes.

Glimcastor is the sole operator of Tail Slap. `K=/workspace/trackers/kit/tracker.py`, `RL=/workspace/trackers/kit/relay/relay.py`.

## Safety & quota model (v0.7.2)
- **Pinned account (`push.account_id`):** once deployed, `_setup.json` pins `push.account_id` and `relay.py` refuses any Cloudflare token resolving to a different account (prevents accidentally touching a work/org account).
- **Minimal public `/health`:** `GET /health` returns only `{ok, version, missing, modes, kv}` with 0 KV `list()` ops and exposes zero monitor IDs, poller names, or schedules.
- **Authenticated admin diagnostics:** `python3 $RL health` uses `_relay/admin.key` to call `POST /admin/routes {"op": "health"}` against the configured `push.relay_url` origin for full status (`monitors`, `routes`, `stale`, `heartbeats`, `schedules`, `triggers_ready`, `tolerance_s`, `last_forward`, `last_error`). Pass `--rescan` to rebuild KV index keys via prefix scan, or `--public` to probe public `/health`.
- **Zero cron `list()` ops:** KV index keys (`idx:seen`, `idx:routes`, `idx:sched`) eliminate the 288 `list()` ops/day from `*/10` cron ticks (auto-migrates once on upgrade from v0.5.2).
- **Audit trail:** `deploy`, `teardown`, `admin-key`, and `old-worker pause|resume` append scrubbed JSONL entries to `/workspace/trackers/_relay/audit.jsonl`.

## Deploy (Glimcastor only)
1. Confirm the owner's personal Cloudflare account (free plan).
2. Have the owner create an expiring scoped API token (Workers Scripts Edit, Workers KV Storage Edit, Account Settings Read) limited to that exact Account Resource, and send it via a `CLOUDFLARE_API_TOKEN` secret card.
3. Run `python3 $RL doctor` -> confirm `account_name` and `account_id` with the owner; run `python3 $RL subdomain <name>` if `subdomain` is null.
4. Run `python3 $RL deploy --poller-only` (if the fleet has no Parallel monitors — RSS/SEC/price pollers only) OR `python3 $RL deploy` (`--full` default for Parallel monitors + pollers). This runs Worker tests, ensures KV, writes `wrangler.jsonc`, deploys, pins `push.account_id`, `push.mode`, and `push.version`, and logs an audit entry. Future plain `deploy` calls preserve the saved mode. To upgrade an existing poller-only relay to full mode later, pass `--full` explicitly (`python3 $RL deploy --full`).
5. Run `python3 $RL admin-key` (creates `0600` `_relay/admin.key` and sets `RELAY_ADMIN_KEY`).
6. **Only in `--full` mode (Parallel monitors):** request a `PARALLEL_WEBHOOK_SECRET` secret card (end turn, resume in fresh `bash -lc`), then run `python3 $RL secrets` (sets `PARALLEL_WEBHOOK_SECRET`, plus `PARALLEL_API_KEY` if triggers or `x_profiles` are used). Poller-only fleets skip this step (or add `PARALLEL_API_KEY` via `--only PARALLEL_API_KEY` only if `x_profiles` is added).
7. Verify with `python3 $RL health --wait 60` (`ok: true`, `version` `0.6.1` or newer, `modes.routes: true` — on `0.7.0+`, `modes.webhooks` is `true` in full mode and `false` in poller-only) and `python3 $RL health --public`.
8. Offer to delete the Cloudflare API token once verified — routes, pings, schedules, and health checks only need `_relay/admin.key`.

## Routes (one per story)
Child bots register and verify their own push route using `_relay/admin.key` (see `tracker-child`):
- Let `<route id>` be `monitor_*` (Parallel monitor) or `story_<slug>` (monitor-free pushed sources). Run `python3 $RL route add <route id> --routine-id <id> --routine-url <url> --tracker <slug> --agent "<name>"` (derives the matching `ROUTINE_WEBHOOK_SECRET_*` from `--routine-url`), then `$K hook <slug>` (monitor only), `$K relay <slug> apply` (pushed sources), and `python3 $RL route ping <route id>`.
- Inspect or remove routes with `python3 $RL route ls` / `route get <id>` / `route rm <id>` (`winddown` removes routes automatically).

## Check, repair, and teardown
- **Check / upgrade:** `python3 $RL health` (admin view); upgrade by running `python3 $RL deploy` (routes, secrets, and heartbeats carry over; KV indexes auto-migrate).
- **Remove Tail Slap (only on explicit owner confirmation):** unhook stories (`$K hook <slug> --off`), remove any pushed poller schedules (`$K relay <slug> off`), remove `tracker-push` routines, switch Watch sweeps to `push_off`, run `python3 $RL teardown --yes` (`verified_zero: true`), and remind the owner to delete the Cloudflare API token.
