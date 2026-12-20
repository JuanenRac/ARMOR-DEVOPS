#!/usr/bin/env bash
# ARMOR-DEVOPS - the container bench: the real scripts of this repository run as root in a Debian container against a real Mosquitto broker and the real nftables parser,
# with failures played on purpose (a wrong password, a removed identity, a closed port, a full disk).
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
#
# It is what the workflow "DevOps container bench" runs inside a debian:trixie image (the release of the CM5, but not its arm64 processor, its kernel or its network):
#
#   docker run --rm --cap-add NET_ADMIN --tmpfs /full:rw,size=96k -v "$PWD:/repo:ro" debian:trixie \
#     bash -c 'apt-get update && apt-get install -y mosquitto mosquitto-clients nftables procps && bash /repo/scripts/container_bench.sh'
#
# A green run says the scripts behave on a Debian userland with the real tools. It says nothing about the CM5 itself: the firewall rules are loaded in the container's own network
# namespace, not on the machine, and the disk, the services and the network of the real machine are not involved. Nothing here has run on the CM5.
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK="$(mktemp -d)"
PASSED=0; FAILED=0
BROKER_PID=""
trap '[[ -z "$BROKER_PID" ]] || kill "$BROKER_PID" 2>/dev/null; rm -rf -- "$WORK"' EXIT

ok() { PASSED=$((PASSED + 1)); echo "PASS $1"; }
bad() { FAILED=$((FAILED + 1)); echo "FAIL $1${2:+ - $2}"; }
check() { local name="$1"; shift; if "$@"; then ok "$name"; else bad "$name"; fi; }

[[ "$(id -u)" -eq 0 ]] || { echo "the container bench runs as root, inside a container" >&2; exit 2; }
for tool in mosquitto mosquitto_passwd mosquitto_pub mosquitto_sub nft; do
  command -v "$tool" >/dev/null || { echo "$tool is not installed in this container" >&2; exit 2; }
done
getent group armor >/dev/null || groupadd armor

# ---- 1. The host firewall: the real nft parses the rules, the table is loaded and removed in the container's own namespace ----
FW="$HERE/firewall_core.sh"
OUT="$("$FW" check --field 192.168.0.0/24 --clients 192.168.10.0/24 --field-http 2>&1)"
check "firewall: nft accepts the rules (with the field HTTP rule)" grep -q "FIREWALL_CHECK=PASS" <<<"$OUT"
OUT="$("$FW" check --field 192.168.0.0/24 2>&1)"
check "firewall: nft accepts the rules (field only)" grep -q "FIREWALL_CHECK=PASS" <<<"$OUT"
"$FW" check --field 192.168.0.0/33 >/dev/null 2>&1; check "firewall: a network that does not exist is refused" test $? -eq 2
if "$FW" apply --field 192.168.0.0/24 --clients 192.168.10.0/24 --field-http >"$WORK/apply.out" 2>&1; then
  ok "firewall: the table loads in the container"
  check "firewall: the loaded table names the broker port and opens the server port to the field" bash -c "nft list table inet armor_core | grep -q 18883 && nft list table inet armor_core | grep -q 18080"
  "$FW" field-http off >/dev/null 2>&1; check "firewall: field-http off reloads the table without the field rule" bash -c "nft list table inet armor_core | grep -q 18883 && ! nft list table inet armor_core | grep -q 'tcp dport 18080 ip saddr 192.168.0.0/24'"
  "$FW" field-http on >/dev/null 2>&1; check "firewall: field-http on puts the field rule back" bash -c "nft list table inet armor_core | grep -q 'tcp dport 18080 ip saddr 192.168.0.0/24'"
  check "firewall: the options of the last apply are kept for the agent" grep -qx -- "--clients" /etc/armor/firewall.options
  "$FW" revert >/dev/null 2>&1
  check "firewall: revert removes the options file too" test ! -e /etc/armor/firewall.options
  nft list table inet armor_core >/dev/null 2>&1; check "firewall: revert removes the table" test $? -ne 0
