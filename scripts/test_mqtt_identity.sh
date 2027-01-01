#!/usr/bin/env bash
# ARMOR-DEVOPS - test of mqtt_identity.sh in a temporary directory with stand-ins for the broker's tools: the identity of an electrical node, the two lines that make its
# switch reachable (and only `electrical-switching ... on` writes them), and that removing the node takes the server's line with it.
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf -- "$WORK"' EXIT

# Stand-ins for what the script needs from the machine: being root, the broker's password tool, the service manager and the file owner.
mkdir -p "$WORK/bin" "$WORK/prefix/etc/mosquitto"
printf '#!/bin/sh\nif [ "$1" = "-u" ]; then echo 0; else /usr/bin/id "$@"; fi\n' >"$WORK/bin/id"
printf '#!/bin/sh\nexit 0\n' >"$WORK/bin/mosquitto_passwd"
printf '#!/bin/sh\nexit 0\n' >"$WORK/bin/systemctl"
printf '#!/bin/sh\nexit 0\n' >"$WORK/bin/chown"
chmod +x "$WORK/bin/"*
export PATH="$WORK/bin:$PATH" ARMOR_PREFIX="$WORK/prefix"
ACL="$WORK/prefix/etc/mosquitto/acl"
: >"$WORK/prefix/etc/mosquitto/passwd"
# The ACL as install_cm5.sh writes it for the server.
cat >"$ACL" <<'ACL'
# Managed by scripts/mqtt_identity.sh; one block per identity.
user armor-server
topic read armor/node/+/telemetry
topic read armor/electrical/#
topic read armor/alarm/#
topic write armor/node/+/command
topic write armor/server/alert
topic readwrite armor/device/#
ACL
run() { bash "$HERE/mqtt_identity.sh" "$@"; }
block() { awk -v u="user $1" 'BEGIN{inb=0} $0==u{inb=1; print; next} inb && /^$/{inb=0} inb{print}' "$ACL"; }
fail() { echo "FAIL: $*" >&2; exit 1; }

# A new electrical node writes its state and its answers, and reads nothing.
run add electrical-node electrical-1 >/dev/null
NODE="$(block electrical-node-electrical-1)"
grep -qx 'topic write armor/electrical/electrical-1/state' <<<"$NODE" || fail "the node cannot write its state"
grep -qx 'topic write armor/electrical/electrical-1/result' <<<"$NODE" || fail "the node cannot write its results"
if grep -v 'armor/control/' <<<"$NODE" | grep -q 'topic read\|readwrite\|/#$'; then fail "the node has more than it needs: $NODE"; fi
# Nothing lets the server send a command yet: the broker would refuse it.
if grep -q 'armor/electrical/electrical-1/command' "$ACL"; then fail "a command is reachable before it was turned on"; fi
if grep -q 'topic write armor/electrical/' <<<"$(block armor-server)"; then fail "the server can write to an electrical node by default"; fi

# Turned on for that node: the node reads its command topic and the server writes it, nothing else changes.
run electrical-switching electrical-1 on >/dev/null
grep -qx 'topic read armor/electrical/electrical-1/command' <<<"$(block electrical-node-electrical-1)" || fail "the node cannot read its commands after on"
grep -qx 'topic write armor/electrical/electrical-1/command' <<<"$(block armor-server)" || fail "the server cannot write the command after on"
[[ -f "$WORK/prefix/etc/mosquitto/acl.before-switching" ]] || fail "the previous ACL was not kept"
# Idempotent, and it only ever reaches the node it was asked for.
BEFORE="$(cat "$ACL")"
run electrical-switching electrical-1 on >/dev/null
[[ "$(cat "$ACL")" == "$BEFORE" ]] || fail "a second on changed the ACL"
run add electrical-node electrical-2 >/dev/null
if grep -q 'armor/electrical/electrical-2/command' "$ACL"; then fail "another node became reachable"; fi
# Every kind of node that has a health report may write its own, and only its own; the network node has none.
for ROLE_AND_NAME in "node:field-node-n1" "hmi-node:hmi-node-h1" "solar-node:solar-node-s1" "electrical-node:electrical-node-e9" "alarm-node:alarm-node-a1"; do
  ROLE="${ROLE_AND_NAME%%:*}"; USER_NAME="${ROLE_AND_NAME#*:}"; NODE_ID="${USER_NAME#*-node-}"; NODE_ID="${NODE_ID#field-node-}"
  run add "$ROLE" "$NODE_ID" >/dev/null
  grep -qx "topic write armor/health/$NODE_ID" <<<"$(block "$USER_NAME")" || fail "the $ROLE $NODE_ID cannot write its health report"
