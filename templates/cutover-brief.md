Brief from Glimcastor: {{intro}} Your monitor doesn't change: same monitor {{monitor_id}} (its own frequency {{frequency}} stays as a slow backstop). No new monitor is created, ever.

Your story: {{trackers_dir}}/{{slug}}/ (tracker.json, baseline.md with your old notes{{baseline_note}}, the event cursor seeded so nothing old comes back as news). Mode: {{mode}}. Delivery: {{when}}.
{{hours_line}}
{{relay_line}}

{{ext_block}}

Do now, in this order, with the tracker-child skill (slug {{slug}}). Skip any step that is already done and say so.
1. Prove access (tracker-child step 1), plus every skill and plugin the extensions list.
2. From your old notes, fill in the bar (`tracker.py set {{slug}} bar.material='[...]' bar.noise='[...]'`) and X config. Anything your old Worker or routines did that the extensions above don't cover: add it (`tracker.py ext {{slug}} add sources|calls|skills ...`) or tell me what's missing.
3. Create your kit routines: {{cron_line}}; plus the tracker-push routine (webhook trigger), tracker-child step 3. Every prompt starts with the gate line from tracker-child, with `--kind`. Record each with `tracker.py routine {{slug}} <kind> --id <id>` (digest, sweep or push).
4. Tail Slap, as tracker-child step 3: `python3 relay.py route add {{monitor_id}} --routine-id <secret id> --routine-url <push url> --tracker {{slug}} --agent '<your name>'`. The secret id is the suffix of the env var `ROUTINE_WEBHOOK_SECRET_<id>` that appeared when you created tracker-push (12 characters), NOT the routine's name and not a UUID at the end of the URL; list the suffixes (names only) with `env | grep -o '^ROUTINE_WEBHOOK_SECRET_[A-Za-z0-9]*' | cut -d_ -f4-`. Leave `--routine-id` out and it is read from the URL or your only such var. `route add` and `route get` each wait up to 60s for the route to show (KV lag): `exists: false` right after an add means wait, not failure. Then `python3 relay.py route get {{monitor_id}}` and `python3 relay.py health <relay_url>`. Only when both are ok: `tracker.py hook {{slug}}` (moves the monitor's webhook from {{old_worker}} to Tail Slap), then `python3 relay.py route ping {{monitor_id}}` (it retries a cold routine itself) and confirm your push routine woke on it.
5. Only after step 4 works: delete your old routines ({{old_routines}}). List all your routines first; ask the owner before deleting any other alert routine. Until the hook moves, the old Worker still forwards monitor events to them, so deleting them earlier would drop alerts. An agent-started turn can't delete a schedule-only routine: then pause it instead (it sends nothing while paused) and tell the owner to delete it from your routine list. Record each: `tracker.py routine {{slug}} old --id <name> --gone` (deleted) or `--paused` (paused, owner deletes it); `tracker.py orphans` lists the paused ones until they are gone.
6. Push wakes now also bring Tail Slap `source.new` doorbells from its pollers ({{pollers}}): handle them as tracker-run says (`tracker.py source run {{slug}} --name <source> --force`).
7. Reply to me with one line: "ready: {{slug}} (cut over), <your crons>, route ok, hook ok, old routines: <name> deleted|paused (owner deletes), ...", or what's blocking.
Don't touch the old Worker {{old_worker}}: Glimcastor paused its cron triggers (backup kept, `python3 relay.py old-worker resume` undoes it). The owner deletes it later.
