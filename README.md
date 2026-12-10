# tracker-kit

Helper scripts that power **Glimcastor**, a `$0`, zero-API-key Grok Bot parent orchestrator for read-only information
bots: single-story Watchers (X search, RSS/Atom, SEC EDGAR, URL diffs, Yahoo prices, local scripts, scheduled web search,
or optional [Parallel](https://parallel.ai) monitors), curated Reading Lists / Digests (such as Daily Digest), and
custom/ejected read-only bots. Plain Python 3 (standard library only), plus an optional Cloudflare Worker (TypeScript)
called Tail Slap for fast push alerts (works with or without Parallel).

## Glimcastor

The name joins Glimfeather, the owl in C. S. Lewis's *The Silver Chair*, with Castor, the Latin word for beaver and the
genus name (in French, Mr. and Mrs. Beaver are M. et Mme Castor). Glimcastor is a beavowl, pronounced GLIM-kas-tor.
The owl picks up faint signals; the beaver shapes the flow: the dam is catch-up, filtering, dedup and link checks.

> Glimcastor builds a dam wherever the news runs too fast. He listens from the lodge and slaps his tail when something worth reporting comes through.

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/kalepail/tracker-kit/v0.7.2/install.sh -o /tmp/tracker-kit-install.sh \
  && bash /tmp/tracker-kit-install.sh v0.7.2 /workspace/trackers/kit
```

This installs the pinned release `v0.7.2` into `/workspace/trackers/kit/`. It refuses mutable branch fallbacks by
default (`TRACKER_KIT_ALLOW_BRANCH=1` is dev-only), supports optional `TRACKER_KIT_SHA256=<sha256>` tarball pinning,
checks every file (including `CHARTER.md` and `skills/tracker-*.md`) against `SHA256SUMS`, keeps any previous copy as
`kit.prev-<timestamp>`, and runs the offline self-check on the new copy before swapping it in (a failed check leaves
the old kit in place). `TRACKER_KIT_TARBALL=<file>` installs from a local tarball. No git and no GitHub login needed.
Full offline tests: `python3 tests/test_kit.py`.

Upgrading: run the same two lines with the new tag. Only `kit/` is replaced. Your config, state, per-bot sent logs,
interest profiles, and bot-owned scripts live outside it (`_setup.json`, `_relay/`, and `<slug>/` including
`<slug>/scripts/` under `/workspace/trackers/`), so an upgrade never touches them. Every bot on the box shares one kit,
so upgrade once.

Relay version: `RELAY_VERSION` is `0.7.2` (explicit `--poller-only` mode for RSS/SEC/Yahoo push pollers with zero Parallel secrets, poller-only trigger gating, large-feed seen retention, and Atom `rel="alternate"` selection). Existing `0.6.1` Workers stay 100% compatible with zero forced redeploy; redeploy (`python3 relay/relay.py deploy`, or `--poller-only`) only when upgrading from pre-`0.6.1` or enabling poller-only mode without Parallel. Routes, secrets, mode, and heartbeats carry over automatically.

## v0.7.2: Audit hardening & proactive advisory guidance

- **Large-feed & Atom/RSS hardening:** `tracker.py` and Tail Slap `sched.ts` retain every current-feed key (up to 20,000) so newest-first feeds >500 items never re-alert on subsequent polls; RSS/Atom parsing decodes declared charsets (ISO-8859-1/UTF-8), prefers Atom `rel="alternate"` HTML links, handles RSS 1.0/RDF items, surfaces `partial_errors` on multi-URL feeds, and applies title-only `match` consistently.
- **Watch `lint`, `repeats`, and attribution hardening:** Watch alerts catch prose, numbered (`1.`), and `•` bullets without links, catch headerless `repeats` and `mode: both` `re-alert` links, allow `what would flip it` bullets on labeled-signal Watchers, and verify `per @handle` matches the cited X post's handle.
- **Lifecycle, relay, and timezone hardening:** `winddown` fails verification if `push.relay_url` is missing or a single-route `relay.forget` fails; `orphans` flags stranded `story_<slug>` routes on monitor upgrades and reports `checks_complete: true` on empty dirs; `set` refuses clearing an active monitor ID; `due`, `hours`, `sweep_crons`, and weekend `story_health` honor configured `_setup.json` timezones; `relay.py` gates KV/key teardown on verified Worker delete and pins admin requests to `push.relay_url`; `install.sh` adds a lock + PID-safe backup; `selfcheck` verifies `SHA256SUMS`.
- **Proactive capability advice (zero upfront wall):** Skills, `CHARTER.md`, and onboarding advise once per story when X, Parallel (`fast` `~$0.001/request`, `extract` `~$0.001/URL`, monitors `4h` `lite` `~$0.54/mo` / `1h` `~$2.16/mo`), or Tail Slap (`$0` Cloudflare Free) clearly improve coverage while always keeping the `$0` baseline on the table and respecting recorded `skip` declines.

## v0.7.1: Live E2E hardening

- **Watch alert lint enforcement:** fact-bullet sourcing (`fact without a link` / `X-only fact`) now applies to Watch alert bullets even when a draft omits the `what changed` header.
- **Large & gzipped RSS feeds:** `fetch_text` negotiates `Accept-Encoding: gzip` (with bounded decompression), raises the default RSS/Atom feed cap from 2 MB to 15 MB (configurable via `max_bytes` up to 25 MB), and reports a clear size error instead of a mid-tag XML parse error.
- **Cleaner monitor-free Watch templates & intake:** monitor-free Watch descriptions omit phantom push/Tail Slap prose, non-X briefs say `(bar, sources, schedule, extensions)`, and `tracker-intake.md` documents `x_search` JSON, `keep` precedence, `push_off` sweep cadence, quiet-hours hold behavior, and a 5-X-read intake budget.

## v0.7.0: Zero-key Watchers & optional Parallel

v0.7.0 removes Parallel as a default requirement for Watchers, onboarding, and Tail Slap — making **Grok Bot + `tracker-kit`** ($0, zero external API keys) the entire required core while keeping Parallel (on-demand search/extract or continuous monitors), personal X, and Tail Slap strictly opt-in:

1. **Monitor-free `new` default (`--monitor` opt-in):** `tracker.py new` now creates `monitor: null` by default (`--no-monitor` kept as a backwards-compatible no-op); pass `--monitor` only when opting into a Parallel monitor. Existing `tracker.json` files with a `monitor` dict stay 100% unchanged.
2. **First-class monitor-free Watchers:** `brief` routes by `profile` (`watch_shaped`), so X-only, RSS/SEC/URL/Yahoo/script, and scheduled-web Watchers get the `"<Title> Watch"` name, Watch description, `child-brief.md`, `sweep`/`digest` routines, quiet-hours `hold`, dynamic first-wake access checks, and `$0` billing notes.
3. **X-only Watch & dedup hardening:** `xfilter` / `xargs` now honor per-source `x_search` `keep` / `min_likes` (normalizing leading `@`); Watch `lint` `repeats` now checks X-only bullets via `x:<status_id>`; `mode: both` digest `re-alert` checks now match canonical `link_keys` (`?s=20`, `twitter.com`, `utm_*`).
4. **Safer lifecycle & degraded `orphans`:** `set` refuses dropping/disabling a live `monitor.id` and safely auto-initializes `monitor.*`; `orphans` degrades gracefully with local findings + `checks_complete: false` if `parallel-cli` is unavailable and flags source-less monitor-free Watchers in `incomplete_stories`; `winddown` fails verification (`verified_zero: false`) if a story's Tail Slap schedule cannot be verified due to a missing admin key; `source run --dry-run` no longer mutates `url` snapshots.
5. **Poller-only Tail Slap (`RELAY_MODE="poller-only"`):** `relay.py deploy --poller-only` deploys Tail Slap for `feed`/`sec_edgar`/Yahoo `price` push on `story_<slug>` routes with zero Parallel secrets (while `--full` default preserves strict Fail-Loud checks on live Monitor Workers).
6. **Just-in-time onboarding & skills:** Onboarding installs the kit and jumps straight to the user's first bot; X, Parallel (on-demand `fast` `~$0.001/request`, `extract` `~$0.001/URL`, or monitors), connectors, and Tail Slap are proactively suggested when a bot clearly benefits and added only when approved.

## v0.6.0: Minimum core contract, optional modules & fleet hardening

v0.6.0 decouples Glimcastor's fleet contract from the Parallel-monitor Watch template so monitor-free curated bots
(like Daily Digest) and custom read-only bots share the same lifecycle, health, dedup, and teardown guarantees as
Watchers — without forcing any unused module:

1. **Small required core, everything else optional.** Every enrolled bot keeps 5 core obligations: registration in
   `tracker.json` (`profile: watch | reading-list | custom`, explicit optional `monitor: null`, `retirement: retire | unenroll`),
   `gate` check, `runlog` heartbeat, output-specific quality floor (`lint` + hard floor), and scoped `winddown` / `unenroll`.
   Parallel monitors, Tail Slap, X color, and labeled leans are all optional modules.
2. **Adaptive intake & adoption.** `skills/tracker-intake.md` adds a guided Design Interview lane alongside Fast Watch
   intake, plus `tracker.py adopt --no-monitor` for existing monitor-free bots.
3. **Bot-owned scripts & `bot_fetch` sources.** Every story has an upgrade-safe `<slug>/scripts/` directory (`{scripts}` /
   `{story}` placeholders with traversal checks). `command` sources run with a **scrubbed allow-listed environment**
   (blocking fleet secrets even in `env_allow`) and scrubbed error strings. New `bot_fetch` source type tracks plugin/tool
   signals with `source record ... --empty | --error`.
4. **Curated `reading-list` output kind & stricter quality floor.** `lint` and `report` support `--kind reading-list`
   (markdown link + personal relevance note per item, X posts allowed, flexible length by default, `no_framing`, silent quiet
   days; headline words allowed while commentary stays crisp). Watch fact sections reject unattributed X-only facts
   (allowing `per @handle`). `report` unconditionally blocks hard-floor violations and supports `--strict`.
5. **Living interest profile.** `tracker.py interests <slug> show|feedback|update` maintains a rolling `interests.md`
   while preserving `## Owner feedback` verbatim under file locks.
6. **Per-bot sent logs & opt-in cross-bot dedup.** No shared fleet-wide write log. Each bot owns `<slug>/sent.jsonl`
   (or `dedup.sent_file`) with canonical URL + `x:<status_id>` keying, configurable `own_days` (default 30d reading-list,
   3d Watch), and opt-in asymmetric `dedup.read_from` (e.g., a reading list skips what Watchers alerted; Watchers stay
   independent). CLI: `tracker.py sent <slug> check|record|list`.
7. **Eject level (`profile: "custom"`).** `tracker.py eject <slug> --yes` lets a bot keep custom prompts and arbitrary
   routine kinds while staying visible in `list`, `status`, `orphans`, and `winddown`.
8. **Fleet hardening (H1–H11):**
   - `install_id` in `_setup.json` & monitor metadata isolates `orphans` across machines (`foreign_monitors` non-cancelable;
     monitor-free fleets skip Parallel scan; `--cancel` refused on 0 local stories).
   - `list`, `status`, and `orphans` (`overdue_stories`) read `last_run` with zero watchdog routines; quiet digest
     `runlog` stamps `last_digest_slot_at` so `due` doesn't re-fire.
   - Full file locking across `budget` + `_global.json`, `stale`, `opened`, `sent`, `interests`, and `xfilter.py`.
   - `relay.py` pins `push.account_id` in `_setup.json`, refuses wrong-account tokens, and writes scrubbed audit entries to
     `_relay/audit.jsonl`.
   - Tail Slap v0.6.0: minimal public `GET /health` (0 KV `list()` ops, zero poller leaks), authenticated `op: "health"`,
     KV index keys (`idx:seen`, `idx:routes`, `idx:sched`) cutting cron `list()` ops from 288/day to 0/day, `story_*`
     routes, and configurable `WEBHOOK_TOLERANCE_S` (default 300s).
   - Single source of truth: canonical `CHARTER.md` and all 9 `skills/tracker-*.md` committed inside `tracker-kit/` under
     `SHA256SUMS` and verified automatically by `tracker.py selfcheck`.

## One bot per story (v0.3)

Glimcastor is the parent. He installs the shared kit (and suggests optional X, Parallel, or Tail Slap when a bot clearly benefits, adding them only on approval), runs intake for each story, and
creates one story bot per story ("<Story> Watch"), so each story gets its own timeline. The story bot owns its monitor,
bar, reports and schedule, and creates its own routines on its first wake. `tracker.py brief <slug>` renders the story
bot's name, profile description and first-wake brief from `templates/`. If a bot can't be created, Glimcastor hosts the
story himself (v0.2 behavior); `tracker.json` `host` says which (`parent` or `child`).

Teardown converges and proves it: `tracker.py winddown --slug <slug> --yes` (or `--all`) cancels the monitor, removes
its relay route and heartbeat (`route rm`, or a signed `relay.forget` on a single-route relay), marks it deleted,
re-checks, and prints `verified_zero` plus `manual`: one line per story bot, by name ("delete the bot '<name>' in the
sidebar; that also removes its routines ..."). `--dry-run` changes nothing; a re-run on a finished story says
`already_retired: true`.

Cleanup hardening (v0.3.2):
- `gate` exits only 0, 3 or 5. Errors, bad flags, an unreadable story file, an unknown status, a missing trackers dir
  or another bot's name are a quiet skip (3) logged to `_gate_errors.jsonl`, never a delete. `orphans` lists them.
- `routine` accepts the routine's name (`tracker-digest`) as the kind, is idempotent, `--gone --id X` only removes X,
  and `routine --host parent <kind> ...` records or clears Glimcastor's shared routines on every hosted story.
- `winddown` rings a story's push routine (webhook-triggered, so it never fires on its own once the route is gone)
  after marking the story deleted, keeps a monitor another live story uses, treats a monitor Parallel no longer knows
  as gone, keeps the webhook record until the relay step works, and tells the owner to keep a story bot that still
  runs another story. Writes to `tracker.json` take a per-story lock and re-read the file, so concurrent bots never
  lose an update.
- `status <slug> active` on a retired story needs `--reopen`. Slugs can't hold path parts.
- Tail Slap: `route rm` and `relay.forget` leave a 30-day tombstone, so a late webhook from a retired monitor is
  dropped instead of re-creating a heartbeat or retrying for 48 hours.

Cleanup routes (v0.3.1):
- Every routine prompt starts with `tracker.py gate <slug>` (Glimcastor's shared routines: `gate --host parent`). Exit 0
  runs, 3 skips quietly (paused), 5 means the story is gone: the routine deletes itself, or pauses itself if it can't.
- A story bot records its routines with `tracker.py routine <slug> <kind> --id|--paused|--gone`, and after a retire
  runs `tracker.py retired <slug>`, which prints its one-line reply for Glimcastor and what the owner still has to do.
- When the owner has deleted a story bot, Glimcastor runs `tracker.py retired <slug> --bot-deleted`.
- `tracker.py orphans` reports everything left behind, each with a `fix`: tagged monitors with no folder or replaced
  but still running, retired stories whose monitor still runs, live stories whose monitor is gone, retired story bots
  never told, leftover routines, stray relay routes. `orphans --cancel <id> --yes` cancels only monitors it reported.

## Modes, active hours and adopting existing bots (v0.4)

- **Modes.** `event` (alerts as news lands), `scheduled` (a digest) or `both`: alerts as news lands plus a daily or
  weekly digest. `brief` prints `schedule.digest_cron` and `schedule.sweep_cron` (`push_on` with Tail Slap: one backstop sweep a day at 09:00,
  `push_off` without: 09:00, 12:00 and 21:00). In `both`, an alert report never counts as the digest (`last_digest_at`), `mark <slug> hold <id>` saves an
  item for the digest, and `tracker.py digest <slug>` lists what alerts already sent since the last digest. The digest
  recaps those in one line each under `already sent`; `lint` fails a digest that puts an alerted link under
  `what changed` again (a re-alert).
- **Active hours.** `tracker.py hours <slug> set --window 07:00-23:00 --tz America/New_York [--days mon-fri] [--quiet hold|send] [--night-frequency 12h]`.
  Outside the window there are no stale notices (`events` reports `stale: false`, `stale open` defers). With `hold`
  (the default) the sweep and push gates (`gate <slug> --kind sweep|push`) skip, and the first sweep after the window
  opens picks up everything the monitor found overnight; the sweep cron starts at the window's opening (with Tail Slap that is the one daily sweep; without it, start, midday and
  the window's last hour). With `send`,
  alerts still go out at night. A digest whose hour falls in quiet hours goes out when the window opens.
  **Billing:** Parallel has no way to pause a monitor by the hour (`parallel-cli monitor create/update` take only a
  frequency), so a monitor keeps running, and billing, around the clock. `--night-frequency` is the only lever: the
  first sweep gate after the window closes sets the monitor to that cadence (`parallel-cli monitor update --frequency`)
  and the first one after it opens sets it back. `hours <slug> show` estimates the runs a day. Stale checks and Tail
  Slap's `freq_h` use the slower cadence, so a night gap never looks stale.
- **Adopt.** `tracker.py adopt <slug> --monitor <existing id> --agent-id <id> --agent-name <name> --title T --affects A
  [--mode both --hour 7] [--baseline-from state.md] [--old-routine name]... [--old-worker name] [--parallel-days 3] [--ext @file]`
  turns an existing Parallel monitor and an existing bot into a kit story. It reads the monitor (never creates one,
  and refuses a monitor a live story already uses), marks every event so far as seen (`--baseline none` to skip),
  imports the old notes into `baseline.md`, and prints `adopt_brief` for the bot. The kit routines then run in
  **shadow** next to the old routines and Worker: the gate says `shadow: true`, reports are drafted, linted and archived
  with `report --shadow`, and nothing is sent. After the parallel run, on the owner's yes, `tracker.py cutover <slug> --yes`,
  the old routines and Worker are retired, and the monitor's single webhook moves to Tail Slap (`hook`).

## Triggers and push sources (v0.5)

Parallel bills per run, and a monitor's own frequency is fixed (`1h`, `1d`, ...). The old per-story Workers kept a
monitor at `30d` and started runs themselves, only in the hours that mattered (PQC once a day at 8 ET, Crypto hourly
8-20 ET), and polled fast sources (news feeds, EDGAR, a price, X profiles) every 10 minutes between runs. Tail Slap now
does both for every story, so no story needs its own Worker:

- **Run triggers.** `monitor.trigger` in `tracker.json` (`adopt --trigger 8-20 [--trigger-days weekdays] [--trigger-minute 0]`,
  or `set <slug> monitor.trigger='{"hours":"8"}'`) makes Tail Slap `POST /v1/monitors/{id}/trigger` once in each listed
  local hour. Cost is one run per listed hour; the monitor's own frequency stays as a slow backstop. A trigger that fails
  until the end of its hour, or a triggered run that sends no webhook within 2 hours, rings `relay.stale` once (with the
  case). `hook` reports `freq_h` as the longest gap between triggers, so heartbeat checks stay tight.
- **Push sources.** Add `push` to an extension source (`rss`, `sec_edgar`, `price` with `via: "yahoo"`, or the
  relay-only `x_profiles`): `{"every_min": 10, "min_gap_min": 30, "hours": "6-22", "days": "weekdays"}`. Tail Slap polls it and
  rings the story's push routine with `{"type": "source.new", "source": <name>, "count": n}`, never content; the bot runs
  `tracker.py source run <slug> --name <name> --force` (or, for `x_profiles`, `relay.py items <route id> --source <name>`)
  and judges the items itself. `min_gap_min` batches a busy feed into fewer wakes. KV writes happen only on change.
- **rss** takes `urls` (up to 20, e.g. news-search feeds) plus `exclude` and `source_match` (outlet allowlist; items
  without an outlet pass). The same headline from several feeds is one item.
- **price** with `via: "yahoo"` is read by the kit (Yahoo's public chart, extended hours included); any other `via` is
  still read by the bot with that tool.
- `tracker.py relay <slug> show|apply|off` builds the schedule from `tracker.json` and puts it in Tail Slap with the
  admin key (`relay.py sched put|get|rm`). No Cloudflare token needed.

Adopt with no shadow run, when the owner says to switch now: `adopt ... --no-shadow --trigger 8`. `adopt` and
`cutover` print exact `cutover_steps` and a `cutover_brief` for the story bot, in an order that never drops an alert:
Glimcastor applies the Tail Slap schedule and pauses the old Worker's crons (`relay.py old-worker pause <name> --yes`,
backup saved, `resume` undoes it; the Worker keeps forwarding webhooks), then the story bot creates its kit routines,
adds its route, runs `hook` (the monitor's webhook moves to Tail Slap), pings, and only then deletes its old routines.
The owner deletes the paused Worker later; nothing in the kit deletes it.

## v0.5.2

- Stale checks: `events` takes the newer of the feed's newest completion and the monitor's `last_run_at` (it reads the
  monitor only when the feed looks stale), so a triggered monitor whose runs find nothing is no longer called stale.
- Held poller items: a poller with pending items held by `min_gap` now rings on the next 10-minute tick once the gap
  allows, instead of waiting for its own next fetch. Each poller records `last_poll`, `last_ok`, `last_ring`, `pending`
  and `err`; `relay.py sched get`, `relay.py health` (`poller_live`) and `tracker.py relay <slug> show` (`live`) print them.
  Liveness alone is saved at most hourly, to stay inside the free plan's KV writes.
- Routine ids: the id is the 12-character suffix of the routine's `ROUTINE_WEBHOOK_SECRET_<id>` env var, not its name or
  a UUID. List them: `env | grep -o '^ROUTINE_WEBHOOK_SECRET_[A-Za-z0-9]*' | cut -d_ -f4-`.
- Old routines an agent turn can't delete (schedule-only): pause them, then `tracker.py routine <slug> old --id <name>
  --paused` (or `--gone`). `cutover` prints an `owner_action`, and `orphans` lists paused or unrecorded ones until the
  owner deletes them.
- Per-story caps: `ext <slug> set caps.alerts_per_day=6` (also `tl_checks_per_day`, `x_reads_per_event`,
  `x_reads_per_day`) overrides the base caps; `set caps.alerts_per_day=6` still works. A call's `limits` and the base
  `tl` budget are separate counters: a custom timeline call counts under `call:<name>` only, never under `tl`.
- Lint: on a story with a labeled `signal`, the signal line plus a "What would flip it" section satisfies the why-check.
  `report.require_why: false` turns the check off.
- `tracker.py pushlog --body '<json>' [--webhook-id ID]` appends one normalized `_push_log.jsonl` line (local time,
  type, tracker, monitor, webhook id, plus `source`, `kind` and `count` for `source.new`).
- `relay.py deploy` records the deployed relay version in `_setup.json`; `relay.py health` defaults to its `relay_url`;
  `old-worker resume` also reads a saved Cloudflare `schedules` response as the backup.

## v0.5.5

Kit only (the relay stays `0.5.2`; no redeploy).
- Default sweep schedule: with Tail Slap one backstop sweep a day (`0 9 * * *`); without it three (`0 9,12,21 * * *`,
  morning, noon and night), in the owner's zone. Before: `0 9,21 * * *` and `0 8,12,16,20 * * *`. With active hours the
  sweep runs at the window's start with Tail Slap; without it at the start, midday and the window's last hour (the end
  hour with `quiet send` or a night cadence). `hold` still needs the sweep at the window's start.
- Existing stories keep their routine's cron until the bot changes it: re-read `tracker.py brief <slug>`
  `schedule.sweep_cron` and update `tracker-sweep` to `push_on` (Tail Slap) or `push_off`. Stale checks use the monitor's
  frequency or trigger gaps, not the sweep cadence, so they don't change.

## v0.5.4

Kit only (the relay stays `0.5.2`; no redeploy).
- `gate --kind check` (aliases `manual`, `check-now`): a manual "check now" is gated exactly like a sweep (quiet hours
  included) and the JSON adds `manual: true`. Before, these kinds were a skip (3).
- `tracker.py runlog <slug> --kind sweep|digest|push|check [--count NAME=N]... [--result quiet|sent|shadow] [--note S]`:
  one heartbeat line per run in `log.md` (e.g. "run sweep: monitor 0, sources 0, quiet"), plus `last_run` and
  `runs.<kind>` in `state.json`, so a quiet run leaves a trace.
- `command` sources: `{kit}` in the command is this kit's folder. New helper `sources/farside_btc.py [--days N]`: daily US
  spot BTC ETF net flows from Farside Investors (it answers 403 to plain clients, 200 to browser headers). One item per
  trading day (`farside-btc:<date>`), days still missing a fund are left out.

## v0.5.3

Kit only (the relay stays `0.5.2`; no redeploy).
- First digest: a story with no digest yet sends its first one at the first scheduled slot after it was created (an
  adopted story: after its cutover). Before, `due` said "due" on any sweep after the hour, so a story created or
  adopted in the afternoon could send a stray evening digest.
- Repeats: `lint` on an alert adds an advisory `repeats` list (exit stays 0) for "what changed" lines whose links all
  went out already, in this story's alerts (72h) or another active story's (48h). Drop the line, or keep one "also in
  <story>" line when this story has its own angle. Price and data pages reused on every alert are fine.

## Customizing a story

Every Watch has a baseline, a bar, at least one input (sources and/or an optional monitor), and report rules, and may have **extensions**: a declarative
`extensions` block in `tracker.json` that the kit validates and the story bot follows on every run. Extensions override
the defaults, except the **hard floor**, which no extension removes and `lint` enforces:

- every fact needs a source the bot opened this run;
- never trade, place orders or move money (a lean is an opinion label, never an instruction);
- X is read-only: no posts, replies, likes, reposts, follows or DMs.

```bash
python3 tracker.py ext <slug> show                       # the block, its validation and the bot's instructions
python3 tracker.py ext <slug> set --file ext.json        # replace the block (validated; nothing saved on an error)
python3 tracker.py ext <slug> set report.max_words=180 'report.lint={"allow":["buy"]}'
python3 tracker.py ext <slug> add sources '{"name":"fed","type":"rss","url":"https://www.federalreserve.gov/feeds/press_all.xml"}'
python3 tracker.py ext <slug> rm calls confirmations
python3 tracker.py ext <slug> schema                     # the JSON schema
```

| Key | What it does |
|---|---|
| `skills` | extra skills the story bot loads every run (e.g. a price-check skill it owns) |
| `plugins` | plugins the bot needs (`name`, optional `id`, `why`); the brief tells it to check they're connected |
| `sources` | inputs the kit or bot fetches, each with `name`, `type`, optional `every` (`30m`, `3h`, `1d`), `active_hours` (`story`, `always` or its own window), `first_run` (`baseline` default on Watch/Custom, `emit` default on Reading List) |
| `report` | `max_words`, `digest_max_words`, `require_why`, `style`, extra `sections` (`name`, `required`, `facts`, `in`), a labeled `signal`, and `lint` `ban` / `allow` word lists |
| `calls` | named steps the bot runs on `sweep`, `push`, `digest` or `every` run (free text, or a `skill`), optionally with `limits` (`per_event`, `per_day`); shown in the brief and `status` |
| `notes` | free text for the bot |

Call limits (v0.5.1). A call may carry `limits`: `{"name": "x-check", "when": "push", "do": "...", "limits": {"per_event": 3, "per_day": 4}}`.
The brief and `ext show` tell the bot to run `tracker.py budget <slug> call:x-check --use 1 --event <event id>` before each use;
exit 3 means skip the call. `budget` counts per day (resets at local midnight) and per event, prints `used`, `cap`, `left`, and
`gate` and `status` print `budget_left` (x, tl, alert and each call with a `per_day`). `budget <slug> x --event <id>` now also
enforces the story's `caps.x_reads_per_event` (default 3). A call without `limits` is never capped.

Source types. `tracker.py source run <slug>` fetches the kit-run ones when due and queues new items as events with ids
`src:<name>:...` and a `source` field, in the same pending list and dedup as monitor events (`mark` works the same):
- `url`: fetch a page and report new sentences (or items matched by a regex `pattern`).
- `rss`: RSS or Atom; `match` filters titles.
- `sec_edgar`: `cik` and `forms`; reads `data.sec.gov/submissions/CIK##########.json`. EDGAR needs a plain
  `Name email@domain` User-Agent (`user_agent`, `$TRACKER_SEC_USER_AGENT` or `sec_user_agent` in `_setup.json`); URLs or
  parentheses in it get a 403.
- `command`: any command whose JSON stdout is a list of `{id, title, url, date, content}`.

The bot runs the ones that need its own tools and records the results with `tracker.py source record <slug> <name> <json>`:
- `x_search`: the built-in X search (read-only), filtered with `xfilter`, then recorded (deduped by post id).
- `x_profiles`: Tail Slap polls X profile pages (via Parallel Extract, requires `push` and `PARALLEL_API_KEY`); bot pulls via `relay.py items <route id>`.
- `bot_fetch`: bot-run personal signal, plugin read, or scheduled web search (built-in or on-demand Parallel), recorded via `source record` (`--empty` / `--error` supported).
- `price`: a quote from a named tool or skill (`via`); the kit flags a move of `threshold_pct` or more vs the last
  alerted price (and vs `prev_close` when listed and no price alert went out today). Marking that event `alert` makes
  the price the new reference.

Watch and Custom sources default to `first_run: "baseline"` (Reading Lists default to `"emit"`). `source list <slug>` shows cadence, last run and errors; `orphans` lists a source
that failed 3 runs in a row.

Signals. A story can opt into a labeled opinion, such as Crypto Watch's lean:
`"signal": {"kind": "lean", "labels": ["bullish","bearish","neutral"], "require_sources": true, "confidence": true, "disclaimer": "opinion, not advice"}`.
`lint` then accepts one line like `lean (opinion, not advice): bearish, medium (~55%), per [farside](https://...)`. It needs
exactly one label, the disclaimer, a confidence if asked, and a source link on the line or right under it. Stories
without the opt-in still fail on `buy`, `sell`, `bullish` and `bearish`. Advice to trade (`you should sell`, `buy now`),
claims of trades or money moves, and X writes fail in every story, the lean line included.

### The four Watch bots as extensions

These are the live configs (v0.5), with long lists cut here; the full files are in the release notes.

PQC Watch (`adopt --trigger 8 --old-worker pqc-hook`; its old X poll was off):
```json
{"sources": [
  {"name": "x-accounts", "type": "x_search", "every": "3h", "active_hours": {"start": "07:00", "end": "21:00", "tz": "America/New_York"},
   "query": "(from:lopp OR from:AnthropicAI OR from:OpenAI) (quantum OR post-quantum OR PQC OR ML-KEM OR ML-DSA) -is:retweet", "min_likes": 20},
  {"name": "ietf-pquip", "type": "rss", "url": "https://datatracker.ietf.org/feed/group-changes/pquip/", "every": "12h"},
  {"name": "nist-cyber", "type": "rss", "url": "https://www.nist.gov/news-events/cybersecurity/rss.xml", "every": "6h", "match": "quantum|post-quantum|cryptograph"}],
 "report": {"sections": [{"name": "by topic", "facts": true}]}}
```

World Watch (`--mode both --hour 7 --trigger 7,9,11,13,15,17,19,21,23`, `hours set --window 07:00-23:00 --quiet hold`):
```json
{"sources": [{"name": "x-theaters", "type": "x_search", "every": "2h", "query": "(from:LloydsList OR from:AJEnglish) (ceasefire OR blockade OR strait OR tanker) -is:retweet"},
             {"name": "fed-press", "type": "rss", "url": "https://www.federalreserve.gov/feeds/press_all.xml", "every": "6h", "match": "rate|monetary|emergency"}],
 "report": {"digest_max_words": 400, "sections": [{"name": "by theater", "required": true, "in": "digest"}, {"name": "economic impact", "required": true, "in": "digest"}]},
 "calls": [{"name": "chokepoints", "do": "check the chokepoint lines in baseline.md (Hormuz, Bab el-Mandeb, Suez) against what arrived"}]}
```

Crypto Watch (`--trigger 8-20`; the lean, and its old Worker's X poll as an `x_profiles` push source):
```json
{"sources": [{"name": "x-poll", "type": "x_profiles", "max_age_min": 240, "max_cands": 10, "urgent_likes": 8000,
              "rules": [{"h": ["FarsideUK"], "kw": ["TOTAL NET FLOW"], "keep": ["FarsideUK"], "every": 60},
                        {"h": ["coinglass_com", "cryptoquant_com", "lookonchain"], "kw": ["liquidations", "ETF", "outflows"], "minLikes": 60, "every": 60}],
              "push": {"every_min": 60, "min_gap_min": 180, "hours": "8-20"}},
             {"name": "btc-price", "type": "price", "symbol": "BTC-USD", "threshold_pct": 5, "via": "yahoo", "reference": ["last_alert"]}],
 "report": {"signal": {"kind": "lean", "labels": ["bullish", "bearish", "neutral"], "require_sources": true, "confidence": true, "disclaimer": "opinion, not advice"},
            "lint": {"allow": ["buy", "sell"]}},
 "calls": [{"name": "confirmations", "do": "update the 4-row confirmation table in baseline.md; never place orders"}]}
```

NVDA Watch (`--trigger 8`; its old Worker's 10-minute poller as three push sources):
```json
{"sources": [{"name": "news", "type": "rss", "urls": ["https://www.bing.com/news/search?q=Nvidia&format=rss&qft=sortbydate%3d%221%22", "https://feeds.finance.yahoo.com/rss/2.0/headline?s=NVDA&region=US&lang=en-US"],
              "match": "^(?=.*\\b(nvidia|nvda|huang)\\b)(?=.*(probe|subpoena|lawsuit|downgrade|price target|10-?q|export licen[cs]e))", "exclude": "\\?\\s*$|stocks? to buy",
              "source_match": "reuters|bloomberg|cnbc|wsj|yahoo", "push": {"every_min": 10, "min_gap_min": 30}},
             {"name": "sec-edgar", "type": "sec_edgar", "cik": "1045810", "forms": ["8-K", "10-Q", "10-K", "NT 10-Q", "SC 13D"], "user_agent": "Owner Name owner@example.com", "push": {"every_min": 10}},
             {"name": "nvda-price", "type": "price", "symbol": "NVDA", "threshold_pct": 5, "via": "yahoo", "reference": ["last_alert", "prev_close"],
              "push": {"every_min": 10, "hours": "4-19", "days": "weekdays"}}],
 "calls": [{"name": "price-line", "do": "add one price line (last trade, % vs the last alert price) to every alert, read-only"}]}
```

## Files

| File | What it does |
|---|---|
| `tracker.py` | Per-story config and state under `/workspace/trackers/<slug>/`. Commands: `setup`, `new`, `set`, `events` (catch-up on monitor events by event id), `mark`, `budget` (daily caps), `stale` (one notice per stale episode), `opened`, `xfilter`, `report`, `due`, `list`, `status`, `log`, `runlog`, `pushlog`, `lint` (report checks: unopened links, facts without links, filler, forecast and trading words, length, the story's report extensions and the hard floor), `sent`, `interests`, `hook` (point a monitor at the relay), `brief` (story bot persona, brief and crons), `gate` (routine self-check), `routine`, `retired`, `winddown`, `orphans`, `adopt`, `cutover`, `eject`, `relay` (Tail Slap schedule: run triggers and push sources), `ext` (extensions), `source` (extra sources), `hours` (active hours), `digest` (recap for mode both), `selfcheck`. Run `python3 tracker.py --help` for usage. |
| `templates/` | The story bot's profile description, first-wake brief, adopt brief (shadow run) and cutover brief (no shadow, or after it), filled in by `tracker.py brief`, `adopt` and `cutover`. |
| `xfilter.py` | Filters a saved X search or timeline result down to new posts that pass keep-handles, keywords and a like threshold, and dedups across reads. Usually called through `tracker.py xfilter`. |
| `sign_probe.py` | Sends one request signed the way Parallel signs monitor webhooks. Reads `PARALLEL_WEBHOOK_SECRET` from the environment and never prints it. |
| `relay/relay.py` | Deploys and operates Tail Slap on your own Cloudflare account: `doctor`, `subdomain`, `deploy`, `secrets`, `admin-key`, `route add/rm/ls/ping`, `sched put/get/rm`, `items`, `old-worker show/pause/resume`, `health`, `probe`, `forget`, `bundle`, `teardown`. |
| `relay/src/` | The relay Worker. `index.ts` is the entry; `relay.ts` has the webhook logic; `sched.ts` the v0.5 run triggers and push pollers; `xpoll.ts` the X-profile poll (vendored from the old per-story Workers). |
| `relay/test/run.mjs`, `relay/test/sched.mjs` | 116 offline Worker tests (`cd relay && npm i && npm test`). |
| `tests/test_kit.py`, `tests/v040_tests.py` … `tests/v070_tests.py`, `tests/v060_daily_digest_parity.py` | Offline tests with a fake Parallel CLI, a fake Parallel SDK, a fake wrangler, a fake Tail Slap admin API, a fake Cloudflare schedules API and local EDGAR/Yahoo stand-ins. |

## Tail Slap (the real-time Cloudflare relay)

Beavers slap their tails as an alarm; Tail Slap is the optional Cloudflare push doorbell for fast pollers (`story_*`
routes in `--poller-only` mode, no Parallel account required) and Parallel monitor webhooks (`monitor_*` routes in
`--full` mode). Parallel signs its monitor webhooks (Standard Webhooks HMAC) but can't add HTTP headers; a Grok Bot
routine webhook only accepts `Authorization: Bearer <sender key>`. The relay sits between them:

- It verifies Parallel's signature, dedups on `webhook-id` in KV, and forwards a small doorbell
  (`tracker`, `type`, `monitor_id`, `event_group_id`) to the routine with the bearer key. It forwards
  `monitor.event.detected` and `monitor.execution.failed`, and only for monitors whose metadata has a `tracker` key
  (or the ids in `ALLOWED_MONITOR_IDS`).
- Heartbeat: every verified webhook, completions included, records when that monitor last ran. The newest webhook time wins, so out-of-order or retried webhooks never move it back. An hourly cron sends
  one `relay.stale` doorbell when a monitor has been silent for max(2 x freq, freq + 3h) (from metadata `freq_h`),
  and one `relay.recovered` when it speaks again. The cron runs every 10 minutes (v0.5) and also runs the schedules.
- Schedules (v0.5): per monitor, run triggers in listed local hours and push pollers (`feed`, `sec_edgar`, `price`,
  `x_profiles`) that ring `source.new` doorbells. Set them with `tracker.py relay <slug> apply` (admin ops
  `sched_put`/`sched_get`/`sched_del`, `items` for X-profile candidates). Retiring a route drops its schedule too.
- Fails loud & minimal public `/health` (v0.6): missing secrets return 503 naming them (never values). A KV error or a failed forward returns 5xx, so Parallel retries for up to 48h. Public `GET /health` runs 1 KV `get()` probe (0 `list()` ops) and returns only `{ok, version, missing, modes, kv}` — exposing zero monitor IDs, poller names, schedules, or secrets. Full diagnostics (`monitors`, `routes`, `stale`, `heartbeats`, `schedules`, `last_forward`, `last_error`) sit behind authenticated `POST /admin/routes {"op": "health"}` via `python3 relay/relay.py health` (use `--rescan` to rebuild KV index keys, or `--public` to probe public `/health`).
- `relay.forget`, signed with the same secret, removes a cancelled monitor from the heartbeat list and its route.
- Routes (v0.3): one relay serves every story bot. Each monitor can have its own route (routine URL + sender key) in KV.
  The story bot registers it with `POST /admin/routes` and the `RELAY_ADMIN_KEY` bearer, through
  `relay.py route add <monitor> --routine-id <id> --routine-url <url> --tracker <slug>`. It reads its own sender key
  from `$ROUTINE_WEBHOOK_SECRET_<id>` and the admin key from a 0600 file on the box, so it needs no Cloudflare token.
  `<id>` is the short (12-character) suffix of that env var name, not the routine's name or a UUID; list them with
  `env | grep -o '^ROUTINE_WEBHOOK_SECRET_[A-Za-z0-9]*' | cut -d_ -f4-`. If it matches nothing, `route add` tries the
  routine URL's last path part, then the shell's only `ROUTINE_WEBHOOK_SECRET_*`; several and no match is an error that lists the ids.
  Reads of a new route can lag up to a minute (KV is eventually consistent), so `route add` polls until it is visible and
  `route get` does too when the route is missing (`--wait 0` for a single read).
  A monitor with no route uses the default routine (`ROUTINE_WEBHOOK_URL` + `ROUTINE_SENDER_KEY`, the v0.2 setup); with
  neither, the relay answers 503 so Parallel retries until the route exists. `route ping` sends a test doorbell down a
  route (the Worker waits up to 20s for a cold routine and retries; the CLI retries 3 times with backoff). Route lists show hosts and story slugs, never keys or full URLs.

`tracker.py hook <slug>` sets a monitor's webhook to the relay with all three event types and adds `freq_h` to its
metadata. `parallel-cli --webhook` subscribes only `monitor.event.detected`, which would leave the heartbeat blind.

Deploy (Cloudflare free plan is enough):

```bash
export CLOUDFLARE_API_TOKEN=...   # scoped token: Workers Scripts Edit, Workers KV Storage Edit, Account Settings Read
python3 relay/relay.py doctor                 # proves the token can reach the account; lists the accounts it sees if not
python3 relay/relay.py deploy                 # --poller-only for zero-Parallel RSS/SEC/price push, or default --full
python3 relay/relay.py admin-key              # route mode: 0600 key file on the box + RELAY_ADMIN_KEY on the Worker
PARALLEL_WEBHOOK_SECRET=... python3 relay/relay.py secrets   # only needed in --full mode (Parallel webhooks)
python3 relay/relay.py health https://tail-slap.<you>.workers.dev/ --wait 60
python3 relay/relay.py probe  https://tail-slap.<you>.workers.dev/   # default route only; story bots use `route ping`
python3 relay/relay.py teardown --yes         # Worker + KV + admin key file, then re-lists: verified_zero
```

After the deploy is verified you can delete the Cloudflare token: routes, pings, health and probes don't use it. You'll
need a new token only to redeploy, rotate the admin key or tear the relay down.

The Worker is named `tail-slap` unless `--name`, `$RELAY_NAME` or `push.worker` in `_setup.json` says otherwise, so installs
made as `tracker-relay` keep working. Under Account Resources, pick the exact account for the relay: the form defaults to
whichever account is selected in the dashboard, and `doctor` fails if the token can't reach `CLOUDFLARE_ACCOUNT_ID`.
For the routine's sender key, `relay.py secrets --routine-id <id> --routine-url <url>` reads it from the environment
variable `ROUTINE_WEBHOOK_SECRET_<id>` instead of a card. A token with those permissions can be pre-filled from
`https://dash.cloudflare.com/profile/api-tokens?permissionGroupKeys=%5B%7B%22key%22%3A%22workers_scripts%22%2C%22type%22%3A%22edit%22%7D%2C%7B%22key%22%3A%22workers_kv_storage%22%2C%22type%22%3A%22edit%22%7D%2C%7B%22key%22%3A%22account_settings%22%2C%22type%22%3A%22read%22%7D%5D&accountId=%2A&zoneId=all&name=tail-slap`.
An existing `wrangler login` works too. Without the relay, the bot's scheduled sweep reads monitor events from the
Parallel API, so nothing is missed; reports just arrive at the sweep cadence.

## License

MIT
