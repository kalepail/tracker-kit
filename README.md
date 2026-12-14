# tracker-kit

Helper scripts that power **Glimcastor**, a `$0`, zero-API-key Grok Bot parent orchestrator for read-only monitoring and
curated-update bots across any domain: Watchers (RSS/Atom, JSON APIs, URL diffs, local scripts, X search, scheduled web
search, or optional [Parallel](https://parallel.ai) monitors), curated Reading Lists / Digests, and custom/ejected
read-only bots. Plain Python 3 (standard library only), plus an optional Cloudflare Worker (TypeScript) called Tail Slap
for fast push triggers (works with or without Parallel).

## Glimcastor

The name joins Glimfeather, the owl in C. S. Lewis's *The Silver Chair*, with Castor, the Latin word for beaver and the
genus name (in French, Mr. and Mrs. Beaver are M. et Mme Castor). Glimcastor is a beavowl, pronounced GLIM-kas-tor.
The owl picks up faint signals; the beaver shapes the flow: the dam is catch-up, filtering, dedup and link checks.

> Glimcastor builds a dam wherever the news runs too fast. He listens from the lodge and slaps his tail when something worth reporting comes through.

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/kalepail/tracker-kit/v1.0.3/install.sh -o /tmp/tracker-kit-install.sh \
  && bash /tmp/tracker-kit-install.sh v1.0.3 /workspace/trackers/kit
```

This installs the pinned release `v1.0.3` into `/workspace/trackers/kit/`. It refuses mutable branch fallbacks by
default (`TRACKER_KIT_ALLOW_BRANCH=1` is dev-only), supports optional `TRACKER_KIT_SHA256=<sha256>` tarball pinning,
checks every file (including `CHARTER.md` and `skills/tracker-*.md`) against `SHA256SUMS`, keeps any previous copy as
`kit.prev-<timestamp>`, and runs the offline self-check on the new copy before swapping it in (a failed check leaves
the old kit in place). `TRACKER_KIT_TARBALL=<file>` installs from a local tarball. No git and no GitHub login needed.
Full offline tests: `python3 tests/test_kit.py`.

Upgrading: run the same two lines with the new tag. Only `kit/` is replaced. Your config, state, per-bot sent logs,
interest profiles, and bot-owned scripts live outside it (`_setup.json`, `_relay/`, and `<slug>/` including
`<slug>/scripts/` under `/workspace/trackers/`), so an upgrade never touches them. Every bot on the box shares one kit,
so upgrade once.

Relay version: `RELAY_VERSION` is `1.0.2` (`feed`/`json`/`url` push; feed `headers` & `dedup_by`; `push.urgent`;
same-tick doorbell coalesce; error ring + 2-strike threshold failures). Redeploy (`python3 relay/relay.py deploy`) to
pick up Worker `1.0.2`. Older `1.0.0+` Workers keep working for plain `url`/`json` push; `0.6.1+` for plain `feed` +
monitor routes. Routes, secrets, mode, and heartbeats carry over automatically.

## v1.0.3: Feed headers & ID dedup, urgent bypass, coalesce, duplicate guard & error ring

- **Feed `headers` & `dedup_by: "id"`:** `rss` sources (and Tail Slap `feed` pollers) accept optional non-secret `headers` (e.g. a declared `User-Agent` for publishers, registries, or government feeds that require bot contact headers) and optional `dedup_by: "id"` (for structured feeds whose entries share repeated generic titles).
- **`push.urgent`:** optional regex on `feed` and `json` list pollers; matching titles bypass `min_gap_min` only (hours still apply — overnight matches wait for the next in-window wake; when an urgent match rings, held non-urgent items from that poller release in the same wake).
- **Same-tick doorbell coalesce:** pollers for one story ringing in the same cron tick merge into one `source.new` with `sources: [{name, kind, count}]` (keeping top-level `source`/`count` for BC; singleton doorbells stay unchanged).
- **Duplicate guard & pending claims:** `report --kind alert` hard-blocks links already alerted by the same story within the last 60 minutes (exit 3; configurable via `dedup.alert_guard_min`; `--allow-repeat` overrides; recurring URLs configured in `dedup.allow` and `json` numeric-threshold `link_url`s are exempt; advisory `lint repeats` keeps the 3-day `dedup.own_days` window). `source run` / `source record` lease pending items for ~10 minutes so concurrent wakes do not double-alert.
- **Error ring + 2-strike thresholds:** admin health exposes `last_errors` (last 5 of a 20-deep ring); `json` `value_path` pollers set `err` only after 2 consecutive failures.
- **Tail Slap Worker `1.0.2`** (redeploy required for feed `headers`, `dedup_by`, `push.urgent`, same-tick coalesce, and error ring).

## v1.0.2: Source-error pruning, log-line hardening & cross-bot digest dedup

- **No ghost `source_errors`:** `ext rm sources <name>` prunes the removed source's state entry in `state.json`, and `orphans` filters `source_errors` to enabled declared sources only.
- **Single-line `log.md` hardening:** `tracker.py log` rejects multi-line arguments (catching unclosed shell quotes) and scrubs secrets; `log_line` collapses embedded newlines so `log.md` stays strictly one bullet per line; `tracker-run` documents file-tool / single-quoted `<<'EOF'` `baseline.md` updates.
- **Cross-bot digest dedup guidance:** `tracker-intake` and `tracker-customize` note `kinds: ["alert","digest"]` in `dedup.read_from` when reading from `scheduled`/`both` Watchers.

## v1.0.1: Snapshot Monitors, rate-limit diagnostics & live E2E hardening

- **Parallel Snapshot Monitor support (`events`):** `tracker.py events` now parses Parallel `--type snapshot` events (`changed_output`, `previous_output`, and string or object citations) alongside `event_stream` monitors, so bots can track structured state tables (pricing pages, version matrices, compliance status) over time.
- **Parallel Capability Map in skills:** documents all vetted opt-in Parallel tools (`search`, `extract`, `decide` / `POST /v1/decisions` at `$0.001/req` for up to 100 typed cited checks, `event_stream` & `snapshot` monitors, `research lite-fast`, weekly/monthly `findall`, and Parallel MCP Verticals like `products`/`flights`/`hotels`/`pubmed`/`biorxiv`/`clinical_trials`).
- **Tail Slap `1.0.1` rate-limit hint:** surfaces `(rate-limited; shared Worker IP or auth required)` on HTTP `403`/`429` poll errors (and skills recommend GitHub `.atom` `rss` push over unauthenticated `api.github.com` on shared Cloudflare Worker IPs).
- **Schema & eject fixes:** guards non-string regex inputs in `ext` validation (returns clean exit 3 error instead of `TypeError`) and ensures `eject --yes` overwrites `report.kind` to `"custom"` on `reading-list` bots unless `--keep-format` is passed.

## v1.0.0: General-purpose, source-first & trigger-first release

v1.0.0 removes domain-specific and finance-biased assumptions so Glimcastor works cleanly out of the box for any topic
(engineering releases, security advisories, civic agendas, research feeds, sports, travel, or markets) using six generic
source primitives and three trigger mechanisms:

1. **Six generic source primitives (zero vertical hardcoding):**
   - Kit-fetched: `rss` (RSS/Atom), `json` (JSON list or numeric threshold endpoint with `items_path`/`value_path`/`ref_path`/`threshold_pct` and safe non-secret `headers`), `url` (page text diff or regex `pattern`), and `command` (upgrade-safe `<slug>/scripts/`).
   - Bot-fetched: `x_search` (read-only X connector, `$0`) and `bot_fetch` (plugins, local tools, built-in web, or optional Parallel Search/Extract).
   - Removed legacy single-vertical source types and per-story scrapers — domain endpoints now plug into generic `rss`, `json`, `url`, or `<slug>/scripts/` without bloating the core kit.
2. **Three clear trigger mechanisms:**
   - **Bot routines** (daily or set intervals via cron — `$0`, default).
   - **Tail Slap** (optional `$0` Cloudflare Worker cron ticking every 10 minutes for `rss`, `json`, and `url` push pollers, plus optional Parallel webhooks/triggers).
   - **Parallel monitors** (optional paid continuous web watchers with webhook or sweep catch-up).
3. **Domain-neutral quality floor & lint:**
   - Narrowed `HARD_LINT` and `FLOOR_TEXT` and stripped `[link titles](url)` and attributed direct quotes across all report kinds, eliminating false positives on ordinary English (`"available to buy now"`, `"trade the pick"`, `"CEO: 'we sold 2M units'"`, `"post-earnings transcripts on X"`), while keeping strict read-only, no-trading, and no-X-write guardrails intact.
   - Trading vocabulary (`buy`/`sell`/`bullish`/`bearish`/`accumulate`) is now an opt-in lint pack (`report.lint.packs: ["trading"]`).
   - Built-in filler words (`BANNED`) are non-blocking advisory `"warnings"` by default (promote to blocking via `report.lint.packs: ["slop"]` or explicit `report.lint.ban`).
   - New neutral `report.kind: "custom"` (default for `profile: "custom"` and `eject`; `eject --keep-format` preserves existing format).
4. **Profile & timezone neutrality:**
   - Relaxed artificial profile walls: `reading-list` can opt into `--monitor`, any profile can choose its `report.kind`, `require_opened: false` works on `reading-list`/`custom`, `reading-list` supports `report.require_note: false`, `--affects` is optional on `new`/`adopt`, and `report.signal.companion_section` replaces hardcoded `"what would flip it"`.
   - Removed hardcoded `America/New_York` (`ET`) defaults: `xfilter.py --tz` defaults to `TRACKER_TZ`/`TZ`/`UTC` (and `tracker.py xfilter` passes the owner's configured timezone); `relay_sched` stamps explicit `tz` on triggers; Tail Slap falls back to `UTC` when `tz` is omitted.

## Earlier milestones (v0.3 – v0.7)

- **v0.7 (Zero-key core & hardening):** Made Parallel strictly opt-in (`new` defaults to `monitor: null`), added `--poller-only` Tail Slap mode, large-feed 20k seen retention, gzip + Atom `rel="alternate"` handling, X handle attribution checks, and `SHA256SUMS` self-check verification.
- **v0.6 (Minimum fleet contract & modules):** Established the 5-part core contract (registration, `gate`, `runlog`, quality floor, `winddown`/`unenroll`), adaptive Design Interview intake, `<slug>/scripts/` + `bot_fetch`, `reading-list` format, `interests.md`, per-bot `sent.jsonl` with opt-in `dedup.read_from`, `eject`, `install_id` orphan isolation, and zero-`list()` Tail Slap KV indexes.
- **v0.3 – v0.5 (Fleet lifecycle, modes, active hours, triggers & push):** Introduced one child bot per story (`brief`, `gate`, `routine`, `winddown`, `orphans`), `event`/`scheduled`/`both` modes, active hours & quiet `hold`, `adopt`/`cutover` shadow runs, per-call `budget`, and Tail Slap `monitor.trigger` + push pollers.

## Customizing a story

Every bot keeps five core obligations (registration in `tracker.json`, `gate` first, `runlog` last, quality floor via
`lint` + `report --strict`, and clean `winddown`/`unenroll`). Beyond that, an optional `extensions` block in
`tracker.json` declares sources, schedules, report rules, custom calls, plugins, and skills. Extensions override
defaults except the **hard floor**, which `lint` and `report` always enforce:

- every factual claim needs a source link (and Watchers require links opened this run);
- never execute trades, place orders, move money, or instruct the owner to buy/sell;
- X is strictly read-only: no posts, replies, likes, reposts, follows, or DMs.

```bash
python3 tracker.py ext <slug> show                       # the block, its validation, and the bot's instructions
python3 tracker.py ext <slug> set --file ext.json        # replace the block (validated; nothing saved on an error)
python3 tracker.py ext <slug> set report.max_words=180 'report.lint={"packs":["slop"]}'
python3 tracker.py ext <slug> add sources '{"name":"releases","type":"json","url":"https://api.github.com/repos/org/repo/releases","id_field":"id","title_field":"name","url_field":"html_url"}'
python3 tracker.py ext <slug> rm calls extra-step
python3 tracker.py ext <slug> schema                     # the JSON schema
```

| Key | What it does |
|---|---|
| `skills` | extra skills the story bot loads every run |
| `plugins` | plugins/connectors the bot needs (`name`, optional `id`, `why`) |
| `sources` | inputs the kit or bot fetches: `name`, `type`, optional `every` (`30m`, `3h`, `1d`), `active_hours` (`story`, `always`, or a window), `first_run` (`baseline` default on Watch/Custom, `emit` default on Reading List), optional `push` |
| `report` | `kind` (`alert`, `digest`, `reading-list`, `custom`), `max_words`, `digest_max_words`, `require_why`, `require_note`, `require_opened`, `style`, extra `sections` (`name`, `required`, `facts`, `in`), an optional labeled `signal` (with optional `companion_section`), and `lint` (`packs`: `["trading", "slop"]`, `ban`, `allow`) |
| `calls` | named steps the bot runs on `sweep`, `push`, `digest`, or `every` run (free text or a `skill`), optionally capped via `limits` (`per_event`, `per_day`) |
| `notes` | free text for the bot |

### Source types

Kit-fetched sources (`tracker.py source run <slug>`) queue new items as events with ids `src:<name>:...`:
- `rss`: RSS 2.0, RSS 1.0/RDF, or Atom (`url` or up to 20 `urls`; `match`, `exclude`, `source_match`, optional non-secret `headers`, optional `dedup_by: "id"`, `max_bytes`). Supports Tail Slap `push`.
- `json`: any HTTPS JSON endpoint in **list mode** (`items_path`, `id_field`, `title_field`, `url_field`, `date_field`, `content_field`, `match`, `exclude`, optional non-secret `headers`) OR **numeric threshold mode** (`value_path`, optional `ref_path`, `threshold_pct`, `label`, `link_url`). Marking a threshold event `alert` updates the stored reference value. Supports Tail Slap `push` (Worker `1.0.0+`).
- `url`: fetch a web page and detect new sentences (or regex `pattern` matches). Supports Tail Slap `push` (Worker `1.0.0+`).
- `command`: run a local script (typically `{scripts}/...` in `<slug>/scripts/`) in a scrubbed allow-listed environment whose stdout is JSON items `[{id, title, url, date, content}]`.

Bot-fetched sources (`tracker.py source record <slug> <name> <json>`):
- `x_search`: read-only X search connector, filtered with `tracker.py xfilter` (honors owner timezone, `keep`, `min_likes`, dedup by post id).
- `bot_fetch`: bot-run plugin read, personal signal, or scheduled web search (built-in or on-demand Parallel Search/Extract).

### Signals & lint packs

Any story may declare an optional structured `signal` line — for example a service health status, project readiness
check, or market lean:
```json
{"signal": {"kind": "status", "labels": ["normal", "degraded", "outage"], "require_sources": true, "companion_section": "impact"}}
```
`lint` verifies one valid label, any requested disclaimer or confidence, and a source link; if `companion_section` is
set, bullets in that section satisfy `require_why` alongside the signal line. Finance/market bots that want to forbid
trading vocabulary outside their disclaimer can opt into `"lint": {"packs": ["trading"]}`; bots that want strict
anti-filler blocking can add `"slop"` or custom `"ban"` words.

### Generic recipes

**1. Open-source release & incident watcher** (monitor-free Watch, `$0` — optional Tail Slap `push`):
```json
{
  "sources": [
    {"name": "releases", "type": "rss", "url": "https://github.com/org/project/releases.atom",
     "every": "1h", "push": {"every_min": 10}},
    {"name": "incidents", "type": "json", "url": "https://status.example.org/api/v2/incidents.json",
     "items_path": "incidents", "id_field": "id", "title_field": "name", "url_field": "shortlink", "date_field": "updated_at",
     "every": "30m", "push": {"every_min": 10, "min_gap_min": 30}},
    {"name": "changelog-page", "type": "url", "url": "https://docs.example.org/changelog", "pattern": "v[0-9]+\\.[0-9]+\\.[0-9]+",
     "every": "1h", "push": {"every_min": 30}}
  ],
  "report": {
    "signal": {"kind": "status", "labels": ["normal", "degraded", "outage"], "require_sources": true, "companion_section": "impact"}
  }
}
```

**2. Standards & changelog watcher** (`rss` + `x_search` + scheduled digest, `$0`):
```json
{
  "sources": [
    {"name": "spec-feed", "type": "rss", "url": "https://example.org/specs/atom.xml", "every": "6h", "match": "draft|release|security"},
    {"name": "maintainers-x", "type": "x_search", "every": "3h", "query": "(from:org_handle) (release OR advisory OR RFC) -is:retweet", "min_likes": 10}
  ],
  "report": {
    "digest_max_words": 350,
    "sections": [{"name": "by topic", "facts": true}]
  }
}
```

**3. Morning reading list** (`profile: "reading-list"`, `bot_fetch` + upgrade-safe `{scripts}/` + `interests.md`, `$0`):
```json
{
  "sources": [
    {"name": "rss-blogs", "type": "rss", "urls": ["https://blog.example.org/feed.xml"], "every": "1d", "first_run": "emit"},
    {"name": "bookmarks", "type": "command", "cmd": ["python3", "{scripts}/fetch_bookmarks.py"], "every": "1d", "first_run": "emit"},
    {"name": "community-picks", "type": "bot_fetch", "every": "1d", "first_run": "emit"}
  ],
  "report": {"kind": "reading-list", "max_items": 10, "no_framing": true, "require_note": true}
}
```

## Files

| File | What it does |
|---|---|
| `tracker.py` | Per-story config and state under `/workspace/trackers/<slug>/`. Commands: `setup`, `new`, `set`, `events`, `mark`, `budget`, `stale`, `opened`, `xfilter`, `report`, `due`, `list`, `status`, `log`, `runlog`, `pushlog`, `lint`, `sent`, `interests`, `hook`, `brief`, `gate`, `routine`, `retired`, `winddown`, `orphans`, `adopt`, `cutover`, `eject`, `relay`, `ext`, `source`, `hours`, `digest`, `selfcheck`. Run `python3 tracker.py --help` for usage. |
| `CHARTER.md` & `skills/tracker-*.md` | Canonical Glimcastor charter and all 9 skills, pinned in `SHA256SUMS` and verified by `selfcheck`. |
| `templates/` | Child bot profile description, first-wake brief, enroll brief, adopt brief (shadow run), and cutover brief, rendered by `tracker.py brief`, `adopt`, and `cutover`. |
| `xfilter.py` | Filters a saved X search or timeline result down to new posts passing keep-handles, keywords, and like thresholds, formatting timestamps in `--tz` (defaults to `TRACKER_TZ`/`TZ`/`UTC`). |
| `sign_probe.py` | Sends one request signed the way Parallel signs monitor webhooks. Reads `PARALLEL_WEBHOOK_SECRET` from the environment and never prints it. |
| `relay/relay.py` | Deploys and operates Tail Slap on your own Cloudflare account: `doctor`, `subdomain`, `deploy`, `secrets`, `admin-key`, `route add/rm/ls/ping`, `sched put/get/rm`, `old-worker show/pause/resume`, `health`, `probe`, `forget`, `bundle`, `teardown`. |
| `relay/src/` | The Tail Slap Worker (`index.ts` entry, `relay.ts` webhook verification/routes/admin diagnostics, `sched.ts` run triggers and `feed`/`json`/`url` push pollers). |
| `relay/test/run.mjs`, `relay/test/sched.mjs` | Offline Worker tests (`cd relay && npm i && npm test`). |
| `tests/test_kit.py`, `tests/v040_tests.py` … `tests/v100_tests.py`, `tests/v060_daily_digest_parity.py` | Offline Python test suite with fake Parallel CLI/SDK, fake wrangler, fake Tail Slap admin API, fake Cloudflare schedules API, and local HTTP RSS/JSON/URL fixtures. |

## Tail Slap (the real-time Cloudflare relay)

Beavers slap their tails as an alarm; Tail Slap is the optional Cloudflare push doorbell for fast pollers (`story_*`
routes in `--poller-only` mode, no Parallel account required) and Parallel monitor webhooks (`monitor_*` routes in
`--full` mode). Parallel signs its monitor webhooks (Standard Webhooks HMAC) but can't add HTTP headers; a Grok Bot
routine webhook only accepts `Authorization: Bearer <sender key>`. The relay sits between them:

- **Webhook relay (`--full`):** verifies Parallel's signature (default 300s tolerance via `WEBHOOK_TOLERANCE_S`), dedups
  on `webhook-id` in KV, and forwards a small doorbell (`tracker`, `type`, `monitor_id`, `event_group_id`) with the
  routine's bearer key.
- **Heartbeat:** every verified webhook, completions included, records when that monitor last ran. The 10-minute cron
  sends one `relay.stale` doorbell if silent for `max(2 × freq, freq + 3h)` and one `relay.recovered` when it resumes.
- **Schedules (`feed`, `json`, `url`, and `monitor.trigger`):** every 10 minutes, Tail Slap runs scheduled `rss`/`json`/`url`
  pollers (ringing `source.new` doorbells, never raw content; KV writes only on change; 20k seen retention on list/feed
  pollers) and optional Parallel monitor triggers (`POST /v1/monitors/{id}/trigger` in listed local hours). Managed via
  `tracker.py relay <slug> apply|show|off`.
- **Fail-loud & minimal public `/health`:** missing secrets return 503 naming them (never values). Public `GET /health`
  runs 1 KV `get()` probe (0 `list()` ops) and returns only `{ok, version, missing, modes, kv}` — zero monitor IDs or
  poller names. Authenticated diagnostics sit behind `POST /admin/routes {"op": "health"}` via `python3 relay/relay.py health`.
- **Zero cron `list()` ops:** KV index keys (`idx:seen`, `idx:routes`, `idx:sched`) eliminate KV `list()` ops on cron ticks.
- **Routes:** one relay serves every story bot. Each bot registers its own route via `relay.py route add <route-id> --routine-id <id> --routine-url <url> --tracker <slug>` using `_relay/admin.key` (0600) and its own `ROUTINE_WEBHOOK_SECRET_<id>` env var, then verifies with `route ping`. `winddown` removes routes and schedules automatically and leaves a 30-day tombstone.

Deploy (Cloudflare free plan is enough):

```bash
export CLOUDFLARE_API_TOKEN=...   # scoped token: Workers Scripts Edit, Workers KV Storage Edit, Account Settings Read
python3 relay/relay.py doctor                 # proves the token can reach the account; lists accounts if not
python3 relay/relay.py deploy                 # --poller-only for zero-Parallel RSS/JSON/URL push, or default --full
python3 relay/relay.py admin-key              # route mode: 0600 key file on the box + RELAY_ADMIN_KEY on the Worker
PARALLEL_WEBHOOK_SECRET=... python3 relay/relay.py secrets   # only needed in --full mode (Parallel webhooks)
python3 relay/relay.py health --wait 60
python3 relay/relay.py teardown --yes         # Worker + KV + admin key file, then re-lists: verified_zero
```

After the deploy is verified you can delete the Cloudflare token: routes, pings, schedules, and health checks only need
`_relay/admin.key`. Without Tail Slap, each bot's own scheduled routines catch everything on their cadence at `$0`.

## License

MIT