done
# An identity made before the report existed gets the one line, once, and the previous ACL is kept.
sed -i '/^topic write armor\/health\/a1$/d' "$ACL"
grep -qx 'topic write armor/health/a1' <<<"$(block alarm-node-a1)" && fail "the test could not take the line away"
run health-report alarm-node a1 >/dev/null
grep -qx 'topic write armor/health/a1' <<<"$(block alarm-node-a1)" || fail "health-report did not add the line"
[[ -f "$WORK/prefix/etc/mosquitto/acl.before-health" ]] || fail "the previous ACL was not kept"
BEFORE="$(cat "$ACL")"
run health-report alarm-node a1 >/dev/null
[[ "$(cat "$ACL")" == "$BEFORE" ]] || fail "a second health-report changed the ACL"
if run health-report alarm-node nobody >/dev/null 2>&1; then fail "an unknown node was accepted"; fi
if run health-report network-node a1 >/dev/null 2>&1; then fail "a node without a report was accepted"; fi
# A network node writes its state and reads nothing, and nothing reaches it from the broker.
run add network-node network-1 >/dev/null
NET="$(block network-node-network-1)"
grep -qx 'topic write armor/network/network-1/state' <<<"$NET" || fail "the network node cannot write its state"
if grep -q 'topic read\|readwrite\|/#$' <<<"$NET"; then fail "the network node has more than it needs: $NET"; fi
run remove network-node-network-1 >/dev/null
if grep -q 'network-1' "$ACL"; then fail "removing the network node left something of it"; fi
# A node that does not exist, and a bad word, change nothing.
if run electrical-switching nothing on >/dev/null 2>&1; then fail "an unknown node was accepted"; fi
if run electrical-switching electrical-1 maybe >/dev/null 2>&1; then fail "a bad state was accepted"; fi
if run electrical-switching 'Bad Node' on >/dev/null 2>&1; then fail "a bad node id was accepted"; fi

# Off takes both lines away and nothing else.
run electrical-switching electrical-1 off >/dev/null
if grep -q 'armor/electrical/electrical-1/command' "$ACL"; then fail "off left a line behind"; fi
grep -qx 'topic write armor/electrical/electrical-1/state' <<<"$(block electrical-node-electrical-1)" || fail "off took the node's own topics"
grep -qx 'topic readwrite armor/device/#' <<<"$(block armor-server)" || fail "off took the server's other rules"

# Removing a node that was turned on takes the server's line with it (an electrical node can be removed at all).
run electrical-switching electrical-2 on >/dev/null
run remove electrical-node-electrical-2 >/dev/null
if grep -q 'electrical-2' "$ACL"; then fail "removing the node left something of it: $(grep electrical-2 "$ACL")"; fi
grep -qx 'user electrical-node-electrical-1' "$ACL" || fail "removing one node removed another"
# The relays of an electrical node (devices of the device layer) are reachable only after an explicit `electrical-relays ... on`, for that node only.
run add electrical-node electrical-3 >/dev/null
run add electrical-node electrical-4 >/dev/null
if grep -q 'armor/device/electrical-3' "$ACL"; then fail "the relays of a new node are reachable before they were turned on"; fi
run electrical-relays electrical-3 on >/dev/null
grep -qx 'topic readwrite armor/device/electrical-3/#' <<<"$(block electrical-node-electrical-3)" || fail "the node cannot use its device topics after on"
if grep -q 'armor/device/electrical-4' "$ACL"; then fail "another node's relays became reachable"; fi
grep -qx 'topic write armor/electrical/electrical-3/state' <<<"$(block electrical-node-electrical-3)" || fail "turning the relays on took the node's own topics"
run electrical-relays electrical-3 on >/dev/null
[[ "$(grep -c 'armor/device/electrical-3/#' "$ACL")" == "1" ]] || fail "turning the relays on twice wrote the line twice"
if run electrical-relays nothing on >/dev/null 2>&1; then fail "relays of an unknown node were accepted"; fi
if run electrical-relays electrical-3 maybe >/dev/null 2>&1; then fail "a bad state was accepted for the relays"; fi
if run electrical-relays 'Bad Node' on >/dev/null 2>&1; then fail "a bad node id was accepted for the relays"; fi
run electrical-relays electrical-3 off >/dev/null
if grep -q 'armor/device/electrical-3' "$ACL"; then fail "off left the relays reachable"; fi
grep -qx 'topic write armor/electrical/electrical-3/state' <<<"$(block electrical-node-electrical-3)" || fail "turning the relays off took the node's own topics"
grep -qx 'topic readwrite armor/device/#' <<<"$(block armor-server)" || fail "the relays' off took the server's rules"
run electrical-relays electrical-3 off >/dev/null   # off again is harmless
# The same line in the block of a device with the same name must survive the node's off (the removal is scoped to the node's own block).
run add device garage >/dev/null
run add electrical-node garage >/dev/null
run electrical-relays garage on >/dev/null
run electrical-relays garage off >/dev/null
grep -qx 'topic readwrite armor/device/garage/#' <<<"$(block device-garage)" || fail "off for the node took the line of the device with the same name"

