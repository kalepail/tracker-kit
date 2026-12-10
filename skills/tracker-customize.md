---
name: tracker-customize
kit_version: v1.0.0
description: >-
  Add or tune optional modules on any story: generic HTTP/script/bot sources
  (rss, json, url, command, x_search, bot_fetch), living interest profiles,
  opt-in cross-bot dedup, report kinds (alert, digest, reading-list, custom),
  labeled signals, lint packs, active hours, adoption, or ejecting to custom.
---
# Customize a story

Kit `v1.0.0`. `K=/workspace/trackers/kit/tracker.py`.
Every story keeps the 5 core obligations (`CHARTER.md`); every module below is opt-in and validated before saving (`$K ext <slug> schema` prints the full JSON schema).

## Extensions (`ext`)
- Inspect: `$K ext <slug> show`.
- Edit: prefer `$K ext <slug> add|rm <skills|plugins|sources|calls|sections|ban|allow> '<json>'` and `$K ext <slug> set 'KEY=JSON'` (e.g. `report.max_items=8`, `report.kind='"custom"'`) so existing defaults stay intact. `$K ext <slug> set --file ext.json` replaces the entire `extensions` block.
- Report tuning: `kind` (`alert`, `digest`, `reading-list`, or neutral `custom`), `max_words`, `digest_max_words`, `max_items`, `min_items`, `no_framing`, `require_opened` (`false` allowed on `reading-list` and `custom`), `require_why`, `require_note` (default `true` on `reading-list`), `sections`, `signal` (generic labeled status/opinion with `kind`, `labels`, `disclaimer`, `confidence`, optional `companion_section`), `lint.packs` (`["trading"]`, `["slop"]`), `lint.ban`, `lint.allow`, `style`.

## Generic sources & bot-owned scripts
Every source produces normalized items `[{"id","title","url","date","content"}]` (optional `author`/`outlet`):
- **`rss`** (kit + Tail Slap `push`): RSS, Atom, or RDF feed(s) via `url` or `urls` (up to 20), case-insensitive regexes `match`/`exclude`/`source_match`, optional `max_bytes` (default 15 MB, max 25 MB).
- **`json`** (kit + Tail Slap `push`): any public HTTPS JSON API (optional non-secret `headers`, no auth/secret headers in `tracker.json`; optional `max_bytes`):
  - *List mode:* `{"name":"releases","type":"json","url":"https://api.github.com/repos/org/repo/releases","id_field":"tag_name","title_field":"name","url_field":"html_url","date_field":"published_at","content_field":"body","push":{"every_min":10}}` (add `items_path` for nested arrays, e.g. `"data.items"`, and optional `match`/`exclude`).
  - *Numeric threshold mode:* `{"name":"metric","type":"json","url":"https://...","value_path":"data.latency_ms","ref_path":"data.baseline_ms","threshold_pct":15,"label":"API latency","link_url":"https://status.example.com","push":{"every_min":10}}` (flags moves ≥ `threshold_pct` vs last alerted value or `ref_path`).