else
  bad "firewall: the table loads in the container" "$(tail -c 300 "$WORK/apply.out")"
fi

# ---- 2. A real broker with the identities the real script makes ----
export ARMOR_PREFIX="$WORK/prefix"
MQ="$ARMOR_PREFIX/etc/mosquitto"
mkdir -p "$MQ" "$WORK/bin"
SERVER_PASSWORD="$(head -c 24 /dev/urandom | base64 | tr -d '\n=+/')"
mosquitto_passwd -c -b "$MQ/passwd" armor-server "$SERVER_PASSWORD" >/dev/null 2>&1
cat >"$MQ/acl" <<'ACL'
# Managed by scripts/mqtt_identity.sh; one block per identity.
user armor-server
topic read armor/node/+/telemetry
topic read armor/node/+/health
topic write armor/node/+/command
topic write armor/server/alert
topic readwrite armor/device/#
ACL
chown root:armor "$MQ/passwd" "$MQ/acl"; chmod 0640 "$MQ/passwd" "$MQ/acl"
PORT=28883
cat >"$MQ/mosquitto.conf" <<CONF
listener $PORT 127.0.0.1
allow_anonymous false
password_file $MQ/passwd
acl_file $MQ/acl
persistence false
user root
pid_file $WORK/mosquitto.pid
CONF
# The service manager is the one thing a container has not got: a reload is a SIGHUP to the broker, as systemd would do.
cat >"$WORK/bin/systemctl" <<'STUB'
#!/bin/sh
case "$1" in
  reload) kill -HUP "$(cat "$BENCH_PID_FILE")" 2>/dev/null ;;
  restart) kill -HUP "$(cat "$BENCH_PID_FILE")" 2>/dev/null; true ;;
  *) true ;;
esac
STUB
chmod +x "$WORK/bin/systemctl"
export PATH="$WORK/bin:$PATH" BENCH_PID_FILE="$WORK/mosquitto.pid"
mosquitto -c "$MQ/mosquitto.conf" >"$WORK/mosquitto.log" 2>&1 &
BROKER_PID=$!
for _ in $(seq 1 50); do (exec 3<>"/dev/tcp/127.0.0.1/$PORT") 2>/dev/null && break; sleep 0.2; done
check "broker: the real Mosquitto listens" bash -c "(exec 3<>/dev/tcp/127.0.0.1/$PORT) 2>/dev/null"

ID_OUT="$(bash "$HERE/mqtt_identity.sh" add node n1 2>&1)"
[[ "$ID_OUT" == *"user: field-node-n1"* ]] && ok "identity: add node prints the user and a password" || bad "identity: add node prints the user and a password" "$(sed 's/^password: .*/password: (hidden)/' <<<"$ID_OUT" | head -c 300)"
NODE_PASSWORD="$(sed -n 's/^password: //p' <<<"$ID_OUT")"
sleep 1

listen() { # listen FILE TOPIC SECONDS: the server identity listens on a topic and keeps what arrives
  mosquitto_sub -h 127.0.0.1 -p "$PORT" -u armor-server -P "$SERVER_PASSWORD" -t "$2" -W "$3" >"$1" 2>/dev/null &
  echo $!
}
LISTENER="$(listen "$WORK/own.txt" 'armor/node/+/telemetry' 6)"; sleep 0.6
mosquitto_pub -h 127.0.0.1 -p "$PORT" -u field-node-n1 -P "$NODE_PASSWORD" -t armor/node/n1/telemetry -m '{"own":1}' >/dev/null 2>&1
mosquitto_pub -h 127.0.0.1 -p "$PORT" -u field-node-n1 -P "$NODE_PASSWORD" -t armor/node/other/telemetry -m '{"other":1}' >/dev/null 2>&1
wait "$LISTENER" 2>/dev/null
check "acl: the node reaches its own topic" grep -q '"own":1' "$WORK/own.txt"
check "acl: the node does not reach the topic of another node" bash -c "! grep -q '\"other\":1' '$WORK/own.txt'"

