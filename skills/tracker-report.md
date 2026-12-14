---
name: tracker-report
kit_version: v1.0.3
description: >-
  Format and verify outbound messages before sending across Watch alerts, Watch
  digests, curated reading lists, and neutral custom reports. Use every time a
  fleet bot drafts a message so sourcing, dedup, and the read-only floor pass lint.
---
# Tracker report

Kit `v1.0.3`. `K=/workspace/trackers/kit/tracker.py`.
Check `$K ext <slug> show` before drafting so you follow the story's output kind (`alert`, `digest`, `reading-list`, or neutral `custom`) and any custom sections, limits, lint packs, or labeled signal.

## Universal hard floor (all output kinds)
Both `lint` and `report` unconditionally block direct trading instructions, claims of trades or money moves, and any X write claim (after stripping third-party `[link titles](url)` and attributed direct quotes so real news headlines and quotes never false-block). Keep voice direct and concrete — built-in filler words surface as advisory `warnings` (exit 0) unless a bot opts into strict `report.lint.packs: ["slop"]` or `report.lint.ban` (and finance bots can opt into `packs: ["trading"]`).

---

## Watch `alert` and Watch `digest`

```
<title> · <alert | digest <date range> | update to <story>>
tldr: <one sentence with the concrete change, number, or date>

what changed
- <fact with number/date quoted from opened source> ([source, <publish date>](url))
- <if sole primary source is an official X post: include "per @OfficialHandle" in the line> ([@OfficialHandle, <date>](https://x.com/...))

on x                      <- include only when posts pass xfilter and add real signal
- @handle: <gist, <=15 words> (https://x.com/...) <"per @official" or "unconfirmed">

why it matters to you: <one present-tense line tied to affects_you; omitted if affects_you is empty or require_why=false>
```

Why each Watch rule exists:
- **Opened web sources:** record every non-X link with `$K opened` after actually reading the page (never a snippet or failed fetch) so numbers and dates come from the actual source. Date facts by publish date (add `late catch` if >7 days old).
- **Primary attribution on X facts:** X posts in `what changed` require either a corroborating opened web link or explicit primary attribution (`per @handle`) for primary/official handles (preferring handles in this story's `x.keep`) matching the cited post's account so rumors stay under `on x` as unconfirmed. An X-only Watch can omit `on x` when primary facts are already under `what changed`.
- **No re-alerting in `mode: both` digests:** recap items already alerted since the last digest in one line each under `already sent` (`$K digest <slug>` lists them).
- **Opt-in labeled signal:** only when configured in `extensions.report.signal`, include one labeled line with the required disclaimer, one allowed label, confidence if required, and a source link. If `companion_section` is configured on the signal, pairing the signal line with that section satisfies the `why it matters` check.
- **Length & repeats:** keep alerts under 140 words and digests under 220 words (unless `extensions.report.max_words` / `digest_max_words` overrides). Review `lint` `repeats` (advisory 3-day `dedup.own_days` window; run `$K sent <slug> check` early on X-only Watchers) and drop news already covered unless this story adds a new angle. `report --kind alert` hard-blocks links already alerted by this story in the last 60 minutes (exit 3 `duplicate alert`; configurable via `dedup.alert_guard_min`; recurring URLs in `dedup.allow` and `json` numeric-threshold `link_url`s are exempt; pass `--allow-repeat` only when the owner wants a deliberate re-send).

---

## Curated `reading-list`

```
**optional topic bucket**
- [short descriptive title](https://...) — one-line reason it matters
- [notable post](https://x.com/user/status/...) — connects to an active thread
```

Why each Reading List rule exists:
- **One line per link:** pair every `[short title](url)` with a crisp note (at least 2 words after the link, unless `report.require_note: false` is set) so every item earns its slot.
- **X posts & direct links welcome:** first-hand X posts, threads, and curated web links are normal reads here (no `$K opened` requirement unless `require_opened: true` is opted in).
- **Skip chatty framing (`no_framing: true` by default):** start directly with the first header or bullet and end on the last item (set `no_framing: false` if the owner prefers an intro line).
- **Flexible length by default:** send only what clears the bar; `max_items`, `min_items`, or `max_words` apply only when configured. On an empty day, stay silent and log `runlog --kind digest --result quiet`.
- **Cross-bot & window dedup:** `lint` flags links (web URLs, unwrapped redirects, and `x:<status_id>`) already in `<slug>/sent.jsonl` (within `own_days`, default 30d) or opted-in `dedup.read_from` bots.

---

## Neutral `custom` output (`report.kind: "custom"`)
Default for `profile: "custom"` and `eject` bots: freeform markdown shaped entirely by the owner's prompt. `lint` checks only the universal read-only hard floor, at least one `https://` source link (plus `$K opened` only if `require_opened: true`), any explicitly configured caps/sections/signal/packs, and advisory sent-log `repeats`.

---

## Verify before sending
1. Run `python3 $K lint <slug> <draft>` (omit `--kind` so it auto-detects from `extensions.report.kind` / profile, or pass `--kind alert|digest|reading-list|custom` explicitly) -> fix all `problems`, review `warnings` and `repeats`, until exit 0.
2. **For Watch alerts:** check alert budget availability (`$K budget <slug> alert`; if `left: 0`, hold and finish with `runlog --result quiet`), then archive and duplicate-gate with `python3 $K report <slug> <draft> --kind alert --strict` (add `--shadow` when `shadow: true`; enforces lint, applies the 60-minute duplicate guard, and records links to `<slug>/sent.jsonl`). Only proceed to spend budget and send if `report --strict` exits `0` (on exit `3` for `duplicate alert`, run `$K mark <slug> dup <ids>` and `$K runlog <slug> --kind <kind> --result quiet`, and stop without spending budget or sending; on exit `3` for a lint problem, fix the draft and re-run). Once `report --strict` exits `0`, spend alert budget (`$K budget <slug> alert --use 1`; if exit `3`, hold and finish with `runlog --result quiet`) and send the message (skip sending when `shadow: true`).
3. **For digests, reading lists, and custom reports:** send the message to the owner (skip sending when `shadow: true`), then archive with `python3 $K report <slug> <draft> --strict` (add `--shadow` when `shadow: true`; appends sent links to `<slug>/sent.jsonl`).
