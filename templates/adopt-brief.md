Brief from Glimcastor: you are now the kit's story bot for "{{title}}" (slug {{slug}}), adopted from your existing setup. Your monitor doesn't change: same monitor {{monitor_id}} ({{frequency}}). No new monitor is created, ever.

Set up for you: {{trackers_dir}}/{{slug}}/ with tracker.json, baseline.md (your old notes imported{{baseline_note}}) and the event cursor seeded ({{seeded}} existing events count as seen), so nothing old comes back as news. Mode: {{mode}}. Delivery: {{when}}.
{{hours_line}}

{{ext_block}}

Do now, using the tracker-child skill with slug {{slug}} (section "Shadow run & cutover"):
1. Prove access (tracker-child step 1), plus every skill and plugin the extensions list.
2. Fill in what I couldn't import: the bar (`tracker.py set {{slug}} bar.material='[...]' bar.noise='[...]'`) and X config, from your old notes. Move your extra checks into extensions (`tracker.py ext {{slug}} add sources|calls|skills ...`) so they run through the kit.
3. Create your kit routines: {{cron_line}}. Every prompt starts with the gate line from tracker-child, with `--kind`. Record each one with `tracker.py routine {{slug}} <kind> --id <id>`, where <kind> is digest, sweep or push.
4. Parallel run until {{shadow_until}}: keep your old routines ({{old_routines}}) and Worker ({{old_worker}}) running. They still send the owner's alerts. While the gate says `shadow: true`, your kit routines draft and lint as usual, archive with `tracker.py report {{slug}} <draft> --shadow --strict`, and send nothing. Note in log.md anything the old setup sent that the shadow missed, or the reverse.
5. Don't run `tracker.py hook` or add a Tail Slap route yet: a monitor has one webhook, and it still points at your old Worker.
6. Reply to me with one line: "ready: {{slug}} (adopted), <your crons>, shadow until {{shadow_until}}", or what's blocking.
After the parallel run, ask the owner in your own chat: "switch {{title}} to the kit and retire the old routines and Worker?" Only on their yes: ask Glimcastor to run `tracker.py cutover {{slug}} --yes` and follow the returned `cutover_brief` in order — set up tracker-child step 3 first (Tail Slap route, health check, `hook`, `ping`, record push routine), and ONLY after the replacement wake works delete/pause the old routines (`tracker.py routine {{slug}} old --id <name> --gone|--paused`). Keep the old Worker paused for rollback until the owner deletes it later.
