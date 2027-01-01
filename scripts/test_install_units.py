# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
"""What the installer writes into the units and next to the helpers, read from the script itself (nothing is installed)."""
import re
import unittest
from pathlib import Path

SCRIPT = (Path(__file__).resolve().parent / "install_cm5.sh").read_text(encoding="utf-8")


def unit(name):
    match = re.search(r"cat >/etc/systemd/system/" + re.escape(name) + r" <<EOF$(.*?)^EOF$", SCRIPT, re.S | re.M)
    assert match, name
    return match.group(1)


class InstallUnitsTest(unittest.TestCase):
    def test_the_server_can_read_the_machine_figures_without_seeing_other_processes(self):
        lines = unit("armor-server.service").splitlines()
        self.assertGreater(lines.index("ProcSubset=all"), lines.index("$HARDENING"))  # the later line wins in systemd
        self.assertIn("ProtectProc=invisible", SCRIPT.splitlines())

    def test_the_services_that_read_hostile_input_run_as_users_of_their_own(self):
        for name, user in (("armor-voice.service", "$VOICE_USER"), ("armor-server-ai.service", "$AI_USER"), ("armor-network.service", "$NETWORK_USER")):
            lines = unit(name).splitlines()
            self.assertIn(f"User={user}", lines, name)
            self.assertIn(f"Group={user}", lines, name)
            self.assertNotIn("SERVICE_USER", "\n".join(line for line in lines if line.startswith(("User=", "Group=", "SupplementaryGroups="))), name)
            self.assertIn("InaccessiblePaths=-/run/armor-admin.sock -/run/armor-maint.sock", lines, name)
        self.assertIn('VOICE_USER="$SERVICE_USER-voice"; AI_USER="$SERVICE_USER-ai"; NETWORK_USER="$SERVICE_USER-net"', SCRIPT)
        self.assertIn('install -d -o root -g "$SERVICE_USER" -m 0750 "$PREFIX/etc"', SCRIPT)   # the secrets stay closed to them

    def test_the_tokens_of_the_two_helpers_that_run_as_root_are_read_by_root_only(self):
        for name in ("armor.admin.env", "armor.maint.env"):
            self.assertIn(f'chown root:root "$PREFIX/etc/{name}"; chmod 0600 "$PREFIX/etc/{name}"', SCRIPT, name)
            self.assertNotIn(f'chown "root:$SERVICE_USER" "$PREFIX/etc/{name}"', SCRIPT, name)
        # the units that need them have systemd read the files (as root), so the services themselves never open them
        for name in ("armor-admin.service",):
            self.assertIn("EnvironmentFile=$PREFIX/etc/armor.admin.env", unit(name).splitlines(), name)

    def test_the_alarm_and_the_broker_are_not_put_behind(self):
        for name in ("armor-server.service", "armor-mosquitto.service"):
            lines = unit(name).splitlines()
            self.assertIn("$CORE_PRIORITY", lines, name)
            self.assertNotIn("$LOW_PRIORITY", lines, name)
        for name in ("armor-voice.service", "armor-server-ai.service", "armor-network.service"):
            self.assertIn("$LOW_PRIORITY", unit(name).splitlines(), name)
        hardening = SCRIPT[SCRIPT.index('HARDENING="'):SCRIPT.index('LOW_PRIORITY="')]
        self.assertNotIn("Nice=", hardening)

    def test_the_watcher_may_bind_the_dhcp_port_only_while_that_check_is_on(self):
        lines = unit("armor-network.service").splitlines()
        self.assertIn("CapabilityBoundingSet=$NETWORK_CAPS", lines)
        self.assertIn("$NETWORK_AMBIENT", lines)
        self.assertIn('NETWORK_CAPS="CAP_NET_RAW"; NETWORK_AMBIENT=""', SCRIPT)
        before = SCRIPT[:SCRIPT.index('NETWORK_CAPS="CAP_NET_RAW CAP_NET_BIND_SERVICE"')]
        self.assertIn('"rogue_dhcp"', before.splitlines()[-2])

    def test_studio_keeps_the_narrow_view_of_proc(self):
        self.assertNotIn("ProcSubset=all", unit("armor-studio.service").splitlines())

    def test_the_certificate_tool_is_installed_for_the_administration_helper(self):
        loop = re.search(r"for helper in ([^;]+); do", SCRIPT).group(1).split()
        self.assertIn("armor_lan_cert.py", loop)

    def test_the_second_https_listeners_are_off_unless_asked_and_the_http_ports_are_not_touched(self):
        self.assertIn('[[ "$HTTPS_ON" == "1" ]] || HTTPS_ON=0', SCRIPT)
        for line in ("ARMOR_HTTPS=$HTTPS_ON", "ARMOR_PORT=$SERVER_PORT", "ARMOR_STUDIO_PORT=$STUDIO_PORT", "ARMOR_HTTPS_KEY_PATH=$PREFIX/etc/https/leaf.key"):
            self.assertIn(line, SCRIPT.splitlines())

    def test_the_administration_helper_keeps_the_authority_where_it_can_write_and_publishes_for_the_services(self):
        lines = unit("armor-admin.service").splitlines()
        for line in ("Environment=ARMOR_LAN_CA_DIR=$PREFIX/etc/lan-ca", "Environment=ARMOR_LAN_SERVE_DIR=$PREFIX/etc/https", "Environment=ARMOR_LAN_SERVE_GROUP=$SERVICE_USER"):
            self.assertIn(line, lines)

    def test_the_deployment_sends_the_certificate_tool(self):
        deploy = (Path(__file__).resolve().parent / "deploy_cm5.sh").read_text(encoding="utf-8")
        self.assertIn('"$ROOT/ARMOR-DEVOPS/scripts/armor_lan_cert.py"', deploy)


if __name__ == "__main__":
    unittest.main()
