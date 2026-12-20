#!/usr/bin/env bash
# ARMOR-DEVOPS - tests of scripts/firewall_core.sh: the rules it prints, what it refuses, and (when nft is installed) that nft accepts them.
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
# Nothing is loaded: only `print` and `check` are used, so it needs no root and changes nothing.
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FW="$HERE/firewall_core.sh"
PASSED=0; FAILED=0
ok() { PASSED=$((PASSED + 1)); }
bad() { FAILED=$((FAILED + 1)); echo "FAIL: $*"; }
expect_in()  { grep -qF -- "$2" <<<"$1" && ok || bad "expected: $2"; }
expect_out() { grep -qF -- "$2" <<<"$1" && bad "did not expect: $2" || ok; }
refused() { local out; out="$("$FW" "$@" 2>&1)"; local code=$?; [[ $code -eq 2 ]] && ok || bad "should have been refused (code $code): $*  -> $out"; }

# the standard rules: the field network on the broker, the clients on the web ports
RULES="$("$FW" print --field 192.168.0.0/24 --clients 192.168.10.0/24 --clients 10.8.0.0/24)"
expect_in  "$RULES" "table inet armor_core {"
expect_in  "$RULES" "policy accept;"
expect_in  "$RULES" "tcp dport { 18883, 8883 } ip saddr { 192.168.0.0/24 } accept"
expect_in  "$RULES" "tcp dport { 18883, 8883 } counter drop"
expect_in  "$RULES" "tcp dport { 18080, 18081, 18082 } ip saddr { 192.168.10.0/24,10.8.0.0/24 } accept"
expect_in  "$RULES" "tcp dport { 18080, 18081, 18082 } counter drop"
# the encrypted door of the broker is never open to the clients, and its number can be changed
expect_out "$RULES" "8883 } ip saddr { 192.168.10.0/24"
expect_in  "$("$FW" print --field 192.168.0.0/24 --mqtt-tls-port 9883 --panel-port 9000 --clients 192.168.10.0/24)" "tcp dport { 18883, 9883 } counter drop"
refused print --field 192.168.0.0/24 --mqtt-tls-port 18080
refused print --field 192.168.0.0/24 --mqtt-tls-port notaport
expect_in  "$RULES" "tcp dport { 18443, 18444 } ip saddr { 192.168.10.0/24,10.8.0.0/24 } accept"
expect_in  "$RULES" "tcp dport { 18443, 18444 } counter drop"
expect_in  "$RULES" "iifname \"lo\" accept"
expect_in  "$RULES" "ct state established,related accept"
# it never takes over the machine: no drop policy, and no port but A.R.M.O.R.'s
expect_out "$RULES" "policy drop"
expect_out "$RULES" "dport 22"
expect_out "$RULES" "dport 1883"
[[ "$(grep -c 'dport' <<<"$RULES")" == "6" ]] && ok || bad "only the six rules of A.R.M.O.R.'s ports were expected"

# without --clients the server and Studio stay open (the login protects them): only the broker is closed
OPEN="$("$FW" print --field 192.168.0.0/24)"
expect_in  "$OPEN" "tcp dport { 18883, 8883 } counter drop"
expect_out "$OPEN" "tcp dport { 18080, 18081, 18082 }"

# --field-http is off unless given: the field network never reaches the server's port by itself
expect_out "$RULES" "tcp dport 18080 ip saddr { 192.168.0.0/24 }"
# with it, the field network may reach the server (and only the server: Studio stays closed to it), before the drop
HTTP="$("$FW" print --field 192.168.0.0/24 --clients 192.168.10.0/24 --field-http)"
expect_in  "$HTTP" "tcp dport 18080 ip saddr { 192.168.0.0/24 } accept"
expect_out "$HTTP" "tcp dport 18081 ip saddr { 192.168.0.0/24 }"
expect_in  "$HTTP" "tcp dport { 18080, 18081, 18082 } counter drop"
[[ "$(grep -n 'tcp dport 18080 ip saddr { 192.168.0.0/24 } accept' <<<"$HTTP" | cut -d: -f1)" -lt "$(grep -n 'counter drop' <<<"$HTTP" | tail -1 | cut -d: -f1)" ]] && ok || bad "the field rule must come before the drop"
# without --clients there is nothing to open: the server is open anyway
expect_out "$("$FW" print --field 192.168.0.0/24 --field-http)" "tcp dport 18080 ip saddr"

