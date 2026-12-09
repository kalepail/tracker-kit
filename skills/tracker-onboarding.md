---
name: tracker-onboarding
kit_version: v0.6.2
description: >-
  Set up Glimcastor's shared toolkit (tracker-kit, optional Parallel, optional
  X, optional Tail Slap) and check setup health. Use on first run or whenever
  the user asks to check, verify, or repair their setup.
---
# Tracker onboarding

Kit `v0.6.2`. Get the owner's first read-only bot running with every shared piece proven by a real call. Ask one question per message with a sensible default so "ok" works. Record each checked step with `python3 $K setup --step kit|parallel|x|relay --status ok|skip --note "..."` (creates `/workspace/trackers/_setup.json` and assigns `install_id` immediately).

Open with one plain line: "i'm glimcastor. send me a topic to watch, a reading-list or digest idea, or a custom read-only bot and i'll set it up so it only messages you when something is worth reading. quick setup first, then your first bot."

`K=/workspace/trackers/kit/tracker.py`, `RL=/workspace/trackers/kit/relay/relay.py`.

Secret cards land on the next turn, and a reused shell holds stale env. After sending a secret card, end your turn; on resume, test with `bash -lc '[ -n "${NAME:-}" ] && echo set'` so values stay out of logs and chat.

## 1. Kit
Install `v0.6.2` into `/workspace/trackers/kit/` per `tracker-kit`. Pass criterion: `python3 $K selfcheck` exits 0 (verifies files, compile, relay version, `CHARTER.md`, and skill version pins), then run `python3 $K setup --step kit --status ok --note "v0.6.2"` so `_setup.json` and `install_id` exist right away.

## 2. Parallel (needed for Watchers; skip if starting monitor-free)
Parallel runs web monitors and research on the owner's own account (~$0.003 lite / $0.01 base per check; ~$0.001 search/extract). If the owner only wants a monitor-free bot (such as a personal reading list), skip this step cleanly (`python3 $K setup --step parallel --status skip --note "monitor-free"`).
1. Ensure `parallel-cli --version` works (install via the Parallel plugin if missing).
2. Run `parallel-cli auth --json` and check `authenticated: true`. Both env-var auth injected by the Parallel plugin and persistent `parallel-cli login` work cleanly; fall back to `parallel-cli login` or a `PARALLEL_API_KEY` secret card only if unauthenticated.
3. Prove access with one fast search: `parallel-cli search "parallel monitor api" -q "parallel monitor" --mode fast --max-results 1 --json`, then record `python3 $K setup --step parallel --status ok`.

## 3. X (optional, strictly read-only)
1. Prove built-in reads with one tiny `search_posts_all` (`x` connector, `max_results: 10`) and note the shared daily read limit. Watchers only need read-only search.
2. Check user connection (`get_users_me` on the `user-X` connector, saving `x_user_id` if connected) when building personal reading lists that read likes/bookmarks/timelines. Offer the X connect card if disconnected.
3. Optionally offer to cache `get_users_me_following` into `/workspace/trackers/following.json` for picking watch handles.
4. State the commitment clearly: read-only on X (reading posts and timelines only), and record `python3 $K setup --step x --status ok`.

## 4. First bot
Ask what they want built or brought into the fleet — a topic to watch, a curated reading list/digest, a custom read-only bot, or an existing read-only bot — and follow `tracker-intake`. Done when the bot replies ready (or parent routines are live).

## 5. Tail Slap (optional, after the first Watcher is live)
Only offer if the owner wants near-real-time Watcher alerts (minutes instead of scheduled sweeps) on their own free Cloudflare account (~10 minutes). On yes, follow `tracker-relay`; on skip, run `python3 $K setup --step relay --status skip --note "skipped"`.

## Close
Close onboarding by noting how teardown works: tell Glimcastor or the bot to stop/unenroll any story, and run "wind everything down" before deleting Glimcastor so nothing keeps billing. Deleting a bot in the sidebar removes its routines; hiding it keeps routines running.

## Check my setup
Re-run checks quietly and report only failures with their fix:
- `python3 $K selfcheck` (verifies on-disk kit files, compile, relay version, and canonical `skills/` pins; also compare your loaded skills' `Kit vX.Y.Z` line against `cat /workspace/trackers/kit/VERSION` to spot saved-skill drift).
- `python3 $K list` (inspect `health` and `last_run` across every bot — catches overdue or erroring routines without watchdog routines).
- `python3 $K orphans` (surface findings and `attention` items like `overdue_stories` and `source_errors` with each `fix`).
- `parallel-cli auth --json` (only when any live story uses a monitor) and one tiny `search_posts_all` (if X is enabled).
- `python3 $RL health` (when Tail Slap is enabled — verify `version` matches the kit; pass `--rescan` if KV index keys ever need rebuilding).