# An alarm node writes its state and its answers, reads nothing, and its commands are reachable only after an explicit `alarm-commands ... on`, for that node only.
run add alarm-node alarm-1 >/dev/null
run add alarm-node alarm-2 >/dev/null
AL="$(block alarm-node-alarm-1)"
grep -qx 'topic write armor/alarm/alarm-1/state' <<<"$AL" || fail "the alarm node cannot write its state"
grep -qx 'topic write armor/alarm/alarm-1/result' <<<"$AL" || fail "the alarm node cannot write its results"
grep -qx 'topic read armor/alarm/alarm-1/zigbee' <<<"$AL" || fail "the alarm node cannot read the Zigbee zones the server tells it"
grep -qx 'topic read armor/alarm/alarm-1/policy' <<<"$AL" || fail "the alarm node cannot read the security policy the server tells it"
if grep -v '^user ' <<<"$AL" | grep -v 'topic read armor/alarm/alarm-1/zigbee' | grep -v 'topic read armor/alarm/alarm-1/policy' | grep -v 'armor/control/' | grep -q 'topic read\|readwrite\|/#$'; then fail "the alarm node has more than it needs: $AL"; fi
if grep -q 'armor/alarm/alarm-1/command' "$ACL"; then fail "an alarm command is reachable before it was turned on"; fi
# Only the server may write the policy: its rule is in the example and in what the installer writes, in a new install and in an old one.
grep -qx 'topic write armor/alarm/+/policy' "$HERE/../mosquitto/acl.example" || fail "acl.example does not let the server write the panel policy"
grep -qx 'topic write armor/alarm/+/policy' "$HERE/armor_server.acl" || fail "armor_server.acl, the source of what the installer writes for the server, has no policy rule"
grep -q 'armor_server.acl' "$HERE/install_cm5.sh" || fail "install_cm5.sh does not take the server's rules from armor_server.acl"
if grep -q 'topic write armor/alarm/' <<<"$AL"; then grep 'topic write armor/alarm/' <<<"$AL" | grep -qv '/state$\|/result$' && fail "an alarm node can write something besides its state and results"; fi
# An alarm node made before the server's options existed gets the one line it lacks, once, and only for that node.
sed -i '/^topic read armor\/alarm\/alarm-2\/policy$/d' "$ACL"
if grep -qx 'topic read armor/alarm/alarm-2/policy' <<<"$(block alarm-node-alarm-2)"; then fail "the test could not make an alarm node without the policy line"; fi
run alarm-policy alarm-2 >/dev/null
grep -qx 'topic read armor/alarm/alarm-2/policy' <<<"$(block alarm-node-alarm-2)" || fail "alarm-policy did not give the old alarm node its policy line"
test -f "$ACL.before-alarm-policy" || fail "alarm-policy did not keep the previous ACL"
BEFORE="$(cat "$ACL")"
run alarm-policy alarm-2 >/dev/null
[[ "$BEFORE" == "$(cat "$ACL")" ]] || fail "alarm-policy is not idempotent"
if run alarm-policy no-such-node >/dev/null 2>&1; then fail "alarm-policy invented a node"; fi
if run alarm-policy 'Bad Node' >/dev/null 2>&1; then fail "alarm-policy accepted a bad node id"; fi
[[ "$(grep -c 'topic read armor/alarm/alarm-1/policy' "$ACL")" == 1 ]] || fail "another alarm node got a second policy line"
run alarm-commands alarm-1 on >/dev/null
grep -qx 'topic read armor/alarm/alarm-1/command' <<<"$(block alarm-node-alarm-1)" || fail "the alarm node cannot read its commands after on"
grep -qx 'topic write armor/alarm/alarm-1/command' <<<"$(block armor-server)" || fail "the server cannot write the alarm command after on"
if grep -q 'armor/alarm/alarm-2/command' "$ACL"; then fail "another alarm node became reachable"; fi
BEFORE="$(cat "$ACL")"
run alarm-commands alarm-1 on >/dev/null
[[ "$(cat "$ACL")" == "$BEFORE" ]] || fail "a second alarm on changed the ACL"
if run alarm-commands nothing on >/dev/null 2>&1; then fail "an unknown alarm node was accepted"; fi
if run alarm-commands alarm-1 maybe >/dev/null 2>&1; then fail "a bad state was accepted for the alarm"; fi
if run alarm-commands 'Bad Node' on >/dev/null 2>&1; then fail "a bad alarm node id was accepted"; fi
run alarm-commands alarm-1 off >/dev/null
if grep -q 'armor/alarm/alarm-1/command' "$ACL"; then fail "off left an alarm command reachable"; fi
grep -qx 'topic write armor/alarm/alarm-1/state' <<<"$(block alarm-node-alarm-1)" || fail "off took the alarm node's own topics"
# The state of Zigbee2MQTT is readable by an alarm node only after an explicit `alarm-z2m-state ... on`: one read line, that node only, no wildcard, idempotent, and `off` takes it away.
if grep -q 'zigbee2mqtt' "$ACL"; then fail "a new alarm node can read the state of Zigbee2MQTT before it was turned on"; fi
run alarm-z2m-state alarm-1 on >/dev/null
grep -qx 'topic read zigbee2mqtt/bridge/state' <<<"$(block alarm-node-alarm-1)" || fail "the alarm node cannot read the state of Zigbee2MQTT after on"
if grep -q 'zigbee2mqtt' <<<"$(block alarm-node-alarm-2)$(block armor-server)"; then fail "another identity got the state of Zigbee2MQTT"; fi
test -f "$ACL.before-alarm-z2m-state" || fail "alarm-z2m-state did not keep the previous ACL"
BEFORE="$(cat "$ACL")"
run alarm-z2m-state alarm-1 on >/dev/null
[[ "$(cat "$ACL")" == "$BEFORE" ]] || fail "a second alarm-z2m-state on changed the ACL"
run alarm-z2m-state alarm-1 on house/z2m/bridge/state >/dev/null
grep -qx 'topic read house/z2m/bridge/state' <<<"$(block alarm-node-alarm-1)" || fail "a chosen topic was not written"
run alarm-z2m-state alarm-1 off house/z2m/bridge/state >/dev/null
if grep -q 'house/z2m' "$ACL"; then fail "off left the chosen topic readable"; fi
for BAD in '#' 'zigbee2mqtt/#' 'a/+/b' '/a' 'a//b' 'a b' ''; do
  if run alarm-z2m-state alarm-1 on "$BAD" >/dev/null 2>&1 && [[ -n "$BAD" ]]; then fail "a bad topic was accepted: $BAD"; fi
