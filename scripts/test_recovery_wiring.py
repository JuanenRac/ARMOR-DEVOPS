#!/usr/bin/env python3
# ARMOR-DEVOPS - what an installation has after an install, a deployment or an update, read from the scripts themselves (nothing is installed).
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


INSTALL = read("scripts/install_cm5.sh")


def unit(name: str) -> str:
    match = re.search(r"cat >/etc/systemd/system/" + re.escape(name) + r" <<EOF$(.*?)^EOF$", INSTALL, re.S | re.M)
    assert match, name
    return match.group(1)


def quoted(text: str, start: str, end: str) -> set[str]:
    return set(re.findall(r'"([^"]+)"', text.split(start, 1)[1].split(end, 1)[0]))


class WiringTest(unittest.TestCase):
    HELPERS = {"restore_data.sh", "armor_lan_cert.py", "armor_doctor.py", "armor_dynsec.py", "firewall_core.sh"}

    def test_an_update_carries_every_helper_script_the_installer_puts_in_place(self) -> None:
        listed = quoted(read("scripts/armor_maintenance_agent.py"), "SCRIPT_FILES = (", ")\n")
        self.assertEqual(self.HELPERS - listed, set())
        workflow = read(".github/workflows/package-build.yml")
        layout = read("scripts/package_component.py")
        for name in sorted(listed - {"VERSION"}):
            self.assertIn("scripts/" + name, workflow, name)
            self.assertIn(name, layout, name)
        loop = re.search(r"for helper in ([^;]+); do", INSTALL)
        assert loop
        self.assertEqual(self.HELPERS - set(loop.group(1).split()), set())

    def test_the_switch_of_the_firewall_has_its_script_and_may_write_its_rules(self) -> None:
        self.assertIn('"$PREFIX/bin/firewall_core.sh"', INSTALL)
        lines = unit("armor-admin.service").splitlines()
        self.assertIn("ReadWritePaths=$PREFIX/etc /run -/etc/armor", lines)
        self.assertIn("RestrictAddressFamilies=AF_UNIX AF_NETLINK", lines)
        switch = read("scripts/firewall_core.sh").split("  field-http)\n", 1)[1].split(";;", 1)[0]
        self.assertNotIn('apply "${kept[@]}" --persist', switch)    # the helper cannot write units

    def test_a_deployment_sends_what_the_installer_reads_and_passes_the_choices_on(self) -> None:
        deploy = read("scripts/deploy_cm5.sh")
        for name in ("armor_dynsec.py", "armor_doctor.py", "node_roles.json", "ports.json"):
            self.assertIn(name, deploy, name)
        for option in ("--broker-auth", "--ai-ip-restrict", "--ai-ip-allow", "--low-priority", "--backup-keep", "--backup-copy-to", "--backup-settings"):
            self.assertIn(option, deploy, option)

    def test_the_daily_backup_keeps_a_number_of_archives_and_the_settings_only_when_asked(self) -> None:
        backup = unit("armor-backup.service")
        self.assertIn("$BACKUP_ARGS", backup)
        self.assertIn('BACKUP_KEEP="${BACKUP_KEEP:-14}"', INSTALL)
        self.assertIn('BACKUP_ARGS="--keep $BACKUP_KEEP"', INSTALL)
        self.assertIn('BACKUP_SETTINGS="${BACKUP_SETTINGS:-off}"', INSTALL)
        self.assertIn('install -d -o root -g root -m 0755 "$PREFIX/bin"', INSTALL)

    def test_docker_passes_the_settings_of_the_server(self) -> None:
        compose, example = read("docker-compose.yml"), read(".env.example")
        for name in ("ARMOR_TZ", "ARMOR_HEARTBEAT_URL", "ARMOR_METRICS_TOKEN", "ARMOR_HOMEASSISTANT_URL", "ARMOR_HOMEASSISTANT_WEBHOOK_ID", "ARMOR_FCM_SERVICE_ACCOUNT",
                     "ARMOR_DAILY_LOG_SENSORS", "ARMOR_LOGIN_ALERTS", "ARMOR_GEOIP_DB", "ARMOR_BATTERY_WRITE", "ARMOR_PANEL_ORIGIN", "ARMOR_PANEL_VOICE", "ARMOR_PANEL_SILENCE",
                     "ARMOR_CAMERA_DISCOVERY_CIDR", "ARMOR_EVIDENCE_KEY", "ARMOR_AI_TOKEN", "ARMOR_APP_UPDATES", "ARMOR_STRICT_ROUTES"):
            self.assertIn(f"{name}: ${{{name}:-}}", compose, name)
            self.assertIn(name + "=", example, name)


if __name__ == "__main__":
    unittest.main()
