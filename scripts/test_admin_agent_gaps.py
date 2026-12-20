#!/usr/bin/env python3
# ARMOR-DEVOPS - more tests of scripts/armor_admin_agent.py: the functions called directly with the inputs that go wrong (files too large, a file that is not text, a lock that is switched
# off or badly set, a code that is not six digits, a missing rule file, a certificate tool that fails or prints something odd) and the start-up checks of the program.
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
# It reuses the stand-ins of test_admin_agent.py (a temporary prefix, a stand-in systemctl and identity script); nothing real is touched. Needs Linux, macOS or WSL.
from __future__ import annotations

from typing import Any

import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_admin_agent as base  # noqa: E402


def done(stdout: str = "", code: int = 0, stderr: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(["x"], code, stdout=stdout, stderr=stderr)


class Harness(unittest.TestCase):
    """The stand-ins of test_admin_agent.py without its tests: the module is loaded against a temporary prefix once per class."""

    agent: Any
    tmp: Any

    @classmethod
    def setUpClass(cls) -> None:
        class NoServer:
            """Stands in for the thread that would serve the socket: these tests call the functions directly, and a server that is never closed would keep a descriptor open for the
            tests that run after this one."""

            def __init__(self, target: Any = None, args: tuple = (), daemon: bool = False) -> None:
                self.args = args

            def start(self) -> None:
                Path(self.args[0]).touch()   # the harness waits for the socket file to appear

        with mock.patch.object(base.threading, "Thread", NoServer):
            base.AgentTest.setUpClass.__func__(cls)  # type: ignore[attr-defined]

    @classmethod
    def tearDownClass(cls) -> None:
        base.AgentTest.tearDownClass.__func__(cls)  # type: ignore[attr-defined]


class DirectCalls(Harness):
    def refused(self, call, *args, **kwargs) -> tuple[int, str]:
        with self.assertRaises(self.agent.Refused) as caught:
            call(*args, **kwargs)
        return caught.exception.status, caught.exception.code

    # ---- files ------------------------------------------------------------------------------------------------------------------------------
    def test_a_file_over_the_limit_or_with_a_zero_byte_is_refused(self) -> None:
        self.assertEqual(self.refused(self.agent.check_content, "env", "a" * (self.agent.MAX_FILE_BYTES + 1)), (413, "file_too_large"))
        self.assertEqual(self.refused(self.agent.check_content, "env", "a\x00b")[0], 422)

    def test_a_file_that_is_exactly_at_the_limit_is_accepted(self) -> None:
        self.agent.check_content("env", ("A=" + "b" * 61 + "\n") * (self.agent.MAX_FILE_BYTES // 64))
        self.assertEqual(self.refused(self.agent.check_content, "env", "A=" + "b" * 1100 + "\n"), (422, "line_too_long:1"))

    def test_a_masked_env_file_over_one_that_is_not_text_is_refused_and_leaves_it_alone(self) -> None:
        path = self.agent.file_path("server.env")
        before = path.read_bytes()
        try:
            path.write_bytes(b"\xff\xfe\x00bad")
            self.assertEqual(self.refused(self.agent.write_file, "server.env", "ARMOR_STUDIO_PASSWORD=" + self.agent.ENV_MASK + "\n", None), (422, "file_not_utf8"))
            self.assertEqual(path.read_bytes(), b"\xff\xfe\x00bad")
        finally:
            path.write_bytes(before)

    def test_a_file_that_does_not_exist_is_a_404(self) -> None:
        self.assertEqual(self.refused(self.agent.file_path, "nothing"), (404, "unknown_file"))

    def test_the_directives_of_the_broker_skip_comments_and_blank_lines(self) -> None:
        found = self.agent.broker_conf_directives("# a comment\n\n   \nlistener 1883 127.0.0.1\n  allow_anonymous false  \n")
        self.assertEqual(found, [("listener", "1883 127.0.0.1"), ("allow_anonymous", "false")])

    # ---- the accounts ------------------------------------------------------------------------------------------------------------------------
    def test_without_a_rule_file_there_are_no_accounts_and_no_relays(self) -> None:
        with tempfile.TemporaryDirectory() as empty, mock.patch.object(self.agent, "PREFIX", Path(empty)):
            self.assertEqual(self.agent.list_accounts(), {"accounts": [], "installed": False})
            self.assertEqual(self.agent.relay_status(), {"installed": False, "battery_write": [], "alarm_state_relay": False})

    def test_a_relay_that_does_not_exist_or_a_state_that_is_not_on_or_off_is_refused(self) -> None:
        self.assertEqual(self.refused(self.agent.set_relay, "teleport", "x", "on"), (404, "not_found"))
        self.assertEqual(self.refused(self.agent.set_relay, "alarm-state-relay", "", "maybe"), (422, "invalid_state"))
        self.assertEqual(self.refused(self.agent.set_relay, "battery-write", "bad name!", "on"), (422, "invalid_name"))

    def test_a_relay_the_identity_script_refuses_is_a_409_when_the_node_is_missing_and_a_502_otherwise(self) -> None:
        self.assertEqual(self.refused(self.agent.set_relay, "battery-write", "ghost", "on"), (409, "identity_failed"))
        with mock.patch.object(self.agent, "identity", return_value=done(code=1, stderr="something else broke")):
            self.assertEqual(self.refused(self.agent.set_relay, "alarm-state-relay", "", "on"), (502, "identity_failed"))
        with mock.patch.object(self.agent, "identity", return_value=done(code=1)):
            self.assertEqual(self.refused(self.agent.set_relay, "alarm-state-relay", "", "on"), (502, "identity_failed"))

    def test_the_rules_of_other_users_are_not_taken_for_the_ones_of_the_server(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "etc/mosquitto").mkdir(parents=True)
            (Path(folder) / "etc/mosquitto/acl").write_text("user someone-else\ntopic write armor/server/alert\n\nuser armor-server\ntopic read armor/node/+/telemetry\n", encoding="utf-8")
            with mock.patch.object(self.agent, "PREFIX", Path(folder)):
                status = self.agent.relay_status()
        self.assertEqual((status["battery_write"], status["alarm_state_relay"]), ([], False))

    # ---- the one-time codes ------------------------------------------------------------------------------------------------------------------
    def test_a_code_that_is_not_six_digits_is_never_accepted(self) -> None:
        for code in ("", "12345", "1234567", "12345a", "１２３４５６", None, 123456, b"123456"):
            with self.subTest(code=code):
                self.assertFalse(self.agent.totp_accepts("JBSWY3DPEHPK3PXP", code))  # type: ignore[arg-type]

    def test_the_lock_can_be_switched_off_and_then_a_wrong_code_costs_nothing(self) -> None:
        for value in ("0", "off", "NO", " False "):
            with self.subTest(value=value), mock.patch.dict(os.environ, {"ARMOR_MAINT_TOTP_LOCKOUT": value}):
                self.assertIsNone(self.agent.totp_lockout_settings())
                before = dict(self.agent._totp_failures)
                self.agent.totp_failed()
                self.assertEqual(self.agent._totp_failures, before)

    def test_a_lock_setting_that_is_not_a_number_or_is_out_of_range_is_corrected(self) -> None:
        env = {"ARMOR_MAINT_TOTP_LOCKOUT": "1", "ARMOR_MAINT_TOTP_ATTEMPTS": "many", "ARMOR_MAINT_TOTP_LOCK_S": "-5", "ARMOR_MAINT_TOTP_LOCK_MAX_S": "99999999"}
        with mock.patch.dict(os.environ, env):
            allowed, first, longest = self.agent.totp_lockout_settings()
        self.assertGreaterEqual(allowed, 1)
        self.assertGreaterEqual(first, 0)
        self.assertLessEqual(longest, 99999999)
        self.assertGreaterEqual(longest, first)

    # ---- the certificate of the local network ------------------------------------------------------------------------------------------------
    def test_without_the_certificate_tool_the_status_says_it_is_not_installed(self) -> None:
        with mock.patch.object(self.agent, "LAN_CERT_SCRIPT", Path("/nonexistent/armor_lan_cert.py")):
            self.assertFalse(self.agent.lan_ca_status()["installed"])
            self.assertEqual(self.refused(self.agent.lan_ca_order, "setup", "192.168.0.1", []), (409, "lan_ca_not_installed"))

    def test_a_certificate_tool_that_fails_is_a_502_for_the_status(self) -> None:
        with mock.patch.object(self.agent, "lan_cert", return_value=done(code=2, stderr="armor_lan_cert: broken")):
            self.assertEqual(self.refused(self.agent.lan_ca_status), (502, "lan_ca_failed"))

    def test_the_status_is_read_from_what_the_tool_prints_and_what_it_does_not_understand_is_none(self) -> None:
        text = "switch: on\nrenew_days: 45\nauthority: 3000 days left, SHA-256 AB:CD:EF\ncertificate: 20 days left, SHA-256 0123ABCD\nunknown line\nrenew_days: soon\n"
        with mock.patch.object(self.agent, "lan_cert", return_value=done(text)):
            status = self.agent.lan_ca_status()
        self.assertEqual((status["enabled"], status["renew_days"], status["expiring"]), (True, 45, ["certificate"]))
        self.assertEqual(status["authority"], {"days_left": 3000, "sha256": "AB:CD:EF"})
        with mock.patch.object(self.agent, "lan_cert", return_value=done("switch: off\nauthority: none\ncertificate: expired yesterday\n")):
            status = self.agent.lan_ca_status()
        self.assertEqual((status["enabled"], status["authority"], status["certificate"], status["expiring"], status["renew_days"]), (False, None, None, [], 30))

    def test_every_wrong_order_for_the_certificate_is_refused_before_the_tool_runs(self) -> None:
        with mock.patch.object(self.agent, "lan_cert", side_effect=AssertionError("must not run")):
            self.assertEqual(self.refused(self.agent.lan_ca_order, "delete", "192.168.0.1", []), (422, "invalid_action"))
            for ip in ("", "8.8.8.8x", "192.168.0.1; rm -rf /", None, 5, "192.168.0.1\n"):
                with self.subTest(ip=ip):
                    status, code = self.refused(self.agent.lan_ca_order, "setup", ip, [])
                    self.assertEqual((status, code), (422, "invalid_ip"))
            for names in (["a.lan"] * 5, ["not a name"], [3], ["a.lan; x"], ["$(id).lan"]):
                with self.subTest(names=names):
                    self.assertEqual(self.refused(self.agent.lan_ca_order, "setup", "192.168.0.1", names), (422, "invalid_names"))

    def test_a_rotation_stops_when_the_old_authority_cannot_be_put_aside(self) -> None:
        calls = []

        def tool(arguments):
            calls.append(arguments[0])
            return done(code=2, stderr="could not")

        with mock.patch.object(self.agent, "lan_cert", side_effect=tool):
            self.assertEqual(self.refused(self.agent.lan_ca_order, "rotate", "192.168.0.1", ["a.lan"]), (502, "lan_ca_failed"))
        self.assertEqual(calls, ["remove"], "the new authority is not made after a failed removal")

    # ---- the handler -------------------------------------------------------------------------------------------------------------------------
    def test_the_handler_names_every_peer_unix_and_logs_nothing(self) -> None:
        self.assertEqual(self.agent.Handler.address_string(None), "unix")  # type: ignore[arg-type]
        self.assertIsNone(self.agent.Handler.log_message(None, "%s", "x"))  # type: ignore[arg-type]


class StartUp(Harness):
    def run_main(self, **env: str) -> tuple[int, str]:
        err = io.StringIO()
        clean = {key: value for key, value in os.environ.items() if not key.startswith("ARMOR_ADMIN_")}
        clean.update(env)
        with mock.patch.dict(os.environ, clean, clear=True), mock.patch.object(sys, "argv", ["armor_admin_agent.py"]), mock.patch.object(self.agent, "serve") as served, \
                contextlib.redirect_stderr(err):
            code = self.agent.main()
        self.served = served
        return code, err.getvalue()

    def test_a_token_that_is_missing_or_short_stops_the_start(self) -> None:
        for token in (None, "", "short", "x" * 23):
            with self.subTest(token=token):
                code, err = self.run_main(**({} if token is None else {"ARMOR_ADMIN_TOKEN": token}))
                self.assertEqual(code, 2)
                self.assertIn("at least 24 characters", err)
                self.served.assert_not_called()

    def test_a_sensitive_mode_that_is_not_usable_stops_the_start_and_says_which_are(self) -> None:
        code, err = self.run_main(ARMOR_ADMIN_TOKEN="t" * 32, ARMOR_ADMIN_SENSITIVE="wide_open")
        self.assertEqual(code, 2)
        self.assertIn("not usable", err)
        self.assertIn("second_token", err)
        self.served.assert_not_called()

    def test_a_second_token_mode_without_its_token_stops_the_start(self) -> None:
        self.assertEqual(self.run_main(ARMOR_ADMIN_TOKEN="t" * 32, ARMOR_ADMIN_SENSITIVE="second_token")[0], 2)
        self.assertEqual(self.run_main(ARMOR_ADMIN_TOKEN="t" * 32, ARMOR_ADMIN_SENSITIVE="second_token", ARMOR_ADMIN_SENSITIVE_TOKEN="t" * 32)[0], 2, "the second token must differ from the first")

    def test_the_open_mode_starts_with_two_warnings_and_a_locked_mode_with_none(self) -> None:
        code, err = self.run_main(ARMOR_ADMIN_TOKEN="t" * 32)
        self.assertEqual(code, 0)
        self.assertEqual(err.count("WARNING"), 2)
        self.served.assert_called_once()
        code, err = self.run_main(ARMOR_ADMIN_TOKEN="t" * 32, ARMOR_ADMIN_SENSITIVE="read_only", ARMOR_ADMIN_SENSITIVE_CONF="1")
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(self.agent.Sensitive.conf)
        self.agent.Sensitive.conf = False


if __name__ == "__main__":
    unittest.main()