done
if run alarm-z2m-state nothing on >/dev/null 2>&1; then fail "an unknown alarm node was accepted for the state of Zigbee2MQTT"; fi
if run alarm-z2m-state alarm-1 maybe >/dev/null 2>&1; then fail "a bad state was accepted for the state of Zigbee2MQTT"; fi
if run alarm-z2m-state 'Bad Node' on >/dev/null 2>&1; then fail "a bad node id was accepted for the state of Zigbee2MQTT"; fi
run alarm-z2m-state alarm-1 off >/dev/null
if grep -q 'zigbee2mqtt' "$ACL"; then fail "off left the state of Zigbee2MQTT readable"; fi
grep -qx 'topic write armor/alarm/alarm-1/state' <<<"$(block alarm-node-alarm-1)" || fail "off took the alarm node's own topics"
# The relays of an alarm node (the siren and the others) are devices of the device layer, reachable only after an explicit `alarm-relays ... on`, for that node only.
if grep -q 'armor/device/alarm-1' "$ACL"; then fail "the relays of a new alarm node are reachable before they were turned on"; fi
run alarm-relays alarm-1 on >/dev/null
grep -qx 'topic readwrite armor/device/alarm-1/#' <<<"$(block alarm-node-alarm-1)" || fail "the alarm node cannot use its device topics after on"
if grep -q 'armor/device/alarm-2' "$ACL"; then fail "another alarm node's relays became reachable"; fi
grep -qx 'topic write armor/alarm/alarm-1/state' <<<"$(block alarm-node-alarm-1)" || fail "turning the alarm relays on took the node's own topics"
run alarm-relays alarm-1 on >/dev/null
[[ "$(grep -c 'armor/device/alarm-1/#' "$ACL")" == "1" ]] || fail "turning the alarm relays on twice wrote the line twice"
if run alarm-relays nothing on >/dev/null 2>&1; then fail "alarm relays of an unknown node were accepted"; fi
if run alarm-relays alarm-1 maybe >/dev/null 2>&1; then fail "a bad state was accepted for the alarm relays"; fi
run alarm-relays alarm-1 off >/dev/null
if grep -q 'armor/device/alarm-1' "$ACL"; then fail "off left the alarm relays reachable"; fi
grep -qx 'topic readwrite armor/device/#' <<<"$(block armor-server)" || fail "the alarm off took the server's rules"
run alarm-commands alarm-2 on >/dev/null
run remove alarm-node-alarm-2 >/dev/null
if grep -q 'alarm-2' "$ACL"; then fail "removing the alarm node left something of it"; fi
grep -qx 'user alarm-node-alarm-1' "$ACL" || fail "removing one alarm node removed another"

# The touch panel may say that it is alive and where its page is, and nothing else; Home Assistant's discovery is a line of the server's block that is there only on request.
run add hmi-node panel-1 >/dev/null
grep -qx 'topic write armor/node/panel-1/health' <<<"$(block hmi-node-panel-1)" || fail "the panel cannot say it is alive"
grep -qx 'topic write armor/node/panel-1/info' <<<"$(block hmi-node-panel-1)" || fail "the panel cannot say where its page is"
if grep -q 'armor/node/panel-1/telemetry\|armor/device/panel-1' "$ACL"; then fail "the panel can send radar tracks or use devices"; fi
if grep -qx 'topic write homeassistant/#' "$ACL"; then fail "Home Assistant discovery was reachable before it was asked for"; fi
run ha-discovery on >/dev/null
grep -qx 'topic write homeassistant/#' <<<"$(block armor-server)" || fail "ha-discovery on did not give the server the line"
run ha-discovery on >/dev/null
[[ "$(grep -c 'topic write homeassistant/#' "$ACL")" == "1" ]] || fail "turning discovery on twice wrote the line twice"
run ha-discovery off >/dev/null
if grep -q 'homeassistant' "$ACL"; then fail "ha-discovery off left the line"; fi
run ha-discovery on casa >/dev/null
grep -qx 'topic write casa/#' <<<"$(block armor-server)" || fail "a prefix of its own was not honoured"
if run ha-discovery on 'bad prefix' >/dev/null 2>&1; then fail "a prefix with a space was accepted"; fi
# Remote control of the nodes (restart, pause, standby ...): the five kinds of node read their own order topic and the broadcast one and write their own answer, and nothing more; only the
# server's identity may publish an order. No node can publish on any order topic, so none can command another.
sed -i 's|^topic readwrite armor/device/#$|topic write armor/control/+/command\ntopic read armor/control/+/result\ntopic read armor/control/+/maintenance\n&|' "$ACL"
grep -qx 'topic write armor/control/+/command' <<<"$(block armor-server)" || fail "the test could not give the server the order line"
for ROLE_AND_NAME in "node:field-node-c1" "hmi-node:hmi-node-c2" "solar-node:solar-node-c3" "electrical-node:electrical-node-c4" "alarm-node:alarm-node-c5"; do
  ROLE="${ROLE_AND_NAME%%:*}"; USER_NAME="${ROLE_AND_NAME#*:}"; NODE_ID="${USER_NAME#*-node-}"; NODE_ID="${NODE_ID#field-node-}"
  run add "$ROLE" "$NODE_ID" >/dev/null
  CB="$(block "$USER_NAME")"
  grep -qx "topic read armor/control/$NODE_ID/command" <<<"$CB" || fail "the $ROLE $NODE_ID cannot read its own control orders"
  grep -qx 'topic read armor/control/all/command' <<<"$CB" || fail "the $ROLE $NODE_ID cannot read the broadcast orders"
  grep -qx "topic write armor/control/$NODE_ID/result" <<<"$CB" || fail "the $ROLE $NODE_ID cannot write its own answer"
  grep -qx "topic write armor/control/$NODE_ID/maintenance" <<<"$CB" || fail "the $ROLE $NODE_ID cannot write its own maintenance signal"
  if grep -E 'armor/control/[^ ]*/maintenance' <<<"$CB" | grep -vx "topic write armor/control/$NODE_ID/maintenance" | grep -q .; then fail "the $ROLE $NODE_ID reaches a maintenance topic that is not its own: $CB"; fi
  if grep -E '^topic (write|readwrite) armor/control/.*/command|armor/control/(\+|#)|^topic readwrite armor/control' <<<"$CB" >/dev/null; then fail "the $ROLE $NODE_ID can publish an order: $CB"; fi
  if [[ "$(grep -c 'armor/control/' <<<"$CB")" != "4" ]]; then fail "the $ROLE $NODE_ID has other control rules than its four: $CB"; fi
