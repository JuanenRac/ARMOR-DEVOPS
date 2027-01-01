#!/usr/bin/env bash
# ARMOR-DEVOPS - tests of the two safeguards of install_cm5.sh around the switch of `current`: the free-space check and the way back to the previous release.
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
# Nothing is installed: the installer is loaded as a library (ARMOR_INSTALL_LIB_ONLY=1) and its functions run in a temporary folder.
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf -- "$WORK"' EXIT
FAILED=0; CHECKS=0
check() { CHECKS=$((CHECKS + 1)); if ! "$@"; then echo "FAIL: $*" >&2; FAILED=$((FAILED + 1)); fi; }
lib() { ( fn=("$@"); set --; ARMOR_INSTALL_LIB_ONLY=1 source "$HERE/install_cm5.sh"; "${fn[@]}" ) 2>&1; }

# free space: a folder that does not exist yet is judged by its nearest parent
out="$(lib preflight_free_space "$WORK/not/yet/here" 1)"; check test $? -eq 0
out="$(lib preflight_free_space "$WORK" 999999999)"; st=$?
check test "$st" -eq 1
check grep -q "MB are needed" <<<"$out"
out="$(lib preflight_free_space "$WORK" abc)"; st=$?
check test "$st" -eq 1
check grep -q "must be a number" <<<"$out"

# the way back
mkdir -p "$WORK/p/releases/old" "$WORK/p/releases/new"
ln -sfn "$WORK/p/releases/new" "$WORK/p/current"
lib rollback_current "$WORK/p" "$WORK/p/releases/old" >/dev/null; check test $? -eq 0
check test "$(readlink "$WORK/p/current")" = "$WORK/p/releases/old"
check test ! -e "$WORK/p/current.new"
# no previous release (a first install), or one that is gone: nothing changes and it says so
ln -sfn "$WORK/p/releases/new" "$WORK/p/current"
lib rollback_current "$WORK/p" "" >/dev/null; check test $? -eq 1
lib rollback_current "$WORK/p" "$WORK/p/releases/gone" >/dev/null; check test $? -eq 1
check test "$(readlink "$WORK/p/current")" = "$WORK/p/releases/new"
# the installer wires them in
check grep -q 'preflight_free_space "\$PREFIX"' "$HERE/install_cm5.sh"
check grep -q 'rollback_current "\$PREFIX" "\$PREVIOUS_RELEASE"' "$HERE/install_cm5.sh"

# the copy kept before the services get users of their own: the settings and the data, in one file only root reads, and nothing for a first install
out="$(lib backup_before_own_users "$WORK/none" 20300101-000000)"; st=$?
check test "$st" -eq 1
check test ! -e "$WORK/none/backups"
mkdir -p "$WORK/q/etc" "$WORK/q/data/sub" "$WORK/q/releases/x" "$WORK/q/backups"
echo "ARMOR_INGEST_TOKEN=not-a-real-token" >"$WORK/q/etc/armor.env"; echo "{}" >"$WORK/q/data/sub/users.json"; echo "old" >"$WORK/q/releases/x/file"; echo "older" >"$WORK/q/backups/older.tar.gz"
made="$(lib backup_before_own_users "$WORK/q" 20300101-000000)"; st=$?
check test "$st" -eq 0
check test "$made" = "$WORK/q/backups/before-own-users-20300101-000000.tar.gz"
check test -f "$made"
check test "$(stat -c %a "$made")" = "600"
listing="$(tar -tzf "$made")"
check grep -q "etc/armor.env" <<<"$listing"
check grep -q "data/sub/users.json" <<<"$listing"
check test -z "$(grep -E "releases/|backups/" <<<"$listing")"
# the installer takes it before it makes the first user of its own, and stops when it cannot
check grep -q 'backup_before_own_users "\$PREFIX"' "$HERE/install_cm5.sh"
check test "$(grep -n 'backup_before_own_users "\$PREFIX"' "$HERE/install_cm5.sh" | head -1 | cut -d: -f1)" -lt "$(grep -n 'creating system user \$own' "$HERE/install_cm5.sh" | head -1 | cut -d: -f1)"

# the copy of the settings and the data before an upgrade: only when there is something installed, without the recordings, the newest ones kept
lib backup_before_upgrade "$WORK/q" 20300101-000000 2 >/dev/null; check test $? -eq 1
ln -sfn "$WORK/q/releases/x" "$WORK/q/current"
mkdir -p "$WORK/q/data/media"; echo clip >"$WORK/q/data/media/clip.bin"
for stamp in 20300101-000000 20300102-000000 20300103-000000; do made="$(lib backup_before_upgrade "$WORK/q" "$stamp" 2)"; check test $? -eq 0; done
check test "$made" = "$WORK/q/backups-update/before-update-20300103-000000.tar.gz"
check test "$(stat -c %a "$made" 2>/dev/null)" = "600"
check test "$(ls "$WORK/q/backups-update" 2>/dev/null | wc -l)" -eq 2
listing="$(tar -tzf "$made" 2>/dev/null)"
check grep -q "data/sub/users.json" <<<"$listing"
check test -z "$(grep "media/clip" <<<"$listing")"
# what an upgrade replaces besides `current` goes back as it was, and a unit it made goes away
mkdir -p "$WORK/s/p/voice" "$WORK/s/p/bin" "$WORK/s/units"
echo old >"$WORK/s/p/voice/program"; echo old >"$WORK/s/p/bin/helper"; echo old >"$WORK/s/units/armor-voice.service"
lib snapshot_install "$WORK/s/p" "$WORK/s/units" "$WORK/s/saved" >/dev/null; check test $? -eq 0
echo new >"$WORK/s/p/voice/program"; echo new >"$WORK/s/p/bin/helper"; echo new >"$WORK/s/units/armor-voice.service"; echo new >"$WORK/s/units/armor-new.service"
mkdir -p "$WORK/s/p/ai"; echo new >"$WORK/s/p/ai/program"
lib restore_install "$WORK/s/p" "$WORK/s/units" "$WORK/s/saved" >/dev/null; check test $? -eq 0
check test "$(cat "$WORK/s/p/voice/program")" = old
check test "$(cat "$WORK/s/p/bin/helper")" = old
check test "$(cat "$WORK/s/units/armor-voice.service")" = old
check test ! -e "$WORK/s/units/armor-new.service"
check test ! -e "$WORK/s/p/ai"
check grep -q 'undo_upgrade; restart_all' "$HERE/install_cm5.sh"
check grep -q 'trap on_exit EXIT' "$HERE/install_cm5.sh"

echo "$CHECKS checks, $FAILED failures"
if [[ "$FAILED" -ne 0 ]]; then exit 1; fi
echo "ARMOR_DEVOPS_INSTALL_ROLLBACK=PASS"