- **`url`** (kit + Tail Slap `push`): webpage text diff or regex `pattern` extraction (`{"name":"changelog","type":"url","url":"https://...","pattern":"v[0-9]+\\.[0-9]+\\.[0-9]+","push":{"every_min":30}}`).
- **`command`** (kit-run, upgrade-safe scripts): place per-bot scripts in `/workspace/trackers/<slug>/scripts/` and add `{"name":"...","type":"command","command":"python3 {scripts}/fetch.py","timeout":30}` (supports `{scripts}`, `{story}`, `{kit}`). `install.sh` swaps only `kit/`, so bot scripts survive upgrades. Runs with a scrubbed allow-listed env (`PATH`, `HOME`, `USER`, `LANG`, `TZ`, `TMPDIR`, `PYTHON*`, `TRACKER_*`); optional `env_allow` passes non-secret vars while blocking fleet secrets (`CLOUDFLARE_*`, `PARALLEL_*`, `RELAY_ADMIN_*`, `ROUTINE_WEBHOOK_SECRET_*`).
- **`x_search`** (bot-run, `$0` built-in `x`): `{"name":"x-acct","type":"x_search","query":"from:<handle>","keep":["<handle>"],"min_likes":0,"every":"4h"}` (filtered via `xfilter` in the owner's timezone).
- **`bot_fetch`** (bot-run): plugin/connector signals or scheduled web searches (`{"name":"...","type":"bot_fetch","plugin":"...","how":"..."}`), recorded via `$K source record <slug> <name> '<json>'` (or `--empty` / `--error "<msg>"` so `orphans` tracks repeated failures).
  - *Scheduled web search (`$0` built-in):* `{"name":"web","type":"bot_fetch","every":"1d","how":"run a dated built-in web search for '<query>'; open 1-3 primary links and record opened"}` *(add `"plugin":"Parallel"` and `parallel-cli search --mode fast --max-results 5 --json` only when on-demand Parallel is approved)*.
- **Cadence & `first_run`:** `"every"` controls eligibility on a wake (it does not create wakes without `push` + Tail Slap) — omit it on daily scheduled bots to avoid cron-drift skips. Preview safely with `$K source run <slug> --dry-run`. `reading-list` sources default to `"first_run": "emit"`; Watch and Custom sources default to `"first_run": "baseline"`. Adding a `push` block on `rss`, `json`, or `url` lets Tail Slap poll between sweeps (`$K relay <slug> apply`).

## Living interest profile (`interests`)
Set `interest_profile` (`{"file": "<path>/interests.md"}` or `--interest-profile default` on `new`):
- `$K interests <slug> show [--init]` reads the profile and owner feedback lines.
- `$K interests <slug> feedback --more "<topic>" --less "<topic>" --note "<note>"` appends dated owner preferences under `## Owner feedback`.
- `$K interests <slug> update --file <md>` refreshes rolling active threads while preserving `## Owner feedback` verbatim under a file lock.

## Per-bot dedup & opt-in read groups (`sent`)
Each bot owns its own append-only sent log (`<story>/sent.jsonl` by default, or `dedup.sent_file`):
- Configure `dedup`: `{"own_days": 30, "read_from": [{"slug": "<other-bot>", "days": 7, "kinds": ["alert"]}]}`.
- Watchers cross-read other Watchers' alerts for 48h by default while leaving reading lists unread unless opted in; reading lists and custom bots can opt into reading specific Watchers' alerts.
- CLI: `$K sent <slug> check <urls...|--file F>`, `$K sent <slug> record ...`, `$K sent <slug> list [--days N]`. Canonicalizes redirects, strips host-scoped tracking params, and matches X posts by status ID (`x:<id>`).

## Active hours & modes
- `$K hours <slug> set --window 07:00-22:00 --tz <Zone> [--days mon-fri] [--quiet hold|send] [--night-frequency 12h]`. Invert user-phrased quiet hours ("quiet 10pm–7am" -> `--window 07:00-22:00`) and confirm `--tz`. On monitor-free stories, active hours hold alerts cleanly at `$0`. `--night-frequency` and `$K hours <slug> apply` are Parallel-monitor-only.
- Modes: `event` (alerts), `scheduled` (periodic brief), or `both` (alerts plus recap digest).

## Adopt an existing bot or eject to custom
- **Adopt:** `$K adopt <slug> --monitor <id> ...` or `$K adopt <slug> --no-monitor --profile watch|reading-list|custom --retirement unenroll ...`. Dry-run first (`--dry-run`); use shadow mode (`--parallel-days 3`) until parity looks right, then `$K cutover <slug> --yes`.
- **Eject (`profile: "custom"`):** `$K eject <slug> --yes [--retirement unenroll] [--keep-format]` switches a bot to `profile: "custom"` and neutral `report.kind: "custom"` (unless `--keep-format`) so it runs bespoke prompts, scripts, and formats while staying visible in `list`, `status`, `orphans`, and `winddown`.
