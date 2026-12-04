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
