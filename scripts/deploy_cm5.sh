#!/usr/bin/env bash
# =============================================================================
# A.R.M.O.R. - ARMOR-DEVOPS/scripts/deploy_cm5.sh
# Builds ARMOR-SERVER and ARMOR-STUDIO on this computer, sends one release
# archive to the CM5 test bench and runs install_cm5.sh there.
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
# Usage: deploy_cm5.sh --host 192.168.0.180 --user <user> --key ~/.ssh/id_key [--port N] [--public-host H] [--apply] [--with-mqtt] [--with-admin] [--with-voice] [--with-ai] [--with-backup] [--with-maintenance] [--with-network] [--shared-user] [--network-node-id NAME] [--server-port N] [--studio-port N] [--mqtt-port N] [--bind ADDRESS]
#        --port N          the SSH port, when it is not 22 (a router that forwards a public port to it)
#        --host-fingerprint SHA256:...   pin the SSH host key (ssh-keygen -lf of the CM5 host key): another machine at that address is refused before anything is built
#        --public-host H   the address the browser uses, when it is not --host
#        [--also-reach http://PUBLIC:2601=http://PUBLIC:2600] [--forget-reach]   (another address the browser may log in from)
#        [--broker-auth acl|dynsec] [--ai-ip-restrict on|off] [--ai-ip-allow LIST] [--low-priority] [--backup-keep N] [--backup-copy-to DIR] [--backup-settings on|off]   (passed to the installer)
# Without --apply the remote side only prints its plan.
set -euo pipefail

HOST=""; USER_NAME=""; KEY=""; APPLY=""; EXTRA=""; SSH_PORT=""; PUBLIC_HOST=""; HOST_FP=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --host) HOST="${2:-}"; shift 2 ;;
    --user) USER_NAME="${2:-}"; shift 2 ;;
    --key) KEY="${2:-}"; shift 2 ;;
    --port) SSH_PORT="${2:-}"; shift 2 ;;
    --host-fingerprint) HOST_FP="${2:-}"; shift 2 ;;
    --public-host) PUBLIC_HOST="${2:-}"; shift 2 ;;
    --apply) APPLY="--apply"; shift ;;
    --with-mqtt) EXTRA="$EXTRA --with-mqtt"; shift ;;
    --with-admin) EXTRA="$EXTRA --with-admin"; shift ;;
    --with-voice) EXTRA="$EXTRA --with-voice"; shift ;;
    --with-ai) EXTRA="$EXTRA --with-ai"; shift ;;
    --with-backup) EXTRA="$EXTRA --with-backup"; shift ;;
    --with-network) EXTRA="$EXTRA --with-network"; shift ;;
    --network-node-id) EXTRA="$EXTRA --network-node-id $(printf '%q' "${2:-}")"; shift 2 ;;
    --with-maintenance) EXTRA="$EXTRA --with-maintenance"; shift ;;
    --shared-user) EXTRA="$EXTRA --shared-user"; shift ;;
    --low-priority) EXTRA="$EXTRA --low-priority"; shift ;;
    --broker-auth|--ai-ip-restrict|--ai-ip-allow|--backup-keep|--backup-copy-to|--backup-settings) EXTRA="$EXTRA $1 $(printf '%q' "${2:-}")"; shift 2 ;;
    --mqtt-port|--server-port|--studio-port|--bind) EXTRA="$EXTRA $1 $(printf '%q' "${2:-}")"; shift 2 ;;
    --also-reach) EXTRA="$EXTRA --also-reach $(printf '%q' "${2:-}")"; shift 2 ;;
    --forget-reach) EXTRA="$EXTRA --forget-reach"; shift ;;
    --https|--no-https) EXTRA="$EXTRA $1"; shift ;;
    --server-https-port|--studio-https-port) EXTRA="$EXTRA $1 $(printf '%q' "${2:-}")"; shift 2 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done
