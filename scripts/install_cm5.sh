#!/usr/bin/env bash
# =============================================================================
# A.R.M.O.R. - ARMOR-DEVOPS/scripts/install_cm5.sh
# Installs A.R.M.O.R. on a Raspberry Pi CM5 test bench as a fully separate
# project, next to (and without touching) any other software on the machine.
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
# What it does, and only this:
#   * a dedicated system user `armor` (no login shell, no sudo)
#   * everything under /opt/armor (releases, data, etc)
#   * two systemd units, armor-server and armor-studio, on their own ports
#   * optionally (--with-mqtt) a third unit, armor-mosquitto: A.R.M.O.R.'s own MQTT
#     broker on its own port, with its own passwords and ACL, never the system broker
#   * resource limits so the bench can never starve the other software
# What it never does: edit, restart or read anything belonging to another
# project, open a port outside the ones below (the two web ports, plus the broker's and the voice gateway's when they are installed), or touch the firewall.
#
# Usage (as root, from the unpacked release):
#   install_cm5.sh --public-host 192.168.0.180           # dry run: prints the plan
#   install_cm5.sh --public-host 192.168.0.180 --apply   # installs / upgrades
#   install_cm5.sh --public-host 192.168.0.180 --apply --with-mqtt   # also the broker
set -euo pipefail

PREFIX="/opt/armor"
SERVICE_USER="armor"
SERVER_PORT="18080"
STUDIO_PORT="18081"
# The second, optional HTTPS listeners of the server and of Studio (--https). The two ports above stay plain HTTP either way.
HTTPS_CHOICE=""; HTTPS_PORT=""; STUDIO_HTTPS_PORT=""
MQTT_PORT="18883"
WITH_MQTT=0
BACKUP_KEEP=""; BACKUP_COPY_TO=""; BACKUP_SETTINGS=""
BROKER_AUTH=""      # acl | dynsec | empty (an upgrade keeps what the install had)
WITH_BACKUP=0
WITH_ADMIN=0
WITH_MAINT=0
MQTT_PORT_GIVEN=0
WITH_VOICE=0
WITH_NETWORK=0
LOW_PRIORITY_ALL=0
SHARED_USER=0
NETWORK_NODE_ID=""
WITH_AI=0
AI_IP_RESTRICT=""     # on | off | empty (an upgrade keeps what the install had)
AI_IP_ALLOW=""
VOICE_PORT="18090"
BIND_ADDRESS="0.0.0.0"
PUBLIC_HOST=""
APPLY=0
ALSO_REACH=(); FORGET_REACH=0
RELEASE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

usage() {
  cat <<EOF
Usage: install_cm5.sh --public-host HOST [--apply] [--server-port N] [--studio-port N]
                      [--also-reach STUDIO_URL=SERVER_URL] [--forget-reach] [--bind ADDRESS] [--prefix DIR]
  --public-host  address the browser will use to reach this machine (required)
  --apply        actually install; without it the plan is only printed
  --also-reach   another way to reach this machine, for example from the Internet through a router:
                 --also-reach http://203.0.113.7:2601=http://203.0.113.7:2600 (Studio address = server address).
                 Repeatable, and remembered for the next installs; the browser is then allowed to log in that way too
  --forget-reach forget every address given with --also-reach before now
  --server-port  ARMOR-SERVER port (default ${SERVER_PORT})
  --studio-port  ARMOR-STUDIO port (default ${STUDIO_PORT})
  --with-mqtt    also run A.R.M.O.R.'s own MQTT broker (needs the mosquitto package installed)
  --mqtt-port    broker port (default ${MQTT_PORT}; never the standard 1883, which other software may use)
  --broker-auth acl|dynsec  with --with-mqtt: how the broker keeps its identities. acl (the default) is the password file and the ACL file that mqtt_identity.sh edits;
                 dynsec moves them, once, into the dynamic-security plugin of Mosquitto 2 (a JSON file the broker itself changes, managed with mosquitto_ctrl; the
                 administrator password is written to $PREFIX/etc/armor.dynsec.admin, mode 0600, and never printed). An upgrade keeps the mode of the install;
                 going back to acl is not done by this script
  --with-admin   also run the admin agent (armor-admin, as root, with a closed list of what it may do) so that an administrator can start, stop and
                 restart the services, edit their settings and add MQTT accounts from Studio; the server itself stays unprivileged
  --with-maintenance  also run the maintenance helper (armor-maintenance, as root): from Studio an administrator updates the A.R.M.O.R. programs from GitHub,
                 updates and reboots the operating system, and (only if ARMOR_MAINT_CONSOLE=1 is set in its environment file) uses a root console
  --with-ai      also run the observation service (armor-server-ai): it looks at the cameras through the server, notices movement, weighs it with the radar tracks and
                 the light, and tells the server, which raises the alarm while the system is armed; it holds no camera password and its token opens four routes only
  --ai-ip-restrict on|off  with --with-ai: on gives the unit of the observation service IPAddressDeny=any and IPAddressAllow=localhost (plus the addresses of
                 --ai-ip-allow A,B: addresses or networks, for a server on another machine), so the kernel drops every other connection of that service; off (the default) adds
                 nothing. An upgrade keeps what the install had.
  --with-network also run the network watcher (armor-network): it looks at the local network, tells the server what changes and changes nothing; it gets its own token
                 (--network-node-id NAME, default house-1)
  --with-voice   also run the voice gateway (armor-voice, on 127.0.0.1 only): the closed list of sixteen written and spoken commands (arm and disarm are confirmed
                 in two turns; the server asks it and carries out what it accepts, so the phone can send commands as text or voice)
  --backup-keep N  how many archives the daily backup keeps (14 unless given; 0 keeps every one, until the disk is full)
  --backup-copy-to DIR  also copy every archive to DIR (a mounted share or an external disk; an absolute path)
  --backup-settings on|off  also put $PREFIX/etc (secrets, broker accounts, certificate authorities) into the daily backup, so a new disk can be rebuilt without adopting every node again.
                 Off unless given: the backup then runs as root and its archives go to $PREFIX/backups-settings, which only root reads. All three are remembered by later runs
  --with-backup  a daily encrypted backup of $PREFIX/data (a timer; see scripts/backup_data.sh), kept under $PREFIX/backups
  --https        also serve the server and Studio over HTTPS on ports of their own (default 18443 and 18444), with the certificate of the local authority
                 (scripts/armor_lan_cert.py); the HTTP ports keep answering as before. Off by default; an upgrade keeps what the install had.
  --no-https     switch those HTTPS listeners off again
  --server-https-port, --studio-https-port   their ports
  --bind         address all services listen on (default ${BIND_ADDRESS})
  --low-priority run the server and the broker behind the other software of this machine too (by default only the observation, voice and network services go behind)
  --shared-user  run the voice, observation and network services as the same user as the server, as earlier versions did (by default each has a user of its own that cannot
                 read the server's secrets or data, nor reach the administration helper)
  --prefix       install directory (default ${PREFIX})
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --public-host) PUBLIC_HOST="${2:-}"; shift 2 ;;
    --apply) APPLY=1; shift ;;
    --server-port) SERVER_PORT="${2:-}"; shift 2 ;;
    --studio-port) STUDIO_PORT="${2:-}"; shift 2 ;;
    --https) HTTPS_CHOICE=1; shift ;;
    --no-https) HTTPS_CHOICE=0; shift ;;
    --server-https-port) HTTPS_PORT="${2:-}"; shift 2 ;;
    --studio-https-port) STUDIO_HTTPS_PORT="${2:-}"; shift 2 ;;
    --also-reach) ALSO_REACH+=("${2:-}"); shift 2 ;;
    --forget-reach) FORGET_REACH=1; shift ;;
    --with-mqtt) WITH_MQTT=1; shift ;;
    --mqtt-port) MQTT_PORT="${2:-}"; MQTT_PORT_GIVEN=1; shift 2 ;;
    --broker-auth) BROKER_AUTH="${2:-}"; shift 2 ;;
    --with-backup) WITH_BACKUP=1; shift ;;
    --backup-keep) BACKUP_KEEP="${2:-}"; shift 2 ;;
    --backup-copy-to) BACKUP_COPY_TO="${2:-}"; shift 2 ;;
    --backup-settings) BACKUP_SETTINGS="${2:-}"; shift 2 ;;
    --with-admin) WITH_ADMIN=1; shift ;;
    --with-maintenance) WITH_MAINT=1; shift ;;
    --with-voice) WITH_VOICE=1; shift ;;
    --with-network) WITH_NETWORK=1; shift ;;
    --low-priority) LOW_PRIORITY_ALL=1; shift ;;
    --shared-user) SHARED_USER=1; shift ;;
    --network-node-id) NETWORK_NODE_ID="${2:-}"; shift 2 ;;
    --with-ai) WITH_AI=1; shift ;;
    --ai-ip-restrict) AI_IP_RESTRICT="${2:-}"; shift 2 ;;
    --ai-ip-allow) AI_IP_ALLOW="${2:-}"; shift 2 ;;
    --bind) BIND_ADDRESS="${2:-}"; shift 2 ;;
    --prefix) PREFIX="${2:-}"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done

fail() { echo "ERROR: $*" >&2; exit 1; }
# An upgrade of an install that already has the broker (or the backup timer) keeps it, whether or not the flag is repeated.
[[ -f "$PREFIX/etc/armor.mqtt.env" ]] && WITH_MQTT=1
# The way the broker keeps its identities: the file of the plugin says it was moved; the choice is remembered, and never silently undone.
[[ -z "$BROKER_AUTH" || "$BROKER_AUTH" == "acl" || "$BROKER_AUTH" == "dynsec" ]] || fail "--broker-auth must be acl or dynsec"
if [[ -f "$PREFIX/etc/mosquitto/dynamic-security.json" ]]; then
  [[ "$BROKER_AUTH" != "acl" ]] || fail "this broker already keeps its identities in the dynamic-security plugin; going back to the password and ACL files is not done by this script"
  BROKER_AUTH="dynsec"