# other ports, a trusted interface, more than one field network
OTHER="$("$FW" print --field 192.168.0.0/24 --field 172.16.5.0/28 --mqtt-port 28883 --server-port 28080 --studio-port 28081 --clients 10.0.0.0/8 --trust-iface docker0)"
expect_in  "$OTHER" "tcp dport { 28883, 8883 } ip saddr { 192.168.0.0/24,172.16.5.0/28 } accept"
expect_in  "$OTHER" "tcp dport { 28080, 28081, 18082 } ip saddr { 10.0.0.0/8 } accept"
expect_in  "$OTHER" "iifname \"docker0\" accept"
expect_out "$OTHER" "18883"

# a single host is a /32
expect_in  "$("$FW" print --field 192.168.0.50)" "ip saddr { 192.168.0.50 } accept"

# what it refuses (exit 2, nothing printed as rules)
refused print                                                   # no field network
refused print --clients 192.168.10.0/24                         # still no field network
refused print --field 192.168.0.0/33
refused print --field 300.1.1.0/24
refused print --field 192.168.0.0/24/8
refused print --field "192.168.0.0/24; drop"
refused print --field 192.168.0.0/24 --clients not-a-network
refused print --field 192.168.0.0/24 --mqtt-port 0
refused print --field 192.168.0.0/24 --mqtt-port 70000
refused print --field 192.168.0.0/24 --mqtt-port 18080          # two services on one port
refused print --field 192.168.0.0/24 --server-port 18081
refused print --field 192.168.0.0/24 --trust-iface 'eth0; flush ruleset'
refused print --field 192.168.0.0/24 --table 'a b'
refused print --field 192.168.0.0/24 --unknown
refused frobnicate
refused apply --field 192.168.0.0/24 --rollback-after 3        # not as root here, and too short anyway
refused

# field-http changes one switch of the rules that `apply` loaded last (the admin agent asks for it); --dry-run changes nothing
OPTS="$(mktemp -d)"; trap 'rm -rf "$OPTS"' EXIT
printf '%s
' --field 192.168.0.0/24 --clients 192.168.10.0/24 --mqtt-port 18883 > "$OPTS/firewall.options"
ON="$(ARMOR_FIREWALL_DIR="$OPTS" "$FW" field-http on --dry-run)"
expect_in  "$ON" "tcp dport 18080 ip saddr { 192.168.0.0/24 } accept"
expect_in  "$ON" "tcp dport { 18080, 18081, 18082 } ip saddr { 192.168.10.0/24 } accept"
OFF="$(ARMOR_FIREWALL_DIR="$OPTS" "$FW" field-http off --dry-run)"
expect_out "$OFF" "tcp dport 18080 ip saddr { 192.168.0.0/24 } accept"
expect_in  "$OFF" "tcp dport { 18883, 8883 } ip saddr { 192.168.0.0/24 } accept"
printf '%s
' --field 192.168.0.0/24 --clients 192.168.10.0/24 --field-http > "$OPTS/firewall.options"
TWICE="$(ARMOR_FIREWALL_DIR="$OPTS" "$FW" field-http on --dry-run)"
[[ "$(grep -c 'tcp dport 18080 ip saddr' <<<"$TWICE")" == "1" ]] && ok || bad "the switch must not be doubled when it is already on"
expect_out "$(ARMOR_FIREWALL_DIR="$OPTS" "$FW" field-http off --dry-run)" "tcp dport 18080 ip saddr"
[[ "$(cat "$OPTS/firewall.options" | wc -l)" == "5" ]] && ok || bad "a dry run must not rewrite the options file"
refused field-http maybe
refused field-http
out="$(ARMOR_FIREWALL_DIR="$OPTS/none" "$FW" field-http on --dry-run 2>&1)"; code=$?
[[ $code -eq 2 ]] && grep -q "no rules were loaded" <<<"$out" && ok || bad "without rules loaded by apply there is nothing to change (code $code)"

# the syntax is checked by nft itself when the machine has it
CHECK="$("$FW" check --field 192.168.0.0/24 --clients 192.168.10.0/24 2>&1)"
if grep -q "FIREWALL_CHECK=SKIP" <<<"$CHECK"; then echo "note: nft is not installed here; the rules were not checked by it"
elif grep -qiE "operation not permitted|permission denied|must be root|netlink" <<<"$CHECK"; then echo "note: nft is installed but this user may not use it (no root); the rules were not checked by it"
else expect_in "$CHECK" "FIREWALL_CHECK=PASS"; fi

echo "$PASSED checks, $FAILED failures"
[[ $FAILED -eq 0 ]] && echo "ARMOR_DEVOPS_FIREWALL=PASS"
exit $(( FAILED == 0 ? 0 : 1 ))
