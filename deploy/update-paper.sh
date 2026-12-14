#!/bin/bash
# Promote one already-tested commit. Keep previous releases for rollback.
set -euo pipefail
umask 077
cd "$HOME/trading-platform"
base="$HOME/.local/share/pxmxt-paper"
unit=pxmxt-paper.service
revision=$(git rev-parse --verify --end-of-options "${1:?supply a tested commit}^{commit}")
exec 9>"$base/update.lock"
flock -n 9
previous=$(readlink -f "$base/current")
test -f "$previous/app/hosted.py"
test -f "$base/paper.db"
if git diff --quiet "$revision" HEAD -- app && git diff --quiet HEAD -- app &&
   diff -qr --exclude='__pycache__' --exclude='*.bak' "$previous/app" app >/dev/null; then
    echo "Application matches the running release."
    exit 0
fi
release=$(mktemp -d "$base/release-XXXXXXXX")
git archive "$revision" app | tar -xf - -C "$release"
test -f "$release/app/hosted.py"
printf '%s\n' "$revision" > "$release/REVISION"
switch_release() {
    ln -s "$1" "$base/next-$$"
    mv -Tf "$base/next-$$" "$base/current"
}
if diff -qr "$previous/app" "$release/app" >/dev/null; then
    echo "Application matches the running release."
    exit 0
fi
switch_release "$release"
if systemctl --user restart "$unit"; then
    for attempt in {1..10}; do
        sleep 2
        if systemctl --user is-active --quiet "$unit" &&
           curl -fsS --max-time 5 "https://api.nasdaq.it.com/health?release=$revision-$attempt" |
             grep -q '"status":"ok"'; then
            echo "Serving $revision"
            exit 0
        fi
    done
fi
switch_release "$previous"
systemctl --user restart "$unit"
echo "Release check failed. Restored previous application files." >&2
exit 1
