---
name: tracker-customize
kit_version: v0.7.2
description: >-
  Add or tune optional modules on any story: bot-owned scripts and bot_fetch
  sources, living interest profiles, opt-in cross-bot dedup, report kinds or
  labeled leans, active hours, adopting existing bots (with or without a
  monitor), or ejecting a bot to custom.
---
# Customize a story

Kit `v0.7.2`. `K=/workspace/trackers/kit/tracker.py`.
Every story keeps the 5 core obligations (`CHARTER.md`); every module below is opt-in and validated before saving (`$K ext <slug> schema` prints the full JSON schema).

## Extensions (`ext`)
- Inspect: `$K ext <slug> show`.
- Edit: prefer `$K ext <slug> add|rm <skills|plugins|sources|calls|sections|ban|allow> '<json>'` and `$K ext <slug> set 'KEY=JSON'` (e.g. `report.max_items=8`) so profile defaults stay intact. `$K ext <slug> set --file ext.json` replaces the entire `extensions` block.
- Report tuning: `kind` (`alert`, `digest`, `reading-list`), `max_words`, `digest_max_words`, `max_items`, `min_items`, `no_framing`, `require_opened` (`false` is allowed for `reading-list` only), `require_why`, `sections`, `signal` (labeled opinion with disclaimer + opened source), `lint.ban`, `lint.allow`, `style`.

## Bot-owned scripts & sources
- **Upgrade-safe scripts (`command`):** place per-bot scripts in `/workspace/trackers/<slug>/scripts/` and add `{"name":"...","type":"command","command":"python3 {scripts}/fetch.py","timeout":30}` (supports `{scripts}`, `{story}`, `{kit}`). `install.sh` swaps only `kit/`, so bot scripts survive upgrades.
- **Scrubbed environment:** `command` sources run with an allow-listed environment (`PATH`, `HOME`, `USER`, `LANG`, `TZ`, `TMPDIR`, `PYTHON*`, `TRACKER_*`). Optional `env_allow` passes specific non-secret env vars while blocking fleet secrets (`CLOUDFLARE_*`, `PARALLEL_*`, `RELAY_ADMIN_*`, `ROUTINE_WEBHOOK_SECRET_*`). For authenticated external tools (X bookmarks, private GitHub), prefer a `bot_fetch` source via the bot's read-only plugin/OAuth tool rather than putting tokens into script environments.
- **`bot_fetch` sources:** declare plugin/tool-driven signals or scheduled web searches with `{"name":"...","type":"bot_fetch","plugin":"...","how":"..."}`. Record runs via `$K source record <slug> <name> '<json>'` (or `--empty` / `--error "<msg>"` so `orphans` tracks repeated failures).
  - *Scheduled web search (`$0` built-in):* `{"name":"web","type":"bot_fetch","every":"1d","how":"run a dated built-in web search for '<query>'; open 1-3 primary links and record opened"}` *(add `"plugin":"Parallel"` and `parallel-cli search --mode fast --max-results 5 --json` only when on-demand Parallel is approved)*.
  - *Public X Watch example:* `{"name":"x-acct","type":"x_search","query":"from:<handle>","keep":["<handle>"],"min_likes":0,"every":"4h"}` (or set story `x.keep` so low-like official posts pass `xfilter`).
- **Item schema & `first_run`:** both `command` stdout and `bot_fetch` `source record` expect a JSON list of items `[{"id":"...","title":"...","url":"...","date":"YYYY-MM-DD","content":"..."}]` (optional `author`). `"every"` controls eligibility on a wake (it does not create wakes without `push` + Tail Slap) — omit it on daily scheduled bots to avoid cron-drift skips. Test scripts safely with `$K source run <slug> --dry-run`. `reading-list` sources default to `"first_run": "emit"` (ready on run 1); Watch and Custom sources default to `"first_run": "baseline"` (set `"first_run": "emit"` if existing recent items should surface on run 1).
- **Kit-run & push sources:** `url`, `rss` (`urls`, case-insensitive Python regexes `match`/`exclude`/`source_match` with lookaheads supported, optional `max_bytes` default 15 MB / max 25 MB for large feeds), `sec_edgar` (needs plain `Name email@domain` User-Agent), `price` (`via: "yahoo"` runs in kit; other `via` runs in bot), and `command`. Adding a `push` block on `rss`, `sec_edgar`, `price (yahoo)`, or `x_profiles` lets Tail Slap poll between sweeps (`$K relay <slug> apply`; `x_profiles` requires `PARALLEL_API_KEY` on Tail Slap).

## Living interest profile (`interests`)
Set `interest_profile` (`{"file": "<path>/interests.md"}` or `--interest-profile default` on `new`):
- `$K interests <slug> show [--init]` reads the profile and owner feedback lines.
- `$K interests <slug> feedback --more "<topic>" --less "<topic>" --note "<note>"` appends dated owner preferences under `## Owner feedback`.
- `$K interests <slug> update --file <md>` refreshes rolling active threads while preserving `## Owner feedback` verbatim under a file lock.

## Per-bot dedup & opt-in read groups (`sent`)
Each bot owns its own append-only sent log (`<story>/sent.jsonl` by default, or `dedup.sent_file` to preserve an existing file). No shared fleet-wide write log is needed:
- Configure `dedup`: `{"own_days": 30, "read_from": [{"slug": "<watcher>", "days": 7, "kinds": ["alert"]}]}`.
- Asymmetric opt-in keeps Watchers fast and independent (Watchers cross-read other Watchers' alerts for 48h, and leave reading lists unread unless explicitly opted in), while reading lists can opt into reading Watchers' alerts so the owner doesn't get duplicates.
- CLI: `$K sent <slug> check <urls...|--file F>`, `$K sent <slug> record ...`, `$K sent <slug> list [--days N]`. Canonicalizes aggregator redirects, strips tracking params, and matches X posts by status ID (`x:<id>`). Dedup matches exact canonical URLs and X status IDs (not fuzzy topics).

## Active hours & modes
- `$K hours <slug> set --window 07:00-22:00 --tz <Zone> [--days mon-fri] [--quiet hold|send] [--night-frequency 12h]`. Invert user-phrased quiet hours ("quiet 10pm–7am" -> `--window 07:00-22:00`) and confirm `--tz`. On monitor-free stories, active hours hold alerts cleanly at `$0`. `--night-frequency` and `$K hours <slug> apply` are Parallel-monitor-only (Parallel cannot pause monitors by the hour; only `--night-frequency` reduces overnight billing).
- Modes: `event`, `scheduled`, or `both` (alerts plus recap digest).

## Adopt an existing bot or eject to custom
- **Adopt:** `$K adopt <slug> --monitor <id> ...` (existing Watcher) or `$K adopt <slug> --no-monitor --profile watch|reading-list|custom --retirement unenroll ...` (existing monitor-free bot). Dry-run first (`--dry-run`); use shadow mode (`--parallel-days 3`) until parity looks right, then `$K cutover <slug> --yes`.
- **Eject (`profile: "custom"`):** `$K eject <slug> --yes [--retirement unenroll]` lets a bot run bespoke prompts, scripts, and custom routine kinds while staying visible in `list`, `status`, `orphans`, and `winddown`.