mosquitto_pub -h 127.0.0.1 -p "$PORT" -u field-node-n1 -P "wrong-password" -t armor/node/n1/telemetry -m x >/dev/null 2>&1
check "failure: a wrong password is refused by the broker" test $? -ne 0

bash "$HERE/mqtt_identity.sh" add node n1 >/dev/null 2>&1; check "failure: the same identity twice is refused" test $? -eq 1
bash "$HERE/mqtt_identity.sh" add node 'Bad Name' >/dev/null 2>&1; check "failure: a name outside the rules is refused" test $? -eq 2

# An identity removed from the ACL loses its access at the next reload: the node is no longer heard.
bash "$HERE/mqtt_identity.sh" remove field-node-n1 >/dev/null 2>&1
sleep 1
LISTENER="$(listen "$WORK/removed.txt" 'armor/node/+/telemetry' 4)"; sleep 0.6
mosquitto_pub -h 127.0.0.1 -p "$PORT" -u field-node-n1 -P "$NODE_PASSWORD" -t armor/node/n1/telemetry -m '{"removed":1}' >/dev/null 2>&1
wait "$LISTENER" 2>/dev/null
check "failure: a removed identity is no longer heard" bash -c "! grep -q 'removed' '$WORK/removed.txt'"

# A closed port: the broker stops, the client is refused at once and the script that makes identities does not report a success it could not have checked.
kill "$BROKER_PID" 2>/dev/null; wait "$BROKER_PID" 2>/dev/null; BROKER_PID=""
mosquitto_pub -h 127.0.0.1 -p "$PORT" -u armor-server -P "$SERVER_PASSWORD" -t armor/server/alert -m x >/dev/null 2>&1
check "failure: a closed broker port is refused" test $? -ne 0

# ---- 3. A full disk: the identity script must leave the files it could not finish as they were ----
FULL="${BENCH_FULL_DIR:-/full}"
if mountpoint -q "$FULL" 2>/dev/null || [[ -n "${BENCH_FULL_DIR:-}" ]]; then
  FMQ="$FULL/etc/mosquitto"
  mkdir -p "$FMQ"
  cp "$MQ/acl" "$FMQ/acl"; cp "$MQ/passwd" "$FMQ/passwd"
  # a file system hands out whole blocks, so the ACL is padded to a whole number of them: the next byte written to it has no block left to go to
  PAD=$(( (4096 - $(stat -c %s "$FMQ/acl") % 4096) % 4096 ))
  [[ "$PAD" -eq 0 ]] || { head -c "$PAD" /dev/zero | tr ' ' '#' >>"$FMQ/acl"; }
  while dd if=/dev/zero of="$FULL/filler" bs=512 count=1 oflag=append conv=notrunc status=none 2>/dev/null; do :; done
  BEFORE_ACL="$(sha256sum "$FMQ/acl" | cut -d' ' -f1)"
  ARMOR_PREFIX="$FULL" bash "$HERE/mqtt_identity.sh" add node n2 >"$WORK/full.out" 2>&1
  CODE=$?
  [[ "$CODE" -ne 0 ]] && ok "full disk: the script fails instead of reporting a success" || bad "full disk: the script fails instead of reporting a success" "status $CODE: $(sed 's/^password: .*/password: (hidden)/' "$WORK/full.out" | head -c 300); free: $(df -k "$FULL" | tail -1)"
  check "full disk: the ACL it could not extend is as it was" test "$(sha256sum "$FMQ/acl" | cut -d' ' -f1)" = "$BEFORE_ACL"
  check "full disk: no password was printed for an identity that was not made" bash -c "! grep -q '^password:' '$WORK/full.out'"
  rm -f "$FULL/filler"
else
  echo "SKIP full disk: no small disk mounted at $FULL (run the container with --tmpfs $FULL:rw,size=96k)"
fi

echo "$PASSED checks, $FAILED failures"
if [[ $FAILED -eq 0 ]]; then echo "DEVOPS_CONTAINER_BENCH=PASS"; exit 0; fi
echo "DEVOPS_CONTAINER_BENCH=FAIL"; exit 1