done
# Only the server's block carries a write on an order topic, and no other identity reaches another node's answer or order.
[[ "$(grep -c '^topic write armor/control/.*/command' "$ACL")" == "1" ]] || fail "more than the server can publish orders"
grep -qx 'topic write armor/control/+/command' <<<"$(block armor-server)" || fail "the server lost the order line"
grep -qx 'topic read armor/control/+/maintenance' <<<"$(block armor-server)" || fail "the server cannot read the maintenance signals"
[[ "$(grep -c '^topic write armor/control/.*/maintenance' "$ACL")" == "$(grep -c '^topic write armor/control/[^+]*/result' "$ACL")" ]] || fail "every node that may answer may write its maintenance signal, and nothing else may"
if grep -E '^topic (write|readwrite) armor/control/(\+|#)/maintenance' "$ACL" >/dev/null; then fail "a wildcard may write maintenance signals"; fi
if grep -q 'armor/control/c3/\|armor/control/c1/' <<<"$(block electrical-node-c4)"; then fail "a node reaches another node's control topics"; fi
# A node with no control rules (installed before) gets exactly the four lines, once, and the previous ACL is kept; a node-control on a node that has them changes nothing.
awk -v u="user alarm-node-c5" 'BEGIN{inb=0} $0==u{inb=1; print; next} inb && /^$/{inb=0} inb && /armor\/control\//{next} {print}' "$ACL" >"$ACL.tmp" && cat "$ACL.tmp" >"$ACL"; rm -f "$ACL.tmp"
if grep -q 'armor/control/c5' "$ACL"; then fail "the test could not take the control lines away"; fi
run node-control alarm-node c5 >/dev/null
CB="$(block alarm-node-c5)"
grep -qx 'topic read armor/control/c5/command' <<<"$CB" || fail "node-control did not add the order line"
grep -qx 'topic read armor/control/all/command' <<<"$CB" || fail "node-control did not add the broadcast line"
grep -qx 'topic write armor/control/c5/result' <<<"$CB" || fail "node-control did not add the answer line"
grep -qx 'topic write armor/control/c5/maintenance' <<<"$CB" || fail "node-control did not add the maintenance line"
[[ -f "$WORK/prefix/etc/mosquitto/acl.before-control" ]] || fail "the previous ACL was not kept"
BEFORE="$(cat "$ACL")"
run node-control alarm-node c5 >/dev/null
[[ "$(cat "$ACL")" == "$BEFORE" ]] || fail "a second node-control changed the ACL"
if run node-control alarm-node nobody >/dev/null 2>&1; then fail "an unknown node was accepted for control"; fi
if run node-control network-node c5 >/dev/null 2>&1; then fail "a kind of node without control was accepted"; fi
if run node-control alarm-node 'Bad Node' >/dev/null 2>&1; then fail "a bad node id was accepted for control"; fi
# The network watcher and the plain devices get no control rules at all, and removing a node takes its control lines with it.
run add network-node cn1 >/dev/null
if grep -q 'armor/control/cn1' "$ACL"; then fail "the network node got control rules"; fi
run remove alarm-node-c5 >/dev/null
if grep -q 'armor/control/c5' "$ACL"; then fail "removing the node left control rules behind"; fi
grep -qx 'topic write armor/control/+/command' <<<"$(block armor-server)" || fail "removing a node took the server's order line"

