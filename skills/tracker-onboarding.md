---
name: tracker-onboarding
kit_version: v1.0.1
description: >-
  Install Glimcastor's zero-key tracker-kit, launch the owner's first read-only
  bot, suggest optional capabilities (X, Parallel, Tail Slap, connectors) when a
  bot benefits and add them just-in-time, and check setup health. Use on first
  run or whenever the user asks to check, verify, or repair their setup.
---
# Tracker onboarding

Kit `v1.0.1`. Get the owner's first read-only bot running with **$0 and zero external API keys required up front**. Ask one question per message with a sensible default so "ok" works. Record checked steps with `python3 $K setup --step kit|parallel|x|relay --status ok|skip --note "..."` (creates `/workspace/trackers/_setup.json` and assigns `install_id` immediately).

Open with one plain line: "I'm Glimcastor. Send me a topic, feed, JSON API, webpage, X account, or reading-list idea and I'll set up a quiet read-only bot that only messages you when something is worth reading. No API keys needed to start — quick kit install first, then your first bot."

`K=/workspace/trackers/kit/tracker.py`, `RL=/workspace/trackers/kit/relay/relay.py`.

Secret cards land on the next turn, and a reused shell holds stale env. After sending a secret card, end your turn; on resume, test with `bash -lc '[ -n "${NAME:-}" ] && echo set'` so values stay out of logs and chat.

## 1. Kit ($0, zero external keys)
Install `v1.0.1` into `/workspace/trackers/kit/` per `tracker-kit`. Pass criterion: `python3 $K selfcheck` exits 0 (verifies files, compile, `install.sh` tag, relay version, `CHARTER.md`, `SHA256SUMS`, and skill version pins), then run `python3 $K setup --step kit --status ok --note "v1.0.1"` (add `--tz <Zone>` if known) so `_setup.json` and `install_id` exist right away. Do not prompt for Parallel, X, or Cloudflare yet.

## 2. First bot
Immediately ask what they want built or brought into the fleet — a topic, feed, API, webpage, or X account to watch, a curated reading list/digest, a custom read-only bot, or an existing read-only bot to enroll — and follow `tracker-intake`. Done when the child bot replies `ready` (or parent routines are live).

## 3. Optional capabilities (just-in-time — zero upfront wall)
When intake recommends an optional capability (`tracker-intake`) and the owner says yes, connect and verify it here (if declined, record `python3 $K setup --step <parallel|x|relay> --status skip --note "declined"` — intake checks `_setup.json` so declined add-ons are never nagged):
- **X (read-only):**
  - *Public X (`x` connector, `search_posts_all`, `$0`, no user login):* prove on the first story that uses X (note shared daily read limit), state the read-only commitment once, and record `python3 $K setup --step x --status ok --note "built-in read-only"`.
  - *Personal X (`user-X` connector, `get_users_me`):* offer the X connect card if disconnected, save `x_user_id`, optionally cache `get_users_me_following` to `/workspace/trackers/following.json`, and record `python3 $K setup --step x --status ok --note "built-in + user-X"`.
- **Parallel (on-demand `$0` idle: `search --mode fast` `~$0.001/req`, `extract` `~$0.001/URL`, `decide` `/v1/decisions` `~$0.001/req` up to 100 cited checks, MCP Verticals `$0`–`$0.005`; monitors `event_stream`/`snapshot`: `$0.003` `lite` / `$0.01` `base` per check, billed 24/7 — `4h` `lite` `~$0.54/mo`, `1h` `lite` `~$2.16/mo`):**
  - Verify `parallel-cli --version` -> `parallel-cli auth --json` (`authenticated: true` via plugin auth or `parallel-cli login`; send a `PARALLEL_API_KEY` secret card only if both fail) -> prove access on the first approved search (or one tiny fast search before creating a monitor) -> record `python3 $K setup --step parallel --status ok`. If `parallel-cli` is not installed, guide the owner to enable the Parallel plugin (or install `parallel-cli`) — or stick with the `$0` built-in web search baseline.
- **Tail Slap (`$0` on Cloudflare Free, needs Cloudflare account + scoped API token, ~10 min):**
  - Offer only once a story has a Parallel monitor (`--full`) or pushable HTTP sources (`rss`, `json`, `url` via `--poller-only`) and 10-min poller alerts or instant monitor webhooks matter. On yes follow `tracker-relay`; on skip record `python3 $K setup --step relay --status skip --note "declined"` and don't re-offer.
- **Other read-only connectors** (GitHub, Linear, transcripts, etc.): add when approved during Design Interview and prove one read-only call.

## Close
Close onboarding by noting how teardown works: tell Glimcastor or the bot to stop/unenroll any story, and run "wind everything down" before deleting Glimcastor so no routines or optional monitors keep running. Deleting a bot in the sidebar removes its routines; hiding it keeps routines running.

## Check my setup
Re-run checks quietly and report only failures with their fix:
- `python3 $K selfcheck` (verifies on-disk kit files, compile, `install.sh` tag, relay version, `SHA256SUMS`, and canonical `skills/` pins; also compare your loaded skills' `Kit vX.Y.Z` line against `cat /workspace/trackers/kit/VERSION` to spot saved-skill drift).
- `python3 $K list` (inspect `health` and `last_run` across every bot — catches overdue or erroring routines without watchdog routines).
- `python3 $K orphans` (surface findings and `attention` items like `overdue_stories`, `incomplete_stories`, and `source_errors` with each `fix`; note `monitors_checked: false` with `clean: true` is healthy on monitor-free fleets, while `checks_complete: false` means a remote monitor or relay scan failed, or a story file is corrupt).
- `parallel-cli auth --json` **only when** any live story has `monitor_enabled: true` or uses a Parallel source (`bot_fetch` referencing `parallel-cli` / `plugin: "Parallel"`).
- One tiny `search_posts_all` **only when** any live story uses X.
- `python3 $RL health` **only when** Tail Slap is enabled (`push.relay_url` set; Worker `1.0.1` adds `403`/`429` rate-limit diagnostics on top of `1.0.0` `url`/`json` push pollers, while `0.6.1+` stays compatible for `feed` + monitor routes; pass `--rescan` if KV index keys ever need rebuilding).