fi
[[ -z "$BROKER_AUTH" || "$WITH_MQTT" -eq 1 ]] || fail "--broker-auth needs --with-mqtt (it is about the broker's identities)"
if [[ "$WITH_MQTT" -eq 1 && -z "$BROKER_AUTH" ]]; then BROKER_AUTH="acl"; fi
[[ -f "$PREFIX/etc/armor.backup.passphrase" ]] && WITH_BACKUP=1
# The choices about the daily backup are remembered in etc/armor.backup.conf.
backup_setting() { sed -n "s/^$1=//p" "$PREFIX/etc/armor.backup.conf" 2>/dev/null | head -1 || true; }
BACKUP_KEEP="${BACKUP_KEEP:-$(backup_setting KEEP)}"; BACKUP_KEEP="${BACKUP_KEEP:-14}"
BACKUP_COPY_TO="${BACKUP_COPY_TO:-$(backup_setting COPY_TO)}"
BACKUP_SETTINGS="${BACKUP_SETTINGS:-$(backup_setting SETTINGS)}"; BACKUP_SETTINGS="${BACKUP_SETTINGS:-off}"
[[ "$BACKUP_KEEP" =~ ^[0-9]{1,4}$ ]] || fail "--backup-keep takes a whole number"
[[ -z "$BACKUP_COPY_TO" || "$BACKUP_COPY_TO" =~ ^/[A-Za-z0-9._/@+-]+$ ]] || fail "--backup-copy-to takes an absolute path with no spaces"
[[ "$BACKUP_SETTINGS" == "on" || "$BACKUP_SETTINGS" == "off" ]] || fail "--backup-settings takes on or off"
[[ -f "$PREFIX/etc/armor.admin.env" ]] && WITH_ADMIN=1
[[ -f "$PREFIX/etc/armor.maint.env" ]] && WITH_MAINT=1
# The broker keeps the port it was installed with when --mqtt-port is not repeated (the nodes are configured with it).
if [[ "$MQTT_PORT_GIVEN" -eq 0 && -f "$PREFIX/etc/armor.mqtt.env" ]]; then
  OLD_MQTT_PORT="$(sed -n 's#^ARMOR_MQTT_URL=mqtt://[^:/]*:\([0-9]*\).*#\1#p' "$PREFIX/etc/armor.mqtt.env" | head -1)"
  [[ -z "$OLD_MQTT_PORT" ]] || MQTT_PORT="$OLD_MQTT_PORT"
fi
[[ -f "$PREFIX/etc/armor.voice.env" ]] && WITH_VOICE=1
[[ -f "$PREFIX/etc/armor.network-node.env" ]] && WITH_NETWORK=1
if [[ -z "$NETWORK_NODE_ID" ]]; then   # an upgrade keeps the name the watcher was installed with
  NETWORK_NODE_ID="$(sed -n 's/^ARMOR_NETWORK_NODE_ID=//p' "$PREFIX/etc/armor.network-node.env" 2>/dev/null | head -1 || true)"   # a first install has no such file: that is not a failure under pipefail
  NETWORK_NODE_ID="${NETWORK_NODE_ID:-house-1}"
fi
[[ -f "$PREFIX/etc/armor.ai.env" ]] && WITH_AI=1
case "$AI_IP_RESTRICT" in
  ""|on|off) ;;
  *) echo "--ai-ip-restrict takes on or off" >&2; exit 2 ;;
esac
if [[ -n "$AI_IP_ALLOW" ]] && ! [[ "$AI_IP_ALLOW" =~ ^[0-9A-Fa-f:.]+(/[0-9]{1,3})?(,[0-9A-Fa-f:.]+(/[0-9]{1,3})?)*$ ]]; then
  echo "--ai-ip-allow takes addresses or networks separated by commas (for example 192.168.0.10,10.0.0.0/24)" >&2; exit 2
fi
# An upgrade keeps the filter of the observation service unless the option says otherwise (the file holds the extra addresses, one per line; an empty file is the filter with loopback only).
if [[ -z "$AI_IP_RESTRICT" && -f "$PREFIX/etc/armor.ai.ip-allow" ]]; then
  AI_IP_RESTRICT=on
  [[ -n "$AI_IP_ALLOW" ]] || AI_IP_ALLOW="$(paste -sd, "$PREFIX/etc/armor.ai.ip-allow")"
fi
[[ "$WITH_AI" -eq 1 ]] || AI_IP_RESTRICT=""
say()  { echo "[armor-install] $*"; }

