---
name: tracker-kit
kit_version: v0.7.2
description: >-
  Install, repair, or upgrade tracker-kit (pinned v0.7.2) into
  /workspace/trackers/kit/, verify integrity via install.sh and selfcheck,
  and navigate tracker.py and relay.py commands.
---
# Tracker kit

Source: https://github.com/kalepail/tracker-kit (public). Pinned release: `v0.7.2` (Tail Slap `RELAY_VERSION`: `0.7.2`; Worker `0.6.1` stays compatible). Installed once at `/workspace/trackers/kit/` and shared by every bot on the box.
`K=/workspace/trackers/kit/tracker.py`, `RL=/workspace/trackers/kit/relay/relay.py`.

## Install, repair, or upgrade
1. Check current state: `cat /workspace/trackers/kit/VERSION` and `python3 $K selfcheck` (verifies on-disk kit files, `install.sh` tag, and canonical `skills/` pins). Also confirm your loaded skills' `Kit vX.Y.Z` line matches `VERSION` and, when Tail Slap is enabled, `python3 $RL health` reports `0.6.1` or newer.
2. Otherwise install the pinned tag:
   ```bash
   curl -fsSL https://raw.githubusercontent.com/kalepail/tracker-kit/v0.7.2/install.sh -o /tmp/tracker-kit-install.sh \
     && bash /tmp/tracker-kit-install.sh v0.7.2 /workspace/trackers/kit
   ```
   - `install.sh` verifies every shipped file against `SHA256SUMS`, runs `selfcheck` in staging, swaps in place (restoring the previous copy on move failure), and preserves the old copy as `kit.prev-<timestamp>`.
   - Mutable branch fallbacks are disabled by default (set `TRACKER_KIT_ALLOW_BRANCH=1` only for dev branches); optionally pin the tarball digest with `TRACKER_KIT_SHA256=<64-hex>`.
   - Upgrades touch **only `kit/`**. Everything outside `kit/` (`_setup.json`, `_relay/`, `<slug>/` including `<slug>/scripts/`, `sent.jsonl`, `interests.md`) stays untouched.
3. With Tail Slap enabled: Worker `0.6.1` or newer stays compatible for existing Parallel fleets — redeploy once (`python3 $RL deploy`) only if older than `0.6.1`, or to run Tail Slap `--poller-only` without Parallel. Routes, secrets, mode, and heartbeats carry over automatically.
4. After upgrading the kit, re-sync all 9 saved `tracker-*` skills from `/workspace/trackers/kit/skills/` and bump Glimcastor's profile version so loaded skills match `cat /workspace/trackers/kit/VERSION`.

## CLI map (run `--help` for exact flags)
- **Lifecycle:** `setup`, `new [--monitor]`, `adopt` (`--monitor` or `--no-monitor`), `cutover`, `eject`, `winddown`, `retired`, `status`, `set`, `brief`.
- **Core run loop:** `gate`, `runlog`, `lint`, `report` (`--strict`, `--shadow`), `routine`.
- **Modules:** `ext`, `source` (`run [--dry-run]`, `record`, `list`), `sent`, `interests`, `hours`, `digest`, `due`, `events`, `mark`, `budget`, `stale`, `opened`, `xfilter`, `pushlog`, `hook`, `relay`.
- **Fleet checks:** `list [--active]`, `orphans`, `selfcheck`.
- **Tail Slap (`relay/relay.py`):** `doctor`, `subdomain`, `deploy`, `secrets`, `admin-key`, `route`, `sched`, `items`, `old-worker`, `health [--public|--rescan]`, `probe`, `forget`, `bundle`, `teardown`.
