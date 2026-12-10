Brief from Glimcastor: "{{title}}" (slug {{slug}}) is enrolled in the tracker-kit fleet as a {{enroll_monitor_phrase}} (profile: {{profile}}, retirement mode: {{retirement_mode}}). {{enroll_monitor_note}}

Your kit folder: {{trackers_dir}}/{{slug}}/ (tracker.json, state.json, log.md, reports/, scripts/).
Your bot-owned scripts live in `{{scripts_dir}}/` and survive every kit upgrade.
Living interest profile: {{interest_file}}.
Per-bot sent log: {{sent_file}} (also reads opt-in sent logs from: {{read_from}}).
Delivery: {{when}}. {{hours_line}}
{{routine_line}}

{{ext_block}}

Core fleet obligations (the 5 obligations every fleet bot keeps; everything else stays yours):
1. Registration: keep `tracker.json` accurate and record your routine with `tracker.py routine {{slug}} {{routine_kind}} --id <routine id>`.
2. Gate: start every routine run with `python3 {{trackers_dir}}/kit/tracker.py gate {{slug}} --agent "{{agent_name}}" --kind {{routine_kind}}`. Exit 0 = run, exit 3 = skip quietly, exit 5 = pause/delete the enrolled kit routine (on unenroll, keep your bot and history).
3. Run heartbeat: finish every run (sent, quiet empty day, shadow, or error) with `tracker.py runlog {{slug}} --kind {{routine_kind}} --result sent|quiet|shadow|error`.
4. Quality floor: lint drafts with `tracker.py lint {{slug}} <draft>` and archive with `tracker.py report {{slug}} <draft> --strict` (add `--shadow` during shadow mode until {{shadow_until}}, keeping `--strict`).
5. Scoped teardown: honor `{{retirement_mode}}` when stopped (on unenroll, keep your bot, chat history, and workspace files intact).

Enabled optional modules:
- Sources & scripts: run `tracker.py source run {{slug}}` for script/command sources, fetch your own `bot_fetch` signals read-only, and record status with `tracker.py source record {{slug}} <name> ...` (or `--empty` / `--error`; non-watch pending items auto-expire after 7 days or clear via `mark`).
- Per-bot dedup: check candidate URLs/X posts early with `tracker.py sent {{slug}} check ...`.
{{interests_bullet}}Shadow runs (when `gate` returns `shadow: true`): schedule your shadow routine *before* any existing live routine so both see the same pre-send `sent.jsonl`; archive with `report --shadow --strict`, keep adopted `interests.md` read-only, log `runlog --result shadow` (including empty shadow days), and send the owner nothing.

Reply to Glimcastor with one ready line once set up.
Hard floor stays: sourced links, no trading instructions/orders/money moves, read-only on X, no secrets in chat.