[[ -n "$HOST" && -n "$USER_NAME" ]] || { echo "usage: deploy_cm5.sh --host H --user U [--key K] [--port N] [--public-host H] [--apply] [--with-mqtt] [--with-admin] [--with-voice] [--with-ai] [--with-backup] [--with-maintenance] [--with-network] [--shared-user] [--network-node-id NAME] [--server-port N] [--studio-port N] [--mqtt-port N] [--bind ADDRESS] [--also-reach STUDIO_URL=SERVER_URL]" >&2; exit 2; }

# These three words are pasted into the command the remote shell runs: only the characters of a host name, an address and an account are accepted.
[[ "$HOST" =~ ^[A-Za-z0-9._:-]+$ ]] || { echo "--host must be a host name or an address" >&2; exit 2; }
[[ "$USER_NAME" =~ ^[A-Za-z_][A-Za-z0-9._-]*$ ]] || { echo "--user must be an account name" >&2; exit 2; }
[[ -z "$PUBLIC_HOST" || "$PUBLIC_HOST" =~ ^[A-Za-z0-9.-]+$ ]] || { echo "--public-host must be a host name or IPv4 address" >&2; exit 2; }
[[ -z "$SSH_PORT" || "$SSH_PORT" =~ ^[0-9]{1,5}$ ]] || { echo "--port must be a number" >&2; exit 2; }
[[ -z "$HOST_FP" || "$HOST_FP" =~ ^SHA256:[A-Za-z0-9+/]{43}=?$ ]] || { echo "--host-fingerprint must look like SHA256:<43 base64 characters> (ssh-keygen -lf of the host key)" >&2; exit 2; }
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SSH_OPTS=(-o BatchMode=yes -o ConnectTimeout=10)
[[ -n "$KEY" ]] && SSH_OPTS+=(-i "$KEY")
SCP_OPTS=("${SSH_OPTS[@]}")
[[ -n "$SSH_PORT" ]] && { SSH_OPTS+=(-p "$SSH_PORT"); SCP_OPTS+=(-P "$SSH_PORT"); }
# The address the browser will use defaults to the one the deploy connects to; give --public-host when they differ (an SSH port forwarded by a router).
PUBLIC_HOST="${PUBLIC_HOST:-$HOST}"
STAMP="$(date +%Y%m%d-%H%M%S)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
# With --host-fingerprint the connection is pinned to the host key that has this fingerprint (checked before anything is built): another machine at that address is refused.
if [[ -n "$HOST_FP" ]]; then
  "$ROOT/ARMOR-DEVOPS/scripts/ssh_host_pin.sh" "$HOST" "${SSH_PORT:-22}" "$HOST_FP" "$WORK/known_hosts" || exit 3
  PIN_OPTS=(-o "UserKnownHostsFile=$WORK/known_hosts" -o StrictHostKeyChecking=yes)
  SSH_OPTS+=("${PIN_OPTS[@]}"); SCP_OPTS+=("${PIN_OPTS[@]}")
fi

# Build in a clean copy: a developer may have the servers running from the
# working trees, and a reinstall in place would fight them for locked files.
copy_sources() {
  mkdir -p "$WORK/build/$1"
  tar -C "$ROOT/$1" --exclude=node_modules --exclude=dist --exclude=data --exclude=.env --exclude=.git -cf - . | tar -C "$WORK/build/$1" -xf -
}
echo "[deploy] building ARMOR-SERVER"
copy_sources ARMOR-SERVER
( cd "$WORK/build/ARMOR-SERVER" && npm ci --no-audit --no-fund --loglevel=error && npm run typecheck && npm test && npm run build )
echo "[deploy] building ARMOR-STUDIO"
copy_sources ARMOR-STUDIO
( cd "$WORK/build/ARMOR-STUDIO" && npm ci --no-audit --no-fund --loglevel=error && npm run typecheck && npm test && npm run build )