# A radar node writes the events of its own perimeter engine and reads only whether the perimeter is armed; the server reads every radar node's events and writes none.
run add node rd1 >/dev/null
RB="$(block field-node-rd1)"
grep -qx 'topic write armor/radar/rd1/events' <<<"$RB" || fail "a radar node cannot write its events"
grep -qx 'topic read armor/radar/rd1/control/armed' <<<"$RB" || fail "a radar node cannot read whether the perimeter is armed"
if grep -E '^topic (write|readwrite) armor/radar/(\+|#)' "$ACL" >/dev/null; then fail "a wildcard may write radar events"; fi
if grep -q 'armor/radar/rd1' <<<"$(block electrical-node-c4)"; then fail "another kind of node reaches the radar topics"; fi
# A radar node made before the events existed gets the two lines of its own and the server gets its one, once; the previous ACL is kept.
run add node rd2 >/dev/null
awk -v u="user field-node-rd2" 'BEGIN{inb=0} $0==u{inb=1; print; next} inb && /^$/{inb=0} inb && /armor\/radar\//{next} {print}' "$ACL" >"$ACL.tmp" && cat "$ACL.tmp" >"$ACL"; rm -f "$ACL.tmp"
sed -i '/^topic read armor\/radar\/+\/events$/d' "$ACL"
if grep -q 'armor/radar/rd2' "$ACL"; then fail "the test could not take the radar lines away"; fi
run radar-events rd2 >/dev/null
grep -qx 'topic write armor/radar/rd2/events' <<<"$(block field-node-rd2)" || fail "radar-events did not add the events line"
grep -qx 'topic read armor/radar/rd2/control/armed' <<<"$(block field-node-rd2)" || fail "radar-events did not add the armed line"
grep -qx 'topic read armor/radar/+/events' <<<"$(block armor-server)" || fail "radar-events did not let the server read the events"
[[ -f "$WORK/prefix/etc/mosquitto/acl.before-radar-events" ]] || fail "the previous ACL was not kept"
BEFORE="$(cat "$ACL")"
run radar-events rd2 >/dev/null
[[ "$(cat "$ACL")" == "$BEFORE" ]] || fail "a second radar-events changed the ACL"
[[ "$(grep -c '^topic read armor/radar/+/events$' "$ACL")" == "1" ]] || fail "the server's line is there more than once"
if run radar-events nobody >/dev/null 2>&1; then fail "an unknown node was accepted for radar events"; fi
if run radar-events 'Bad Node' >/dev/null 2>&1; then fail "a bad node id was accepted for radar events"; fi
run remove field-node-rd2 >/dev/null
if grep -q 'armor/radar/rd2' "$ACL"; then fail "removing the node left radar rules behind"; fi

# A node adopted again gets a new password in one step: the same identity, the ACL not touched, a different password each time, and an identity that was never made is refused.
run add node rot1 >/dev/null
BEFORE="$(cat "$ACL")"
FIRST="$(run rotate node rot1)"; SECOND="$(run rotate node rot1)"
grep -qx 'user: field-node-rot1' <<<"$FIRST" || fail "rotate did not name the identity"
[[ "$(grep '^password: ' <<<"$FIRST")" != "$(grep '^password: ' <<<"$SECOND")" ]] || fail "rotate gave the same password twice"
[[ "$(grep -c '^password: [A-Za-z0-9]\{32\}$' <<<"$FIRST")" == "1" ]] || fail "rotate did not print a password of 32 characters"
[[ "$(cat "$ACL")" == "$BEFORE" ]] || fail "rotate changed the ACL"
if run rotate node nobody >/dev/null 2>&1; then fail "rotate made an identity that did not exist"; fi
if run rotate node 'Bad Node' >/dev/null 2>&1; then fail "rotate took a bad name"; fi
if run rotate consumer rot1 >/dev/null 2>&1; then fail "rotate took a role it does not know"; fi
run remove field-node-rot1 >/dev/null

# Writing to a battery: reachable only after `battery-write NODE on`, which gives the node a read and the server a write on that node's maintenance command topic, and nothing else.
run add solar-node bat-1 >/dev/null
run add solar-node bat-2 >/dev/null
if grep -q 'maintenance/command' "$ACL"; then fail "a battery order is reachable before it was turned on"; fi
run battery-write bat-1 on >/dev/null
grep -qx 'topic read armor/solar/bat-1/maintenance/command' <<<"$(block solar-node-bat-1)" || fail "the solar node cannot read the battery orders after on"
grep -qx 'topic write armor/solar/bat-1/maintenance/command' <<<"$(block armor-server)" || fail "the server cannot send the battery order after on"
if grep -q 'bat-2/maintenance/command' "$ACL"; then fail "battery-write reached another node"; fi
[[ -f "$WORK/prefix/etc/mosquitto/acl.before-battery-write" ]] || fail "the previous ACL was not kept"
run battery-write bat-1 on >/dev/null
[[ "$(grep -c 'bat-1/maintenance/command' "$ACL")" == "2" ]] || fail "battery-write on twice wrote a line twice"
if run battery-write nobody on >/dev/null 2>&1; then fail "battery-write took a node that does not exist"; fi
if run battery-write bat-1 maybe >/dev/null 2>&1; then fail "battery-write took a state that is not on or off"; fi
run battery-write bat-1 off >/dev/null
if grep -q 'bat-1/maintenance/command' "$ACL"; then fail "battery-write off left a line"; fi
run battery-write bat-1 on >/dev/null
run remove solar-node-bat-1 >/dev/null
if grep -q 'bat-1' "$ACL"; then fail "removing the solar node left its battery line in the server's block"; fi
run remove solar-node-bat-2 >/dev/null

