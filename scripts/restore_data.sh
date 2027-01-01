#!/usr/bin/env bash
# ARMOR-DEVOPS - restore an encrypted data backup made by backup_data.sh.
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
#
# Without --apply it only lists what the archive holds. With --apply it restores
# into --data-dir; an existing, non-empty data directory is never overwritten or
# deleted: it is renamed to <dir>.before-restore-<time>, and only once the whole
# archive has been unpacked next to it. Stop armor-server before restoring: it is
# refused while that service runs.
set -euo pipefail

usage() {
  cat <<'USAGE'
Usage: restore_data.sh --file ARCHIVE --data-dir DIR --passphrase-file FILE [--apply] [--volumes-to DIR] [--etc-to DIR] [--while-running]

  --volumes-to  with --apply: also put the tar of each Docker volume that the backup holds
                (made with --compose-volume) in DIR; put one back with
                docker run --rm -i -v NAME:/volume busybox tar -C /volume -xf - < DIR/NAME.tar
  --etc-to      with --apply: put the settings that the backup holds (made with --etc-dir) in DIR; they are
                never written over the live ones: copy what you need from there
  --while-running  restore even though armor-server is active (only for a folder it does not use)
USAGE
}

FILE="" DATA_DIR="" PASS_FILE="" APPLY=0 VOLUMES_TO="" ETC_TO="" WHILE_RUNNING=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --file) FILE="${2:-}"; shift 2 ;;
    --data-dir) DATA_DIR="${2:-}"; shift 2 ;;
    --passphrase-file) PASS_FILE="${2:-}"; shift 2 ;;
    --apply) APPLY=1; shift ;;
    --volumes-to) VOLUMES_TO="${2:-}"; shift 2 ;;
    --etc-to) ETC_TO="${2:-}"; shift 2 ;;
    --while-running) WHILE_RUNNING=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done
[[ -f "$FILE" && -n "$DATA_DIR" && -f "$PASS_FILE" ]] || { usage >&2; exit 2; }
command -v openssl >/dev/null || { echo "openssl is required" >&2; exit 1; }
# A native Windows openssl (Git Bash) does not translate the path inside "file:"; give it a Windows path.
PASS_PATH="$PASS_FILE"; if command -v cygpath >/dev/null 2>&1; then PASS_PATH="$(cygpath -m "$PASS_FILE")"; fi

if [[ -f "$FILE.sha256" ]]; then
  ( cd "$(dirname "$FILE")" && sha256sum -c "$(basename "$FILE").sha256" >/dev/null ) || { echo "the archive does not match its checksum" >&2; exit 1; }
fi

decrypt() { openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass "file:$PASS_PATH" -in "$FILE"; }
LISTING="$(decrypt | tar -tzf -)" || { echo "wrong passphrase or damaged archive" >&2; exit 1; }
if [[ "$APPLY" -ne 1 ]]; then
  echo "$LISTING"
  echo "ARMOR_RESTORE=DRY-RUN entries=$(echo "$LISTING" | wc -l)"
  exit 0
fi

# An archive never contains absolute paths or parent references; refuse one that does.
# No pipes here: with a long listing the reader of a pipe leaves early, the writer dies of it and `pipefail` ends the script without a word (or lets a bad path through).
if grep -qE '(^/|(^|/)\.\.(/|$))' <<<"$LISTING"; then echo "the archive holds unsafe paths" >&2; exit 1; fi

PARENT="$(cd "$(dirname "$DATA_DIR")" && pwd)"
BASE="$(basename "$DATA_DIR")"
FIRST="${LISTING%%$'\n'*}"
ARCHIVE_BASE="${FIRST%%/*}"
[[ "$ARCHIVE_BASE" != "armor-volumes" && "$ARCHIVE_BASE" != "armor-etc" ]] || { echo "the archive does not start with a data directory" >&2; exit 1; }
if [[ "$WHILE_RUNNING" -ne 1 ]] && command -v systemctl >/dev/null 2>&1 && systemctl is-active --quiet armor-server 2>/dev/null; then
  echo "armor-server is running: stop it first (sudo systemctl stop armor-server)" >&2; exit 1
fi
# The whole archive is unpacked next to the data before anything is moved: a failure half way (no room, a damaged disk) leaves the data where it was.
TMP="$(mktemp -d "$PARENT/.armor-restore.XXXXXX")"
trap 'rm -rf -- "$TMP"' EXIT
decrypt | tar -xzf - -C "$TMP" || { echo "the archive could not be unpacked: the data directory was not touched" >&2; exit 1; }
[[ -d "$TMP/$ARCHIVE_BASE" ]] || { echo "the archive does not hold a data directory" >&2; exit 1; }
MOVED=""
if [[ -d "$DATA_DIR" && -n "$(ls -A "$DATA_DIR" 2>/dev/null)" ]]; then
  MOVED="$PARENT/$BASE.before-restore-$(date -u +%Y%m%dT%H%M%SZ)"
  mv -- "$DATA_DIR" "$MOVED"
  echo "the previous data directory was kept at $MOVED"
elif [[ -d "$DATA_DIR" ]]; then
  rmdir -- "$DATA_DIR"
fi
if ! mv -- "$TMP/$ARCHIVE_BASE" "$DATA_DIR"; then
  [[ -z "$MOVED" ]] || mv -- "$MOVED" "$DATA_DIR"
  echo "the restored data could not be put in place" >&2; exit 1
fi
if [[ -n "$ETC_TO" && -d "$TMP/armor-etc" ]]; then
  ( umask 077; mkdir -p "$ETC_TO" )
  cp -a "$TMP/armor-etc/." "$ETC_TO/"
  echo "the settings were put in $ETC_TO"
fi
if [[ -n "$VOLUMES_TO" && -d "$TMP/armor-volumes" ]]; then
  mkdir -p "$VOLUMES_TO"
  cp -a "$TMP/armor-volumes/." "$VOLUMES_TO/"
  echo "the Docker volume archives were put in $VOLUMES_TO"
fi
echo "ARMOR_RESTORE=PASS data-dir=$DATA_DIR"
