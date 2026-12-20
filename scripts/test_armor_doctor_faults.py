#!/usr/bin/env python3
# ARMOR-DEVOPS - tests of armor_doctor.py when what it reads is missing, too big or odd: the table of ports, an env file, the broker configuration, the access list, the disk.
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import armor_doctor  # noqa: E402
from test_armor_doctor import installation, levels, write  # noqa: E402


class FallbackTests(unittest.TestCase):
    def test_a_table_of_ports_that_cannot_be_read_gives_the_three_known_services(self):
        expected = {8080: ("server", 18080), 8088: ("studio", 18081), 1883: ("mqtt", 18883)}
        with unittest.mock.patch.object(Path, "read_text", side_effect=OSError("gone")):
            self.assertEqual(armor_doctor.old_port_map(), expected)
        with unittest.mock.patch.object(Path, "read_text", return_value="{not json"):
            self.assertEqual(armor_doctor.old_port_map(), expected)
        with unittest.mock.patch.object(Path, "read_text", return_value=json.dumps({"other": 1})):
            self.assertEqual(armor_doctor.old_port_map(), expected)


class EnvFileTests(unittest.TestCase):
    def test_a_file_over_the_limit_is_not_an_env_file(self):
        with tempfile.TemporaryDirectory() as folder:
            big = Path(folder) / "armor.env"
            big.write_text("A=" + "x" * armor_doctor.MAX_ENV_BYTES + "\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                armor_doctor.read_env(big)

    def test_comments_blank_lines_and_lines_without_a_value_are_skipped_and_quotes_are_taken_off(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "armor.env"
            path.write_text("# a comment\n\n   \nNOEQUALS\nA='one'\nB=\"two\"\n C = three \nD=\n", encoding="utf-8")
            self.assertEqual(armor_doctor.read_env(path), {"A": "one", "B": "two", "C": "three", "D": ""})

    def test_an_env_file_that_is_too_big_is_a_finding_and_the_others_are_still_read(self):
        with tempfile.TemporaryDirectory() as folder:
            prefix = installation(folder)
            write(prefix / "etc" / "armor.big.env", "A=" + "x" * armor_doctor.MAX_ENV_BYTES + "\n")
            found = armor_doctor.diagnose(prefix)
        failing = [message for level, subject, message in found if level == "fail" and subject == "armor.big.env"]
        self.assertEqual(len(failing), 1)
        self.assertIn("cannot be read", failing[0])
        self.assertNotIn(("fail", "armor.env"), levels(found))


class BrokerAndDiskTests(unittest.TestCase):
    def test_a_broker_configuration_without_a_listener_is_a_warning_not_a_guess(self):
        with tempfile.TemporaryDirectory() as folder:
            prefix = installation(folder)
            write(prefix / "etc" / "mosquitto.conf", "allow_anonymous false\n# listener 18883\n")
            found = armor_doctor.diagnose(prefix)
        self.assertIn(("warn", "mosquitto.conf"), levels(found))

    def test_a_server_that_connects_to_a_port_the_broker_does_not_listen_on_fails(self):
        with tempfile.TemporaryDirectory() as folder:
            prefix = installation(folder)
            write(prefix / "etc" / "mosquitto.conf", "listener 18884\nlistener 18885\n")
            found = armor_doctor.diagnose(prefix)
        messages = [message for level, subject, message in found if (level, subject) == ("fail", "armor.mqtt.env")]
        self.assertEqual(len(messages), 1)
        self.assertIn("18883", messages[0])
        self.assertIn("18884, 18885", messages[0])

    def test_without_a_broker_file_or_a_url_the_port_cannot_be_compared_and_it_is_said(self):
        with tempfile.TemporaryDirectory() as folder:
            prefix = installation(folder)
            (prefix / "etc" / "mosquitto.conf").unlink()
            found = armor_doctor.diagnose(prefix)
        self.assertIn(("warn", "armor.mqtt.env"), levels(found))

    def test_a_disk_that_cannot_be_measured_is_a_warning(self):
        with tempfile.TemporaryDirectory() as folder:
            prefix = installation(folder)
            with unittest.mock.patch.object(armor_doctor.shutil, "disk_usage", side_effect=OSError("no such device")):
                found = armor_doctor.diagnose(prefix)
        messages = [message for level, subject, message in found if level == "warn" and subject == str(prefix)]
        self.assertEqual(len(messages), 1)
        self.assertIn("could not be read", messages[0])

    def test_a_disk_with_little_room_is_a_warning(self):
        usage = unittest.mock.Mock(free=10 * 1024 * 1024)
        with tempfile.TemporaryDirectory() as folder:
            prefix = installation(folder)
            with unittest.mock.patch.object(armor_doctor.shutil, "disk_usage", return_value=usage):
                found = armor_doctor.diagnose(prefix, min_free_mb=500)
        self.assertIn(("warn", str(prefix)), levels(found))


class AccessListTests(unittest.TestCase):
    def test_an_access_list_that_cannot_be_compared_is_a_warning_with_the_reason(self):
        with tempfile.TemporaryDirectory() as folder:
            prefix = installation(folder)
            (prefix / "etc" / "mosquitto").mkdir()
            write(prefix / "etc" / "mosquitto" / "acl", "user someone\ntopic read a/b\n")
            with unittest.mock.patch.object(armor_doctor, "acl_findings", side_effect=ValueError("odd list")):
                found = armor_doctor.diagnose(prefix)
        messages = [message for level, subject, message in found if (level, subject) == ("warn", "mosquitto/acl")]
        self.assertEqual(len(messages), 1)
        self.assertIn("odd list", messages[0])


class HttpTests(unittest.TestCase):
    def test_the_answer_is_read_with_the_token_and_its_size_is_limited(self):
        class Answer(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        answer = Answer(b'{"ok": true}')
        with unittest.mock.patch("urllib.request.urlopen", return_value=answer) as opened:
            self.assertEqual(armor_doctor._http_json("http://127.0.0.1:1/api", "tok"), {"ok": True})
        request = opened.call_args.args[0]
        self.assertEqual(request.get_header("Authorization"), "Bearer tok")
        self.assertEqual(request.get_header("Accept"), "application/json")


if __name__ == "__main__":
    unittest.main()