# The service mode of a battery group: reachable only after `battery-service NODE on`, a read for the node and a write for the server on that node's service command topic; the node's answers are part of its role.
run add solar-node svc-1 >/dev/null
run add solar-node svc-2 >/dev/null
if grep -q 'service/command' "$ACL"; then fail "an order of the service mode is reachable before it was turned on"; fi
grep -qx 'topic write armor/solar/svc-1/service/result' <<<"$(block solar-node-svc-1)" || fail "the solar node cannot answer the service mode"
grep -qx 'topic write armor/solar/svc-1/service/session' <<<"$(block solar-node-svc-1)" || fail "the solar node cannot tell its service state"
run battery-service svc-1 on >/dev/null
grep -qx 'topic read armor/solar/svc-1/service/command' <<<"$(block solar-node-svc-1)" || fail "the solar node cannot read the orders of the service mode after on"
grep -qx 'topic write armor/solar/svc-1/service/command' <<<"$(block armor-server)" || fail "the server cannot send the orders of the service mode after on"
if grep -q 'svc-2/service/command' "$ACL"; then fail "battery-service reached another node"; fi
[[ -f "$WORK/prefix/etc/mosquitto/acl.before-battery-service" ]] || fail "the previous ACL was not kept"
run battery-service svc-1 on >/dev/null
[[ "$(grep -c 'svc-1/service/command' "$ACL")" == "2" ]] || fail "battery-service on twice wrote a line twice"
if run battery-service nobody on >/dev/null 2>&1; then fail "battery-service took a node that does not exist"; fi
if run battery-service svc-1 maybe >/dev/null 2>&1; then fail "battery-service took a state that is not on or off"; fi
run battery-service svc-1 off >/dev/null
if grep -q 'svc-1/service/command' "$ACL"; then fail "battery-service off left a line"; fi
grep -qx 'topic write armor/solar/svc-1/service/result' <<<"$(block solar-node-svc-1)" || fail "battery-service off took the answers of the node away"
run battery-service svc-1 on >/dev/null
run remove solar-node-svc-1 >/dev/null
if grep -q 'svc-1' "$ACL"; then fail "removing the solar node left its service line in the server's block"; fi
run remove solar-node-svc-2 >/dev/null

# The signed copy of the state of a panel: one line of the server's block, there only on request.
if grep -qx 'topic write armor/alarm/+/state' "$ACL"; then fail "the signed copy of the panel state was reachable before it was asked for"; fi
run alarm-state-relay on >/dev/null
grep -qx 'topic write armor/alarm/+/state' <<<"$(block armor-server)" || fail "alarm-state-relay on did not give the server the line"
run alarm-state-relay on >/dev/null
[[ "$(grep -c 'topic write armor/alarm/+/state' "$ACL")" == "1" ]] || fail "alarm-state-relay on twice wrote the line twice"
run alarm-state-relay off >/dev/null
if grep -q 'topic write armor/alarm/+/state' "$ACL"; then fail "alarm-state-relay off left the line"; fi
if run alarm-state-relay maybe >/dev/null 2>&1; then fail "alarm-state-relay took a state that is not on or off"; fi

# The solar lines never cover the order topic of the batteries: a new solar or field node writes its readings and its answers and nothing wider; the old wide line only comes back
# when the strict mode is turned off on purpose, and an identity made before is narrowed by one command.
run add solar-node strict-1 >/dev/null
run add node strict-2 >/dev/null
for BLOCK_OF in solar-node-strict-1:strict-1 field-node-strict-2:strict-2; do
  WHO="${BLOCK_OF%%:*}"; ID="${BLOCK_OF#*:}"
  grep -qx "topic write armor/solar/$ID/+/state" <<<"$(block "$WHO")" || fail "$WHO cannot write its readings"
  grep -qx "topic write armor/solar/$ID/maintenance/result" <<<"$(block "$WHO")" || fail "$WHO cannot write its maintenance answers"
  if grep -q "armor/solar/$ID/#" <<<"$(block "$WHO")"; then fail "$WHO has the wide solar line in strict mode"; fi