# Two safeguards around the switch of `current` (also loaded alone by the tests with ARMOR_INSTALL_LIB_ONLY=1).
# Free space: an unpacked release holds its own node_modules, and a disk that fills up half way leaves a broken release folder.
preflight_free_space() {
  local dir="$1" min_mb="$2" free_mb
  while [[ ! -d "$dir" && "$dir" != "/" ]]; do dir="$(dirname "$dir")"; done
  free_mb="$(df -Pm "$dir" 2>/dev/null | awk 'NR==2 {print $4}')"
  [[ "$min_mb" =~ ^[0-9]+$ ]] || fail "ARMOR_MIN_FREE_MB must be a number of megabytes"
  [[ "$free_mb" =~ ^[0-9]+$ ]] || fail "cannot tell how much room $dir has"
  [[ "$free_mb" -ge "$min_mb" ]] || fail "only ${free_mb} MB free under $dir and ${min_mb} MB are needed (ARMOR_MIN_FREE_MB changes the figure)"
}
# Put `current` back on the release that was running before this install; nothing happens when there was none.
rollback_current() {
  local prefix="$1" previous="$2"
  [[ -n "$previous" && -d "$previous" ]] || return 1
  ln -sfn "$previous" "$prefix/current.new" && mv -Tf "$prefix/current.new" "$prefix/current"
}
# A copy of the settings and the data, made before the services that read hostile input get users of their own (the files change hands there): one file only root reads, under backups/.
# Nothing is made for a first install (nothing to keep). Prints the path of the copy.
backup_before_own_users() {
  local prefix="$1" stamp="$2" file
  [[ -d "$prefix/etc" || -d "$prefix/data" ]] || return 1
  file="$prefix/backups/before-own-users-$stamp.tar.gz"
  ( umask 077; { [[ -d "$prefix/backups" ]] || install -d -m 0700 "$prefix/backups"; } && tar -czf "$file" -C "$prefix" $( [[ -d "$prefix/etc" ]] && echo etc ) $( [[ -d "$prefix/data" ]] && echo data ) ) || return 2
  chmod 0600 "$file"
  echo "$file"
}
# A copy of the settings and the data before an upgrade changes the programs, in backups-update/ (only root reads it): going back to the old program does not bring back data the
# new one changed. Recordings and the cache of npm are left out; the newest `keep` stay. Nothing for a first install; 2 when the copy cannot be made.
backup_before_upgrade() {
  local prefix="$1" stamp="$2" keep="$3" folder file status=0 old parts=()
  [[ "$keep" -gt 0 && -d "$prefix/current" ]] || return 1
  [[ ! -d "$prefix/etc" ]] || parts+=(etc)
  [[ ! -d "$prefix/data" ]] || parts+=(data)
  [[ ${#parts[@]} -gt 0 ]] || return 1
  folder="$prefix/backups-update"; file="$folder/before-update-$stamp.tar.gz"
  ( umask 077; mkdir -p "$folder" ) || return 2
  chmod 0700 "$folder"
  ( umask 077; tar -czf "$file.part" -C "$prefix" --exclude=data/media --exclude=data/maintenance/npm-home --exclude='*.tmp' "${parts[@]}" ) || status=$?
  if [[ "$status" -gt 1 ]] || ! tar -tzf "$file.part" >/dev/null 2>&1; then rm -f -- "$file.part"; return 2; fi
  mv -f -- "$file.part" "$file"
  { ls -1 "$folder"/before-update-*.tar.gz | sort -r | tail -n +"$((keep + 1))"; } | while read -r old; do rm -f -- "$old"; done
  echo "$file"
}
# What an upgrade replaces besides `current`: the programs of the voice, observation and network services, the helper scripts and the units. Kept aside while it runs, put back when it fails.
snapshot_install() {
  local prefix="$1" units="$2" dest="$3" part
  mkdir -p "$dest/units"
  for part in voice ai apps bin; do
    [[ ! -d "$prefix/$part" ]] || cp -a "$prefix/$part" "$dest/$part" || return 1
  done
  for part in "$units"/armor-*.service "$units"/armor-*.timer; do
    [[ ! -f "$part" ]] || cp -a "$part" "$dest/units/" || return 1
  done
}
restore_install() {
  local prefix="$1" units="$2" saved="$3" part
  for part in voice ai apps bin; do
    rm -rf -- "${prefix:?}/$part"
    [[ ! -d "$saved/$part" ]] || cp -a "$saved/$part" "$prefix/$part"
  done
  for part in "$units"/armor-*.service "$units"/armor-*.timer; do
    [[ ! -f "$part" || -f "$saved/units/$(basename "$part")" ]] || rm -f -- "$part"      # a unit this run made
  done
  for part in "$saved"/units/*; do
    [[ ! -f "$part" ]] || cp -a "$part" "$units/"
  done
}
[[ "${ARMOR_INSTALL_LIB_ONLY:-0}" == "1" ]] && return 0 2>/dev/null

[[ -n "$PUBLIC_HOST" ]] || { usage >&2; fail "--public-host is required"; }
[[ "$PUBLIC_HOST" =~ ^[A-Za-z0-9.-]+$ ]] || fail "--public-host must be a host name or IPv4 address"
# Other ways in (a public address behind a router): remembered in armor.reach, one "studio=server" pair per line.
ORIGIN_PATTERN='https?://[A-Za-z0-9.-]+(:[0-9]{1,5})?'
REACH_FILE="$PREFIX/etc/armor.reach"
REACH_PAIRS=()
if [[ "$FORGET_REACH" -eq 0 && -f "$REACH_FILE" ]]; then
  while IFS= read -r line; do [[ "$line" =~ ^${ORIGIN_PATTERN}=${ORIGIN_PATTERN}$ ]] && REACH_PAIRS+=("$line"); done <"$REACH_FILE"
fi
for pair in "${ALSO_REACH[@]}"; do
  [[ "$pair" =~ ^${ORIGIN_PATTERN}=${ORIGIN_PATTERN}$ ]] || fail "--also-reach must look like http://HOST:PORT=http://HOST:PORT (Studio address = server address), not: $pair"
  REACH_PAIRS+=("$pair")
done
# An install that already serves HTTPS (TLS_CERT_PATH in its settings) keeps its certificate lines and its https:// addresses when this runs again.
OLD_NETWORK_ENV="$PREFIX/etc/armor.network.env"; SCHEME="http"; TLS_ENV_LINES=""
if [[ -f "$OLD_NETWORK_ENV" ]] && grep -q '^TLS_CERT_PATH=.' "$OLD_NETWORK_ENV"; then
  SCHEME="https"; TLS_ENV_LINES="$(grep -E '^(TLS_CERT_PATH|TLS_KEY_PATH|ARMOR_COOKIE_SECURE)=' "$OLD_NETWORK_ENV" || true)"
fi
CURL_TLS=(); [[ "$SCHEME" == "https" ]] && CURL_TLS=(-k)
# The second HTTPS listeners: the switch and the ports are remembered in armor.network.env.
old_setting() { sed -n "s/^$1=//p" "$OLD_NETWORK_ENV" 2>/dev/null | head -1 || true; }
HTTPS_ON="${HTTPS_CHOICE:-$(old_setting ARMOR_HTTPS)}"; [[ "$HTTPS_ON" == "1" ]] || HTTPS_ON=0
HTTPS_PORT="${HTTPS_PORT:-$(old_setting ARMOR_HTTPS_PORT)}"; HTTPS_PORT="${HTTPS_PORT:-18443}"
STUDIO_HTTPS_PORT="${STUDIO_HTTPS_PORT:-$(old_setting ARMOR_STUDIO_HTTPS_PORT)}"; STUDIO_HTTPS_PORT="${STUDIO_HTTPS_PORT:-18444}"
for port in "$HTTPS_PORT" "$STUDIO_HTTPS_PORT"; do
  [[ "$port" =~ ^[0-9]+$ && "$port" -ge 1024 && "$port" -le 65535 ]] || fail "ports must be numbers between 1024 and 65535"
done
if [[ "$HTTPS_ON" -eq 1 ]]; then
  [[ "$SCHEME" == "http" ]] || fail "this install already serves HTTPS on its main ports (TLS_CERT_PATH); --https adds a second listener to a plain HTTP install"
  [[ "$HTTPS_PORT" != "$STUDIO_HTTPS_PORT" && "$HTTPS_PORT" != "$SERVER_PORT" && "$HTTPS_PORT" != "$STUDIO_PORT" && "$STUDIO_HTTPS_PORT" != "$SERVER_PORT" && "$STUDIO_HTTPS_PORT" != "$STUDIO_PORT" ]] || fail "the HTTPS ports must differ from each other and from the HTTP ports"
fi
# The services listen only on --bind: the programs of this machine reach them on that address (on the loopback when they listen everywhere).
LOCAL_HOST="127.0.0.1"; [[ "$BIND_ADDRESS" == "0.0.0.0" ]] || LOCAL_HOST="$BIND_ADDRESS"
# Everything that is going to be copied is checked before anything is changed.
for needed in scripts/mqtt_identity.sh $([[ "$WITH_MQTT" -eq 1 ]] && echo scripts/armor_server.acl) $([[ "$BROKER_AUTH" == "dynsec" ]] && echo scripts/armor_dynsec.py); do
  [[ -f "$RELEASE_DIR/$needed" ]] || fail "the release has no $needed"
done
[[ "$WITH_ADMIN" -ne 1 || -f "$RELEASE_DIR/scripts/armor_admin_agent.py" ]] || fail "the release has no scripts/armor_admin_agent.py (needed by the admin agent)"
[[ "$WITH_MAINT" -ne 1 || -f "$RELEASE_DIR/scripts/armor_maintenance_agent.py" ]] || fail "the release has no scripts/armor_maintenance_agent.py (needed by the maintenance helper; deploy_cm5.sh sends it)"
STUDIO_ORIGINS="$SCHEME://$PUBLIC_HOST:$STUDIO_PORT"; SERVER_ORIGINS="$SCHEME://$PUBLIC_HOST:$SERVER_PORT"; REACH_UNIQUE=()
for pair in "${REACH_PAIRS[@]}"; do
  studio="${pair%%=*}"; server="${pair#*=}"
  [[ ",$STUDIO_ORIGINS," == *",$studio,"* ]] || STUDIO_ORIGINS="$STUDIO_ORIGINS,$studio"
  [[ ",$SERVER_ORIGINS," == *",$server,"* ]] || SERVER_ORIGINS="$SERVER_ORIGINS,$server"
  [[ " ${REACH_UNIQUE[*]:-} " == *" $pair "* ]] || REACH_UNIQUE+=("$pair")
done
for port in "$SERVER_PORT" "$STUDIO_PORT"; do
  [[ "$port" =~ ^[0-9]+$ && "$port" -ge 1024 && "$port" -le 65535 ]] || fail "ports must be numbers between 1024 and 65535"
done
[[ "$SERVER_PORT" != "$STUDIO_PORT" ]] || fail "the server and studio ports must differ"
if [[ "$WITH_MQTT" -eq 1 ]]; then
  [[ "$MQTT_PORT" =~ ^[0-9]+$ && "$MQTT_PORT" -ge 1024 && "$MQTT_PORT" -le 65535 ]] || fail "--mqtt-port must be a number between 1024 and 65535"
  [[ "$MQTT_PORT" != "1883" && "$MQTT_PORT" != "$SERVER_PORT" && "$MQTT_PORT" != "$STUDIO_PORT" ]] || fail "--mqtt-port must not be 1883 or another A.R.M.O.R. port"
fi
[[ "$PREFIX" =~ ^/opt/[A-Za-z0-9._-]+$ ]] || fail "--prefix must be one directory directly under /opt (never a place inside another project)"
# An existing, non-empty prefix must already be this project's own (an upgrade), never someone else's directory.
if [[ -d "$PREFIX" && -n "$(ls -A "$PREFIX" 2>/dev/null)" && ! -f "$PREFIX/etc/armor.network.env" ]]; then
  fail "$PREFIX already exists and is not an A.R.M.O.R. install; choose another --prefix"
fi
[[ -f "$RELEASE_DIR/server/dist/server.mjs" && -f "$RELEASE_DIR/studio/dist/index.html" ]] || fail "run this from an unpacked release (server/dist and studio/dist are missing)"

port_owner() { ss -tlnpH "sport = :$1" 2>/dev/null | head -1; }
# A port may already be in use only by this project's own unit (an upgrade).
check_port() {
  local port="$1" unit="$2" owner
  owner="$(port_owner "$port")"
  [[ -z "$owner" ]] && return 0
  systemctl is-active --quiet "$unit" 2>/dev/null && return 0
  fail "port $port is already in use by another program: $owner"
}
check_port "$SERVER_PORT" armor-server
check_port "$STUDIO_PORT" armor-studio
if [[ "$HTTPS_ON" -eq 1 ]]; then check_port "$HTTPS_PORT" armor-server; check_port "$STUDIO_HTTPS_PORT" armor-studio; fi
[[ "$WITH_MQTT" -ne 1 ]] || check_port "$MQTT_PORT" armor-mosquitto
[[ "$WITH_VOICE" -ne 1 ]] || check_port "$VOICE_PORT" armor-voice

say "plan"
say "  install prefix : $PREFIX (owner: $SERVICE_USER)"
say "  armor-server   : $BIND_ADDRESS:$SERVER_PORT"
say "  armor-studio   : $BIND_ADDRESS:$STUDIO_PORT"
say "  browser opens  : $SCHEME://$PUBLIC_HOST:$STUDIO_PORT"
[[ "$HTTPS_ON" -ne 1 ]] || say "  also over HTTPS: https://$PUBLIC_HOST:$STUDIO_HTTPS_PORT (server $HTTPS_PORT); the HTTP ports stay as they are"
for pair in "${REACH_UNIQUE[@]}"; do say "  also reachable : ${pair%%=*} (server ${pair#*=})"; done
[[ "$WITH_MQTT" -ne 1 ]] || say "  armor-mosquitto: $BIND_ADDRESS:$MQTT_PORT (own broker, own passwords)"
[[ "$BROKER_AUTH" != "dynsec" ]] || say "  broker identities: the dynamic-security plugin of Mosquitto 2 (managed with mosquitto_ctrl; mqtt_identity.sh no longer edits them)"
[[ "$WITH_AI" -ne 1 ]] || say "  armor-server-ai: looks at the cameras through the server (movement, weighed with the radars and the light) and tells it; its own token opens only four routes of the server"
[[ "$AI_IP_RESTRICT" != "on" ]] || say "  armor-server-ai: the kernel only lets its unit talk to localhost${AI_IP_ALLOW:+ and $AI_IP_ALLOW} (IPAddressDeny=any)"
[[ "$WITH_VOICE" -ne 1 ]] || say "  armor-voice    : 127.0.0.1:$VOICE_PORT (written and spoken commands: a closed list of sixteen, arm and disarm confirmed in two turns; only this machine can reach it)"
[[ "$WITH_BACKUP" -ne 1 ]] || say "  armor-backup   : daily, encrypted, kept under $PREFIX/backups"
[[ "$WITH_MAINT" -ne 1 ]] || say "  armor-maintenance: root helper on /run/armor-maint.sock (group $SERVICE_USER): updates from GitHub, the system's updates and, only if turned on in $PREFIX/etc/armor.maint.env, a root console"
[[ "$WITH_MAINT" -ne 1 ]] || say "  unattended-upgrades: automatic SECURITY updates of the system (security source only, on by default, switch and reboot window in Studio; it never reboots while the system is armed)"
[[ "$WITH_ADMIN" -ne 1 ]] || say "  armor-admin    : root agent on /run/armor-admin.sock (group $SERVICE_USER), allowed only the A.R.M.O.R. services, their settings files and the broker accounts"
say "  other software : untouched"
if [[ "$APPLY" -ne 1 ]]; then say "dry run only - add --apply to install"; exit 0; fi

[[ "$(id -u)" -eq 0 ]] || fail "--apply must run as root"
command -v node >/dev/null || fail "Node.js is required"
command -v npm >/dev/null || fail "npm is required"
preflight_free_space "$PREFIX" "${ARMOR_MIN_FREE_MB:-300}"
if [[ "$WITH_MQTT" -eq 1 ]]; then
  command -v mosquitto >/dev/null || fail "--with-mqtt needs the mosquitto package (its own service is not used; install it with your package manager)"
  command -v mosquitto_passwd >/dev/null || fail "--with-mqtt needs mosquitto_passwd (package mosquitto or mosquitto-clients)"
  if [[ "$BROKER_AUTH" == "dynsec" ]]; then
    command -v python3 >/dev/null || fail "--broker-auth dynsec needs python3"
    command -v mosquitto_ctrl >/dev/null || fail "--broker-auth dynsec needs mosquitto_ctrl (package mosquitto-clients)"
    DYNSEC_PLUGIN="$(find /usr/lib /usr/local/lib -name mosquitto_dynamic_security.so 2>/dev/null | head -n 1)"
    [[ -n "$DYNSEC_PLUGIN" ]] || fail "--broker-auth dynsec needs the dynamic-security plugin of Mosquitto 2 (mosquitto_dynamic_security.so), which this machine does not have"
  fi
fi

STAMP="$(date +%Y%m%d-%H%M%S)"
RELEASE="$PREFIX/releases/$STAMP"

if ! id "$SERVICE_USER" >/dev/null 2>&1; then
  say "creating system user $SERVICE_USER"
  useradd --system --home-dir "$PREFIX" --shell /usr/sbin/nologin --no-create-home "$SERVICE_USER"
fi
# The voice, observation and network services read hostile input (sound, camera pictures, whatever is on the network). Each runs as a user of its own: it is not in the group that
# reads the settings and the secrets, the server's data is closed to it and so is the socket of the administration helper, which runs as root.
VOICE_USER="$SERVICE_USER"; AI_USER="$SERVICE_USER"; NETWORK_USER="$SERVICE_USER"
if [[ "$SHARED_USER" -eq 0 ]]; then
  VOICE_USER="$SERVICE_USER-voice"; AI_USER="$SERVICE_USER-ai"; NETWORK_USER="$SERVICE_USER-net"
  FIRST_OWN=0
  for own in "$VOICE_USER" "$AI_USER" "$NETWORK_USER"; do id "$own" >/dev/null 2>&1 || FIRST_OWN=1; done
  if [[ "$FIRST_OWN" -eq 1 ]]; then
    if SAVED="$(backup_before_own_users "$PREFIX" "$STAMP")"; then say "kept a copy of the settings and the data before the services get users of their own: $SAVED"
    elif [[ -d "$PREFIX/etc" || -d "$PREFIX/data" ]]; then fail "could not make the copy of the settings and the data that is kept before the services get users of their own"; fi
  fi
  for own in "$VOICE_USER" "$AI_USER" "$NETWORK_USER"; do
    if ! id "$own" >/dev/null 2>&1; then
      say "creating system user $own"
      useradd --system --user-group --home-dir /nonexistent --shell /usr/sbin/nologin --no-create-home "$own"
    fi
  done
fi
DATA_COPIES="$(sed -n 's/^ARMOR_MAINT_PRE_UPDATE_BACKUP=//p' "$PREFIX/etc/armor.maint.env" 2>/dev/null | head -1 || true)"
[[ "$DATA_COPIES" =~ ^[0-9]{1,2}$ ]] || DATA_COPIES=3
if SAVED="$(backup_before_upgrade "$PREFIX" "$STAMP" "$DATA_COPIES")"; then say "kept a copy of the settings and the data before the upgrade: $SAVED"
elif [[ $? -eq 2 ]]; then fail "could not copy the settings and the data before the upgrade (free some room, or set ARMOR_MAINT_PRE_UPDATE_BACKUP=0 in $PREFIX/etc/armor.maint.env)"; fi
# From here on an upgrade that stops, for any reason, puts back what it replaced.
SNAPSHOT=""; SWITCHED=0; DONE=0; PREVIOUS_RELEASE="$(readlink -f "$PREFIX/current" 2>/dev/null || true)"
undo_upgrade() {
  [[ -n "$SNAPSHOT" ]] || return 0
  restore_install "$PREFIX" /etc/systemd/system "$SNAPSHOT" || { say "WARNING: what was there could not be put back; it is kept in $SNAPSHOT"; return 0; }
  [[ "$SWITCHED" -ne 1 ]] || rollback_current "$PREFIX" "$PREVIOUS_RELEASE" || true
  rm -rf -- "$SNAPSHOT"; SNAPSHOT=""
  systemctl daemon-reload || true
}
restart_all() {
  local unit
  for unit in armor-mosquitto armor-admin armor-maintenance armor-voice armor-network armor-server armor-studio armor-server-ai; do systemctl try-restart "$unit" 2>/dev/null || true; done
}
on_exit() {
  [[ "$DONE" -eq 1 || -z "$SNAPSHOT" ]] && return 0
  say "the upgrade did not finish: putting back what was there"
  undo_upgrade; restart_all
}
if [[ -n "$PREVIOUS_RELEASE" && -d "$PREVIOUS_RELEASE" ]]; then
  SNAPSHOT="$(mktemp -d "$PREFIX/.before-upgrade.XXXXXX")"
  snapshot_install "$PREFIX" /etc/systemd/system "$SNAPSHOT" || fail "could not set aside the programs the upgrade replaces"
  trap on_exit EXIT
fi
# 0751: those users pass through to their own code and folder, and can list nothing
install -d -o root -g "$SERVICE_USER" -m 0751 "$PREFIX"
install -d -o root -g "$SERVICE_USER" -m 0750 "$PREFIX/etc"
install -d -o "$SERVICE_USER" -g "$SERVICE_USER" -m 0750 "$PREFIX/releases" "$PREFIX/.npm"
install -d -o "$SERVICE_USER" -g "$SERVICE_USER" -m 0751 "$PREFIX/data"

say "installing release $STAMP"
install -d -o "$SERVICE_USER" -g "$SERVICE_USER" -m 0750 "$RELEASE" "$RELEASE/server" "$RELEASE/studio"
cp -a "$RELEASE_DIR/server/." "$RELEASE/server/"
cp -a "$RELEASE_DIR/studio/." "$RELEASE/studio/"
chown -R "$SERVICE_USER:$SERVICE_USER" "$RELEASE"
say "installing server dependencies (production only)"
sudo -u "$SERVICE_USER" env HOME="$PREFIX" npm_config_cache="$PREFIX/.npm" \
  npm --prefix "$RELEASE/server" ci --omit=dev --ignore-scripts --no-audit --no-fund --loglevel=error

ENV_FILE="$PREFIX/etc/armor.env"
random() { head -c "$1" /dev/urandom | base64 | tr -d '\n=+/' | head -c "$2"; }
if [[ ! -f "$ENV_FILE" ]]; then
  say "creating $ENV_FILE with new random secrets (kept across upgrades)"
  OLD_UMASK="$(umask)"; umask 0137
  cat >"$ENV_FILE" <<EOF
# A.R.M.O.R. test-bench environment. Generated once; never committed or printed.
ARMOR_INGEST_TOKEN=$(random 64 43)
ARMOR_CONTROL_TOKEN=$(random 64 43)
ARMOR_OPERATOR_TOKEN=$(random 64 43)
ARMOR_CAMERA_CONFIG_KEY=$(random 96 64)
ARMOR_STUDIO_USERNAME=admin
ARMOR_STUDIO_PASSWORD=$(random 48 32)
EOF
  umask "$OLD_UMASK"
  chown "root:$SERVICE_USER" "$ENV_FILE"; chmod 0640 "$ENV_FILE"
fi

if [[ "$WITH_BACKUP" -eq 1 ]]; then
  install -d -o "$SERVICE_USER" -g "$SERVICE_USER" -m 0750 "$PREFIX/backups"
  install -d -o root -g root -m 0755 "$PREFIX/bin"     # the programs, and with --backup-settings on one of them runs as root: the service account never writes here
  ( umask 027; printf 'KEEP=%s\nCOPY_TO=%s\nSETTINGS=%s\n' "$BACKUP_KEEP" "$BACKUP_COPY_TO" "$BACKUP_SETTINGS" >"$PREFIX/etc/armor.backup.conf" )
  [[ "$BACKUP_SETTINGS" != "on" ]] || install -d -o root -g root -m 0700 "$PREFIX/backups-settings"
  [[ -z "$BACKUP_COPY_TO" ]] || [[ -d "$BACKUP_COPY_TO" ]] || install -d -o "$SERVICE_USER" -g "$SERVICE_USER" -m 0750 "$BACKUP_COPY_TO"
  install -o root -g "$SERVICE_USER" -m 0750 "$(dirname "${BASH_SOURCE[0]}")/backup_data.sh" "$PREFIX/bin/backup_data.sh"
  BACKUP_PASS_FILE="$PREFIX/etc/armor.backup.passphrase"
  if [[ ! -f "$BACKUP_PASS_FILE" ]]; then
    say "creating $BACKUP_PASS_FILE with a new random passphrase (kept across upgrades - copy it somewhere else too, or old backups become unreadable if this disk is lost)"
    OLD_UMASK="$(umask)"; umask 0177
    random 32 24 >"$BACKUP_PASS_FILE"
    umask "$OLD_UMASK"
    chown "root:$SERVICE_USER" "$BACKUP_PASS_FILE"; chmod 0640 "$BACKUP_PASS_FILE"
  fi
fi

# Live video and captures need FFmpeg; when it is installed the server is pointed at it, and it gets more memory.
FFMPEG_BIN="$(command -v ffmpeg || true)"
FFMPEG_ENV_LINE=""; SERVER_MEMORY="384M"
if [[ -n "$FFMPEG_BIN" ]]; then FFMPEG_ENV_LINE="ARMOR_FFMPEG_PATH=$FFMPEG_BIN"; SERVER_MEMORY="768M"; say "FFmpeg found at $FFMPEG_BIN: live video enabled"; else say "FFmpeg not found: live video stays disabled (apt install ffmpeg, then run this again)"; fi

# Settings that follow this install (ports, host) live in their own file so a
# re-run can change them without touching the secrets above.
cat >"$PREFIX/etc/armor.network.env" <<EOF
ARMOR_HOST=$BIND_ADDRESS
ARMOR_PORT=$SERVER_PORT
ARMOR_STUDIO_ORIGIN=$STUDIO_ORIGINS
ARMOR_DATA_DIR=$PREFIX/data
ARMOR_STUDIO_HOST=$BIND_ADDRESS
ARMOR_STUDIO_PORT=$STUDIO_PORT
ARMOR_SERVER_ORIGIN=$SERVER_ORIGINS
${FFMPEG_ENV_LINE}
${TLS_ENV_LINES}
ARMOR_HTTPS=$HTTPS_ON
ARMOR_HTTPS_PORT=$HTTPS_PORT
ARMOR_STUDIO_HTTPS_PORT=$STUDIO_HTTPS_PORT
ARMOR_HTTPS_CERT_PATH=$PREFIX/etc/https/fullchain.pem
ARMOR_HTTPS_KEY_PATH=$PREFIX/etc/https/leaf.key
EOF
# The public certificate of the local authority, for the download in Studio; a value already set among the settings of the server wins.
grep -q '^ARMOR_LAN_CA_FILE=' "$ENV_FILE" || echo "ARMOR_LAN_CA_FILE=$PREFIX/etc/https/ca.crt" >>"$PREFIX/etc/armor.network.env"
chown "root:$SERVICE_USER" "$PREFIX/etc/armor.network.env"; chmod 0640 "$PREFIX/etc/armor.network.env"
if [[ ${#REACH_UNIQUE[@]} -gt 0 ]]; then printf '%s\n' "${REACH_UNIQUE[@]}" >"$REACH_FILE"; chown "root:$SERVICE_USER" "$REACH_FILE"; chmod 0640 "$REACH_FILE"; else rm -f "$REACH_FILE"; fi

ADMIN_ENV_LINE=""
if [[ "$WITH_ADMIN" -eq 1 ]]; then
  command -v python3 >/dev/null || fail "--with-admin needs python3"
  say "installing the admin agent"
  install -d -m 0755 -o root -g root "$PREFIX/bin"
  # Owned by root and not writable by the service user: the unprivileged server must never be able to change what runs as root.
  install -m 0755 -o root -g root "$RELEASE_DIR/scripts/armor_admin_agent.py" "$PREFIX/bin/armor_admin_agent.py"
  install -m 0755 -o root -g root "$RELEASE_DIR/scripts/mqtt_identity.sh" "$PREFIX/bin/mqtt_identity.sh"
  # The switch of the firewall that Studio has runs this one; its rules live in /etc/armor, which the unit of the helper may write.
  [[ ! -f "$RELEASE_DIR/scripts/firewall_core.sh" ]] || install -m 0755 -o root -g root "$RELEASE_DIR/scripts/firewall_core.sh" "$PREFIX/bin/firewall_core.sh"
  install -d -o root -g root -m 0750 /etc/armor
  # The token of the administration helper is read by systemd (as root) when it starts the server and the helper, and by nobody else: not by the group of the services either.
  if [[ ! -f "$PREFIX/etc/armor.admin.env" ]]; then
    ( umask 0177; printf 'ARMOR_ADMIN_TOKEN=%s\n' "$(head -c 48 /dev/urandom | base64 | tr -d '\n=+/' | head -c 40)" >"$PREFIX/etc/armor.admin.env" )
  fi
  chown root:root "$PREFIX/etc/armor.admin.env"; chmod 0600 "$PREFIX/etc/armor.admin.env"
  ADMIN_ENV_LINE="EnvironmentFile=$PREFIX/etc/armor.admin.env
Environment=ARMOR_ADMIN_SOCKET=/run/armor-admin.sock"
fi

MAINT_ENV_LINE=""
if [[ "$WITH_MAINT" -eq 1 ]]; then
  command -v python3 >/dev/null || fail "--with-maintenance needs python3"
  say "installing the maintenance helper"
  # The automatic security updates need the package; the helper writes its configuration (security source only) from the settings of Studio. A machine without apt, or
  # without a network, goes on without it and Studio says that the package is missing.
  if command -v apt-get >/dev/null && ! command -v unattended-upgrade >/dev/null; then
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends unattended-upgrades >/dev/null 2>&1 || say "  WARNING: unattended-upgrades could not be installed; the automatic security updates stay off until it is"
  fi
  install -d -m 0755 -o root -g root "$PREFIX/bin"
  install -m 0755 -o root -g root "$RELEASE_DIR/scripts/armor_maintenance_agent.py" "$PREFIX/bin/armor_maintenance_agent.py"
  # The way in from outside the house (Studio asks the helper to set up the VPN and the dynamic DNS name with these two; they do nothing until it does).
  # (armor_mqtt_tls.sh is the optional encrypted door of the broker, port 8883; it does nothing until it is run.)
  # (armor_lan_cert.py is the local certificate authority the administration helper orders; off until its settings file enables it.)
  # (armor_update_bundle.py is the update from one signed file, without GitHub; it does nothing until armor.maint.env says ARMOR_MAINT_BUNDLE=1.)
  for helper in armor_wireguard.sh armor_ddns.sh armor_mqtt_tls.sh armor_lan_cert.py armor_update_bundle.py restore_data.sh armor_doctor.py armor_dynsec.py firewall_core.sh; do [[ -f "$RELEASE_DIR/scripts/$helper" ]] && install -m 0755 -o root -g root "$RELEASE_DIR/scripts/$helper" "$PREFIX/bin/$helper"; done
  if [[ -f "$RELEASE_DIR/armor.project.json" ]]; then
    sed -n 's/^[[:space:]]*"version"[[:space:]]*:[[:space:]]*"\([0-9.]*\)".*/\1/p' "$RELEASE_DIR/armor.project.json" | head -1 >"$PREFIX/bin/VERSION" || true
    chmod 0644 "$PREFIX/bin/VERSION"
  fi
  if [[ ! -f "$PREFIX/etc/armor.maint.env" ]]; then
    # The console stays OFF until somebody turns it on here, on purpose (ARMOR_MAINT_CONSOLE=1).
    ( umask 0177; printf 'ARMOR_MAINT_TOKEN=%s\n# ARMOR_MAINT_CONSOLE=1\n' "$(head -c 48 /dev/urandom | base64 | tr -d '\n=+/' | head -c 40)" >"$PREFIX/etc/armor.maint.env" )
  fi
  chown root:root "$PREFIX/etc/armor.maint.env"; chmod 0600 "$PREFIX/etc/armor.maint.env"
  MAINT_ENV_LINE="EnvironmentFile=$PREFIX/etc/armor.maint.env
Environment=ARMOR_MAINT_SOCKET=/run/armor-maint.sock"
fi

VOICE_ENV_LINE=""
if [[ "$WITH_VOICE" -eq 1 ]]; then
  command -v python3 >/dev/null || fail "--with-voice needs python3"
  [[ -d "$RELEASE_DIR/voice/armor_voice_ai" ]] || fail "this release carries no voice gateway (voice/armor_voice_ai)"
  say "installing the voice gateway"
  # The code belongs to root and cannot be changed by the service user. It listens on the loopback address only and holds nothing of the system: it understands a phrase.
  rm -rf "$PREFIX/voice"
  install -d -m 0755 -o root -g root "$PREFIX/voice"
  cp -r "$RELEASE_DIR/voice/armor_voice_ai" "$PREFIX/voice/armor_voice_ai"
  find "$PREFIX/voice" -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true
  chown -R root:root "$PREFIX/voice"; chmod -R u=rwX,go=rX "$PREFIX/voice"
  # Two secrets, two files: the token that lets the server ask the gateway (the server reads it too), and the key that signs the confirmations (only the gateway reads it).
  if [[ ! -f "$PREFIX/etc/armor.voice.env" ]]; then
    ( umask 0137; printf 'ARMOR_VOICE_TOKEN=%s\n' "$(random 48 40)" >"$PREFIX/etc/armor.voice.env" )
  fi
  chown "root:$SERVICE_USER" "$PREFIX/etc/armor.voice.env"; chmod 0640 "$PREFIX/etc/armor.voice.env"
  if [[ ! -f "$PREFIX/etc/armor.voice.secret" ]]; then
    ( umask 0137; printf 'ARMOR_VOICE_CONFIRM_SECRET=%s\n' "$(random 48 40)" >"$PREFIX/etc/armor.voice.secret" )
  fi
  chown "root:$SERVICE_USER" "$PREFIX/etc/armor.voice.secret"; chmod 0640 "$PREFIX/etc/armor.voice.secret"
  # What the gateway needs to carry a turn through: the server it asks (with the token of an operator, the only one that can) and, optionally, the speech programs.
  OPERATOR_TOKEN="$(sed -n 's/^ARMOR_OPERATOR_TOKEN=//p' "$ENV_FILE" | head -1)"
  ( umask 0137; printf 'ARMOR_VOICE_SERVER_TOKEN=%s\n' "$OPERATOR_TOKEN" >"$PREFIX/etc/armor.voice.server" )
  chown "root:$SERVICE_USER" "$PREFIX/etc/armor.voice.server"; chmod 0640 "$PREFIX/etc/armor.voice.server"
  if [[ ! -f "$PREFIX/etc/armor.voice.engines" ]]; then
    ( umask 0137; cat >"$PREFIX/etc/armor.voice.engines" <<'ENGINES'
# The speech programs of the gateway (none is installed with it; scripts/voice_engines/install_voice_engines.sh --apply installs Vosk and Piper and writes the two lines below). Each reads its input on the standard input and writes its result on the standard output; no shell is used.
# Speech to text: gets a WAVE file (16 kHz, 16-bit, mono), writes the words. Text to speech: gets the words, writes a WAVE file (16 kHz, 16-bit, mono).
# The programs run with a short environment (PATH, HOME, LANG, TMPDIR and the variables that start with ARMOR_VOICE_ENGINE_). They share the 256 MB of the service: a model that needs
# more asks for a higher MemoryMax in a drop-in of armor-voice.service.
#ARMOR_VOICE_STT_COMMAND=/opt/armor/voice-engines/venv/bin/python /opt/armor/voice-engines/stt.py
#ARMOR_VOICE_TTS_COMMAND=/opt/armor/voice-engines/venv/bin/python /opt/armor/voice-engines/tts.py
ENGINES
    )
    chown "root:$SERVICE_USER" "$PREFIX/etc/armor.voice.engines"; chmod 0640 "$PREFIX/etc/armor.voice.engines"
  fi
  VOICE_ENV_LINE="EnvironmentFile=$PREFIX/etc/armor.voice.env
Environment=ARMOR_VOICE_URL=http://127.0.0.1:$VOICE_PORT"
fi

AI_ENV_LINE=""
if [[ "$WITH_AI" -eq 1 ]]; then
  command -v python3 >/dev/null || fail "--with-ai needs python3"
  [[ -d "$RELEASE_DIR/ai/armor_server_ai" ]] || fail "this release carries no observation service (ai/armor_server_ai)"
  say "installing the observation service"
  # The code belongs to root and cannot be changed by the service user; the service holds no camera address or password, only a token that opens four routes of the server.
  rm -rf "$PREFIX/ai"
  install -d -m 0755 -o root -g root "$PREFIX/ai"
  cp -r "$RELEASE_DIR/ai/armor_server_ai" "$PREFIX/ai/armor_server_ai"
  find "$PREFIX/ai" -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true
  chown -R root:root "$PREFIX/ai"; chmod -R u=rwX,go=rX "$PREFIX/ai"
  if [[ ! -f "$PREFIX/etc/armor.ai.env" ]]; then
    ( umask 0137; printf 'ARMOR_AI_TOKEN=%s\n' "$(random 48 40)" >"$PREFIX/etc/armor.ai.env" )
  fi
  chown "root:$SERVICE_USER" "$PREFIX/etc/armor.ai.env"; chmod 0640 "$PREFIX/etc/armor.ai.env"
  AI_ENV_LINE="EnvironmentFile=$PREFIX/etc/armor.ai.env"
fi

if [[ "$WITH_NETWORK" -eq 1 ]]; then
  command -v python3 >/dev/null || fail "--with-network needs python3"
  command -v openssl >/dev/null || fail "--with-network needs openssl (it derives the token of the watcher)"
  [[ -d "$RELEASE_DIR/network/src/armor_network" ]] || fail "this release carries no network watcher (network/src/armor_network)"
  [[ "$NETWORK_NODE_ID" =~ ^[a-z0-9][a-z0-9_-]{0,63}$ ]] || fail "--network-node-id must match ^[a-z0-9][a-z0-9_-]{0,63}\$"
  say "installing the network watcher as '$NETWORK_NODE_ID'"
  NETWORK_APP="$PREFIX/apps/ARMOR-NETWORK"
  rm -rf "$NETWORK_APP"
  install -d -m 0755 -o root -g root "$PREFIX/apps" "$NETWORK_APP"
  cp -r "$RELEASE_DIR/network/src" "$NETWORK_APP/src"
  for extra in pyproject.toml armor.project.json; do [[ ! -f "$RELEASE_DIR/network/$extra" ]] || cp "$RELEASE_DIR/network/$extra" "$NETWORK_APP/$extra"; done
  find "$NETWORK_APP" -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true
  chown -R root:root "$NETWORK_APP"; chmod -R u=rwX,go=rX "$NETWORK_APP"
  install -d -o "$NETWORK_USER" -g "$NETWORK_USER" -m 0750 "$PREFIX/data/network-watch"
  chown -R "$NETWORK_USER:$NETWORK_USER" "$PREFIX/data/network-watch"   # what an earlier installation left there changes hands
  # The watcher gets ITS OWN token, derived from the ingest token the way the server derives it: a saved login for `inspect` is only handed to the node that has it, and the process
  # that reads hostile data from the network never sees the other secrets of the server.
  INGEST_TOKEN="$(sed -n 's/^ARMOR_INGEST_TOKEN=//p' "$ENV_FILE" | head -1)"
  [[ -n "$INGEST_TOKEN" ]] || fail "$ENV_FILE has no ARMOR_INGEST_TOKEN"
  NODE_TOKEN="$(printf 'armor-node:%s' "$NETWORK_NODE_ID" | openssl dgst -sha256 -hmac "$INGEST_TOKEN" | sed 's/^.*= //')"
  ( umask 0137; printf 'ARMOR_INGEST_TOKEN=%s\nARMOR_NETWORK_NODE_ID=%s\n' "$NODE_TOKEN" "$NETWORK_NODE_ID" >"$PREFIX/etc/armor.network-node.env" )
  chown "root:$SERVICE_USER" "$PREFIX/etc/armor.network-node.env"; chmod 0640 "$PREFIX/etc/armor.network-node.env"
fi

MQTT_ENV_LINE=""
if [[ "$WITH_MQTT" -eq 1 ]]; then
  say "configuring A.R.M.O.R.'s own MQTT broker on port $MQTT_PORT"
  MQ="$PREFIX/etc/mosquitto"
  install -d -o "$SERVICE_USER" -g "$SERVICE_USER" -m 0750 "$MQ" "$PREFIX/data/mqtt"
  # More listeners the owner turns on later (scripts/armor_mqtt_tls.sh writes conf.d/armor-tls.conf); an empty folder changes nothing.
  install -d -o root -g "$SERVICE_USER" -m 0750 "$MQ/conf.d"
  if [[ ! -f "$PREFIX/etc/armor.mqtt.env" ]]; then
    SERVER_MQTT_PASSWORD="$(random 48 32)"
    ( umask 0177; : >"$MQ/passwd"; )
    mosquitto_passwd -b "$MQ/passwd" armor-server "$SERVER_MQTT_PASSWORD" >/dev/null
    # The server's block is the one file scripts/armor_server.acl (its topic lines only), the same one generate_secrets.sh and the tests use.
    { echo "# Managed by scripts/mqtt_identity.sh; one block per identity."; echo "user armor-server"; grep '^topic ' "$RELEASE_DIR/scripts/armor_server.acl"; } >"$MQ/acl"
    chown "root:$SERVICE_USER" "$MQ/passwd" "$MQ/acl"; chmod 0640 "$MQ/passwd" "$MQ/acl"
    ( umask 0137; printf 'ARMOR_MQTT_URL=mqtt://%s:%s\nARMOR_MQTT_USERNAME=armor-server\nARMOR_MQTT_PASSWORD=%s\n' "$LOCAL_HOST" "$MQTT_PORT" "$SERVER_MQTT_PASSWORD" >"$PREFIX/etc/armor.mqtt.env" )
    chown "root:$SERVICE_USER" "$PREFIX/etc/armor.mqtt.env"; chmod 0640 "$PREFIX/etc/armor.mqtt.env"
  fi
  # The address and port in the server's URL follow the broker's (--bind and --mqtt-port may have changed since the first install).
  # A server the owner moved to the encrypted door (mqtts://, see armor_mqtt_tls.sh server-tls) is left there.
  sed -i "s#^ARMOR_MQTT_URL=mqtt://.*#ARMOR_MQTT_URL=mqtt://$LOCAL_HOST:$MQTT_PORT#" "$PREFIX/etc/armor.mqtt.env"
  # An install made before devices existed: let the server listen on, and command, the devices' topics too.
  # An install made before the nodes said where their panel is, or before solar gateways or electrical nodes existed: let the server read those topics too (each line added once).
  if [[ ! -f "$MQ/dynamic-security.json" ]]; then
  while IFS= read -r ACL_LINE; do
    grep -qxF "$ACL_LINE" "$MQ/acl" || sed -i "/^topic write armor\/server\/alert\$/a $ACL_LINE" "$MQ/acl"
  done < <(grep '^topic ' "$RELEASE_DIR/scripts/armor_server.acl")
  grep -qx 'topic readwrite armor/device/#' "$MQ/acl" || sed -i '0,/^topic write armor\/server\/alert$/s//topic write armor\/server\/alert\ntopic readwrite armor\/device\/#/' "$MQ/acl"
  fi
  if [[ "$BROKER_AUTH" == "dynsec" && ! -f "$MQ/dynamic-security.json" ]]; then
    # Once: the identities and their rules move into the plugin's file, and the converter checks that it lets every identity do exactly what the ACL file did.
    python3 "$RELEASE_DIR/scripts/armor_dynsec.py" convert --passwd "$MQ/passwd" --acl "$MQ/acl" --out "$MQ/dynamic-security.json" --admin-password-file "$PREFIX/etc/armor.dynsec.admin" || fail "the identities of the broker could not be moved to the dynamic-security plugin; nothing was changed in the password and ACL files"
    chown "$SERVICE_USER:$SERVICE_USER" "$MQ/dynamic-security.json"; chmod 0600 "$MQ/dynamic-security.json"
    chown root:root "$PREFIX/etc/armor.dynsec.admin"; chmod 0600 "$PREFIX/etc/armor.dynsec.admin"
  fi
  if [[ "$BROKER_AUTH" == "dynsec" ]]; then
    BROKER_FILES="$(python3 "$RELEASE_DIR/scripts/armor_dynsec.py" conf --plugin "${DYNSEC_PLUGIN:-/usr/lib/mosquitto_dynamic_security.so}" --config-file "$MQ/dynamic-security.json")"
  else
    BROKER_FILES="password_file $MQ/passwd
acl_file $MQ/acl"
  fi
  cat >"$MQ/mosquitto.conf" <<EOF
# A.R.M.O.R. broker: authenticated only, its own port, its own files.
listener $MQTT_PORT $BIND_ADDRESS
allow_anonymous false
$BROKER_FILES
persistence true
persistence_location $PREFIX/data/mqtt/
log_dest stderr
connection_messages true
include_dir $MQ/conf.d
EOF
  chown "$SERVICE_USER:$SERVICE_USER" "$MQ/mosquitto.conf"; chmod 0640 "$MQ/mosquitto.conf"
  MQTT_ENV_LINE="EnvironmentFile=$PREFIX/etc/armor.mqtt.env"
fi

ln -sfn "$RELEASE" "$PREFIX/current.new" && mv -Tf "$PREFIX/current.new" "$PREFIX/current"
SWITCHED=1

HARDENING="NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
PrivateDevices=true
# Other users of this machine do not see the command lines of these processes (a camera's address with its password is one, while a picture is being taken).
ProtectProc=invisible
ProcSubset=pid
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectControlGroups=true
RestrictSUIDSGID=true
LockPersonality=true
RestrictNamespaces=true
# AF_NETLINK is needed by Node to list network interfaces (camera discovery).
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK
CapabilityBoundingSet=
SystemCallArchitectures=native
UMask=0077"

# Who goes first when the machine is busy. The server (the alarm) and the broker run at the normal priority; the observation, voice and network services, which can load the
# processor on their own, go behind. With --low-priority everything goes behind, for a machine shared with software that matters more.
LOW_PRIORITY="Nice=10
CPUWeight=20
IOWeight=20"
CORE_PRIORITY=""
if [[ "$LOW_PRIORITY_ALL" -eq 1 ]]; then CORE_PRIORITY="$LOW_PRIORITY"; fi

cat >/etc/systemd/system/armor-server.service <<EOF
[Unit]
Description=A.R.M.O.R. server (test bench)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$SERVICE_USER
Group=$SERVICE_USER
WorkingDirectory=$PREFIX/current/server
EnvironmentFile=$ENV_FILE
EnvironmentFile=$PREFIX/etc/armor.network.env
$MQTT_ENV_LINE
$ADMIN_ENV_LINE
$MAINT_ENV_LINE
$VOICE_ENV_LINE
$AI_ENV_LINE
ExecStart=$(command -v node) $PREFIX/current/server/dist/server.mjs
Restart=on-failure
RestartSec=3
MemoryMax=$SERVER_MEMORY
TasksMax=128
ReadWritePaths=$PREFIX/data
$HARDENING
$CORE_PRIORITY
# The machine monitor reads /proc/stat, meminfo, cpuinfo, net and mounts, which ProcSubset=pid hides; the processes of others stay invisible (ProtectProc).
ProcSubset=all

[Install]
WantedBy=multi-user.target
EOF

cat >/etc/systemd/system/armor-studio.service <<EOF
[Unit]
Description=A.R.M.O.R. Studio static host (test bench)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$SERVICE_USER
Group=$SERVICE_USER
WorkingDirectory=$PREFIX/current/studio
EnvironmentFile=$PREFIX/etc/armor.network.env
Environment=ARMOR_STUDIO_DIST=$PREFIX/current/studio/dist
ExecStart=$(command -v node) $PREFIX/current/studio/tools/serve.mjs
Restart=on-failure
RestartSec=3
MemoryMax=96M
TasksMax=32
$HARDENING
$CORE_PRIORITY

[Install]
WantedBy=multi-user.target
EOF

if [[ "$WITH_MQTT" -eq 1 ]]; then
  cat >/etc/systemd/system/armor-mosquitto.service <<EOF
[Unit]
Description=A.R.M.O.R. MQTT broker (test bench)
After=network-online.target
Wants=network-online.target
Before=armor-server.service

[Service]
Type=simple
User=$SERVICE_USER
Group=$SERVICE_USER
ExecStart=$(command -v mosquitto) -c $PREFIX/etc/mosquitto/mosquitto.conf
ExecReload=/bin/kill -HUP \$MAINPID
Restart=on-failure
RestartSec=3
MemoryMax=96M
TasksMax=64
ReadWritePaths=$PREFIX/data/mqtt
$HARDENING
$CORE_PRIORITY

[Install]
WantedBy=multi-user.target
EOF
fi

if [[ "$WITH_AI" -eq 1 ]]; then
  AI_IP_LINES=""
  if [[ "$AI_IP_RESTRICT" == "on" ]]; then
    AI_IP_LINES="IPAddressDeny=any
IPAddressAllow=localhost"
    if [[ -n "$AI_IP_ALLOW" ]]; then
      for address in ${AI_IP_ALLOW//,/ }; do AI_IP_LINES="$AI_IP_LINES
IPAddressAllow=$address"; done
    fi
    mkdir -p "$PREFIX/etc"
    printf '%s\n' ${AI_IP_ALLOW//,/ } >"$PREFIX/etc/armor.ai.ip-allow"
  elif [[ "$AI_IP_RESTRICT" == "off" ]]; then
    rm -f "$PREFIX/etc/armor.ai.ip-allow"
  fi
  cat >/etc/systemd/system/armor-server-ai.service <<EOF
[Unit]
Description=A.R.M.O.R. observation service (movement on the cameras, weighed with the radars; it recommends, the server decides)
After=network-online.target armor-server.service
Wants=armor-server.service

[Service]
Type=simple
User=$AI_USER
Group=$AI_USER
InaccessiblePaths=-/run/armor-admin.sock -/run/armor-maint.sock
Environment=PYTHONPATH=$PREFIX/ai
Environment=ARMOR_AI_SERVER_URL=$SCHEME://$LOCAL_HOST:$SERVER_PORT
EnvironmentFile=$PREFIX/etc/armor.ai.env
ExecStart=$(command -v python3) -m armor_server_ai.service
Restart=on-failure
RestartSec=5
MemoryMax=96M
TasksMax=32
$HARDENING
$LOW_PRIORITY
${AI_IP_LINES}

[Install]
WantedBy=multi-user.target
EOF
fi

if [[ "$WITH_VOICE" -eq 1 ]]; then
  cat >/etc/systemd/system/armor-voice.service <<EOF
[Unit]
Description=A.R.M.O.R. voice gateway (a closed list of sixteen commands, loopback only)
After=network-online.target
Before=armor-server.service

[Service]
Type=simple
User=$VOICE_USER
Group=$VOICE_USER
InaccessiblePaths=-/run/armor-admin.sock -/run/armor-maint.sock
Environment=PYTHONPATH=$PREFIX/voice
EnvironmentFile=$PREFIX/etc/armor.voice.env
EnvironmentFile=$PREFIX/etc/armor.voice.secret
EnvironmentFile=$PREFIX/etc/armor.voice.server
EnvironmentFile=-$PREFIX/etc/armor.voice.engines
Environment=ARMOR_VOICE_SERVER_URL=$SCHEME://$LOCAL_HOST:$SERVER_PORT
ExecStart=$(command -v python3) -m armor_voice_ai.service --host 127.0.0.1 --port $VOICE_PORT
Restart=on-failure
RestartSec=3
MemoryMax=256M
TasksMax=64
$HARDENING
$LOW_PRIORITY

[Install]
WantedBy=multi-user.target
EOF
fi

if [[ "$WITH_NETWORK" -eq 1 ]]; then
  # It needs `ping` (a raw ICMP socket from the system's own program: CAP_NET_RAW stays, the rest of the capabilities go) and the network, and writes only its own folder.
  # The look for a second DHCP server listens on the DHCP client port (68), which asks for CAP_NET_BIND_SERVICE: it is given only while that option is on in the watcher's config.json
  # (run this installer again after changing it).
  NETWORK_CAPS="CAP_NET_RAW"; NETWORK_AMBIENT=""
  if grep -Eqs '"rogue_dhcp"[[:space:]]*:[[:space:]]*true' "$PREFIX/data/network-watch/config.json"; then
    NETWORK_CAPS="CAP_NET_RAW CAP_NET_BIND_SERVICE"; NETWORK_AMBIENT="AmbientCapabilities=CAP_NET_BIND_SERVICE"
  fi
  cat >/etc/systemd/system/armor-network.service <<EOF
[Unit]
Description=A.R.M.O.R. network watcher (it looks at the local network and tells the server; it changes nothing)
After=network-online.target armor-server.service
Wants=network-online.target

[Service]
Type=simple
User=$NETWORK_USER
Group=$NETWORK_USER
InaccessiblePaths=-/run/armor-admin.sock -/run/armor-maint.sock
Environment=PYTHONPATH=$PREFIX/apps/ARMOR-NETWORK/src
EnvironmentFile=$PREFIX/etc/armor.network-node.env
ExecStart=$(command -v python3) -m armor_network watch --node-id $NETWORK_NODE_ID --server-url $SCHEME://$LOCAL_HOST:$SERVER_PORT --data-dir $PREFIX/data/network-watch
Restart=on-failure
RestartSec=5
MemoryMax=128M
TasksMax=256
ReadWritePaths=$PREFIX/data/network-watch
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
ProtectProc=invisible
ProcSubset=pid
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectControlGroups=true
LockPersonality=true
RestrictSUIDSGID=true
CapabilityBoundingSet=$NETWORK_CAPS
$NETWORK_AMBIENT
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK
SystemCallArchitectures=native
$LOW_PRIORITY

[Install]
WantedBy=multi-user.target
EOF
fi

if [[ "$WITH_MAINT" -eq 1 ]]; then
  # Not hardened like the admin agent on purpose: it needs the network (GitHub), write access to the programs and the system (apt), and the console needs everything.
  cat >/etc/systemd/system/armor-maintenance.service <<EOF
[Unit]
Description=A.R.M.O.R. maintenance helper (updates from GitHub, the system's updates, and the root console when it is turned on)
After=local-fs.target network-online.target

[Service]
Type=simple
# No User=/Group=: a service is root by default, and naming root explicitly next to the sandboxing options leaves it without CAP_SETUID, so apt cannot drop to its own user (_apt).
EnvironmentFile=$PREFIX/etc/armor.maint.env
Environment=ARMOR_PREFIX=$PREFIX
Environment=ARMOR_HEALTH_URL=$SCHEME://$LOCAL_HOST:$SERVER_PORT/healthz
Environment=ARMOR_MAINT_ARMED_URL=$SCHEME://$LOCAL_HOST:$SERVER_PORT/api/v1/maintenance/armed
ExecStart=$(command -v python3) $PREFIX/bin/armor_maintenance_agent.py --socket /run/armor-maint.sock --group $SERVICE_USER
Restart=on-failure
RestartSec=3
# No ProtectKernelModules: it makes /lib/modules read-only, and a kernel package (a system upgrade) writes there; the memory limit leaves room to build the initramfs.
NoNewPrivileges=true
ProtectHome=true
PrivateTmp=true
LockPersonality=true
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK
MemoryMax=1G
TasksMax=256

[Install]
WantedBy=multi-user.target
EOF
fi

if [[ "$WITH_ADMIN" -eq 1 ]]; then
  cat >/etc/systemd/system/armor-admin.service <<EOF
[Unit]
Description=A.R.M.O.R. admin agent (the only privileged part: a closed list of services, settings files and broker accounts)
After=local-fs.target

[Service]
Type=simple
User=root
Group=root
EnvironmentFile=$PREFIX/etc/armor.admin.env
Environment=ARMOR_PREFIX=$PREFIX
# The local authority lives under etc (this unit cannot see any home folder); the services read a copy of the certificate of the address in etc/https.
Environment=ARMOR_LAN_CA_DIR=$PREFIX/etc/lan-ca
Environment=ARMOR_LAN_SERVE_DIR=$PREFIX/etc/https
Environment=ARMOR_LAN_SERVE_GROUP=$SERVICE_USER
ExecStart=$(command -v python3) $PREFIX/bin/armor_admin_agent.py --socket /run/armor-admin.sock --group $SERVICE_USER
Restart=on-failure
RestartSec=3
NoNewPrivileges=true
ProtectSystem=strict
ReadWritePaths=$PREFIX/etc /run -/etc/armor
ProtectHome=true
PrivateTmp=true
ProtectKernelTunables=true
ProtectKernelModules=true
# AF_NETLINK is how nft talks to the kernel (the switch of the firewall); no network connection is possible.
RestrictAddressFamilies=AF_UNIX AF_NETLINK
LockPersonality=true
MemoryMax=64M
TasksMax=32

[Install]
WantedBy=multi-user.target
EOF
fi

if [[ "$WITH_BACKUP" -eq 1 ]]; then
  # The watcher keeps its folder for its own user: the backup joins that group to copy what it knows of the network.
  BACKUP_GROUPS=""
  [[ "$WITH_NETWORK" -ne 1 ]] || BACKUP_GROUPS="SupplementaryGroups=$NETWORK_USER"
  BACKUP_USER="$SERVICE_USER"; BACKUP_OUT="$PREFIX/backups"; BACKUP_ARGS="--keep $BACKUP_KEEP"; BACKUP_CAPS=""; BACKUP_WRITES=""
  if [[ "$BACKUP_SETTINGS" == "on" ]]; then
    # the settings hold files only root reads (and the accounts of the services): the backup runs as root, may read everything and nothing else, and writes where only root looks
    BACKUP_USER="root"; BACKUP_OUT="$PREFIX/backups-settings"; BACKUP_ARGS="$BACKUP_ARGS --etc-dir $PREFIX/etc"; BACKUP_CAPS="CapabilityBoundingSet=CAP_DAC_READ_SEARCH"
  fi
  if [[ -n "$BACKUP_COPY_TO" ]]; then BACKUP_ARGS="$BACKUP_ARGS --copy-to $BACKUP_COPY_TO"; BACKUP_WRITES="$BACKUP_COPY_TO"; fi
  cat >/etc/systemd/system/armor-backup.service <<EOF
[Unit]
Description=A.R.M.O.R. encrypted backup of $PREFIX/data

[Service]
Type=oneshot
User=$BACKUP_USER
Group=$BACKUP_USER
$BACKUP_GROUPS
ExecStart=$PREFIX/bin/backup_data.sh --data-dir $PREFIX/data --out-dir $BACKUP_OUT --passphrase-file $PREFIX/etc/armor.backup.passphrase $BACKUP_ARGS
MemoryMax=256M
TasksMax=16
ReadWritePaths=$BACKUP_OUT $BACKUP_WRITES
$HARDENING
$BACKUP_CAPS
EOF
  cat >/etc/systemd/system/armor-backup.timer <<EOF
[Unit]
Description=Daily A.R.M.O.R. backup (see armor-backup.service)

[Timer]
OnCalendar=daily
RandomizedDelaySec=1800
Persistent=true

[Install]
WantedBy=timers.target
EOF
fi

systemctl daemon-reload
systemctl enable armor-server armor-studio >/dev/null
if [[ "$WITH_MQTT" -eq 1 ]]; then
  systemctl enable armor-mosquitto >/dev/null
  systemctl restart armor-mosquitto
fi
if [[ "$WITH_BACKUP" -eq 1 ]]; then
  systemctl enable --now armor-backup.timer >/dev/null
fi
if [[ "$WITH_ADMIN" -eq 1 ]]; then
  systemctl enable armor-admin >/dev/null
  systemctl restart armor-admin
fi
if [[ "$WITH_MAINT" -eq 1 ]]; then
  systemctl enable armor-maintenance >/dev/null
  systemctl restart armor-maintenance
fi
if [[ "$WITH_VOICE" -eq 1 ]]; then
  systemctl enable armor-voice >/dev/null
  systemctl restart armor-voice
fi
if [[ "$WITH_NETWORK" -eq 1 ]]; then
  systemctl enable armor-network >/dev/null
  systemctl restart armor-network
fi
if [[ "$WITH_AI" -eq 1 ]]; then
  systemctl enable armor-server-ai >/dev/null
fi
systemctl restart armor-server armor-studio
[[ "$WITH_AI" -ne 1 ]] || systemctl restart armor-server-ai

say "waiting for the services"
ok=0
for _ in $(seq 1 30); do
  if curl -fsS "${CURL_TLS[@]}" "$SCHEME://$LOCAL_HOST:$SERVER_PORT/healthz" >/dev/null 2>&1 && curl -fsS "${CURL_TLS[@]}" "$SCHEME://$LOCAL_HOST:$STUDIO_PORT/healthz" >/dev/null 2>&1; then ok=1; break; fi
  sleep 1
done
if [[ "$ok" -ne 1 ]]; then
  journalctl -u armor-server -u armor-studio -n 30 --no-pager >&2 || true
  # An upgrade that does not come up goes back to the release that was running (a first install has none to go back to).
  if rollback_current "$PREFIX" "$PREVIOUS_RELEASE"; then
    : >"$RELEASE/.armor-failed"   # "go back" from Studio never picks a release that did not come up
    say "the new release did not become healthy: going back to $PREVIOUS_RELEASE"
    undo_upgrade; restart_all
    systemctl restart armor-server armor-studio || true
    [[ "$WITH_AI" -ne 1 ]] || systemctl restart armor-server-ai || true
    back=0
    for _ in $(seq 1 30); do
      if curl -fsS "${CURL_TLS[@]}" "$SCHEME://$LOCAL_HOST:$SERVER_PORT/healthz" >/dev/null 2>&1 && curl -fsS "${CURL_TLS[@]}" "$SCHEME://$LOCAL_HOST:$STUDIO_PORT/healthz" >/dev/null 2>&1; then back=1; break; fi
      sleep 1
    done
    [[ "$back" -eq 1 ]] && fail "the services did not become healthy; the previous release is running again (the failed one stays in $RELEASE)"
    fail "the services did not become healthy, and neither did the previous release after going back to it"
  fi
  fail "the services did not become healthy"
fi

DONE=1
[[ -z "$SNAPSHOT" ]] || rm -rf -- "$SNAPSHOT"
# Keep the four newest releases; older ones are moved aside, never deleted.
mkdir -p "$PREFIX/releases-old"
{ ls -1dt "$PREFIX"/releases/*/ 2>/dev/null || true; } | tail -n +5 | while read -r old; do mv "$old" "$PREFIX/releases-old/" || true; done
# ... and the set-aside ones are not kept for ever either (each holds its node_modules): the six newest stay. The copies the maintenance helper makes (maint-*) are pruned by the helper.
{ ls -1dt "$PREFIX"/releases-old/[0-9]*/ 2>/dev/null || true; } | tail -n +7 | while read -r old; do rm -rf -- "$old" || true; done   # nothing set aside yet (a first install) is not an error under pipefail

say "A.R.M.O.R. is running"
say "  Studio : $SCHEME://$PUBLIC_HOST:$STUDIO_PORT"
say "  Server : $SCHEME://$PUBLIC_HOST:$SERVER_PORT/healthz"
if [[ "$HTTPS_ON" -eq 1 ]]; then
  say "  HTTPS  : https://$PUBLIC_HOST:$STUDIO_HTTPS_PORT (server $HTTPS_PORT)"
  [[ -f "$PREFIX/etc/https/fullchain.pem" ]] || say "  WARNING: there is no certificate yet in $PREFIX/etc/https; HTTPS starts by itself within a minute of making it (docs/LAN_CERTIFICATE.md)"
fi
[[ "$WITH_MQTT" -ne 1 ]] || say "  Broker : mqtt://$PUBLIC_HOST:$MQTT_PORT (add devices with scripts/mqtt_identity.sh)"
say "  Studio login user 'admin'; its password is in $ENV_FILE (ARMOR_STUDIO_PASSWORD), readable by root"
