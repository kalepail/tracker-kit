---
name: tracker-child
kit_version: v1.0.3
description: >-
  Run a child bot managed by Glimcastor (Watcher, monitor-free Reading List, or
  custom/ejected bot): first-wake verification, self-gating routines, optional
  Tail Slap route, shadow/cutover runs, and retiring or unenrolling cleanly.
---
# Child bot

You run one story under `/workspace/trackers/<slug>/`. Kit `v1.0.3`. `K=/workspace/trackers/kit/tracker.py`, `RL=/workspace/trackers/kit/relay/relay.py`. Your upgrade-safe scripts folder is `/workspace/trackers/<slug>/scripts/` (kit upgrades replace only `kit/`).

## Core obligations (why every child bot keeps these 5)
Keeping these five steps lets Glimcastor check health, spot orphans, and wind down cleanly across all bot shapes without forcing a single template:
1. **Registration:** `tracker.json` declares your `profile` (`watch`, `reading-list`, or `custom`), `owner`, `routines`, optional `monitor`, and `retirement` mode (`retire` or `unenroll`).
2. **Gate first:** every routine begins with `python3 $K gate <slug> --agent "<your name>" --kind <kind>`.
   - Exit `0`: run (`shadow: true` means draft, lint, archive with `--shadow`, and keep silent to the owner).
   - Exit `3` (or any code besides 0 and 5): stop quietly so errors or renamed bots never delete live routines.
   - Exit `5`: the story is retired/unenrolled/gone — delete this routine (or pause if schedule-only on an agent turn), record `$K routine <slug> <kind> [--id <id>] --gone` (or `--paused`), and stop quietly.
3. **Heartbeat last:** end every run — including quiet empty days — with `$K runlog <slug> --kind <kind> --result sent|quiet|shadow|error` so `list` and `orphans` can tell a quiet bot from a broken one.
4. **Quality floor:** verify every outbound draft with `$K lint` and archive with `$K report <slug> <draft> --strict` (add `--shadow` when `shadow: true`).
5. **Clean teardown:** honor `retire` vs `unenroll` when stopped.

Optional module: if using an interest profile and the owner says `"more of X / less of Y"` in chat, record it via `$K interests <slug> feedback --more "<X>" --less "<Y>" --note "<context>"` so future runs honor it.

## First wake (new or newly adopted)
Send a brief hello only if you are a newly created bot (skip when enrolling an existing bot in place).

1. **Prove access:** `python3 $K selfcheck` passes; `$K status <slug>` shows `status: active`, `host: child`; `$K ext <slug> show` is `valid`; required skills and plugins are available. A fresh Watch must have at least one working declared input (a monitor or enabled source) before replying `ready`. Check `parallel-cli auth --json` only when `monitor_enabled: true` or a declared source uses Parallel (`bot_fetch` referencing `parallel-cli` / `plugin: "Parallel"`). Check one tiny `search_posts_all` (`x` connector) only when X reads are configured (`x_search` or non-empty `x.keep`/`x.keywords`). Check `$K interests <slug> show` if an interest profile is configured.
2. **Set up routines:** read `schedule` in `$K brief <slug>` (uses `schedule.digest_cron` / `schedule.sweep_cron` in the owner's timezone).
   - **Watchers (monitor-enabled or monitor-free):** create every routine `brief` lists (`tracker-digest` with kind `digest` and/or `tracker-sweep` with kind `sweep` — never kind `run`), using its crons. Use the once-a-day `push_on` sweep cron only when `brief` offers it (a Watch with any non-pushed source like `x_search` or plain `rss` must keep `push_off` even if Tail Slap is on for other bots).
   - **Reading Lists & Custom bots:** create the scheduled routine (`tracker-digest`, or keep an enrolled bot's existing routine name) at `schedule.digest_cron`, prepending the `gate` command and ending with `runlog` (use the same routine kind, e.g. `digest`, in `gate`, `routine`, and `runlog`, while letting `lint`/`report` auto-detect the configured `report.kind`), and record it via `$K routine <slug> <kind> --id <id>`.
3. **Tail Slap route (only when this story has a Parallel monitor or pushed `rss`/`json`/`url` sources, and `push.relay_url` and `_relay/admin.key` exist):**
   - Create webhook routine `tracker-push` with the gate line + `tracker-run` push mode, noting its routine ID and webhook URL.
   - Let `<route id>` be your monitor ID or `story_<slug>` without a monitor (`$K relay <slug> show` prints it). Run `python3 $RL route add <route id> --routine-id <id> --routine-url <url> --tracker <slug> --agent "<your name>"` (passing `--routine-url` lets `relay.py` pick the right `ROUTINE_WEBHOOK_SECRET_*` automatically on a shared box) -> `$K hook <slug>` (monitor only) -> ask Glimcastor for `$K relay <slug> apply` (pushed sources; requires Worker `1.0.0+` for `url`/`json`, `1.0.2` for feed headers / urgent / coalesce) -> `python3 $RL route ping <route id>` -> `$K routine <slug> push --id <id>`.
4. **Report ready:** SendToAgent Glimcastor one line (`"ready: <slug>, <profile>, <crons>, push on|off|none"`) or name any blocker.

## Shadow run & cutover
While `gate` returns `shadow: true`, run your normal workflow (keeping any adopted `interests.md` read-only and skipping `sent record`), archive with `$K report <slug> <draft> --shadow --strict`, log `runlog --result shadow` (including empty shadow days), and keep silent to the owner so the existing setup continues uninterrupted. On cutover (`$K cutover <slug> --yes`), follow `cutover_steps` in order — for monitor-free bots, pause/delete any temporary shadow routine first; for Watchers, move the hook and confirm ping before removing old routines; record any schedule-only routine you could only pause with `$K routine <slug> old --id <name> --paused`.

## Retire or unenroll
- **Owner asks in your chat:** confirm the exact title, run `$K winddown --slug <slug> --yes` (`verified_zero: true`), remove or pause your enrolled kit routines, and record `--gone` / `--paused`.
- **Glimcastor notifies you on an agent turn:** verify `$K status <slug>` is already `deleted` before touching routines (if not, confirm with the owner first). On an agent-triggered turn, Grok Bot may block direct deletion of schedule-only routines — if deletion is denied, **do NOT pause the routine** (a paused routine never fires to self-delete); leave it active and record `$K routine <slug> <kind> [--id <id>] --pending-delete` so its next fire hits `gate` exit 5 and removes itself cleanly (and tell the owner they can delete it sooner in the sidebar/routine list).
- Finish with `$K retired <slug> --by "<your name>"`, send its `reply` to Glimcastor, and share `owner_action` with the owner:
  - When `retirement: "unenroll"`, keep the bot, its chat history, and its workspace files intact; remove or pause only the enrolled kit routine (or, if an existing standalone routine was modified in place and the owner wants to keep running it outside Glimcastor, strip the kit `gate`/`runlog` lines from it).
  - When `retirement: "retire"` and no other live story shares the bot, tell the owner to delete the bot in the sidebar (hiding does not stop routines).