done
ARMOR_ACL_STRICT_MAINTENANCE_COMMAND=0 run add solar-node relaxed-1 >/dev/null
grep -qx 'topic write armor/solar/relaxed-1/#' <<<"$(block solar-node-relaxed-1)" || fail "the relaxed mode did not write the old wide line"
ARMOR_ACL_STRICT_MAINTENANCE_COMMAND=1 run add solar-node strict-3 >/dev/null
if grep -q 'armor/solar/strict-3/#' "$ACL"; then fail "the strict mode wrote the wide line"; fi
# An identity made by an older script: narrowed in place, idempotent, and a node without the wide line is left alone.
printf '\nuser solar-node-old-1\ntopic write armor/solar/old-1/#\ntopic write armor/health/old-1\n' >>"$ACL"
printf '\nuser field-node-old-2\ntopic write armor/node/old-2/telemetry\n' >>"$ACL"
run narrow-solar-acl old-1 >/dev/null
if grep -q 'armor/solar/old-1/#' "$ACL"; then fail "narrow-solar-acl left the wide line"; fi
grep -qx 'topic write armor/solar/old-1/+/state' <<<"$(block solar-node-old-1)" || fail "narrow-solar-acl did not give the readings line"
grep -qx 'topic write armor/solar/old-1/maintenance/result' <<<"$(block solar-node-old-1)" || fail "narrow-solar-acl did not give the answers line"
grep -qx 'topic write armor/health/old-1' <<<"$(block solar-node-old-1)" || fail "narrow-solar-acl dropped another line"
[[ -f "$WORK/prefix/etc/mosquitto/acl.before-narrow-solar" ]] || fail "the previous ACL was not kept"
BEFORE="$(cat "$ACL")"
run narrow-solar-acl old-1 >/dev/null
[[ "$(cat "$ACL")" == "$BEFORE" ]] || fail "narrow-solar-acl twice changed the ACL"
run narrow-solar-acl old-2 >/dev/null
if grep -q 'armor/solar/old-2' "$ACL"; then fail "narrow-solar-acl gave a node that never had the wide line a solar line"; fi
if run narrow-solar-acl nobody >/dev/null 2>&1; then fail "narrow-solar-acl took a node that does not exist"; fi
if run narrow-solar-acl 'Bad Node' >/dev/null 2>&1; then fail "narrow-solar-acl took a bad name"; fi

# A screen node is removed like any other.
run remove hmi-node-h1 >/dev/null || fail "a screen node cannot be removed"
if grep -q '^user hmi-node-h1$' "$ACL"; then fail "removing the screen node left it there"; fi
# A new bridge is born limited to a declared list of devices, or to its own name; only its block changes later, and `all` gives the wide line only on purpose.
run add bridge zigbee >/dev/null
[[ "$(block bridge-zigbee | grep '^topic')" == 'topic readwrite armor/device/zigbee/#' ]] || fail "a new bridge with no list is not limited to its own name: $(block bridge-zigbee)"
run add bridge listed porch attic >/dev/null
[[ "$(block bridge-listed | grep '^topic')" == $'topic readwrite armor/device/porch/#\ntopic readwrite armor/device/attic/#' ]] || fail "a new bridge does not have exactly the declared list: $(block bridge-listed)"
BEFORE="$(cat "$ACL")"
if run add bridge wide all >/dev/null 2>&1; then fail "add bridge took the whole house"; fi
if run add bridge bad porch 'Bad Name' >/dev/null 2>&1; then fail "add bridge took a bad device name"; fi
[[ "$(cat "$ACL")" == "$BEFORE" ]] || fail "a refused add bridge changed the ACL"
run add bridge shelly >/dev/null
run bridge-scope shelly all >/dev/null
run bridge-scope zigbee porch garage >/dev/null || fail "bridge-scope was refused"
NARROW="$(block bridge-zigbee)"
grep -qx 'topic readwrite armor/device/porch/#' <<<"$NARROW" || fail "the bridge lost a device of its own"
grep -qx 'topic readwrite armor/device/garage/#' <<<"$NARROW" || fail "the bridge lost a device of its own"
if grep -qx 'topic readwrite armor/device/#' <<<"$NARROW"; then fail "the narrowed bridge keeps the wide line"; fi
grep -qx 'topic readwrite armor/device/#' <<<"$(block bridge-shelly)" || fail "another bridge was narrowed"
grep -qx 'topic readwrite armor/device/#' <<<"$(block armor-server)" || fail "the server was narrowed"
run bridge-scope zigbee all >/dev/null
grep -qx 'topic readwrite armor/device/#' <<<"$(block bridge-zigbee)" || fail "all did not give the wide line back"
if grep -q 'armor/device/porch' <<<"$(block bridge-zigbee)"; then fail "all left a device line"; fi
if run bridge-scope nobody porch >/dev/null 2>&1; then fail "bridge-scope took a bridge that does not exist"; fi
if run bridge-scope zigbee 'Bad Name' >/dev/null 2>&1; then fail "bridge-scope took a bad device name"; fi

# A broker whose identities were moved to the dynamic-security plugin is not edited through the files it no longer reads: every command is refused, and the files stay as they were.
BEFORE="$(cat "$ACL")"
: >"$WORK/prefix/etc/mosquitto/dynamic-security.json"
for command in "add node north-9" "rotate node north-9" "remove field-node-north-9" "battery-write solar-1 on" "alarm-state-relay on"; do
  # shellcheck disable=SC2086
  if run $command >/dev/null 2>"$WORK/err"; then fail "'$command' was accepted by a broker kept in the dynamic-security plugin"; fi
  grep -q 'dynamic-security plugin' "$WORK/err" || fail "'$command' was refused without saying why: $(cat "$WORK/err")"
done
[[ "$(cat "$ACL")" == "$BEFORE" ]] || fail "a refused command changed the ACL file"
rm -f "$WORK/prefix/etc/mosquitto/dynamic-security.json"
run add node north-9 >/dev/null || fail "without the plugin file the script works as before"

echo "ARMOR_MQTT_IDENTITY=PASS the switch and the relays of an electrical node and the commands of an alarm node are reachable only after an explicit on, only the server publishes control orders and each node reads only its own, and off and remove take them away"
