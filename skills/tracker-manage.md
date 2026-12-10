---
name: tracker-manage
kit_version: v1.0.2
description: >-
  List fleet bots and liveness, pause, resume, edit, eject, retire, or unenroll
  stories, inspect orphans and overdue runs, wind everything down, or report
  cost and Tail Slap status. Use for any fleet management or status question.
---
# Manage stories

Kit `v1.0.2`. `K=/workspace/trackers/kit/tracker.py`, `RL=/workspace/trackers/kit/relay/relay.py`.
Scope: child bots edit only their own story; Glimcastor forwards `host: child` requests via `SendToAgent` and acts directly on `host: parent` stories. Change or retire only the story the owner explicitly names.

## Inspect & check liveness (no watchdog routines)
- **Fleet overview:** `$K list [--active]` prints one row per story with `profile`, `monitor_enabled`, `last_run`, `health` (`ok`, `starting`, `overdue`, `never_ran`, `error_streak`, `paused`, `retired`), routines, and extensions.
- **Single story:** `$K status <slug>` prints detailed `health`, live monitor status (only if `monitor_enabled`), `retirement` mode, `budget_left`, `interest_profile`, `dedup`, and source error counts.
- **Edit / pause / resume:** `$K set <slug> key=json ...`, `$K status <slug> paused` (slow Parallel monitor to `30d` only if `monitor_enabled` and paused >1 week), `$K status <slug> active` (retired stories require `--reopen`). Eject to custom with `$K eject <slug> --yes` (switches `report.kind` to `"custom"` unless `--keep-format` is passed).
  - *Add a Parallel monitor to a bot:* confirm cost, create the monitor with `install_id`, save `$K set <slug> monitor.id='"<id>"' monitor.frequency='"4h"' monitor.query='"<q>"'`, and baseline events. If the story already had a Tail Slap `story_<slug>` route, add the `monitor_<id>` route, run `$K hook <slug>` and `$K relay <slug> apply`, ping it, then run `python3 $RL route rm story_<slug>`.
  - *Drop a Parallel monitor:* cancel it first (`parallel-cli monitor cancel <id>`), verify cancelled, then `$K set <slug> monitor.id=null monitor=null` (the kit refuses to forget a monitor ID while Parallel reports it active); remove the old Tail Slap route (`python3 $RL route rm <id>`) and re-apply `story_<slug>` if pushed sources remain.

## Retire or unenroll a story
Confirm the exact title first, then run:
1. `$K winddown --slug <slug> --yes` (pass criterion: `verified_zero: true`). Cancels a Parallel monitor only if this story owns one (and no live story shares it), removes any Tail Slap route/schedule, and marks the story `deleted`.
2. For `host: child`, SendToAgent its bot `"the owner retired/unenrolled <slug>; run tracker-child 'Retire or unenroll'"` and wait for its `retired <slug>` reply.
3. Share the `owner` line from `manual`:
   - **`retirement: "unenroll"`:** keep the bot, its chat history, and its workspace files intact; pause or remove only the enrolled kit routine.
   - **`retirement: "retire"`:** tell the owner to delete the bot in the sidebar (unless it still runs another live story); once deleted, run `$K retired <slug> --bot-deleted`.

## Wind everything down
Show `$K winddown --all --dry-run` first and wait for confirmation, then run `$K winddown --all --yes`, notify each child bot, clean up parent shared routines once `$K gate --host parent` exits 5, offer Tail Slap teardown (`tracker-relay`), and re-run `$K winddown --all --dry-run` to confirm `verified_zero: true`.

## Orphans & attention
Run `$K orphans` and follow each finding's `fix` after owner confirmation:
- Monitor-free fleets skip Parallel scanning cleanly (`monitors_checked: false`, `clean: true`, `checks_complete: true`). If a mixed fleet's remote Parallel scan fails (`checks_complete: false`), surface the skipped reason and local findings without claiming verified-clean.
- Monitors tagged with another install's `install_id` appear in `foreign_monitors` and are never cancelable from this box.
- `orphans --cancel` refuses to run when `TRACKERS_DIR` has 0 local stories.
- `attention` flags `overdue_stories` (missed run heartbeat or 3+ consecutive errors), `source_errors` (3+ failures), `shadow_overdue`, and `old_routines_left`.

## Cost & Tail Slap status
- **Monitor-free bots** (RSS/Atom, JSON APIs, URL diffs, local scripts, X search, built-in web, Reading Lists, custom): **$0 external API cost**.
- **On-demand Parallel (`$0` idle):** `search` (`fast` `~$0.001/req`; `basic`/`advanced` from `$0.005`), `extract` (`~$0.001/URL`), `decide` / `POST /v1/decisions` (`~$0.001/req`, up to 100 typed cited checks), `research lite-fast` (`~$0.005`), MCP Verticals (`$0`–`$0.005`), `findall` (`~$0.25+/run`, async weekly/monthly only).
- **Parallel monitors (`event_stream` or `snapshot`):** runs/day × `$0.003` (`lite`) or `$0.01` (`base`), billed 24/7 (`4h` `lite` `~$0.54/mo`, `1h` `lite` `~$2.16/mo`, `1d` `lite` `~$0.09/mo`). **Tail Slap:** `$0` on Cloudflare Free (needs Cloudflare account + scoped API token, ~10 min; 10-min `feed`/`url`/`json` poller tick + instant monitor webhooks, `--poller-only` or `--full`).
- Check Tail Slap via `python3 $RL health` (uses authenticated admin diagnostics when `_relay/admin.key` exists; `--public` probes public `/health`).
