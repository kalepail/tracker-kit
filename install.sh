#!/usr/bin/env bash
# Install or repair the tracker kit at a pinned release. No git or GitHub login needed.
# usage: bash install.sh [tag] [dest]
#   tag  default: the VERSION in this script's release (v1.0.0)
#   dest default: /workspace/trackers/kit
#   TRACKER_KIT_TARBALL=/path/kit.tar.gz installs from a local tarball (offline, or a release built from a checkout)
#   TRACKER_KIT_SHA256=<64-hex> optionally pins the tarball's SHA-256 before unpacking
#   TRACKER_KIT_ALLOW_BRANCH=1 opts into falling back to a mutable git branch (disabled by default for supply-chain safety)
# Downloads the release tag tarball from https://github.com/kalepail/tracker-kit, checks it against the
# SHA256SUMS published with that release (every file, and no file missing from the list), builds the new kit next to
# dest, runs its offline self-check THERE, and only then swaps it in, keeping the previous copy as
# dest.prev-<timestamp>. A failed check leaves dest exactly as it was. Exit 0 = installed and verified.
set -euo pipefail
REPO="kalepail/tracker-kit"
TAG="${1:-v1.0.0}"
DEST="${2:-/workspace/trackers/kit}"
TMP="$(mktemp -d)"; NEW=""; LOCK=""; LOCKED=0
cleanup() {
  rm -rf "$TMP"
  if [ -n "$NEW" ] && [ -d "$NEW" ]; then rm -rf "$NEW"; fi
  if [ "$LOCKED" = "1" ] && [ -n "$LOCK" ]; then rmdir "$LOCK" 2>/dev/null || true; fi
}
trap cleanup EXIT
fail() { echo "install failed: $*; $DEST left as it was"; exit 1; }

if [ -n "${TRACKER_KIT_TARBALL:-}" ]; then
  cp "$TRACKER_KIT_TARBALL" "$TMP/kit.tar.gz" || fail "can't read $TRACKER_KIT_TARBALL"
  echo "note: installing from local tarball $TRACKER_KIT_TARBALL"
elif ! curl -fsSL "https://github.com/$REPO/archive/refs/tags/$TAG.tar.gz" -o "$TMP/kit.tar.gz" 2>/dev/null; then
  if [ "${TRACKER_KIT_ALLOW_BRANCH:-0}" = "1" ]; then
    curl -fsSL "https://github.com/$REPO/archive/refs/heads/$TAG.tar.gz" -o "$TMP/kit.tar.gz" \
      || fail "no tag or branch $TAG in $REPO"
    echo "note: $TAG is a branch, not a tag (TRACKER_KIT_ALLOW_BRANCH=1)"
  else
    fail "no release tag $TAG in $REPO (refusing mutable branch fallback; set TRACKER_KIT_ALLOW_BRANCH=1 only for dev testing)"
  fi
fi

if [ -n "${TRACKER_KIT_SHA256:-}" ]; then
  GOT_SUM="$(sha256sum "$TMP/kit.tar.gz" | awk '{print $1}')"
  [ "$GOT_SUM" = "$TRACKER_KIT_SHA256" ] || fail "tarball sha256 mismatch: got $GOT_SUM, expected $TRACKER_KIT_SHA256"
fi

mkdir "$TMP/x"; tar -xzf "$TMP/kit.tar.gz" -C "$TMP/x" || fail "tarball unreadable"
SRC="$TMP/x"
if [ ! -f "$SRC/VERSION" ]; then SRC="$(find "$TMP/x" -mindepth 1 -maxdepth 1 -type d | head -1)"; fi
[ -n "$SRC" ] && [ -f "$SRC/SHA256SUMS" ] || fail "tarball layout unexpected (no SHA256SUMS)"

# every shipped file must match the SHA256SUMS committed at the tag, and every shipped file must be listed
( cd "$SRC" && sha256sum --quiet -c SHA256SUMS ) || fail "checksum mismatch for $TAG"
( cd "$SRC" && find . -type f ! -name SHA256SUMS | sed 's|^\./||' | LC_ALL=C sort ) > "$TMP/files"
sed -E 's/^[0-9a-f]{64} [ *]?//' "$SRC/SHA256SUMS" | LC_ALL=C sort > "$TMP/listed"
EXTRA="$(LC_ALL=C comm -23 "$TMP/files" "$TMP/listed")"
[ -z "$EXTRA" ] || fail "files not covered by SHA256SUMS: $(echo $EXTRA)"
GOT="$(tr -d '[:space:]' < "$SRC/VERSION")"
[ "$GOT" = "$TAG" ] || fail "VERSION is $GOT, expected $TAG"

# build the new kit beside dest and prove it works before anything that runs today is touched
mkdir -p "$(dirname "$DEST")"
LOCK="${DEST}.install.lock"
w=0
while ! mkdir "$LOCK" 2>/dev/null; do
  w=$((w + 1))
  [ "$w" -le 30 ] || fail "another install is in progress ($LOCK held for 15s)"
  sleep 0.5
done
LOCKED=1
NEW="$(mktemp -d "${DEST}.new-XXXXXX")"
( cd "$SRC" && tar -cf - . ) | ( cd "$NEW" && tar -xf - )
chmod +x "$NEW"/*.py "$NEW/relay/relay.py"
PYTHONDONTWRITEBYTECODE=1 python3 "$NEW/tracker.py" selfcheck > "$TMP/selfcheck.log" 2>&1 || { cat "$TMP/selfcheck.log"; fail "self-check of the new kit failed"; }

PREV=""
if [ -d "$DEST" ]; then
  TS="$(date +%Y%m%d-%H%M%S)"
  PREV="$DEST.prev-${TS}-$$"
  n=1
  while [ -e "$PREV" ]; do PREV="$DEST.prev-${TS}-$$-$n"; n=$((n + 1)); done
  mv "$DEST" "$PREV"
fi
if ! mv "$NEW" "$DEST"; then
  if [ -n "$PREV" ]; then mv "$PREV" "$DEST"; fi
  fail "could not move the new kit into place (previous kit restored)"
fi
NEW=""
tail -1 "$TMP/selfcheck.log"
echo "tracker kit $TAG installed at $DEST${PREV:+ (previous kit kept at $PREV)}"
