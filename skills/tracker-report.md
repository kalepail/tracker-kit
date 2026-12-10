---
name: tracker-report
kit_version: v0.7.2
description: >-
  Format and verify outbound messages before sending across Watch alerts, Watch
  digests, and curated reading lists. Use every time a fleet bot drafts a
  message for the owner so format rules, sourcing, dedup, and the hard floor
  all pass lint.
---
# Tracker report

Kit `v0.7.2`. `K=/workspace/trackers/kit/tracker.py`.
Check `$K ext <slug> show` before drafting so you follow the story's output kind (`alert`, `digest`, or `reading-list`) and any custom sections, limits, or labeled signal.

## Universal hard floor (all output kinds)
Both `lint` and `report` block trading advice or instructions, claims of trades or money moves, and any X write claim. Keep voice direct and concrete — let numbers, dates, and primary sources carry the weight instead of hype words (`major`, `significant`, `game-changer`, `delve`, `unlock`).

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

why it matters to you: <one present-tense line tied to affects_you>
```

Why each Watch rule exists:
- **Opened web sources:** record every non-X link with `$K opened` after actually reading the page (never a snippet or failed fetch) so numbers and dates come from the actual source. Date facts by publish date (add `late catch` if >7 days old).
- **Primary attribution on X facts:** X posts in `what changed` require either a corroborating opened web link or explicit primary attribution (`per @handle`) for primary/official handles (preferring handles in this story's `x.keep`) matching the cited post's account so rumors stay under `on x` as unconfirmed. An X-only Watch can omit `on x` when primary facts are already under `what changed`.
- **No re-alerting in `mode: both` digests:** recap items already alerted since the last digest in one line each under `already sent` (`$K digest <slug>` lists them).
- **Opt-in labeled signal:** only when configured in `extensions.report.signal`, include one labeled line with the required disclaimer (`opinion, not advice`), one allowed label, confidence if required, and an opened source. Paired with a `what would flip it` section, it satisfies the `why it matters` check.
- **Length & repeats:** keep alerts under 140 words and digests under 220 words (unless `extensions.report.max_words` / `digest_max_words` overrides). Review `lint` `repeats` (and run `$K sent <slug> check` early on X-only Watchers) and drop news already covered unless this story adds a new angle.

---

## Curated `reading-list`

```
**optional topic bucket**
- [short descriptive title](https://...) — one-line reason it matters to the owner
- [notable post](https://x.com/user/status/...) — connects to a project or active thread
```

Why each Reading List rule exists:
- **One line per link:** pair every `[short title](url)` with a crisp personal relevance phrase (at least 2 words after the link, separated by `—`, `:`, or `-`) so every item earns its slot.
- **X posts & direct links welcome:** first-hand X posts, threads, and curated web links are normal reads here (no `$K opened` page-read requirement on reading-list items unless `require_opened: true` is opted in).
- **Skip chatty framing (`no_framing: true`):** start directly with the first header or bullet and end on the last item — no "Good morning!", "Here is today's digest:", or "Let me know if you want more."
- **Flexible length by default:** send only what clears the bar; `max_items`, `min_items`, or `max_words` apply only when configured. On an empty day, stay silent and log `runlog --kind digest --result quiet`.
- **Headline words allowed, commentary kept crisp:** third-party link titles can quote real headlines freely, while your own commentary stays free of slop and trading advice.
- **Cross-bot & window dedup:** `lint` flags links (web URLs, unwrapped redirects, and `x:<status_id>`) already in `<slug>/sent.jsonl` (within `own_days`, default 30d) or opted-in `dedup.read_from` bots. Drop repeats unless there is a new angle.

---

## Verify before sending
1. Run `python3 $K lint <slug> <draft>` (omit `--kind` for `reading-list` so it auto-detects, or pass `--kind alert|digest|reading-list` explicitly) -> fix all `problems` and inspect `repeats` until exit 0.
2. Send the message to the owner (skip when `shadow: true`).
3. Archive with `python3 $K report <slug> <draft> --strict` (add `--shadow` when `shadow: true`; automatically records links to `<slug>/sent.jsonl` and enforces lint).