mkdir -p "$WORK/release/server" "$WORK/release/studio/tools" "$WORK/release/scripts"
cp -r "$WORK/build/ARMOR-SERVER/dist" "$WORK/release/server/dist"
cp "$WORK/build/ARMOR-SERVER/package.json" "$WORK/build/ARMOR-SERVER/package-lock.json" "$WORK/release/server/"
cp -r "$WORK/build/ARMOR-STUDIO/dist" "$WORK/release/studio/dist"
cp "$WORK/build/ARMOR-STUDIO/tools/serve.mjs" "$WORK/release/studio/tools/"
cp "$ROOT/ARMOR-DEVOPS/scripts/install_cm5.sh" "$ROOT/ARMOR-DEVOPS/scripts/mqtt_identity.sh" "$ROOT/ARMOR-DEVOPS/scripts/armor_server.acl" "$ROOT/ARMOR-DEVOPS/scripts/armor_admin_agent.py" "$ROOT/ARMOR-DEVOPS/scripts/armor_maintenance_agent.py" "$ROOT/ARMOR-DEVOPS/scripts/armor_update_bundle.py" "$ROOT/ARMOR-DEVOPS/scripts/firewall_core.sh" "$ROOT/ARMOR-DEVOPS/scripts/backup_data.sh" "$ROOT/ARMOR-DEVOPS/scripts/restore_data.sh" "$ROOT/ARMOR-DEVOPS/scripts/armor_wireguard.sh" "$ROOT/ARMOR-DEVOPS/scripts/armor_ddns.sh" "$ROOT/ARMOR-DEVOPS/scripts/armor_mqtt_tls.sh" "$ROOT/ARMOR-DEVOPS/scripts/armor_lan_cert.py" "$ROOT/ARMOR-DEVOPS/scripts/armor_dynsec.py" "$ROOT/ARMOR-DEVOPS/scripts/armor_doctor.py" "$ROOT/ARMOR-DEVOPS/scripts/node_roles.json" "$ROOT/ARMOR-DEVOPS/scripts/ports.json" "$WORK/release/scripts/"
# The installer reads the version of this repository from here (it is what the maintenance helper shows for "devops").
cp "$ROOT/ARMOR-DEVOPS/armor.project.json" "$WORK/release/"
# The voice gateway is plain Python with nothing to build: its package goes as it is (without caches), and is installed only with --with-voice.
if [[ -d "$ROOT/ARMOR-VOICE-AI/src/armor_voice_ai" ]]; then
  mkdir -p "$WORK/release/voice"
  tar -C "$ROOT/ARMOR-VOICE-AI/src" --exclude=__pycache__ -cf - armor_voice_ai | tar -C "$WORK/release/voice" -xf -
fi
# The network watcher too: plain Python with nothing to build, installed only with --with-network.
if [[ -d "$ROOT/ARMOR-NETWORK/src/armor_network" ]]; then
  mkdir -p "$WORK/release/network"
  tar -C "$ROOT/ARMOR-NETWORK" --exclude=__pycache__ -cf - src pyproject.toml armor.project.json | tar -C "$WORK/release/network" -xf -
fi
if [[ -d "$ROOT/ARMOR-SERVER-AI/src/armor_server_ai" ]]; then
  mkdir -p "$WORK/release/ai"
  tar -C "$ROOT/ARMOR-SERVER-AI/src" --exclude=__pycache__ -cf - armor_server_ai | tar -C "$WORK/release/ai" -xf -
fi
tar -C "$WORK" -czf "$WORK/armor-$STAMP.tar.gz" release

echo "[deploy] sending the release to $USER_NAME@$HOST"
scp "${SCP_OPTS[@]}" -q "$WORK/armor-$STAMP.tar.gz" "$USER_NAME@$HOST:/tmp/armor-$STAMP.tar.gz"
ssh "${SSH_OPTS[@]}" "$USER_NAME@$HOST" "set -e; d=\$(mktemp -d); trap 'rm -rf \"\$d\" /tmp/armor-$STAMP.tar.gz' EXIT; tar -mxzf /tmp/armor-$STAMP.tar.gz -C \$d; sudo bash \$d/release/scripts/install_cm5.sh --public-host $PUBLIC_HOST $APPLY$EXTRA"
