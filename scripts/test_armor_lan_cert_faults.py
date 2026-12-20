#!/usr/bin/env python3
# ARMOR-DEVOPS - more tests of armor_lan_cert.py that need no openssl: the settings file read strictly, the addresses and names the authority will certify and the ones it refuses,
# what each command says when there is no authority yet, an export that refuses a private key, a removal that puts the folder aside instead of deleting it, and openssl failing.
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import armor_lan_cert as lan  # noqa: E402


def run_cli(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = lan.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class InAFolder(unittest.TestCase):
    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.folder = Path(holder.name) / "lan-ca"
        patcher = mock.patch.dict(os.environ, {"ARMOR_LAN_CA_DIR": str(self.folder)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def write_settings(self, text: str) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / "lan-ca.json").write_text(text, encoding="utf-8")


class SettingsTests(InAFolder):
    def test_without_a_file_the_defaults_apply_and_the_switch_is_off(self) -> None:
        self.assertEqual(lan.read_settings(self.folder), lan.DEFAULTS)
        self.assertFalse(lan.DEFAULTS["enabled"])

    def test_a_value_in_range_replaces_the_default(self) -> None:
        self.write_settings(json.dumps({"enabled": True, "ca_days": 365, "curve": "secp384r1", "name_constraints": False}))
        settings = lan.read_settings(self.folder)
        self.assertEqual((settings["enabled"], settings["ca_days"], settings["curve"], settings["name_constraints"], settings["leaf_days"]), (True, 365, "secp384r1", False, 397))

    def test_every_wrong_setting_is_an_error_that_names_the_file_and_the_key(self) -> None:
        wrong = [
            ("{not json", "not readable JSON"), ("[]", "must hold one JSON object"), ('"text"', "must hold one JSON object"), ('{"colour": 1}', "unknown setting 'colour'"),
            ('{"enabled": "yes"}', "'enabled' must be true or false"), ('{"enabled": 1}', "'enabled' must be true or false"), ('{"name_constraints": null}', "must be true or false"),
            ('{"curve": "rsa"}', "'curve' must be one of"), ('{"ca_days": 29}', "'ca_days' must be a whole number from 30 to 7300"), ('{"ca_days": 7301}', "from 30 to 7300"),
            ('{"leaf_days": 0}', "'leaf_days' must be a whole number from 1 to 825"), ('{"leaf_days": 826}', "from 1 to 825"), ('{"renew_days": 1.5}', "'renew_days' must be a whole number"),
            ('{"renew_days": "30"}', "whole number"), ('{"renew_days": true}', "whole number"), ('{"renew_days": 366}', "from 1 to 365"),
        ]
        for text, expected in wrong:
            with self.subTest(text=text):
                self.write_settings(text)
                with self.assertRaises(lan.LanCertError) as caught:
                    lan.read_settings(self.folder)
                self.assertIn(expected, str(caught.exception))
                self.assertIn("lan-ca.json", str(caught.exception))

    def test_the_limits_themselves_are_accepted(self) -> None:
        for key, (low, high) in lan.LIMITS.items():
            for value in (low, high):
                self.write_settings(json.dumps({key: value}))
                self.assertEqual(lan.read_settings(self.folder)[key], value)

    def test_the_settings_are_written_sorted_and_read_back(self) -> None:
        lan.write_settings(self.folder, {**lan.DEFAULTS, "enabled": True})
        text = (self.folder / "lan-ca.json").read_text(encoding="utf-8")
        self.assertEqual(list(json.loads(text)), sorted(json.loads(text)))
        self.assertTrue(lan.read_settings(self.folder)["enabled"])


class AddressAndNameTests(unittest.TestCase):
    def test_the_private_blocks_are_accepted(self) -> None:
        for text in ("10.0.0.1", "10.255.255.255", "172.16.0.1", "172.31.255.254", "192.168.0.180", "169.254.1.1", "127.0.0.1"):
            with self.subTest(text=text):
                self.assertEqual(str(lan.private_address(text)), text)

    def test_a_public_or_unusual_address_is_refused(self) -> None:
        for text in ("8.8.8.8", "172.32.0.1", "172.15.255.255", "100.64.0.1", "0.0.0.0", "255.255.255.255", "192.169.0.1", "11.0.0.1"):
            with self.subTest(text=text), self.assertRaisesRegex(lan.LanCertError, "not a private address"):
                lan.private_address(text)

    def test_what_is_not_an_ipv4_address_is_refused(self) -> None:
        for text in ("", "abc", "192.168.0", "192.168.0.256", "192.168.0.1\n", " 192.168.0.1", "192.168.0.1/24", "::1", "fe80::1", "::ffff:192.168.0.1"):
            with self.subTest(text=text), self.assertRaises(lan.LanCertError):
                lan.private_address(text)

    def test_names_ending_in_lan_local_or_localhost_are_accepted(self) -> None:
        names = ["armor.lan", "a.b.c.local", "localhost", "X1.LAN".lower(), "n-1.lan"]
        self.assertEqual(lan.valid_names(names), names)
        self.assertEqual(lan.valid_names([]), [])

    def test_a_name_that_could_carry_something_else_into_the_certificate_is_refused(self) -> None:
        for name in ("", ".lan", "-a.lan", "a.lan-", "a b.lan", "a,DNS:evil.com.lan", "a;b.lan", "a\nb.lan", "a.lan\n", "*.lan", "a/b.lan", "ä.lan", "a" * 254 + ".lan"):
            with self.subTest(name=name), self.assertRaises(lan.LanCertError):
                lan.valid_names([name])

    def test_a_name_outside_the_local_domains_is_refused_with_the_reason(self) -> None:
        for name in ("example.com", "armor.lan.com", "lan", "local", "localhost.com", "armorlan"):
            with self.subTest(name=name), self.assertRaisesRegex(lan.LanCertError, "only names ending in .lan or .local"):
                lan.valid_names([name])

    def test_the_name_constraints_cover_the_same_blocks_the_addresses_are_checked_against(self) -> None:
        text = lan.constraints()
        self.assertEqual(text.count("permitted;IP:"), len(lan.PRIVATE_BLOCKS))
        self.assertIn("permitted;IP:10.0.0.0/255.0.0.0", text)
        self.assertIn("permitted;DNS:.lan", text)
        self.assertIn("permitted;DNS:localhost", text)


class CommandsWithoutAnAuthority(InAFolder):
    def test_status_says_there_is_nothing_and_that_the_switch_is_off(self) -> None:
        code, out, _ = run_cli("status")
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines(), ["switch: off", "renew_days: 30", "authority: none", "certificate: none"])

    def test_the_fingerprint_and_the_export_say_to_run_setup(self) -> None:
        for command in (("fingerprint",), ("fingerprint", "--spki"), ("export-ca",)):
            with self.subTest(command=command):
                code, out, err = run_cli(*command)
                self.assertEqual((code, out), (2, ""))
                self.assertIn("there is no authority yet (run setup)", err)

    def test_the_removal_of_nothing_says_so(self) -> None:
        code, out, _ = run_cli("remove")
        self.assertEqual((code, out.strip()), (0, "nothing to remove"))

    def test_the_removal_puts_the_folder_aside_and_deletes_nothing(self) -> None:
        self.folder.mkdir()
        (self.folder / "ca.key").write_text("not a real key", encoding="utf-8")
        code, out, _ = run_cli("remove")
        self.assertEqual(code, 0)
        self.assertIn("put aside (not deleted)", out)
        self.assertFalse(self.folder.exists())
        aside = [p for p in self.folder.parent.iterdir() if ".removed-" in p.name]
        self.assertEqual(len(aside), 1)
        self.assertEqual((aside[0] / "ca.key").read_text(encoding="utf-8"), "not a real key")

    def test_a_setup_while_the_switch_is_off_is_refused_before_anything_is_made(self) -> None:
        code, out, err = run_cli("setup", "--ip", "192.168.0.180")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("switched off", err)
        self.assertFalse((self.folder / "ca.key").exists())

    def test_a_setup_for_a_public_address_is_refused_even_when_it_is_switched_on(self) -> None:
        code, _, err = run_cli("setup", "--ip", "8.8.8.8", "--enable")
        self.assertEqual(code, 2)
        self.assertIn("never certifies a public one", err)
        self.assertFalse((self.folder / "lan-ca.json").exists(), "nothing was written for a refused request")

    def test_a_setup_with_a_name_outside_the_local_domains_is_refused(self) -> None:
        self.assertEqual(run_cli("setup", "--ip", "192.168.0.180", "--name", "example.com", "--enable")[0], 2)

    def test_the_plan_describes_what_would_be_made_and_changes_nothing(self) -> None:
        code, out, _ = run_cli("plan", "--ip", "192.168.0.180", "--name", "armor.lan")
        self.assertEqual(code, 0)
        self.assertIn("switch: off (setup needs --enable)", out)
        self.assertIn("authority: would be made", out)
        self.assertIn("certificate: for 192.168.0.180, armor.lan", out)
        self.assertFalse(self.folder.exists())

    def test_the_plan_with_a_broken_settings_file_is_refused(self) -> None:
        self.folder.mkdir()
        (self.folder / "lan-ca.json").write_text('{"ca_days": 1}', encoding="utf-8")
        code, _, err = run_cli("plan", "--ip", "192.168.0.180")
        self.assertEqual(code, 2)
        self.assertIn("'ca_days' must be a whole number", err)


class ExportTests(InAFolder):
    def setUp(self) -> None:
        super().setUp()
        self.folder.mkdir()

    def test_the_certificate_of_the_authority_is_written_to_a_file_or_printed(self) -> None:
        pem = "-----BEGIN CERTIFICATE-----\nAAAA\n-----END CERTIFICATE-----\n"
        (self.folder / "ca.crt").write_text(pem, encoding="utf-8")
        target = self.folder / "copy.crt"
        code, out, _ = run_cli("export-ca", "--out", str(target))
        self.assertEqual((code, target.read_text(encoding="utf-8")), (0, pem))
        self.assertIn("written:", out)
        code, out, _ = run_cli("export-ca")
        self.assertEqual((code, out), (0, pem))

    def test_a_file_that_holds_a_private_key_is_never_exported(self) -> None:
        label = "PRIV" + "ATE KEY"   # assembled here so that no key-shaped text sits in the source
        (self.folder / "ca.crt").write_text(f"-----BEGIN {label}-----\nAAAA\n-----END {label}-----\n", encoding="utf-8")
        target = self.folder / "copy.crt"
        code, out, err = run_cli("export-ca", "--out", str(target))
        self.assertEqual((code, out), (2, ""))
        self.assertIn("refusing to export it", err)
        self.assertFalse(target.exists())
        self.assertNotIn("AAAA", err)


class OpensslTests(unittest.TestCase):
    def test_a_machine_without_openssl_is_told_so(self) -> None:
        with mock.patch.object(lan.shutil, "which", return_value=None), self.assertRaisesRegex(lan.LanCertError, "openssl is not installed"):
            lan.run(["version"])

    def completed(self, code: int, stderr: bytes) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(["openssl"], code, stdout=b"out", stderr=stderr)

    def test_a_failure_gives_only_the_last_line_of_what_openssl_said_shortened(self) -> None:
        text = b"first line\nsecond line " + b"x" * 400 + b"\n"
        with mock.patch.object(lan.shutil, "which", return_value="/usr/bin/openssl"), mock.patch.object(subprocess, "run", return_value=self.completed(1, text)):
            with self.assertRaises(lan.LanCertError) as caught:
                lan.run(["x509"])
        message = str(caught.exception)
        self.assertTrue(message.startswith("openssl failed: second line"))
        self.assertNotIn("first line", message)
        self.assertLessEqual(len(message), len("openssl failed: ") + 160)

    def test_a_failure_without_a_word_still_says_it_failed(self) -> None:
        with mock.patch.object(lan.shutil, "which", return_value="/usr/bin/openssl"), mock.patch.object(subprocess, "run", return_value=self.completed(1, b"  \n")):
            with self.assertRaisesRegex(lan.LanCertError, "^openssl failed$"):
                lan.run(["x509"])

    def test_what_openssl_wrote_on_success_is_returned_as_it_is(self) -> None:
        with mock.patch.object(lan.shutil, "which", return_value="/usr/bin/openssl"), mock.patch.object(subprocess, "run", return_value=self.completed(0, b"")):
            self.assertEqual(lan.run(["version"]), b"out")

    def test_a_folder_that_has_no_modes_is_not_an_error(self) -> None:
        with mock.patch.object(lan.os, "chmod", side_effect=OSError("no modes here")):
            lan.restrict(Path("nowhere"), 0o700)


if __name__ == "__main__":
    unittest.main()
